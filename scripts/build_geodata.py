"""Rebuild the bundled map data. Only needed if you want to refresh it; the results are committed.

    pip install geonamescache
    B=https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson
    for f in ne_50m_admin_0_countries ne_10m_admin_1_states_provinces_lines ne_10m_lakes ne_10m_rivers_lake_centerlines; do
        curl -O $B/$f.geojson; done
    python scripts/build_geodata.py ne_50m_admin_0_countries.geojson \
        --states ne_10m_admin_1_states_provinces_lines.geojson \
        --lakes ne_10m_lakes.geojson --rivers ne_10m_rivers_lake_centerlines.geojson

Writes:
  app/static/geo/countries.json  country outlines (Natural Earth, public domain), simplified
  app/static/geo/states.json     state / province boundary lines (Natural Earth)
  app/static/geo/lakes.json      lakes and reservoirs, each tagged with the zoom level it appears at
  app/static/geo/rivers.json     rivers, tagged the same way
  app/data/places.json           cities (GeoNames, CC BY 4.0) and country label points, for place search
"""
import argparse
import json
import unicodedata
from pathlib import Path

import geonamescache

ROOT = Path(__file__).resolve().parent.parent
MIN_CITY_POPULATION = 1000
DECIMALS = 2   # ~1 km; plenty for a country-and-city-level map

# GeoNames "admin1" codes that aren't already readable names.
ADMINS = {
    "CA": {"01": "Alberta", "02": "British Columbia", "03": "Manitoba", "04": "New Brunswick",
           "05": "Newfoundland and Labrador", "07": "Nova Scotia", "08": "Ontario",
           "09": "Prince Edward Island", "10": "Quebec", "11": "Saskatchewan", "12": "Yukon",
           "13": "Northwest Territories", "14": "Nunavut"},
    "GB": {"ENG": "England", "SCT": "Scotland", "WLS": "Wales", "NIR": "Northern Ireland"},
    "AU": {"01": "Australian Capital Territory", "02": "New South Wales", "03": "Northern Territory",
           "04": "Queensland", "05": "South Australia", "06": "Tasmania", "07": "Victoria",
           "08": "Western Australia"},
}


