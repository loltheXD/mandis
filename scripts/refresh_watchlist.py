#!/usr/bin/env python3
"""Refresh the cached last-7-day watchlist in batches (for a personal cron).

Reads the full watchlist (site/data/watchlist_full.json), refreshes the least
recently updated pairs via Agmarknet's public market-price/lastweek endpoint,
and merges the results into site/data/weekly.json + downloads/watchlist_weekly_prices.csv.

Examples
--------
python3 scripts/refresh_watchlist.py --limit 300 --sleep 0.6     # next 300 oldest pairs
python3 scripts/refresh_watchlist.py --limit 0 --sleep 0.4       # everything (slow!)
python3 scripts/refresh_watchlist.py --limit 100 --min-age-hours 18

GitHub Actions runs `update_data.py --watchlist-limit 60` daily, so the cache keeps
growing/refreshing slowly there; run this on a personal machine for full refreshes.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import update_data as U  # noqa: E402

DATA = ROOT / "site" / "data"
DOWN = ROOT / "site" / "downloads"
IST = timezone(timedelta(hours=5, minutes=30))


def save_weekly(items):
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / "weekly.json").write_text(json.dumps({"updated_at": datetime.now(IST).isoformat(timespec="seconds"), "items": items}, ensure_ascii=False))
    # download CSV
    cached = items
    max_dates = max((i.get("dates", []) for i in cached), key=len) if cached else []
    header = ["crop", "state", "market", "variety", "unit", "latest_date", "latest_price", "fetched_at"] + (["d_" + d for d in max_dates])
    rows = []
    for it in cached:
        for row in it.get("rows", []):
            last_val = next((v for v in reversed(row["values"]) if v is not None), None)
            rows.append([it["crop"], it["state"], it["market"], row["variety"], it["unit"], it["dates"][-1] if it["dates"] else "", last_val, it.get("fetched_at", "")] + row["values"])
    DOWN.mkdir(parents=True, exist_ok=True)
    with (DOWN / "watchlist_weekly_prices.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=200, help="pairs to refresh this run (0 = all)")
    ap.add_argument("--sleep", type=float, default=0.6, help="seconds between API calls")
    ap.add_argument("--min-age-hours", type=float, default=0, help="skip pairs fetched within this many hours")
    ap.add_argument("--save-every", type=int, default=25)
    args = ap.parse_args()

    wl_file = DATA / "watchlist_full.json"
    if not wl_file.exists():
        raise SystemExit("site/data/watchlist_full.json missing — run scripts/update_data.py first")
    wl = json.loads(wl_file.read_text())
    pairs = {f"{p[1]}:{p[5]}": tuple(p) for p in wl["rows"]}
    cache = {}
    wf = DATA / "weekly.json"
    if wf.exists():
        try:
            for it in json.loads(wf.read_text()).get("items", []):
                if it.get("crop_id") and it.get("market_id"):
                    cache[f"{it['crop_id']}:{it['market_id']}"] = it
        except Exception:
            pass

    cutoff = (datetime.now(IST) - timedelta(hours=args.min_age_hours)).isoformat(timespec="seconds") if args.min_age_hours > 0 else ""
    def old(key):
        it = cache.get(key)
        return (it or {}).get("fetched_at", "") or ""

    todo = [k for k in pairs if not cutoff or (old(k) < cutoff)]
    todo.sort(key=lambda k: (old(k), k))
    if args.limit and args.limit > 0:
        todo = todo[:args.limit]
    print(f"watchlist pairs: {len(pairs)} · cached: {len(cache)} · refreshing: {len(todo)} · sleep {args.sleep}s", flush=True)

    ok = 0
    try:
        for i, key in enumerate(todo, 1):
            item = U.fetch_weekly_pair(pairs[key])
            cache[key] = item
            if item.get("ok"):
                ok += 1
            if i % args.save_every == 0 or i == len(todo):
                items = sorted(cache.values(), key=lambda it: (it.get("state", ""), it.get("market", ""), it.get("crop", "")))
                save_weekly(items)
                print(f"  {i}/{len(todo)} done · ok {ok} · cache {len(cache)} · last: {item['crop']} @ {item['market']} ({'ok' if item.get('ok') else item.get('note') or 'no data'})", flush=True)
            time.sleep(max(0.0, args.sleep))
    except KeyboardInterrupt:
        pass
    items = sorted(cache.values(), key=lambda it: (it.get("state", ""), it.get("market", ""), it.get("crop", "")))
    save_weekly(items)
    print(f"Saved. cache now {len(cache)} pairs ({sum(1 for x in cache.values() if x.get('ok'))} with data).", flush=True)


if __name__ == "__main__":
    main()
