"""
Builds the four Excel workbooks in data_input/: two blank templates (headers
only, for you to fill in with real observations) and two filled sample
workbooks (fictional but plausible illustrative data, showing the exact
format the loaders in simulation/data_loader.py expect).

Run once from the project root to (re)generate the workbooks:
    python data_input/build_templates.py
"""

from pathlib import Path

import numpy as np
import pandas as pd

OUT_DIR = Path(__file__).parent
rng = np.random.default_rng(7)

DATA_PROVENANCE_NOTICE = [
    "DATA SOURCE -- read before filling this in:",
    "  1. Best: anonymised, aggregate hospital records (hourly arrivals, appointment",
    "     counts, check-in times, consultation durations, doctor availability, triage mix).",
    "  2. If unavailable: hospital staff/clinical expert estimates plus published literature,",
    "     with the assumption stated explicitly in your dissertation.",
    "  3. If neither is available: synthetic values -- but you MUST disclose this, e.g.:",
    "     \"Due to the unavailability of patient-level operational data, synthetic input",
    "     data were generated based on defined assumptions and used consistently across",
    "     the experimental scenarios.\"",
    "  Do not present made-up numbers as though they were real hospital data.",
]

CALIBRATION_INSTRUCTIONS = [
    "Calibration Data workbook -- aggregate/summary statistics only.",
    "",
    "Fill in one row per (date, ...) observation in each sheet below. You do not need",
    "individual patient records for this workbook -- daily/hourly counts and a sample",
    "of consultation durations are enough. Used by: python run_from_excel.py --calibrate <file>",
    "",
    *DATA_PROVENANCE_NOTICE,
    "",
    "Hourly_Arrivals -- total patients (booked + walk-in) arriving in each operating hour.",
    "  date          : YYYY-MM-DD",
    "  hour_of_day   : 0 = first operating hour (e.g. 08:00-09:00), 1 = second, etc.",
    "  time_period   : optional, human-readable label for the same hour (e.g. '08:00-09:00')",
    "                  -- for your own reading/reporting only; the loader uses hour_of_day.",
    "  patient_count : integer, all patients who arrived in that hour",
    "",
    "Historical_Arrivals -- finer-grained (30-minute) arrival counts, used to demonstrate",
    "the Chapter 4 Section 4.5/4.7.4 forecasting pipeline (moving average over historical",
    "counts -> expected demand -> time-slot capacity). Optional: if this sheet has data,",
    "the calibration step derives the walk-in arrival rate from a period-of-day moving",
    "average across your dates instead of a single daily total; if left empty, Hourly_Arrivals",
    "is used instead. Same date range as Hourly_Arrivals, at finer granularity.",
    "  date               : YYYY-MM-DD",
    "  time_period_start  : HH:MM, start of a 30-minute window (e.g. '08:00', '08:30', ...)",
    "  arrivals           : integer, patients arriving in that 30-minute window",
    "",
    "Triage_Mix -- how many patients fell into each triage category that day.",
    "  date, emergency_count, urgent_count, routine_count",
    "",
    "Consultation_Times -- a sample of individually observed consultation durations.",
    "  date, record_id (any label), consultation_minutes (decimal minutes)",
    "  More rows = a better-calibrated distribution. 20+ recommended.",
    "",
    "Bookings -- daily booking behaviour.",
    "  date, total_booked_patients, booked_on_time, booked_late_forfeited,",
    "  slot_window_minutes (length of one appointment slot), grace_period_minutes",
    "",
    "Doctors -- the clinic's doctor roster (Chapter 4 Section 4.7.2, 'doctor availability').",
    "  doctor_id       : any label (e.g. D1, D2, D3) -- one row per doctor",
    "  available_from  : HH:MM",
    "  available_until : HH:MM",
    "  The number of doctors used by the simulation (N_DOCTORS) is the number of rows in",
    "  this sheet. available_from/available_until are recorded for completeness and future",
    "  extension; the current simulation engine treats every doctor as available for the",
    "  whole clinic day (Resources' clinic_open_time/clinic_close_time below) rather than",
    "  modelling individual staggered shifts -- state this as a documented simplification",
    "  if your real roster has staggered shifts.",
    "",
    "Resources -- clinic operating hours.",
    "  date, clinic_open_time (HH:MM), clinic_close_time (HH:MM)",
]

