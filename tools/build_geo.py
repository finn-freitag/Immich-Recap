"""Builds recap/assets/geo/*.json from Natural Earth (public domain) and i18n-iso-countries (MIT).

usage: build_geo.py ne_50m_admin_0_countries.geojson i18n-iso-countries/langs/en.json out_dir
"""

import json
import sys

ne, langs, out = sys.argv[1:4]
shapes: dict[str, list] = {}
for f in json.load(open(ne))["features"]:
    p = f["properties"]
    code = p["ISO_A2_EH"] if p["ISO_A2_EH"] != "-99" else p["ISO_A2"]
    if code == "-99":
        code = "X_" + p["ADM0_A3"]
    g = f["geometry"]
    polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
    for poly in polys:
        ring, last = [], None
        for x, y in poly[0]:
            pt = [round(x, 2), round(y, 2)]
            if pt != last:
                ring.append(pt)
                last = pt
        if len(ring) > 3:
            shapes.setdefault(code, []).append(ring)
json.dump(shapes, open(f"{out}/countries.json", "w"), separators=(",", ":"))

codes = {}
for code, names in json.load(open(langs))["countries"].items():
    for n in names if isinstance(names, list) else [names]:
        codes[n.lower()] = code
json.dump(codes, open(f"{out}/names.json", "w"), separators=(",", ":"), ensure_ascii=False)
