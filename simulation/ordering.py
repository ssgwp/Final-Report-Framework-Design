"""
Shared tie-break comparator implementing pseudocode 4.4.4(e), CompareForTie.

Used by every queue manager (priority_queue.py, time_slot_manager.py) so the
tie-breaking rule described in Chapter 4 has exactly one implementation.
Patients are ordered by descending priority_score, then ascending
ordering_timestamp (earlier arrival/registration wins on a tie).
"""

from simulation.patient import Patient


def sort_key(patient: Patient):
    return (-patient.priority_score, patient.ordering_timestamp)
