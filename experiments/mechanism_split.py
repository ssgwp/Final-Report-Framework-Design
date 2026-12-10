"""Splits mean wait by true triage level x booking status for each variant (first 30 replications,
patient-level file from E2). Used to test the mechanism: on-time booked patients bypass triage
(classifier.assign_patient returns before the triage step), so booked Emergency/Urgent patients wait
in the slot queue, not the priority queue."""
from pathlib import Path

import pandas as pd

D = Path(__file__).resolve().parent.parent / "data"
p = pd.read_csv(D / "e2_patient_level_first30reps.csv")
p["booking"] = p.booked_orig.map({True: "booked", False: "walk-in"})
g = (p.groupby(["scenario", "true_triage", "booking"]).wait_time
     .agg(["mean", "count"]).round(2).reset_index())
g.to_csv(D / "e2_mechanism_split.csv", index=False)
pd.set_option("display.width", 200)
print(g.pivot_table(index=["true_triage", "booking"], columns="scenario", values="mean").round(1))
print(g.pivot_table(index=["true_triage", "booking"], columns="scenario", values="count").round(0).astype(int))
