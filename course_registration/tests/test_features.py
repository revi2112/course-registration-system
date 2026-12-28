import csv
import io
from datetime import timedelta
from types import SimpleNamespace

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from course_registration.models import CourseOffering, Enrollment, Semester
from course_registration.services.enrollment_service import (
    enroll_student,
    join_waitlist,
    pop_promotion_notices,
)
from course_registration.tests.factories import (
    make_course,
    make_instructor,
    make_offering,
    make_semester,
    make_student,
)


def make_upcoming_semester(name="Fall 2027", opens_in_days=30):
    today = timezone.localdate()
    opens = today + timedelta(days=opens_in_days)
    return Semester.objects.create(
        name=name,
        start_date=opens + timedelta(days=20),
        end_date=opens + timedelta(days=120),
        registration_open_date=opens,
        registration_close_date=opens + timedelta(days=14),
    )


class SemesterPickerTest(TestCase):
    def setUp(self):
        self.client.force_login(make_student().user)

    def page(self):
        return self.client.get(reverse("student_dashboard"))

    def test_picker_lists_only_open_semesters(self):
        open_sem = make_semester("Spring 2027")
        past = make_semester("Fall 2025", registration_open=False)

        response = self.page()

        self.assertEqual(list(response.context["open_semesters"]), [open_sem])
        self.assertContains(response, f'<option value="{open_sem.id}">')
        self.assertNotContains(response, past.name)

    def test_picker_shows_upcoming_with_open_date(self):
        make_semester("Spring 2027")
        upcoming = make_upcoming_semester()

        response = self.page()

        self.assertEqual(list(response.context["upcoming_semesters"]), [upcoming])
        self.assertContains(response, f"Fall 2027 — registration opens {upcoming.registration_open_date:%b} {upcoming.registration_open_date.day}, {upcoming.registration_open_date.year}")
        self.assertNotContains(response, f'<option value="{upcoming.id}">')

    def test_picker_when_nothing_open(self):
        make_semester("Fall 2025", registration_open=False)

        response = self.page()

        self.assertContains(response, "No semesters are open for registration right now.")
        self.assertNotContains(response, 'name="semester_id"')


class InstructorRosterTest(TestCase):
    def setUp(self):
        self.instructor = make_instructor()
        self.client.force_login(self.instructor.user)
        self.offering = make_offering(make_course("CS101"), make_semester(), capacity=1, instructor=self.instructor)

    def roster(self, offering=None):
        return self.client.get(reverse("roster_csv", args=[(offering or self.offering).id]))

    def test_dashboard_shows_upcoming_semester(self):
        upcoming = make_offering(make_course("CS201"), make_upcoming_semester(), instructor=self.instructor)

        response = self.client.get(reverse("instructor_dashboard"))

        semesters = [semester for semester, _ in response.context["semesters"]]
        self.assertEqual(semesters, [self.offering.semester, upcoming.semester])
        self.assertContains(response, "CS201")
        self.assertContains(response, reverse("roster_csv", args=[upcoming.id]))

    def test_roster_csv_contents(self):
        enrolled, waiting = make_student("alice", year="JR"), make_student("bob")
        enroll_student(enrolled, self.offering)
        join_waitlist(waiting, self.offering)

        response = self.roster()

        self.assertEqual(response["Content-Type"], "text/csv")
        self.assertIn('filename="CS101-roster.csv"', response["Content-Disposition"])
        rows = list(csv.reader(io.StringIO(response.content.decode())))
        self.assertEqual(rows[0], ["Student ID", "Last name", "First name", "Email", "Year", "Status", "Waitlist position"])
        self.assertEqual(rows[1], ["S-alice", "Test", "Alice", "", "Junior", "Enrolled", ""])
        self.assertEqual(rows[2], ["S-bob", "Test", "Bob", "", "Freshman", "Waitlisted", "1"])

    def test_roster_csv_other_instructor_404(self):
        other = make_offering(make_course("CS999"), self.offering.semester, instructor=make_instructor("prof2"))
        self.assertEqual(self.roster(other).status_code, 404)

    def test_roster_csv_escapes_commas(self):
        student = make_student("carol")
        student.user.last_name = "Smith, Jr."
        student.user.save()
        enroll_student(student, self.offering)

        rows = list(csv.reader(io.StringIO(self.roster().content.decode())))

        self.assertEqual(rows[1][1], "Smith, Jr.")
