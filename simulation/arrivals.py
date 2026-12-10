"""
Patient Arrival Handler (Figure 4.2 "PAH"): generates the day's arrival
schedule and the patient lifecycle process used by the hybrid model.

``generate_arrival_schedule`` produces a time-sorted list of arrival events
from the named RNG streams (rng.make_streams): a time-of-day-weighted
walk-in stream plus one event per booked time-slot unit.

Walk-ins are identical across the hybrid and baseline models for a given
replication (common random numbers on the arrival stream). Booked patients
are not always identical: when ``booked_as_unscheduled`` is True (the FCFS
baseline Auto-mode default, config.BASELINE_UNSCHEDULED_BOOKINGS) they
arrive as extra morning-peaked walk-ins -- current practice, no appointment
to spread demand. The hybrid model instead checks them in at
booked_slot_time + noise, which is the demand-smoothing treatment. Trace /
CSV replay passes an explicit schedule and bypasses this split.
"""

import itertools
from dataclasses import dataclass
from typing import Dict, List, Optional

import numpy as np
import simpy

from simulation import config
from simulation.classifier import TriageClassifier, assign_patient
from simulation.doctor import DoctorPool
from simulation.fcfs_queue import FCFSQueueManager
from simulation.patient import Patient, QueueType, TriageLevel
from simulation.priority_queue import PriorityQueueManager
from simulation.time_slot_manager import TimeSlotManager


@dataclass
class ArrivalEvent:
    time: float
    has_booking: bool
    booked_slot_time: Optional[float] = None
    window_id: Optional[int] = None
    # Populated only when the schedule was built from a real Patient_Log
    # workbook (simulation/data_loader.build_schedule_from_patient_log)
    # rather than generate_arrival_schedule's synthetic draws.
    preset_triage_level: Optional[TriageLevel] = None
    recorded_service_minutes: Optional[float] = None
    source_row_label: Optional[str] = None


def _hour_weights(n_hours: int) -> np.ndarray:
    """Pad/trim config.WALKIN_HOURLY_WEIGHTS to the clinic's hour count."""
    weights = list(config.WALKIN_HOURLY_WEIGHTS)
    if not weights:
        weights = [1.0] * n_hours
    if len(weights) < n_hours:
        weights = weights + [weights[-1]] * (n_hours - len(weights))
    return np.asarray(weights[:n_hours], dtype=float)


def _normalized_hourly_rates(mean_hourly: float, n_hours: int) -> np.ndarray:
    """Hourly rates whose average equals ``mean_hourly``, shaped by the
    morning-peak weights. Used so changing WALKIN_HOURLY_WEIGHTS moves
    demand around the day without changing expected daily volume."""
    weights = _hour_weights(n_hours)
    return mean_hourly * n_hours * weights / weights.sum()


def _nhpp_times(rng: np.random.Generator, hourly_rates: np.ndarray,
                sim_duration_minutes: float) -> List[float]:
    """Piecewise-constant non-homogeneous Poisson: Poisson count per hour,
    then uniform times inside that hour (clipped to the clinic close)."""
    times: List[float] = []
    for hour, rate in enumerate(hourly_rates):
        start = hour * 60.0
        end = min(start + 60.0, sim_duration_minutes)
        if end <= start or rate <= 0:
            continue
        expected = rate * (end - start) / 60.0
        n = int(rng.poisson(expected))
        if n:
            times.extend(rng.uniform(start, end, size=n).tolist())
    times.sort()
    return times


def _peaked_times_fixed_count(rng: np.random.Generator, n: int,
                               sim_duration_minutes: float) -> List[float]:
    """Exactly ``n`` arrival times, distributed like the walk-in peak.
    Used so the baseline gets the same *number* of booked patients as the
    hybrid's slot capacity, arriving when unscheduled patients typically do."""
    if n <= 0:
        return []
    n_hours = max(1, int(np.ceil(sim_duration_minutes / 60.0)))
    weights = _hour_weights(n_hours)
    hour_widths = np.array([
        max(0.0, min(60.0, sim_duration_minutes - h * 60.0)) for h in range(n_hours)
    ], dtype=float)
    mass = weights * hour_widths
    total = mass.sum()
    if total <= 0:
        return sorted(rng.uniform(0.0, sim_duration_minutes, size=n).tolist())
    counts = rng.multinomial(n, mass / total)
    times: List[float] = []
    for hour, count in enumerate(counts):
        if count <= 0:
            continue
        start = hour * 60.0
        end = min(start + 60.0, sim_duration_minutes)
        times.extend(rng.uniform(start, end, size=count).tolist())
    times.sort()
    return times


