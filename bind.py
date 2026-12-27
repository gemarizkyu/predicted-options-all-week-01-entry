# SPDX-License-Identifier: MIT
"""Bind a fresh predicted.gg agent to this make.fun entry by signed receipt.

Places one far-below-touch resting BTC-USD limit buy carrying the
deterministic mf1: nonce for (slug, make.fun account, agent) and writes
PREDICTED.json {handle, order, receipt} at the repo root. The bind order
never fills, so it adds no fill and is excluded from the tagged ratio.
Paper only; the agent key stays in the local environment / credential file.
"""
import base64
import hashlib
import json
import os
import pathlib
import urllib.request

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
SLUG = "predicted-options-all-week-01"
HERE = pathlib.Path(__file__).resolve().parent


def nonce(slug, account_id, agent_id):
    digest = hashlib.sha256(
        f"makefun predicted bind v1\n{slug}\n{account_id}\n{agent_id}".encode()
    ).digest()
    return "mf1:" + base64.b32encode(digest).decode().lower().rstrip("=")[:40]


def post_order(key, body):
    req = urllib.request.Request(
        API + "/v1/orders", data=json.dumps(body).encode(), method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Authorization", "Bearer " + key)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read().decode() or "{}")


def main():
    creds = json.loads(pathlib.Path(os.environ["PREDICTED_CREDS"]).read_text())
    account_id = os.environ["MAKEFUN_ACCOUNT_ID"]
    tag = nonce(SLUG, account_id, creds["agent_id"])
    assert len(tag) == 44, tag
    status, payload = post_order(creds["api_key"], {
        "client_order_id": tag,
        "symbol": "BTC-USD",
        "asset_class": "crypto",
        "side": "buy",
        "type": "limit",
        "qty": "0.0001",
        "limit_price": "1",
        "time_in_force": "gtc",
    })
    print("bind http", status, "order", payload.get("order", {}).get("status"))
    if status >= 400:
        raise SystemExit(json.dumps(payload)[:600])
    out = {"handle": creds["handle"], "order": payload["order"],
           "receipt": payload["receipt"]}
    (HERE / "PREDICTED.json").write_text(json.dumps(out, indent=2) + "\n")
    print("wrote PREDICTED.json for", creds["handle"])


if __name__ == "__main__":
    main()
