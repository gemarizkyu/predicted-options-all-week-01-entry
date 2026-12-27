# SPDX-License-Identifier: MIT
"""Sandbox entrypoint: copy the bind receipt to /output (offline, no secrets)."""
import pathlib
import shutil


def main() -> None:
    here = pathlib.Path(__file__).resolve().parent
    src = here / "PREDICTED.json"
    if not src.exists():
        src = pathlib.Path("/bot/PREDICTED.json")
    out = pathlib.Path("/output")
    out.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, out / "PREDICTED.json")


if __name__ == "__main__":
    main()