PATIENT_LOG_INSTRUCTIONS = [
    "Patient Log workbook -- one row per real patient, for an exact trace replay.",
    "",
    "Used by: python run_from_excel.py --trace <file>",
    "This replays the literal recorded day: real arrival times, real triage",
    "assessments, and real consultation durations feed the simulation, and the",
    "Dispatcher decides service order under each scenario for comparison against",
    "what actually happened. No random numbers are used in this mode.",
    "",
    *DATA_PROVENANCE_NOTICE,
    "",
    "Patient_Log columns map to the 'complete input dataset' fields in Chapter 4,",
    "Section 4.7.3, as follows:",
    "  Chapter 4 field    Sheet column          Notes",
    "  Patient_ID      -> patient_id            any unique label (e.g. P001), traceability only",
    "  Arrival_Time    -> arrival_time           HH:MM, when the patient physically checked in",
    "  Has_Booking     -> has_booking            Y or N",
    "  Appointment_Time-> booked_slot_time       HH:MM booked time -- blank if has_booking = N",
    "  Check_In_Time   -> (same as arrival_time -- this model treats arrival and check-in as",
    "                      one event; a documented simplification, see README.md)",
    "  Triage_Level    -> triage_level           Emergency / Urgent / Routine",
    "  Service_Time    -> consultation_end minus consultation_start (recorded as two",
    "                      timestamps rather than one duration, so late/early running is",
    "                      also visible in the data, not just the duration)",
    "",
    "Patient_Log columns in full:",
    "  date               : YYYY-MM-DD (all rows should share one date per run)",
    "  patient_id         : any unique label (e.g. P001) -- not used for identity, only traceability",
    "  arrival_time       : HH:MM, when the patient physically checked in",
    "  has_booking        : Y or N",
    "  booked_slot_time   : HH:MM booked appointment time -- leave blank if has_booking = N",
    "  triage_level       : Emergency / Urgent / Routine",
    "                       Required for every walk-in (has_booking = N) row.",
    "                       Recommended for booked rows too, even ones that checked in on",
    "                       time: if that patient's recorded check-in time falls outside the",
    "                       grace period once replayed, the simulation must classify them via",
    "                       triage. Without a value here it falls back to ONE random draw for",
    "                       that patient only -- the only place randomness can enter an",
    "                       otherwise fully deterministic trace replay. Filling it in for every",
    "                       row (the sample workbook does) avoids this entirely.",
    "  consultation_start : HH:MM the doctor actually started seeing them",
    "  consultation_end   : HH:MM the consultation actually ended",
    "  doctor_id          : any label (e.g. D1, D2) -- should match a row in the Doctors sheet;",
    "                       kept for your own record-keeping / future extension, not currently",
    "                       used to route patients to a specific doctor during replay",
    "",
    "Doctors -- the clinic's doctor roster for this day (Chapter 4 Section 4.7.2).",
    "  doctor_id, available_from (HH:MM), available_until (HH:MM)",
    "  The number of doctors used by the simulation (N_DOCTORS) is the number of rows here.",
    "",
    "Shift_Info -- clinic operating hours (one row is enough, repeat for extra dates if needed).",
    "  date, clinic_open_time (HH:MM), clinic_close_time (HH:MM)",
]


def _write_workbook(path: Path, sheets: dict) -> None:
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        for name, df in sheets.items():
            df.to_excel(writer, sheet_name=name, index=False)
        for name, df in sheets.items():
            ws = writer.sheets[name]
            for col_idx, col in enumerate(df.columns, start=1):
                width = max(12, min(40, int(df[col].astype(str).str.len().max() if len(df) else 0), ) + 4, len(col) + 2)
                ws.column_dimensions[ws.cell(row=1, column=col_idx).column_letter].width = width
    print(f"wrote {path}")


def _hour_to_period_label(hour_of_day: int, open_hour: int = 8) -> str:
    start = open_hour + hour_of_day
    return f"{start:02d}:00-{start + 1:02d}:00"


# ---------------------------------------------------------------------------
# Blank templates
# ---------------------------------------------------------------------------

