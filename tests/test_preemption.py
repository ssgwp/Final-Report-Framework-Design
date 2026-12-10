"""
SimPy-level test of pseudocode 4.4.4(c), HandleArrival_DuringFullSlotWindow:
an Emergency patient arriving while a booked time-slot window is full (at
capacity, one doctor currently serving a slot patient still within the
DOCTOR_CALL_IN_DELAY) must interrupt that slot patient, release the doctor,
requeue the slot patient at the front of the Time-Slot Queue, and be served
next itself.
"""

import numpy as np
import simpy

from simulation import config
from simulation.arrivals import patient_process
from simulation.dispatcher import dispatcher_process
from simulation.doctor import DoctorPool
from simulation.fcfs_queue import FCFSQueueManager
from simulation.patient import Patient, TriageLevel
from simulation.priority_queue import PriorityQueueManager
from simulation.time_slot_manager import TimeSlotManager


class _StubClassifier:
    def __init__(self, level):
        self._level = level

    def assign(self):
        return self._level


def test_emergency_preempts_full_slot_window():
    env = simpy.Environment()
    pq, fcfs = PriorityQueueManager(), FCFSQueueManager()
    tsm = TimeSlotManager(capacity={0: 1})  # one doctor's worth of capacity for window 0
    doctors = DoctorPool(1)
    wakeup = simpy.Store(env)
    records = []

    slot_patient = Patient(patient_id=1, arrival_time=0.0, has_booking=True,
                            booked_slot_time=0.0, booked_window_id=0)
    slot_patient.assigned_event = env.event()
    slot_patient.process_handle = env.process(patient_process(
        env, slot_patient, tsm, pq, fcfs, doctors, wakeup,
        _StubClassifier(TriageLevel.ROUTINE), np.random.default_rng(0), records,
    ))
    env.process(dispatcher_process(env, doctors, pq, fcfs, tsm, wakeup))

    # Advance to the middle of the slot patient's call-in delay: assigned to
    # the doctor, but consultation has not started yet.
    env.run(until=config.DOCTOR_CALL_IN_DELAY_MINUTES / 2)
    assert slot_patient.doctor_id == 0
    assert slot_patient.consultation_started is False
    assert doctors.free_count() == 0

    emergency_patient = Patient(patient_id=2, arrival_time=env.now, has_booking=False)
    emergency_patient.assigned_event = env.event()
    emergency_patient.process_handle = env.process(patient_process(
        env, emergency_patient, tsm, pq, fcfs, doctors, wakeup,
        _StubClassifier(TriageLevel.EMERGENCY), np.random.default_rng(1), records,
    ))

    env.run(until=env.now + 100)  # let the full cascade (interrupt, requeue, both consultations) settle

    assert slot_patient.requeued_after_preemption is True
    assert emergency_patient.service_start is not None
    assert slot_patient.service_start is not None
    assert emergency_patient.service_start < slot_patient.service_start
    assert len(records) == 2
