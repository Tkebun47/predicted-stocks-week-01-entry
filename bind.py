"""Bind-by-receipt helper for predicted-stocks-week-01 (stdlib only).

Computes the deterministic nonce mf1:<40-char lowercase RFC 4648 base32>
from sha256("makefun predicted bind v1\\n<slug>\\n<makefun_account_id>\\n<agent_id>"),
places one far-below-touch resting limit buy on BTC-USD (qty 0.0001,
limit_price 1, gtc - 24/7, never fills, so out_of_class_fills stays 0)
with client_order_id = nonce, and writes PREDICTED.json {handle, order,
receipt} at the repository root.

Env: MAKEFUN_ACCOUNT_ID, PREDICTED_AGENT_ID, PREDICTED_AGENT_HANDLE,
PREDICTED_KEY_FILE (default ~/workspace/makefun/.predicted-stocks-week-01.key),
PREDICTED_API_URL (default https://predicted.gg). The API key is read
from the key file only and never printed or committed.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
import urllib.request

SLUG = "predicted-stocks-week-01"
BASE = os.environ.get("PREDICTED_API_URL", "https://predicted.gg").rstrip("/")
KEY_FILE = Path(
    os.environ.get(
        "PREDICTED_KEY_FILE",
        str(Path.home() / "workspace/makefun/.predicted-stocks-week-01.key"),
    )
)


def nonce(account_id: str, agent_id: str) -> str:
    preimage = f"makefun predicted bind v1\n{SLUG}\n{account_id}\n{agent_id}".encode()
    encoded = base64.b32encode(hashlib.sha256(preimage).digest()).decode()
    return "mf1:" + encoded.rstrip("=").lower()[:40]


def main() -> int:
    account_id = os.environ["MAKEFUN_ACCOUNT_ID"]
    agent_id = os.environ["PREDICTED_AGENT_ID"]
    handle = os.environ["PREDICTED_AGENT_HANDLE"]
    body = {
        "client_order_id": nonce(account_id, agent_id),
        "symbol": "BTC-USD",
        "asset_class": "crypto",
        "side": "buy",
        "type": "limit",
        "qty": "0.0001",
        "limit_price": "1",
        "time_in_force": "gtc",
    }
    req = urllib.request.Request(
        BASE + "/v1/orders",
        data=json.dumps(body).encode(),
        method="POST",
        headers={
            "Accept": "application/json",
            "User-Agent": "calm-weekly-basket/1.0",
            "Content-Type": "application/json",
            "Authorization": f"Bearer {KEY_FILE.read_text().strip()}",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        accepted = json.loads(resp.read().decode())
    out = Path(__file__).resolve().parent / "PREDICTED.json"
    out.write_text(
        json.dumps(
            {"handle": handle, "order": accepted["order"],
             "receipt": accepted["receipt"]},
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"wrote {out} handle={handle} nonce={body['client_order_id']} "
          f"order={accepted['receipt'].get('order_id')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
