from simulation.fcfs_queue import FCFSQueueManager
from simulation.patient import Patient


def make_patient(patient_id):
    return Patient(patient_id=patient_id, arrival_time=float(patient_id))


def test_strict_arrival_order():
    fcfs = FCFSQueueManager()
    p1, p2, p3 = make_patient(1), make_patient(2), make_patient(3)
    fcfs.enqueue_at_back(p1)
    fcfs.enqueue_at_back(p2)
    fcfs.enqueue_at_back(p3)

    assert fcfs.pop_earliest() is p1
    assert fcfs.pop_earliest() is p2
    assert fcfs.pop_earliest() is p3


def test_not_empty_and_len():
    fcfs = FCFSQueueManager()
    assert not fcfs.not_empty()
    fcfs.enqueue_at_back(make_patient(1))
    assert fcfs.not_empty()
    assert len(fcfs) == 1
