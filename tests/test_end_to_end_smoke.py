"""
End-to-end pytest smoke test: runs one replication each of the hybrid model
and the pure-FCFS baseline and asserts basic well-formedness (Chapter 4/5
implementation plan, Section 7.5).
"""

import pandas as pd

from simulation import config
from simulation.model_baseline import run_baseline_replication
from simulation.model_hybrid import run_hybrid_replication


def test_hybrid_replication_is_well_formed():
    records, _queue_samples, doctor_busy, elapsed = run_hybrid_replication(replication_index=0)
    assert len(records) > 0

    df = pd.DataFrame(records)
    assert (df["wait_time"] >= 0).all()

    utilisation = sum(doctor_busy.values()) / (config.N_DOCTORS * elapsed)
    assert 0.0 <= utilisation <= 1.0


def test_baseline_replication_is_well_formed():
    records, _queue_samples, doctor_busy, elapsed = run_baseline_replication(replication_index=0)
    assert len(records) > 0

    df = pd.DataFrame(records)
    assert (df["wait_time"] >= 0).all()

    utilisation = sum(doctor_busy.values()) / (config.N_DOCTORS * elapsed)
    assert 0.0 <= utilisation <= 1.0


def test_priority_ordering_holds_on_aggregate_across_replications():
    """Soft check across several replications, not a single-rep hard
    assertion (a single replication can be noisy) -- mean wait should be
    Emergency <= Urgent <= Routine on average."""
    all_records = []
    for rep in range(5):
        records, _, _, _ = run_hybrid_replication(replication_index=rep)
        all_records.extend(records)

    df = pd.DataFrame(all_records)
    by_class = df.groupby("triage_level")["wait_time"].mean()

    assert by_class.get("EMERGENCY", float("inf")) <= by_class.get("URGENT", float("inf"))
    assert by_class.get("URGENT", float("inf")) <= by_class.get("ROUTINE", float("inf"))
