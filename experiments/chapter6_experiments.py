"""
Chapter 6 experiments for the dissertation (K2636182).

Drives the existing SimPy models in
    D:\\My Systems\\Project Dissertation Framework Design\\simulation
WITHOUT modifying any file there. Parameters are overridden in-process only.

Two comparison designs are run, and both are reported:

  NATIVE   The project's own Auto-mode pipeline (run_experiments.py logic).
           With config.BASELINE_UNSCHEDULED_BOOKINGS = True the FCFS baseline
           receives booked patients as unscheduled morning-peaked walk-ins.
           This bundles an ASSUMED appointment effect (demand smoothing) with
           the dispatch policy.

  PAIRED   Identical patients in every scenario: same arrival instants, same
           true triage level, same consultation duration per patient (preset
           via the project's trace-replay fields). Only the scheduling policy
           differs. This isolates the dispatch policy and is the design used
           for the ablation, fairness and sensitivity analyses.

All inputs are synthetic (config.py defaults, tier 3 of the data-provenance
hierarchy). Nothing here is observed hospital data.

Usage:  python chapter6_experiments.py [--reps 100] [--sens-reps 50] [--quick]
"""

import argparse
import os
import copy
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

PROJECT = Path(os.environ.get("SIM_PROJECT", Path(__file__).resolve().parent.parent))
OUT = Path(__file__).resolve().parent.parent / "data"
sys.path.insert(0, str(PROJECT))

from simulation import config, forecasting, rng  # noqa: E402
from simulation.arrivals import generate_arrival_schedule, sample_consultation_time  # noqa: E402
from simulation.model_baseline import run_baseline_replication  # noqa: E402
from simulation.model_hybrid import run_hybrid_replication  # noqa: E402
from simulation.patient import TriageLevel  # noqa: E402

DEFAULTS = {k: copy.deepcopy(getattr(config, k)) for k in dir(config) if k.isupper()}
LEVELS = [TriageLevel.EMERGENCY, TriageLevel.URGENT, TriageLevel.ROUTINE]


# ---------------------------------------------------------------- config
def set_params(**kw):
    """Reset config to the project defaults, then apply overrides and
    recompute the module-level derived constants (they are computed at import)."""
    for k, v in DEFAULTS.items():
        setattr(config, k, copy.deepcopy(v))
    for k, v in kw.items():
        setattr(config, k, v)
    config._WALKIN_HOURLY_RATE = 60.0 / config.MEAN_INTERARRIVAL_WALKIN
    config.TARGET_HOURLY_ARRIVAL_RATE = (
        config._WALKIN_HOURLY_RATE * config.BOOKED_FRACTION / (1 - config.BOOKED_FRACTION)
    )


# ---------------------------------------------------------------- schedule
def make_paired_events(rep, no_show_p=0.0, slots_per_window=None):
    """One day's arrivals with true triage and service time preset per patient.
    Returns (events, capacities). Extra random draws use their own streams so
    they never perturb the project's arrival/booking/late_noise streams.
    slots_per_window overrides the forecast-derived capacity (booking sweep)."""
    streams = rng.make_streams(rep)
    caps = forecasting.build_window_capacities(config.SIM_DURATION_MINUTES)
    if slots_per_window is not None:
        caps = {w: int(slots_per_window) for w in caps}
    events = generate_arrival_schedule(streams, caps, config.SIM_DURATION_MINUTES,
                                       booked_as_unscheduled=False)
    extra = np.random.SeedSequence([config.RANDOM_SEED_BASE, rep, 99]).spawn(3)
    r_tri, r_svc, r_ns = (np.random.default_rng(s) for s in extra)
    weights = [config.TRIAGE_MIX[l.value] for l in LEVELS]
    kept = []
    for e in events:
        if e.has_booking and no_show_p > 0 and r_ns.random() < no_show_p:
            continue
        kept.append(e)
    for e in kept:
        e.preset_triage_level = r_tri.choice(LEVELS, p=weights)
        e.recorded_service_minutes = sample_consultation_time(r_svc)
    return kept, caps


def variant_events(events, variant):
    """Copies of the event list shaped for each policy variant."""
    ev = copy.deepcopy(events)
    if variant == "priority_only":      # no slots: bookings arrive as ordinary patients, same instants
        for e in ev:
            e.has_booking, e.booked_slot_time, e.window_id = False, None, None
    elif variant == "slot_only":        # no priority queue: every non-slot patient is Routine
        for e in ev:
            e.preset_triage_level = TriageLevel.ROUTINE
    return ev


