"""
Pure-FCFS baseline model: the current manual/FCFS scheduling practice
described in Chapter 1/2, used as the comparison point for the hybrid
framework's evaluation (Chapter 5/6).

Deliberately does NOT reuse the hybrid model's custom DoctorPool/Dispatcher
machinery (simulation/dispatcher.py, simulation/doctor.py) -- it uses a
native, unmodified simpy.Resource(capacity=N_DOCTORS), which is inherently
FIFO. No triage, no time-slot logic, no priority queue: every patient,
booked or walk-in, is served strictly in arrival order. Using an independent
implementation path here is itself a validation device (a bug in the
hybrid model's custom dispatcher cannot silently flatter the comparison),
as well as the simplest possible model of the status quo.

Replays arrivals.generate_arrival_schedule() for a given replication index.
Walk-ins use the same arrival stream as the hybrid model (common random
numbers). When config.BASELINE_UNSCHEDULED_BOOKINGS is True, booked
patients arrive as extra morning-peaked walk-ins rather than at slot times
-- so the comparison captures the demand-smoothing benefit of appointments,
not only the dispatch-order difference. Pass ``schedule`` explicitly
(trace/CSV replay) to force identical clock times in both models.
"""

import itertools
from typing import List, Optional

import simpy

from simulation import config, forecasting, rng
from simulation.arrivals import ArrivalEvent, generate_arrival_schedule, sample_consultation_time
from simulation.metrics import patient_to_record
from simulation.patient import Patient, QueueType


def _queue_length_monitor(env, resource, samples):
    while True:
        samples.append({"t": env.now, "fcfs_len": len(resource.queue), "total": len(resource.queue)})
        drained = (env.now >= config.SIM_DURATION_MINUTES
                   and len(resource.queue) == 0 and resource.count == 0)
        if drained:
            return
        yield env.timeout(config.QUEUE_SAMPLE_INTERVAL_MINUTES)


def _patient_process(env, patient, resource, service_rng, busy_accumulator, records):
    with resource.request() as req:
        yield req
        patient.assigned_time = env.now
        patient.queue_type = QueueType.FCFS
        patient.consultation_started = True
        patient.service_start = env.now
        service_time = (patient.recorded_service_minutes
                         if patient.recorded_service_minutes is not None
                         else sample_consultation_time(service_rng))
        yield env.timeout(service_time)
        patient.service_end = env.now
        busy_accumulator["total_minutes"] += service_time
    records.append(patient)


def _driver(env, schedule, resource, service_rng, busy_accumulator, records):
    id_gen = itertools.count(1)
    t = 0.0
    for evt in schedule:
        yield env.timeout(evt.time - t)
        t = evt.time
        patient = Patient(
            patient_id=next(id_gen),
            arrival_time=env.now,
            has_booking=evt.has_booking,
            booked_slot_time=evt.booked_slot_time,
            booked_window_id=evt.window_id,
            # Carry recorded triage onto the baseline patient for reporting
            # only -- FCFS order is still arrival-time, never triage. Without
            # this, CSV/Excel replay leaves baseline wait-by-class as NaN and
            # the results table looks empty.
            triage_level=evt.preset_triage_level,
            preset_triage_level=evt.preset_triage_level,
            recorded_service_minutes=evt.recorded_service_minutes,
            source_row_label=evt.source_row_label,
        )
        env.process(_patient_process(env, patient, resource, service_rng, busy_accumulator, records))


def run_baseline_replication(replication_index: int, schedule: Optional[List[ArrivalEvent]] = None):
    env = simpy.Environment()
    streams = rng.make_streams(replication_index)
    records = []
    queue_samples = []
    busy_accumulator = {"total_minutes": 0.0}

    # Same walk-in stream as the hybrid model (common random numbers).
    # Booked patients follow slot times only when BASELINE_UNSCHEDULED_BOOKINGS
    # is False; otherwise they arrive as unscheduled morning-peaked walk-ins.
    # Pass `schedule` explicitly to replay a real recorded day instead.
    if schedule is None:
        capacities = forecasting.build_window_capacities(config.SIM_DURATION_MINUTES)
        schedule = generate_arrival_schedule(
            streams, capacities, config.SIM_DURATION_MINUTES,
            booked_as_unscheduled=config.BASELINE_UNSCHEDULED_BOOKINGS,
        )

    resource = simpy.Resource(env, capacity=config.N_DOCTORS)

    env.process(_driver(env, schedule, resource, streams["service"], busy_accumulator, records))
    env.process(_queue_length_monitor(env, resource, queue_samples))

    env.run()  # no `until`: schedule and resource requests are fully bounded

    patient_records = [patient_to_record(p, "baseline", replication_index) for p in records]
    doctor_busy_seconds = {0: busy_accumulator["total_minutes"]}
    # see model_hybrid.run_hybrid_replication -- utilisation must be measured
    # against actual elapsed time, not the nominal duration.
    return patient_records, queue_samples, doctor_busy_seconds, env.now
