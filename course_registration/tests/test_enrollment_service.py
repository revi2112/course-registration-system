from django.test import TestCase

from course_registration.models import CourseOffering, Enrollment
from course_registration.services.enrollment_service import (
    AlreadyEnrolledError,
    CapacityFullError,
    OfferingClosedError,
    PrerequisiteNotMetError,
    RegistrationClosedError,
    ScheduleConflictError,
    drop_enrollment,
    enroll_student,
    missing_prerequisites,
)
from course_registration.tests.factories import (
    complete,
    make_course,
    make_offering,
    make_semester,
    make_student,
)


class EnrollStudentTest(TestCase):
    def setUp(self):
        self.student = make_student()
        self.semester = make_semester()
        self.cs101 = make_course("CS101")

    def test_reenroll_after_drop(self):
        offering = make_offering(self.cs101, self.semester)
        enroll_student(self.student, offering)
        drop_enrollment(self.student, offering)

        enrollment = enroll_student(self.student, offering)

        self.assertEqual(enrollment.status, "ENROLLED")
        self.assertEqual(Enrollment.objects.filter(student=self.student).count(), 1)
        offering.refresh_from_db()
        self.assertEqual(offering.enrolled_count, 1)

    def test_capacity_checked_against_db_not_stale_instance(self):
        offering = make_offering(self.cs101, self.semester, capacity=1)
        stale = CourseOffering.objects.get(pk=offering.pk)
        enroll_student(self.student, offering)

        with self.assertRaises(CapacityFullError):
            enroll_student(make_student("student2"), stale)

        offering.refresh_from_db()
        self.assertEqual(offering.enrolled_count, 1)

    def test_enroll_outside_window_rejected(self):
        offering = make_offering(self.cs101, make_semester("Old", registration_open=False))

        with self.assertRaisesMessage(RegistrationClosedError, "Registration is not open for this semester."):
            enroll_student(self.student, offering)

        self.assertFalse(Enrollment.objects.exists())

    def test_drop_outside_window_rejected(self):
        offering = make_offering(self.cs101, make_semester("Old", registration_open=False))
        Enrollment.objects.create(student=self.student, course_offering=offering, status="ENROLLED")

        with self.assertRaises(RegistrationClosedError):
            drop_enrollment(self.student, offering)

        self.assertEqual(Enrollment.objects.get().status, "ENROLLED")

    def test_failing_grade_does_not_satisfy_prereq(self):
        cs201 = make_course("CS201", prereqs=[self.cs101])
        complete(self.student, self.cs101, grade="f")

        with self.assertRaisesMessage(PrerequisiteNotMetError, "Missing prerequisite(s): CS101"):
            enroll_student(self.student, make_offering(cs201, self.semester))

    def test_passing_grade_satisfies_prereq(self):
        cs201 = make_course("CS201", prereqs=[self.cs101])
        complete(self.student, self.cs101, grade="B+")

        enrollment = enroll_student(self.student, make_offering(cs201, self.semester))

        self.assertEqual(enrollment.status, "ENROLLED")

    def test_missing_prerequisites_sorted(self):
        cs102 = make_course("CS102")
        course = make_course("CS300", prereqs=[cs102, self.cs101])

        self.assertEqual(missing_prerequisites(self.student, course), ["CS101", "CS102"])

    def test_schedule_conflict(self):
        enroll_student(self.student, make_offering(self.cs101, self.semester))
        overlapping = make_offering(
            make_course("CS102"), self.semester, meetings=[("MON", "09:30", "10:30")]
        )

        with self.assertRaisesMessage(ScheduleConflictError, "Schedule conflict with CS101"):
            enroll_student(self.student, overlapping)

    def test_back_to_back_is_not_conflict(self):
        enroll_student(self.student, make_offering(self.cs101, self.semester))
        after = make_offering(make_course("CS102"), self.semester, meetings=[("MON", "10:00", "11:00")])

        self.assertEqual(enroll_student(self.student, after).status, "ENROLLED")

    def test_closed_offering_rejected(self):
        with self.assertRaises(OfferingClosedError):
            enroll_student(self.student, make_offering(self.cs101, self.semester, status="CLOSED"))

    def test_already_enrolled_rejected(self):
        offering = make_offering(self.cs101, self.semester)
        enroll_student(self.student, offering)

        with self.assertRaises(AlreadyEnrolledError):
            enroll_student(self.student, offering)

        offering.refresh_from_db()
        self.assertEqual(offering.enrolled_count, 1)

    def test_drop_decrements_count(self):
        offering = make_offering(self.cs101, self.semester)
        enroll_student(self.student, offering)

        enrollment = drop_enrollment(self.student, offering)

        self.assertEqual(enrollment.status, "DROPPED")
        offering.refresh_from_db()
        self.assertEqual(offering.enrolled_count, 0)
