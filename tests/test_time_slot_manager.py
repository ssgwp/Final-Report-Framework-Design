from simulation.patient import Patient
from simulation.time_slot_manager import TimeSlotManager
from simulation import config


def make_booked_patient(patient_id, booked_slot_time, window_id):
    return Patient(patient_id=patient_id, arrival_time=booked_slot_time, has_booking=True,
                   booked_slot_time=booked_slot_time, booked_window_id=window_id)


def test_check_in_within_grace_period_is_honoured():
    tsm = TimeSlotManager()
    p = make_booked_patient(1, booked_slot_time=100.0, window_id=3)
    on_time = tsm.check_in(p, now=100.0 + config.GRACE_PERIOD_MINUTES)
    assert on_time is True
    assert p.booking_forfeited is False


def test_check_in_outside_grace_period_is_forfeited():
    tsm = TimeSlotManager()
    p = make_booked_patient(1, booked_slot_time=100.0, window_id=3)
    on_time = tsm.check_in(p, now=100.0 + config.GRACE_PERIOD_MINUTES + 1.0)
    assert on_time is False
    assert p.booking_forfeited is True


def test_check_in_early_arrival_is_always_honoured():
    """Regression test: only lateness forfeits a booking (Chapter 4 4.4.4b's
    signed delta, CurrentTime() - bookedSlotTime), not earliness by any
    margin. An earlier implementation used abs(now - booked_slot_time),
    which incorrectly also forfeited patients arriving well before their
    slot -- e.g. an 18-minute-early check-in against a 15-minute grace
    period would wrongly forfeit under abs(), but must not."""
    tsm = TimeSlotManager()
    p = make_booked_patient(1, booked_slot_time=100.0, window_id=3)
    on_time = tsm.check_in(p, now=100.0 - config.GRACE_PERIOD_MINUTES - 3.0)  # 18 min early
    assert on_time is True
    assert p.booking_forfeited is False


def test_pop_earliest_in_window_is_fifo():
    tsm = TimeSlotManager()
    wid = TimeSlotManager.window_id_for(50.0)
    p1 = make_booked_patient(1, booked_slot_time=50.0, window_id=wid)
    p2 = make_booked_patient(2, booked_slot_time=55.0, window_id=wid)
    tsm.enqueue(p1)
    tsm.enqueue(p2)

    assert tsm.has_patient_in_current_window(now=50.0) is True
    assert tsm.pop_earliest_in_window(now=50.0) is p1
    assert tsm.pop_earliest_in_window(now=50.0) is p2


def test_pop_earliest_slot_across_windows_by_booked_time():
    tsm = TimeSlotManager()
    later = make_booked_patient(1, booked_slot_time=200.0, window_id=TimeSlotManager.window_id_for(200.0))
    earlier = make_booked_patient(2, booked_slot_time=40.0, window_id=TimeSlotManager.window_id_for(40.0))
    tsm.enqueue(later)
    tsm.enqueue(earlier)

    assert tsm.pop_earliest_slot() is earlier
    assert tsm.pop_earliest_slot() is later


def test_requeue_at_front_takes_precedence_over_existing_entries():
    tsm = TimeSlotManager()
    wid = TimeSlotManager.window_id_for(50.0)
    waiting = make_booked_patient(1, booked_slot_time=50.0, window_id=wid)
    displaced = make_booked_patient(2, booked_slot_time=45.0, window_id=wid)
    tsm.enqueue(waiting)
    tsm.start_service(displaced)

    tsm.requeue_at_front(displaced)

    assert tsm.pop_earliest_in_window(now=50.0) is displaced
    assert tsm.pop_earliest_in_window(now=50.0) is waiting
    assert displaced.requeued_after_preemption is True
    assert displaced.consultation_started is False


def test_window_full_and_interruptible_occupant():
    capacity = {0: 1}
    tsm = TimeSlotManager(capacity=capacity)
    occupant = make_booked_patient(1, booked_slot_time=10.0, window_id=0)
    tsm.start_service(occupant)

    assert tsm.is_window_full(0) is True
    assert tsm.find_interruptible_occupant(0) is occupant

    occupant.consultation_started = True
    assert tsm.find_interruptible_occupant(0) is None

    tsm.end_service(occupant)
    assert tsm.is_window_full(0) is False
