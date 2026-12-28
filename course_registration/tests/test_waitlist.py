from django.contrib.messages import get_messages
from django.test import TestCase
from django.urls import reverse

from course_registration.models import Enrollment
from course_registration.services.enrollment_service import (
    EnrollmentError,
    PrerequisiteNotMetError,
    RegistrationClosedError,
    drop_enrollment,
    enroll_student,
    join_waitlist,
    waitlist_position,
)
from course_registration.tests.factories import make_course, make_offering, make_semester, make_student


class WaitlistTest(TestCase):
    def setUp(self):
        self.semester = make_semester()
        self.offering = make_offering(make_course("CS101"), self.semester, capacity=1)
        self.a = make_student("alice")
        self.b = make_student("bob")
        self.c = make_student("carol")
        enroll_student(self.a, self.offering)

    def status_of(self, student):
        return Enrollment.objects.get(student=student, course_offering=self.offering).status

    def count(self):
        self.offering.refresh_from_db()
        return self.offering.enrolled_count

    def test_join_waitlist_when_full(self):
        enrollment = join_waitlist(self.b, self.offering)

        self.assertEqual(enrollment.status, "WAITLISTED")
        self.assertEqual(waitlist_position(enrollment), 1)
        self.assertEqual(self.count(), 1)

    def test_cannot_waitlist_when_seats_available(self):
        roomy = make_offering(make_course("CS102"), self.semester, capacity=5)
        with self.assertRaisesMessage(EnrollmentError, "Seats are available; enroll directly."):
            join_waitlist(self.b, roomy)

    def test_waitlist_checks_prereqs(self):
        advanced = make_offering(make_course("CS201", prereqs=[make_course("CS100")]), self.semester, capacity=0)
        with self.assertRaises(PrerequisiteNotMetError):
            join_waitlist(self.b, advanced)

    def test_waitlist_outside_window_rejected(self):
        old = make_offering(make_course("CS102"), make_semester("Old", registration_open=False), capacity=0)
        with self.assertRaises(RegistrationClosedError):
            join_waitlist(self.b, old)

    def test_positions_follow_join_order(self):
        b = join_waitlist(self.b, self.offering)
        c = join_waitlist(self.c, self.offering)

        self.assertEqual((waitlist_position(b), waitlist_position(c)), (1, 2))

    def test_drop_promotes_first_waitlisted(self):
        join_waitlist(self.b, self.offering)
        c = join_waitlist(self.c, self.offering)

        drop_enrollment(self.a, self.offering)

        self.assertEqual(self.status_of(self.b), "ENROLLED")
        c.refresh_from_db()
        self.assertEqual(waitlist_position(c), 1)
        self.assertEqual(self.count(), 1)

    def test_promotion_skips_conflicting_student(self):
        join_waitlist(self.b, self.offering)
        join_waitlist(self.c, self.offering)
        same_slot = make_offering(make_course("CS102"), self.semester, meetings=[("MON", "09:00", "10:00")])
        enroll_student(self.b, same_slot)

        drop_enrollment(self.a, self.offering)

        self.assertEqual(self.status_of(self.c), "ENROLLED")
        b = Enrollment.objects.get(student=self.b, course_offering=self.offering)
        self.assertEqual(b.status, "WAITLISTED")
        self.assertEqual(waitlist_position(b), 1)

    def test_no_eligible_waitlisted_leaves_seat_open(self):
        join_waitlist(self.b, self.offering)
        enroll_student(self.b, make_offering(make_course("CS102"), self.semester))

        drop_enrollment(self.a, self.offering)

        self.assertEqual(self.status_of(self.b), "WAITLISTED")
        self.assertEqual(self.count(), 0)

    def test_leave_waitlist(self):
        join_waitlist(self.b, self.offering)
        c = join_waitlist(self.c, self.offering)

        drop_enrollment(self.b, self.offering)

        self.assertEqual(self.status_of(self.b), "DROPPED")
        self.assertEqual(self.count(), 1)
        self.assertEqual(waitlist_position(c), 1)

    def test_rejoin_waitlist_after_drop(self):
        join_waitlist(self.b, self.offering)
        join_waitlist(self.c, self.offering)
        drop_enrollment(self.b, self.offering)

        b = join_waitlist(self.b, self.offering)

        self.assertEqual(b.status, "WAITLISTED")
        self.assertEqual(waitlist_position(b), 2)

    def test_waitlist_position_none_when_enrolled(self):
        enrollment = Enrollment.objects.get(student=self.a, course_offering=self.offering)
        self.assertIsNone(waitlist_position(enrollment))

    def test_join_waitlist_view_message(self):
        self.client.force_login(self.b.user)

        response = self.client.post(reverse("join_waitlist", args=[self.offering.id]))

        self.assertEqual(response.status_code, 302)
        messages = [str(m) for m in get_messages(response.wsgi_request)]
        self.assertIn("Added to waitlist (position 1).", messages)


class ReviewFixesTest(TestCase):
    def setUp(self):
        self.semester = make_semester()
        self.offering = make_offering(make_course("CS101"), self.semester, capacity=1)
        self.a = make_student("alice")
        self.b = make_student("bob")
        enroll_student(self.a, self.offering)

    def test_waitlisted_student_can_enroll_when_seat_open(self):
        join_waitlist(self.b, self.offering)
        clash = make_offering(make_course("CS102"), self.semester)
        enroll_student(self.b, clash)
        drop_enrollment(self.a, self.offering)  # B skipped: conflict, seat stays open
        drop_enrollment(self.b, clash)

        enrollment = enroll_student(self.b, self.offering)

        self.assertEqual(enrollment.status, "ENROLLED")
        self.assertIsNone(enrollment.waitlisted_at)
        self.offering.refresh_from_db()
        self.assertEqual(self.offering.enrolled_count, 1)

    def test_registration_page_offers_enroll_to_waitlisted_when_seat_open(self):
        join_waitlist(self.b, self.offering)
        self.offering.max_capacity = 2
        self.offering.save()
        self.client.force_login(self.b.user)

        response = self.client.get(reverse("student_registration", args=[self.semester.id]))

        self.assertContains(response, reverse("enroll_in_course", args=[self.offering.id]))

    def test_no_promotion_into_closed_offering(self):
        join_waitlist(self.b, self.offering)
        self.offering.status = "CANCELLED"
        self.offering.save()

        drop_enrollment(self.a, self.offering)

        self.assertEqual(Enrollment.objects.get(student=self.b).status, "WAITLISTED")
        self.offering.refresh_from_db()
        self.assertEqual(self.offering.enrolled_count, 0)
