# Chapter 4: Framework Design

## 4.1 Introduction

This chapter presents the design of the conceptual scheduling framework proposed by this research to address the inefficiencies associated with manual, First-Come-First-Served (FCFS) appointment scheduling in Sri Lankan government hospitals. Chapter 2 established that reliance on unstructured FCFS queuing contributes to prolonged patient waiting times, uneven congestion across the operating day, and sub-optimal utilisation of clinical staff [CITE]. Chapter 3 subsequently defined the evaluation metrics — average patient waiting time, queue length/congestion level, doctor utilisation rate, and patient throughput — that will be used in Chapter 5 and Chapter 6 to assess the framework's performance through a Python/SimPy discrete-event simulation.

The purpose of this chapter is not to present a deployable software system, but to specify, at a conceptual and architectural level, a hybrid scheduling framework that combines three complementary scheduling policies: FCFS, priority-based scheduling, and time-slot allocation. The framework is designed to operate within the practical constraints of the Sri Lankan public healthcare context, in particular the limited availability of granular operational data and the need for compatibility with the existing Health Information Management System (HHIMS) infrastructure [CITE].

The remainder of this chapter is structured as follows. Section 4.2 sets out the functional and non-functional requirements the framework must satisfy. Section 4.3 presents a conceptual overview of the patient flow through the framework. Section 4.4 details the design of each constituent scheduling policy and, critically, the hybrid decision logic that governs how an arriving patient is routed to the appropriate policy. Section 4.5 describes a lightweight forecasting and demand prediction approach that supports the time-slot allocation component. Section 4.6 presents the logical component architecture of the framework. Section 4.7 summarises the chapter and establishes the basis for the simulation-based evaluation presented in later chapters.

## 4.2 Framework Requirements

The design of the proposed framework is guided by four principal requirements, derived from the problem context established in Chapter 1 and the literature reviewed in Chapter 2.

First, the framework must ensure **fairness across patient types**. While clinical urgency must be permitted to override strict arrival order, the framework must not allow priority mechanisms to be exploited or to systematically disadvantage routine patients beyond what is clinically justified; routine and pre-booked patients must retain a predictable, bounded expectation of service [CITE].

Second, the framework must demonstrably **reduce average patient waiting time relative to a pure FCFS baseline**, without degrading doctor utilisation or overall throughput. This requirement directly motivates the combination of time-slot allocation, which spreads demand across the day, with priority-based scheduling, which reduces clinically harmful delays for urgent cases.

Third, the framework must remain **feasible under the limited data conditions typical of Sri Lankan public hospitals**. Many facilities lack granular electronic records of patient inter-arrival times, service durations, or historical demand patterns [CITE]. Consequently, the framework's forecasting and decision components are deliberately designed using lightweight, low-data-requirement techniques rather than data-intensive machine learning approaches.

Fourth, the framework must be **compatible with existing HHIMS infrastructure**. Rather than proposing a replacement system, the framework is designed as a logical scheduling layer that could, in principle, consume data already captured by HHIMS (such as booking records) and could feed recommendations back into existing workflows, thereby minimising implementation friction and staff retraining burden [CITE].

These four requirements — fairness, waiting-time reduction, data feasibility, and infrastructural compatibility — collectively inform every design decision presented in the remainder of this chapter.

## 4.3 Conceptual Framework Overview

The framework conceptualises the patient journey as a sequence of routing and queuing decisions, beginning at arrival and ending at consultation completion. Figure 4.1 presents this conceptual patient flow.

At arrival, a patient is first identified as either holding a pre-booked appointment or arriving as a walk-in. Pre-booked patients are checked in against the Time-Slot Register; those checking in within an acceptable grace period retain their booked-slot priority, while those arriving outside this window are redirected into the triage/classification process alongside walk-in patients. All non-slot-eligible patients undergo triage, which classifies them as Emergency/Urgent (routed to the Priority Queue) or Routine (routed to the FCFS Queue).

Once a doctor becomes available, the Scheduler/Dispatcher component selects the next patient according to the hybrid decision logic detailed in Section 4.4.4, drawing from the Priority Queue, the Time-Slot Queue, and the FCFS Queue as appropriate. The selected patient proceeds to consultation, after which they exit the framework (either discharged or referred onward).

