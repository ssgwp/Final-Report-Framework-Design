"""
Published-scale scenarios for the dissertation (K2636182).

Re-runs the PAIRED comparison (identical patients; FCFS vs hybrid) under
workload scales derived from published Sri Lankan outpatient-department
figures, instead of only the default synthetic clinic. Nothing in the
simulation project is modified; parameters are overridden in-process only.

Published inputs (secondary data, cited in the report):
  * NHSL OPD: ~1,900 patients/day, 40 medical officers  (Sabhapathige et al., 2021)
      -> 1900/40 = 47.5 patients per medical officer per day (derived)
  * Kandy tertiary OPD: ~10 medical officers per OPD session (Alwis et al., 2024)
Model default: 104.5 patients/day, 3 doctors -> 34.8 patients per doctor per day.

Scenarios (all other parameters at their project defaults):
  default      3 doctors, consult mean 12 min                       (reference, = Table 7.1 design)
  nhsl_load    3 doctors, 47.5 patients/doctor/day; consult mean
               scaled so utilisation stays ~86% (mean 8.8 min, SD 2.6)
  short_consult 3 doctors, default arrivals, consult mean 8.8 min   (faster consultations only)
  ten_doctors  10 doctors, arrivals x10/3, consult mean 12 min      (clinic scaled to ~10 MOs per session)

Usage: python extra_published_scale.py [--reps 100]
"""
import argparse, sys, time
from pathlib import Path
import numpy as np, pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chapter6_experiments as c7
from chapter6_experiments import config, set_params, exp_paired, paired_diff, summarise, DEFAULTS

OUT = c7.OUT
BASE_WALKIN = DEFAULTS["MEAN_INTERARRIVAL_WALKIN"]          # 8.5 min
BASE_MEAN, BASE_SD = DEFAULTS["CONSULT_MEAN_MINUTES"], DEFAULTS["CONSULT_SD_MINUTES"]
NHSL_PER_DOC = 1900 / 40                                    # 47.5
MODEL_PER_DOC = ((60.0 / BASE_WALKIN) * 8 + 16 * 3) / DEFAULTS["N_DOCTORS"]   # ~34.8
LOAD_FACTOR = NHSL_PER_DOC / MODEL_PER_DOC                  # ~1.365
SC_MEAN = BASE_MEAN / LOAD_FACTOR                           # keeps utilisation unchanged
SC_SD = BASE_SD / LOAD_FACTOR

SCENARIOS = {
    "default": {},
    "nhsl_load": {"MEAN_INTERARRIVAL_WALKIN": BASE_WALKIN / LOAD_FACTOR,
                  "CONSULT_MEAN_MINUTES": SC_MEAN, "CONSULT_SD_MINUTES": SC_SD},
    "short_consult": {"CONSULT_MEAN_MINUTES": SC_MEAN, "CONSULT_SD_MINUTES": SC_SD},
    "ten_doctors": {"N_DOCTORS": 10, "MEAN_INTERARRIVAL_WALKIN": BASE_WALKIN * 3 / 10},
}
COLS = ["mean_wait", "median_wait", "p90_wait", "max_wait", "pct_wait_gt30", "utilisation", "n_patients",
        "mean_wait_emergency", "mean_wait_urgent", "mean_wait_routine", "mean_wait_booked", "mean_wait_walkin"]

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--reps", type=int, default=100)
    a = ap.parse_args(); t0 = time.time()
    print(f"patients/doctor/day: model {MODEL_PER_DOC:.1f}, NHSL {NHSL_PER_DOC:.1f}, factor {LOAD_FACTOR:.3f}; "
          f"scaled consult mean {SC_MEAN:.2f} sd {SC_SD:.2f}", file=sys.stderr)
    reps, diffs, sums = [], [], []
    for name, ov in SCENARIOS.items():
        set_params(**ov)
        rdf, _ = exp_paired(a.reps, ("fcfs", "hybrid"))
        rdf["pub_scenario"] = name; reps.append(rdf)
        d = paired_diff(rdf, "hybrid", "fcfs", c7.DIFF_COLS + ["n_patients"]); d["pub_scenario"] = name; diffs.append(d)
        s = summarise(rdf, COLS); s["pub_scenario"] = name; sums.append(s)
        print(f"  {name} done ({time.time()-t0:.0f}s)", file=sys.stderr)
    set_params()
    pd.concat(reps).to_csv(OUT / "e5_published_scale_replications.csv", index=False)
    pd.concat(diffs).to_csv(OUT / "e5_published_scale_paired_diff.csv", index=False)
    pd.concat(sums).to_csv(OUT / "e5_published_scale_summary.csv", index=False)
    print(f"done in {time.time()-t0:.0f}s", file=sys.stderr)

if __name__ == "__main__":
    main()
