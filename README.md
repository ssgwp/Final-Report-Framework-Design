# Hybrid outpatient scheduling simulation (MSc dissertation code)

> **Parameter note.** The original design text used a 15-minute booking grace period and a 1-minute call-in delay. The executed values in `simulation/config.py` are **20 minutes** and **0.25 minute**, and every result in the report uses them (report Section 4.4 and Table 21). The "18 minutes early against a 15-minute grace period" bug description below records the earlier implementation as it was found.

Code, tests and experiment outputs for the MSc Software Engineering dissertation *Enhancing Appointment Scheduling Efficiency in Sri Lankan Government Hospitals: A Data-Driven and System-Oriented Approach*.
A SimPy discrete-event simulation compares a hybrid FCFS + triage-priority + time-slot policy with a pure first-come-first-served baseline.

**All inputs are synthetic assumptions or cited published figures; there is no patient or hospital data in this repository.**

## Layout

| Folder | Contents |
|---|---|
| `simulation/` | The simulator (config, arrivals, classifier, three queue managers, dispatcher, doctor pool, metrics, models) |
| `tests/` | 48 pytest tests; coverage report in `docs/pytest_coverage_report.txt` |
| `experiments/` | Scripts that produce every table and figure in the report (`chapter6_experiments.py`, `extra_callin_grace.py`, `extra_published_scale.py`, `mechanism_split.py`, `validation_analytic.py`) |
| `data/` | Experiment outputs (CSV) and `run_metadata.json` |
| `data_input/`, `web/`, `simulation_ui.py`, `web_api.py` | Sample input files and the supporting desktop and web tools for running experiments |

## Reproduce the dissertation results

```
pip install -r requirements.txt
python -m pytest --cov=simulation --cov-branch      # 48 tests, 94% statement and branch coverage
python experiments/chapter6_experiments.py --reps 100 --sens-reps 50
python experiments/extra_callin_grace.py
python experiments/extra_published_scale.py
python experiments/validation_analytic.py
python experiments/mechanism_split.py
```

Seeds are fixed (42 + replication index), so the outputs are reproducible. The full set takes about one minute on a laptop.

---

# Hybrid Scheduling Framework Simulation

A Python/SimPy discrete-event simulation implementing the hybrid scheduling
framework designed in Chapter 4 ("Framework Design") of the dissertation,
evaluated against a pure-FCFS baseline for Chapter 5/6. All parameters in
`simulation/config.py` are **illustrative defaults**, not real hospital
data -- recalibrate before treating results as more than a proof-of-concept
evaluation of the framework's logic.

This file covers setup and day-to-day usage. For how the code actually
works internally (engine mechanics, full directory structure, architecture
diagram, and a description of every single `.py` file), see
[`Simulation_Framework_Guide.md`](Simulation_Framework_Guide.md).

### Data provenance (state this explicitly in the dissertation)

Every input value used anywhere in this project -- `simulation/config.py`'s
defaults, the sample workbooks in `data_input/`, any result generated from
either -- follows this sourcing hierarchy (Chapter 4, §4.7.5):

1. **Best**: anonymised, aggregate hospital data (hourly arrivals, appointment
   counts, check-in times, consultation durations, doctor availability,
   triage-category distribution).
2. **If unavailable**: hospital staff/clinical expert input plus published
   literature, with assumptions documented explicitly.
3. **If neither is available**: synthetic values, disclosed plainly rather
   than presented as real. The recommended disclosure sentence:

   > "Due to the unavailability of patient-level operational data, synthetic
   > input data were generated based on defined assumptions and used
   > consistently across the experimental scenarios."

Nothing in this repository is real hospital data -- the config.py defaults
and every `*_Sample.xlsx` workbook are case 3 above.

## Setup

```
pip install -r requirements.txt
```

## Run

```
pytest tests/                 # unit + end-to-end tests
python smoke_test.py          # short run, prints a readable event trace
python run_experiments.py     # full 30-replication experiment -> results/*.csv + console summary
python generate_plots.py      # reads results/*.csv -> results/plots/*.png (run after run_experiments.py)
python simulation_ui.py       # desktop UI: pick auto/calibrate/trace/csv, run, watch progress + results live
python start_web.py           # browser UI: any hospital uploads its own CSV/Excel and compares hybrid vs FCFS
```

Also `run_from_excel.py --calibrate/--trace` and `run_from_csv.py` for the
manual-data input modes -- see "Feeding in real data" below.

### Desktop UI

```
python simulation_ui.py         # or just double-click "Run Simulation UI.bat"
```

