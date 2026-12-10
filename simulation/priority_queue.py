"""
PriorityQueueManager (Section 4.4.2 / Figure 4.2 "PQM").

Holds Emergency and Urgent patients. Served ahead of every other queue by
the Dispatcher (4.4.4d). Ordering follows ordering.sort_key -- i.e. higher
priority_score first, earlier ordering_timestamp breaks ties (4.4.4e).
"""

import heapq
import itertools

from simulation.ordering import sort_key
from simulation.patient import Patient


class PriorityQueueManager:
    def __init__(self):
        self._heap = []
        self._counter = itertools.count()  # heap tie-break stabiliser, never compares Patients

    def insert(self, patient: Patient) -> None:
        heapq.heappush(self._heap, (sort_key(patient), next(self._counter), patient))

    def pop_highest(self) -> Patient:
        _, _, patient = heapq.heappop(self._heap)
        return patient

    def not_empty(self) -> bool:
        return len(self._heap) > 0

    def __len__(self) -> int:
        return len(self._heap)
