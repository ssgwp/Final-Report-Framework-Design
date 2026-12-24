# Simulation Model — Slide Content

Ready to copy directly into presentation software. Matches the reviewer-recommended structure exactly.

---

## Slide: Simulation Model

**Simulation Environment**

| Inputs | Scheduling Policies | Outputs |
|---|---|---|
| Patient arrival rate | FCFS Scheduling | Average waiting time |
| Booking information | Priority/Triage Scheduling | Median waiting time |
| Check-in time | Time-Slot Scheduling | Queue length |
| Triage level | Hybrid Dispatcher | Doctor utilisation |
| Consultation time | Emergency Preemption | Patient throughput |
| Doctor availability | 20-min grace period | Waiting time by triage |
| Time-slot capacity | Demand Forecasting | 95% Confidence Interval |
| Clinic duration | | Time-slot performance |

**Pipeline (place beneath the three columns):**

```
Input Data  →  Python/SimPy Simulation  →  Hybrid vs FCFS  →  Performance Evaluation
```

---

## Speaker notes / supporting points

- The three-column structure mirrors how the framework is actually built: Inputs feed the classifier and queue managers (Chapter 4, §4.4), Scheduling Policies are the hybrid decision logic (§4.4.4), and Outputs are the four Chapter 3 metrics plus two additions — median wait and time-slot performance — that the original slide was missing.
- Both scenarios (Hybrid and FCFS Baseline) receive the *same* patient input — same arrivals, same triage, same service times — via common random numbers, so the comparison isolates the effect of the scheduling policy itself (Chapter 4, §4.7.6).
- Every input value used in evaluation is either sourced from real (anonymised, aggregate) hospital data, informed by staff/expert input plus literature, or explicitly disclosed as synthetic — never presented as real hospital data without a source (Chapter 4, §4.7.5).