# ---------------------------------------------------------------- metrics
def queue_stats(samples):
    s = pd.DataFrame(samples)
    if s.empty:
        return float("nan"), float("nan")
    return float(s["total"].mean()), float(s["total"].max())


def rep_metrics(records, samples, busy, elapsed, truth, scenario, rep, n_doc):
    df = pd.DataFrame(records)
    df = df.merge(truth, on="patient_id", how="left")
    util = sum(busy.values()) / (n_doc * elapsed)
    mq, pq = queue_stats(samples)
    row = {"scenario": scenario, "replication": rep, "n_patients": len(df),
           "mean_wait": df.wait_time.mean(), "median_wait": df.wait_time.median(),
           "p90_wait": df.wait_time.quantile(0.9), "max_wait": df.wait_time.max(),
           "pct_wait_gt30": (df.wait_time > 30).mean(),
           "utilisation": util, "elapsed_min": elapsed, "mean_queue_len": mq, "peak_queue_len": pq,
           "pct_bookings_honoured": float((~df[df.booked_orig].booking_forfeited).mean())
           if df.booked_orig.any() else float("nan")}
    for lvl in ("EMERGENCY", "URGENT", "ROUTINE"):
        d = df[df.true_triage == lvl].wait_time
        row[f"mean_wait_{lvl.lower()}"] = d.mean() if len(d) else float("nan")
        row[f"p90_wait_{lvl.lower()}"] = d.quantile(0.9) if len(d) else float("nan")
        row[f"pct_gt30_{lvl.lower()}"] = (d > 30).mean() if len(d) else float("nan")
    for flag, name in ((True, "booked"), (False, "walkin")):
        d = df[df.booked_orig == flag].wait_time
        row[f"mean_wait_{name}"] = d.mean() if len(d) else float("nan")
    for q in ("PRIORITY", "TIME_SLOT", "FCFS"):
        d = df[df.queue_type == q].wait_time
        row[f"mean_wait_q_{q.lower()}"] = d.mean() if len(d) else float("nan")
    row["n_booked"] = int(df.booked_orig.sum())
    return row, df


def run_variant(variant, events, caps, rep):
    ev = variant_events(events, variant)
    truth = pd.DataFrame({
        "patient_id": range(1, len(events) + 1),
        "true_triage": [e.preset_triage_level.value for e in events],
        "booked_orig": [e.has_booking for e in events],
    })
    if variant == "fcfs":
        rec, samp, busy, el = run_baseline_replication(rep, schedule=ev)
    else:
        use_caps = {} if variant == "priority_only" else caps
        rec, samp, busy, el = run_hybrid_replication(rep, schedule=ev, capacities=use_caps)
    return rep_metrics(rec, samp, busy, el, truth, variant, rep, config.N_DOCTORS)


# ---------------------------------------------------------------- summaries
def ci(x, conf=0.95):
    x = np.asarray(x, float)
    x = x[~np.isnan(x)]
    if len(x) < 2:
        return (float(x.mean()) if len(x) else np.nan), np.nan, np.nan
    m, se = x.mean(), stats.sem(x)
    if se == 0:
        return m, m, m
    lo, hi = stats.t.interval(conf, len(x) - 1, loc=m, scale=se)
    return m, lo, hi


def summarise(rep_df, cols):
    rows = []
    for sc, g in rep_df.groupby("scenario"):
        r = {"scenario": sc, "n_reps": len(g)}
        for c in cols:
            m, lo, hi = ci(g[c])
            r[f"{c}_mean"], r[f"{c}_lo"], r[f"{c}_hi"] = m, lo, hi
        rows.append(r)
    return pd.DataFrame(rows)


def paired_diff(rep_df, a, b, cols):
    """Per-replication difference (a - b) with a t-based 95% CI."""
    A = rep_df[rep_df.scenario == a].set_index("replication")
    B = rep_df[rep_df.scenario == b].set_index("replication")
    rows = []
    for c in cols:
        d = (A[c] - B[c]).dropna()
        m, lo, hi = ci(d)
        rows.append({"comparison": f"{a} - {b}", "metric": c, "mean_diff": m, "ci_lo": lo, "ci_hi": hi,
                     "n": len(d), "ci_excludes_zero": bool(lo > 0 or hi < 0) if not np.isnan(lo) else False})
    return pd.DataFrame(rows)


