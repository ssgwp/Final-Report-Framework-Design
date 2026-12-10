"""
Seeding helpers ensuring the hybrid model and the pure-FCFS baseline share
aligned random streams for each replication index -- a standard
discrete-event-simulation variance-reduction technique.

Walk-ins, consultation times, and triage draws stay on independent streams
so extra late-arrival / triage draws in the hybrid model cannot shift the
walk-in sequence. Booked-patient *clock times* may differ when
config.BASELINE_UNSCHEDULED_BOOKINGS is True (baseline: morning-peaked
unscheduled arrivals; hybrid: slotted check-ins) -- that difference is the
demand-smoothing treatment, not noise.
"""

from typing import Dict

import numpy as np

from simulation import config

_STREAM_NAMES = ("arrival", "service", "triage", "booking", "late_noise")


def seed_for_replication(replication_index: int) -> int:
    return config.RANDOM_SEED_BASE + replication_index


def make_streams(replication_index: int) -> Dict[str, np.random.Generator]:
    """Independent RNG streams for a given replication, one per random-draw
    purpose. Keeping them separate (rather than one shared generator) means
    the hybrid model's extra triage/late-arrival draws never shift the
    'arrival' and 'service' streams out of alignment with the baseline
    model's -- both models see identical walk-in sequences for the same
    replication index (common random numbers)."""
    seed_sequence = np.random.SeedSequence(seed_for_replication(replication_index))
    children = seed_sequence.spawn(len(_STREAM_NAMES))
    return {name: np.random.default_rng(child) for name, child in zip(_STREAM_NAMES, children)}
