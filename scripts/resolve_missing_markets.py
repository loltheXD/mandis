#!/usr/bin/env python3
"""Resolve markets still missing commodity lists by querying their latest records in the
data.gov.in historical Agmarknet dataset (2010-present).

For each market with no commodities:
  * query filters[State] + filters[Market], sorted by Arrival_Date desc, limit=10
  * if records exist -> add their commodities + record last_arrival date
  * if none -> status 'no_record' (no Agmarknet trade record 2010-present)

Outputs:
  seed/market_commodities_resolved.json  {market_id: {crops, last_arrival, total}}
  site/data/market_status.json           {market_id: {status, last_arrival, note}}
Resumable: already-resolved ids are skipped unless --refresh.
"""
import json, os, re, ssl, sys, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEED = ROOT / "seed"; DATA = ROOT / "site" / "data"
KEY = os.environ.get("DATA_GOV_API_KEY", "579b464db66ec23bdd000001f1b02ad945c54ec24cf63a2b2782e83a")
BASE = "https://api.data.gov.in/resource/35985678-0d79-46b4-9ed6-6f13308a1d24"
OUT = SEED / "market_commodities_resolved.json"
CTX = ssl._create_unverified_context()
IST = timezone(timedelta(hours=5, minutes=30))
CANON = {"Andaman and Nicobar":"Andaman and Nicobar Islands","Chattisgarh":"Chhattisgarh","Keralam":"Kerala","Pondicherry":"Puducherry",
         "NCT of Delhi":"Delhi","Dadra and Nagar Haveli":"Dadra and Nagar Haveli and Daman and Diu","Daman and Diu":"Dadra and Nagar Haveli and Daman and Diu"}
def cst(s): return CANON.get(s, s)
def norm(s): return re.sub(r"[^a-z0-9]", "", (s or "").lower())

RAW_ALT = {
    "Chhattisgarh": ["Chattisgarh"], "Kerala": ["Keralam"], "Puducherry": ["Pondicherry"],
    "Delhi": ["NCT of Delhi", "Delhi"], "Andaman and Nicobar Islands": ["Andaman and Nicobar"],
    "Dadra and Nagar Haveli and Daman and Diu": ["Dadra and Nagar Haveli", "Daman and Diu"],
    "Jammu and Kashmir": ["Jammu and Kashmir", "Jammu & Kashmir"],
}

def _get(params):
    url = BASE + "?" + urllib.parse.urlencode(params)
    for att in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            return json.loads(urllib.request.urlopen(req, context=CTX, timeout=25).read().decode("utf-8", "ignore"))
        except Exception:
            time.sleep(2 + att * 2)
    return None

def query(st, market, limit=10):
    variants = RAW_ALT.get(st, []) + [st]
    for sv in variants:
        q = {"api-key": KEY, "format": "json", "limit": str(limit), "filters[State]": sv, "filters[Market]": market, "sort[Arrival_Date]": "desc"}
        d = _get(q)
        if d and d.get("records"):
            return d
    # fallback: market name only (verify state on records)
    q = {"api-key": KEY, "format": "json", "limit": str(limit), "filters[Market]": market, "sort[Arrival_Date]": "desc"}
    d = _get(q)
    if d and d.get("records"):
        good = [r for r in d["records"] if cst(r.get("State", "")) == st]
        if good:
            d["records"] = good
            d["total"] = len(good)
            return d
    return d if d and not d.get("records") and d.get("total", 0) == 0 else {"records": [], "total": 0}

def main():
    workers = int(sys.argv[1]) if len(sys.argv) > 1 else 2
    limit_n = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    markets = json.loads((DATA / "markets.json").read_text())["rows"]
    crops_map = json.loads((DATA / "market_commodities.json").read_text()) if (DATA / "market_commodities.json").exists() else {}
    resolved = json.loads(OUT.read_text()) if OUT.exists() else {}
    hist = SEED / "market_commodities_history.json"
    # merge seed/history quickly if market_commodities.json stale? rely on caller running update first
    missing = [r for r in markets if str(r[0]) not in crops_map and str(r[0]) not in resolved]
    print(f"missing markets: {len(missing)} (resolved already {len(resolved)})", flush=True)
    if limit_n: missing = missing[:limit_n]
    def work(r):
        mid, market, district, st = r
        d = query(st, market)
        if not d: return mid, None
        recs = d.get("records") or []
        total = d.get("total", 0)
        if not recs: return mid, {"crops": [], "last_arrival": "", "total": 0}
        dates = []
        crops = []
        for rec in recs:
            dt = rec.get("Arrival_Date", "")
            if dt: dates.append(dt)
            c = rec.get("Commodity")
            if c and c not in crops: crops.append(c)
        # parse dd/mm/yyyy -> yyyy-mm-dd
        last = ""
        if dates:
            try:
                dd, mm, yy = dates[0].split("/"); last = f"{yy}-{mm}-{dd}"
            except Exception:
                last = dates[0]
        return mid, {"crops": sorted(crops), "last_arrival": last, "total": total}
    ok = 0; start = time.time(); pending = []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(work, r): r for r in missing}
        for i, fut in enumerate(as_completed(futs), 1):
            mid, res = fut.result()
            if res is not None:
                resolved[str(mid)] = res
                if res.get("crops"): ok += 1
            if i % 25 == 0:
                OUT.write_text(json.dumps(resolved, ensure_ascii=False, separators=(",", ":")))
                print(f"  {i}/{len(missing)} resolved={len(resolved)} with_crops={ok} elapsed={time.time()-start:.0f}s", flush=True)
    OUT.write_text(json.dumps(resolved, ensure_ascii=False, separators=(",", ":")))
    print(f"done {len(resolved)} resolved, {ok} had crops; elapsed {time.time()-start:.0f}s", flush=True)

if __name__ == "__main__":
    main()
