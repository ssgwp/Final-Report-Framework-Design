"""
Wires the full hybrid framework together for one replication (Figure 4.2):
Patient Arrival Handler -> Triage/Classifier -> Priority/FCFS/Time-Slot
Queue Managers -> Scheduler/Dispatcher -> Doctor Resource, with the
Forecasting module sizing Time-Slot Manager capacity beforehand.

Uses a "soft close": new arrivals stop at config.SIM_DURATION_MINUTES (the
precomputed arrival schedule already excludes later events), but the
Dispatcher keeps assigning already-queued patients to doctors until the
system fully drains -- matching how an OPD clinic finishes a day.

By default the arrival schedule and time-slot capacities are generated
synthetically (forecasting.build_window_capacities + generate_arrival_schedule,
per simulation/config.py). Pass `schedule`/`capacities` explicitly to replay a
real recorded day instead (simulation/data_loader.build_schedule_from_patient_log) --
everything downstream (Dispatcher, queue managers) is unchanged either way.
"""

from typing import Dict, List, Optional

import simpy

from simulation import config, forecasting, rng
from simulation.arrivals import ArrivalEvent, arrival_driver, generate_arrival_schedule
from simulation.classifier import TriageClassifier
from simulation.dispatcher import dispatcher_process
from simulation.doctor import DoctorPool
from simulation.fcfs_queue import FCFSQueueManager
from simulation.metrics import patient_to_record
from simulation.priority_queue import PriorityQueueManager
from simulation.time_slot_manager import TimeSlotManager


def _queue_length_monitor(env, pq, fcfs, tsm, doctors, samples):
    while True:
        samples.append({
            "t": env.now,
            "priority_len": len(pq),
            "fcfs_len": len(fcfs),
            "timeslot_len": len(tsm),
            "total": len(pq) + len(fcfs) + len(tsm),
        })
        drained = (
            env.now >= config.SIM_DURATION_MINUTES
            and not pq.not_empty() and not fcfs.not_empty() and not tsm.not_empty()
            and doctors.free_count() == doctors.n_doctors
        )
        if drained:
            return
        yield env.timeout(config.QUEUE_SAMPLE_INTERVAL_MINUTES)


def run_hybrid_replication(replication_index: int, schedule: Optional[List[ArrivalEvent]] = None,
                            capacities: Optional[Dict[int, int]] = None):
    env = simpy.Environment()
    streams = rng.make_streams(replication_index)
    classifier = TriageClassifier(streams["triage"])
    records = []
    queue_samples = []

    if capacities is None:
        capacities = forecasting.build_window_capacities(config.SIM_DURATION_MINUTES)
    if schedule is None:
        schedule = generate_arrival_schedule(streams, capacities, config.SIM_DURATION_MINUTES)

    tsm = TimeSlotManager(capacity=capacities)
    pq = PriorityQueueManager()
    fcfs = FCFSQueueManager()
    doctors = DoctorPool(config.N_DOCTORS)
    wakeup = simpy.Store(env)

    env.process(dispatcher_process(env, doctors, pq, fcfs, tsm, wakeup))
    env.process(arrival_driver(env, schedule, streams, tsm, pq, fcfs, doctors, wakeup, classifier, records))
    env.process(_queue_length_monitor(env, pq, fcfs, tsm, doctors, queue_samples))

    env.run()  # no `until`: every process above is bounded and stops itself once drained

    patient_records = [patient_to_record(p, "hybrid", replication_index) for p in records]
    # env.now at this point is the actual elapsed simulated time (>= SIM_DURATION_MINUTES
    # under soft close if a drain tail was needed) -- utilisation must be measured
    # against this, not the nominal duration, or it could read above 1.0.
    return patient_records, queue_samples, dict(doctors.busy_seconds), env.now
