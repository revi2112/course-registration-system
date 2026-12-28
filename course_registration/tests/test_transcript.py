from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from course_registration.services.transcript import transcript_summary
from course_registration.tests.factories import complete, make_course, make_instructor, make_student


class TranscriptSummaryTest(TestCase):
    def setUp(self):
        self.student = make_student()

    def test_gpa_credit_weighted(self):
        complete(self.student, make_course("CS101", credits=4), grade="A")
        complete(self.student, make_course("CS102", credits=2), grade="C")

        summary = transcript_summary(self.student)

        self.assertEqual(summary["gpa"], Decimal("3.33"))
        self.assertEqual(summary["credits_earned"], 6)

    def test_withdrawn_excluded_from_gpa_and_credits(self):
        complete(self.student, make_course("CS101"), grade="A")
        complete(self.student, make_course("CS102"), grade="W")

        summary = transcript_summary(self.student)

        self.assertEqual(summary["gpa"], Decimal("4.00"))
        self.assertEqual(summary["credits_earned"], 3)

    def test_failed_course_counts_in_gpa_not_credits(self):
        complete(self.student, make_course("CS101"), grade="f ")
        complete(self.student, make_course("CS102"), grade="A")

        summary = transcript_summary(self.student)

        self.assertEqual(summary["gpa"], Decimal("2.00"))
        self.assertEqual(summary["credits_earned"], 3)

    def test_no_grades_gpa_none(self):
        summary = transcript_summary(self.student)
        self.assertIsNone(summary["gpa"])
        self.assertEqual(summary["records"], [])


class TranscriptPageTest(TestCase):
    def test_transcript_page_renders(self):
        student = make_student()
        complete(student, make_course("CS101"), grade="B+")
        self.client.force_login(student.user)

        response = self.client.get(reverse("transcript"))

        self.assertContains(response, "CS101")
        self.assertContains(response, "GPA")
        self.assertContains(response, "3.30")

    def test_transcript_requires_student(self):
        self.client.force_login(make_instructor().user)
        self.assertEqual(self.client.get(reverse("transcript")).status_code, 403)