```mermaid
%% Figure 4.1 — Conceptual Patient Flow through the Hybrid Scheduling Framework
flowchart TD
    A([Patient Arrival]) --> B{Arrival Type?}

    B -->|Pre-booked appointment| C[Check-in against\nTime-Slot Register]
    B -->|Walk-in, no booking| D[Triage / Classification]

    C --> C1{Arrived within\ngrace period?}
    C1 -->|Yes, on time| E[Time-Slot Queue]
    C1 -->|No, late arrival| D

    D --> D1{Triage Level\nAssigned}
    D1 -->|Emergency / Urgent| F[Priority Queue]
    D1 -->|Routine| G[FCFS Queue]

    F --> H{Doctor Available?}
    E --> H
    G --> H

    H -->|No| I[Wait — position determined\nby Scheduler/Dispatcher]
    I --> H

    H -->|Yes| J[Scheduler/Dispatcher\nselects next patient]
    J --> K{Selection Rule}
    K -->|"1. Priority Queue\n   (always first, preempts)"| L[Doctor Consultation]
    K -->|"2. Time-Slot Queue\n   (if within own slot window)"| L
    K -->|"3. FCFS Queue\n   (fills remaining gaps)"| L

    L --> M([Patient Exit /\nDischarge or Referral])

    style A fill:#2E7D32,color:#fff
    style M fill:#2E7D32,color:#fff
    style F fill:#C62828,color:#fff
    style E fill:#1565C0,color:#fff
    style G fill:#EF6C00,color:#fff
    style J fill:#6A1B9A,color:#fff
```

*Figure 4.1: Conceptual patient flow through the hybrid scheduling framework. Diagram source: `diagram1_patient_flow.mmd`.*

## 4.4 Scheduling Policy Design

This section describes the design of each of the three constituent scheduling policies before presenting, in Section 4.4.4, the hybrid decision logic that unifies them into a single framework.

### 4.4.1 First-Come-First-Served (FCFS) Component

The FCFS component retains the conventional queuing behaviour observed in current manual practice [CITE] and serves as both the baseline against which the framework is evaluated (Chapter 5/6) and the default policy for routine, non-urgent, non-booked patients. Patients within the FCFS queue are ordered strictly by arrival timestamp. The FCFS Queue Manager (Section 4.6) is responsible for maintaining this ordering and for accepting patients demoted from the Time-Slot component due to late arrival (Section 4.4.4).

### 4.4.2 Priority-Based Scheduling Component

The priority-based component governs the scheduling of patients classified as clinically urgent. This research adopts a **three-level triage classification** — Emergency, Urgent, and Routine — assigned by a triage officer or nurse at arrival using a simple, checklist-based assessment consistent with informal triage practices already observed in Sri Lankan outpatient departments [CITE]. This lightweight scheme was selected in preference to a fully validated multi-level scale (e.g. the Emergency Severity Index) because it is feasible to apply consistently with the limited staff time and data infrastructure available in the target setting, while still enabling meaningful differentiation of urgency for scheduling purposes. Patients classified as Emergency or Urgent are placed in the Priority Queue; Routine patients are not placed in the Priority Queue and instead follow the FCFS or Time-Slot pathway as applicable.

### 4.4.3 Time-Slot Allocation Component

The time-slot allocation component distributes pre-booked appointments across discrete time windows spanning the operating day, with the objective of smoothing demand and reducing the peak congestion that arises when all patients arrive as unscheduled walk-ins [CITE]. Slot capacity per window is informed by the forecasting approach described in Section 4.5. Each booked patient is associated with a specific slot window; a grace period (configurable, nominally fifteen minutes) is permitted around the booked time to accommodate minor delays without penalising the patient. Patients checking in within this window retain slot-based priority ahead of the general FCFS queue; those arriving outside it are handled as described in Section 4.4.4.

### 4.4.4 Hybrid Decision Logic

The hybrid decision logic constitutes the principal novel contribution of the framework: it determines, for each arriving patient, which of the three scheduling sub-policies applies, and governs how competing patients are ordered when a doctor becomes available. The logic is presented below as pseudocode, structured around two core functions — patient classification/enqueuing, and dispatch selection — together with the supporting rules for check-in, late arrival, priority preemption, and tie-breaking.

#### (a) Patient classification and queue assignment

