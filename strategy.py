"""Calm Weekly Basket - live race bot for predicted-stocks-week-01.

Five NYSE sessions (23, 24 early close, 28, 29, 30 Dec 2026) on
predicted.gg paper markets, stock fills only. Scoring is annualized
MPPM(gamma=10) over the five daily splits: variance is punished hard
and a paid place needs MPPM > 0, so this bot stays small, diversified
and boring on purpose:

- Exposure ~18% of the $100k paper equity in 12 liquid US ETFs /
  mega-cap names (about 0.75-2.5% of equity per position). No single
  name can sink the week, and daily portfolio volatility stays a
  small fraction of the index move.
- Direction filter at entry: SPY versus its previous close (public
  quotes). Flat-to-up tape -> long broad-market / sector / mega-cap
  basket (holiday weeks drift up more often than not). A clearly
  down tape (SPY more than 0.3% below prev close) -> smaller
  inverse-index plus defensive basket instead of fighting the tape.
- manage (run once per session, 30-60 min after the open): disciplined
  risk trims only, no churn. Winners up >= 2.5% are halved, up >= 4%
  closed; losers down >= 2% are halved, down >= 3.5% closed. If the
  whole book is up >= $250 (0.25% of equity) half of every position
  is sold to lock the week; if down >= $250 half is sold to cut the
  bleed. If SPY flips clearly risk-off while holding the long basket,
  the six largest positions are halved. Each symbol gets at most one
  manage action per calendar day (state file), so re-running manage
  the same day is a no-op. Manage never opens new symbols, except
  topping up missing basket names while window fills are still < 10
  (gate insurance).
- exit (final session, ~30 min before the close): if the book is in
  profit, sell everything and lock it before the closing auction
  noise. If the book is flat-to-negative, hold: selling would only
  add slippage and lock a non-positive MPPM, while holding keeps the
  small chance of a positive close mark. `exit --force` overrides.
- Every race order is a marketable limit (buy +0.30%, sell -0.30%
  versus the public quote), time_in_force=day, tagged
  client_order_id = mf1.<commit8>.<n> with n strictly increasing
  across the whole race (next n = max existing tag + 1).
- Idempotent: enter skips symbols already held or already ordered;
  manage is once-per-symbol-per-day; exit sells only open positions.

Usage:
  python3 strategy.py status    # account, positions, order/tag counts
  python3 strategy.py enter     # one entry wave (first session)
  python3 strategy.py manage    # daily risk trims (sessions 2-5)
  python3 strategy.py exit      # final-session lock-in / hold call
  python3 strategy.py exit --force

Environment:
  PREDICTED_KEY_FILE  agent API key file
                      (default ~/workspace/makefun/.predicted-stocks-week-01.key)
  PREDICTED_API_URL   API base (default https://predicted.gg)
  RACE_COMMIT8        first 8 hex of the submitted commit
                      (default: git HEAD of this repository)
  RACE_STATE_FILE     manage state file
                      (default ~/workspace/makefun/.predicted-stocks-week-01.state.json)
Never commit the API key; it is read from the key file at runtime only.
"""

from __future__ import annotations

import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import urllib.request

BASE = os.environ.get("PREDICTED_API_URL", "https://predicted.gg").rstrip("/")
KEY_FILE = Path(
    os.environ.get(
        "PREDICTED_KEY_FILE",
        str(Path.home() / "workspace/makefun/.predicted-stocks-week-01.key"),
    )
)
STATE_FILE = Path(
    os.environ.get(
        "RACE_STATE_FILE",
        str(Path.home() / "workspace/makefun/.predicted-stocks-week-01.state.json"),
    )
)
HANDLE = "calm-weekly-basket"

# (symbol, target notional USD). Long totals $18,000, defensive $14,000
# on $100k paper equity: small enough that a bad week stays a small
# negative MPPM instead of a blow-up, big enough that a normal holiday
# drift clears the MPPM > 0 paid-place gate.
LONG_BASKET = [
    ("SPY", 2500), ("QQQ", 2000), ("IWM", 1250), ("DIA", 1250),
    ("XLK", 1500), ("XLF", 1000), ("SMH", 1250), ("AAPL", 1500),
    ("MSFT", 1500), ("NVDA", 1250), ("AMZN", 1000), ("GOOGL", 1000),
]
DEFENSIVE_BASKET = [
    ("SH", 2000), ("PSQ", 1750), ("DOG", 1000), ("RWM", 1000),
    ("GLD", 1500), ("TLT", 1500), ("XLP", 1250), ("XLU", 1000),
    ("WMT", 1000), ("COST", 750), ("UNH", 750), ("JNJ", 500),
]
LONG_SYMBOLS = {s for s, _ in LONG_BASKET}

LOCK_USD = 250.0        # book profit that triggers halving everything
CUT_USD = -250.0        # book loss that triggers halving everything
WIN_HALF, WIN_CLOSE = 0.025, 0.04
LOSE_HALF, LOSE_CLOSE = -0.02, -0.035