`simulation_ui.py` is a Tkinter app (Python standard library, nothing extra
to install) that wraps all four run modes below in one window: pick
**Auto** (config.py defaults), **Calibration workbook**, **Patient Log**
(Excel, exact replay), or **patient_input.csv** (CSV, exact replay). The data
source card lists File, then (for CSV mode) Config and Historical, then
**Run** at the bottom -- each of the three CSV mode files has its own
**Browse…** button and must be picked explicitly; nothing is auto-discovered
or auto-filled, so what you selected is always exactly what's shown. Hit Run
and the same progress output the CLI prints streams live into a log pane
(colour-coded status pill: grey Ready -> blue Running -> green Done / red
Error), followed by a results table and a small comparison chart (mean wait
/ utilisation / throughput, hybrid vs baseline) once it finishes. It calls
the exact same `run_experiments.py` / `run_from_excel.py` / `run_from_csv.py`
functions the CLI uses (in a background thread, so the window stays
responsive) -- it's a front end for those scripts, not a separate
implementation. `Run Simulation UI.bat` is a double-click launcher that
resolves the project directory automatically and checks the venv exists
before starting it.

### Browser UI (any hospital, their own data)

```
python start_web.py             # or double-click "Run Web App.bat"
```

`web/` is a React app; `web_api.py` is the FastAPI backend that calls the
exact same `run_experiments.py` / `run_from_excel.py` / `run_from_csv.py`
functions as the desktop UI. A hospital names the clinic, chooses a data
mode, uploads its files (or fills clinic settings in the form), and runs
hybrid vs FCFS in the browser. CSV patient lists, Excel calibration
workbooks, Excel patient logs, and a no-file synthetic demo are all
supported; blank templates are downloadable from the UI.

`start_web.py` serves the built UI from `web/dist/` at
http://127.0.0.1:8000/ (and opens a browser). If `web/dist/` is missing,
build it once with `cd web && npm install && npm run build`, or run the
Vite dev server (`npm run dev` in `web/`) against the API. `Run Web App.bat`
installs Python extras if needed, builds the UI when Node is available, then
starts the server.

Outputs land in `results/`:
- `patient_level.csv` -- every patient, every replication, both scenarios
- `queue_trajectories.csv` -- periodic queue-length samples (congestion over time)
- `replication_summary.csv` -- one row per replication x scenario x metric
- `summary.csv` -- mean / std / 95% CI across replications, per scenario
- `plots/01_four_metrics_summary.png` -- the four Chapter 3 metrics (wait, utilisation, throughput, peak queue length), hybrid vs baseline
- `plots/02_wait_by_patient_class.png` -- hybrid mean wait by triage class vs baseline overall mean
- `plots/03_wait_time_distribution.png` -- waiting-time histograms, hybrid vs baseline, with medians marked
- `plots/04_queue_length_over_time.png` -- congestion trajectory across the operating day

`replication_summary.csv`/`summary.csv` cover every output in Chapter 4's
Table 4.1 (§4.7.1): throughput, mean/median wait (overall, by triage level,
and by queue type), doctor utilisation, and `pct_bookings_honoured` --
what fraction of booked patients kept their slot rather than being
forfeited to lateness (`simulation/metrics.py:aggregate_replication`). That
last one is trivially 100% for the baseline by construction, since FCFS has
no booking/grace-period concept at all -- only meaningful for the hybrid
scenario.

## Feeding in real data (instead of config.py's illustrative defaults)

`simulation/config.py`'s constants are placeholders -- there is no real
hospital data behind them. `data_input/` and `run_from_excel.py` add a
second, optional input path for when you have actual observations, without
touching the config.py-driven path above (it keeps working exactly as
before).

Two independent modes, matching the two Excel templates in `data_input/`:

```
python run_from_excel.py --calibrate data_input/Calibration_Data_Sample.xlsx
python run_from_excel.py --trace     data_input/Patient_Log_Sample.xlsx
```

