"""
Enrollment business rules.

Every rejection raises an EnrollmentError subclass whose message is shown to the user.
"""

from django.db import transaction
from django.db.models import F, Sum
from django.utils import timezone

from course_registration.models import CompletedCourse, CourseOffering, CoursePrerequisite, Enrollment, StudentProfile

FAILING_GRADES = frozenset({"F", "W", "I", "NP"})


class EnrollmentError(Exception):
    pass


class AlreadyEnrolledError(EnrollmentError):
    pass


class PrerequisiteNotMetError(EnrollmentError):
    pass


class ScheduleConflictError(EnrollmentError):
    pass


class CapacityFullError(EnrollmentError):
    pass


class OfferingClosedError(EnrollmentError):
    pass


class RegistrationClosedError(EnrollmentError):
    pass


class CreditLimitError(EnrollmentError):
    pass


def check_registration_open(semester, today=None):
    today = today or timezone.localdate()
    if not (semester.registration_open_date <= today <= semester.registration_close_date):
        raise RegistrationClosedError("Registration is not open for this semester.")


def check_already_enrolled(student, course_offering, blocking_statuses=("ENROLLED", "WAITLISTED")):
    existing = Enrollment.objects.filter(
        student=student,
        course_offering=course_offering,
        status__in=blocking_statuses,
    ).exists()
    if existing:
        raise AlreadyEnrolledError("Student is already enrolled or waitlisted for this course offering.")


def check_offering_open(course_offering):
    if course_offering.status != "OPEN":
        raise OfferingClosedError("This course offering is not open for enrollment.")


def check_capacity(course_offering):
    if course_offering.enrolled_count >= course_offering.max_capacity:
        raise CapacityFullError("This course offering is already full.")


def passed_course_ids(student):
    """Ids of courses the student completed with a passing grade."""
    return {
        course_id
        for course_id, grade in CompletedCourse.objects.filter(student=student).values_list("course_id", "grade")
        if grade.strip().upper() not in FAILING_GRADES
    }


def missing_prerequisites(student, course, passed_ids=None):
    """Course codes of prerequisites the student has not passed, sorted.

    Pass `passed_ids` (and prefetch `prerequisites__prerequisite_course`) to avoid per-course queries.
    """
    if passed_ids is None:
        passed_ids = passed_course_ids(student)
    return sorted(
        link.prerequisite_course.course_code
        for link in course.prerequisites.all()
        if link.prerequisite_course_id not in passed_ids
    )


def check_prerequisites(student, course_offering):
    missing = missing_prerequisites(student, course_offering.course)
    if missing:
        raise PrerequisiteNotMetError(f"Missing prerequisite(s): {', '.join(missing)}")


def enrolled_credits(student, semester):
    """Total credits of the student's ENROLLED courses in the semester."""
    return (
        Enrollment.objects.filter(student=student, status="ENROLLED", course_offering__semester=semester)
        .aggregate(total=Sum("course_offering__course__credits"))["total"]
        or 0
    )


def check_credit_limit(student, course_offering):
    semester = course_offering.semester
    current = enrolled_credits(student, semester)
    credits = course_offering.course.credits
    if current + credits > semester.max_credits:
        raise CreditLimitError(
            f"Enrolling would exceed the {semester.max_credits}-credit limit for {semester.name} "
            f"({current} + {credits} credits)."
        )


def meetings_overlap(meeting1, meeting2):
    return (
        meeting1.day_of_week == meeting2.day_of_week
        and meeting1.start_time < meeting2.end_time
        and meeting2.start_time < meeting1.end_time
    )


def check_schedule_conflict(student, course_offering):
    course_meetings = list(course_offering.meetings.all())
    active_enrollments = (
        Enrollment.objects.filter(
            student=student,
            status="ENROLLED",
            course_offering__semester=course_offering.semester,
        )
        .exclude(course_offering=course_offering)
        .select_related("course_offering__course")
        .prefetch_related("course_offering__meetings")
    )
    for enrollment in active_enrollments:
        existing_offering = enrollment.course_offering
        for meeting in course_meetings:
            for existing_meeting in existing_offering.meetings.all():
                if meetings_overlap(meeting, existing_meeting):
                    raise ScheduleConflictError(f"Schedule conflict with {existing_offering.course.course_code}")