```
FUNCTION AssignPatient(patient):
    IF patient.hasBooking THEN
        onTime <- CheckIn(patient)               // see rule (b)
        IF onTime THEN
            patient.queueType     <- TIME_SLOT
            patient.priorityScore <- SLOT_PRIORITY
            patient.timestamp     <- CurrentTime()
            TimeSlotQueue.Enqueue(patient)
            RETURN
        ELSE
            patient.bookingForfeited <- TRUE
            // falls through to triage-based classification below
        END IF
    END IF

    triageLevel <- Triage(patient)                // Emergency | Urgent | Routine

    IF triageLevel IN {EMERGENCY, URGENT} THEN
        patient.queueType     <- PRIORITY
        patient.priorityScore <- MapLevelToScore(triageLevel)
        patient.timestamp     <- CurrentTime()
        PriorityQueue.Insert(patient)
    ELSE
        patient.queueType     <- FCFS
        patient.priorityScore <- FCFS_BASE_SCORE
        patient.timestamp     <- CurrentTime()
        FCFSQueue.EnqueueAtBack(patient)
    END IF
END FUNCTION
```

Every arriving patient is passed through `AssignPatient`, which first checks whether the patient holds a valid booking. If so, and if they check in within the permitted grace period, they are placed directly into the Time-Slot Queue with a fixed slot-priority score. If no booking exists, or an existing booking has been forfeited due to late arrival, the patient is triaged and routed to either the Priority Queue or the FCFS Queue according to their assessed urgency.

#### (b) Time-slot check-in and late-arrival rule

```
FUNCTION CheckIn(patient):
    delta <- CurrentTime() - patient.bookedSlotTime

    IF delta <= GRACE_PERIOD THEN            // e.g. 15 minutes
        RETURN TRUE                          // slot honoured
    ELSE
        RETURN FALSE                         // slot forfeited, demote to FCFS
    END IF
END FUNCTION
```

A booked patient who checks in within the grace period retains their slot priority in full. A patient who arrives after the grace period has elapsed forfeits their slot; per `AssignPatient` above, they are re-classified through triage and, if not clinically urgent, appended to the **back** of the current FCFS queue rather than being given any residual priority. This design choice reflects the framework requirement (Section 4.2) that fairness to patients who arrived on time — whether booked or FCFS — must not be undermined by lateness on the part of others.

Note that `delta` above is a *signed* difference (`CurrentTime() − bookedSlotTime`), not an absolute one: a patient who checks in *before* their booked time always satisfies `delta ≤ GRACE_PERIOD`, regardless of how early they are, and therefore never forfeits their slot. Only lateness is penalised. This is deliberate — a patient arriving early should never be worse off than one arriving exactly on time — and is worth stating explicitly here because an absolute-value implementation of this same rule is an easy, non-obvious mistake to make (it would forfeit early arrivals too), one which the reference implementation itself made and later corrected (Chapter 5).

#### (c) Priority preemption during a fully-booked time-slot window

```
FUNCTION HandleArrival_DuringFullSlotWindow(patient, currentSlotOccupant):
    IF patient.triageLevel IN {EMERGENCY, URGENT} THEN
        PriorityQueue.Insert(patient)                 // immediate preemption

        IF currentSlotOccupant.consultationStarted = FALSE THEN
            TimeSlotQueue.RequeueAtFront(currentSlotOccupant)
            // displaced slot patient keeps priority over FCFS,
            // but yields to the Priority Queue
        END IF
    END IF
END FUNCTION
```

When an Emergency or Urgent patient arrives during a time-slot window that is already fully booked, the framework does not force the patient to wait for the next available gap. Instead, the priority patient preempts the slot immediately: they are inserted into the Priority Queue, which — per the dispatch rule in (d) — is always served ahead of the Time-Slot and FCFS queues. If the displaced time-slot patient's consultation has not yet begun, that patient is returned to the front of the Time-Slot Queue, preserving their booked-slot standing relative to FCFS patients while conceding precedence only to genuine clinical emergencies.

#### (d) Dispatcher selection rule

