"""
Loads simulation input from manually-maintained Excel workbooks, as an
alternative to simulation/config.py's illustrative defaults. This is meant
for the kind of aggregate hospital-audit or survey data that is realistically
collectable in the Sri Lankan public-hospital context (Chapter 4, Section 4.2
data-feasibility requirement) -- not a full electronic patient-record feed.

Two independent input modes, matching the two templates in data_input/:

- **Calibration workbook** (Calibration_Data_Template.xlsx) -- aggregate/
  summary statistics: patients per hour, triage mix, a sample of consultation
  durations, booking behaviour, doctor counts. ``read_calibration_workbook``
  + ``apply_calibration`` recalibrate simulation/config.py's constants; the
  simulation still runs with its normal stochastic arrival/service
  generation, just parameterised from real observations instead of
  illustrative defaults.

- **Patient Log workbook** (Patient_Log_Template.xlsx) -- one row per real
  recorded patient. ``build_schedule_from_patient_log`` replays an actual
  day exactly as it happened: the real arrivals, real triage assessments,
  and real consultation durations are fed into the simulation, letting the
  Dispatcher decide service order under the hybrid framework (or FCFS
  baseline) and compare against what actually happened -- no random
  generation involved, PROVIDED every row carries a triage_level. A booked
  row left blank is fine if that patient's replayed check-in stays within
  the grace period; if it doesn't, the simulation must classify them via
  triage and falls back to one random draw for that patient only (see
  classifier.assign_patient / patient.preset_triage_level). Filling in
  triage_level for booked rows too (as the sample workbook does) avoids
  this edge case entirely.

A third, equivalent input path uses plain CSV files instead of an Excel
workbook (patient_input.csv / hospital_config.csv / historical_arrivals.csv,
see data_input/CSV_INPUT_README.md and run_from_csv.py) -- a different file
format for the same trace-replay capability as the Patient Log workbook,
with minute-offset times instead of HH:MM strings. ``read_patient_csv`` +
``build_schedule_from_patient_csv`` mirror ``read_patient_log`` +
``build_schedule_from_patient_log`` below.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union

import numpy as np
import pandas as pd

from simulation import config, forecasting
from simulation.arrivals import ArrivalEvent
from simulation.patient import TriageLevel
from simulation.time_slot_manager import TimeSlotManager

PathLike = Union[str, Path]

_TRIAGE_LABELS = {
    "emergency": TriageLevel.EMERGENCY,
    "urgent": TriageLevel.URGENT,
    "routine": TriageLevel.ROUTINE,
}


def parse_hhmm(value) -> float:
    """Minutes since midnight for a HH:MM string, or a Python/pandas
    time-like cell (Excel stores times as datetime.time or Timestamp)."""
    if isinstance(value, str):
        h, m = value.strip().split(":")
        return int(h) * 60 + int(m)
    if hasattr(value, "hour"):
        return value.hour * 60 + value.minute
    raise ValueError(f"Unrecognised time value: {value!r} (expected 'HH:MM')")


def _require_columns(df: pd.DataFrame, sheet_name: str, required: set, workbook_name: str) -> None:
    missing = required - set(df.columns)
    if missing:
        raise ValueError(
            f"Sheet '{sheet_name}' in {workbook_name} is missing required column(s): {sorted(missing)}"
        )


def _read_optional_sheet(path: Path, sheet_name: str) -> Optional[pd.DataFrame]:
    try:
        return pd.read_excel(path, sheet_name=sheet_name)
    except ValueError:
        return None


# --------------------------------------------------------------------------
# Doctor roster (Chapter 4, Section 4.7.2 "doctor availability") -- shared by
# both workbook types. N_DOCTORS is the number of rows in this sheet, not a
# separately-entered headcount, so the roster is the single source of truth.
# available_from/available_until are recorded for completeness and possible
# future extension; the current simulation engine treats every doctor as
# available for the whole clinic day rather than modelling staggered shifts.
# --------------------------------------------------------------------------

def read_doctors(path: PathLike) -> pd.DataFrame:
    path = Path(path)
    df = pd.read_excel(path, sheet_name="Doctors")
    _require_columns(df, "Doctors", {"doctor_id", "available_from", "available_until"}, path.name)
    if len(df) == 0:
        raise ValueError(f"Doctors sheet in {path.name} has no rows -- add at least one doctor")
    return df


# --------------------------------------------------------------------------
# Calibration workbook
# --------------------------------------------------------------------------

@dataclass
class CalibrationInputs:
    n_doctors: int
    sim_duration_minutes: float
    mean_interarrival_walkin: float
    booked_fraction: float
    consult_mean_minutes: float
    consult_sd_minutes: float
    triage_mix: Dict[str, float]
    grace_period_minutes: float
    slot_window_length_minutes: float
    source_path: str


def _forecast_daily_total_from_historical(historical: pd.DataFrame) -> float:
    """Chapter 4 Section 4.5/4.7.4's forecasting pipeline, applied for real:
    for each 30-minute period-of-day, take the moving average of observed
    arrivals across the available dates (forecasting.moving_average -- the
    same function the framework design names but that otherwise has no
    caller), then sum across periods for an expected total daily arrival
    count. This replaces a flat historical total with a period-weighted one."""
    total = 0.0
    for _period, group in historical.groupby("time_period_start"):
        counts = group.sort_values("date")["arrivals"].dropna().astype(int).tolist()
        if counts:
            total += forecasting.moving_average(counts, window=len(counts))
    return total


def read_calibration_workbook(path: PathLike) -> CalibrationInputs:
    path = Path(path)
    name = path.name
    hourly = pd.read_excel(path, sheet_name="Hourly_Arrivals")
    triage = pd.read_excel(path, sheet_name="Triage_Mix")
    consult = pd.read_excel(path, sheet_name="Consultation_Times")
    bookings = pd.read_excel(path, sheet_name="Bookings")
    resources = pd.read_excel(path, sheet_name="Resources")
    doctors = read_doctors(path)
    historical = _read_optional_sheet(path, "Historical_Arrivals")

    _require_columns(hourly, "Hourly_Arrivals", {"date", "hour_of_day", "patient_count"}, name)
    _require_columns(triage, "Triage_Mix", {"date", "emergency_count", "urgent_count", "routine_count"}, name)
    _require_columns(consult, "Consultation_Times", {"consultation_minutes"}, name)
    _require_columns(bookings, "Bookings", {"total_booked_patients", "booked_on_time",
                                             "booked_late_forfeited", "slot_window_minutes",
                                             "grace_period_minutes"}, name)
    _require_columns(resources, "Resources", {"clinic_open_time", "clinic_close_time"}, name)

    open_min = resources["clinic_open_time"].apply(parse_hhmm)
    close_min = resources["clinic_close_time"].apply(parse_hhmm)
    operating_minutes = float((close_min - open_min).mean())
    n_doctors = len(doctors)

    daily_total = hourly.groupby("date")["patient_count"].sum()
    daily_booked = bookings.groupby("date")["total_booked_patients"].sum()

    if historical is not None and len(historical.dropna(how="all")) > 0:
        _require_columns(historical, "Historical_Arrivals",
                          {"date", "time_period_start", "arrivals"}, name)
        avg_total_per_day = _forecast_daily_total_from_historical(historical)
    else:
        avg_total_per_day = float(daily_total.mean())

    avg_booked_per_day = float(daily_booked.reindex(daily_total.index).mean())
    booked_fraction = float(np.clip(avg_booked_per_day / avg_total_per_day, 0.01, 0.95))

    avg_walkin_per_day = max(avg_total_per_day - avg_booked_per_day, 0.1)
    operating_hours = operating_minutes / 60.0
    walkin_hourly_rate = max(avg_walkin_per_day / operating_hours, 0.01)
    mean_interarrival_walkin = 60.0 / walkin_hourly_rate

    triage_totals = triage[["emergency_count", "urgent_count", "routine_count"]].sum()
    triage_total_n = float(triage_totals.sum())
    if triage_total_n <= 0:
        raise ValueError("Triage_Mix sheet has no recorded patients (all counts are zero)")
    triage_mix = {
        "EMERGENCY": float(triage_totals["emergency_count"] / triage_total_n),
        "URGENT": float(triage_totals["urgent_count"] / triage_total_n),
        "ROUTINE": float(triage_totals["routine_count"] / triage_total_n),
    }

    consult_minutes = consult["consultation_minutes"].dropna()
    if len(consult_minutes) == 0:
        raise ValueError("Consultation_Times sheet has no usable consultation_minutes values")
    consult_mean = float(consult_minutes.mean())
    consult_sd = float(consult_minutes.std(ddof=1)) if len(consult_minutes) > 1 else consult_mean * 0.3

    grace_period = float(bookings["grace_period_minutes"].mean())
    slot_window = float(bookings["slot_window_minutes"].mean())

    return CalibrationInputs(
        n_doctors=n_doctors,
        sim_duration_minutes=operating_minutes,
        mean_interarrival_walkin=mean_interarrival_walkin,
        booked_fraction=booked_fraction,
        consult_mean_minutes=consult_mean,
        consult_sd_minutes=consult_sd,
        triage_mix=triage_mix,
        grace_period_minutes=grace_period,
        slot_window_length_minutes=slot_window,
        source_path=str(path),
    )


def apply_calibration(inputs: CalibrationInputs) -> None:
    """Overrides simulation.config's illustrative defaults in place. Every
    other module reads config.XXX at call time (not import time -- see
    config.py), so calling this once before building any model is enough
    for the calibrated values to take effect everywhere."""
    config.N_DOCTORS = inputs.n_doctors
    config.SIM_DURATION_MINUTES = inputs.sim_duration_minutes
    config.MEAN_INTERARRIVAL_WALKIN = inputs.mean_interarrival_walkin
    config.BOOKED_FRACTION = inputs.booked_fraction
    config.CONSULT_MEAN_MINUTES = inputs.consult_mean_minutes
    config.CONSULT_SD_MINUTES = inputs.consult_sd_minutes
    config.TRIAGE_MIX = dict(inputs.triage_mix)
    config.GRACE_PERIOD_MINUTES = inputs.grace_period_minutes
    config.SLOT_WINDOW_LENGTH_MINUTES = inputs.slot_window_length_minutes

    walkin_hourly_rate = 60.0 / inputs.mean_interarrival_walkin
    config.TARGET_HOURLY_ARRIVAL_RATE = (
        walkin_hourly_rate * inputs.booked_fraction / (1 - inputs.booked_fraction)
    )


# --------------------------------------------------------------------------
# Patient Log workbook (trace replay)
# --------------------------------------------------------------------------

def read_patient_log(path: PathLike) -> pd.DataFrame:
    path = Path(path)
    df = pd.read_excel(path, sheet_name="Patient_Log")
    _require_columns(df, "Patient_Log", {
        "date", "patient_id", "arrival_time", "has_booking", "booked_slot_time",
        "triage_level", "consultation_start", "consultation_end", "doctor_id",
    }, path.name)
    return df


def read_shift_info(path: PathLike) -> pd.DataFrame:
    path = Path(path)
    df = pd.read_excel(path, sheet_name="Shift_Info")
    _require_columns(df, "Shift_Info", {"date", "clinic_open_time", "clinic_close_time"}, path.name)
    return df


def _is_yes(value) -> bool:
    return str(value).strip().upper() in ("Y", "YES", "TRUE", "1")


def _resolve_preset_triage(triage_raw, patient_id, has_booking: bool) -> Optional[TriageLevel]:
    """Shared by the Excel Patient Log loader and the plain-CSV loader below."""
    if pd.notna(triage_raw) and str(triage_raw).strip():
        key = str(triage_raw).strip().lower()
        if key not in _TRIAGE_LABELS:
            raise ValueError(
                f"Unrecognised triage_level {triage_raw!r} for patient_id "
                f"{patient_id!r} (expected Emergency / Urgent / Routine)"
            )
        return _TRIAGE_LABELS[key]
    if not has_booking:
        raise ValueError(
            f"patient_id {patient_id!r} has no triage_level and no booking -- "
            f"every walk-in row must record a triage assessment."
        )
    return None


def build_schedule_from_patient_log(
    log_df: pd.DataFrame, clinic_open_time
) -> Tuple[List[ArrivalEvent], Dict[int, int]]:
    """Builds an arrivals.ArrivalEvent list directly from a real recorded
    day, for deterministic trace replay -- no random generation at all.
    Every field the simulation would otherwise draw randomly (triage level,
    consultation duration) is instead taken from the sheet.

    Also returns a time-slot capacity dict sized from the observed booked
    patients per window, so TimeSlotManager.is_window_full() behaves
    sensibly for the preemption rule (4.4.4c) during replay.
    """
    open_min = parse_hhmm(clinic_open_time)
    events: List[ArrivalEvent] = []
    window_counts: Dict[int, int] = {}

    for _, row in log_df.iterrows():
        arrival_min = parse_hhmm(row["arrival_time"]) - open_min
        has_booking = _is_yes(row["has_booking"])

        booked_slot_time = None
        window_id = None
        if has_booking and pd.notna(row.get("booked_slot_time")):
            booked_slot_time = parse_hhmm(row["booked_slot_time"]) - open_min
            window_id = TimeSlotManager.window_id_for(booked_slot_time)
            window_counts[window_id] = window_counts.get(window_id, 0) + 1

        preset_triage = _resolve_preset_triage(row.get("triage_level"), row["patient_id"], has_booking)

        consult_start = parse_hhmm(row["consultation_start"]) - open_min
        consult_end = parse_hhmm(row["consultation_end"]) - open_min
        recorded_service_minutes = max(0.1, consult_end - consult_start)

        events.append(ArrivalEvent(
            time=max(0.0, arrival_min),
            has_booking=has_booking,
            booked_slot_time=booked_slot_time,
            window_id=window_id,
            preset_triage_level=preset_triage,
            recorded_service_minutes=recorded_service_minutes,
            source_row_label=str(row["patient_id"]),
        ))

    events.sort(key=lambda e: e.time)
    return events, window_counts


# --------------------------------------------------------------------------
# Plain-CSV input (data_input/CSV_INPUT_README.md): patient_input.csv,
# hospital_config.csv, historical_arrivals.csv -- a different file format
# for the same capabilities as the Excel workbooks above, using numeric
# minute-offsets instead of HH:MM strings and no spreadsheet sheets.
# --------------------------------------------------------------------------

_HOSPITAL_CONFIG_PARAM_MAP = {
    "number_of_doctors": "N_DOCTORS",
    "clinic_duration": "SIM_DURATION_MINUTES",
    "booking_grace_period": "GRACE_PERIOD_MINUTES",
    "time_slot_duration": "SLOT_WINDOW_LENGTH_MINUTES",
    "simulation_replications": "N_REPLICATIONS",
}


def read_hospital_config_csv(path: PathLike) -> Dict[str, float]:
    path = Path(path)
    df = pd.read_csv(path)
    _require_columns(df, "hospital_config.csv", {"parameter", "value"}, path.name)

    values: Dict[str, float] = {}
    for _, row in df.iterrows():
        param = str(row["parameter"]).strip()
        if param not in _HOSPITAL_CONFIG_PARAM_MAP:
            continue  # unrecognised parameter -- ignored rather than an error, forwards-compatible
        if pd.isna(row["value"]):
            raise ValueError(
                f"{path.name}: parameter '{param}' has no value. If this is a blank "
                f"*_template.csv, fill in every 'value' cell with a real number first, or "
                f"use hospital_config_sample.csv to see a working example."
            )
        values[_HOSPITAL_CONFIG_PARAM_MAP[param]] = float(row["value"])

    missing = set(_HOSPITAL_CONFIG_PARAM_MAP.values()) - set(values)
    if missing:
        missing_params = [k for k, v in _HOSPITAL_CONFIG_PARAM_MAP.items() if v in missing]
        raise ValueError(f"{path.name} is missing required parameter(s): {sorted(missing_params)}")
    return values


def apply_hospital_config_csv(values: Dict[str, float]) -> None:
    """Overrides simulation.config in place, same rationale as apply_calibration."""
    config.N_DOCTORS = int(values["N_DOCTORS"])
    config.SIM_DURATION_MINUTES = values["SIM_DURATION_MINUTES"]
    config.GRACE_PERIOD_MINUTES = values["GRACE_PERIOD_MINUTES"]
    config.SLOT_WINDOW_LENGTH_MINUTES = values["SLOT_WINDOW_LENGTH_MINUTES"]
    config.N_REPLICATIONS = int(values["N_REPLICATIONS"])


def read_patient_csv(path: PathLike) -> pd.DataFrame:
    path = Path(path)
    df = pd.read_csv(path)
    _require_columns(df, "patient_input.csv", {
        "patient_id", "arrival_time", "has_booking", "appointment_time",
        "check_in_time", "triage_level", "service_time",
    }, path.name)
    return df


def build_schedule_from_patient_csv(df: pd.DataFrame) -> Tuple[List[ArrivalEvent], Dict[int, int]]:
    """Plain-CSV equivalent of build_schedule_from_patient_log: arrival_time /
    appointment_time / check_in_time are already numeric minutes-from-opening
    (no HH:MM parsing or clinic_open_time offset needed), and service_time is
    a single recorded duration rather than two consultation timestamps."""
    events: List[ArrivalEvent] = []
    window_counts: Dict[int, int] = {}

    for _, row in df.iterrows():
        has_booking = _is_yes(row["has_booking"])
        arrival_min = float(row["arrival_time"])

        booked_slot_time = None
        window_id = None
        if has_booking and pd.notna(row.get("appointment_time")):
            booked_slot_time = float(row["appointment_time"])
            window_id = TimeSlotManager.window_id_for(booked_slot_time)
            window_counts[window_id] = window_counts.get(window_id, 0) + 1

        preset_triage = _resolve_preset_triage(row.get("triage_level"), row["patient_id"], has_booking)

        # The event/check-in time is check_in_time when present (what the
        # grace-period rule actually compares against), falling back to
        # arrival_time for walk-ins, which have no check_in_time.
        event_time = (float(row["check_in_time"])
                      if has_booking and pd.notna(row.get("check_in_time"))
                      else arrival_min)

        service_time = float(row["service_time"])

        events.append(ArrivalEvent(
            time=max(0.0, event_time),
            has_booking=has_booking,
            booked_slot_time=booked_slot_time,
            window_id=window_id,
            preset_triage_level=preset_triage,
            recorded_service_minutes=max(0.1, service_time),
            source_row_label=str(row["patient_id"]),
        ))

    events.sort(key=lambda e: e.time)
    return events, window_counts


def read_historical_arrivals_csv(path: PathLike) -> pd.DataFrame:
    path = Path(path)
    df = pd.read_csv(path)
    _require_columns(df, "historical_arrivals.csv", {"time_window", "arrival_count"}, path.name)
    return df


def forecast_daily_total_from_csv(historical_df: pd.DataFrame) -> float:
    """Chapter 4 Section 4.5/4.7.4's forecasting pipeline, genuinely exercised
    (forecasting.moving_average): grouping by time_window means a single day
    of data (one row per window) trivially forecasts to its own observed
    value, while appending further rows under the same time_window label
    (one set per additional day) lets the average smooth across days -- the
    same code path as the Excel Historical_Arrivals sheet."""
    total = 0.0
    for _window, group in historical_df.groupby("time_window", sort=False):
        counts = group["arrival_count"].dropna().astype(int).tolist()
        if counts:
            total += forecasting.moving_average(counts, window=len(counts))
    return total
