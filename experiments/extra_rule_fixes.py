"""E6: tests the two rule changes proposed after the main experiments (Section 6.9).
  fix1  triage booked patients at check-in: booked patients whose true triage is Emergency or Urgent are
        routed to the priority queue (implemented by treating them as ordinary arrivals at their slot time).
  fix2  ageing rule: a Routine patient who has waited at least A minutes is served ahead of the
        slot window (still behind the priority queue). A = 30, 45 and 60 minutes.
Paired identical-patient design, 100 replications, default configuration. The simulation package is not
modified: the dispatcher selection function is replaced in-process only."""
import argparse, copy, sys
from pathlib import Path
import numpy as np, pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chapter6_experiments as ce
from chapter6_experiments import config, rep_metrics
from simulation import dispatcher
from simulation.model_baseline import run_baseline_replication
from simulation.model_hybrid import run_hybrid_replication
from simulation.patient import TriageLevel

ORIG = dispatcher.select_next_patient


def make_select(age):
    def select(pq, fcfs, tsm, now):
        if pq.not_empty():
            return pq.pop_highest()
        if age is not None and fcfs.not_empty() and now - fcfs._queue[0].ordering_timestamp >= age:
            return fcfs.pop_earliest()
        return ORIG(pq, fcfs, tsm, now)
    return select


def shaped(events, triage_booked):
    ev = copy.deepcopy(events)
    if triage_booked:
        for e in ev:
            if e.has_booking and e.preset_triage_level in (TriageLevel.EMERGENCY, TriageLevel.URGENT):
                e.has_booking, e.booked_slot_time, e.window_id = False, None, None
    return ev


VARIANTS = {  # name: (triage_booked, ageing minutes)
    "fcfs": None, "hybrid": (False, None),
    "triage_booked": (True, None),
    "ageing_30": (False, 30), "ageing_45": (False, 45), "ageing_60": (False, 60),
    "both_45": (True, 45),
}
COLS = ["mean_wait", "mean_wait_emergency", "mean_wait_urgent", "mean_wait_routine", "max_wait",
        "p90_wait_routine", "mean_wait_booked_eu", "mean_wait_walkin", "utilisation"]


def run(reps):
    ce.set_params()
    rows = []
    for rep in range(reps):
        events, caps = ce.make_paired_events(rep)
        truth = pd.DataFrame({"patient_id": range(1, len(events) + 1),
                              "true_triage": [e.preset_triage_level.value for e in events],
                              "booked_orig": [e.has_booking for e in events]})
        for name, spec in VARIANTS.items():
            if spec is None:
                ev = copy.deepcopy(events)
                dispatcher.select_next_patient = ORIG
                rec, samp, busy, el = run_baseline_replication(rep, schedule=ev)
            else:
                tb, age = spec
                ev = shaped(events, tb)
                dispatcher.select_next_patient = make_select(age)
                rec, samp, busy, el = run_hybrid_replication(rep, schedule=ev, capacities=caps)
            dispatcher.select_next_patient = ORIG
            r, df = rep_metrics(rec, samp, busy, el, truth, name, rep, config.N_DOCTORS)
            m = df[df.booked_orig & df.true_triage.isin(["EMERGENCY", "URGENT"])].wait_time
            r["mean_wait_booked_eu"] = m.mean() if len(m) else np.nan
            rows.append(r)
    return pd.DataFrame(rows)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--reps", type=int, default=100)
    a = ap.parse_args()
    rdf = run(a.reps)
    rdf.to_csv(ce.OUT / "e6_rule_fixes_replications.csv", index=False)
    diffs = []
    for v in VARIANTS:
        if v == "fcfs":
            continue
        d = ce.paired_diff(rdf, v, "fcfs", COLS); d["variant"] = v; diffs.append(d)
    out = pd.concat(diffs); out.to_csv(ce.OUT / "e6_rule_fixes_paired_diff_vs_fcfs.csv", index=False)
    s = ce.summarise(rdf, COLS); s.to_csv(ce.OUT / "e6_rule_fixes_summary.csv", index=False)
    pd.set_option("display.width", 250)
    print(s[["scenario"] + [f"{c}_mean" for c in COLS]].round(2).to_string(index=False))
    print(out.pivot(index="variant", columns="metric", values="mean_diff").round(2)[COLS].to_string())
    print(out[out.metric.isin(["mean_wait", "mean_wait_routine", "max_wait", "mean_wait_booked_eu"])]
          .round(2)[["variant", "metric", "mean_diff", "ci_lo", "ci_hi"]].to_string(index=False))
