from django.contrib.messages import get_messages
from django.test import TestCase
from django.urls import reverse

from course_registration.models import CompletedCourse, Course, Enrollment, StudentProfile
from course_registration.tests.factories import (
    make_course,
    make_instructor,
    make_offering,
    make_semester,
    make_student,
)


class RoleAccessTest(TestCase):
    def setUp(self):
        self.semester = make_semester()
        self.offering = make_offering(make_course("CS101"), self.semester)
        self.student_urls = [
            ("get", reverse("student_dashboard")),
            ("get", reverse("student_registration", args=[self.semester.id])),
            ("get", reverse("my_enrollments")),
            ("post", reverse("enroll_in_course", args=[self.offering.id])),
            ("post", reverse("drop_course", args=[self.offering.id])),
        ]

    def test_anonymous_redirected_to_login(self):
        url = reverse("my_enrollments")
        response = self.client.get(url)
        self.assertRedirects(response, f"/login/?next={url}", fetch_redirect_response=False)

    def test_instructor_gets_403_on_student_pages(self):
        self.client.force_login(make_instructor().user)
        for method, url in self.student_urls:
            with self.subTest(url=url):
                self.assertEqual(getattr(self.client, method)(url).status_code, 403)

    def test_student_gets_403_on_instructor_dashboard(self):
        self.client.force_login(make_student().user)
        self.assertEqual(self.client.get(reverse("instructor_dashboard")).status_code, 403)

    def test_enroll_get_not_allowed(self):
        self.client.force_login(make_student().user)
        response = self.client.get(reverse("enroll_in_course", args=[self.offering.id]))
        self.assertEqual(response.status_code, 405)


class StudentPagesTest(TestCase):
    def setUp(self):
        self.student = make_student()
        self.client.force_login(self.student.user)
        self.semester = make_semester()

    def test_my_enrollments_uses_own_template(self):
        offering = make_offering(make_course("CS101"), self.semester)
        Enrollment.objects.create(student=self.student, course_offering=offering, status="ENROLLED")

        response = self.client.get(reverse("my_enrollments"))

        self.assertTemplateUsed(response, "student/my_enrollments.html")
        self.assertContains(response, "CS101")

    def test_enroll_view_shows_error_message(self):
        full = make_offering(make_course("CS101"), self.semester, capacity=0)

        response = self.client.post(reverse("enroll_in_course", args=[full.id]))

        self.assertEqual(response.status_code, 302)
        messages = [str(m) for m in get_messages(response.wsgi_request)]
        self.assertTrue(any("already full" in m for m in messages), messages)


class ModelFixesTest(TestCase):
    def test_completed_course_str_without_semester(self):
        record = CompletedCourse(course=Course(title="Intro"), semester=None)
        self.assertEqual(str(record), "Intro-N/A")

    def test_senior_label(self):
        self.assertEqual(dict(StudentProfile.YEAR_CHOICES)["SR"], "Senior")
