"""Per-season table (2001-2026) for the observational options -> obs_by_year.csv, and the ASAP rule's
return period by number of provinces -> asap_l3.json.

The ASAP rule keeps the 2026 framework's condition (level 3 or above on cropland or rangeland in at
least one dekad of 21-26); only the number of provinces required, ASAP_K of 17, is set for the return
period. The `asap_main_*` columns carry that rule; checks.py and overall.py read them, so a different
ASAP_K needs no change there (the page generator stops where its text assumes the current value).

Options are pre-specified (named below), not picked by the search in targets_1in6.py, except the AND
combination, which the search found and is flagged as such.

Usage: uv run --no-project --with pandas --with numpy python scripts/obs_review/obs_by_year.py <obs_out dir>
"""

import json
import sys
from pathlib import Path

import pandas as pd

import common as c
from temp_analysis import anom_prior, window_mean

YEARS = list(range(2001, 2027))
ASAP_KEY = "ge3|21-26|or"  # level 3 or above, dekads 21-26, cropland or rangeland (the framework's condition)
ASAP_K = 6  # provinces required, of 17


def main(d: str) -> None:
    d = Path(d)
    asap = json.load(open(d / "asap_options.json"))["counts"]
    arr, years, dks = c.temperature()

    def asap_n(key):
        return pd.Series({int(y): v for y, v in asap[key].items()}).loc[YEARS]

    def temp_n(a, b, sev):
        A = anom_prior(window_mean(arr, dks, a, b), years)
        return pd.Series((A >= sev - 1e-9).sum(axis=0), index=years).loc[YEARS]

    comp = {
        "asap_main": (asap_n(ASAP_KEY), ASAP_K),  # the ASAP rule: framework condition, ASAP_K of 17
        "asapL1_d21_26": (asap_n("ge1|21-26|or"), 14),  # level>=1 crop or range, dekads 21-26, >=14 of 17
        "asapL3_d21_26": (asap_n("ge3|21-26|or"), 6),  # framework style, >=6 of 17
        "asapL3_d21_26_k8": (asap_n("ge3|21-26|or"), 8),  # tightened for the OR combination
        "asapL1_d22_28": (asap_n("ge1|22-28|or"), 14),  # loosened for the AND combination
        "temp_d19_26": (temp_n(19, 26, 0.5), 3),  # 1 Jul-20 Sep, +0.5 degC, >=3 of 17
        "temp_d19_28": (temp_n(19, 28, 0.4), 5),  # 1 Jul-10 Oct, +0.4 degC, >=5 of 17
        "temp_d19_27_0.3": (temp_n(19, 27, 0.3), 5),  # 1 Jul-30 Sep, +0.3 degC, >=5 of 17 (AND arm)
    }
    out = pd.DataFrame(index=pd.Index(YEARS, name="season"))
    out["impact_main"] = [int(y in c.IMPACT_MAIN) for y in YEARS]
    out["impact_alt"] = [int(y in c.IMPACT_ALT) for y in YEARS]
    out["yield_anom_17prov_pct"] = c.province_yield_anom().mean(axis=1).round(1).reindex(YEARS)
    out["yield_anom_national_pct"] = c.national_yield_anom().round(1).reindex(YEARS)
    acts = {}
    for name, (n, k) in comp.items():
        out[f"{name}_n_prov"] = n
        acts[name] = n >= k
    out["ASAP_main_activated"] = acts["asap_main"].astype(int)
    options = {
        "O1_asap_L1_d21-26_ge14": acts["asapL1_d21_26"],
        "O2_asap_L3_d21-26_ge6": acts["asapL3_d21_26"],
        "O3_temp_d19-26_+0.5C_ge3": acts["temp_d19_26"],
        "O4_temp_d19-28_+0.4C_ge5": acts["temp_d19_28"],
        "O5_or_asapL3k8_or_tempd19-26": acts["asapL3_d21_26_k8"] | acts["temp_d19_26"],
        "O6_and_asapL1d22-28k14_and_tempd19-27": acts["asapL1_d22_28"] & acts["temp_d19_27_0.3"],
    }
    ev = [y for y in YEARS if y <= 2025]
    summary = {}
    for name, a in options.items():
        out[f"{name}_activated"] = a.astype(int)
        yrs = [y for y in ev if a.loc[y]]
        summary[name] = {"years_2001_2025": yrs, "n": len(yrs), "rp": round((len(ev) + 1) / len(yrs), 2),
                         "act_2026": bool(a.loc[2026]),
                         "hits_main": sorted(set(yrs) & c.IMPACT_MAIN)}
        print(name, summary[name])
    asap_l3(d, out, acts["temp_d19_26"])
    out.to_csv(d / "obs_by_year.csv")
    json.dump(summary, open(d / "obs_by_year_summary.json", "w"), indent=1)
    print("wrote", d / "obs_by_year.csv", out.shape)


