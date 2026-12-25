#!/usr/bin/env python3
"""Daily diesel prices and opening hours for the petrol stations the app shows.

Source: Ministry for the Ecological Transition, "Geoportal Gasolineras" open data (CC BY 4.0).
Writes data/fuel-prices.json: {"date": "YYYY-MM-DD", "items": {stop id: [diesel A price or null, hours]}}
"""
import datetime
import json
import math
import os
import sys
import time
import urllib.request

HOSTS = ["https://sedeaplicaciones.minetur.gob.es", "https://energia.serviciosmin.gob.es"]
PATH = "/ServiciosRESTCarburantes/PreciosCarburantes/EstacionesTerrestres/FiltroCCAA/09"
HEADERS = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/130.0 Safari/537.36",
           "Accept": "application/json", "Origin": "https://poru-kun99.github.io"}
MAX_M = 120  # a station further away than this is a different one


def download():
    for attempt in range(3):
        for host in HOSTS:
            try:
                with urllib.request.urlopen(urllib.request.Request(host + PATH, headers=HEADERS), timeout=90) as r:
                    print(host, r.status, "CORS:", r.headers.get("Access-Control-Allow-Origin"))
                    return json.loads(r.read().decode("utf-8-sig"))
            except Exception as err:
                print(host, "failed:", err)
        time.sleep(20)
    sys.exit("No answer from the Ministry; the previous file is kept")


def num(text):
    try:
        return float((text or "").replace(",", "."))
    except ValueError:
        return None


def metres(a, b, c, d):
    return math.hypot((a - c) * 111320, (b - d) * 111320 * math.cos(math.radians(a)))


def main():
    raw = download()
    rows = []
    for e in raw.get("ListaEESSPrecio", []):
        lat, lng = num(e.get("Latitud")), num(e.get("Longitud (WGS84)"))
        if lat is None or lng is None or e.get("Tipo Venta") == "R":  # R = members only
            continue
        rows.append((lat, lng, num(e.get("Precio Gasoleo A")), (e.get("Horario") or "").strip()))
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
    day = datetime.datetime.strptime(raw["Fecha"].split()[0], "%d/%m/%Y").date().isoformat()
    print(day, len(rows), "stations,", len(out), "matched,", sum(v[0] is not None for v in out.values()), "with diesel")
    with open("data/fuel-prices.json", "w", encoding="utf-8") as f:
        json.dump({"date": day, "items": out}, f, ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    main()