def ascii_key(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().casefold().strip()


def good_alternate(alt: str, name: str) -> bool:
    """Latin-script alternative spellings only; skips airport codes and vowel-less transliterations."""
    key = ascii_key(alt)
    return (bool(alt) and len(alt) <= 40 and not alt.isupper() and key != ascii_key(name)
            and alt == alt.encode("latin-1", "ignore").decode("latin-1")
            and any(v in key for v in "aeiouy"))


def simplify_ring(ring):
    out = []
    for x, y in ring:
        pt = [round(x, DECIMALS), round(y, DECIMALS)]
        if not out or pt != out[-1]:
            out.append(pt)
    return out if len(out) >= 4 else None


def simplify_geometry(geom):
    polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
    result = []
    for poly in polys:
        rings = [r for r in (simplify_ring(r) for r in poly) if r]
        if rings:
            result.append(rings)
    if not result:
        return None
    return {"type": "MultiPolygon", "coordinates": result}


def rdp(points, tol):
    """Douglas-Peucker line simplification (iterative, so long coastlines don't hit recursion limits)."""
    if len(points) < 3:
        return points
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        a, b = stack.pop()
        (ax, ay), (bx, by) = points[a], points[b]
        dx, dy = bx - ax, by - ay
        norm = (dx * dx + dy * dy) ** 0.5
        far, far_i = 0.0, None
        for i in range(a + 1, b):
            px, py = points[i]
            d = abs(dy * (px - ax) - dx * (py - ay)) / norm if norm else ((px - ax) ** 2 + (py - ay) ** 2) ** 0.5
            if d > far:
                far, far_i = d, i
        if far_i is not None and far > tol:
            keep[far_i] = True
            stack += [(a, far_i), (far_i, b)]
    return [p for p, k in zip(points, keep) if k]


def simplify_lines(geom, tol=0.012):
    if not geom:
        return None
    lines = geom["coordinates"] if geom["type"] == "MultiLineString" else [geom["coordinates"]]
    out = []
    for line in lines:
        pts = rdp([[round(x, DECIMALS), round(y, DECIMALS)] for x, y in line], tol)
        pts = [p for i, p in enumerate(pts) if i == 0 or p != pts[i - 1]]
        if len(pts) >= 2:
            out.append(pts)
    return {"type": "MultiLineString", "coordinates": out} if out else None


def zoom_tier(min_zoom) -> int:
    """Features appear on the map from this zoom: 0 = always, 4 = from zoom 4, 6 = from zoom 6."""
    z = 0 if min_zoom is None else float(min_zoom)
    return 0 if z <= 3 else 4 if z < 6 else 6


def write_layer(name: str, features: list) -> None:
    out = ROOT / f"app/static/geo/{name}.json"
    out.write_text(json.dumps({"type": "FeatureCollection", "features": features}, separators=(",", ":")))
    print(out, out.stat().st_size // 1024, "KB,", len(features), "features")


def build_states(source: str) -> None:
    feats = []
    for f in json.loads(Path(source).read_text())["features"]:
        geom = simplify_lines(f["geometry"])
        if geom:
            feats.append({"type": "Feature", "properties": {}, "geometry": geom})
    write_layer("states", feats)


def build_rivers(source: str) -> None:
    feats = []
    for f in json.loads(Path(source).read_text())["features"]:
        props = f["properties"]
        if props.get("featurecla") != "River":      # skip "Lake Centerline" lines that cross lakes
            continue
        geom = simplify_lines(f["geometry"])
        if geom:
            feats.append({"type": "Feature", "properties": {"z": zoom_tier(props.get("min_zoom"))}, "geometry": geom})
    write_layer("rivers", feats)


def build_lakes(source: str) -> None:
    feats = []
    for f in json.loads(Path(source).read_text())["features"]:
        props = f["properties"]
        if props.get("featurecla") == "Playa":      # dry lake beds
            continue
        geom = f["geometry"]
        if not geom:
            continue
        polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
        kept = []
        for poly in polys:
            rings = [r for r in (simplify_ring_tol(ring) for ring in poly) if r]
            if rings:
                kept.append(rings)
        if kept:
            feats.append({"type": "Feature", "properties": {"z": zoom_tier(props.get("min_zoom")), "n": props.get("name") or ""},
                          "geometry": {"type": "MultiPolygon", "coordinates": kept}})
    write_layer("lakes", feats)


def simplify_ring_tol(ring, tol=0.012):
    pts = rdp([[round(x, DECIMALS), round(y, DECIMALS)] for x, y in ring], tol)
    pts = [p for i, p in enumerate(pts) if i == 0 or p != pts[i - 1]]
    return pts if len(pts) >= 4 else None


def main(source: str) -> None:
    data = json.loads(Path(source).read_text())
    features, countries = [], []
    for f in data["features"]:
        props = f["properties"]
        name = props["NAME"]
        geom = simplify_geometry(f["geometry"])
        if geom:
            features.append({"type": "Feature", "properties": {"n": name}, "geometry": geom})
        countries.append([name, round(props["LABEL_Y"], 3), round(props["LABEL_X"], 3), int(props["POP_EST"])])
    out = ROOT / "app/static/geo/countries.json"
    out.write_text(json.dumps({"type": "FeatureCollection", "features": features}, separators=(",", ":")))
    print(out, out.stat().st_size // 1024, "KB,", len(features), "countries")

    gc = geonamescache.GeonamesCache()
    admins = {"US": {code: s["name"] for code, s in gc.get_us_states().items()}, **ADMINS}
    cities = []
    for c in gc.get_cities().values():
        if c["population"] < MIN_CITY_POPULATION:
            continue
        name = c["name"]
        # extra Latin-script names (Munich/München, Lisbon/Lisboa) so either spelling is found
        base = ascii_key(name)[:3]
        # prefer spellings close to the English name (Munich -> München) over distant transliterations
        alts = sorted({a for a in c["alternatenames"] if good_alternate(a, name)},
                      key=lambda a: (not ascii_key(a).startswith(base), abs(len(a) - len(name)), a))[:6]
        cities.append([name, c["countrycode"], c["admin1code"], round(c["latitude"], 4),
                       round(c["longitude"], 4), c["population"], *alts])
    cities.sort(key=lambda r: -r[5])
    payload = {
        "countries": countries,
        "country_names": {code: v["name"] for code, v in gc.get_countries().items()},
        "admins": admins,
        "cities": cities,
    }
    out = ROOT / "app/data/places.json"
    out.write_text(json.dumps(payload, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    print(out, out.stat().st_size // 1024, "KB,", len(cities), "cities")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("countries")
    ap.add_argument("--states")
    ap.add_argument("--lakes")
    ap.add_argument("--rivers")
    args = ap.parse_args()
    main(args.countries)
    if args.states:
        build_states(args.states)
    if args.lakes:
        build_lakes(args.lakes)
    if args.rivers:
        build_rivers(args.rivers)