KEY = ["mean_wait", "median_wait", "p90_wait", "max_wait", "pct_wait_gt30", "utilisation",
       "mean_queue_len", "peak_queue_len", "n_patients", "elapsed_min",
       "mean_wait_emergency", "mean_wait_urgent", "mean_wait_routine",
       "p90_wait_emergency", "p90_wait_urgent", "p90_wait_routine",
       "pct_gt30_emergency", "pct_gt30_urgent", "pct_gt30_routine",
       "mean_wait_booked", "mean_wait_walkin", "pct_bookings_honoured"]
DIFF_COLS = ["mean_wait", "median_wait", "p90_wait", "pct_wait_gt30", "max_wait", "p90_wait_routine",
             "pct_gt30_emergency", "utilisation", "mean_queue_len", "peak_queue_len",
             "mean_wait_emergency", "mean_wait_urgent", "mean_wait_routine", "mean_wait_booked",
             "mean_wait_walkin", "pct_gt30_routine"]


# ---------------------------------------------------------------- experiments
def exp_native(reps):
    """Project Auto-mode pipeline, current config, demand-smoothing assumption."""
    set_params()
    rows = []
    for rep in range(reps):
        for name, fn in (("hybrid", run_hybrid_replication), ("fcfs", run_baseline_replication)):
            rec, samp, busy, el = fn(rep)
            df = pd.DataFrame(rec)
            mq, pq = queue_stats(samp)
            r = {"scenario": name, "replication": rep, "n_patients": len(df),
                 "mean_wait": df.wait_time.mean(), "median_wait": df.wait_time.median(),
                 "p90_wait": df.wait_time.quantile(0.9), "pct_wait_gt30": (df.wait_time > 30).mean(),
                 "utilisation": sum(busy.values()) / (config.N_DOCTORS * el),
                 "mean_queue_len": mq, "peak_queue_len": pq, "elapsed_min": el}
            for lvl in ("EMERGENCY", "URGENT", "ROUTINE"):
                d = df[df.triage_level == lvl].wait_time
                r[f"mean_wait_{lvl.lower()}"] = d.mean() if len(d) else float("nan")
            rows.append(r)
    return pd.DataFrame(rows)


def exp_paired(reps, variants=("fcfs", "hybrid"), no_show_p=0.0, slots_per_window=None, keep_patients=False):
    rows, pats = [], []
    for rep in range(reps):
        events, caps = make_paired_events(rep, no_show_p, slots_per_window)
        for v in variants:
            r, df = run_variant(v, events, caps, rep)
            rows.append(r)
            if keep_patients:
                df["scenario"], df["replication"] = v, rep
                pats.append(df[["scenario", "replication", "patient_id", "wait_time", "true_triage",
                                "booked_orig", "queue_type"]])
    return pd.DataFrame(rows), (pd.concat(pats) if keep_patients else None)