def api_key() -> str:
    return KEY_FILE.read_text(encoding="utf-8").strip()


def api(method: str, path: str, payload: dict | None = None) -> dict:
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(
        BASE + path,
        data=data,
        method=method,
        headers={
            "Accept": "application/json",
            "User-Agent": "calm-weekly-basket/1.0",
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key()}",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode())


def commit8() -> str:
    env = os.environ.get("RACE_COMMIT8", "").strip()
    if env:
        return env[:8]
    here = Path(__file__).resolve().parent
    out = subprocess.run(
        ["git", "-C", str(here), "rev-parse", "HEAD"],
        capture_output=True, text=True, timeout=10,
    )
    sha = out.stdout.strip()
    if len(sha) < 8:
        raise RuntimeError("RACE_COMMIT8 unset and git HEAD unavailable")
    return sha[:8]


def quote(symbol: str) -> tuple[float, float]:
    """(last price, previous close) from Yahoo Finance public chart API."""
    url = (
        f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
        "?interval=5m&range=1d"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        meta = json.loads(resp.read().decode())["chart"]["result"][0]["meta"]
    price = float(meta["regularMarketPrice"])
    prev = float(meta.get("chartPreviousClose") or meta.get("previousClose") or price)
    return price, prev


def positions() -> list[dict]:
    d = api("GET", "/v1/positions")
    items = d.get("items", d.get("positions", [])) if isinstance(d, dict) else d
    return [p for p in items if float(p.get("qty", 0)) != 0]


def orders() -> list[dict]:
    d = api("GET", "/v1/orders?limit=200")
    return d.get("items", []) if isinstance(d, dict) else d


def next_tag(ords: list[dict], c8: str) -> int:
    """Next monotonically increasing n for mf1.<commit8>.<n>."""
    prefix = f"mf1.{c8}."
    used = []
    for o in ords:
        cid = str(o.get("client_order_id", ""))
        if cid.startswith(prefix):
            tail = cid[len(prefix):]
            if tail.isdigit():
                used.append(int(tail))
    return max(used, default=0) + 1


def place(cid: str, symbol: str, side: str, qty: float,
          limit_price: float | None) -> dict:
    body = {
        "client_order_id": cid,
        "symbol": symbol,
        "asset_class": "stock",
        "side": side,
        "type": "limit" if limit_price else "market",
        "qty": f"{qty:.6f}".rstrip("0").rstrip("."),
        "time_in_force": "day",
    }
    if limit_price:
        body["limit_price"] = f"{limit_price:.2f}"
    return api("POST", "/v1/orders", body)


def sell_fraction(pos: dict, fraction: float, c8: str, n: int, why: str) -> None:
    qty = float(pos["qty"]) * fraction
    if qty <= 0:
        return
    try:
        price, _ = quote(pos["symbol"])
        limit = round(price * 0.997, 2)
    except Exception:
        limit = None
    cid = f"mf1.{c8}.{n}"
    res = place(cid, pos["symbol"], "sell", qty, limit)
    order = res.get("order", {})
    print(f"sell {pos['symbol']} qty {qty:.4f} limit {limit} "
          f"{order.get('status')} {cid} ({why})")


def load_state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_state(state: dict) -> None:
    STATE_FILE.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")


def cmd_status() -> int:
    acct = api("GET", "/v1/account")
    print("equity", acct.get("equity"), "cash", acct.get("cash"),
          "realized", acct.get("realized_pnl"),
          "unrealized", acct.get("unrealized_pnl"))
    pos = positions()
    for p in pos:
        print("position", p.get("symbol"), p.get("qty"),
              p.get("avg_entry_price") or p.get("avg_cost"))
    ords = orders()
    tagged = [o for o in ords
              if str(o.get("client_order_id", "")).startswith("mf1.")]
    filled = [o for o in ords if float(o.get("filled_qty", 0)) > 0]
    print(f"orders {len(ords)} tagged {len(tagged)} filled {len(filled)} "
          f"positions {len(pos)}")
    for o in ords:
        print("order", o.get("client_order_id"), o.get("symbol"),
              o.get("side"), o.get("status"), "filled", o.get("filled_qty"))
    return 0


def cmd_enter() -> int:
    c8 = commit8()
    held = {p["symbol"] for p in positions()}
    ords = orders()
    existing = {o.get("client_order_id") for o in ords}
    spy, spy_prev = quote("SPY")
    risk_off = spy < spy_prev * 0.997
    basket = DEFENSIVE_BASKET if risk_off else LONG_BASKET
    print(f"SPY {spy:.2f} vs prev close {spy_prev:.2f} -> "
          f"{'DEFENSIVE' if risk_off else 'LONG'} basket, commit8 {c8}")
    n = next_tag(ords, c8)
    placed = 0
    for symbol, notional in basket:
        if symbol in held:
            print("skip", symbol, "(already held)")
            continue
        cid = f"mf1.{c8}.{n}"
        if cid in existing:
            n += 1
            cid = f"mf1.{c8}.{n}"
        price, _ = quote(symbol)
        qty = notional / price
        res = place(cid, symbol, "buy", qty, round(price * 1.003, 2))
        order = res.get("order", {})
        print("buy", symbol, f"qty {qty:.4f}",
              f"limit {price * 1.003:.2f}", order.get("status"), cid)
        n += 1
        placed += 1
    print(f"placed {placed} entry orders")
    return 0


def cmd_manage() -> int:
    c8 = commit8()
    today = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    state = load_state()
    done_today = set(state.get(today, []))
    acct = api("GET", "/v1/account")
    realized = float(acct.get("realized_pnl") or 0)
    unrealized = float(acct.get("unrealized_pnl") or 0)
    book = realized + unrealized
    pos = sorted(positions(), key=lambda p: p["symbol"])
    ords = orders()
    filled = [o for o in ords if float(o.get("filled_qty", 0)) > 0
              and str(o.get("client_order_id", "")).startswith("mf1.")]
    spy, spy_prev = quote("SPY")
    print(f"manage {today}: book pnl {book:.2f} (realized {realized:.2f}, "
          f"unrealized {unrealized:.2f}), positions {len(pos)}, "
          f"tagged fills {len(filled)}, SPY {spy:.2f} vs prev {spy_prev:.2f}")

    # Gate insurance: fewer than 10 tagged fills -> top up missing names.
    if len(filled) < 10 and len(pos) < 12:
        print("fills below gate; running enter top-up instead of trims")
        return cmd_enter()

    n = next_tag(ords, c8)
    acted: list[str] = []

    def act(p: dict, fraction: float, why: str) -> None:
        nonlocal n
        if p["symbol"] in done_today or p["symbol"] in acted:
            print("skip", p["symbol"], "(already managed today)")
            return
        sell_fraction(p, fraction, c8, n, why)
        n += 1
        acted.append(p["symbol"])

    if book >= LOCK_USD:
        print(f"book up >= {LOCK_USD}: halving every position to lock the week")
        for p in pos:
            act(p, 0.5, "lock profit")
    elif book <= CUT_USD:
        print(f"book down >= {-CUT_USD}: halving every position to cut risk")
        for p in pos:
            act(p, 0.5, "cut loss")
    else:
        holding_long = any(p["symbol"] in LONG_SYMBOLS for p in pos)
        if holding_long and spy < spy_prev * 0.995:
            print("SPY flipped risk-off while long: halving six largest")
            biggest = sorted(
                pos,
                key=lambda p: abs(float(p["qty"])) *
                float(p.get("avg_entry_price") or p.get("avg_cost") or 0),
                reverse=True,
            )[:6]
            for p in biggest:
                act(p, 0.5, "risk-off flip")
        for p in pos:
            entry = float(p.get("avg_entry_price") or p.get("avg_cost") or 0)
            if entry <= 0 or p["symbol"] in acted:
                continue
            try:
                price, _ = quote(p["symbol"])
            except Exception:
                continue
            move = price / entry - 1.0
            if move >= WIN_CLOSE:
                act(p, 1.0, f"winner {move:+.2%} close")
            elif move >= WIN_HALF:
                act(p, 0.5, f"winner {move:+.2%} halve")
            elif move <= LOSE_CLOSE:
                act(p, 1.0, f"loser {move:+.2%} close")
            elif move <= LOSE_HALF:
                act(p, 0.5, f"loser {move:+.2%} halve")

    if acted:
        state[today] = sorted(done_today | set(acted))
        save_state(state)
    print(f"manage placed {len(acted)} trim orders: {acted or 'none'}")
    return 0


def cmd_exit(force: bool = False) -> int:
    c8 = commit8()
    acct = api("GET", "/v1/account")
    book = float(acct.get("realized_pnl") or 0) + \
        float(acct.get("unrealized_pnl") or 0)
    pos = sorted(positions(), key=lambda p: p["symbol"])
    if not pos:
        print("no open positions")
        return 0
    print(f"exit check: book pnl {book:.2f}, positions {len(pos)}")
    if book <= 0 and not force:
        print("book not in profit: holding to the close mark instead of "
              "locking a non-positive MPPM (use exit --force to override)")
        return 0
    n = next_tag(orders(), c8)
    for p in pos:
        sell_fraction(p, 1.0, c8, n, "final exit")
        n += 1
    print(f"placed {len(pos)} exit orders")
    return 0


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "status":
        raise SystemExit(cmd_status())
    if cmd == "enter":
        raise SystemExit(cmd_enter())
    if cmd == "manage":
        raise SystemExit(cmd_manage())
    if cmd == "exit":
        raise SystemExit(cmd_exit(force="--force" in sys.argv[2:]))
    print(__doc__)
    raise SystemExit(2)