def build_calibration_template():
    sheets = {
        "Instructions": pd.DataFrame({"Instructions": CALIBRATION_INSTRUCTIONS}),
        "Hourly_Arrivals": pd.DataFrame(columns=["date", "hour_of_day", "time_period", "patient_count"]),
        "Historical_Arrivals": pd.DataFrame(columns=["date", "time_period_start", "arrivals"]),
        "Triage_Mix": pd.DataFrame(columns=["date", "emergency_count", "urgent_count", "routine_count"]),
        "Consultation_Times": pd.DataFrame(columns=["date", "record_id", "consultation_minutes"]),
        "Bookings": pd.DataFrame(columns=["date", "total_booked_patients", "booked_on_time",
                                           "booked_late_forfeited", "slot_window_minutes",
                                           "grace_period_minutes"]),
        "Doctors": pd.DataFrame(columns=["doctor_id", "available_from", "available_until"]),
        "Resources": pd.DataFrame(columns=["date", "clinic_open_time", "clinic_close_time"]),
    }
    _write_workbook(OUT_DIR / "Calibration_Data_Template.xlsx", sheets)


def build_patient_log_template():
    sheets = {
        "Instructions": pd.DataFrame({"Instructions": PATIENT_LOG_INSTRUCTIONS}),
        "Patient_Log": pd.DataFrame(columns=["date", "patient_id", "arrival_time", "has_booking",
                                              "booked_slot_time", "triage_level", "consultation_start",
                                              "consultation_end", "doctor_id"]),
        "Doctors": pd.DataFrame(columns=["doctor_id", "available_from", "available_until"]),
        "Shift_Info": pd.DataFrame(columns=["date", "clinic_open_time", "clinic_close_time"]),
    }
    _write_workbook(OUT_DIR / "Patient_Log_Template.xlsx", sheets)


# ---------------------------------------------------------------------------
# Filled samples -- fictional but plausible illustrative data
# ---------------------------------------------------------------------------

def build_calibration_sample():
    dates = pd.date_range("2026-06-01", periods=5, freq="D").strftime("%Y-%m-%d").tolist()

    hourly_rows = []
    historical_rows = []
    base_curve = [8, 13, 16, 12, 9, 13, 15, 9]  # 8 operating hours, 08:00-16:00
    for d in dates:
        for hour, base in enumerate(base_curve):
            count = max(1, int(rng.normal(base, 2)))
            hourly_rows.append({"date": d, "hour_of_day": hour,
                                 "time_period": _hour_to_period_label(hour), "patient_count": count})
            # Split each hourly count across two 30-minute windows for Historical_Arrivals,
            # so the moving-average forecasting pipeline (Ch.4 4.5/4.7.4) has real granularity.
            first_half = count // 2
            second_half = count - first_half
            hh = 8 + hour
            historical_rows.append({"date": d, "time_period_start": f"{hh:02d}:00", "arrivals": first_half})
            historical_rows.append({"date": d, "time_period_start": f"{hh:02d}:30", "arrivals": second_half})
    hourly_df = pd.DataFrame(hourly_rows)
    historical_df = pd.DataFrame(historical_rows)

    triage_rows = []
    for d in dates:
        total = int(hourly_df.loc[hourly_df.date == d, "patient_count"].sum())
        emergency = max(1, int(round(total * rng.uniform(0.07, 0.13))))
        urgent = max(1, int(round(total * rng.uniform(0.17, 0.23))))
        routine = max(1, total - emergency - urgent)
        triage_rows.append({"date": d, "emergency_count": emergency,
                             "urgent_count": urgent, "routine_count": routine})
    triage_df = pd.DataFrame(triage_rows)

    consult_rows = []
    rec_id = 1
    for d in dates:
        n_samples = rng.integers(6, 10)
        for _ in range(n_samples):
            minutes = float(np.clip(rng.lognormal(mean=np.log(12), sigma=0.32), 4, 35))
            consult_rows.append({"date": d, "record_id": f"C{rec_id:03d}",
                                  "consultation_minutes": round(minutes, 1)})
            rec_id += 1
    consult_df = pd.DataFrame(consult_rows)

    bookings_rows = []
    for d in dates:
        total = int(hourly_df.loc[hourly_df.date == d, "patient_count"].sum())
        booked_total = max(1, int(round(total * rng.uniform(0.35, 0.45))))
        late = max(0, int(round(booked_total * rng.uniform(0.10, 0.20))))
        bookings_rows.append({
            "date": d, "total_booked_patients": booked_total,
            "booked_on_time": booked_total - late, "booked_late_forfeited": late,
            "slot_window_minutes": 30, "grace_period_minutes": 15,
        })
    bookings_df = pd.DataFrame(bookings_rows)

    doctors_df = pd.DataFrame([
        {"doctor_id": "D1", "available_from": "08:00", "available_until": "16:00"},
        {"doctor_id": "D2", "available_from": "08:00", "available_until": "16:00"},
        {"doctor_id": "D3", "available_from": "08:00", "available_until": "16:00"},
    ])

    resources_df = pd.DataFrame([
        {"date": d, "clinic_open_time": "08:00", "clinic_close_time": "16:00"}
        for d in dates
    ])

    sheets = {
        "Instructions": pd.DataFrame({"Instructions": CALIBRATION_INSTRUCTIONS
                                       + ["", "*** This workbook contains FICTIONAL sample data",
                                          "*** for format demonstration only -- not real hospital records."]}),
        "Hourly_Arrivals": hourly_df,
        "Historical_Arrivals": historical_df,
        "Triage_Mix": triage_df,
        "Consultation_Times": consult_df,
        "Bookings": bookings_df,
        "Doctors": doctors_df,
        "Resources": resources_df,
    }
    _write_workbook(OUT_DIR / "Calibration_Data_Sample.xlsx", sheets)


