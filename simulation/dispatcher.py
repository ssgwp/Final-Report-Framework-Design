"""
Scheduler / Dispatcher (Section 4.4.4d-e / Figure 4.2 "SD").

``select_next_patient`` is a pure function -- a direct transliteration of
pseudocode 4.4.4(d), Dispatcher_SelectNext -- and is unit-tested in isolation
(tests/test_dispatcher_selection.py) without any SimPy machinery.

``dispatcher_process`` is the SimPy process that owns every doctor
assignment decision in the hybrid model. Because simpy.Resource/
PriorityResource cannot express a 4-tier, cross-structure precedence rule,
doctors are a plain free-list (doctor.DoctorPool) rather than a SimPy
Resource, and each Patient process blocks on its own env.event()
(``assigned_event``) rather than a resource request. Only the Dispatcher
ever succeeds that event, so it has full authority over who is served next.

State-changing actions elsewhere in the model (a new arrival enqueued, a
doctor freed) signal the Dispatcher via a non-blocking put on an unbounded
``wakeup`` simpy.Store (the standard SimPy "mailbox" idiom).
"""

from simulation.fcfs_queue import FCFSQueueManager
from simulation.priority_queue import PriorityQueueManager
from simulation.time_slot_manager import TimeSlotManager


def select_next_patient(pq: PriorityQueueManager, fcfs: FCFSQueueManager,
                         tsm: TimeSlotManager, now: float):
    """4.4.4(d) Dispatcher_SelectNext. Returns the next Patient to serve, or
    None if all three queues are empty (doctor goes idle)."""
    if pq.not_empty():
        return pq.pop_highest()
    if tsm.has_patient_in_current_window(now):
        return tsm.pop_earliest_in_window(now)
    if fcfs.not_empty():
        return fcfs.pop_earliest()
    if tsm.not_empty():
        return tsm.pop_earliest_slot()
    return None


def dispatcher_process(env, doctors, pq, fcfs, tsm, wakeup):
    from simulation.patient import QueueType

    while True:
        yield wakeup.get()
        while wakeup.items:
            wakeup.get()

        while doctors.free_count() > 0:
            patient = select_next_patient(pq, fcfs, tsm, env.now)
            if patient is None:
                break
            doctor_id = doctors.acquire(patient, env.now)
            patient.assigned_time = env.now
            patient.doctor_id = doctor_id
            if patient.queue_type == QueueType.TIME_SLOT:
                tsm.start_service(patient)
            patient.assigned_event.succeed(doctor_id)
