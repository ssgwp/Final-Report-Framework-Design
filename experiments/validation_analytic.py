"""
Verification of the project's SimPy models against analytical queueing results
(outline section 6.7 / 7.7). Uses the project's real model functions with
explicit Poisson schedules and preset service times; no project file is changed.

V1  FCFS baseline  vs Erlang-C (M/M/c), c in {1,3}, rho in {0.5,0.8,0.9}
V2  FCFS baseline  vs Pollaczek-Khinchine (M/G/1, lognormal service, config mean/sd)
V3  Hybrid (priority-only, 1 doctor) vs Cobham's non-preemptive priority M/G/1
    formula, plus Kleinrock conservation (load-weighted mean wait = FCFS wait)
V4  Hybrid with no bookings and all-Routine patients reproduces the baseline
    patient-by-patient (cross-model check)
V5  Extreme-condition checks (many doctors -> ~0 wait; overload -> waits grow;
    throughput and busy time identical across policies)

Steady-state runs use warm-up deletion: patients arriving in the first 10% of
the horizon are discarded. (The Chapter 6 experiments are terminating
single-day simulations that start empty at clinic opening; no warm-up needed.)
"""
import copy
import os
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

PROJECT = Path(os.environ.get("SIM_PROJECT", Path(__file__).resolve().parent.parent))
OUT = Path(__file__).resolve().parent.parent / "data"
sys.path.insert(0, str(PROJECT))
from simulation import config  # noqa: E402
from simulation.arrivals import ArrivalEvent  # noqa: E402
from simulation.model_baseline import run_baseline_replication  # noqa: E402
from simulation.model_hybrid import run_hybrid_replication  # noqa: E402
from simulation.patient import TriageLevel  # noqa: E402

DEF = {k: copy.deepcopy(getattr(config, k)) for k in dir(config) if k.isupper()}


def reset(**kw):
    for k, v in DEF.items():
        setattr(config, k, copy.deepcopy(v))
    for k, v in kw.items():
        setattr(config, k, v)


def erlang_c_wq(c, lam, mu):
    a = lam / mu
    rho = a / c
    s = sum(a ** k / math.factorial(k) for k in range(c))
    top = a ** c / (math.factorial(c) * (1 - rho))
    pw = top / (s + top)
    return pw / (c * mu - lam)


def poisson_schedule(rng, lam, horizon, svc_fn, triage_fn=None):
    t, ev = 0.0, []
    while True:
        t += rng.exponential(1.0 / lam)
        if t >= horizon:
            break
        e = ArrivalEvent(time=t, has_booking=False)
        e.recorded_service_minutes = svc_fn(rng)
        e.preset_triage_level = triage_fn(rng) if triage_fn else TriageLevel.ROUTINE
        ev.append(e)
    return ev


def mean_wait(records, warm):
    d = pd.DataFrame(records)
    return d[d.arrival_time >= warm]


def ci(x):
    x = np.asarray(x, float)
    m, se = x.mean(), stats.sem(x)
    lo, hi = stats.t.interval(0.95, len(x) - 1, loc=m, scale=se)
    return m, lo, hi


rows = []
HOR, REPS = 60000.0, 20


def v1():
    for c in (1, 3):
        for rho in (0.5, 0.8, 0.9):
            mu = 1 / 12.0
            lam = rho * c * mu
            reset(N_DOCTORS=c, SIM_DURATION_MINUTES=HOR)
            ests = []
            for r in range(REPS):
                g = np.random.default_rng(1000 + r)
                ev = poisson_schedule(g, lam, HOR, lambda g_: g_.exponential(12.0))
                rec, _, _, _ = run_baseline_replication(r, schedule=ev)
                ests.append(mean_wait(rec, 0.1 * HOR).wait_time.mean())
            m, lo, hi = ci(ests)
            th = erlang_c_wq(c, lam, mu)
            rows.append({"test": "V1 M/M/c baseline", "case": f"c={c}, rho={rho}", "analytic_Wq": th,
                         "sim_mean": m, "ci_lo": lo, "ci_hi": hi, "analytic_inside_CI": lo <= th <= hi,
                         "rel_error_pct": 100 * (m - th) / th})


