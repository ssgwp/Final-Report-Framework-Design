"""
Patient data model (Figure 4.2: Patient Arrival Handler input).

Implements the patient record referenced throughout Section 4.4.4. Two time
fields are kept deliberately distinct:

- ``arrival_time`` is the immutable true clock-in time and is what the
  waiting-time metric (Chapter 3) is measured against.
- ``ordering_timestamp`` corresponds to the pseudocode's ``CurrentTime()``
  captured at classification (``AssignPatient``, 4.4.4a) and is reset when a
  patient is re-classified (e.g. a forfeited booking). It is used only for
  queue tie-breaking (4.4.4e), never for the waiting-time metric -- otherwise
  a demoted patient's true wait would be invisible in reported results.
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

import simpy


class TriageLevel(Enum):
    EMERGENCY = "EMERGENCY"
    URGENT = "URGENT"
    ROUTINE = "ROUTINE"


class QueueType(Enum):
    PRIORITY = "PRIORITY"
    TIME_SLOT = "TIME_SLOT"
    FCFS = "FCFS"


@dataclass
class Patient:
    patient_id: int
    arrival_time: float                       # immutable, for the waiting-time metric
    has_booking: bool = False
    booked_slot_time: Optional[float] = None
    booked_window_id: Optional[int] = None
    booking_forfeited: bool = False

    triage_level: Optional[TriageLevel] = None
    queue_type: Optional[QueueType] = None
    priority_score: float = 0.0
    ordering_timestamp: float = 0.0            # per 4.4.4(a) CurrentTime(), for tie-breaking

    consultation_started: bool = False
    assigned_time: Optional[float] = None
    service_start: Optional[float] = None
    service_end: Optional[float] = None
    doctor_id: Optional[int] = None
    requeued_after_preemption: bool = False

    # Set only when the patient originates from a real recorded Patient_Log
    # workbook (simulation/data_loader.py) rather than synthetic generation.
    # When present, these bypass the corresponding random draw so a trace
    # replay uses what was actually recorded (triage assessment, consultation
    # duration) while still letting the Dispatcher decide service order.
    preset_triage_level: Optional[TriageLevel] = None
    recorded_service_minutes: Optional[float] = None
    source_row_label: Optional[str] = None     # e.g. original patient_id from the sheet, for traceability

    assigned_event: "simpy.events.Event" = field(default=None, repr=False)
    process_handle: "simpy.events.Process" = field(default=None, repr=False)

    def wait_time(self) -> float:
        """Waiting time metric: assignment time minus true arrival time."""
        if self.assigned_time is None:
            raise ValueError(f"Patient {self.patient_id} has not been assigned yet")
        return self.assigned_time - self.arrival_time