| | `--calibrate` | `--trace` |
|---|---|---|
| Workbook | `Calibration_Data_Template.xlsx` | `Patient_Log_Template.xlsx` |
| Sample | `Calibration_Data_Sample.xlsx` | `Patient_Log_Sample.xlsx` |
| What it holds | Aggregate/summary stats: patients per hour (plus optional 30-min historical arrivals for real moving-average forecasting), triage counts, a sample of consultation durations, booking behaviour, a doctor roster | One row per real patient: arrival time, booking status, triage assessment, consultation start/end, doctor; plus the same doctor roster |
| What it does | Recalibrates `simulation/config.py`'s constants from real numbers, then runs the normal 30-replication *stochastic* experiment | Replays one real recorded day exactly as it happened -- **no random generation** -- letting the Dispatcher decide service order under each scenario |
| Output | `results_calibrated/*.csv` | `results_trace/*.csv` |
| Realistic for | Data you can get from a ward audit/survey without full patient records (matches Ch.4 Section 4.2's data-feasibility requirement) | Data you can get if you (or hospital staff) log every patient on a given day |

Both workbooks include a **`Doctors`** sheet (`doctor_id`, `available_from`,
`available_until`) -- the clinic's doctor roster (Chapter 4, §4.7.2). `N_DOCTORS`
is the number of rows in that sheet, not a separately-entered headcount, so
there's one source of truth. Availability windows are recorded for
completeness/future extension; the simulation currently treats every doctor
as available for the whole clinic day rather than modelling staggered shifts
-- state this as a documented simplification if a real roster has staggered
shifts.

The calibration workbook's optional **`Historical_Arrivals`** sheet (30-minute
bins: `date`, `time_period_start`, `arrivals`) genuinely exercises
`forecasting.moving_average()` (Chapter 4, §4.5/§4.7.4) -- if present, the
walk-in arrival rate is derived from a period-of-day moving average across
your recorded dates rather than a single flat daily total; if left empty,
`Hourly_Arrivals`'s simpler total is used instead. Both sample workbooks
include it, demonstrating the forecasting pipeline end to end rather than
leaving it as an unused function.

Both templates include an `Instructions` sheet with the exact column
definitions, units, and the Chapter 4 §4.7.3 field-name correspondence table.
`Calibration_Data_Sample.xlsx` / `Patient_Log_Sample.xlsx` contain
**fictional but plausible** illustrative data (clearly labelled as such)
showing the format working end to end -- do not cite the numbers in them as
real. Regenerate all four workbooks any time with
`python data_input/build_templates.py`.

One caveat worth citing in Chapter 5: in `--trace` mode, a booked patient
whose recorded check-in time falls outside the grace period once replayed
must still be triaged, and if that row's `triage_level` cell was left blank,
the simulation falls back to a single random draw for that one patient --
the only place randomness can enter what's otherwise a fully deterministic
replay. Filling in `triage_level` for booked rows too (as the sample
workbook does) avoids this edge case entirely; see the module docstring in
`simulation/data_loader.py`.

### A third input path: plain CSV (no spreadsheet software required)

`run_from_csv.py` is a third, equivalent way in -- three plain CSV files
instead of an Excel workbook, for git-diffable input or when spreadsheet
software isn't the preferred tool. See `data_input/CSV_INPUT_README.md` for
full column definitions.

```
python run_from_csv.py --patients data_input/patient_input_sample.csv \
                        --config   data_input/hospital_config_sample.csv \
                        --historical data_input/historical_arrivals_sample.csv
```

`--historical` is optional. Like `--trace`, this deterministically replays
the exact patients in `patient_input.csv` under both scenarios -- "Experiment
A" (FCFS) vs "Experiment B" (Hybrid), Chapter 4 §4.7.6/§4.7.8 -- and writes to
`results_csv/*.csv`. `patient_input_sample.csv` includes 31 patients: the 30
from the worked dissertation example plus one (`P031`) deliberately booked
180 minutes but checked in at 210 -- 30 minutes late, past the 20-minute
grace period -- specifically to exercise the forfeiture rule end to end.
`hospital_config.csv` is `parameter,value,unit,description` rows (doctors,
clinic duration, grace period, slot duration, replication count); the
desktop UI's fourth mode has its own Browse… button for each of the three
files (File, Config, Historical) -- none are auto-discovered, so pick each
one explicitly.

## Chapter 4 -> code mapping

