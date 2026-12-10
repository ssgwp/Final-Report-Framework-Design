from simulation.patient import Patient
from simulation.priority_queue import PriorityQueueManager


def make_patient(patient_id, priority_score, ordering_timestamp):
    return Patient(patient_id=patient_id, arrival_time=0.0,
                   priority_score=priority_score, ordering_timestamp=ordering_timestamp)


def test_higher_priority_score_served_first():
    pq = PriorityQueueManager()
    urgent = make_patient(1, priority_score=50, ordering_timestamp=0.0)
    emergency = make_patient(2, priority_score=100, ordering_timestamp=5.0)
    pq.insert(urgent)
    pq.insert(emergency)

    assert pq.pop_highest() is emergency
    assert pq.pop_highest() is urgent


def test_tie_break_by_earliest_timestamp():
    pq = PriorityQueueManager()
    later = make_patient(1, priority_score=100, ordering_timestamp=10.0)
    earlier = make_patient(2, priority_score=100, ordering_timestamp=3.0)
    pq.insert(later)
    pq.insert(earlier)

    assert pq.pop_highest() is earlier
    assert pq.pop_highest() is later


def test_not_empty_and_len():
    pq = PriorityQueueManager()
    assert not pq.not_empty()
    assert len(pq) == 0
    pq.insert(make_patient(1, priority_score=100, ordering_timestamp=0.0))
    assert pq.not_empty()
    assert len(pq) == 1
