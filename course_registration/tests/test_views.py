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


class RegistrationRowsTest(TestCase):
    def setUp(self):
        self.student = make_student()
        self.client.force_login(self.student.user)
        self.semester = make_semester()

    def rows_by_code(self):
        response = self.client.get(reverse("student_registration", args=[self.semester.id]))
        return response, {row["offering"].course.course_code: row for row in response.context["rows"]}

    def test_registration_rows_state(self):
        make_offering(make_course("AV100"), self.semester, capacity=5, meetings=[("FRI", "08:00", "09:00")])
        full = make_offering(make_course("FU100"), self.semester, capacity=1, meetings=[("FRI", "10:00", "11:00")])
        mine = make_offering(make_course("EN100"), self.semester, meetings=[("THU", "08:00", "09:00")])
        waiting = make_offering(make_course("WA100"), self.semester, capacity=0, meetings=[("TUE", "08:00", "09:00")])
        make_offering(make_course("CL100"), self.semester, status="CLOSED")
        Enrollment.objects.create(student=make_student("other"), course_offering=full, status="ENROLLED")
        full.enrolled_count = 1
        full.save()
        Enrollment.objects.create(student=self.student, course_offering=mine, status="ENROLLED")
        Enrollment.objects.create(student=self.student, course_offering=waiting, status="WAITLISTED")

        _, rows = self.rows_by_code()

        self.assertEqual(
            {code: row["state"] for code, row in rows.items()},
            {"AV100": "available", "FU100": "full", "EN100": "enrolled", "WA100": "waitlisted", "CL100": "closed"},
        )
        self.assertEqual(rows["AV100"]["seats_left"], 5)
        self.assertEqual(rows["FU100"]["seats_left"], 0)
        self.assertEqual(rows["WA100"]["position"], 1)

    def test_registration_shows_missing_prereq(self):
        make_offering(make_course("CS201", prereqs=[make_course("CS101")]), self.semester)

        response, rows = self.rows_by_code()

        self.assertEqual(rows["CS201"]["missing_prereqs"], ["CS101"])
        self.assertContains(response, "Missing: CS101")

    def test_my_enrollments_total_credits(self):
        for code, day in [("CS101", "MON"), ("CS102", "TUE")]:
            offering = make_offering(make_course(code), self.semester, meetings=[(day, "09:00", "10:00")])
            Enrollment.objects.create(student=self.student, course_offering=offering, status="ENROLLED")

        response = self.client.get(reverse("my_enrollments"))

        self.assertEqual(response.context["total_credits"], 6)
        self.assertEqual(len(response.context["schedule"]), 5)


class InstructorDashboardTest(TestCase):
    def test_instructor_roster_and_waitlist(self):
        instructor = make_instructor()
        offering = make_offering(make_course("CS101"), make_semester(), capacity=1, instructor=instructor)
        enrolled = make_student("alice")
        Enrollment.objects.create(student=enrolled, course_offering=offering, status="ENROLLED")
        Enrollment.objects.create(student=make_student("bob"), course_offering=offering, status="WAITLISTED")
        self.client.force_login(instructor.user)

        response = self.client.get(reverse("instructor_dashboard"))

        (_, offerings), = response.context["semesters"]
        row = offerings[0]
        self.assertEqual(row.waitlist_count, 1)
        self.assertEqual([e.student for e in row.roster], [enrolled])
        self.assertContains(response, enrolled.student_id)
