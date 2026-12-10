"""
Direct, no-SimPy unit tests for dispatcher.select_next_patient -- pseudocode
4.4.4(d) Dispatcher_SelectNext -- covering all four precedence tiers plus
the idle case.
"""

from simulation.dispatcher import select_next_patient
from simulation.fcfs_queue import FCFSQueueManager
from simulation.patient import Patient
from simulation.priority_queue import PriorityQueueManager
from simulation.time_slot_manager import TimeSlotManager


def make_priority_patient(patient_id, score):
    return Patient(patient_id=patient_id, arrival_time=0.0, priority_score=score, ordering_timestamp=0.0)


def make_booked_patient(patient_id, booked_slot_time, window_id):
    return Patient(patient_id=patient_id, arrival_time=booked_slot_time, has_booking=True,
                   booked_slot_time=booked_slot_time, booked_window_id=window_id)


def test_tier1_priority_queue_wins_even_with_others_present():
    pq, fcfs, tsm = PriorityQueueManager(), FCFSQueueManager(), TimeSlotManager()
    priority_patient = make_priority_patient(1, score=100)
    pq.insert(priority_patient)
    fcfs.enqueue_at_back(make_priority_patient(2, score=0))
    wid = TimeSlotManager.window_id_for(30.0)
    tsm.enqueue(make_booked_patient(3, booked_slot_time=30.0, window_id=wid))

    assert select_next_patient(pq, fcfs, tsm, now=30.0) is priority_patient


def test_tier2_current_window_slot_patient_wins_over_fcfs():
    pq, fcfs, tsm = PriorityQueueManager(), FCFSQueueManager(), TimeSlotManager()
    now = 30.0
    wid = TimeSlotManager.window_id_for(now)
    slot_patient = make_booked_patient(1, booked_slot_time=now, window_id=wid)
    tsm.enqueue(slot_patient)
    fcfs.enqueue_at_back(make_priority_patient(2, score=0))

    assert select_next_patient(pq, fcfs, tsm, now=now) is slot_patient


def test_tier3_fcfs_wins_when_no_current_window_slot_patient():
    pq, fcfs, tsm = PriorityQueueManager(), FCFSQueueManager(), TimeSlotManager()
    fcfs_patient = make_priority_patient(1, score=0)
    fcfs.enqueue_at_back(fcfs_patient)
    # a slot patient booked for a *different*, future window should not be picked
    future_wid = TimeSlotManager.window_id_for(500.0)
    tsm.enqueue(make_booked_patient(2, booked_slot_time=500.0, window_id=future_wid))

    assert select_next_patient(pq, fcfs, tsm, now=30.0) is fcfs_patient


def test_tier4_early_slot_arrival_used_as_last_resort():
    pq, fcfs, tsm = PriorityQueueManager(), FCFSQueueManager(), TimeSlotManager()
    early_wid = TimeSlotManager.window_id_for(500.0)
    early_patient = make_booked_patient(1, booked_slot_time=500.0, window_id=early_wid)
    tsm.enqueue(early_patient)

    assert select_next_patient(pq, fcfs, tsm, now=30.0) is early_patient


def test_all_empty_returns_none():
    pq, fcfs, tsm = PriorityQueueManager(), FCFSQueueManager(), TimeSlotManager()
    assert select_next_patient(pq, fcfs, tsm, now=30.0) is None
