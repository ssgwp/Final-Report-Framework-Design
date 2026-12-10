"""
DoctorPool (Figure 4.2 "Doctor Resource").

A plain free-list of doctor identifiers, used by the hybrid model instead of
simpy.Resource so the custom Dispatcher (dispatcher.py) has sole authority
over assignment order. Tracks per-doctor busy time for the utilisation
metric. model_baseline.py deliberately does NOT use this class -- it uses a
native simpy.Resource instead, as an independent implementation cross-check.
"""

from collections import deque
from typing import Dict

from simulation.patient import Patient


class DoctorPool:
    def __init__(self, n_doctors: int):
        self.n_doctors = n_doctors
        self._free = deque(range(n_doctors))
        self.current_patient: Dict[int, Patient] = {}
        self.busy_seconds: Dict[int, float] = {i: 0.0 for i in range(n_doctors)}
        self._busy_since: Dict[int, float] = {}

    def free_count(self) -> int:
        return len(self._free)

    def acquire(self, patient: Patient, now: float) -> int:
        doctor_id = self._free.popleft()
        self.current_patient[doctor_id] = patient
        self._busy_since[doctor_id] = now
        return doctor_id

    def release(self, doctor_id: int, now: float) -> None:
        self.busy_seconds[doctor_id] += now - self._busy_since.pop(doctor_id)
        del self.current_patient[doctor_id]
        self._free.append(doctor_id)

    def total_busy_seconds(self) -> float:
        return sum(self.busy_seconds.values())
