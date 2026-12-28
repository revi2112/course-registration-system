from django.test import TestCase

from course_registration.models import Enrollment
from course_registration.services.enrollment_service import enroll_student
from course_registration.tests.factories import make_course, make_offering, make_semester, make_student


class SmokeTest(TestCase):
    def test_happy_path_enroll(self):
        student = make_student()
        offering = make_offering(make_course("CS101"), make_semester(), capacity=2)

        enroll_student(student, offering)

        offering.refresh_from_db()
        self.assertEqual(offering.enrolled_count, 1)
        self.assertTrue(
            Enrollment.objects.filter(student=student, course_offering=offering, status="ENROLLED").exists()
        )
