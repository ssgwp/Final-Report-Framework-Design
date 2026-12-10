# Plain-CSV input format

A third, optional input path alongside the Excel workbooks
(`Calibration_Data_*.xlsx`, `Patient_Log_*.xlsx`) and `simulation/config.py`'s
illustrative defaults -- for when spreadsheet software isn't the preferred
tool, or when you want git-diffable, plain-text input files. All three modes
are equivalent in what they let you do; this is a different file format, not
a different capability.

```
python run_from_csv.py --patients data_input/patient_input_sample.csv \
                        --config   data_input/hospital_config_sample.csv \
                        --historical data_input/historical_arrivals_sample.csv
```

`--historical` is optional. Like `run_from_excel.py --trace`, this
deterministically replays the exact patients listed in `patient_input.csv`
under both the hybrid framework and the FCFS baseline -- no random
generation -- so "Experiment A" (FCFS) and "Experiment B" (Hybrid) can be
compared on an identical patient scenario, per Chapter 4 §4.7.6.

## DATA SOURCE -- read before filling these in

1. **Best**: anonymised, aggregate hospital records (hourly arrivals,
   appointment counts, check-in times, consultation durations, doctor
   availability, triage mix).
2. **If unavailable**: hospital staff/clinical expert estimates plus
   published literature, with the assumption stated explicitly in your
   dissertation.
3. **If neither is available**: synthetic values -- but you MUST disclose
   this, e.g.:

   > "Due to the unavailability of patient-level operational data, synthetic
   > input data were generated based on defined assumptions and used
   > consistently across the experimental scenarios."

Do not present made-up numbers as though they were real hospital data. The
filled `*_sample.csv` files in this folder are fictional, for format
demonstration only.

## `patient_input.csv`

One row per patient. **Times are minutes from clinic opening, not clock
times** -- `0 = 08:00`, `30 = 08:30`, `60 = 09:00`, `120 = 10:00`, etc. (or
whatever your clinic's opening time is; the offset is always relative to it).

| Column | Meaning | Example |
|---|---|---|
| `patient_id` | Unique simulated patient | `P001` |
| `arrival_time` | Minutes from opening when the patient arrived | `5` |
| `has_booking` | `Yes` / `No` | `Yes` |
| `appointment_time` | Booked slot, in minutes from opening -- blank if `has_booking = No` | `30` |
| `check_in_time` | Actual check-in time, in minutes from opening -- blank if `has_booking = No` | `25` |
| `triage_level` | `Emergency` / `Urgent` / `Routine` | `Routine` |
| `service_time` | Consultation duration in minutes | `12` |

Do **not** include `queue_type`, `priority_score`, `ordering_timestamp`,
`waiting_time`, `queue_position`, `doctor_assigned`, `consultation_start`, or
`consultation_end` -- these are computed *by* the simulation (Chapter 4
§4.4.4), not supplied to it. Supplying `triage_level` as an input is correct:
the framework treats clinical triage as already having happened, and does
not simulate diagnosis.

`patient_input_sample.csv` deliberately includes one patient (`P031`,
appointment at minute 180, checked in at minute 210 -- 30 minutes late)
booked outside the 15-minute grace period, to exercise the forfeiture rule
(§4.4.4b): the booking is forfeited, the patient is re-triaged, and re-enters
at the back of the FCFS queue rather than keeping their slot.

## `hospital_config.csv`

`parameter,value,unit,description` -- one row per parameter. `value` is the
only column the loader reads; `unit`/`description` are for your own
reference. Required parameters:

| `parameter` | Maps to | Meaning |
|---|---|---|
| `number_of_doctors` | `config.N_DOCTORS` | Doctors available for OPD |
| `clinic_duration` | `config.SIM_DURATION_MINUTES` | Simulated operating period, minutes |
| `booking_grace_period` | `config.GRACE_PERIOD_MINUTES` | Late-arrival tolerance, minutes |
| `time_slot_duration` | `config.SLOT_WINDOW_LENGTH_MINUTES` | Length of one appointment window, minutes |
| `simulation_replications` | `config.N_REPLICATIONS` | For reference/consistency with the auto/calibrate modes -- `run_from_csv.py` itself always runs one deterministic replay, since `patient_input.csv` names specific real patients rather than a distribution to sample from |

The sample's `number_of_doctors = 3` is illustrative only -- for your
dissertation, replace it with a value you can justify from your selected
hospital scenario, or state plainly as a documented assumption.

## `historical_arrivals.csv` (optional)

`time_window,arrival_count` -- 30-minute bins across the operating day, used
to demonstrate the Chapter 4 §4.5/§4.7.4 forecasting pipeline
(`forecasting.moving_average`): historical arrival data → moving average →
expected demand → time-slot capacity. This file is a capacity-*planning*
input, not part of the replay itself -- `patient_input.csv` already states
exactly how many patients booked each window, which `run_from_csv.py` uses
directly for the actual replay's time-slot capacity, since that is more
accurate than a forecast for a day whose real bookings are already known.
`--historical` is here so the pipeline is demonstrated end-to-end and its
output logged, not because the replay needs it to determine capacity.

With only one day of 30-minute counts (as in the sample), each period's
"moving average" trivially equals its single observed value -- append more
rows sharing the same `time_window` label (one set per additional day) to
see the average genuinely smooth across days.
