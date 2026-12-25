"""Download everyday services in Catalonia (supermarkets, pharmacies, medical centres and laundries)
from OpenStreetMap into data/services-catalonia.json. Run weekly by .github/workflows/update-osm.yml.

Compact rows: [kind, lat, lng, name, opening hours, phone]; kinds: s, f, m (h = hospital), l.
"""
import json
import sys
from datetime import datetime, timezone

from update_osm import BBOX, fetch

QUERY = f"""[out:json][timeout:300][bbox:{BBOX}];
(
  nwr["shop"="supermarket"];
  nwr["amenity"="pharmacy"];
  nwr["amenity"~"^(hospital|clinic)$"];
  nwr["healthcare"="centre"];
  nwr["shop"="laundry"];
);
out center tags;"""
PUBLIC = ("cap ", "centre d'atenció", "centre d’atenció", "consultori", "centro de salud", "ambulatori", "hospital", "cuap", "centre de salut", "centre mèdic municipal")


def kind(t):
    if any(k.startswith(("disused", "abandoned", "was:")) for k in t) or t.get("access") in ("private", "no"):
        return None
    if t.get("shop") == "supermarket":
        return "s"
    if t.get("shop") == "laundry":
        # Dry cleaners are of no use on a trip: only self-service ones, or those that do not say
        return None if t.get("self_service") == "no" or t.get("dry_cleaning") == "only" else "l"
    if t.get("amenity") == "pharmacy":
        return "f"
    name = t.get("name", "").lower()
    if t.get("amenity") == "hospital":
        return "h" if t.get("emergency") == "yes" or name.startswith("hospital") else None
    # Private practices (dentists, aesthetics...) are left out: only the public health centres
    return "m" if name.startswith(PUBLIC) or t.get("operator:type") in ("public", "government") else None


def main():
    elements = fetch(QUERY)
    if not elements:
        print("All mirrors failed; keeping previous data", file=sys.stderr)
        return
    rows = []
    for e in elements:
        t = e.get("tags", {})
        k = kind(t)
        lat, lng = e.get("lat", e.get("center", {}).get("lat")), e.get("lon", e.get("center", {}).get("lon"))
        if not k or lat is None:
            continue
        phone = (t.get("phone") or t.get("contact:phone") or "").split(";")[0].strip()
        rows.append([k, round(lat, 5), round(lng, 5), t.get("name") or t.get("brand") or "", t.get("opening_hours", "")[:120], phone])
    count = {k: sum(r[0] == k for r in rows) for k in "sfmhl"}
    print(count)
    if count["s"] < 500 or count["f"] < 500:
        print("Too few results; keeping previous data", file=sys.stderr)
        return
    rows.sort()
    with open("data/services-catalonia.json", "w", encoding="utf-8") as f:
        json.dump({"updated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "items": rows}, f, ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    main()