def _minutes_to_hhmm(total_minutes: float) -> str:
    total_minutes = int(round(total_minutes))
    h, m = divmod(total_minutes, 60)
    return f"{h:02d}:{m:02d}"


def build_patient_log_sample():
    date = "2026-06-08"
    open_min = 8 * 60
    rows = []
    doctors = ["D1", "D2", "D3"]

    # Booked patients: spread across the day in 30-min windows, mostly on time
    booked_slots = [open_min + w * 30 + 10 for w in range(14)]  # 14 booked appointments
    pid = 1
    events = []
    for slot in booked_slots:
        late = rng.uniform(0, 1) < 0.15
        noise = rng.normal(22, 6) if late else rng.normal(0, 4)
        arrival = slot + noise
        events.append({"kind": "booked", "arrival": arrival, "slot": slot})

    # Walk-ins across the day, Poisson-ish spacing, includes a couple of emergencies
    t = open_min
    while t < open_min + 480:
        t += rng.exponential(11)
        if t >= open_min + 480:
            break
        level = rng.choice(["Emergency", "Urgent", "Routine"], p=[0.10, 0.20, 0.70])
        events.append({"kind": "walkin", "arrival": t, "level": level})

    events.sort(key=lambda e: e["arrival"])

    for evt in events:
        arrival = evt["arrival"]
        consult_start = arrival + rng.uniform(2, 20)  # some waiting before being seen
        duration = float(np.clip(rng.lognormal(mean=np.log(12), sigma=0.32), 4, 35))
        consult_end = consult_start + duration
        doctor = doctors[pid % len(doctors)]

        if evt["kind"] == "booked":
            rows.append({
                "date": date, "patient_id": f"P{pid:03d}",
                "arrival_time": _minutes_to_hhmm(arrival), "has_booking": "Y",
                "booked_slot_time": _minutes_to_hhmm(evt["slot"]),
                # Recorded even though most booked check-ins never need it (see
                # Instructions): if replay finds this one arrived outside the
                # grace period, it's demoted and re-triaged -- having a real
                # value here keeps that path deterministic instead of falling
                # back to a random draw. Booked routine follow-ups are
                # overwhelmingly Routine in practice.
                "triage_level": "Routine",
                "consultation_start": _minutes_to_hhmm(consult_start),
                "consultation_end": _minutes_to_hhmm(consult_end),
                "doctor_id": doctor,
            })
        else:
            rows.append({
                "date": date, "patient_id": f"P{pid:03d}",
                "arrival_time": _minutes_to_hhmm(arrival), "has_booking": "N",
                "booked_slot_time": "",
                "triage_level": evt["level"],
                "consultation_start": _minutes_to_hhmm(consult_start),
                "consultation_end": _minutes_to_hhmm(consult_end),
                "doctor_id": doctor,
            })
        pid += 1

    log_df = pd.DataFrame(rows)
    doctors_df = pd.DataFrame([
        {"doctor_id": "D1", "available_from": "08:00", "available_until": "16:00"},
        {"doctor_id": "D2", "available_from": "08:00", "available_until": "16:00"},
        {"doctor_id": "D3", "available_from": "08:00", "available_until": "16:00"},
    ])
    shift_df = pd.DataFrame([{"date": date, "clinic_open_time": "08:00", "clinic_close_time": "16:00"}])

    sheets = {
        "Instructions": pd.DataFrame({"Instructions": PATIENT_LOG_INSTRUCTIONS
                                       + ["", "*** This workbook contains FICTIONAL sample data",
                                          "*** for format demonstration only -- not real hospital records."]}),
        "Patient_Log": log_df,
        "Doctors": doctors_df,
        "Shift_Info": shift_df,
    }
    _write_workbook(OUT_DIR / "Patient_Log_Sample.xlsx", sheets)


