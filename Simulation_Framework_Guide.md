# Simulation Framework — Technical Guide

Complete reference for how this project works: the simulation engine's mechanics, the directory structure, the component architecture, and what every single Python file does. For the academic write-up of the *design* (not the code), see `Chapter4_Framework_Design.md`. For quick run commands, see `README.md`. This file is the "how does the code actually work" reference underneath both.

---

## 1. What this is

A Python/SimPy discrete-event simulation of a hospital outpatient clinic, built to test one idea: does a **hybrid scheduling framework** (combining priority triage, pre-booked time slots, and FCFS, with emergency preemption) reduce patient waiting time compared to the **pure-FCFS baseline** that Sri Lankan government hospitals currently use? It is not a deployable hospital system — it is a research instrument that runs the same patients through two different scheduling policies and compares the results.

Three ways to give it data, all producing the same kind of output:

| Mode | Input | What happens |
|---|---|---|
| **Auto** | `simulation/config.py` illustrative defaults | Randomly generates 30 days' worth of patients, runs both models, 30 times |
| **Excel — Calibrate** | `data_input/Calibration_Data_*.xlsx` | Recalibrates config.py from real aggregate stats, then same as Auto |
| **Excel — Trace** | `data_input/Patient_Log_*.xlsx` | Replays one *specific* real recorded day exactly, no randomness |
| **CSV** | `data_input/patient_input*.csv` + `hospital_config*.csv` | Same as Excel Trace, plain-CSV format instead of a workbook |

All four are run through one shared simulation engine (`simulation/`) — they only differ in *how patients get created*, never in *how they're scheduled once they exist*.

---

## 2. How it works

### 2.1 Discrete-event simulation, in one paragraph

SimPy doesn't advance time in fixed ticks. It keeps a clock (`env.now`) and a queue of future events. Code is written as Python generator functions ("processes") that `yield` on things like `env.timeout(5)` ("pause 5 simulated minutes") or `yield some_event` ("pause until something else resolves this"). The engine jumps straight to the next event — nothing happens in between — which is why an 8-hour clinic day with ~100 patients simulates in a fraction of a second.

### 2.2 The patient lifecycle

Every patient is a `Patient` object (`simulation/patient.py`) that moves through exactly this sequence:

```
Arrival → Classification (AssignPatient) → wait for Dispatcher → Doctor assigned → Consultation → Done
```

Classification (`simulation/classifier.py`) checks: does this patient have a booking, and did they check in within the 20-minute grace period? If yes → **Time-Slot Queue**. If no (walk-in, or booking forfeited due to lateness) → triage them (Emergency/Urgent/Routine) and route to the **Priority Queue** or **FCFS Queue**.

### 2.3 The Dispatcher — the hard part

SimPy's built-in `Resource`/`PriorityResource` can't express *"check the Priority Queue, then the Time-Slot Queue for the current window, then FCFS, then early Time-Slot arrivals, in that fixed order"* — that's a 4-tier rule across three separate data structures, and native SimPy resources only support one FIFO or one priority number.

So doctors are a plain free-list (`DoctorPool`, `simulation/doctor.py`), not a SimPy `Resource`. Each patient blocks on its own `env.event()` rather than a resource request, and only one process — `dispatcher_process` (`simulation/dispatcher.py`) — is ever allowed to resolve that event. Whenever something changes (new arrival, doctor freed up), a non-blocking message goes into a `wakeup` mailbox; the Dispatcher wakes up, drains the mailbox, and assigns patients to free doctors via `select_next_patient()` — a direct, unit-tested translation of the framework's precedence rule.

**Preemption** (an Emergency patient bumping a slot patient mid-call-in) genuinely needs SimPy's `process.interrupt()`. A small `DOCTOR_CALL_IN_DELAY` (0.25 minute, `config.py`) creates a real window between "doctor assigned" and "consultation started" so this branch is actually reachable and testable, not dead code.

### 2.4 Two models, one arrival stream

`model_hybrid.py` wires together the Dispatcher + three queue managers. `model_baseline.py` deliberately uses a **native, unmodified `simpy.Resource`** instead — no triage, no slots, pure FIFO. This is a validation device as much as a simplification: an independent implementation means a bug in the custom Dispatcher can't silently flatter the comparison.