def generate_arrival_schedule(streams: Dict[str, np.random.Generator], capacities: Dict[int, int],
                               sim_duration_minutes: float,
                               booked_as_unscheduled: bool = False) -> List[ArrivalEvent]:
    events: List[ArrivalEvent] = []

    n_hours = max(1, int(np.ceil(sim_duration_minutes / 60.0)))
    walkin_hourly = _normalized_hourly_rates(60.0 / config.MEAN_INTERARRIVAL_WALKIN, n_hours)
    for t in _nhpp_times(streams["arrival"], walkin_hourly, sim_duration_minutes):
        events.append(ArrivalEvent(time=t, has_booking=False))

    if booked_as_unscheduled:
        # Count only windows that start before close -- the hybrid slotted
        # path skips booked_slot_time >= sim_duration, so the last window
        # (which starts at exactly closing time) must not become extra
        # baseline walk-ins.
        n_booked = sum(
            max(0, cap) for wid, cap in capacities.items()
            if wid * config.SLOT_WINDOW_LENGTH_MINUTES < sim_duration_minutes
        )
        for t in _peaked_times_fixed_count(streams["booking"], n_booked, sim_duration_minutes):
            if t >= sim_duration_minutes:
                continue
            events.append(ArrivalEvent(time=t, has_booking=True))
    else:
        for window_id, capacity in sorted(capacities.items()):
            window_start = window_id * config.SLOT_WINDOW_LENGTH_MINUTES
            for _ in range(capacity):
                offset = streams["booking"].uniform(0, config.SLOT_WINDOW_LENGTH_MINUTES)
                booked_slot_time = window_start + offset
                if booked_slot_time >= sim_duration_minutes:
                    continue
                noise = float(np.clip(
                    streams["late_noise"].normal(0, config.LATE_ARRIVAL_NOISE_SD_MINUTES),
                    -config.LATE_ARRIVAL_NOISE_CLIP_MINUTES,
                    config.LATE_ARRIVAL_NOISE_CLIP_MINUTES,
                ))
                check_in_time = max(0.0, booked_slot_time + noise)
                events.append(ArrivalEvent(time=check_in_time, has_booking=True,
                                            booked_slot_time=booked_slot_time, window_id=window_id))

    events.sort(key=lambda e: e.time)
    return events


def sample_consultation_time(rng: np.random.Generator) -> float:
    """Lognormal consultation duration matching config.CONSULT_MEAN_MINUTES /
    CONSULT_SD_MINUTES (avoids the unrealistic mode-at-zero of an
    exponential service time)."""
    mean = config.CONSULT_MEAN_MINUTES
    sd = config.CONSULT_SD_MINUTES
    sigma2 = np.log(1 + (sd / mean) ** 2)
    mu = np.log(mean) - sigma2 / 2
    return float(rng.lognormal(mean=mu, sigma=np.sqrt(sigma2)))


def patient_process(env, patient: Patient, tsm: TimeSlotManager, pq: PriorityQueueManager,
                     fcfs: FCFSQueueManager, doctors: DoctorPool, wakeup, classifier: TriageClassifier,
                     service_rng: np.random.Generator, records: List[Patient]):
    """Full hybrid-model patient lifecycle: classification (4.4.4a) -> wait
    for the Dispatcher to assign a doctor -> call-in delay + consultation,
    looping to handle the (rare) preemption/requeue path (4.4.4c): if
    interrupted while still in the call-in delay, the patient is released,
    requeued at the front of the Time-Slot Queue, and waits to be
    re-assigned."""
    assign_patient(patient, env, tsm, pq, fcfs, doctors, wakeup, classifier)

    while True:
        yield patient.assigned_event
        try:
            if patient.queue_type == QueueType.TIME_SLOT:
                yield env.timeout(config.DOCTOR_CALL_IN_DELAY_MINUTES)
            patient.consultation_started = True
            if patient.service_start is None:
                patient.service_start = env.now
            service_time = (patient.recorded_service_minutes
                             if patient.recorded_service_minutes is not None
                             else sample_consultation_time(service_rng))
            yield env.timeout(service_time)
            break
        except simpy.Interrupt:
            doctors.release(patient.doctor_id, env.now)
            tsm.requeue_at_front(patient)
            patient.doctor_id = None
            patient.assigned_event = env.event()
            wakeup.put(None)
            continue

    patient.service_end = env.now
    if patient.queue_type == QueueType.TIME_SLOT:
        tsm.end_service(patient)
    doctors.release(patient.doctor_id, env.now)
    wakeup.put(None)
    records.append(patient)


def arrival_driver(env, schedule: List[ArrivalEvent], streams: Dict[str, np.random.Generator],
                    tsm: TimeSlotManager, pq: PriorityQueueManager, fcfs: FCFSQueueManager,
                    doctors: DoctorPool, wakeup, classifier: TriageClassifier, records: List[Patient]):
    """Replays the precomputed arrival schedule, spawning one
    patient_process per event at its scheduled time."""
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
            preset_triage_level=evt.preset_triage_level,
            recorded_service_minutes=evt.recorded_service_minutes,
            source_row_label=evt.source_row_label,
        )
        patient.assigned_event = env.event()
        patient.process_handle = env.process(
            patient_process(env, patient, tsm, pq, fcfs, doctors, wakeup, classifier, streams["service"], records)
        )
