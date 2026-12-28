from io import StringIO

from django.contrib.auth import authenticate
from django.core.management import call_command
from django.test import TestCase

from course_registration.models import Course, CourseOffering, Enrollment, StudentProfile
from course_registration.services.enrollment_service import enroll_student


def seed():
    call_command("seed_demo", stdout=StringIO())


class SeedDemoTest(TestCase):
    def test_seed_creates_demo_data(self):
        seed()

        self.assertEqual(Course.objects.count(), 3)
        self.assertEqual(CourseOffering.objects.count(), 3)
        self.assertTrue(StudentProfile.objects.filter(user__username="student1").exists())
        self.assertIsNotNone(authenticate(username="student1", password="demo12345"))

    def test_seed_is_idempotent(self):
        seed()
        counts = (Course.objects.count(), CourseOffering.objects.count(), StudentProfile.objects.count())

        seed()

        self.assertEqual(
            (Course.objects.count(), CourseOffering.objects.count(), StudentProfile.objects.count()), counts
        )

    def test_seeded_student1_can_enroll_cs201(self):
        seed()
        student1 = StudentProfile.objects.get(user__username="student1")
        cs201 = CourseOffering.objects.get(course__course_code="CS201")

        enroll_student(student1, cs201)

        self.assertTrue(Enrollment.objects.filter(student=student1, course_offering=cs201, status="ENROLLED").exists())
