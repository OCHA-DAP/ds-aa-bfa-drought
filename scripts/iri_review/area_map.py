"""Geometry for the area map on the review page: provinces under the 2020 and the current COD-AB.

For each vintage: every province as an SVG path (simplified as a coverage, so neighbours keep shared
edges), its own region, and the former (2020) region it lies in. Regions come from each file's own
attribute columns; the two vintages are linked by position only, never by pcode (four of the six
current regions and nine of the 18 provinces have new pcodes, BF58-BF64).

Usage: BFA_DATA_DIR=... uv run --no-project --with geopandas --with pyogrio --with shapely \
           python area_map.py <2020 bfa_adm2.shp> <current bfa_admin2.shp>
Both are on the team's dev blob, container `projects`, under `pa-aa-bfa-drought/raw/codab/`
(bfa.shp.zip = 2020; bfa_admin_boundaries.shp.zip = the copy IRI's Maproom uses); blob_data.py does not pull them. Writes $BFA_DATA_DIR/iri_review/area_map.json.
"""

import json
import sys

import geopandas as gpd
import numpy as np
import shapely

import data

FORMER = {"BF46": "Boucle du Mouhoun", "BF54": "Nord", "BF49": "Centre-Nord", "BF56": "Sahel"}
W, PAD, TOL = 760, 0.3, 0.015
MIN_OUTLINE_PX2 = 6  # region-outline parts smaller than this are dropped (a 4 km2 exclave drew as a speck)  # px width, degrees of margin round the area, simplification tolerance (degrees)


def main(shp2020: str, shp_new: str) -> None:
    old = gpd.read_file(shp2020).to_crs(4326).rename(columns={
        "ADM2_FR": "name", "ADM2_PCODE": "pcode", "ADM1_FR": "region", "ADM1_PCODE": "region_pcode"})
    new = gpd.read_file(shp_new).to_crs(4326).rename(columns={
        "adm2_name1": "name", "adm2_pcode": "pcode", "adm1_name1": "region", "adm1_pcode": "region_pcode"})
    old["valid_on"] = old["VALIDON"].astype(str).str[:10]
    new["valid_on"] = new["valid_on"].astype(str).str[:10]
    old_m, new_m = old.to_crs(32630), new.to_crs(32630)  # metres, for the area shares
    former = old_m.dissolve("region_pcode").geometry  # 2020 regions, unsimplified, for the spatial link

    def former_of(g: gpd.GeoDataFrame) -> list:
        """2020 region holding most of each province (by area)."""
        out = []
        for geom in g.geometry:
            share = former.intersection(geom).area / geom.area
            assert share.max() > 0.99, share.max()  # each province lies inside one former region
            out.append(share.idxmax())
        return out

    old["former_pcode"], new["former_pcode"] = former_of(old_m), former_of(new_m)
    assert (old.former_pcode == old.region_pcode).all()
    old["in_aoi"], new["in_aoi"] = old.former_pcode.isin(FORMER), new.former_pcode.isin(FORMER)
    assert old.in_aoi.sum() == 17 and new.in_aoi.sum() == 18
    assert set(new.region_pcode[new.in_aoi]) == set(data.AOI_REGIONS)
    assert not new.region_pcode[~new.in_aoi].isin(data.AOI_REGIONS).any()
    # the 2020 province each current province lies in (names differ for the Soum split and two renamings)
    new["in_2020_province"] = [old.name[(old_m.intersection(g).area / g.area).idxmax()] for g in new_m.geometry]

    minx, miny, maxx, maxy = old[old.in_aoi].total_bounds + np.array([-PAD, -PAD, PAD, PAD])
    k = np.cos(np.deg2rad((miny + maxy) / 2))
    s = W / ((maxx - minx) * k)
    H = round((maxy - miny) * s)

    def path(geom, min_px2: float = 0) -> str:
        d = []
        for poly in getattr(geom, "geoms", [geom]):
            if poly.area * k * s * s < min_px2:
                continue
            for ring in [poly.exterior, *poly.interiors]:
                xy = np.asarray(ring.coords)
                px = np.round(np.c_[(xy[:, 0] - minx) * k * s, (maxy - xy[:, 1]) * s], 1)
                keep = np.r_[True, (np.abs(np.diff(px, axis=0)).sum(axis=1) > 0)]
                d.append("M" + "L".join(f"{x:g},{y:g}" for x, y in px[keep]) + "Z")
        return "".join(d)

    def pt(p) -> list:
        return [round(float((p.x - minx) * k * s), 1), round(float((maxy - p.y) * s), 1)]

    out = {"width": W, "height": H, "former_regions": FORMER, "panels": {}}
    view = shapely.box(minx, miny, maxx, maxy)
    for key, g in [("2020", old), ("current", new)]:
        g = g.copy()
        g["geometry"] = shapely.coverage_simplify(g.geometry.values, TOL)
        g = g[g.intersects(view)]
        prov = [{"name": r["name"], "pcode": r.pcode, "region": r.region, "region_pcode": r.region_pcode,
                 "former_pcode": r.former_pcode if r.in_aoi else None,
                 **({"in_2020_province": r.in_2020_province} if key == "current" else {}),
                 "label": pt(r.geometry.representative_point()), "d": path(r.geometry)}
                for _, r in g.sort_values("pcode").iterrows()]
        reg = g[g.in_aoi].dissolve("region_pcode")
        regions = [{"name": g.region[g.region_pcode == pc].iloc[0], "pcode": pc,
                    "former_pcode": g.former_pcode[g.region_pcode == pc].iloc[0],
                    "label": pt(geom.representative_point()), "d": path(geom, MIN_OUTLINE_PX2)} for pc, geom in reg.geometry.items()]
        out["panels"][key] = {"valid_on": g.valid_on.iloc[0], "version": str(g["version"].iloc[0]) if "version" in g else None, "provinces": prov, "regions": regions,
                              "n_provinces": int(g.in_aoi.sum()), "n_regions": len(regions)}
    p = data.data_dir() / "iri_review" / "area_map.json"
    p.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    for key, v in out["panels"].items():
        print(key, v["valid_on"], v["n_regions"], "regions,", v["n_provinces"], "provinces;",
              {r["name"]: FORMER[r["former_pcode"]] for r in v["regions"]})
    print({x["name"]: x["in_2020_province"] for x in out["panels"]["current"]["provinces"]
           if x["former_pcode"] and x["name"] != x["in_2020_province"]})
    print(f"{p.stat().st_size / 1e3:.0f} kB, {W}x{H}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