def lognorm_fn(g):
    mean, sd = DEF["CONSULT_MEAN_MINUTES"], DEF["CONSULT_SD_MINUTES"]
    s2 = np.log(1 + (sd / mean) ** 2)
    return g.lognormal(np.log(mean) - s2 / 2, np.sqrt(s2))


def v2():
    mean, sd = DEF["CONSULT_MEAN_MINUTES"], DEF["CONSULT_SD_MINUTES"]
    es2 = sd ** 2 + mean ** 2
    for rho in (0.5, 0.8, 0.9):
        lam = rho / mean
        reset(N_DOCTORS=1, SIM_DURATION_MINUTES=HOR)
        ests = []
        for r in range(REPS):
            g = np.random.default_rng(2000 + r)
            ev = poisson_schedule(g, lam, HOR, lognorm_fn)
            rec, _, _, _ = run_baseline_replication(r, schedule=ev)
            ests.append(mean_wait(rec, 0.1 * HOR).wait_time.mean())
        m, lo, hi = ci(ests)
        th = lam * es2 / (2 * (1 - rho))
        rows.append({"test": "V2 M/G/1 baseline (lognormal)", "case": f"rho={rho}", "analytic_Wq": th,
                     "sim_mean": m, "ci_lo": lo, "ci_hi": hi, "analytic_inside_CI": lo <= th <= hi,
                     "rel_error_pct": 100 * (m - th) / th})


def v3():
    mix = {TriageLevel.EMERGENCY: 0.10, TriageLevel.URGENT: 0.20, TriageLevel.ROUTINE: 0.70}
    lv, pr = list(mix), list(mix.values())
    mu, rho = 1 / 12.0, 0.85
    lam = rho * mu
    reset(N_DOCTORS=1, SIM_DURATION_MINUTES=HOR)
    per = {l: [] for l in lv}
    allw, fc = [], []
    for r in range(REPS):
        g = np.random.default_rng(3000 + r)
        ev = poisson_schedule(g, lam, HOR, lambda g_: g_.exponential(12.0),
                              lambda g_: g_.choice(lv, p=pr))
        rec, _, _, _ = run_hybrid_replication(r, schedule=copy.deepcopy(ev), capacities={})
        d = mean_wait(rec, 0.1 * HOR)
        for l in lv:
            per[l].append(d[d.triage_level == l.value].wait_time.mean())
        allw.append(d.wait_time.mean())
        rec2, _, _, _ = run_baseline_replication(r, schedule=copy.deepcopy(ev))
        fc.append(mean_wait(rec2, 0.1 * HOR).wait_time.mean())
    W0 = lam * (2 * 12.0 ** 2) / 2
    sig = 0.0
    for l in lv:
        p = mix[l]
        s_prev, sig = sig, sig + rho * p
        th = W0 / ((1 - s_prev) * (1 - sig))
        m, lo, hi = ci(per[l])
        rows.append({"test": "V3 priority M/M/1 (Cobham)", "case": l.value, "analytic_Wq": th, "sim_mean": m,
                     "ci_lo": lo, "ci_hi": hi, "analytic_inside_CI": lo <= th <= hi,
                     "rel_error_pct": 100 * (m - th) / th})
    th_fcfs = rho / (mu - lam)
    m, lo, hi = ci(allw)
    rows.append({"test": "V3 conservation (all-class mean wait, hybrid)", "case": "rho=0.85",
                 "analytic_Wq": th_fcfs, "sim_mean": m, "ci_lo": lo, "ci_hi": hi,
                 "analytic_inside_CI": lo <= th_fcfs <= hi, "rel_error_pct": 100 * (m - th_fcfs) / th_fcfs})