```
FUNCTION Dispatcher_SelectNext(doctor):
    IF PriorityQueue.NotEmpty() THEN
        RETURN PriorityQueue.PopHighest(tieBreak = EarliestTimestamp)

    ELSE IF TimeSlotQueue.HasPatientInCurrentWindow() THEN
        RETURN TimeSlotQueue.PopEarliestInWindow()

    ELSE IF FCFSQueue.NotEmpty() THEN
        RETURN FCFSQueue.PopEarliest()

    ELSE IF TimeSlotQueue.NotEmpty() THEN
        RETURN TimeSlotQueue.PopEarliestSlot()   // early-arriving slot patients

    ELSE
        doctor.SetIdle()
    END IF
END FUNCTION
```

Whenever a doctor becomes free, the Scheduler/Dispatcher applies a fixed order of precedence: the Priority Queue is always consulted first; if empty, patients whose booked slot window matches the current time are served next; if none exist, the FCFS queue is served; and only if all three are empty does the dispatcher consider slot patients who have arrived early. This ordering operationalises the framework's core trade-off — clinical urgency outranks scheduling structure, and scheduling structure outranks unstructured arrival order.

#### (e) Tie-breaking rule

```
FUNCTION CompareForTie(p1, p2):
    IF p1.priorityScore = p2.priorityScore THEN
        RETURN EarlierTimestamp(p1, p2)     // earlier arrival/registration wins
    ELSE
        RETURN HigherPriorityScore(p1, p2)
    END IF
END FUNCTION
```

Where two patients share an identical priority score — for example, two patients both classified as Urgent, or two FCFS patients queued at the same nominal time — the tie is resolved using arrival/registration timestamp, with the earlier-arriving patient served first. This rule was selected for its simplicity, transparency to patients and staff, and direct compatibility with the event-ordering mechanisms used in the discrete-event simulation described in Chapter 5.

## 4.5 Forecasting and Demand Prediction Approach

To support the Time-Slot Manager in allocating an appropriate number of appointment slots to each period of the operating day, the framework incorporates a lightweight forecasting component rather than a data-intensive predictive model. This design choice follows directly from the feasibility requirement established in Section 4.2: Sri Lankan public hospitals typically lack the granular, continuously logged arrival data that more sophisticated forecasting techniques (e.g. ARIMA or machine-learning-based demand models) require [CITE].

The framework therefore adopts an **hourly moving-average arrival-rate estimate**, informed by a Poisson-process assumption for patient arrivals within each hour of the operating day — a standard and well-justified simplification in healthcare queuing research for outpatient settings with independent patient arrivals [CITE]. For each hour-of-day bucket, the mean arrival count is computed as a simple moving average over the most recent *n* comparable operating days (e.g. the preceding four to six weeks of the same weekday), yielding an estimated arrival rate, λ, for that hour. Where historical data is unavailable or sparse, the framework permits this estimate to be seeded manually from clinic staff's operational experience, and refined iteratively as data accumulates.

The resulting predicted arrival rate feeds directly into the Time-Slot Manager (Section 4.6): the number of bookable slots per time window is set as a function of the predicted λ for that window, average consultation duration, and available doctors, subject to a configurable buffer accommodating the priority-preemption behaviour described in Section 4.4.4. The forecasting component thus does not schedule individual patients directly, but calibrates the *capacity* of the time-slot structure that the hybrid decision logic operates over — positioning forecasting as a capacity-planning input rather than a per-patient prediction task, consistent with the low-data feasibility constraint governing the framework.

## 4.6 Framework Architecture Diagram

Figure 4.2 presents the logical component architecture of the framework, showing the principal components identified across Sections 4.4 and 4.5 and the data/control flow between them.

