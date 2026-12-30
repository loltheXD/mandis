#!/usr/bin/env python3
"""Resumable scan: Agmarknet MarketwiseAll monthly reports -> market -> commodities.

For each (commodity, state) it lists markets that reported the commodity in the
latest complete month window. Results are saved incrementally after each crop.
Run repeatedly; crops already in seed/market_commodities_agmarknet.json are skipped.
"""
from __future__ import annotations
import csv, json, re, ssl, sys, time, urllib.parse, urllib.request
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEED = ROOT / "seed"
SEED_FILE = SEED / "market_commodities_agmarknet.json"
API = "https://api.agmarknet.gov.in/v1"
H = {"Accept": "application/json, text/plain, */*", "Origin": "https://agmarknet.gov.in",
     "Referer": "https://agmarknet.gov.in/", "User-Agent": "Mozilla/5.0 Chrome/120"}
CTX = ssl._create_unverified_context()
IST = timezone(timedelta(hours=5, minutes=30))
STATE_IDS = [(1,"Andaman and Nicobar"),(2,"Andhra Pradesh"),(3,"Arunachal Pradesh"),(4,"Assam"),(5,"Bihar"),(6,"Chandigarh"),
             (7,"Chattisgarh"),(8,"Dadra and Nagar Haveli"),(9,"Daman and Diu"),(10,"Goa"),(11,"Gujarat"),(12,"Haryana"),
             (13,"Himachal Pradesh"),(14,"Jammu and Kashmir"),(15,"Jharkhand"),(16,"Karnataka"),(17,"Keralam"),(18,"Lakshadweep"),
             (19,"Madhya Pradesh"),(20,"Maharashtra"),(21,"Manipur"),(22,"Meghalaya"),(23,"Mizoram"),(24,"Nagaland"),
             (25,"NCT of Delhi"),(26,"Odisha"),(27,"Pondicherry"),(28,"Punjab"),(29,"Rajasthan"),(30,"Sikkim"),
             (31,"Tamil Nadu"),(32,"Telangana"),(33,"Tripura"),(34,"Uttar Pradesh"),(35,"Uttarakhand"),(36,"West Bengal")]
CANON = {"Andaman and Nicobar":"Andaman and Nicobar Islands","Chattisgarh":"Chhattisgarh","Keralam":"Kerala","Pondicherry":"Puducherry",
         "NCT of Delhi":"Delhi","Dadra and Nagar Haveli":"Dadra and Nagar Haveli and Daman and Diu","Daman and Diu":"Dadra and Nagar Haveli and Daman and Diu"}
CROPS = [("Paddy",[2,620]),("Wheat",[1]),("Cotton",[15]),("Maize",[4]),("Soyabean",[13]),("Groundnut",[10]),
         ("Onion",[23]),("Potato",[24]),("Tomato",[65]),("Dry Chillies",[113]),("Turmeric",[35]),("Bengal Gram",[6]),
         ("Red Gram",[45]),("Banana",[19]),("Mango",[20]),("Green Gram",[9]),("Black Gram",[8]),("Mustard",[12]),
         ("Cauliflower",[31]),("Cabbage",[126]),("Brinjal",[32]),("Green Chilli",[73]),("Ginger",[87]),("Garlic",[25]),
         ("Tamarind",[215]),("Coconut",[116]),("Black Pepper",[34]),("Sugarcane",[122]),("Sesamum",[11]),("Cummin Seed",[38])]

def norm(s): return re.sub(r"[^a-z0-9]", "", (s or "").lower())

def get(cid, sid, y, m):
    q = urllib.parse.urlencode({"commodity": cid, "district": 0, "export": "false", "month": m,
                                "report_mode": "MarketwiseAll", "state": sid, "year": y})
    for att in range(3):
        try:
            r = urllib.request.urlopen(urllib.request.Request(f"{API}/price-trend/wholesale-prices-monthly?{q}", headers=H), context=CTX, timeout=25)
            return json.loads(r.read().decode("utf-8", "ignore"))
        except Exception as e:
            code = getattr(e, "code", None)
            if code == 429:
                time.sleep(20 + att * 15)
            elif code == 404:
                return None
            else:
                time.sleep(2)
    return "FAIL"

def main():
    today = datetime.now(IST).date(); last = today.replace(day=1) - timedelta(days=1)
    y, m = last.year, last.month
    markets = json.loads((ROOT / "site" / "data" / "markets.json").read_text())["rows"]
    idx = defaultdict(list)
    for mid, market, district, st in markets:
        idx[(norm(st), norm(market))].append(mid)
    if SEED_FILE.exists():
        out = json.loads(SEED_FILE.read_text())
    else:
        out = {"month_window": f"{y}-{m:02d}", "crops_done": [], "market_crops": {}}
    mc = defaultdict(set, {int(k): set(v) for k, v in out.get("market_crops", {}).items()})
    done = set(out.get("crops_done", []))
    max_calls = int(sys.argv[1]) if len(sys.argv) > 1 else 160
    calls = 0
    for crop, cids in CROPS:
        if crop in done: continue
        if calls >= max_calls:
            print("call budget reached", calls); break
        crop_hits = 0
        for cid in cids:
            for sid, sname in STATE_IDS:
                if calls >= max_calls: break
                st = CANON.get(sname, sname)
                d = get(cid, sid, y, m); calls += 1
                if d == "FAIL":
                    print("FAILED/rate-limited at", crop, sid, "calls", calls, flush=True)
                    out["market_crops"] = {str(k): sorted(v) for k, v in sorted(mc.items())}
                    out["generated_at_ist"] = datetime.now(IST).isoformat(timespec="seconds")
                    SEED_FILE.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
                    return
                if d and d.get("rows"):
                    for r in d["rows"]:
                        has = any(isinstance(v, (int, float)) for k, v in r.items() if k.startswith("prices_"))
                        if not has: continue
                        for mid in idx.get((norm(st), norm(r.get("market") or "")), []):
                            if crop not in mc[mid]:
                                mc[mid].add(crop); crop_hits += 1
                time.sleep(0.28)
        done.add(crop)
        out["crops_done"] = sorted(done)
        out["market_crops"] = {str(k): sorted(v) for k, v in sorted(mc.items())}
        out["generated_at_ist"] = datetime.now(IST).isoformat(timespec="seconds")
        SEED_FILE.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
        print(f"crop {crop} done ({calls} calls) -> market-crop pairs +{crop_hits}, markets mapped {len(mc)}", flush=True)
    print("ALL DONE calls", calls, "markets", len(mc), flush=True)

if __name__ == "__main__":
    main()
