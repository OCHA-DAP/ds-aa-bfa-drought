"""Overall return period: forecast trigger OR observational trigger, on one common window.

Window 2003-2025 (23 seasons): the forecast backtests need 10 earlier seasons (IRI v4/v5 start in
1993) and the observational backtests end in 2025 (2026 is provisional). Funding is all-in (either
trigger releases the full envelope), so effective RP = overall RP.

Inputs: $BFA_DATA_DIR/iri_review/{backtest,compare}.json and the observational per-season table
written by scripts/obs_review/obs_by_year.py (path as the first argument; asap_l3.json is read from
the same folder for the number of provinces in the ASAP rule).
Writes $BFA_DATA_DIR/iri_review/overall.json.
"""

import json
import sys
from pathlib import Path

import pandas as pd

import data
from backtest import IMPACT_ALT, IMPACT_MAIN

WINDOW = list(range(2003, 2026))


def years_from_grid(grid, config, method, severity, rule):
    for g in grid:
        if (g["config"], g["method"], g["severity"], g["rule"]) == (config, method, severity, rule):
            return g["activations"]
    raise KeyError((config, method, severity, rule))


def years_from_compare(cmp, system, rule, severity):
    for o in cmp["systems"][system]:
        if o["rule"] == rule and o["severity"] == severity:
            return o["activations"]
    raise KeyError((system, rule, severity))


def main(obs_csv: str) -> None:
    dd = data.data_dir() / "iri_review"
    bt = json.loads((dd / "backtest.json").read_text())
    cmp = json.loads((dd / "compare.json").read_text())
    obs = pd.read_csv(obs_csv).set_index("season")
    prop = data.local_config()["iri_proposal"]
    fcst = {
        f"{prop['label']}, thresholds from all earlier seasons":
            years_from_grid(bt["grid"], "cfg2026+feb", "prior", prop["severity"], prop["rule"]),
        f"{prop['label']}, thresholds from the previous 10 seasons":
            years_from_grid(bt["grid"], "cfg2026+feb", "rolling10", prop["severity"], prop["rule"]),
        "SEAS5, same rule type (30%, 2 of 4 months Mar-Jun), thresholds from all earlier seasons":
            years_from_compare(cmp, "SEAS5", "2 of 4 months", 30),
    }
    asap_k = json.loads((Path(obs_csv).parent / "asap_l3.json").read_text())["rule"]["k"]
    asap_main, temp = obs["ASAP_main_activated"], obs["O3_temp_d19-26_+0.5C_ge3_activated"]
    asap8 = (obs["asapL3_d21_26_k8_n_prov"] >= 8).astype(int)  # the same condition with 8 provinces required
    assert ((asap8 | temp) == obs["O5_or_asapL3k8_or_tempd19-26_activated"]).all()
    # every observational choice put to the working group: the ASAP count, and whether to add temperature
    obsopt = {
        f"ASAP level 3+ in {asap_k}+ of 17 provinces, dekads 21–26": asap_main,
        "ASAP level 3+ in 8+ of 17 provinces, dekads 21–26": asap8,
        "Temperature +0.5 °C above trend in 3+ of 17 provinces, 1 Jul–20 Sep": temp,
        f"ASAP level 3+ in {asap_k}+ of 17 provinces, or the temperature rule": asap_main | temp,
        "ASAP level 3+ in 8+ of 17 provinces, or the temperature rule": asap8 | temp,
    }
    if asap_k == 8:  # the two 8-province rows would repeat
        obsopt = dict(list(obsopt.items())[1:3] + list(obsopt.items())[4:])
    n = len(WINDOW)
    rows = []
    for fname, fy in fcst.items():
        f = {y for y in fy if y in WINDOW}
        for oname, col in obsopt.items():
            o = {int(y) for y in obs.index[col == 1] if int(y) in WINDOW}
            u = f | o
            r = {"forecast": fname, "observational": oname,
                 "forecast_years": sorted(f), "obs_years": sorted(o), "overall_years": sorted(u),
                 "rp_forecast": round((n + 1) / len(f), 2) if f else None,
                 "rp_obs": round((n + 1) / len(o), 2) if o else None,
                 "rp_overall": round((n + 1) / len(u), 2) if u else None,
                 "both": sorted(f & o),
                 "impact_main_hit": sorted(u & set(IMPACT_MAIN)), "impact_alt_hit": sorted(u & set(IMPACT_ALT))}
            assert r["rp_overall"] <= min(x for x in (r["rp_forecast"], r["rp_obs"]) if x), r
            rows.append(r)
    out = {"window": [WINDOW[0], WINDOW[-1]], "n": n, "rows": rows,
           "obs_2026": {k: int(c.loc[2026]) for k, c in obsopt.items()} if 2026 in obs.index else {},
           # the same observational options over the full observational record, 2001-2025
           "rp_obs_2001_2025": {k: round(26 / int(c.loc[2001:2025].sum()), 2) for k, c in obsopt.items()}}
    (dd / "overall.json").write_text(json.dumps(out, indent=1))
    t = pd.DataFrame(rows)
    pd.set_option("display.width", 250)
    print(t[["forecast", "observational", "rp_forecast", "rp_obs", "rp_overall", "overall_years", "impact_main_hit"]].to_string(index=False))
    print("obs 2026:", out["obs_2026"])


if __name__ == "__main__":
    main(sys.argv[1])
