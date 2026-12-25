#!/usr/bin/env python3
"""Road closures and bad-weather notices in Catalonia, from the Servei Català de Trànsit open data.

The feed does not allow browsers to read it, so .github/workflows/traffic.yml runs this every half hour
and publishes the result in the branch "live". Ordinary roadworks and traffic jams are left out.
Usage: update_traffic.py OUTPUT
"""
import json
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html import unescape

URL = "https://www.gencat.cat/transit/opendata/incidenciesGML.xml"
WEATHER = re.compile(r"cadenes|\bneu\b|nevada|\bgel\b|glaç|inunda|esllavissa|despreniment", re.I)


def fetch():
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(URL, headers={"User-Agent": "FedeMap (github.com/Poru-Kun99/birdmap)"}), timeout=60) as r:
                stamp = r.headers.get("Last-Modified")
                when = parsedate_to_datetime(stamp) if stamp else datetime.now(timezone.utc)
                return when.astimezone(timezone.utc), r.read().decode("utf-8", "replace")
        except Exception as err:
            print("failed:", err)
            time.sleep(15)
    sys.exit("No answer; the previous file is kept")


def main():
    when, text = fetch()
    if "FeatureCollection" not in text:
        sys.exit("Unexpected answer; the previous file is kept")
    items, total = [], 0
    for block in text.split("<gml:featureMember>")[1:]:
        total += 1
        f = {k: unescape(v).strip() for k, v in re.findall(r"<cite:(\w+)>([^<]*)</cite", block)}
        point = re.search(r">\s*(-?[\d.]+),(-?[\d.]+)\s*<", block)
        if not point:
            continue
        words = " ".join([f.get("descripcio", ""), f.get("causa", ""), f.get("cap_a", "")])
        cut = bool(re.search(r"calçada tallada|carretera tallada|via tallada|port tancat", words, re.I))
        weather = f.get("tipus") == "5" or bool(WEATHER.search(words))
        if cut or weather:
            items.append({"lat": round(float(point[2]), 5), "lng": round(float(point[1]), 5), "road": f.get("carretera", ""),
                          "a": f.get("pk_inici", ""), "b": f.get("pk_fi", ""), "cut": int(cut), "wx": int(weather),
                          "why": f.get("causa", ""), "what": f.get("descripcio", ""), "note": f.get("cap_a", ""), "way": f.get("sentit", "")})
    print(when.isoformat(), total, "in the feed,", len(items), "kept,", sum(i["cut"] for i in items), "closures")
    with open(sys.argv[1], "w", encoding="utf-8") as out:
        json.dump({"t": when.strftime("%Y-%m-%dT%H:%M:%SZ"), "items": items}, out, ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    main()
