"""
Third entry point, alongside run_experiments.py (--auto config.py defaults)
and run_from_excel.py (--calibrate/--trace Excel workbooks): runs the
simulation from three plain CSV files instead of a spreadsheet workbook.
See data_input/CSV_INPUT_README.md for the exact column definitions.

Usage:
    python run_from_csv.py --patients data_input/patient_input_sample.csv \
                            --config   data_input/hospital_config_sample.csv \
                            --historical data_input/historical_arrivals_sample.csv

--historical is optional. Like run_from_excel.py --trace, this
deterministically replays the exact patients listed in patient_input.csv
under both the hybrid framework and the FCFS baseline -- no random
generation -- so "Experiment A" (FCFS) and "Experiment B" (Hybrid) can be
compared on an identical patient scenario (Chapter 4 Section 4.7.6).
"""

import argparse
import sys
from pathlib import Path

import pandas as pd

from simulation import config, data_loader
from simulation.metrics import aggregate_replication
from simulation.model_baseline import run_baseline_replication
from simulation.model_hybrid import run_hybrid_replication

RESULTS_DIR = Path(__file__).parent / "results_csv"

DISPLAY_COLS = ["scenario", "throughput", "mean_wait", "median_wait",
                 "mean_wait_emergency", "mean_wait_urgent", "mean_wait_routine",
                 "doctor_utilisation", "pct_bookings_honoured"]


def run_csv_replay(patients_path: str, config_path: str, historical_path: str = None):
    config_values = data_loader.read_hospital_config_csv(config_path)
    data_loader.apply_hospital_config_csv(config_values)

    print(f"Loaded hospital config from {config_path}:", file=sys.stderr)
    print(f"  N_DOCTORS={config.N_DOCTORS}  SIM_DURATION_MINUTES={config.SIM_DURATION_MINUTES:.0f}  "
          f"GRACE_PERIOD_MINUTES={config.GRACE_PERIOD_MINUTES:.0f}  "
          f"SLOT_WINDOW_LENGTH_MINUTES={config.SLOT_WINDOW_LENGTH_MINUTES:.0f}", file=sys.stderr)

    if historical_path:
        historical_df = data_loader.read_historical_arrivals_csv(historical_path)
        forecast_total = data_loader.forecast_daily_total_from_csv(historical_df)
        print(f"  Forecasted total daily arrivals from {historical_path}: {forecast_total:.1f} "
              f"(forecasting.moving_average over {historical_df['time_window'].nunique()} window(s))",
              file=sys.stderr)

    patients_df = data_loader.read_patient_csv(patients_path)
    schedule, capacities = data_loader.build_schedule_from_patient_csv(patients_df)

    print(f"\nReplaying {len(schedule)} patients from {patients_path} "
          f"({config.N_DOCTORS} doctors, {config.SIM_DURATION_MINUTES:.0f}-minute day)\n", file=sys.stderr)

    h_records, _, h_busy, h_elapsed = run_hybrid_replication(0, schedule=schedule, capacities=capacities)
    b_records, _, b_busy, b_elapsed = run_baseline_replication(0, schedule=schedule)

    RESULTS_DIR.mkdir(exist_ok=True)
    patient_df = pd.DataFrame(h_records + b_records)
    patient_df.to_csv(RESULTS_DIR / "patient_level.csv", index=False)

    rows = [
        aggregate_replication(h_records, "hybrid", 0, h_busy, config.N_DOCTORS, h_elapsed),
        aggregate_replication(b_records, "baseline", 0, b_busy, config.N_DOCTORS, b_elapsed),
    ]
    replication_df = pd.DataFrame(rows)
    replication_df.to_csv(RESULTS_DIR / "summary.csv", index=False)

    print(f"Wrote results to {RESULTS_DIR}\\\n", file=sys.stderr)
    print("=== Experiment A (FCFS baseline) vs Experiment B (Hybrid), same patient scenario ===")
    print(replication_df[DISPLAY_COLS].to_string(index=False))

    return patient_df, replication_df


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--patients", required=True, metavar="CSV", help="patient_input.csv")
    parser.add_argument("--config", required=True, metavar="CSV", help="hospital_config.csv")
    parser.add_argument("--historical", metavar="CSV", default=None,
                         help="historical_arrivals.csv (optional)")
    args = parser.parse_args()
    run_csv_replay(args.patients, args.config, args.historical)


if __name__ == "__main__":
    main()
