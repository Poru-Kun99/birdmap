#!/usr/bin/env python3
"""Daily diesel prices and opening hours for the petrol stations the app shows.

Source: Ministry for the Ecological Transition, "Geoportal Gasolineras" open data (CC BY 4.0).
Writes data/fuel-prices.json: {"date": "YYYY-MM-DD", "items": {stop id: [diesel A price or null, hours]}}
"""
import datetime
import json
import math
import os
import re
import sys
import time
import unicodedata
import urllib.request

import xlrd

# The old REST service answers 503 since December 2026 and its new host refuses GitHub's servers.
# This file is the official one behind the Geoportal and is rebuilt every hour.
URLS = ["https://geoportalgasolineras.es/resources/files/preciosEESS_es.xls",
        "https://www.geoportalgasolineras.es/resources/files/preciosEESS_es.xls"]
HEADERS = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/130.0 Safari/537.36"}
MAX_M = 120  # a station further away than this is a different one


def download():
    for _ in range(3):
        for url in URLS:
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=90) as r:
                    return xlrd.open_workbook(file_contents=r.read()).sheet_by_index(0)
            except Exception as err:
                print(url, "failed:", err)
        time.sleep(20)
    sys.exit("No answer from the Geoportal; the previous file is kept")


def plain(text):
    text = unicodedata.normalize("NFD", str(text)).encode("ascii", "ignore").decode()
    return " ".join(text.lower().split())


def num(text):
    try:
        return float(str(text).replace(",", ".")) or None
    except ValueError:
        return None


def metres(a, b, c, d):
    return math.hypot((a - c) * 111320, (b - d) * 111320 * math.cos(math.radians(a)))


def main():
    sheet = download()
    head = next(i for i in range(20) if any(plain(v) == "latitud" for v in sheet.row_values(i)))
    names = [plain(v) for v in sheet.row_values(head)]
    print(names)
    col = {k: names.index(k) for k in ("latitud", "longitud", "precio gasoleo a", "horario", "tipo venta", "toma de datos")}
    rows, days = [], []
    for i in range(head + 1, sheet.nrows):
        v = sheet.row_values(i)
        lat, lng = num(v[col["latitud"]]), num(v[col["longitud"]])
        if lat is None or lng is None or not (40.4 < lat < 43 and 0.1 < lng < 3.4):
            continue
        if str(v[col["tipo venta"]]).strip() == "R":  # members only
            continue
        taken = str(v[col["toma de datos"]])
        found = re.search(r"(\d{2})/(\d{2})/(\d{4})", taken)
        if found:
            days.append("-".join(reversed(found.groups())))
        rows.append((lat, lng, num(v[col["precio gasoleo a"]]), str(v[col["horario"]]).strip()))
    print("sample:", rows[:2], days[:2])
    if len(rows) < 500:
        sys.exit("Only %d stations; the previous file is kept" % len(rows))
    stops = json.load(open("data/stops-catalonia.json", encoding="utf-8"))["items"]
    pairs = []
    for s in stops:
        if s["d"] != "fuel":
            continue
        for i, r in enumerate(rows):
            if abs(r[0] - s["lat"]) < 0.0015 and abs(r[1] - s["lng"]) < 0.002:
                m = metres(s["lat"], s["lng"], r[0], r[1])
                if m <= MAX_M:
                    pairs.append((m, str(s["id"]), i))
    out, used = {}, set()
    for m, sid, i in sorted(pairs):  # closest pairs first, each station used once
        if sid not in out and i not in used:
            used.add(i)
            out[sid] = [rows[i][2], rows[i][3]]
    today = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    day = min(max(days, default=today), today)
    print(day, len(rows), "stations,", len(out), "matched,", sum(v[0] is not None for v in out.values()), "with diesel")
    with open("data/fuel-prices.json", "w", encoding="utf-8") as f:
        json.dump({"date": day, "items": out}, f, ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    main()
