"""Find the main photo of each town and place of interest and write data/photos.json for FedeMap.

The photo is the one Wikidata links to that very town or museum (property P18), so it is never a random
picture taken nearby. Only the Wikimedia Commons file name is stored; the phone loads the image itself.
Run weekly by .github/workflows/update-osm.yml, after update_places.py.
"""
import json
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request

HEADERS = {"User-Agent": "FedeMap/1.0 (https://github.com/Poru-Kun99/birdmap)", "Accept": "application/json"}
BAD = re.compile(r"\.(svg|gif|tiff?|pdf|webm|ogv)$|\b(escut|bandera|mapa|map|logo|plano|coat of arms|flag|localitzaci)", re.I)
# Municipalities of Catalonia (Q33146843) and the towns that are their seat
TOWNS = """SELECT ?name ?img WHERE {
  ?m wdt:P31 wd:Q33146843; wdt:P18 ?img; rdfs:label ?name. FILTER(LANG(?name) = "ca") }"""


def get(url, data=None):
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=HEADERS), timeout=90) as r:
                return json.load(r)
        except Exception as err:
            print(url[:60], "failed:", err, file=sys.stderr)
            time.sleep(10 * (attempt + 1))
    return None


def slug(text):
    """Same as slug() in index.html."""
    text = unicodedata.normalize("NFD", text)
    text = "".join(c for c in text if not "\u0300" <= c <= "\u036f").lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


def main():
    try:
        old = json.load(open("data/photos.json", encoding="utf-8"))
    except OSError:
        old = {"towns": {}, "places": {}}
    towns = {}
    j = get("https://query.wikidata.org/sparql?format=json&query=" + urllib.parse.quote(TOWNS))
    for b in (j or {}).get("results", {}).get("bindings", []):
        name, img = b["name"]["value"], urllib.parse.unquote(b["img"]["value"].rsplit("/", 1)[1])
        if not BAD.search(img):
            towns.setdefault(slug(re.sub(r" \(.*\)$", "", name)), img)
    ids = {}
    for p in json.load(open("data/places-catalonia.json", encoding="utf-8"))["items"]:
        q = (p.get("t") or {}).get("wikidata", "").split(";")[0].strip()
        if re.fullmatch(r"Q\d+", q):
            ids.setdefault(q, []).append(p["id"])
    places, keys = {}, sorted(ids)
    for i in range(0, len(keys), 50):
        j = get("https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode(
            {"action": "wbgetentities", "ids": "|".join(keys[i:i + 50]), "props": "claims", "format": "json"}))
        for q, e in (j or {}).get("entities", {}).items():
            for c in e.get("claims", {}).get("P18", [])[:1]:
                img = c["mainsnak"].get("datavalue", {}).get("value", "")
                if img and not BAD.search(img):
                    for pid in ids[q]:
                        places[str(pid)] = img
        time.sleep(1)
    print(len(towns), "towns,", len(keys), "places with an entry,", len(places), "with a photo")
    out = {"towns": towns if len(towns) > 300 else old["towns"], "places": places or old["places"]}
    json.dump(out, open("data/photos.json", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"), sort_keys=True)


if __name__ == "__main__":
    main()
