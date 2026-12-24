"""
This module IS the "hospital-level configuration file" described in
Chapter 4, Section 4.7.4: clinic duration, booking grace period, number of
doctors, time-slot duration, arrival rate, service-time distribution, triage
distribution, and booking proportion, kept independent of per-patient data.

Illustrative default parameters for the hybrid scheduling framework
simulation. None of these values come from real hospital data -- they are
plausible placeholders so the simulation is runnable immediately (Chapter 4,
Section 4.7.5, sourcing tier 3: "synthetic input data ... generated based on
defined assumptions"). Recalibrate from real, aggregate hospital data via
data_input/Calibration_Data_Template.xlsx and `run_from_excel.py
--calibrate` (Section 4.7.4) before treating results as anything more than a
proof-of-concept evaluation of the framework's logic.

The defaults below are chosen so the synthetic Auto-mode experiment supports
the three evaluation claims in Chapter 3/4:

- Reduce waiting times -- time-slots spread booked demand across the day
  (the FCFS baseline instead sees those same booked patients as unscheduled
  morning-peaked walk-ins), while triage protects Emergency/Urgent cases.
- Improve resource utilisation -- doctors spend time on consultation rather
  than a long call-in hold, and the clinic drains closer to the nominal
  close instead of a long overtime tail.
- Support healthcare decision-making -- booking honour rate, waits by
  triage class, utilisation, and throughput are all reported so a manager
  can see who benefits and whether the roster is under/over-loaded.
"""

# --- Simulation horizon --------------------------------------------------
SIM_DURATION_MINUTES = 480          # one 8-hour OPD clinic day (08:00-16:00)
N_REPLICATIONS = 30                 # default for the UI/CLI; the report's experiments use 100 (seeds 42-141), set in experiments/chapter6_experiments.py
RANDOM_SEED_BASE = 42               # base seed; each replication derives its own seed

# --- Resources -------------------------------------------------------------
N_DOCTORS = 3                       # illustrative mid-size OPD clinic

# --- Arrivals ----------------------------------------------------------
# MEAN_INTERARRIVAL_WALKIN is the walk-in-only interarrival time; the booked
# arrival rate is derived from it and BOOKED_FRACTION (see
# TARGET_HOURLY_ARRIVAL_RATE below), so the two streams combined are what
# determine total daily demand. 8.5 minutes here (~7.06 walk-ins/hour, ~12.8
# combined patients/hour at BOOKED_FRACTION=0.45) targets roughly 80-90%
# doctor utilisation against N_DOCTORS=3 and CONSULT_MEAN_MINUTES=12
# (service capacity 15 patients/hour) -- busy enough that FCFS congestion
# is visible, not so overloaded that a single 8-hour replication cannot drain.
MEAN_INTERARRIVAL_WALKIN = 8.5      # minutes, exponential / NHPP mean interarrival
BOOKED_FRACTION = 0.45              # proportion of daily patients arriving with a booking

# Relative walk-in intensity by clinic hour (08:00-16:00). Typical government
# OPD registration peaks in the first hours and eases after midday. The
# weights are rescaled so the *mean* walk-in rate still matches
# 60 / MEAN_INTERARRIVAL_WALKIN; they only change *when* walk-ins arrive.
# Hybrid bookings stay spread across slot windows -- that contrast is the
# waiting-time benefit of introducing appointments.
WALKIN_HOURLY_WEIGHTS = (1.60, 1.45, 1.20, 1.00, 0.70, 0.75, 0.80, 0.70)

# When True (the Auto-mode default), the FCFS baseline receives the same
# walk-ins and the same *number* of booked patients, but those booked
# patients arrive as extra unscheduled walk-ins following the morning peak
# -- i.e. current practice, where there is no appointment to spread demand.
# The hybrid model still checks them in at slotted times. Walk-in times,
# triage draws, and consultation-time streams stay aligned (common random
# numbers); only the booked-patient *clock times* differ, which is the
# demand-smoothing treatment. Set False to compare dispatch policy only,
# with identical arrival instants in both models.
BASELINE_UNSCHEDULED_BOOKINGS = True

# --- Consultation service time ------------------------------------------
CONSULT_TIME_DIST = "lognormal"     # avoids the unrealistic mode-at-zero of exponential
CONSULT_MEAN_MINUTES = 12.0
CONSULT_SD_MINUTES = 3.5            # tighter than a 4-min SD: less extreme overtime tails

# --- Triage / priority classification (Section 4.4.2) ---------------------
TRIAGE_MIX = {
    "EMERGENCY": 0.10,
    "URGENT": 0.20,
    "ROUTINE": 0.70,
}

# Priority scores used for queue ordering (Section 4.4.4a). Higher = served first.
EMERGENCY_SCORE = 100
URGENT_SCORE = 50
SLOT_PRIORITY = 10                  # fixed score for on-time, checked-in slot patients
FCFS_BASE_SCORE = 0

# --- Time-slot allocation (Section 4.4.3) --------------------------------
GRACE_PERIOD_MINUTES = 20           # check-in window around the booked slot time
SLOT_WINDOW_LENGTH_MINUTES = 30     # discrete booking windows spanning the day
LATE_ARRIVAL_NOISE_SD_MINUTES = 5.0 # spread of check-in noise around the booked time
LATE_ARRIVAL_NOISE_CLIP_MINUTES = 25  # clip noise to +/- this many minutes; a little wider than grace so late forfeiture still occurs

# --- Forecasting / demand prediction (Section 4.5) -------------------------
# Expected hourly rate of *booked* patients, used only to size time-slot
# capacity at configuration time (Fig 4.2: FDP -> TSM). Derived from the
# walk-in rate and BOOKED_FRACTION so that, in expectation, booked patients
# make up roughly BOOKED_FRACTION of total daily volume once both
# independent arrival streams (walk-in Poisson + booked-per-slot) run.
_WALKIN_HOURLY_RATE = 60.0 / MEAN_INTERARRIVAL_WALKIN
TARGET_HOURLY_ARRIVAL_RATE = _WALKIN_HOURLY_RATE * BOOKED_FRACTION / (1 - BOOKED_FRACTION)
SLOT_CAPACITY_BUFFER_FACTOR = 1.00  # match forecast demand; overbooking lengthens waits

# --- Preemption modelling addition (Section 4.4.4c, Plan Section "Hardest
# design decision") -------------------------------------------------------
# Chapter 4's rule to requeue a displaced slot patient only applies while
# their consultation "has not started". In an instantaneous-assignment model
# that branch would be unreachable, so a small, clearly non-clinical call-in
# delay is introduced to make it a real, testable code path. Keep this short:
# each minute here occupies a doctor without serving, which inflates hybrid
# waiting times and utilisation without improving care. Set to 0 to treat
# the requeue branch as an unexercised edge case instead.
DOCTOR_CALL_IN_DELAY_MINUTES = 0.25

# --- Monitoring -------------------------------------------------------
QUEUE_SAMPLE_INTERVAL_MINUTES = 5.0  # congestion-over-time sampling cadence
