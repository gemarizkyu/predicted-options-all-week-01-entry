# SPDX-License-Identifier: MIT
"""Calm Harbor Options — a defined-risk paper options bot for predicted.gg.

Design for MPPM(gamma=10): the variance penalty is steep, so the book is
built to be boring on purpose.

* Long options only. Max loss per leg is the premium paid; nothing can be
  liquidated and no naked short tail exists.
* Far-dated expiries (about a month out) keep daily theta bleed small
  relative to premium, instead of renting weekly lottery tickets.
* Each underlying gets a near-the-money call AND put (a long straddle /
  strangle pair), so directional delta roughly cancels at entry and the
  position mainly harvests realised movement versus implied vol.
* Premium at risk is capped near 0.5% of equity across the whole basket,
  split over BTC, ETH (Deribit, 24/7) and SPY/QQQ (US listed, NYSE hours),
  so one underlying cannot dominate the daily return series.
* Every race order is tagged mf1.<commit8>.<n> with a persisted counter,
  and re-running is idempotent: legs already filled are never re-bought.

Paper only. The API key comes from CT_API_KEY in the local environment and
is never written to the repository.
"""
import json
import math
import os
import pathlib
import sys
import urllib.request

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
DERIBIT = "https://www.deribit.com/api/v2/public"
HERE = pathlib.Path(__file__).resolve().parent
STATE = HERE / ".bot-state.json"
PREMIUM_BUDGET_FRAC = 0.005          # ~0.5% of equity at risk, total
MAX_SPREAD_FRAC = 0.08               # refuse quotes wider than 8% of mid


def http(method, url, key=None, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if key:
        req.add_header("Authorization", "Bearer " + key)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read().decode() or "{}")
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read().decode() or "{}")


def deribit(path):
    import time
    for attempt in range(5):
        status, payload = http("GET", DERIBIT + path)
        if status == 200:
            return payload["result"]
        if status != 429:
            raise RuntimeError(f"deribit {path} -> {status}")
        time.sleep(2 * (attempt + 1))   # public quote feed rate limit
    raise RuntimeError(f"deribit {path} -> 429 after retries")


def load_state():
    if STATE.exists():
        return json.loads(STATE.read_text())
    return {"seq": 0, "legs": {}}


def save_state(state):
    STATE.write_text(json.dumps(state, indent=2))


def next_tag(state, commit8):
    state["seq"] += 1
    return f"mf1.{commit8}.{state['seq']}"


def place(key, state, commit8, symbol, qty, limit_price=None):
    """Place one tagged long-option order; skip if this leg already filled."""
    if state["legs"].get(symbol, {}).get("status") == "filled":
        print(f"skip {symbol}: already filled")
        return None
    tag = next_tag(state, commit8)
    body = {
        "client_order_id": tag,
        "symbol": symbol,
        "asset_class": "option",
        "side": "buy",
        "type": "limit" if limit_price else "market",
        "qty": str(qty),
        "time_in_force": "gtc" if limit_price else "day",
    }
    if limit_price:
        body["limit_price"] = str(limit_price)
    status, payload = http("POST", API + "/v1/orders", key, body)
    order = payload.get("order", payload)
    record = {"tag": tag, "http": status, "status": order.get("status"),
              "filled_qty": order.get("filled_qty"), "qty": str(qty),
              "limit_price": str(limit_price) if limit_price else None}
    state["legs"][symbol] = record
    save_state(state)
    print(symbol, record)
    if status >= 400:
        print("  rejected:", json.dumps(payload)[:400])
    return record