def sensitivity(reps):
    """One-factor-at-a-time sweeps, hybrid vs FCFS, paired patients."""
    # Booking sweep holds expected daily demand constant (~104.5 patients:
    # walk-ins 56.5 + 16 windows x 3 slots) and moves patients between the
    # walk-in and booked streams. value = slots per 30-min window.
    base_total = (60.0 / DEFAULTS["MEAN_INTERARRIVAL_WALKIN"]) * 8 + 16 * 3

    def booking_point(k):
        walkin_per_day = base_total - 16 * k
        return {"MEAN_INTERARRIVAL_WALKIN": 60.0 / (walkin_per_day / 8.0)}

    sweeps = {
        "doctors": [("N_DOCTORS", v, {"N_DOCTORS": v}) for v in (2, 3, 4, 5)],
        "booking_share": [("slots_per_window", k, booking_point(k)) for k in (0, 1, 3, 5)],
        "priority_mix": [("urgent+emergency", v, {"TRIAGE_MIX": m}) for v, m in (
            (0.10, {"EMERGENCY": 0.03, "URGENT": 0.07, "ROUTINE": 0.90}),
            (0.30, {"EMERGENCY": 0.10, "URGENT": 0.20, "ROUTINE": 0.70}),
            (0.45, {"EMERGENCY": 0.15, "URGENT": 0.30, "ROUTINE": 0.55}),
            (0.60, {"EMERGENCY": 0.20, "URGENT": 0.40, "ROUTINE": 0.40}))],
        "arrival_intensity": [("MEAN_INTERARRIVAL_WALKIN", v, {"MEAN_INTERARRIVAL_WALKIN": v})
                              for v in (12.0, 8.5, 7.0, 6.0)],
        "no_show": [("no_show_p", v, {}) for v in (0.0, 0.1, 0.2, 0.3)],
        "grace_period": [("GRACE_PERIOD_MINUTES", v, {"GRACE_PERIOD_MINUTES": v}) for v in (5, 10, 15, 20)],
    }
    out_rows, diff_rows = [], []
    for sweep, points in sweeps.items():
        for pname, val, ov in points:
            set_params(**ov)
            ns = val if sweep == "no_show" else 0.0
            spw = val if sweep == "booking_share" else None
            rdf, _ = exp_paired(reps, ("fcfs", "hybrid"), no_show_p=ns, slots_per_window=spw)
            rdf["sweep"], rdf["param"], rdf["value"] = sweep, pname, val
            out_rows.append(rdf)
            d = paired_diff(rdf, "hybrid", "fcfs", DIFF_COLS)
            d["sweep"], d["param"], d["value"] = sweep, pname, val
            hy = rdf[rdf.scenario == "hybrid"]
            d["offered_load_est"] = np.nan
            diff_rows.append(d)
            print(f"  sensitivity {sweep}={val}: done", file=sys.stderr)
    set_params()
    return pd.concat(out_rows), pd.concat(diff_rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=100)
    ap.add_argument("--sens-reps", type=int, default=50)
    ap.add_argument("--quick", action="store_true", help="tiny run to check the pipeline")
    a = ap.parse_args()
    if a.quick:
        a.reps, a.sens_reps = 3, 3
    OUT.mkdir(exist_ok=True)
    t0 = time.time()

    print("E1 native Auto-mode pipeline", file=sys.stderr)
    nat = exp_native(a.reps)
    nat.to_csv(OUT / "e1_native_replications.csv", index=False)
    cols = [c for c in nat.columns if c not in ("scenario", "replication")]
    summarise(nat, cols).to_csv(OUT / "e1_native_summary.csv", index=False)
    paired_diff(nat, "hybrid", "fcfs", [c for c in cols if c != "n_patients"]).to_csv(
        OUT / "e1_native_paired_diff.csv", index=False)

    print("E2 paired design: FCFS vs hybrid (+ ablation)", file=sys.stderr)
    set_params()
    abl, pats = exp_paired(a.reps, ("fcfs", "slot_only", "priority_only", "hybrid"), keep_patients=True)
    abl.to_csv(OUT / "e2_paired_replications.csv", index=False)
    summarise(abl, KEY).to_csv(OUT / "e2_paired_summary.csv", index=False)
    pd.concat([paired_diff(abl, v, "fcfs", DIFF_COLS) for v in ("hybrid", "slot_only", "priority_only")]
              ).to_csv(OUT / "e2_paired_diff_vs_fcfs.csv", index=False)
    paired_diff(abl, "hybrid", "priority_only", DIFF_COLS).to_csv(OUT / "e2_hybrid_vs_priority_only.csv", index=False)
    # patient-level sample for distribution plots (first 30 replications only, to keep the file small)
    pats[pats.replication < 30].to_csv(OUT / "e2_patient_level_first30reps.csv", index=False)

    print("E3 sensitivity sweeps", file=sys.stderr)
    srep, sdiff = sensitivity(a.sens_reps)
    srep.to_csv(OUT / "e3_sensitivity_replications.csv", index=False)
    sdiff.drop(columns=["offered_load_est"]).to_csv(OUT / "e3_sensitivity_paired_diff.csv", index=False)
    ssum = []
    for (sw, val), g in srep.groupby(["sweep", "value"]):
        s = summarise(g, ["mean_wait", "mean_wait_routine", "mean_wait_emergency", "utilisation",
                          "n_patients", "n_booked"])
        s["sweep"], s["value"] = sw, val
        ssum.append(s)
    pd.concat(ssum).to_csv(OUT / "e3_sensitivity_summary.csv", index=False)

    meta = {"project_path": str(PROJECT), "reps_main": a.reps, "reps_sensitivity": a.sens_reps,
            "seed_base": DEFAULTS["RANDOM_SEED_BASE"], "defaults": {k: str(v) for k, v in DEFAULTS.items()},
            "runtime_seconds": round(time.time() - t0, 1)}
    pd.Series(meta).to_json(OUT / "run_metadata.json", indent=2)
    print(f"done in {time.time()-t0:.0f}s", file=sys.stderr)


if __name__ == "__main__":
    main()
