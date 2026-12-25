#!/usr/bin/env python3
"""Daily diesel prices and opening hours for the petrol stations the app shows.

The figures are the official ones (Ministry for the Ecological Transition, Geoportal de Gasolineras).
The Ministry's own servers refuse GitHub since December 2026, so they are read from two open copies:
  1. github.com/PabloTheBlink/datos-abiertos-espana (CC BY 4.0): price and opening hours
  2. preciosgasolina.es/datos (CC BY 4.0): price and whether it opens 24 h
Writes data/fuel-prices.json: {"date": day of the prices, "items": {stop id: [diesel price or null, hours]}}
"""
import csv
import datetime
import io
import json
import math
import os
import re
import sys
import unicodedata
import urllib.request

MAX_M = 120      # a station further away than this is a different one
MAX_AGE = 3      # days; older prices are worse than the other source


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "FedeMap (github.com/Poru-Kun99/birdmap)"})
    with urllib.request.urlopen(req, timeout=90) as r:
        return r.read().decode("utf-8-sig")


def num(text):
    try:
        return float(str(text).replace(",", ".")) or None
    except ValueError:
        return None


def read_pablo():
    rows, days = [], []
    for r in csv.DictReader(io.StringIO(fetch("https://raw.githubusercontent.com/PabloTheBlink/datos-abiertos-espana/main/gasolineras/gasolineras.csv"))):
        rows.append((num(r["latitude"]), num(r["longitude"]), num(r["price_diesel_a"]), (r["horario"] or "").strip(), brand(r["brand_title"])))
        m = re.match(r"(\d+)/(\d+)/(\d{4})", r["source_updated_at"] or "")
        if m:
            days.append("%s-%02d-%02d" % (m[3], int(m[2]), int(m[1])))
    return max(days), rows


def read_preciosgasolina():
    text = fetch("https://preciosgasolina.es/datos/gasolineras-hoy.csv")
    day = re.search(r"\d{4}-\d\d-\d\d", text)[0]
    lines = "\n".join(x for x in text.splitlines() if not x.startswith("#"))
    return day, [(num(r["latitud"]), num(r["longitud"]), num(r["gasoleo_a_eur_l"]), "L-D: 24H" if r["abierta_24h"] == "si" else "", brand(r["marca"]))
                 for r in csv.DictReader(io.StringIO(lines))]


BRANDS = ["repsol", "cepsa", "bp", "galp", "shell", "petronor", "esclat", "bonarea", "plenergy", "ballenoil", "petroprix", "petromiralles", "avia", "carrefour", "eroski", "q8", "meroil", "campsa"]


def brand(name):
    name = unicodedata.normalize("NFD", name or "").encode("ascii", "ignore").decode().lower()
    name = name.replace("moeve", "cepsa").replace("plenoil", "plenergy").replace("bon area", "bonarea")
    return next((b for b in BRANDS if re.search(r"\b%s\b" % b, name)), "")


def metres(a, b, c, d):
    return math.hypot((a - c) * 111320, (b - d) * 111320 * math.cos(math.radians(a)))


def main():
    best = None
    for read in (read_pablo, read_preciosgasolina):
        try:
            day, rows = read()
            rows = [r for r in rows if r[0] and r[1] and 40.4 < r[0] < 43 and 0.1 < r[1] < 3.4]
            print(read.__name__, day, len(rows))
            if len(rows) < 500:
                continue
            if not best or day > best[0]:
                best = (day, rows)
            if (datetime.date.today() - datetime.date.fromisoformat(day)).days <= MAX_AGE:
                break
        except Exception as err:
            print(read.__name__, "failed:", err)
    if not best:
        sys.exit("No source answered; the previous file is kept")
    day, rows = best
    pairs = []
    for s in json.load(open("data/stops-catalonia.json", encoding="utf-8"))["items"]:
        if s["d"] != "fuel":
            continue
        for i, r in enumerate(rows):
            if abs(r[0] - s["lat"]) < 0.0015 and abs(r[1] - s["lng"]) < 0.002:
                m = metres(s["lat"], s["lng"], r[0], r[1])
                mine = brand(s.get("name"))
                clash = mine and r[4] and mine != r[4]  # two brands on the same junction, or a recent rebrand
                if m <= (30 if clash else MAX_M):
                    pairs.append((m, str(s["id"]), i))
    out, used = {}, set()
    for m, sid, i in sorted(pairs):  # closest pairs first, each station used once
        if sid not in out and i not in used:
            used.add(i)
            # "Mondays only" is a typing error at the source, not a timetable
            out[sid] = [rows[i][2], "" if re.fullmatch(r"L: [^;]*", rows[i][3]) else rows[i][3]]
    print(len(out), "matched,", sum(v[0] is not None for v in out.values()), "with diesel")
    if len(out) < 300:
        sys.exit("Too few matches; the previous file is kept")
    with open("data/fuel-prices.json", "w", encoding="utf-8") as f:
        json.dump({"date": day, "items": out}, f, ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    main()
