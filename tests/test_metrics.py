"""
Unit tests for simulation/metrics.py, in particular the time-slot
performance metric (pct_bookings_honoured) added to cover the "Time-slot
performance" output category -- previously computable from booking_forfeited
on every patient record, but never surfaced as a named aggregate metric.
"""

import warnings

import pandas as pd

from simulation.metrics import aggregate_replication, summarise_across_replications


def make_record(has_booking, booking_forfeited, wait_time=1.0, triage_level=None, queue_type="FCFS"):
    return {
        "has_booking": has_booking,
        "booking_forfeited": booking_forfeited,
        "triage_level": triage_level,
        "queue_type": queue_type,
        "wait_time": wait_time,
    }


def test_pct_bookings_honoured_mixed():
    records = [
        make_record(True, False),   # honoured
        make_record(True, False),   # honoured
        make_record(True, True),    # forfeited
        make_record(False, False),  # walk-in, excluded from the booked subset
    ]
    result = aggregate_replication(records, "hybrid", 0, {0: 10.0}, n_doctors=1, sim_duration_minutes=100)
    assert result["pct_bookings_honoured"] == 2 / 3


def test_pct_bookings_honoured_all_honoured():
    records = [make_record(True, False), make_record(True, False)]
    result = aggregate_replication(records, "hybrid", 0, {0: 10.0}, n_doctors=1, sim_duration_minutes=100)
    assert result["pct_bookings_honoured"] == 1.0


def test_pct_bookings_honoured_no_bookings_is_nan():
    records = [make_record(False, False), make_record(False, False)]
    result = aggregate_replication(records, "hybrid", 0, {0: 10.0}, n_doctors=1, sim_duration_minutes=100)
    assert result["pct_bookings_honoured"] != result["pct_bookings_honoured"]  # NaN != NaN


def test_pct_bookings_honoured_empty_replication():
    result = aggregate_replication([], "hybrid", 0, {0: 0.0}, n_doctors=1, sim_duration_minutes=100)
    assert "throughput" in result and result["throughput"] == 0
    assert "pct_bookings_honoured" not in result  # no per-class fields computed when df is empty


def test_summarise_zero_variance_metric_gives_degenerate_ci_not_nan():
    """Regression test: a metric that is identical across every replication
    (e.g. pct_bookings_honoured == 1.0 for every baseline replication, since
    baseline has no booking-forfeiture concept at all) has zero variance, and
    scipy's t-distribution is undefined for scale=0 -- it emits a
    RuntimeWarning and returns NaN bounds unless guarded against. The
    correct interval for a zero-variance sample is a zero-width one at the
    mean, not NaN."""
    replication_df = pd.DataFrame({
        "scenario": ["baseline"] * 5,
        "replication": range(5),
        "pct_bookings_honoured": [1.0] * 5,
    })
    with warnings.catch_warnings():
        warnings.simplefilter("error")  # any RuntimeWarning fails the test
        summary_df = summarise_across_replications(replication_df)

    row = summary_df.iloc[0]
    assert row["pct_bookings_honoured_mean"] == 1.0
    assert row["pct_bookings_honoured_std"] == 0.0
    assert row["pct_bookings_honoured_ci_low"] == 1.0
    assert row["pct_bookings_honoured_ci_high"] == 1.0