def _take_seat(course_offering):
    """Increment enrolled_count only if a seat is still free; the guard lives in the UPDATE itself."""
    updated = CourseOffering.objects.filter(
        pk=course_offering.pk, enrolled_count__lt=F("max_capacity")
    ).update(enrolled_count=F("enrolled_count") + 1)
    if not updated:
        raise CapacityFullError("This course offering is already full.")


def _lock_offering(course_offering):
    """Re-read the offering under a row lock so checks use current DB values."""
    return (
        CourseOffering.objects.select_for_update()
        .select_related("course", "semester")
        .get(pk=course_offering.pk)
    )


def _lock_student(student):
    """Serialise one student's concurrent requests so per-student limits (credits, clashes) hold."""
    StudentProfile.objects.select_for_update().filter(pk=student.pk).first()


def _activate_enrollment(student, course_offering, status, **extra_fields):
    """Create the enrollment row, or reuse a previously dropped one (unique per student+offering)."""
    enrollment, _ = Enrollment.objects.update_or_create(
        student=student,
        course_offering=course_offering,
        defaults={"status": status, "enrolled_at": timezone.now(), "cancellation_unseen": False, **extra_fields},
    )
    return enrollment


@transaction.atomic
def enroll_student(student, course_offering):
    check_registration_open(course_offering.semester)
    _lock_student(student)
    course_offering = _lock_offering(course_offering)
    # A waitlisted student may take a free seat directly (e.g. after being skipped for a conflict).
    check_already_enrolled(student, course_offering, blocking_statuses=("ENROLLED",))
    check_offering_open(course_offering)
    check_capacity(course_offering)
    check_prerequisites(student, course_offering)
    check_credit_limit(student, course_offering)
    check_schedule_conflict(student, course_offering)

    _take_seat(course_offering)
    return _activate_enrollment(student, course_offering, "ENROLLED", waitlisted_at=None)


def _waitlist(course_offering):
    return Enrollment.objects.filter(course_offering=course_offering, status="WAITLISTED").order_by(
        "waitlisted_at", "id"
    )


def waitlist_positions(enrollments):
    """{enrollment id: 1-based waitlist place} for the WAITLISTED ones among `enrollments`, in one query."""
    waitlisted = [e for e in enrollments if e.status == "WAITLISTED"]
    if not waitlisted:
        return {}
    ranks, counters = {}, {}
    queue = Enrollment.objects.filter(
        course_offering_id__in={e.course_offering_id for e in waitlisted}, status="WAITLISTED"
    ).order_by("course_offering_id", "waitlisted_at", "id")
    for enrollment_id, offering_id in queue.values_list("id", "course_offering_id"):
        counters[offering_id] = counters.get(offering_id, 0) + 1
        ranks[enrollment_id] = counters[offering_id]
    return {e.id: ranks[e.id] for e in waitlisted}


def waitlist_position(enrollment):
    """1-based place in the offering's waitlist, or None if the enrollment is not waitlisted."""
    if enrollment.status != "WAITLISTED":
        return None
    ids = list(_waitlist(enrollment.course_offering_id).values_list("id", flat=True))
    return ids.index(enrollment.id) + 1


@transaction.atomic
def join_waitlist(student, course_offering):
    check_registration_open(course_offering.semester)
    _lock_student(student)
    course_offering = _lock_offering(course_offering)
    check_already_enrolled(student, course_offering)
    check_offering_open(course_offering)
    if course_offering.enrolled_count < course_offering.max_capacity:
        raise EnrollmentError("Seats are available; enroll directly.")
    check_prerequisites(student, course_offering)
    check_credit_limit(student, course_offering)
    check_schedule_conflict(student, course_offering)
    return _activate_enrollment(student, course_offering, "WAITLISTED", waitlisted_at=timezone.now())


def promote_from_waitlist(course_offering):
    """Fill one free seat from the waitlist; call inside a transaction holding the offering lock.

    Students whose schedule now conflicts, or who would go over the credit limit, are skipped and keep their place.
    """
    course_offering.refresh_from_db(fields=["enrolled_count", "status"])
    if course_offering.status != "OPEN" or course_offering.enrolled_count >= course_offering.max_capacity:
        return None
    for candidate in _waitlist(course_offering).select_related("student"):
        try:
            check_schedule_conflict(candidate.student, course_offering)
            check_credit_limit(candidate.student, course_offering)
        except (ScheduleConflictError, CreditLimitError):
            continue
        _take_seat(course_offering)
        candidate.status = "ENROLLED"
        candidate.waitlisted_at = None
        candidate.enrolled_at = timezone.now()
        candidate.promotion_unseen = True
        candidate.save(update_fields=["status", "waitlisted_at", "enrolled_at", "promotion_unseen"])
        return candidate
    return None


