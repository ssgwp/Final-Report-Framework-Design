"""
Alternative entry point to run_experiments.py: runs the simulation using
data loaded from a manually-maintained Excel workbook (simulation/data_loader.py)
instead of simulation/config.py's illustrative defaults. See data_input/ for
the two workbook templates and filled sample workbooks.

Usage:
    python run_from_excel.py --calibrate data_input/Calibration_Data_Sample.xlsx
    python run_from_excel.py --trace data_input/Patient_Log_Sample.xlsx

--calibrate recalibrates config.py's constants from aggregate/summary
statistics, then runs the normal N-replication stochastic experiment
(same shape as run_experiments.py) -> results_calibrated/*.csv

--trace replays one real recorded day exactly as it happened (no random
generation) under both the hybrid framework and the FCFS baseline, so you
can compare what the hybrid framework would have done against what actually
happened -> results_trace/*.csv
"""

import argparse
import sys
from pathlib import Path

import pandas as pd

from simulation import config, data_loader
from simulation.metrics import aggregate_replication, summarise_across_replications
from simulation.model_baseline import run_baseline_replication
from simulation.model_hybrid import run_hybrid_replication


def run_calibrated(path: str) -> None:
    inputs = data_loader.read_calibration_workbook(path)
    data_loader.apply_calibration(inputs)

    print(f"Calibrated from {path}:", file=sys.stderr)
    print(f"  N_DOCTORS={config.N_DOCTORS}  SIM_DURATION_MINUTES={config.SIM_DURATION_MINUTES:.0f}", file=sys.stderr)
    print(f"  MEAN_INTERARRIVAL_WALKIN={config.MEAN_INTERARRIVAL_WALKIN:.2f} min  "
          f"BOOKED_FRACTION={config.BOOKED_FRACTION:.2f}", file=sys.stderr)
    print(f"  CONSULT_MEAN={config.CONSULT_MEAN_MINUTES:.2f} min  "
          f"CONSULT_SD={config.CONSULT_SD_MINUTES:.2f} min", file=sys.stderr)
    print(f"  TRIAGE_MIX={ {k: round(v, 3) for k, v in config.TRIAGE_MIX.items()} }", file=sys.stderr)
    print(f"  GRACE_PERIOD_MINUTES={config.GRACE_PERIOD_MINUTES:.1f}  "
          f"SLOT_WINDOW_LENGTH_MINUTES={config.SLOT_WINDOW_LENGTH_MINUTES:.1f}\n", file=sys.stderr)

    results_dir = Path(__file__).parent / "results_calibrated"
    results_dir.mkdir(exist_ok=True)

    all_records, replication_rows = [], []
    for rep in range(config.N_REPLICATIONS):
        h_records, _, h_busy, h_elapsed = run_hybrid_replication(rep)
        b_records, _, b_busy, b_elapsed = run_baseline_replication(rep)
        all_records.extend(h_records)
        all_records.extend(b_records)
        replication_rows.append(aggregate_replication(
            h_records, "hybrid", rep, h_busy, config.N_DOCTORS, h_elapsed))
        replication_rows.append(aggregate_replication(
            b_records, "baseline", rep, b_busy, config.N_DOCTORS, b_elapsed))
        print(f"  replication {rep + 1}/{config.N_REPLICATIONS} complete", file=sys.stderr)

    patient_df = pd.DataFrame(all_records)
    replication_df = pd.DataFrame(replication_rows)
    summary_df = summarise_across_replications(replication_df)

    patient_df.to_csv(results_dir / "patient_level.csv", index=False)
    replication_df.to_csv(results_dir / "replication_summary.csv", index=False)
    summary_df.to_csv(results_dir / "summary.csv", index=False)

    print(f"\nWrote calibrated results to {results_dir}\\", file=sys.stderr)
    display_cols = ["scenario", "n_replications", "throughput_mean", "mean_wait_mean",
                     "mean_wait_ci_low", "mean_wait_ci_high", "doctor_utilisation_mean"]
    print("\n=== Summary (calibrated from real data, mean across replications, 95% CI) ===")
    print(summary_df[display_cols].to_string(index=False))
    return patient_df, replication_df, summary_df


def run_trace(path: str) -> None:
    log_df = data_loader.read_patient_log(path)
    shift_df = data_loader.read_shift_info(path)
    doctors_df = data_loader.read_doctors(path)

    if log_df["date"].nunique() > 1 or shift_df["date"].nunique() > 1:
        print("NOTE: multiple dates found in the workbook; using only the first "
              "Shift_Info row for operating hours.", file=sys.stderr)
    shift_row = shift_df.iloc[0]
    n_doctors = len(doctors_df)
    open_time, close_time = shift_row["clinic_open_time"], shift_row["clinic_close_time"]
    sim_duration = data_loader.parse_hhmm(close_time) - data_loader.parse_hhmm(open_time)

    schedule, capacities = data_loader.build_schedule_from_patient_log(log_df, open_time)

    config.N_DOCTORS = n_doctors
    config.SIM_DURATION_MINUTES = sim_duration

    print(f"Replaying {len(schedule)} real patients from {path} "
          f"({n_doctors} doctors, {sim_duration:.0f}-minute day)\n", file=sys.stderr)

    h_records, _, h_busy, h_elapsed = run_hybrid_replication(0, schedule=schedule, capacities=capacities)
    b_records, _, b_busy, b_elapsed = run_baseline_replication(0, schedule=schedule)

    results_dir = Path(__file__).parent / "results_trace"
    results_dir.mkdir(exist_ok=True)
    pd.DataFrame(h_records + b_records).to_csv(results_dir / "patient_level.csv", index=False)

    rows = [
        aggregate_replication(h_records, "hybrid", 0, h_busy, n_doctors, h_elapsed),
        aggregate_replication(b_records, "baseline", 0, b_busy, n_doctors, b_elapsed),
    ]
    replication_df = pd.DataFrame(rows)
    replication_df.to_csv(results_dir / "summary.csv", index=False)

    print(f"Wrote trace-replay results to {results_dir}\\\n", file=sys.stderr)
    print("=== This real recorded day, replayed under each scenario ===")
    print(replication_df[["scenario", "throughput", "mean_wait", "median_wait",
                           "doctor_utilisation"]].to_string(index=False))
    return pd.DataFrame(h_records + b_records), replication_df


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--calibrate", metavar="WORKBOOK",
                        help="Calibration_Data workbook: recalibrate config.py, then run the normal N-replication experiment")
    group.add_argument("--trace", metavar="WORKBOOK",
                        help="Patient_Log workbook: deterministically replay one real recorded day")
    args = parser.parse_args()

    if args.calibrate:
        run_calibrated(args.calibrate)
    else:
        run_trace(args.trace)


if __name__ == "__main__":
    main()
