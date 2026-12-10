"""
Short run (~60 simulated minutes, fewer doctors) that prints a full
chronological event trace, reconstructed from the collected Patient
records, for manual eyeballing that priority-jumping, late-booking
demotion, and grace-period honouring all look correct. Not a pytest
assertion -- see tests/test_end_to_end_smoke.py for the automated version.

Usage:
    python smoke_test.py
"""

from simulation import config
from simulation.model_hybrid import run_hybrid_replication


def main():
    config.SIM_DURATION_MINUTES = 60
    config.N_DOCTORS = 2

    patient_records, _queue_samples, doctor_busy, _elapsed = run_hybrid_replication(replication_index=0)

    events = []
    for r in patient_records:
        events.append((r["arrival_time"], "ARRIVE", r))
        events.append((r["assigned_time"], "ASSIGN", r))
    events.sort(key=lambda e: (e[0], 0 if e[1] == "ARRIVE" else 1))

    header = f"{'t':>7}  {'event':6}  {'id':>4}  {'triage':9} {'queue':9} {'booked':6} {'forfeit':7} {'requeued':8}  wait"
    print(header)
    print("-" * len(header))
    for t, label, r in events:
        print(f"{t:7.2f}  {label:6}  {r['patient_id']:>4}  "
              f"{str(r['triage_level']):9} {str(r['queue_type']):9} "
              f"{str(r['has_booking']):6} {str(r['booking_forfeited']):7} "
              f"{str(r['requeued_after_preemption']):8}  {r['wait_time']:.2f}")

    print(f"\n{len(patient_records)} patients served in a {config.SIM_DURATION_MINUTES}-minute "
          f"smoke run with {config.N_DOCTORS} doctors. Doctor busy-minutes: {doctor_busy}")


if __name__ == "__main__":
    main()
