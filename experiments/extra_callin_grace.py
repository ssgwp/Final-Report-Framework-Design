"""E4: resolves the documented-vs-executed parameter inconsistencies and tests whether the
hybrid's small mean-wait penalty under identical patients is an artefact of the call-in delay.
  - DOCTOR_CALL_IN_DELAY_MINUTES: 0 (no delay), 0.25 (config.py as executed), 1.0 (README text)
  - GRACE_PERIOD_MINUTES: 15 (Chapter 4 text / README / CSV sample), 20 (config.py as executed)
Paired identical-patient design, 100 replications each. No project file is modified."""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chapter6_experiments as ce  # noqa: E402

OUT = ce.OUT
rows, diffs = [], []
for param, vals in (("DOCTOR_CALL_IN_DELAY_MINUTES", (0.0, 0.25, 1.0)), ("GRACE_PERIOD_MINUTES", (15, 20))):
    for v in vals:
        ce.set_params(**{param: v})
        rdf, _ = ce.exp_paired(100, ("fcfs", "hybrid"))
        rdf["param"], rdf["value"] = param, v
        rows.append(rdf)
        d = ce.paired_diff(rdf, "hybrid", "fcfs", ce.DIFF_COLS + ["pct_bookings_honoured"])
        d["param"], d["value"] = param, v
        diffs.append(d)
        print(param, v, "done", file=sys.stderr)
ce.set_params()
pd.concat(rows).to_csv(OUT / "e4_callin_grace_replications.csv", index=False)
pd.concat(diffs).to_csv(OUT / "e4_callin_grace_paired_diff.csv", index=False)
print(pd.concat(diffs).query("metric in ['mean_wait','mean_wait_emergency','mean_wait_routine','utilisation']")
      .round(3).to_string(index=False))
