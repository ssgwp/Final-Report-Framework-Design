"""
Metrics collection and aggregation, implementing the evaluation metrics
defined in Chapter 3: average/median waiting time (overall and by patient
class), queue length/congestion, doctor utilisation, patient throughput,
and time-slot performance (booking honour rate).
"""

from typing import Dict, List

import numpy as np
import pandas as pd
from scipy import stats

from simulation.patient import Patient


def patient_to_record(patient: Patient, scenario: str, replication: int) -> dict:
    return {
        "scenario": scenario,
        "replication": replication,
        "patient_id": patient.patient_id,
        "has_booking": patient.has_booking,
        "booking_forfeited": patient.booking_forfeited,
        "triage_level": patient.triage_level.value if patient.triage_level else None,
        "queue_type": patient.queue_type.value if patient.queue_type else None,
        "arrival_time": patient.arrival_time,
        "assigned_time": patient.assigned_time,
        "service_start": patient.service_start,
        "service_end": patient.service_end,
        "wait_time": patient.wait_time(),
        "requeued_after_preemption": patient.requeued_after_preemption,
    }


def aggregate_replication(patient_records: List[dict], scenario: str, replication: int,
                           doctor_busy_seconds: Dict[int, float], n_doctors: int,
                           sim_duration_minutes: float) -> dict:
    """One summary row per (scenario, replication): mean/median wait overall
    and by patient class, throughput, and doctor utilisation."""
    df = pd.DataFrame(patient_records)
    result = {
        "scenario": scenario,
        "replication": replication,
        "throughput": len(df),
        "mean_wait": df["wait_time"].mean() if len(df) else float("nan"),
        "median_wait": df["wait_time"].median() if len(df) else float("nan"),
        "doctor_utilisation": sum(doctor_busy_seconds.values()) / (n_doctors * sim_duration_minutes),
    }
    if len(df):
        by_class = df.groupby("triage_level", dropna=False)["wait_time"].mean()
        for level in ("EMERGENCY", "URGENT", "ROUTINE"):
            result[f"mean_wait_{level.lower()}"] = by_class.get(level, float("nan"))
        by_queue = df.groupby("queue_type", dropna=False)["wait_time"].mean()
        for qtype in ("PRIORITY", "TIME_SLOT", "FCFS"):
            result[f"mean_wait_{qtype.lower()}"] = by_queue.get(qtype, float("nan"))

        # Time-slot performance (4.4.4b/c): what fraction of booked patients
        # kept their slot (checked in within the grace period and were never
        # bumped by an emergency) versus were forfeited/demoted to FCFS.
        # Not meaningful for the baseline scenario, which has no booking or
        # grace-period concept at all -- booking_forfeited is never set
        # there, so this trivially reads 100% for baseline by construction.
        booked = df[df["has_booking"]]
        result["pct_bookings_honoured"] = (
            float((~booked["booking_forfeited"]).mean()) if len(booked) else float("nan")
        )
    return result


def summarise_across_replications(replication_summary_df: pd.DataFrame,
                                   confidence: float = 0.95) -> pd.DataFrame:
    """Mean / std / confidence interval across replications, computed on the
    replication-level summary statistics (not raw per-patient waits) so
    that the CI respects independence between replications."""
    metric_cols = [c for c in replication_summary_df.columns if c not in ("scenario", "replication")]
    rows = []
    for scenario, group in replication_summary_df.groupby("scenario"):
        row = {"scenario": scenario, "n_replications": len(group)}
        for col in metric_cols:
            values = group[col].dropna().to_numpy()
            if len(values) < 2:
                row[f"{col}_mean"] = values.mean() if len(values) else float("nan")
                row[f"{col}_std"] = float("nan")
                row[f"{col}_ci_low"] = float("nan")
                row[f"{col}_ci_high"] = float("nan")
                continue
            mean = values.mean()
            sem = stats.sem(values)
            if sem == 0:
                # Every replication produced an identical value (e.g.
                # pct_bookings_honoured is trivially 1.0 for every baseline
                # replication, since the baseline has no forfeiture concept
                # at all). scipy's t-distribution is undefined for scale=0
                # and emits a RuntimeWarning rather than a usable interval --
                # the correct interval for a zero-variance sample is simply
                # a zero-width one at the mean, not NaN.
                ci_low, ci_high = mean, mean
            else:
                ci_low, ci_high = stats.t.interval(confidence, len(values) - 1, loc=mean, scale=sem)
            row[f"{col}_mean"] = mean
            row[f"{col}_std"] = values.std(ddof=1)
            row[f"{col}_ci_low"] = ci_low
            row[f"{col}_ci_high"] = ci_high
        rows.append(row)
    return pd.DataFrame(rows)
