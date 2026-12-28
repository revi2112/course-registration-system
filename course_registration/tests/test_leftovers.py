from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from backend.settings import _csv_env
from course_registration.models import Enrollment
from course_registration.services.enrollment_service import drop_enrollment, enroll_student, join_waitlist
from course_registration.tests.factories import make_course, make_offering, make_semester, make_student


class PromotionNoticeTest(TestCase):
    def setUp(self):
        self.offering = make_offering(make_course("CS101"), make_semester(), capacity=1)
        self.alice, self.bob = make_student("alice"), make_student("bob")
        enroll_student(self.alice, self.offering)
        self.waiting = join_waitlist(self.bob, self.offering)

    def test_promotion_notice_shown_once(self):
        drop_enrollment(self.alice, self.offering)
        self.client.force_login(self.bob.user)
        notice = "Good news: you were moved off the waitlist into CS101."

        self.assertContains(self.client.get(reverse("my_enrollments")), notice)
        self.assertNotContains(self.client.get(reverse("my_enrollments")), notice)

    def test_promotion_resets_enrolled_at(self):
        joined_at = self.waiting.enrolled_at
        drop_enrollment(self.alice, self.offering)
        self.waiting.refresh_from_db()
        self.assertGreater(self.waiting.enrolled_at, joined_at)


class StudentPagesLeftoversTest(TestCase):
    def setUp(self):
        self.student = make_student()
        self.client.force_login(self.student.user)
        self.semester = make_semester()

    def test_drop_hidden_for_closed_semester(self):
        old = make_offering(make_course("CS101"), make_semester("Old", registration_open=False))
        Enrollment.objects.create(student=self.student, course_offering=old, status="ENROLLED")

        response = self.client.get(reverse("my_enrollments"))

        self.assertNotContains(response, reverse("drop_course", args=[old.id]))
        self.assertContains(response, "Registration closed")

    def registration_queries(self):
        with CaptureQueriesContext(connection) as ctx:
            self.client.get(reverse("student_registration", args=[self.semester.id]))
        return len(ctx.captured_queries)

    def add_offerings(self, codes):
        base = make_course(f"BASE{codes[0]}")
        for i, code in enumerate(codes):
            make_offering(make_course(code, prereqs=[base]), self.semester, meetings=[("TUE", f"{8 + i:02d}:00", f"{8 + i:02d}:50")])

    def test_registration_query_count_constant(self):
        self.add_offerings(["A1", "A2"])
        small = self.registration_queries()
        self.add_offerings(["B1", "B2", "B3", "B4"])
        self.assertEqual(self.registration_queries(), small)

    def test_registration_shows_full_day_names(self):
        make_offering(make_course("CS101"), self.semester)
        response = self.client.get(reverse("student_registration", args=[self.semester.id]))
        self.assertContains(response, "Monday 09:00")
        self.assertNotContains(response, "MON 09:00")


class SettingsParsingTest(TestCase):
    def test_csv_env_strips_spaces(self):
        import os
        os.environ["TEST_CSV_ENV"] = "a.com, b.com,"
        try:
            self.assertEqual(_csv_env("TEST_CSV_ENV", ""), ["a.com", "b.com"])
        finally:
            del os.environ["TEST_CSV_ENV"]
