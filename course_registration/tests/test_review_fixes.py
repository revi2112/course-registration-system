from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db.models import ProtectedError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from course_registration.models import Enrollment
from course_registration.services.enrollment_service import (
    drop_enrollment,
    enroll_student,
    join_waitlist,
    pop_promotion_notices,
)
from course_registration.services.transcript import transcript_summary
from course_registration.tests.factories import complete, make_course, make_offering, make_semester, make_student


class OfferingAdminSyncOrderTest(TestCase):
    def test_capacity_and_meeting_change_in_one_save_uses_new_meetings(self):
        semester = make_semester()
        offering = make_offering(make_course("CS101"), semester, capacity=1)
        alice, bob = make_student("alice"), make_student("bob")
        enroll_student(alice, offering)
        join_waitlist(bob, offering)
        enroll_student(bob, make_offering(make_course("CS102"), semester, meetings=[("TUE", "09:00", "10:00")]))
        meeting = offering.meetings.get()
        self.client.force_login(get_user_model().objects.create_superuser("root", password="x"))

        response = self.client.post(
            reverse("admin:course_registration_courseoffering_change", args=[offering.id]),
            {
                "course": offering.course_id, "semester": semester.id, "instructor": "", "classroom": "",
                "max_capacity": 2, "status": "OPEN",
                "meetings-TOTAL_FORMS": 1, "meetings-INITIAL_FORMS": 1,
                "meetings-MIN_NUM_FORMS": 0, "meetings-MAX_NUM_FORMS": 1000,
                "meetings-0-id": meeting.id, "meetings-0-course_offering": offering.id,
                "meetings-0-day_of_week": "TUE", "meetings-0-start_time": "09:00", "meetings-0-end_time": "10:00",
            },
        )

        self.assertEqual(response.status_code, 302, getattr(response, "context", None) and response.context.get("errors"))
        self.assertEqual(Enrollment.objects.get(student=bob, course_offering=offering).status, "WAITLISTED")


class StudentDeletionTest(TestCase):
    def test_deleting_student_frees_seat_and_promotes(self):
        offering = make_offering(make_course("CS101"), make_semester(), capacity=1)
        alice, bob = make_student("alice"), make_student("bob")
        enroll_student(alice, offering)
        join_waitlist(bob, offering)

        alice.user.delete()

        offering.refresh_from_db()
        self.assertEqual(offering.enrolled_count, 1)
        self.assertEqual(Enrollment.objects.get(student=bob).status, "ENROLLED")

    def test_student_with_transcript_cannot_be_deleted(self):
        student = make_student()
        complete(student, make_course("CS101"))
        with self.assertRaises(ProtectedError):
            student.delete()


class GpaCorrectnessTest(TestCase):
    def setUp(self):
        self.student = make_student()

    def test_plus_minus_extremes_counted(self):
        complete(self.student, make_course("CS101"), grade="A+")
        complete(self.student, make_course("CS102"), grade="D-")
        self.assertEqual(transcript_summary(self.student)["gpa"], Decimal("2.35"))

    def test_retake_counts_latest_attempt_only(self):
        course = make_course("CS101")
        first = complete(self.student, course, grade="C")
        first.completed_on = timezone.localdate().replace(year=timezone.localdate().year - 1)
        first.save()
        complete(self.student, course, grade="A")

        summary = transcript_summary(self.student)

        self.assertEqual(summary["gpa"], Decimal("4.00"))
        self.assertEqual(summary["credits_earned"], 3)

    def test_grade_must_be_a_known_grade(self):
        from django.core.exceptions import ValidationError

        record = complete(self.student, make_course("CS101"))
        record.grade = "B +"
        with self.assertRaises(ValidationError):
            record.full_clean()


class StalePromotionNoticeTest(TestCase):
    def test_no_notice_after_admin_drops_promoted_student(self):
        offering = make_offering(make_course("CS101"), make_semester(), capacity=1)
        alice, bob = make_student("alice"), make_student("bob")
        enroll_student(alice, offering)
        join_waitlist(bob, offering)
        drop_enrollment(alice, offering)  # bob promoted, notice pending
        promoted = Enrollment.objects.get(student=bob)
        promoted.status = "DROPPED"
        promoted.save()

        self.assertEqual(pop_promotion_notices(bob), [])