def pick_deribit_legs(currency, expiry, index_price, strike_step):
    """ATM call+put plus 10%-away wings: four defined-risk legs per coin.

    The ATM pair carries most premium; the cheaper wings add convexity
    for a large move without adding much theta. Symbols and mids come
    from Deribit public quotes; wide spreads are refused.
    """
    atm = round(index_price / strike_step) * strike_step
    wing = round(index_price * 0.10 / strike_step) * strike_step
    wanted = [(atm, "C"), (atm, "P"), (atm + wing, "C"), (atm - wing, "P")]
    legs = []
    for strike, kind in wanted:
        symbol = f"{currency}_USDC-{expiry}-{int(strike)}-{kind}"
        tick = deribit(f"/ticker?instrument_name={symbol}")
        bid, ask = tick.get("best_bid_price"), tick.get("best_ask_price")
        if not bid or not ask:
            raise RuntimeError(f"no two-sided quote for {symbol}")
        mid = (bid + ask) / 2
        if (ask - bid) / mid > MAX_SPREAD_FRAC:
            raise RuntimeError(f"spread too wide for {symbol}")
        legs.append((symbol, mid, tick.get("greeks", {}).get("delta")))
    return legs


def crypto_basket(key, state, commit8, equity):
    budget = equity * PREMIUM_BUDGET_FRAC * 0.6
    plan = [("BTC", "29JAN27", 1000, 0.01), ("ETH", "29JAN27", 50, 0.1)]
    quotes = {}
    for currency, expiry, step, min_qty in plan:
        index = deribit(f"/get_index_price?index_name={currency.lower()}_usdc")
        legs = pick_deribit_legs(currency, expiry, index["index_price"], step)
        quotes[currency] = (legs, min_qty)
    for currency, (legs, min_qty) in quotes.items():
        # Half the crypto budget per underlying. ATM legs get 40% of that
        # half each, wings 10% each; qty rounded down to the venue step.
        shares = (0.40, 0.40, 0.10, 0.10)
        for (symbol, mid, delta), share in zip(legs, shares):
            qty = math.floor((budget / 2 * share / mid) / min_qty) * min_qty
            qty = max(qty, min_qty)
            print(f"{symbol} mid={mid:.2f} delta={delta} qty={qty}")
            place(key, state, commit8, symbol, f"{qty:.4f}".rstrip("0").rstrip("."))


def occ_symbol(root, expiry_yymmdd, kind, strike):
    return f"{root}{expiry_yymmdd}{kind}{int(round(strike * 1000)):08d}"


def us_basket(key, state, commit8, legs):
    """US listed legs: caller supplies (symbol, limit) from a quote source.

    Limits (not market orders) so a resting GTC order can be queued while
    NYSE is shut and only fills at a price we chose in advance.
    """
    for symbol, limit in legs:
        place(key, state, commit8, symbol, "1", limit_price=limit)


def report(key):
    for path in ("/v1/account", "/v1/positions", "/v1/fills?limit=100"):
        status, payload = http("GET", API + path, key)
        print(path, status, json.dumps(payload)[:1500])


def main(argv):
    key = os.environ.get("CT_API_KEY")
    if not key:
        raise SystemExit("set CT_API_KEY (paper agent key) in the environment")
    state = load_state()
    if "--report" in argv:
        report(key)
        return
    if "--dry-run" in argv:
        for currency, step in (("BTC", 1000), ("ETH", 50)):
            index = deribit(f"/get_index_price?index_name={currency.lower()}_usdc")
            for symbol, mid, delta in pick_deribit_legs(
                    currency, "29JAN27", index["index_price"], step):
                print("dry-run", symbol, f"mid={mid:.2f}", "delta=", delta)
        return
    commit8 = os.environ.get("RACE_COMMIT8", "")
    if len(commit8) != 8:
        raise SystemExit("set RACE_COMMIT8 to the submitted commit's first 8 hex")
    status, account = http("GET", API + "/v1/account", key)
    equity = float(account.get("equity") or account.get("balance") or 100000)
    print("equity", equity)
    if "--us-only" not in argv:
        crypto_basket(key, state, commit8, equity)
    if "--crypto-only" not in argv:
        raw = os.environ.get("US_LEGS", "")   # e.g. SPY270115C00600000:12.40,...
        legs = [(s.split(":")[0], s.split(":")[1]) for s in raw.split(",") if s]
        if legs:
            us_basket(key, state, commit8, legs)
        else:
            print("US_LEGS empty: queue US listed legs during NYSE hours")
    report(key)


if __name__ == "__main__":
    main(sys.argv[1:])
