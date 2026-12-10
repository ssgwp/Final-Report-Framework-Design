"""
FCFSQueueManager (Section 4.4.1 / Figure 4.2 "FQM").

Strict arrival-order queue for routine, non-slot patients, and for
booking-forfeited patients demoted per 4.4.4(b) (always appended at the
back -- no residual priority from a forfeited booking).
"""

from collections import deque

from simulation.patient import Patient


class FCFSQueueManager:
    def __init__(self):
        self._queue = deque()

    def enqueue_at_back(self, patient: Patient) -> None:
        self._queue.append(patient)

    def pop_earliest(self) -> Patient:
        return self._queue.popleft()

    def not_empty(self) -> bool:
        return len(self._queue) > 0

    def __len__(self) -> int:
        return len(self._queue)
