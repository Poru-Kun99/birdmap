"""Download Catalonia motorhome areas, campsites, dump stations and bird hides
from OpenStreetMap (Overpass API) and write a compact JSON file for BirdMap.

Run weekly by .github/workflows/update-osm.yml. Keeps the previous file if
every Overpass mirror fails, so the app never loses its data.
"""
import json
import socket
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

MIRRORS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]
ROUNDS = 4          # Overpass is often overloaded: retry all mirrors a few times
WAIT_SECONDS = 60
# Bounding box around Catalonia (south, west, north, east). A plain bbox works on every
# Overpass mirror, unlike area queries, and matches the bbox the app checks.
BBOX = "40.5,0.15,42.9,3.35"
QUERY = f"""[out:json][timeout:180][bbox:{BBOX}];
(
  nwr["tourism"="caravan_site"];
  nwr["amenity"="parking"]["motorhome"~"yes|designated"];
  nwr["amenity"="sanitary_dump_station"];
  nwr["leisure"="bird_hide"];
  nwr["tourism"="camp_site"]["caravans"="yes"];
);
out center tags;"""

# GitHub runners have no IPv6 route: force IPv4 lookups so overpass-api.de is reachable
_getaddrinfo = socket.getaddrinfo
socket.getaddrinfo = lambda host, port, family=0, *a, **k: _getaddrinfo(host, port, socket.AF_INET, *a, **k)
KEEP_TAGS = {
    "name", "fee", "charge", "capacity", "drinking_water", "water_point",
    "sanitary_dump_station", "toilets", "shower", "power_supply", "maxstay",
    "opening_hours", "website", "wheelchair", "access", "motorhome", "caravans",
    "tourism", "amenity", "leisure", "shelter_type", "phone",
}
OUT = "data/osm-catalonia.json"


def classify(tags):
    """Same rules as classify() in index.html."""
    if tags.get("leisure") == "bird_hide":
        return "hide"
    if tags.get("amenity") == "sanitary_dump_station":
        return "dump"
    if tags.get("tourism") == "camp_site":
        return "camp"
    if tags.get("tourism") == "caravan_site" or tags.get("amenity") == "parking":
        return "van"
    return None


def fetch(query=QUERY):
    body = urllib.parse.urlencode({"data": query}).encode()
    for attempt in range(ROUNDS):
        if attempt:
            time.sleep(WAIT_SECONDS)
        for url in MIRRORS:
            try:
                req = urllib.request.Request(url, data=body, headers={"User-Agent": "BirdMap personal app (GitHub Action)"})
                with urllib.request.urlopen(req, timeout=400) as r:
                    text = r.read().decode("utf-8")
                if text.lstrip().startswith("{"):
                    return json.loads(text)["elements"]
                print(f"{url}: non-JSON answer: {text[:200]!r}", file=sys.stderr)
            except Exception as e:  # noqa: BLE001 - try the next mirror
                print(f"{url}: {e}", file=sys.stderr)
    return None


def main():
    elements = fetch()
    if not elements:
        print("All mirrors failed; keeping previous data", file=sys.stderr)
        return
    items = []
    for e in elements:
        tags = e.get("tags", {})
        for k in ("phone", "website"):
            if not tags.get(k) and tags.get("contact:" + k):
                tags[k] = tags["contact:" + k]
        if not tags.get("phone") and tags.get("contact:mobile"):
            tags["phone"] = tags["contact:mobile"]
        kind = classify(tags)
        lat = e.get("lat", e.get("center", {}).get("lat"))
        lng = e.get("lon", e.get("center", {}).get("lon"))
        if not kind or lat is None:
            continue
        items.append({
            "id": f"{e['type']}/{e['id']}",
            "kind": kind,
            "lat": round(lat, 6),
            "lng": round(lng, 6),
            "name": tags.get("name", ""),
            "tags": {k: v for k, v in tags.items() if k in KEEP_TAGS},
        })
    items.sort(key=lambda x: x["id"])
    out = {"updated": datetime.now(timezone.utc).strftime("%Y-%m-%d"), "bbox": [40.5, 0.15, 42.9, 3.35], "items": items}
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print(f"Wrote {len(items)} items to {OUT}")


if __name__ == "__main__":
    main()