```mermaid
%% Figure 4.2 — Logical Component Architecture of the Hybrid Scheduling Framework
flowchart LR
    subgraph Input["Data Sources"]
        HHIMS[(HHIMS Patient\n& Booking Records)]
        HIST[(Historical Arrival\nData)]
    end

    PAH[Patient Arrival\nHandler]
    TC[Triage /\nClassifier]
    PQM[Priority Queue\nManager]
    FQM[FCFS Queue\nManager]
    TSM[Time-Slot\nManager]
    FDP[Forecasting &\nDemand Prediction\nModule]
    SD{{Scheduler /\nDispatcher}}
    DOC[[Doctor Resource]]

    HHIMS -->|booking records| TSM
    HIST -->|arrival logs| FDP
    FDP -->|predicted arrival rate\nper hour/day| TSM

    PAH -->|new arrival event| TC
    TC -->|urgent/emergency| PQM
    TC -->|routine, walk-in| FQM
    TC -->|pre-booked, verified| TSM

    PQM -->|priority patient ready| SD
    FQM -->|next FCFS patient ready| SD
    TSM -->|slot patient ready| SD

    SD -->|assigns next patient| DOC
    DOC -->|consultation complete\nfeedback| SD
    SD -.->|queue state update| PQM
    SD -.->|queue state update| FQM
    SD -.->|slot state update| TSM

    style SD fill:#6A1B9A,color:#fff
    style DOC fill:#2E7D32,color:#fff
    style TC fill:#00838F,color:#fff
    style PQM fill:#C62828,color:#fff
    style FQM fill:#EF6C00,color:#fff
    style TSM fill:#1565C0,color:#fff
    style FDP fill:#4527A0,color:#fff
```

*Figure 4.2: Logical component architecture of the hybrid scheduling framework. Diagram source: `diagram2_architecture.mmd`.*

The **Patient Arrival Handler** captures each arrival event and forwards it to the **Triage/Classifier**, which implements the classification logic of Section 4.4.4(a) and routes patients to the appropriate queue manager. The **Priority Queue Manager**, **FCFS Queue Manager**, and **Time-Slot Manager** each maintain their respective queue state and expose the next-eligible patient to the **Scheduler/Dispatcher**, which implements the selection rule of Section 4.4.4(d) and assigns patients to the **Doctor Resource**. The **Forecasting and Demand Prediction Module** operates upstream of the Time-Slot Manager, consuming historical arrival data to produce the predicted arrival rates described in Section 4.5, which in turn calibrate slot capacity. The **HHIMS** system is represented as an external data source feeding booking records into the Time-Slot Manager, reflecting the compatibility requirement of Section 4.2 rather than any proposed modification to HHIMS itself.

## 4.7 Simulation Model and Data Requirements

Sections 4.1–4.6 specified the framework's logic independent of any particular data source. This section makes that logic concrete as a simulation model: what the model takes as input, how those inputs are categorised, where they can legitimately come from, and how the hybrid framework is compared against the baseline under identical conditions. This section is deliberately positioned between the architecture (4.6) and the chapter summary (4.8) because it is the bridge the reader needs before Chapter 5's implementation: everything named here is realised concretely by the simulation package described in Chapter 5 and its accompanying `README.md`.

### 4.7.1 Simulation Model Overview

Table 4.1 summarises the simulation model as three columns — the data it consumes, the scheduling logic it applies, and the metrics it produces — mirroring the Inputs/Scheduling Policies/Outputs structure used throughout this chapter.

**Table 4.1: Simulation model overview**

| Inputs | Scheduling policies | Outputs |
|---|---|---|
| Patient arrival rate | FCFS scheduling (4.4.1) | Average waiting time |
| Booking / appointment information | Priority / triage scheduling (4.4.2) | Median waiting time |
| Check-in time | Time-slot scheduling (4.4.3) | Waiting time by triage level |
| Triage level | Hybrid dispatcher (4.4.4d) | Queue length / congestion |
| Consultation / service time | Emergency preemption (4.4.4c) | Doctor / resource utilisation |
| Number of available doctors | 15-minute booking grace period (4.4.4b) | Patient throughput |
| Clinic operating duration | Demand forecasting (4.5) | Time-slot performance (booking honour rate) |
| Booking grace period | | 95% confidence interval (across replications) |
| Time-slot capacity | | |

At the highest level, the model is executed as:

```
Input Data  →  Python/SimPy Simulation  →  Hybrid vs FCFS Baseline  →  Performance Evaluation
```

Each stage of this pipeline is addressed in turn below: the input categories (4.7.2), the data provenance rules that govern how those inputs may be sourced and reported (4.7.3), and the requirement that both scenarios in the "Hybrid vs FCFS Baseline" stage receive an identical input stream (4.7.4).

### 4.7.2 Input Data Categories

The model's inputs fall into three groups: hospital parameters, patient/arrival parameters, and scheduling parameters. Table 4.2 lists the hospital-level parameters together with the kind of source each would require in a full deployment.

**Table 4.2: Hospital-level parameters**

