#!/usr/bin/env python3
"""Pull one or more historical daily snapshots from data.gov.in and accumulate market->commodities.

Usage: python3 scripts/fetch_history_snapshot.py 29/12/2026 28/12/2026 ...
Writes seed/market_commodities_history.json {market_id: {crops:[...], last_date:'DD/MM/YYYY'}}
"""
import csv, io, json, os, re, ssl, subprocess, sys, time, urllib.parse
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEED = ROOT / "seed"
DATA = ROOT / "site" / "data"
KEY = os.environ.get("DATA_GOV_API_KEY", "579b464db66ec23bdd000001f1b02ad945c54ec24cf63a2b2782e83a")
BASE = "https://api.data.gov.in/resource/35985678-0d79-46b4-9ed6-6f13308a1d24"
OUT = SEED / "market_commodities_history.json"
IST = timezone(timedelta(hours=5, minutes=30))
CANON = {"Andaman and Nicobar": "Andaman and Nicobar Islands", "Chattisgarh": "Chhattisgarh", "Keralam": "Kerala",
         "Pondicherry": "Puducherry", "NCT of Delhi": "Delhi", "Dadra and Nagar Haveli": "Dadra and Nagar Haveli and Daman and Diu",
         "Daman and Diu": "Dadra and Nagar Haveli and Daman and Diu", "Jammu And Kashmir": "Jammu and Kashmir"}
def norm(s): return re.sub(r"[^a-z0-9]", "", (s or "").lower())
def cst(s): return CANON.get(s, s)

def fetch_page(date, offset):
    q = {"api-key": KEY, "format": "csv", "limit": "1000", "offset": str(offset), "filters[Arrival_Date]": date}
    url = BASE + "?" + urllib.parse.urlencode(q)
    for att in range(3):
        r = subprocess.run(["curl", "-ksSL", "--max-time", "25", url], capture_output=True, timeout=30)
        txt = r.stdout.decode("utf-8", "ignore")
        if txt.strip() and "Arrival_Date" in txt[:200]:
            return list(csv.DictReader(io.StringIO(txt)))
        time.sleep(2 + att * 2)
    return None

def main():
    dates = sys.argv[1:]
    if not dates:
        today = datetime.now(IST).date()
        dates = [(today - timedelta(days=d)).strftime("%d/%m/%Y") for d in range(1, 8)]
    markets = json.loads((DATA / "markets.json").read_text())["rows"]
    idx = defaultdict(list)
    for mid, market, district, st in markets:
        idx[(norm(cst(st)), norm(market))].append(mid)
    hist = {}
    if OUT.exists():
        try: hist = json.loads(OUT.read_text())
        except Exception: hist = {}
    hist.setdefault("_meta", {})
    hist.setdefault("market_crops", {})
    mc = defaultdict(set, {int(k): set(v) for k, v in hist["market_crops"].items()})
    for date in dates:
        if date in hist.get("dates_done", []):
            print("skip done", date, flush=True); continue
        t0 = time.time(); total_rows = 0; matched = 0; new_pairs = 0
        from concurrent.futures import ThreadPoolExecutor
        offsets = list(range(0, 26000, 1000))
        pages = {}
        with ThreadPoolExecutor(max_workers=3) as ex:
            futs = {ex.submit(fetch_page, date, off): off for off in offsets}
            for fut, off in futs.items():
                try:
                    pages[off] = fut.result()
                except Exception:
                    pages[off] = None
        allrows = []
        for off in offsets:
            rows = pages.get(off)
            if rows is None:
                print("  page fail", date, off, flush=True); break
            if not rows: break
            allrows.extend(rows)
            if len(rows) < 1000: break
        for r in allrows:
            total_rows += 1
            st, market, comm = r.get("State", ""), r.get("Market", ""), r.get("Commodity", "")
            mids = idx.get((norm(cst(st)), norm(market))) or []
            if not mids:
                continue
            matched += 1
            for mid in mids[:1]:
                if comm and comm not in mc[mid]:
                    mc[mid].add(comm); new_pairs += 1
        hist.setdefault("dates_done", []).append(date)
        hist["market_crops"] = {str(k): sorted(v) for k, v in sorted(mc.items())}
        hist["_meta"]["updated_at_ist"] = datetime.now(IST).isoformat(timespec="seconds")
        OUT.write_text(json.dumps(hist, ensure_ascii=False, separators=(",", ":")))
        print(f"{date}: rows {total_rows}, matched {matched}, new pairs {new_pairs}, markets covered {len(mc)}, {time.time()-t0:.0f}s", flush=True)

if __name__ == "__main__":
    main()
