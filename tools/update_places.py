"""Download places of interest and motorhome-friendly car parks in Catalonia from
OpenStreetMap (Overpass API) and write two compact JSON files for FedeMap:

- data/places-catalonia.json   local food, crafts and curious shops, museums, gardens,
                               and viewpoints that have a car park next to them
- data/parking-catalonia.json  open-air public car parks where a motorhome probably fits

Run weekly by .github/workflows/update-osm.yml. A file is only replaced when its
download succeeded, so the app never loses its data.
"""
import json
import math
import sys
from datetime import datetime, timezone

from update_osm import fetch

SOUTH, WEST, NORTH, EAST = 40.5, 0.15, 42.9, 3.35
BBOX = f"{SOUTH},{WEST},{NORTH},{EAST}"

# ---------------------------------------------------------------- places
FOOD_SHOPS = {"farm", "cheese", "deli", "wine", "honey", "olive_oil", "oil", "chocolate", "pastry",
              "spices", "tea", "coffee", "pasta", "nuts", "dairy", "ice_cream", "brewing_supplies"}
FOOD_CRAFTS = {"winery", "brewery", "distillery", "oil_mill", "beekeeper", "cheese_maker", "confectionery", "cidery"}
SHOPS = {"antiques", "art", "craft", "pottery", "herbalist", "books", "second_hand", "candles", "wool",
         "leather", "collector", "musical_instrument", "frame", "vintage", "basketry", "glass", "handicraft"}
CRAFTS = {"pottery", "basket_maker", "glassblower", "handicraft", "leather", "weaver", "bookbinder",
          "jeweller", "luthier", "sculptor", "candlemaker", "blacksmith", "clockmaker", "saddler", "atelier"}
PLACES_QUERY = f"""[out:json][timeout:300][bbox:{BBOX}];
(
  nwr["shop"~"^({'|'.join(sorted(FOOD_SHOPS | SHOPS))})$"]["name"];
  nwr["craft"~"^({'|'.join(sorted(FOOD_CRAFTS | CRAFTS))})$"]["name"];
  nwr["amenity"="marketplace"]["name"];
  nwr["tourism"~"^(museum|gallery|viewpoint)$"]["name"];
  nwr["leisure"="garden"]["name"]["garden:type"];
  nwr["leisure"="garden"]["name"]["tourism"];
);
out center tags;"""
KEEP = {"opening_hours", "website", "phone", "wheelchair", "description", "description:es", "description:ca",
        "addr:street", "addr:housenumber", "addr:city", "produce", "fee", "wikidata"}


def place_kind(t):
    """Return (group, detail) for a place, or None to skip it."""
    if t.get("brand") or t.get("brand:wikidata"):
        return None  # chains are not local shops
    if any(k.startswith(("disused", "abandoned", "was:")) for k in t) or t.get("access") in ("private", "no"):
        return None
    shop, craft = t.get("shop"), t.get("craft")
    if shop in FOOD_SHOPS:
        return "food", shop
    if craft in FOOD_CRAFTS:
        return "food", craft
    if shop in SHOPS:
        return "shop", shop
    if craft in CRAFTS:
        return "shop", craft
    if t.get("amenity") == "marketplace":
        return "market", "marketplace"
    if t.get("tourism") in ("museum", "gallery"):
        return "museum", t["tourism"]
    if t.get("tourism") == "viewpoint":
        return "nice", "viewpoint"
    if t.get("leisure") == "garden" and t.get("garden:type") not in ("residential", "private", "community"):
        return "nice", "garden"
    return None


# ---------------------------------------------------------------- car parks
# A typical motorhome is about 7 m long, 2.3 m wide, 3 m high and up to 3.5 t
NOT_OPEN = {"underground", "multi-storey", "rooftop", "sheds", "carports", "garage", "garage_boxes",
            "lane", "street_side", "on_kerb", "half_on_kerb", "shoulder"}
NOT_PUBLIC = {"private", "no", "permit", "customers", "employees", "residents", "delivery", "permissive_private"}
SOFT = {"mud", "sand", "grass", "dirt", "earth", "ground"}
YES = {"yes", "designated"}


def number(v):
    try:
        return float(str(v).split()[0].replace(",", ".").rstrip("mt"))
    except (ValueError, IndexError):
        return None


def metres(a, b):
    k = math.cos(math.radians(a[0])) * 111320
    return math.hypot((a[0] - b[0]) * 111320, (a[1] - b[1]) * k)


def shape(geom):
    """Area (m2) and approximate width (m) of a polygon, seen as a rectangle of equal area and perimeter."""
    k = math.cos(math.radians(geom[0][0])) * 111320
    pts = [(p[1] * k, p[0] * 111320) for p in geom]
    ox, oy = pts[0]
    pts = [(x - ox, y - oy) for x, y in pts]
    area = abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1]))) / 2
    half = sum(math.dist(a, b) for a, b in zip(pts, pts[1:] + pts[:1])) / 2
    width = (half - math.sqrt(max(0, half * half - 4 * area))) / 2
    return area, width