| Parameter | Meaning | Data required |
|---|---|---|
| Number of doctors | Doctors available for OPD consultation | Hospital staffing information |
| Clinic duration | Simulated operating period | Hospital operating-hours information |
| Doctor availability | When each doctor is available | Hospital rostering information |
| Consultation time | Time required per patient | Hospital records or direct observation |
| Working hours | OPD opening/closing time | Hospital operating-hours information |

The framework specifies an 8-hour (480-minute) clinic period by default and, consistent with the "soft close" rule described in Section 4.4.4, permits the system to continue serving already-queued patients after new admissions stop at the end of that period, rather than truncating them at closing time.

Beyond the hospital-level parameters, three further input categories complete the model:

- **Patient arrival data** — the number of patients arriving per period (e.g. hourly), from which an inter-arrival distribution is derived. Where hospital-recorded arrival counts are unavailable, this must be stated as a synthetically generated or calibrated parameter, never presented as observed hospital data [CITE].
- **Booking data** — booking status (booked/walk-in), appointment time, check-in time, and the outcome of the grace-period check (4.4.4b). For example, a 10:00 appointment checked in at 10:10 falls within the 15-minute grace period and the booking is retained; the same appointment checked in at 10:25 falls outside it, the booking is forfeited, and the patient is re-triaged and moved to the back of the FCFS queue.
- **Triage data** — each patient's assessed urgency (Emergency / Urgent / Routine, Section 4.4.2). The framework treats this as an input already determined by clinical triage practice; it does not attempt to simulate diagnosis.
- **Consultation/service-time data** — how long each consultation takes, needed to parameterise the service-time distribution used across all queue types.

### 4.7.3 The Complete Input Dataset

Operationalised as a simulation input, each patient record requires the fields in Table 4.3.

**Table 4.3: Per-patient input fields**

| Field | Description |
|---|---|
| `Patient_ID` | Unique patient identifier |
| `Arrival_Time` | Time the patient physically checked in |
| `Has_Booking` | Booked or walk-in |
| `Appointment_Time` | Allocated time-slot, if booked |
| `Check_In_Time` | Actual check-in time against the booking |
| `Triage_Level` | Emergency / Urgent / Routine |
| `Service_Time` | Consultation duration |

For illustration only (not real hospital observations):

```
P001,08:05,No,,08:05,Routine,12
P002,08:12,Yes,08:30,08:25,Routine,10
P003,08:18,No,,08:18,Urgent,15
P004,08:24,Yes,08:30,08:29,Routine,11
P005,08:31,No,,08:31,Emergency,8
```

The simulation package described in Chapter 5 implements this structure in two equivalent, interchangeable forms. The first is an Excel workbook (`data_input/Patient_Log_Template.xlsx`), with `Service_Time` derived from two recorded timestamps (`consultation_start`, `consultation_end`) rather than a single reported duration, and an additional `doctor_id` field retained for traceability. The second is a plain-CSV file (`data_input/patient_input_template.csv`) matching Table 4.3 almost exactly, differing only in that times are recorded as minutes elapsed since clinic opening rather than clock times (e.g. `0` = 08:00, `30` = 08:30), and `Service_Time` is supplied directly as a single duration rather than derived. Both forms feed the same underlying simulation engine and produce identical results for equivalent data; the choice between them is one of convenience (spreadsheet software versus a plain, git-diffable text file), not capability. In both forms, `Arrival_Time` and `Check_In_Time` are treated as the same event for a walk-in patient (an OPD patient is assumed to check in immediately on arrival), a deliberate simplification appropriate to the target setting rather than an oversight, and one that could be relaxed in future work if a facility's registration workflow separates the two.

### 4.7.4 Hospital-Level Configuration Parameters

Separately from per-patient records, the model requires a small set of hospital-level configuration parameters, kept independent of the patient dataset for clarity:

```
Clinic duration            = 480 minutes
Booking grace period       = 15 minutes
Number of doctors          = [actual, or explicitly stated assumption]
Time-slot duration         = [defined value]
Arrival rate                = [estimated / calibrated value]
Service-time distribution  = [estimated / calibrated]
Triage distribution        = [estimated / calibrated]
Booking proportion          = [estimated / calibrated]
```

