"""
Triage/Classifier + Patient Arrival Handler routing logic
(Section 4.4.4a-b / Figure 4.2 "TC" + "PAH").

``TriageClassifier`` draws a 3-level triage outcome (Section 4.4.2) using
the mix configured in config.TRIAGE_MIX. ``assign_patient`` is a direct
transliteration of pseudocode 4.4.4(a) AssignPatient: it first attempts
time-slot check-in for booked patients (4.4.4b), then triages and routes
walk-ins / forfeited bookings to the Priority or FCFS queue, and triggers
the preemption check (4.4.4c) when an Emergency/Urgent patient is inserted
during a fully-booked window.
"""

import numpy as np

from simulation import config
from simulation.doctor import DoctorPool
from simulation.fcfs_queue import FCFSQueueManager
from simulation.patient import Patient, QueueType, TriageLevel
from simulation.priority_queue import PriorityQueueManager
from simulation.time_slot_manager import TimeSlotManager


class TriageClassifier:
    """3-level triage per Section 4.4.2: Emergency / Urgent / Routine,
    assigned via a simple weighted draw (config.TRIAGE_MIX) standing in for
    a checklist-based triage assessment."""

    _LEVELS = [TriageLevel.EMERGENCY, TriageLevel.URGENT, TriageLevel.ROUTINE]

    def __init__(self, rng: np.random.Generator):
        self._rng = rng
        self._weights = [config.TRIAGE_MIX[level.value] for level in self._LEVELS]

    def assign(self) -> TriageLevel:
        return self._rng.choice(self._LEVELS, p=self._weights)


def assign_patient(patient: Patient, env, tsm: TimeSlotManager, pq: PriorityQueueManager,
                    fcfs: FCFSQueueManager, doctors: DoctorPool, wakeup,
                    classifier: TriageClassifier) -> None:
    """4.4.4(a) AssignPatient."""
    if patient.has_booking:
        on_time = tsm.check_in(patient, env.now)
        if on_time:
            patient.queue_type = QueueType.TIME_SLOT
            patient.priority_score = config.SLOT_PRIORITY
            patient.ordering_timestamp = env.now
            tsm.enqueue(patient)
            wakeup.put(None)
            return
        # booking forfeited (tsm.check_in already set the flag) -- falls
        # through to triage-based classification below.

    # A trace-replay patient (simulation/data_loader.py) carries the triage
    # level actually recorded for them; only synthetic/unlabelled patients
    # get a fresh random draw here.
    triage_level = patient.preset_triage_level if patient.preset_triage_level is not None else classifier.assign()
    patient.triage_level = triage_level

    if triage_level in (TriageLevel.EMERGENCY, TriageLevel.URGENT):
        patient.queue_type = QueueType.PRIORITY
        patient.priority_score = (config.EMERGENCY_SCORE if triage_level == TriageLevel.EMERGENCY
                                   else config.URGENT_SCORE)
        patient.ordering_timestamp = env.now
        pq.insert(patient)
        _handle_arrival_during_full_slot_window(patient, env, tsm)
    else:
        patient.queue_type = QueueType.FCFS
        patient.priority_score = config.FCFS_BASE_SCORE
        patient.ordering_timestamp = env.now
        fcfs.enqueue_at_back(patient)

    wakeup.put(None)


def _handle_arrival_during_full_slot_window(patient: Patient, env, tsm: TimeSlotManager) -> None:
    """4.4.4(c) HandleArrival_DuringFullSlotWindow. The Emergency/Urgent
    patient has already been inserted into the Priority Queue unconditionally
    (4.4.4a); this only decides whether a currently-serving slot occupant is
    additionally bumped and requeued at the front of the Time-Slot Queue."""
    window_id = tsm.window_id_for(env.now)
    if not tsm.is_window_full(window_id):
        return
    occupant = tsm.find_interruptible_occupant(window_id)
    if occupant is not None and occupant.process_handle is not None:
        occupant.process_handle.interrupt()
