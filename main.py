"""Sandbox entrypoint for the Calm Weekly Basket entry.

The actual trading runs live on predicted.gg from strategy.py during
the five NYSE sessions; this offline sandbox program only has to hand
the grader the committed bind receipt. Before publishing, it checks
that PREDICTED.json really is the signed bind-by-receipt document the
entry claims it is, so a truncated or mismatched file fails loudly
here instead of silently scoring zero.
"""

import json
import os
import re
import sys
from pathlib import Path

NONCE_RE = re.compile(r"^mf1:[a-z2-7]{40}$")


def read_receipt(path):
    """Return (raw_bytes, parsed) or raise ValueError with the reason."""
    try:
        raw = path.read_bytes()
    except OSError as err:
        raise ValueError(f"cannot read {path}: {err}") from err
    if len(raw) > 16384:
        raise ValueError(f"{path} is {len(raw)} bytes, over the 16384 limit")
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as err:
        raise ValueError(f"{path} is not valid UTF-8 JSON: {err}") from err
    return raw, parsed


def validate(parsed):
    """Check the bind document shape; return the agent handle."""
    if not isinstance(parsed, dict):
        raise ValueError("PREDICTED.json must hold a JSON object")
    handle = parsed.get("handle")
    if not isinstance(handle, str) or not handle.strip():
        raise ValueError("PREDICTED.json needs a non-empty handle string")
    order = parsed.get("order")
    receipt = parsed.get("receipt")
    if not isinstance(order, dict) or not order:
        raise ValueError("PREDICTED.json order section is missing or empty")
    if not isinstance(receipt, dict) or not receipt:
        raise ValueError("PREDICTED.json receipt section is missing or empty")
    for field in ("id", "agent_id", "client_order_id"):
        if not order.get(field):
            raise ValueError(f"bound order is missing its {field}")
    if not NONCE_RE.match(str(order["client_order_id"])):
        raise ValueError("bound order client_order_id is not an mf1: nonce")
    if order.get("symbol") not in (None, "BTC-USD"):
        raise ValueError("bound order must be the resting BTC-USD bind order")
    if handle != handle.strip() or " " in handle:
        raise ValueError("agent handle must be a single token without spaces")
    for field in ("order_id", "signature", "commitment"):
        if not receipt.get(field):
            raise ValueError(f"signed receipt is missing its {field}")
    if receipt["order_id"] != order["id"]:
        raise ValueError("receipt order_id does not match the bound order")
    if receipt.get("agent_id") not in (None, order["agent_id"]):
        raise ValueError("receipt agent_id does not match the bound order")
    return handle


def publish(target, raw):
    """Write raw to target via a staging file, verifying the bytes."""
    staging = target.with_name(target.name + ".part")
    staging.write_bytes(raw)
    if staging.read_bytes() != raw:
        staging.unlink(missing_ok=True)
        raise ValueError("staged receipt copy differs from the source bytes")
    os.replace(staging, target)


def main():
    bot_dir = Path(os.environ.get("MAKEFUN_BOT_DIR") or "/bot")
    out_dir = Path(os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output")
    try:
        raw, parsed = read_receipt(bot_dir / "PREDICTED.json")
        handle = validate(parsed)
        out_dir.mkdir(parents=True, exist_ok=True)
        publish(out_dir / "PREDICTED.json", raw)
    except (ValueError, OSError) as err:
        print(f"entrypoint failed: {err}", file=sys.stderr)
        return 1
    print(f"published PREDICTED.json for agent {handle} ({len(raw)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