In the accompanying implementation this configuration is realised directly as `simulation/config.py` (illustrative defaults for development and testing) and can be recalibrated from aggregate, non-patient-identifying hospital statistics via `data_input/Calibration_Data_Template.xlsx` and `run_from_excel.py --calibrate`, which derives each of the parameters above from recorded hourly arrival counts, triage counts, a sample of consultation durations, booking counts, and staffing records (Chapter 5).

The demand-forecasting component (Section 4.5) sits upstream of the time-slot parameters specifically:

```
Historical arrival data → Moving-average forecast → Expected demand → Time-slot capacity → Time-Slot Queue
```

Forecasting therefore determines how many appointments may be allocated to each time window; it plays no part in deciding which already-arrived patient is seen next, a decision that remains entirely the Dispatcher's (4.4.4d).

### 4.7.5 Data Provenance

Because the feasibility requirement (Section 4.2) is central to this framework's design, the following hierarchy governs how its parameters may be sourced and how that sourcing must be reported:

1. **Best**: anonymised, aggregate operational data from a Sri Lankan government hospital — hourly patient arrivals, appointment counts, check-in times, consultation durations, doctor availability, and triage-category distribution, with no patient-identifying information collected [CITE].
2. **If hospital data are unavailable**: parameters informed by hospital staff or clinical expert input (e.g. an approximate statement such as "this clinic typically sees approximately *X* patients on a normal day") combined with published literature and explicitly documented assumptions [CITE].
3. **If neither is available**: synthetic parameters, provided the dissertation states plainly that this is the case. The recommended form of this disclosure is:

   > "Due to the unavailability of patient-level operational data, synthetic input data were generated based on defined assumptions and used consistently across the experimental scenarios."

Under no circumstances should synthetically generated or illustrative values (including the defaults in `simulation/config.py` and the example rows in Section 4.7.3) be presented as though they were measurements taken from a real hospital. Every illustrative figure elsewhere in this chapter and in Chapter 5/6 is subject to this same disclosure requirement.

### 4.7.6 Hybrid vs Baseline Comparison Design

The evaluation in Chapter 5/6 depends on the hybrid framework and the FCFS baseline being compared under identical conditions, not merely similar ones. Figure 4.3 illustrates this requirement.

```mermaid
flowchart TD
    A[Same patient scenario:\narrivals, bookings, triage, service times] --> B[FCFS Baseline]
    A --> C[Hybrid Model]
    B --> B1[FCFS Queue only]
    C --> C1[Priority Queue]
    C --> C2[Time-Slot Queue]
    C --> C3[FCFS Queue]
    C --> C4[Dispatcher + Preemption]
    B1 --> D[Compare results]
    C1 --> D
    C2 --> D
    C3 --> D
    C4 --> D
```

*Figure 4.3: Both scenarios must receive the same patient scenario before their results can be meaningfully compared.*

Both models must receive the same patients, arriving at the same times, with the same triage assessments and consultation durations; only the scheduling policy applied to them should differ. The implementation achieves this using common random numbers (independently seeded arrival, service, triage, booking, and lateness streams replayed identically into both models for a given replication index — Chapter 5), so that any difference observed between the hybrid framework and the baseline can be attributed to the scheduling policy rather than to incidental differences in who happened to arrive when.

## 4.8 Summary

This chapter has presented the design of a conceptual hybrid scheduling framework combining FCFS, priority-based, and time-slot allocation policies, motivated by the requirements of fairness, waiting-time reduction, data feasibility, and HHIMS compatibility. The framework's novel contribution lies in its hybrid decision logic (Section 4.4.4), which specifies how arriving patients are classified and routed, how time-slot check-in and late arrivals are handled, how clinically urgent patients preempt fully-booked slot windows, and how ties between equally-prioritised patients are resolved. A lightweight, low-data forecasting approach (Section 4.5) supports the capacity planning of the time-slot component, and the overall logical architecture (Section 4.6) demonstrates how these components interact without presupposing a specific software implementation. Section 4.7 made the model's data requirements explicit — what must be supplied, in what categories, from what sources, and under what disclosure obligations — and specified the common-random-number design that makes the hybrid-versus-baseline comparison valid. The following chapter (Chapter 5) operationalises this design as a Python/SimPy discrete-event simulation, enabling the framework's performance to be evaluated against the metrics defined in Chapter 3.