| Chapter 4 section / Figure 4.2 component | Module | Key symbol |
|---|---|---|
| 4.4.1 FCFS | `simulation/fcfs_queue.py` | `FCFSQueueManager` |
| 4.4.2 Priority-based scheduling | `simulation/priority_queue.py` | `PriorityQueueManager` |
| 4.4.3 Time-slot allocation | `simulation/time_slot_manager.py` | `TimeSlotManager` |
| 4.4.4(a) AssignPatient | `simulation/classifier.py` | `assign_patient` |
| 4.4.4(b) CheckIn | `simulation/time_slot_manager.py` | `TimeSlotManager.check_in` |
| 4.4.4(c) HandleArrival_DuringFullSlotWindow | `simulation/classifier.py` | `_handle_arrival_during_full_slot_window` |
| 4.4.4(d) Dispatcher_SelectNext | `simulation/dispatcher.py` | `select_next_patient` |
| 4.4.4(e) CompareForTie | `simulation/ordering.py` | `sort_key` |
| 4.5 Forecasting / Demand Prediction | `simulation/forecasting.py` | `compute_slot_capacity`, `moving_average` |
| Fig 4.2 Patient Arrival Handler | `simulation/arrivals.py` | `arrival_driver`, `generate_arrival_schedule` |
| Fig 4.2 Triage/Classifier | `simulation/classifier.py` | `TriageClassifier` |
| Fig 4.2 Scheduler/Dispatcher | `simulation/dispatcher.py` | `dispatcher_process` |
| Fig 4.2 Doctor Resource | `simulation/doctor.py` | `DoctorPool` |
| Pure-FCFS baseline (Ch.5/6 comparison) | `simulation/model_baseline.py` | `run_baseline_replication` |
| Real-data input (Ch.4 4.2 feasibility requirement) | `simulation/data_loader.py`, `run_from_excel.py` | `read_calibration_workbook`, `build_schedule_from_patient_log` |
| Plain-CSV input (Ch.4 4.7.3, alternative to Excel) | `simulation/data_loader.py`, `run_from_csv.py` | `read_patient_csv`, `build_schedule_from_patient_csv` |

## Implementation notes worth citing in Chapter 5

- **Dispatcher precedence.** `simpy.Resource`/`PriorityResource` cannot express
  the Dispatcher's 4-tier, cross-structure precedence rule, so the hybrid
  model uses a plain doctor free-list (`DoctorPool`) plus a single custom
  `dispatcher_process` that owns every assignment decision -- see the
  module docstring in `simulation/dispatcher.py`.
- **`DOCTOR_CALL_IN_DELAY_MINUTES`** (config.py, default 0.25 minute) is a small,
  non-clinical modelling addition: without a gap between "doctor assigned"
  and "consultation started", pseudocode 4.4.4(c)'s
  `consultationStarted = FALSE` branch would be unreachable. Set to 0 to
  treat the preemption/requeue path as an unexercised edge case instead.
- **Common random numbers.** Both models replay the identical arrival
  schedule for a given replication index (`arrivals.generate_arrival_schedule`,
  `rng.make_streams`) so the hybrid-vs-baseline comparison reflects policy
  differences rather than sampling noise. The baseline deliberately uses
  native `simpy.Resource` rather than the hybrid's custom queue managers, as
  an independent implementation cross-check.
- **`arrival_time` vs `ordering_timestamp`** on `Patient` (patient.py) are
  kept distinct: the former is immutable and drives the waiting-time metric;
  the latter is reset at classification per pseudocode `CurrentTime()` and is
  used only for queue tie-breaking (4.4.4e).
- **Soft close.** New arrivals stop at `SIM_DURATION_MINUTES`, but the
  Dispatcher keeps draining already-queued patients past nominal closing
  time, matching how an OPD clinic finishes a day.
- **Replication design.** Each of the `N_REPLICATIONS` runs is an
  independent single 8-hour day (fresh empty state, new seed), not a
  continuous multi-day run with warm-up removal.
- **Zero-variance confidence intervals.** `summarise_across_replications`
  (metrics.py) guards against a metric that is identical across every
  replication (e.g. `pct_bookings_honoured` for the baseline, which is always
  exactly 1.0 by construction) -- scipy's t-distribution is undefined for a
  zero standard error and would otherwise emit a `RuntimeWarning` and return
  `NaN` bounds; the correct interval for a zero-variance sample is a
  zero-width one at the mean, which is what's reported instead.
- **Grace-period check is signed, not absolute (bug fix).** Chapter 4's
  pseudocode 4.4.4(b) compares a *signed* delta (`CurrentTime() -
  bookedSlotTime`) against the grace period, so only lateness can forfeit a
  booking -- arriving early, by any margin, is always honoured. An earlier
  implementation of `TimeSlotManager.check_in` used `abs(now -
  booked_slot_time)`, which incorrectly also forfeited patients who checked
  in well *before* their slot (surfaced by the plain-CSV sample, which
  includes a patient checking in 18 minutes early against a 15-minute grace
  period). Fixed, with a regression test in `tests/test_time_slot_manager.py`
  pinning the early-arrival case. This changes prior `pct_bookings_honoured`
  and downstream wait-time results slightly for any run generated before the
  fix -- re-run `run_experiments.py` if you're citing numbers from before it.