@transaction.atomic
def drop_enrollment(student, course_offering):
    """Drop an enrollment or leave the waitlist. A freed seat goes to the next eligible waitlisted student."""
    check_registration_open(course_offering.semester)
    course_offering = _lock_offering(course_offering)
    enrollment = Enrollment.objects.filter(
        student=student,
        course_offering=course_offering,
        status__in=["ENROLLED", "WAITLISTED"],
    ).first()
    if not enrollment:
        raise EnrollmentError("Active enrollment not found.")

    was_enrolled = enrollment.status == "ENROLLED"
    enrollment.status = "DROPPED"
    enrollment.waitlisted_at = None
    enrollment.save(update_fields=["status", "waitlisted_at"])
    if was_enrolled:
        CourseOffering.objects.filter(pk=course_offering.pk, enrolled_count__gt=0).update(
            enrolled_count=F("enrolled_count") - 1
        )
        fill_open_seats(course_offering)
    return enrollment


def pop_promotion_notices(student):
    """Messages for promotions the student hasn't been told about yet; marks them as seen.

    A promotion later undone (e.g. dropped by an admin) is cleared without a message.
    """
    promoted, cancelled = [], []
    for enrollment in _unseen_promotions(student):
        # Conditional update: if two requests read the same row, only one clears it and shows the notice.
        claimed = Enrollment.objects.filter(pk=enrollment.pk, promotion_unseen=True).update(promotion_unseen=False)
        if claimed and enrollment.status == "ENROLLED":
            promoted.append(enrollment.course_offering.course.course_code)
    for enrollment in _unseen_cancellations(student):
        claimed = Enrollment.objects.filter(pk=enrollment.pk, cancellation_unseen=True).update(
            cancellation_unseen=False
        )
        if claimed and enrollment.status == "DROPPED":  # skip if they have since re-enrolled
            offering = enrollment.course_offering
            cancelled.append(f"{offering.course.course_code} ({offering.semester.name})")
    return [f"Good news: you were moved off the waitlist into {code}." for code in sorted(promoted)] + [
        f"{label} was cancelled. You have been removed from it." for label in sorted(cancelled)
    ]


def _unseen_promotions(student):
    return list(
        Enrollment.objects.filter(student=student, promotion_unseen=True).select_related("course_offering__course")
    )


def _unseen_cancellations(student):
    return list(
        Enrollment.objects.filter(student=student, cancellation_unseen=True).select_related(
            "course_offering__course", "course_offering__semester"
        )
    )


@transaction.atomic
def cancel_offering(course_offering):
    """Cancel the offering: drop every enrolled/waitlisted student and flag a one-time notice for each.

    Applies regardless of the registration window. Returns how many students were dropped.
    """
    course_offering = _lock_offering(course_offering)
    CourseOffering.objects.filter(pk=course_offering.pk).update(status="CANCELLED", enrolled_count=0)
    return Enrollment.objects.filter(
        course_offering=course_offering, status__in=["ENROLLED", "WAITLISTED"]
    ).update(status="DROPPED", waitlisted_at=None, promotion_unseen=False, cancellation_unseen=True)


@transaction.atomic
def recount_enrolled(course_offering):
    """Reset enrolled_count from the ENROLLED rows (repairs drift after manual edits)."""
    course_offering = _lock_offering(course_offering)
    count = Enrollment.objects.filter(course_offering=course_offering, status="ENROLLED").count()
    CourseOffering.objects.filter(pk=course_offering.pk).update(enrolled_count=count)
    return count


@transaction.atomic
def fill_open_seats(course_offering):
    """Promote waitlisted students until the offering is full or nobody eligible is left."""
    course_offering = _lock_offering(course_offering)
    promoted = []
    while (enrollment := promote_from_waitlist(course_offering)) is not None:
        promoted.append(enrollment)
    return promoted


def sync_offerings(offering_ids):
    """Recount seats and refill from the waitlist for each offering touched outside the normal flow."""
    for offering in CourseOffering.objects.filter(pk__in=set(offering_ids)):
        recount_enrolled(offering)
        fill_open_seats(offering)
