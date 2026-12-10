"""
TimeSlotManager (Section 4.4.3 / Figure 4.2 "TSM").

Tracks pre-booked patients grouped into discrete windows spanning the
operating day. Implements:

- ``check_in`` -- pseudocode 4.4.4(b) CheckIn: honours the booking if the
  patient checks in within the grace period, otherwise flags the booking as
  forfeited so the caller (classifier.assign_patient) re-routes the patient
  through triage.
- ``is_window_full`` / ``find_interruptible_occupant`` / ``requeue_at_front``
  -- support pseudocode 4.4.4(c), HandleArrival_DuringFullSlotWindow. A
  window is considered full once the number of slot patients currently in
  service for that window reaches its booked capacity (populated at setup
  from forecasting.compute_slot_capacity). Only an occupant whose
  consultation has not yet started (still within the DOCTOR_CALL_IN_DELAY,
  see config.py) can be interrupted and requeued.
- The current-window vs. early-arrival pop distinction used by the
  Dispatcher's tiers 2 and 4 (4.4.4d).
"""

from collections import deque
from typing import Dict, List, Optional

from simulation import config
from simulation.patient import Patient


class TimeSlotManager:
    def __init__(self, capacity: Optional[Dict[int, int]] = None, default_capacity: int = 1):
        self._windows: Dict[int, deque] = {}
        self._in_service: Dict[int, List[Patient]] = {}
        self.capacity: Dict[int, int] = dict(capacity) if capacity else {}
        self._default_capacity = default_capacity

    @staticmethod
    def window_id_for(t: float) -> int:
        return int(t // config.SLOT_WINDOW_LENGTH_MINUTES)

    def check_in(self, patient: Patient, now: float) -> bool:
        """4.4.4(b) CheckIn. Returns True iff the booking is honoured. Only
        lateness matters: a patient checking in early, by any margin, is
        always honoured -- matches the Chapter 4 pseudocode's signed delta
        (CurrentTime() - bookedSlotTime, not an absolute difference) and its
        prose ("forfeits their slot" only if they arrive "after the grace
        period has elapsed"). An earlier version used abs(), which also
        incorrectly forfeited patients who arrived well before their slot."""
        delta = now - patient.booked_slot_time
        if delta <= config.GRACE_PERIOD_MINUTES:
            return True
        patient.booking_forfeited = True
        return False

    def enqueue(self, patient: Patient) -> None:
        wid = patient.booked_window_id
        self._windows.setdefault(wid, deque()).append(patient)

    def has_patient_in_current_window(self, now: float) -> bool:
        wid = self.window_id_for(now)
        return bool(self._windows.get(wid))

    def pop_earliest_in_window(self, now: float) -> Patient:
        wid = self.window_id_for(now)
        return self._windows[wid].popleft()

    def pop_earliest_slot(self) -> Patient:
        """Fallback pop (4.4.4d tier 4) for slot patients who arrived before
        their own window -- earliest booked_slot_time across all non-empty
        windows."""
        candidates = [(w[0].booked_slot_time, wid) for wid, w in self._windows.items() if w]
        _, wid = min(candidates)
        return self._windows[wid].popleft()

    def not_empty(self) -> bool:
        return any(self._windows.values())

    def requeue_at_front(self, patient: Patient) -> None:
        """4.4.4(c): displaced slot occupant keeps precedence over FCFS,
        yields only to the Priority Queue."""
        self.end_service(patient)
        patient.requeued_after_preemption = True
        patient.consultation_started = False
        wid = patient.booked_window_id
        self._windows.setdefault(wid, deque()).appendleft(patient)

    def start_service(self, patient: Patient) -> None:
        wid = patient.booked_window_id
        self._in_service.setdefault(wid, []).append(patient)

    def end_service(self, patient: Patient) -> None:
        wid = patient.booked_window_id
        occupants = self._in_service.get(wid, [])
        if patient in occupants:
            occupants.remove(patient)

    def is_window_full(self, window_id: int) -> bool:
        cap = self.capacity.get(window_id, self._default_capacity)
        return len(self._in_service.get(window_id, [])) >= cap

    def find_interruptible_occupant(self, window_id: int) -> Optional[Patient]:
        for occupant in self._in_service.get(window_id, []):
            if not occupant.consultation_started:
                return occupant
        return None

    def __len__(self) -> int:
        return sum(len(w) for w in self._windows.values())