Both models replay the *exact same* arrival schedule for a given replication index — same patients, same arrival times, same triage, same consultation durations (`rng.py`'s independently-seeded streams: arrival/service/triage/booking/lateness). This is "common random numbers": any difference in the results is attributable to the scheduling policy, not to who happened to show up when.

### 2.5 What actually gets measured

`simulation/metrics.py` turns each finished patient into a flat record, then aggregates per replication: throughput, mean/median wait (overall, by triage level, by queue type), doctor utilisation, and `pct_bookings_honoured` (time-slot performance — what fraction of bookings weren't forfeited to lateness). Across 30 replications, `summarise_across_replications()` computes mean/std/95% CI using a *t*-distribution over the replication-level means (not raw per-patient waits — that would violate independence).

---

## 3. Directory structure

```
Project Dissertation Framework Design/
│
├── simulation/                    ← the engine (see §5.1)
│   ├── config.py                  ← all tunable parameters ("hospital config file")
│   ├── patient.py                 ← Patient data model
│   ├── ordering.py                ← tie-break rule
│   ├── priority_queue.py          ← Priority Queue
│   ├── fcfs_queue.py              ← FCFS Queue
│   ├── time_slot_manager.py       ← Time-Slot Queue + grace period + preemption support
│   ├── classifier.py              ← AssignPatient (routing logic)
│   ├── dispatcher.py              ← the Dispatcher (core scheduling decision)
│   ├── doctor.py                  ← doctor free-list
│   ├── forecasting.py             ← moving-average demand forecast
│   ├── arrivals.py                ← arrival schedule generation + patient lifecycle process
│   ├── rng.py                     ← seeded random streams (common random numbers)
│   ├── model_hybrid.py            ← wires the hybrid framework together
│   ├── model_baseline.py          ← pure-FCFS baseline (independent implementation)
│   ├── metrics.py                 ← per-patient records → aggregated statistics
│   └── data_loader.py             ← reads Excel/CSV input, calibrates config.py
│
├── tests/                         ← 42 pytest tests (see §5.3)
│
├── data_input/                    ← manual-input templates, samples, and docs (see §5.4)
│
├── run_experiments.py             ← CLI: Auto mode (config.py defaults)
├── run_from_excel.py              ← CLI: Calibrate / Trace modes (Excel workbooks)
├── run_from_csv.py                ← CLI: CSV-replay mode (plain CSV files)
├── simulation_ui.py               ← desktop GUI wrapping all of the above
├── web_api.py / start_web.py      ← browser UI API (FastAPI) + launcher
├── web/                           ← React hospital-testing front end
├── Run Web App.bat                ← double-click launcher for the browser UI
├── smoke_test.py                  ← short run + printed event trace, for eyeballing correctness
├── generate_plots.py              ← results/*.csv → results/plots/*.png
├── conftest.py                    ← pytest path setup
├── requirements.txt               ← minimum-version dependency list
├── Run Simulation UI.bat          ← double-click launcher for simulation_ui.py
│
├── Chapter4_Framework_Design.md   ← the dissertation chapter (design, not code)
├── Simulation_Model_Slide.md      ← presentation-ready slide content
├── README.md                      ← practical usage guide
├── Simulation_Framework_Guide.md  ← this file
│
└── results/, results_calibrated/, results_csv/, results_trace/
                                    ← output CSVs, one folder per input mode
```

---

## 4. Architecture

### 4.1 Component diagram

```mermaid
flowchart LR
    subgraph Input["Data Sources"]
        CFG[("config.py /\nExcel / CSV")]
        HIST[("Historical\narrival data")]
    end

    ARR[arrivals.py\nArrival schedule]
    CLS[classifier.py\nTriage / Classifier]
    PQ[priority_queue.py]
    FQ[fcfs_queue.py]
    TS[time_slot_manager.py]
    FC[forecasting.py]
    DISP{{dispatcher.py\nScheduler / Dispatcher}}
    DOC[[doctor.py\nDoctorPool]]
    MET[metrics.py]

    CFG --> ARR
    HIST --> FC
    FC -->|slot capacity| TS

    ARR -->|new arrival| CLS
    CLS -->|urgent/emergency| PQ
    CLS -->|routine, walk-in| FQ
    CLS -->|pre-booked, on time| TS

    PQ --> DISP
    FQ --> DISP
    TS --> DISP
    DISP -->|assigns| DOC
    DOC -->|consultation done| MET

    style DISP fill:#6A1B9A,color:#fff
    style DOC fill:#2E7D32,color:#fff
```

This is the same architecture as Chapter 4 Figure 4.2 — the code is a literal implementation of it, module for module.

### 4.2 Data flow, end to end

```
Input (config.py | Excel | CSV)
        │
        ▼
rng.py ── generates seeded random streams (arrival, service, triage, booking, lateness)
        │
        ▼
arrivals.py ── builds the day's arrival schedule (ArrivalEvent list)
        │
        ▼
model_hybrid.py / model_baseline.py ── runs one replication
        │            (arrival_driver spawns patient_process for each event)
        ▼
classifier.py ── AssignPatient routes each patient to a queue
        │
        ▼
priority_queue.py / time_slot_manager.py / fcfs_queue.py ── hold waiting patients
        │
        ▼
dispatcher.py ── picks the next patient whenever a doctor frees up
        │
        ▼
doctor.py ── tracks doctor busy time
        │
        ▼
metrics.py ── per-patient record → per-replication aggregate → cross-replication summary
        │
        ▼
results*/*.csv  +  results*/plots/*.png  +  desktop UI table & chart
```

---

## 5. File-by-file reference

### 5.1 `simulation/` — the engine

| File | What it does | Key symbols |
|---|---|---|
| **`config.py`** | Every tunable parameter in one place: clinic duration, doctor count, arrival rate, consultation-time distribution, triage mix, grace period, slot window length, replication count. Illustrative defaults, not real data. Doubles as the "hospital-level configuration file" referenced in Chapter 4 §4.7.4. | `N_DOCTORS`, `SIM_DURATION_MINUTES`, `GRACE_PERIOD_MINUTES`, `TRIAGE_MIX`, `DOCTOR_CALL_IN_DELAY_MINUTES` |
| **`patient.py`** | The `Patient` dataclass. Deliberately keeps `arrival_time` (immutable, drives the wait-time metric) separate from `ordering_timestamp` (resets on re-classification, used only for queue tie-breaking). Also carries `preset_triage_level`/`recorded_service_minutes` for trace-replay patients (real data, bypassing random generation). | `Patient`, `TriageLevel`, `QueueType` |
| **`ordering.py`** | One function implementing the tie-break rule (higher priority first, then earlier timestamp), used by every queue manager so there's a single source of truth. | `sort_key` |
| **`priority_queue.py`** | Heap-based queue for Emergency/Urgent patients. | `PriorityQueueManager` |
| **`fcfs_queue.py`** | Plain deque, strict arrival order. | `FCFSQueueManager` |
| **`time_slot_manager.py`** | Holds booked patients per time window. Implements the grace-period check (`check_in` — **signed** delta, only lateness forfeits a booking, not early arrival — see §7), window capacity tracking, and the requeue-at-front logic used when an emergency preempts a slot. | `TimeSlotManager`, `.check_in()`, `.requeue_at_front()`, `.is_window_full()` |
| **`classifier.py`** | `AssignPatient` — the routing decision every patient goes through once. Checks booking/grace-period first, then triages walk-ins and forfeited bookings, then triggers the preemption check if an emergency arrives during a full slot window. | `assign_patient`, `TriageClassifier` |
| **`dispatcher.py`** | The core scheduling decision: `select_next_patient()` (pure function, directly unit-tested) implements the 4-tier precedence rule; `dispatcher_process()` is the SimPy process that owns every doctor assignment, woken via a mailbox pattern. | `select_next_patient`, `dispatcher_process` |
| **`doctor.py`** | Plain free-list of doctor IDs (not a SimPy `Resource` — see §2.3), tracks busy-time per doctor for the utilisation metric. | `DoctorPool` |
| **`forecasting.py`** | Lightweight demand forecasting: `moving_average()` over historical arrival counts, `compute_slot_capacity()` turns a forecast into a number of bookable slots per window. Deliberately simple — no ML — to stay usable with limited real-world data. | `moving_average`, `compute_slot_capacity`, `build_window_capacities` |
| **`arrivals.py`** | Builds the day's arrival schedule (`generate_arrival_schedule` for synthetic mode) and runs the actual patient lifecycle process (`patient_process`) that every patient — synthetic or real — goes through: classify → wait for assignment → call-in delay → consultation, with the preemption-retry loop. | `ArrivalEvent`, `generate_arrival_schedule`, `arrival_driver`, `patient_process` |
| **`rng.py`** | Seeds five independent random streams per replication (arrival, service, triage, booking, lateness) so the hybrid and baseline models see bit-for-bit identical patients — common random numbers. | `make_streams` |
| **`model_hybrid.py`** | Wires everything above into one runnable replication of the hybrid framework: builds the queues, `DoctorPool`, starts the Dispatcher and arrival processes, runs until the day fully drains ("soft close"). | `run_hybrid_replication` |
| **`model_baseline.py`** | Same arrival stream, but every patient goes through one native `simpy.Resource` — no triage, no slots, no custom Dispatcher. An independent implementation, not a shortcut. | `run_baseline_replication` |
| **`metrics.py`** | Converts a finished `Patient` into a flat record; aggregates per replication (throughput, mean/median wait overall and by class, utilisation, booking-honour rate); summarises across replications with 95% confidence intervals (guards against the zero-variance edge case — see §7). | `patient_to_record`, `aggregate_replication`, `summarise_across_replications` |
| **`data_loader.py`** | Reads all three manual-input formats: Excel calibration workbook → `CalibrationInputs` → overrides `config.py`; Excel patient log → exact replay schedule; plain CSV (`patient_input.csv`/`hospital_config.csv`/`historical_arrivals.csv`) → same, different file format. The single biggest file in the project — it's the bridge between "real-ish data" and the engine above. | `read_calibration_workbook`, `apply_calibration`, `build_schedule_from_patient_log`, `read_hospital_config_csv`, `build_schedule_from_patient_csv` |

### 5.2 Entry-point scripts (project root)

| File | What it does |
|---|---|
| **`run_experiments.py`** | **Auto mode.** Runs 30 replications × {hybrid, baseline} using `config.py`'s illustrative defaults. Writes `results/*.csv`, prints a console summary and sanity checks (utilisation ≤ 1, hybrid protects priority patients, etc.). |
| **`run_from_excel.py`** | **Calibrate / Trace modes.** `--calibrate <workbook>` recalibrates `config.py` from an aggregate-stats Excel workbook then runs 30 stochastic replications (`results_calibrated/`). `--trace <workbook>` deterministically replays one real recorded day from a Patient Log workbook, no randomness (`results_trace/`). |
| **`run_from_csv.py`** | **CSV mode.** `--patients <csv> --config <csv> [--historical <csv>]` — same deterministic replay as `--trace`, plain-CSV format instead of Excel. Writes `results_csv/`. |
| **`simulation_ui.py`** | Tkinter desktop app wrapping all four modes above in one window: pick a mode, browse to files if needed, hit Run, watch live progress and a results table + chart. Calls the exact same functions the CLI scripts use, in a background thread. See §6 for its internal structure. |
| **`web_api.py`**, **`start_web.py`**, **`web/`** | Browser UI for the same four modes, aimed at a hospital bringing its own files. FastAPI (`web_api.py`) accepts uploads, runs the CLI functions under a lock (config.py is process-global), and streams the process log; the React app in `web/` is the interface. `python start_web.py` or `Run Web App.bat`. |
| **`smoke_test.py`** | A short (~60 min simulated), small-volume hybrid run that prints every patient's arrival/assignment/triage/queue-type as a readable table — for manually eyeballing that priority-jumping, late-booking demotion, and grace periods look right, rather than trusting only automated assertions. |
| **`generate_plots.py`** | Reads `results/*.csv` (after `run_experiments.py`) and writes four Matplotlib PNGs to `results/plots/`: the four headline metrics, wait-by-triage-class, wait-time distribution, and queue-length-over-time. |
| **`conftest.py`** | Adds the project root to `sys.path` so `pytest` can find the `simulation` package regardless of where it's invoked from. |
| **`Run Simulation UI.bat`** | Double-click launcher for `simulation_ui.py` — resolves the project directory automatically, checks the venv exists, keeps the console open on error. |

### 5.3 `tests/` (42 tests)

| File | Covers |
|---|---|
| `test_priority_queue.py`, `test_fcfs_queue.py`, `test_time_slot_manager.py` | Each queue manager in isolation — no SimPy involved. Includes the early-arrival-never-forfeits regression test (§7). |
| `test_dispatcher_selection.py` | `select_next_patient()`'s 4-tier precedence rule, all branches, directly — no SimPy environment needed. |
| `test_preemption.py` | The one mechanic that *does* need a real SimPy environment: manufactures a full slot window mid-call-in-delay, injects an emergency, asserts the interrupt/requeue actually fires. |
| `test_metrics.py` | `pct_bookings_honoured` aggregation, and the zero-variance confidence-interval fix (§7). |
| `test_data_loader.py` | Every Excel/CSV loader function against the real sample files in `data_input/`, so a template/loader mismatch is caught immediately. |
| `test_end_to_end_smoke.py` | Runs a full hybrid + baseline replication and asserts basic sanity (no negative waits, utilisation in range, priority ordering holds on average). |

### 5.4 `data_input/`

Templates (blank, headers only) and samples (filled with fictional illustrative data) for the two manual-input modes, plus their format documentation:

- `Calibration_Data_{Template,Sample}.xlsx`, `Patient_Log_{Template,Sample}.xlsx` — Excel workbooks
- `patient_input_{template,sample}.csv`, `hospital_config_{template,sample}.csv`, `historical_arrivals_{template,sample}.csv` — plain-CSV equivalents
- `CSV_INPUT_README.md` — column-by-column reference for the CSV files
- `build_templates.py` — regenerates all four Excel workbooks (`python data_input/build_templates.py`)

---

## 6. The desktop UI's internal structure (`simulation_ui.py`)

Not part of the simulation engine itself — a Tkinter front end that calls the same functions the CLI scripts use, so there is exactly one implementation of the actual logic.

- **Threading**: the simulation runs on a background thread (`_worker`); the main thread only polls a queue (`_poll_queue`) and updates widgets — Tkinter and Matplotlib are not thread-safe, so nothing touches a widget except the main thread.
- **Config isolation**: since the UI keeps one Python process alive across multiple runs (unlike separate CLI invocations), it snapshots `config.py`'s true defaults once at startup and resets to that snapshot before *every* run — otherwise running Calibrate then Auto would leak the calibrated values into Auto.
- **Custom tabs**: "Process log"/"Results" are plain `tk.Label` widgets with click handlers, not ttk.Notebook — every ttk theme bakes in its own selected-tab sizing convention that isn't fully controllable, so this guarantees pixel-identical tabs where only colour changes on selection.
- **Lazy matplotlib import**: the window appears immediately; matplotlib (which can take several seconds to import on a fresh environment) loads afterward, so there's never a blank screen with no feedback.

---

## 7. Real bugs found and fixed during development

Worth knowing about since they affect how to interpret any results generated before the fix:

1. **Utilisation denominator.** Early on, doctor utilisation was computed against the *nominal* day length, but the "soft close" rule lets a day run past nominal closing to drain a backlog — this could read utilisation above 100%. Fixed to use actual elapsed simulated time.
2. **Zero-variance confidence intervals.** `pct_bookings_honoured` is trivially 1.0 for every baseline replication (no booking concept at all) — scipy's t-distribution is undefined for zero standard error and returned `NaN` with a `RuntimeWarning`. Fixed to report a correct zero-width interval at the mean.
3. **Grace-period check used `abs()`.** `TimeSlotManager.check_in()` used to forfeit a booking if the check-in time was more than 15 minutes away from the slot *in either direction* — meaning a patient arriving 18 minutes **early** was wrongly forfeited, contradicting both the chapter's own pseudocode (a signed delta) and its prose ("arrives *after* the grace period"). Fixed to only penalise lateness. Found via the CSV sample data, which happened to include an early check-in.

---

## 8. Where to look next

- **Want to change what's simulated?** Start at `simulation/config.py` (parameters) or `simulation/dispatcher.py` (the actual scheduling logic).
- **Want to feed in real data?** `data_input/CSV_INPUT_README.md` or the Excel workbooks' `Instructions` sheets.
- **Want to understand *why* a design choice was made, not just what the code does?** `Chapter4_Framework_Design.md` and the "Implementation notes worth citing in Chapter 5" section of `README.md`.
- **Want to run it?** `README.md`'s "Run" section, or just double-click `Run Simulation UI.bat`.