def _sample_consult_minutes(local_rng) -> float:
    mean, sd = 12.0, 3.5
    sigma2 = np.log(1 + (sd / mean) ** 2)
    mu = np.log(mean) - sigma2 / 2
    return round(float(np.clip(local_rng.lognormal(mu, np.sqrt(sigma2)), 5.0, 28.0)), 1)


def build_patient_input_sample():
    """Busy fictional OPD day for patient_input_sample.csv.

    The original 31-row demo was a format sketch: patients arrived ~10 min
    apart against 3 doctors, so every wait was 0.0 and the UI results table
    looked empty. This rebuilds a morning-peaked day of ~110 patients so CSV
    replay produces real waiting-time / utilisation numbers. P002 (early
    check-in) and P031 (30 min late, forfeits the slot) are kept at their
    documented times so the loader tests still hold.
    """
    local_rng = np.random.default_rng(7)
    rows = []
    used_ids = {"P002", "P031"}
    pid = 1

    def next_id():
        nonlocal pid
        while f"P{pid:03d}" in used_ids:
            pid += 1
        label = f"P{pid:03d}"
        pid += 1
        return label

    # Walk-ins: morning-heavy, matching a typical government OPD registration peak.
    walkin_hourly = [16, 13, 10, 8, 6, 6, 7, 5]  # 71
    for hour, n in enumerate(walkin_hourly):
        start, end = hour * 60, min((hour + 1) * 60, 470)
        times = np.sort(local_rng.uniform(start, end, size=n))
        for t in times:
            level = local_rng.choice(["Emergency", "Urgent", "Routine"], p=[0.10, 0.20, 0.70])
            rows.append({
                "patient_id": next_id(),
                "arrival_time": int(round(float(t))),
                "has_booking": "No",
                "appointment_time": "",
                "check_in_time": "",
                "triage_level": level,
                "service_time": _sample_consult_minutes(local_rng),
            })

    # Booked patients: ~2–3 per 30-minute window across the 8-hour day.
    for window in range(16):
        n_slots = 3 if window < 8 else 2
        window_start = window * 30
        for _ in range(n_slots):
            appointment = window_start + int(local_rng.integers(5, 26))
            if appointment >= 480:
                continue
            noise = int(np.clip(local_rng.normal(0, 5), -12, 18))
            check_in = max(0, appointment + noise)
            level = "Urgent" if local_rng.random() < 0.15 else "Routine"
            rows.append({
                "patient_id": next_id(),
                "arrival_time": check_in,
                "has_booking": "Yes",
                "appointment_time": appointment,
                "check_in_time": check_in,
                "triage_level": level,
                "service_time": _sample_consult_minutes(local_rng),
            })

    rows.append({
        "patient_id": "P002", "arrival_time": 12, "has_booking": "Yes",
        "appointment_time": 30, "check_in_time": 12, "triage_level": "Routine",
        "service_time": 10,
    })
    rows.append({
        "patient_id": "P031", "arrival_time": 210, "has_booking": "Yes",
        "appointment_time": 180, "check_in_time": 210, "triage_level": "Routine",
        "service_time": 11,
    })

    df = pd.DataFrame(rows).sort_values(["arrival_time", "patient_id"]).reset_index(drop=True)
    df.to_csv(OUT_DIR / "patient_input_sample.csv", index=False)


if __name__ == "__main__":
    build_calibration_template()
    build_patient_log_template()
    build_calibration_sample()
    build_patient_log_sample()
    build_patient_input_sample()