def v4():
    reset(N_DOCTORS=3, SIM_DURATION_MINUTES=2000.0)
    worst, n = 0.0, 0
    for r in range(10):
        g = np.random.default_rng(4000 + r)
        ev = poisson_schedule(g, 0.2, 2000.0, lognorm_fn)
        h, _, _, _ = run_hybrid_replication(r, schedule=copy.deepcopy(ev), capacities={})
        b, _, _, _ = run_baseline_replication(r, schedule=copy.deepcopy(ev))
        hh = pd.DataFrame(h).set_index("patient_id").wait_time
        bb = pd.DataFrame(b).set_index("patient_id").wait_time
        worst = max(worst, float((hh - bb.reindex(hh.index)).abs().max()))
        n += len(hh)
    rows.append({"test": "V4 hybrid(no slots, all routine) == baseline", "case": f"{n} patients, 10 reps",
                 "analytic_Wq": 0.0, "sim_mean": worst, "ci_lo": np.nan, "ci_hi": np.nan,
                 "analytic_inside_CI": worst < 1e-9, "rel_error_pct": np.nan})


def v5():
    # (a) many doctors -> waiting ~ 0
    reset(N_DOCTORS=30, SIM_DURATION_MINUTES=2000.0)
    g = np.random.default_rng(5000)
    ev = poisson_schedule(g, 0.2, 2000.0, lognorm_fn)
    h, _, _, _ = run_hybrid_replication(0, schedule=copy.deepcopy(ev), capacities={})
    mw = pd.DataFrame(h).wait_time.max()
    rows.append({"test": "V5a extreme: 30 doctors, max wait ~ 0", "case": "lambda=0.2/min", "analytic_Wq": 0.0,
                 "sim_mean": mw, "ci_lo": np.nan, "ci_hi": np.nan, "analytic_inside_CI": mw < 1e-6,
                 "rel_error_pct": np.nan})
    # (b) overload -> mean wait of late arrivals far exceeds early arrivals
    reset(N_DOCTORS=1, SIM_DURATION_MINUTES=1000.0)
    g = np.random.default_rng(5001)
    ev = poisson_schedule(g, 0.12, 1000.0, lognorm_fn)
    b, _, _, _ = run_baseline_replication(0, schedule=copy.deepcopy(ev))
    d = pd.DataFrame(b)
    early, late = d[d.arrival_time < 200].wait_time.mean(), d[d.arrival_time > 800].wait_time.mean()
    rows.append({"test": "V5b extreme: rho=1.44, waits grow over time", "case": "early vs late arrivals",
                 "analytic_Wq": early, "sim_mean": late, "ci_lo": np.nan, "ci_hi": np.nan,
                 "analytic_inside_CI": late > 5 * early, "rel_error_pct": np.nan})
    # (c) throughput & work conserved across policies on paired patients (single day, with bookings)
    reset()
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import chapter6_experiments as ce
    mism = 0
    for r in range(20):
        events, caps = ce.make_paired_events(r)
        a_, _, ba, _ = run_baseline_replication(r, schedule=copy.deepcopy(events))
        h_, _, bh, _ = run_hybrid_replication(r, schedule=copy.deepcopy(events), capacities=caps)
        svc_a = sum(bb for bb in ba.values())
        svc_h = sum(bb for bb in bh.values())
        # hybrid busy time includes the 0.25 min call-in delay per slot patient
        n_slot = sum(1 for p in h_ if p["queue_type"] == "TIME_SLOT")
        if len(a_) != len(h_) or abs((svc_h - n_slot * config.DOCTOR_CALL_IN_DELAY_MINUTES) - svc_a) > 1e-6:
            mism += 1
    rows.append({"test": "V5c throughput and service work equal across policies", "case": "20 paired days",
                 "analytic_Wq": 0, "sim_mean": mism, "ci_lo": np.nan, "ci_hi": np.nan,
                 "analytic_inside_CI": mism == 0, "rel_error_pct": np.nan})


if __name__ == "__main__":
    for f in (v1, v2, v3, v4, v5):
        f()
        print(f.__name__, "done", file=sys.stderr)
    reset()
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "validation_analytic.csv", index=False)
    pd.set_option("display.width", 250)
    print(df.round(3).to_string(index=False))