def grade(t, area, width):
    """2 = good for a motorhome, 1 = it probably fits, 0 = no."""
    if t.get("parking", "surface") in NOT_OPEN or t.get("covered") == "yes" or t.get("building"):
        return 0
    if t.get("access") in NOT_PUBLIC or t.get("motorhome") == "no" or t.get("caravan") == "no":
        return 0
    limits = (("maxheight", 3.2), ("maxheight:physical", 3.2), ("maxlength", 7), ("maxwidth", 2.4), ("maxweight", 3.5))
    if any((n := number(t.get(key))) is not None and n < least for key, least in limits):
        return 0
    if any(t.get(k) in YES for k in ("motorhome", "motorhome_stopover", "caravan", "caravans", "bus", "tourist_bus", "hgv")):
        return 2
    capacity, soft = number(t.get("capacity")) or 0, t.get("surface") in SOFT
    if area >= 2500 and width >= 14 and not soft:
        return 2
    if (area >= 900 and width >= 11) or (not area and capacity >= 40):
        return 1
    return 0


def parking_query(s, w, n, e):
    return f"""[out:json][timeout:300][bbox:{s},{w},{n},{e}];
nwr["amenity"="parking"];
out geom tags;
node["barrier"="height_restrictor"];
out tags qt;"""


def fetch_parking():
    """Four tiles, because the whole of Catalonia in one query is too heavy for Overpass."""
    ml, mg = (SOUTH + NORTH) / 2, (WEST + EAST) / 2
    seen = {}
    for s, w, n, e in ((SOUTH, WEST, ml, mg), (SOUTH, mg, ml, EAST), (ml, WEST, NORTH, mg), (ml, mg, NORTH, EAST)):
        part = fetch(parking_query(s, w, n, e).replace("out tags qt;", "out;"))
        if part is None:
            return None
        for x in part:
            seen[(x["type"], x["id"])] = x
    return list(seen.values())


def outline(x):
    if x["type"] == "node":
        return [(x["lat"], x["lon"])]
    if x["type"] == "way":
        return [(p["lat"], p["lon"]) for p in x.get("geometry", []) if p]
    outer = [m for m in x.get("members", []) if m.get("role") == "outer" and m.get("geometry")]
    return [(p["lat"], p["lon"]) for p in max(outer, key=lambda m: len(m["geometry"]))["geometry"] if p] if outer else []


def build_parking(elements):
    bars = [(x["lat"], x["lon"]) for x in elements
            if x["type"] == "node" and x.get("tags", {}).get("barrier") == "height_restrictor"
            and (number(x["tags"].get("maxheight")) or 0) < 3.2]
    fits, every = [], []
    for x in elements:
        t = x.get("tags", {})
        if t.get("amenity") != "parking":
            continue
        geom = outline(x)
        if not geom:
            continue
        lat, lng = sum(p[0] for p in geom) / len(geom), sum(p[1] for p in geom) / len(geom)
        if t.get("access") not in ("private", "no"):
            every.append((lat, lng))
        area, width = shape(geom) if len(geom) > 3 else (0, 0)
        g = grade(t, area, width)
        # A height bar at the entrance rules it out, even if the car park itself has no height tag
        if g and any(abs(b[0] - lat) < .003 and abs(b[1] - lng) < .004 and min(metres(b, p) for p in geom) < 30 for b in bars):
            g = 0
        if g:
            fee = {"yes": 1, "no": 0}.get(t.get("fee"), -1)
            tagged = int(any(t.get(k) in YES for k in ("motorhome", "motorhome_stopover", "caravan", "caravans")))
            fits.append([round(lat, 5), round(lng, 5), g, round(area), int(number(t.get("capacity")) or 0), fee, tagged, t.get("name", "")])
    fits.sort()
    return fits, every, len(bars)


def write(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))


def main():
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    every, raw = None, fetch_parking()
    if raw:
        fits, every, bars = build_parking(raw)
        write("data/parking-catalonia.json", {"updated": today, "items": fits})
        print(f"Parking: {len(fits)} of {len(every)} fit ({sum(p[2] == 2 for p in fits)} good); {bars} low height bars")
    else:
        print("Parking download failed; keeping previous data", file=sys.stderr)
        return  # viewpoints need the car parks too
    elements = fetch(PLACES_QUERY)
    if not elements:
        print("Places download failed; keeping previous data", file=sys.stderr)
        return
    grid = {}
    for p in every:
        grid.setdefault((int(p[0] * 100), int(p[1] * 100)), []).append(p)

    def parking_next_to(lat, lng):
        a, b = int(lat * 100), int(lng * 100)
        return any(metres((lat, lng), p) <= 250 for i in (a - 1, a, a + 1) for j in (b - 1, b, b + 1) for p in grid.get((i, j), []))

    items, count = [], {}
    for x in elements:
        t = x.get("tags", {})
        kind = place_kind(t)
        lat, lng = x.get("lat", x.get("center", {}).get("lat")), x.get("lon", x.get("center", {}).get("lon"))
        if not kind or lat is None:
            continue
        # Only viewpoints reachable without a hike
        if kind[1] == "viewpoint" and not parking_next_to(lat, lng):
            continue
        tags = {k: v[:300] for k, v in t.items() if k in KEEP}
        tags.setdefault("website", t.get("contact:website", ""))
        tags.setdefault("phone", t.get("contact:phone", ""))
        items.append({"id": f"{x['type'][0]}{x['id']}", "g": kind[0], "d": kind[1], "lat": round(lat, 5), "lng": round(lng, 5),
                      "name": t["name"], "t": {k: v for k, v in tags.items() if v}})
        count[kind[1]] = count.get(kind[1], 0) + 1
    items.sort(key=lambda i: i["id"])
    write("data/places-catalonia.json", {"updated": today, "items": items})
    print(f"Places: {len(items)}", dict(sorted(count.items(), key=lambda c: -c[1])))


if __name__ == "__main__":
    main()