def asap_l3(d: Path, out: pd.DataFrame, temp_act: pd.Series) -> None:
    """Return period of the ASAP rule for each number of provinces, the dekad in which the K-th province
    met the condition, the provinces involved, and the 2026 framework rule (2 of its 4 provinces)."""
    opts = json.load(open(d / "asap_options.json"))["options"]
    scan = json.load(open(d / "asap_scan.json"))
    lv, win, cover = ASAP_KEY.split("|")
    rows = {r["year"]: r for s in scan["settings"]
            if (s["level"], f"{s['d0']}-{s['d1']}", s["cover"]) == (lv, win, cover) for r in s["rows"]}
    name = {p["id"]: p["name"] for p in scan["provinces"]}
    region = {p["name"]: p["region"] for p in scan["provinces"]}
    assert all(rows[y]["valid"] and rows[y]["count"] == out.loc[y, "asap_main_n_prov"] for y in YEARS)
    ev = [y for y in YEARS if y <= 2025]
    by_k = []
    for o in opts:
        if (o["level"], o["window"], o["cover"]) != (lv, win, cover):
            continue
        k, yrs = o["k"], [int(y) for y in o["years"]]
        assert yrs == [y for y in ev if rows[y]["count"] >= k]
        both = [y for y in ev if rows[y]["count"] >= k or temp_act.loc[y]]
        n26 = o["n_act"] + int(o["act_2026"])
        by_k.append({"k": k, "n_years": o["n_years"], "n_act": o["n_act"], "rp": o["rp"], "years": yrs,
                     "hits_main": o["hits_main"], "n_impact_main": o["n_impact_main"],
                     "count_2026": o["count_2026"], "act_2026": o["act_2026"],
                     "rp_with_2026": round(c.weibull_rp(len(ev) + 1, n26), 2),  # 2026 counted as a 26th season
                     # mean 17-province yield anomaly (%), activation seasons vs the others (yields end in 2023)
                     "yield_act": o["aoi_yield_act"], "yield_other": o["aoi_yield_other"], "n_act_with_yield": o["n_act_with_yield"],
                     # dekad in which the k-th province first met the condition (the decision dekad)
                     "dekad": {y: rows[y]["metAt"][k - 1] for y in yrs + ([2026] if o["act_2026"] else [])},
                     "or_temperature": {"years": both, "n_act": len(both), "rp": round(c.weibull_rp(len(ev), len(both)), 2),
                                        "hits_main": sorted(set(both) & c.IMPACT_MAIN & set(c.SCORE_MAIN))}})
    assert any(r["k"] == ASAP_K for r in by_k)
    fw = scan["framework"]
    fwc = {r["year"]: r["count"] for r in fw["rows"]}
    assert all(r["valid"] for r in fw["rows"])
    out["framework_asapL3_n_of4"] = pd.Series(fwc).loc[YEARS]
    out["framework_asap_activated"] = (out["framework_asapL3_n_of4"] >= fw["k"]).astype(int)
    fwy = [y for y in ev if fwc[y] >= fw["k"]]
    res = {
        "rule": {"level": lv, "window": win, "cover": cover, "k": ASAP_K, "n_provinces": len(name)},
        "by_k": by_k,
        "counts": {y: rows[y]["count"] for y in YEARS},
        "provinces_met": {y: [name[i] for i in rows[y]["met"]] for y in YEARS if rows[y]["count"]},
        "province_region": region,
        "framework": {"k": fw["k"], "n_provinces": fw["n_provinces"], "counts": fwc, "years": fwy,
                      "rp": round(c.weibull_rp(len(ev), len(fwy)), 2),
                      "hits_main": sorted(set(fwy) & c.IMPACT_MAIN & set(c.SCORE_MAIN)), "count_2026": fwc[2026]},
    }
    json.dump(res, open(d / "asap_l3.json", "w"), indent=1)
    for r in by_k:
        print("ASAP level 3+ in >=", r["k"], "of 17:", r["years"], "RP", r["rp"], "2026:", r["act_2026"], "| or temperature RP",
              r["or_temperature"]["rp"])
    print("framework rule (2 of 4):", fwy, "RP", res["framework"]["rp"], "2026 count", fwc[2026])


if __name__ == "__main__":
    main(sys.argv[1])
