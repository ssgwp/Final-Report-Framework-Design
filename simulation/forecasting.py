"""
ForecastingModule (Section 4.5 / Figure 4.2 "FDP").

A lightweight, low-data-requirement forecasting component, consistent with
the feasibility requirement in Section 4.2: Sri Lankan public hospitals
typically lack the granular arrival logs that data-intensive forecasting
techniques require.

``moving_average`` is a generic hourly-bucket utility for recalibrating the
model once real historical arrival data is available (unused by the default
illustrative parameters, since none exists yet). ``compute_slot_capacity``
is the config-time helper actually used to populate TimeSlotManager
capacity before a run starts -- the Fig 4.2 FDP -> TSM data flow. This
positions forecasting as a capacity-planning input, not a per-patient
prediction task.
"""

from typing import Dict, List

from simulation import config
from simulation.time_slot_manager import TimeSlotManager


def moving_average(historical_counts: List[int], window: int = 4) -> float:
    """Mean arrival count over the most recent `window` comparable
    operating days/periods for one hour-of-day bucket (Section 4.5)."""
    if not historical_counts:
        raise ValueError("historical_counts must not be empty")
    recent = historical_counts[-window:]
    return sum(recent) / len(recent)


def compute_slot_capacity(lambda_hourly: float, mean_consult_minutes: float,
                           n_doctors: int, buffer_factor: float = 1.0) -> int:
    """Bookable slots per SLOT_WINDOW_LENGTH_MINUTES window, derived from the
    predicted hourly arrival rate, average consultation duration, and
    available doctors -- not hand-set directly."""
    service_rate_per_doctor_per_hour = 60.0 / mean_consult_minutes
    total_service_capacity_per_hour = service_rate_per_doctor_per_hour * n_doctors
    window_fraction = config.SLOT_WINDOW_LENGTH_MINUTES / 60.0
    raw_capacity = min(lambda_hourly, total_service_capacity_per_hour) * window_fraction
    return max(1, round(raw_capacity * buffer_factor))


def build_window_capacities(sim_duration_minutes: int) -> Dict[int, int]:
    """Populate a capacity dict for every window across the simulated day
    using the illustrative TARGET_HOURLY_ARRIVAL_RATE forecast."""
    capacity_per_window = compute_slot_capacity(
        lambda_hourly=config.TARGET_HOURLY_ARRIVAL_RATE,
        mean_consult_minutes=config.CONSULT_MEAN_MINUTES,
        n_doctors=config.N_DOCTORS,
        buffer_factor=config.SLOT_CAPACITY_BUFFER_FACTOR,
    )
    n_windows = TimeSlotManager.window_id_for(sim_duration_minutes) + 1
    return {wid: capacity_per_window for wid in range(n_windows)}
