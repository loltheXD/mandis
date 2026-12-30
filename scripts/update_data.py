#!/usr/bin/env python3
"""Daily data refresh for https://lolthexd.github.io/mandis

Pulls open data from Agmarknet 2.0 (api.agmarknet.gov.in), merges it with the
static e-NAM directory / PIB state filings and the tomato price research seed
files, then writes JSON/CSV/XLSX into site/data and site/downloads.

Only the public, captcha-free Agmarknet endpoints are used:
  * GET /v1/market-district-state              -> all reporting market yards
  * GET /v1/daily-price-arrival/filters        -> commodities / date ranges
  * GET /v1/prices-and-arrivals/market-price/lastweek -> 7-day watchlist prices
  * GET /v1/price-trend/wholesale-prices-monthly     -> monthly state/district prices
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import shutil
import ssl
import sys
import time
import traceback
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
DATA = SITE / "data"
DOWN = SITE / "downloads"
SEED = ROOT / "seed"
DATA.mkdir(parents=True, exist_ok=True)
DOWN.mkdir(parents=True, exist_ok=True)

API = "https://api.agmarknet.gov.in/v1"
HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Origin": "https://agmarknet.gov.in",
    "Referer": "https://agmarknet.gov.in/",
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
}
CTX = ssl._create_unverified_context()

IST = timezone(timedelta(hours=5, minutes=30))

# ---------------------------------------------------------------------------
# State / UT master (28 states + 8 UTs)
# ---------------------------------------------------------------------------
STATES_UTS = [
    ("Andhra Pradesh", "State"), ("Arunachal Pradesh", "State"), ("Assam", "State"),
    ("Bihar", "State"), ("Chhattisgarh", "State"), ("Goa", "State"),
    ("Gujarat", "State"), ("Haryana", "State"), ("Himachal Pradesh", "State"),
    ("Jharkhand", "State"), ("Karnataka", "State"), ("Kerala", "State"),
    ("Madhya Pradesh", "State"), ("Maharashtra", "State"), ("Manipur", "State"),
    ("Meghalaya", "State"), ("Mizoram", "State"), ("Nagaland", "State"),
    ("Odisha", "State"), ("Punjab", "State"), ("Rajasthan", "State"),
    ("Sikkim", "State"), ("Tamil Nadu", "State"), ("Telangana", "State"),
    ("Tripura", "State"), ("Uttar Pradesh", "State"), ("Uttarakhand", "State"),
    ("West Bengal", "State"),
    ("Andaman and Nicobar Islands", "UT"), ("Chandigarh", "UT"),
    ("Dadra and Nagar Haveli and Daman and Diu", "UT"), ("Delhi", "UT"),
    ("Jammu and Kashmir", "UT"), ("Ladakh", "UT"), ("Lakshadweep", "UT"),
    ("Puducherry", "UT"),
]

CANON_STATE = {
    "Andaman and Nicobar": "Andaman and Nicobar Islands",
    "Chattisgarh": "Chhattisgarh",
    "Keralam": "Kerala",
    "Pondicherry": "Puducherry",
    "NCT of Delhi": "Delhi",
    "Dadra and Nagar Haveli": "Dadra and Nagar Haveli and Daman and Diu",
    "Daman and Diu": "Dadra and Nagar Haveli and Daman and Diu",
    "Jammu And Kashmir": "Jammu and Kashmir",
}


def canon_state(name: str) -> str:
    name = (name or "").strip()
    return CANON_STATE.get(name, name)


# ---------------------------------------------------------------------------
# Watchlist for last-week prices (crop, commodity id, state, state id, market, market id, district)
# ---------------------------------------------------------------------------
WATCHLIST = [
    ("Tomato", 65, "Andhra Pradesh", 2, "Madanapalli APMC", 938, "Annamayya"),
    ("Tomato", 65, "Andhra Pradesh", 2, "Palamaner APMC", 361, "Chittor"),
    ("Tomato", 65, "Andhra Pradesh", 2, "Kalikiri APMC", 3014, "Annamayya"),
    ("Tomato", 65, "Karnataka", 16, "Kolar APMC", 112, "Kolar"),
    ("Tomato", 65, "Maharashtra", 20, "Junnar(Narayangaon)", 3130, "Pune"),
    ("Tomato", 65, "Delhi", 25, "APMC Azadpur", 3445, "Delhi"),
    ("Onion", 23, "Maharashtra", 20, "APMC Pimpalgaon Baswant", 162, "Nashik"),
    ("Onion", 23, "Maharashtra", 20, "APMC Lasalgaon", 161, "Nashik"),
    ("Dry Chillies", 113, "Andhra Pradesh", 2, "Guntur APMC", 886, "Guntur"),
    ("Turmeric", 35, "Telangana", 32, "Nizamabad APMC", 14, "Nizamabad"),
    ("Paddy(Common)", 2, "Punjab", 28, "Khanna APMC", 226, "Ludhiana"),
    ("Paddy(Common)", 2, "Telangana", 32, "Warangal APMC", 19, "Warangal"),
    ("Wheat", 1, "Punjab", 28, "Khanna APMC", 226, "Ludhiana"),
    ("Cotton", 15, "Andhra Pradesh", 2, "Adoni APMC", 828, "Kurnool"),
    ("Soyabean", 13, "Madhya Pradesh", 19, "Indore APMC", 3046, "Indore"),
    ("Potato", 24, "Delhi", 25, "APMC Azadpur", 3445, "Delhi"),
    ("Bengal Gram(Gram)(Whole)", 6, "Madhya Pradesh", 19, "Indore APMC", 3046, "Indore"),
]

STATUS: list[dict] = []


def log(msg: str, ok: bool = True) -> None:
    print(msg, flush=True)
    STATUS.append({"t": datetime.now(IST).strftime("%H:%M:%S IST"), "msg": msg, "ok": ok})


def http_get(url: str, params: dict | None = None, retries: int = 4, timeout: int = 40):
    if params:
        url = url + "?" + urllib.parse.urlencode(params)
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, context=CTX, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8", "ignore"))
        except Exception as e:  # noqa: BLE001
            last = e
            code = getattr(e, "code", None)
            if code == 404:
                return None
            wait = (6 + attempt * 8) if code in (429, 500, 502, 503, 504) else 2
            log(f"  retry {attempt + 1}/{retries} ({code or type(e).__name__}) wait {wait}s — {url.split('?')[0].split('/')[-1]}", ok=False)
            time.sleep(wait)
    log(f"  FAILED after {retries} tries: {last}", ok=False)
    return None


# ---------------------------------------------------------------------------
# Fetchers
# ---------------------------------------------------------------------------
def fetch_markets():
    log("Fetching Agmarknet market directory (market-district-state)…")
    d = http_get(f"{API}/market-district-state")
    if not isinstance(d, list):
        raise RuntimeError("market-district-state failed")
    rows = []
    for m in d:
        rows.append([
            int(m.get("market_id") or 0),
            (m.get("market_name") or "").strip(),
            (m.get("district_name") or "").strip(),
            canon_state(m.get("state_name") or ""),
        ])
    rows.sort(key=lambda r: (r[3], r[2], r[1]))
    log(f"  {len(rows)} reporting market yards across {len(set(r[3] for r in rows))} states/UTs")
    return rows


def fetch_filters():
    log("Fetching Agmarknet filters / date ranges…")
    f = http_get(f"{API}/daily-price-arrival/filters")
    out = {"commodities": [], "groups": [], "range": None, "notes": []}
    if not f or not f.get("data"):
        log("  filters unavailable; continuing without commodity catalogue", ok=False)
        return out
    d = f["data"]
    groups = {g["id"]: g["cmdt_grp_name"] for g in d.get("cmdt_group_data", [])}
    out["groups"] = [{"id": k, "name": v} for k, v in groups.items()]
    for c in d.get("cmdt_data", []):
        out["commodities"].append({
            "id": c["cmdt_id"], "name": c["cmdt_name"],
            "group": groups.get(c.get("cmdt_group_id"), "Other"),
        })
    out["commodities"].sort(key=lambda c: c["name"].lower())
    rd = (d.get("range_data") or [{}])[0]
    out["range"] = rd
    out["notes"] = d.get("note_data", [])
    log(f"  {len(out['commodities'])} commodities; date range: {rd.get('price', {}).get('from_date')} .. {rd.get('price', {}).get('to_date')}")
    return out


def fetch_weekly():
    log(f"Fetching last-week prices for {len(WATCHLIST)} watchlist market/crop pairs…")
    items = []
    for crop, cid, state, sid, market, mid, district in WATCHLIST:
        params = {"commodityId": cid, "includeExcel": "false", "marketId": mid, "stateId": sid}
        d = http_get(f"{API}/prices-and-arrivals/market-price/lastweek", params)
        item = {
            "crop": crop, "crop_id": cid, "state": state, "state_id": sid,
            "market": market, "market_id": mid, "district": district,
            "unit": "Rs./Quintal", "dates": [], "rows": [], "ok": False, "note": "",
        }
        if not d or not d.get("success"):
            item["note"] = (d or {}).get("message", "no data")
            items.append(item)
            time.sleep(0.6)
            continue
        cols = [c["key"] for c in d.get("columns", []) if c["key"] not in ("variety", "unitOfPrice")]
        cols.sort()
        item["dates"] = cols
        for row in d.get("data", []):
            vals = []
            for dt in cols:
                v = row.get(dt)
                if isinstance(v, (int, float)):
                    vals.append(round(float(v), 2))
                else:
                    vals.append(None)
            item["rows"].append({"variety": row.get("variety") or market, "values": vals})
            if row.get("unitOfPrice"):
                item["unit"] = row["unitOfPrice"]
        item["ok"] = bool(item["rows"])
        if not item["ok"]:
            item["note"] = "no rows"
        items.append(item)
        time.sleep(0.8)
    ok = sum(1 for i in items if i["ok"])
    log(f"  {ok}/{len(items)} watchlist pairs returned data")
    return {"updated_at": datetime.now(IST).isoformat(timespec="seconds"), "items": items}


def fetch_monthly_tomato():
    """Merge latest 3-month window into the seeded tomato monthly series."""
    log("Refreshing monthly tomato price trend (latest reported windows)…")
    state_csv = SEED / "tomato_state_monthly_2021_2026.csv"
    dist_csv = SEED / "tomato_ap_district_monthly_2021_2026.csv"
    state_monthly: dict[str, dict[str, float]] = defaultdict(dict)
    if state_csv.exists():
        with state_csv.open(newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                try:
                    state_monthly[r["state"]][f"{int(r['year']):04d}-{int(r['month']):02d}"] = float(r["price_rs_per_quintal"])
                except Exception:
                    pass
    district_monthly: dict[str, dict[str, float]] = defaultdict(dict)
    if dist_csv.exists():
        with dist_csv.open(newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                try:
                    district_monthly[r["district"]][f"{int(r['year']):04d}-{int(r['month']):02d}"] = float(r["price_rs_per_quintal"])
                except Exception:
                    pass

    today = datetime.now(IST).date()
    last = (today.replace(day=1) - timedelta(days=1))
    last_key = f"{last.year:04d}-{last.month:02d}"
    calls = []
    if last_key not in state_monthly.get("Andhra Pradesh", {}):
        calls.append((last.year, last.month))

    updated = False
    if not calls:
        log(f"  tomato monthly already includes {last_key}; skipping API refresh")
    for (y, m) in calls:
        for mode, target in (("Statewise", state_monthly), ("Districtwise", district_monthly)):
            params = {"commodity": 65, "district": 0, "export": "false", "month": m,
                      "report_mode": mode, "state": 2, "year": y}
            d = http_get(f"{API}/price-trend/wholesale-prices-monthly", params, retries=3)
            if not d or not d.get("rows"):
                continue
            for r in d["rows"]:
                name = r.get("state") if mode == "Statewise" else r.get("district")
                if not name:
                    continue
                for mm in range(1, 13):
                    for yy in (y - 1, y, y + 1):
                        key = f"prices_{datetime(2000, mm, 1).strftime('%B').lower()}_{yy}"
                        val = r.get(key)
                        if isinstance(val, (int, float)):
                            target[name][f"{yy:04d}-{mm:02d}"] = round(float(val), 2)
                            updated = True
            time.sleep(1.5)
    log(f"  monthly tomato series: {sum(len(v) for v in state_monthly.values())} state-month obs, {sum(len(v) for v in district_monthly.values())} district-month obs" + (" (merged fresh API window)" if updated else " (seed only)"))
    return state_monthly, district_monthly


# ---------------------------------------------------------------------------
# Writers
# ---------------------------------------------------------------------------
def write_csv(path: Path, header: list[str], rows) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        for r in rows:
            w.writerow(r)


def load_seed_rows(path: Path):
    if not path.exists():
        return [], []
    with path.open(newline="", encoding="utf-8") as fh:
        rd = csv.reader(fh)
        rows = list(rd)
    if not rows:
        return [], []
    return rows[0], rows[1:]


def build_states(markets_rows):
    # Agmarknet live counts
    ag_counts = Counter(r[3] for r in markets_rows)
    # PIB Feb 2026 e-NAM state filing
    hdr, rows = load_seed_rows(SEED / "enam_statewise_pib_feb2026.csv")
    pib = {}
    for r in rows:
        if not r or not r[1] or r[1].strip().lower() == "total":
            continue
        try:
            pib[canon_state(r[1])] = {
                "enam_mandis_2026": int(float(r[2])),
                "farmers": int(float(r[3])),
                "volume_mt": float(r[4]),
                "value_rs_cr": float(r[5]),
                "fund_release_rs_lakh": float(r[6]),
            }
        except Exception:
            pass
    states = []
    for name, typ in STATES_UTS:
        p = pib.get(name)
        states.append({
            "name": name, "type": typ,
            "agmarknet_yards": ag_counts.get(name, 0),
            "enam_mandis_2026": p["enam_mandis_2026"] if p else 0,
            "farmers": p["farmers"] if p else None,
            "volume_mt": p["volume_mt"] if p else None,
            "value_rs_cr": p["value_rs_cr"] if p else None,
            "fund_release_rs_lakh": p["fund_release_rs_lakh"] if p else None,
            "enam_status": "Integrated — PIB filing Feb 2026" if p else "Not integrated in Feb 2026 PIB filing",
        })
    return states


def build_enam():
    hdr, rows = load_seed_rows(SEED / "enam_mandis_2021.csv")
    out = []
    for r in rows:
        if len(r) < 7:
            continue
        state = canon_state(r[0])
        out.append({
            "state": state, "district": r[1], "mandi": r[2],
            "address": r[3], "contact": r[4],
            "commodities": [c.strip() for c in r[6].split(";") if c.strip()],
            "groups": r[5],
        })
    out.sort(key=lambda x: (x["state"], x["district"], x["mandi"]))
    return out


def _norm(s: str, strip_words: bool = False) -> str:
    s = (s or "").lower()
    if strip_words:
        for w in ["apmc", "market yard", "market", "yard", "sub yard", "subyard", "amc",
                  "krishi upaj mandi samiti", "krishi upaj mandi", "mandi samiti", "mandi",
                  "regulated", "committee"]:
            s = s.replace(w, " ")
    return re.sub(r"[^a-z0-9]", "", s)


def build_market_crops(markets_rows, enam):
    """Merge optional Agmarknet MarketwiseAll seed with e-NAM directory commodities (fuzzy match)."""
    crops = defaultdict(set)
    src = SEED / "market_commodities_agmarknet.json"
    if src.exists():
        try:
            d = json.loads(src.read_text())
            for mid, cs in (d.get("market_crops") or {}).items():
                try:
                    crops[int(mid)].update(cs)
                except Exception:
                    pass
            log(f"  Agmarknet commodity map seed: {len(d.get('market_crops') or {})} markets, window {d.get('month_window')}")
        except Exception as e:  # noqa: BLE001
            log(f"  could not read market_commodities seed: {e}", ok=False)
    by_state = defaultdict(list)
    for mid, market, district, st in markets_rows:
        by_state[st].append((mid, market, district, _norm(market), _norm(market, True)))
    matched = 0
    for m in enam:
        st = m["state"]
        cand = by_state.get(st, [])
        mn, mt = _norm(m["mandi"]), _norm(m["mandi"], True)
        dist = _norm(m["district"])
        best = []
        for mid, market, d, nn, nt in cand:
            if nn == mn or nt == mt or (len(mt) >= 5 and (mt == nt or nt.startswith(mt) or (mt.startswith(nt) and abs(len(mt) - len(nt)) <= 3))):
                best.append((mid, market, d))
        if not best and len(mt) >= 5:
            for mid, market, d, nn, nt in cand:
                if (mt in nt or nt in mt) and min(len(mt), len(nt)) >= 5:
                    best.append((mid, market, d))
        if best:
            same = [b for b in best if _norm(b[2])[:4] == dist[:4]]
            chosen = (same or best)[:1]
            matched += 1
            for b in chosen:
                for raw in m["commodities"]:
                    for part in raw.split(","):
                        part = part.strip()
                        if part:
                            crops[b[0]].add(part)
    log(f"  e-NAM directory matched to {matched}/{len(enam)} Agmarknet markets; total markets with commodities: {len(crops)}")
    return {k: sorted(v) for k, v in crops.items() if v}


def build_workbook(path: Path, markets_rows, enam, states, filters, weekly, tomato_state, tomato_district, market_crops=None):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    head_fill = PatternFill("solid", fgColor="1F4E3D")
    head_font = Font(bold=True, color="FFFFFF", size=11)
    thin = Side(style="thin", color="D9E2DC")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    def add(title, headers, rows, width_max=48, freeze_cols=1):
        ws = wb.create_sheet(title)
        ws.append(headers)
        for c in range(1, len(headers) + 1):
            cell = ws.cell(row=1, column=c)
            cell.fill = head_fill
            cell.font = head_font
            cell.alignment = Alignment(vertical="center", wrap_text=True)
            cell.border = border
        for row in rows:
            clean = []
            for v in row:
                if isinstance(v, float):
                    clean.append(round(v, 2))
                elif v is None:
                    clean.append("")
                elif isinstance(v, (dict, list)):
                    clean.append(json.dumps(v, ensure_ascii=False))
                else:
                    clean.append(v)
            ws.append(clean)
        ws.freeze_panes = ws.cell(row=2, column=1 + freeze_cols)
        for i, h in enumerate(headers, start=1):
            maxlen = len(str(h))
            for row in ws.iter_rows(min_row=2, max_row=min(ws.max_row, 400), min_col=i, max_col=i, values_only=True):
                if row[0] is not None:
                    maxlen = max(maxlen, len(str(row[0])))
            ws.column_dimensions[get_column_letter(i)].width = min(max(12, maxlen + 2), width_max)
        ws.auto_filter.ref = ws.dimensions
        return ws

    # README
    ws = wb.active
    ws.title = "README"
    now_ist = datetime.now(IST).strftime("%Y-%m-%d %H:%M IST")
    readme = [
        ("India Mandi Intelligence — data workbook", ""),
        ("Generated", now_ist),
        ("Site", "https://lolthexd.github.io/mandis/"),
        ("", ""),
        ("Sheet", "What it contains / source"),
        ("Agmarknet_Markets", f"{len(markets_rows)} reporting market yards — live Agmarknet 2.0 API /v1/market-district-state (retrieved {now_ist}); commodities column merges Agmarknet MarketwiseAll monthly reports and e-NAM 2021 directory"),
        ("ENAM_Mandis_2021", f"{len(enam)} e-NAM mandis parsed from official e-NAM Directory 20 Jul 2021 (PDF; 1,000 listed, 962 parsed) with address, phone, commodity groups & commodities"),
        ("ENAM_State_2026", "State-wise e-NAM integrated mandis, farmers, volume, value, fund release — PIB release PRID 2241414, data as on 28 Feb 2026"),
        ("State_Summary_36", "28 states + 8 UTs: live Agmarknet yard count + e-NAM Feb 2026 filing"),
        ("Watchlist_Weekly", "Last-7-day wholesale modal prices for watchlist markets — Agmarknet /prices-and-arrivals/market-price/lastweek"),
        ("Tomato_State_Monthly", "Monthly average wholesale modal price of tomato, 29 states/UTs, 2021-01..2026-11 (Rs/quintal) — Agmarknet price-trend API"),
        ("Tomato_AP_District_Monthly", "Andhra Pradesh tomato-belt districts, monthly avg Rs/quintal — Agmarknet price-trend Districtwise"),
        ("Unit_Econ_May_Jul", "Per-MT unit economics, buy early May, 10-week chilled hold, sell mid-July (AP averages)"),
        ("Unit_Econ_May_Jun", "Per-MT unit economics, buy early May, 6-week hold, sell mid-June (AP averages)"),
        ("Unit_Econ_Scenarios", "May→July storage-cost scenarios: base Rs2,000/MT/mo, local Rs1,300, cheap Rs500, with pre-cooling sensitivity"),
        ("", ""),
        ("Caveats", "Agmarknet covers reporting yards only (state AMCs regulate more). e-NAM directory is a 2021 snapshot. Prices are monthly averages unless noted; tomato is volatile and 2026 data ends Nov 2026."),
        ("Sources", "api.agmarknet.gov.in/v1 · agmarknet.gov.in · enam.gov.in · pib.gov.in (PRID 2241414; NoteId 158169)"),
    ]
    for r in readme:
        ws.append(list(r))
    ws["A1"].font = Font(bold=True, size=14, color="1F4E3D")
    ws["A5"].font = Font(bold=True)
    ws["B5"].font = Font(bold=True)
    ws.column_dimensions["A"].width = 32
    ws.column_dimensions["B"].width = 120
    for row in ws.iter_rows(min_row=1, max_row=ws.max_row, min_col=2, max_col=2):
        row[0].alignment = Alignment(wrap_text=True, vertical="top")

    # Agmarknet markets (with commodities sold)
    mc = market_crops or {}
    add("Agmarknet_Markets", ["market_id", "state_ut", "district", "market", "commodities_reported"],
        [[r[0], r[3], r[2], r[1], "; ".join(mc.get(r[0], []))] for r in markets_rows], width_max=60)
    # e-NAM mandis
    add("ENAM_Mandis_2021", ["state_ut", "district", "mandi", "address", "contact", "commodities", "commodity_groups"],
        [[m["state"], m["district"], m["mandi"], m["address"], m["contact"], "; ".join(m["commodities"]), m["groups"]] for m in enam], width_max=55)
    # e-NAM state filing
    pib_hdr, pib_rows = load_seed_rows(SEED / "enam_statewise_pib_feb2026.csv")
    add("ENAM_State_2026", ["Sr No", "State/UT", "e-NAM mandis", "Farmers registered", "Volume (MT)", "Value (Rs Cr)", "Fund release (Rs lakh)"], pib_rows, width_max=28)
    # State summary
    add("State_Summary_36", ["State/UT", "Type", "Agmarknet yards (live)", "e-NAM mandis (Feb 2026)", "Farmers registered", "Volume (MT)", "Value (Rs Cr)", "Fund release (Rs lakh)", "e-NAM status"],
        [[s["name"], s["type"], s["agmarknet_yards"], s["enam_mandis_2026"], s["farmers"], s["volume_mt"], s["value_rs_cr"], s["fund_release_rs_lakh"], s["enam_status"]] for s in states], width_max=36)
    # Watchlist weekly
    wl_rows = []
    for it in weekly.get("items", []):
        for row in it.get("rows", []):
            wl_rows.append([it["crop"], it["state"], it["market"], row["variety"], it["unit"]] + [row["values"][i] if i < len(row["values"]) else "" for i in range(len(it.get("dates", [])))])
    dates = []
    for it in weekly.get("items", []):
        if len(it.get("dates", [])) > len(dates):
            dates = it["dates"]
    add("Watchlist_Weekly", ["Crop", "State", "Market", "Variety", "Unit"] + dates, wl_rows, width_max=26)
    # monthly pivots
    all_months = sorted({k for v in tomato_state.values() for k in v})
    add("Tomato_State_Monthly", ["State/UT"] + all_months,
        [[st] + [tomato_state[st].get(mm, "") for mm in all_months] for st in sorted(tomato_state)], width_max=12)
    add("Tomato_AP_District_Monthly", ["District"] + all_months,
        [[d] + [tomato_district[d].get(mm, "") for mm in all_months] for d in sorted(tomato_district)], width_max=12)
    # unit economics seeds
    for sheet, fn in [("Unit_Econ_May_Jul", "unit_economics_may_to_july_AP.csv"),
                      ("Unit_Econ_May_Jun", "unit_economics_may_to_june_AP.csv"),
                      ("Unit_Econ_Scenarios", "unit_economics_scenarios_AP.csv")]:
        h, rws = load_seed_rows(SEED / fn)
        add(sheet, h, rws, width_max=26)

    wb.save(path)


def main():
    export_dir = None
    if "--export-dir" in sys.argv:
        export_dir = Path(sys.argv[sys.argv.index("--export-dir") + 1])
        export_dir.mkdir(parents=True, exist_ok=True)

    started = datetime.now(IST)
    markets_rows = fetch_markets()
    filters = fetch_filters()
    weekly = fetch_weekly()
    tomato_state, tomato_district = fetch_monthly_tomato()
    states = build_states(markets_rows)
    enam = build_enam()
    market_crops = build_market_crops(markets_rows, enam)

    # ---- JSON for site ----
    (DATA / "markets.json").write_text(json.dumps({
        "fields": ["id", "market", "district", "state"],
        "rows": markets_rows,
    }, ensure_ascii=False, separators=(",", ":")))
    (DATA / "enam.json").write_text(json.dumps(enam, ensure_ascii=False, separators=(",", ":")))
    (DATA / "market_commodities.json").write_text(json.dumps({str(k): v for k, v in market_crops.items()}, ensure_ascii=False, separators=(",", ":")))
    (DATA / "states.json").write_text(json.dumps(states, ensure_ascii=False))
    (DATA / "commodities.json").write_text(json.dumps(filters["commodities"], ensure_ascii=False, separators=(",", ":")))
    (DATA / "weekly.json").write_text(json.dumps(weekly, ensure_ascii=False))
    (DATA / "tomato.json").write_text(json.dumps({
        "state_monthly": tomato_state,
        "ap_districts": tomato_district,
    }, ensure_ascii=False))

    # ---- CSV downloads ----
    write_csv(DOWN / "agmarknet_markets.csv", ["market_id", "state_ut", "district", "market", "commodities_reported"],
              [[r[0], r[3], r[2], r[1], "; ".join(market_crops.get(r[0], []))] for r in markets_rows])
    write_csv(DOWN / "enam_mandis.csv", ["state_ut", "district", "mandi", "address", "contact", "commodities", "commodity_groups"],
              [[m["state"], m["district"], m["mandi"], m["address"], m["contact"], "; ".join(m["commodities"]), m["groups"]] for m in enam])
    shutil.copy(SEED / "enam_statewise_pib_feb2026.csv", DOWN / "enam_statewise_pib_feb2026.csv")
    write_csv(DOWN / "state_summary_36.csv",
              ["state_ut", "type", "agmarknet_yards_live", "enam_mandis_feb2026", "farmers_registered", "volume_mt", "value_rs_cr", "fund_release_rs_lakh", "enam_status"],
              [[s["name"], s["type"], s["agmarknet_yards"], s["enam_mandis_2026"], s["farmers"], s["volume_mt"], s["value_rs_cr"], s["fund_release_rs_lakh"], s["enam_status"]] for s in states])
    all_months = sorted({k for v in tomato_state.values() for k in v})
    write_csv(DOWN / "tomato_state_monthly_long.csv", ["state", "year", "month", "price_rs_per_quintal"],
              [[st, int(mm[:4]), int(mm[5:]), tomato_state[st][mm]] for st in sorted(tomato_state) for mm in sorted(tomato_state[st])])
    write_csv(DOWN / "tomato_ap_district_monthly_long.csv", ["district", "year", "month", "price_rs_per_quintal"],
              [[d, int(mm[:4]), int(mm[5:]), tomato_district[d][mm]] for d in sorted(tomato_district) for mm in sorted(tomato_district[d])])
    for fn in ["unit_economics_may_to_july_AP.csv", "unit_economics_may_to_june_AP.csv", "unit_economics_scenarios_AP.csv"]:
        shutil.copy(SEED / fn, DOWN / fn)
    # weekly long CSV
    wl_header = ["crop", "state", "market", "variety", "unit", "latest_date", "latest_price"] + (["d_" + d for d in max((i.get("dates", []) for i in weekly.get("items", [])), key=len)] if weekly.get("items") else [])
    wl_csv = []
    for it in weekly.get("items", []):
        for row in it.get("rows", []):
            last_val = next((v for v in reversed(row["values"]) if v is not None), None)
            wl_csv.append([it["crop"], it["state"], it["market"], row["variety"], it["unit"], it["dates"][-1] if it["dates"] else "", last_val] + row["values"])
    write_csv(DOWN / "watchlist_weekly_prices.csv", wl_header, wl_csv)

    # ---- XLSX ----
    log("Building Excel workbook…")
    xlsx_path = DOWN / "india_mandi_intelligence.xlsx"
    build_workbook(xlsx_path, markets_rows, enam, states, filters, weekly, tomato_state, tomato_district, market_crops)
    log(f"  workbook saved ({xlsx_path.stat().st_size / 1024:.0f} KB)")

    # ---- downloads manifest + meta ----
    downloads = [
        ("india_mandi_intelligence.xlsx", "Excel workbook — all sheets"),
        ("agmarknet_markets.csv", "All Agmarknet reporting market yards + commodities reported"),
        ("enam_mandis.csv", "e-NAM directory 2021 (962 mandis: address, phone, commodities)"),
        ("enam_statewise_pib_feb2026.csv", "State-wise e-NAM integration — PIB Feb 2026"),
        ("state_summary_36.csv", "28 states + 8 UTs summary (Agmarknet live + e-NAM Feb 2026)"),
        ("tomato_state_monthly_long.csv", "Tomato monthly average wholesale price by state (Rs/quintal)"),
        ("tomato_ap_district_monthly_long.csv", "Tomato monthly average price, AP belt districts"),
        ("unit_economics_may_to_july_AP.csv", "May→mid-July 10-week tomato storage unit economics"),
        ("unit_economics_may_to_june_AP.csv", "May→mid-June tomato storage unit economics"),
        ("unit_economics_scenarios_AP.csv", "Storage-cost scenario matrix"),
        ("watchlist_weekly_prices.csv", "Last-7-day prices for watchlist markets"),
    ]
    now_ist = datetime.now(IST)
    meta = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "generated_at_ist": now_ist.strftime("%d %b %Y, %I:%M %p IST"),
        "agmarknet_markets": len(markets_rows),
        "agmarknet_states_ut": len(set(r[3] for r in markets_rows)),
        "agmarknet_commodities": len(filters["commodities"]),
        "agmarknet_price_range": (filters.get("range") or {}).get("price", {}),
        "enam_directory_records": len(enam),
        "markets_with_commodities": len(market_crops),
        "enam_mandis_feb2026": 1656,
        "enam_states_ut_feb2026": 27,
        "enam_farmers": 18001876,
        "enam_traders": 272000,
        "enam_fpos": 4724,
        "watchlist_pairs": len(weekly.get("items", [])),
        "watchlist_ok": sum(1 for i in weekly.get("items", []) if i.get("ok")),
        "tomato_last_month": all_months[-1] if all_months else "",
        "tomato_months": len(all_months),
        "downloads": [{"file": f, "label": l, "size": (DOWN / f).stat().st_size if (DOWN / f).exists() else 0} for f, l in downloads],
        "sources": [
            {"name": "Agmarknet 2.0 (DMI, DA&FW)", "url": "https://agmarknet.gov.in/", "note": "market directory, daily/weekly prices, monthly trends — public API"},
            {"name": "e-NAM portal (SFAC, DA&FW)", "url": "https://enam.gov.in/web/", "note": "online trading platform; directory 2021 PDF snapshot bundled in seed/"},
            {"name": "PIB — e-NAM state-wise (PRID 2241414)", "url": "https://pib.gov.in/PressReleasePage.aspx?PRID=2241414", "note": "state-wise integrated mandis / farmers / volume / value, data as on 28 Feb 2026"},
            {"name": "PIB explainer — e-NAM (13 Apr 2026)", "url": "https://www.pib.gov.in/PressNoteDetails.aspx?NoteId=158169&ModuleId=3&lang=2", "note": "1,656 mandis, 23 states + 4 UTs, 1.80 cr farmers"},
        ],
        "status": STATUS,
        "duration_s": round((datetime.now(IST) - started).total_seconds(), 1),
    }
    (DATA / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))

    if export_dir:
        for f in ["agmarknet_markets.csv", "enam_mandis.csv", "enam_statewise_pib_feb2026.csv", "state_summary_36.csv",
                  "tomato_state_monthly_long.csv", "tomato_ap_district_monthly_long.csv",
                  "unit_economics_may_to_july_AP.csv", "unit_economics_may_to_june_AP.csv",
                  "unit_economics_scenarios_AP.csv", "watchlist_weekly_prices.csv", "india_mandi_intelligence.xlsx"]:
            shutil.copy(DOWN / f, export_dir / f)
        # wide pivot CSVs for the research folder
        write_csv(export_dir / "tomato_state_monthly_pivot.csv", ["state"] + all_months,
                  [[st] + [tomato_state[st].get(mm, "") for mm in all_months] for st in sorted(tomato_state)])
        write_csv(export_dir / "tomato_ap_district_monthly_pivot.csv", ["district"] + all_months,
                  [[d] + [tomato_district[d].get(mm, "") for mm in all_months] for d in sorted(tomato_district)])

    log(f"Done in {meta['duration_s']}s — {len(markets_rows)} yards, {len(enam)} e-NAM records, {meta['watchlist_ok']}/{meta['watchlist_pairs']} weekly watchlist ok")
    print(json.dumps({"ok": True, "generated_at": meta["generated_at_ist"], "markets": len(markets_rows), "enam": len(enam)}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc()
        # write failure meta if possible so site shows the issue instead of going stale silently
        try:
            (DATA / "meta_error.json").write_text(json.dumps({
                "failed_at_ist": datetime.now(IST).strftime("%d %b %Y, %I:%M %p IST"),
                "error": str(exc), "status": STATUS,
            }, ensure_ascii=False, indent=1))
        except Exception:
            pass
        sys.exit(1)
