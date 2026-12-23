"""Download road stops in Catalonia that a motorhome can probably use from OpenStreetMap
(Overpass API) and write data/stops-catalonia.json for FedeMap: service areas, rest areas
and petrol stations next to main roads.

Run weekly by .github/workflows/update-osm.yml. The file is only replaced when every
tile was downloaded, so the app never loses its data.
"""
import json
import sys
from datetime import datetime, timezone

from update_osm import fetch
from update_places import EAST, NORTH, SOUTH, WEST, YES, number, write

ROADS = "motorway|motorway_link|trunk|trunk_link|primary|secondary"
KEEP = {"opening_hours", "phone", "website", "toilets", "shop", "drinking_water", "compressed_air",
        "fuel:lpg", "hgv", "restaurant", "fast_food", "picnic_table", "self_service", "motorhome"}


def query(s, w, n, e):
    return f"""[out:json][timeout:300][bbox:{s},{w},{n},{e}];
way["highway"~"^({ROADS})$"]->.roads;
(
  nwr["amenity"="fuel"](around.roads:70);
  nwr["highway"~"^(services|rest_area)$"];
);
out center tags;"""


def stop(x):
    t = x.get("tags", {})
    if t.get("access") in ("private", "no", "permit") or t.get("motorhome") == "no" or t.get("caravan") == "no":
        return None
    if any(k.startswith(("disused", "abandoned", "was:")) for k in t):
        return None
    if any((n := number(t.get(k))) is not None and n < least for k, least in (("maxheight", 3.2), ("maxlength", 7), ("maxweight", 3.5))):
        return None
    lat, lng = x.get("lat", x.get("center", {}).get("lat")), x.get("lon", x.get("center", {}).get("lon"))
    if lat is None:
        return None
    kind = {"services": "services", "rest_area": "rest"}.get(t.get("highway"), "fuel")
    # Lorries fit: a motorhome fits too
    lorry = any(t.get(k) in YES for k in ("hgv", "fuel:HGV_diesel", "fuel:diesel:hgv", "motorhome", "caravan"))
    return {"id": f"{x['type'][0]}{x['id']}", "d": kind, "g": 2 if lorry or kind != "fuel" else 1,
            "lat": round(lat, 5), "lng": round(lng, 5),
            "name": t.get("name") or t.get("brand") or t.get("operator") or "",
            "t": {k: v[:200] for k, v in t.items() if k in KEEP}}


def main():
    ml, mg, seen = (SOUTH + NORTH) / 2, (WEST + EAST) / 2, {}
    for tile in ((SOUTH, WEST, ml, mg), (SOUTH, mg, ml, EAST), (ml, WEST, NORTH, mg), (ml, mg, NORTH, EAST)):
        part = fetch(query(*tile))
        if part is None:
            print("Stops download failed; keeping previous data", file=sys.stderr)
            return
        for x in part:
            if item := stop(x):
                seen[item["id"]] = item
    items = sorted(seen.values(), key=lambda i: i["id"])
    if not items:
        return
    write("data/stops-catalonia.json", {"updated": datetime.now(timezone.utc).strftime("%Y-%m-%d"), "items": items})
    print("Stops:", {k: sum(i["d"] == k for i in items) for k in ("services", "rest", "fuel")}, "lorry-size fuel:", sum(i["d"] == "fuel" and i["g"] == 2 for i in items))


if __name__ == "__main__":
    main()
