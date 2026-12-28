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
    cancel_offering,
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


class CancelOfferingTest(TestCase):
    def setUp(self):
        self.offering = make_offering(make_course("CS101"), make_semester(), capacity=1)
        self.alice, self.bob = make_student("alice"), make_student("bob")
        enroll_student(self.alice, self.offering)
        join_waitlist(self.bob, self.offering)
        self.request = RequestFactory().post("/admin/")
        self.request.user = get_user_model().objects.create_superuser("root", password="x")
        self.request._messages = SimpleNamespace(add=lambda *args, **kwargs: None)
        self.offering_admin = admin.site._registry[CourseOffering]

    def assert_all_dropped(self):
        self.offering.refresh_from_db()
        self.assertEqual(self.offering.enrolled_count, 0)
        self.assertEqual(set(Enrollment.objects.values_list("status", flat=True)), {"DROPPED"})

    def admin_save(self, status):
        self.offering.status = status
        self.offering.save()
        form = SimpleNamespace(instance=self.offering, save_m2m=lambda: None)
        self.offering_admin.save_related(self.request, form, formsets=[], change=True)

    def test_cancel_drops_enrolled_and_waitlisted(self):
        self.assertEqual(cancel_offering(self.offering), 2)
        self.assert_all_dropped()
        self.offering.refresh_from_db()
        self.assertEqual(self.offering.status, "CANCELLED")

    def test_cancelled_student_sees_notice_once(self):
        cancel_offering(self.offering)
        notice = "CS101 (Spring 2027) was cancelled. You have been removed from it."
        self.assertEqual(pop_promotion_notices(self.alice), [notice])
        self.assertEqual(pop_promotion_notices(self.alice), [])

    def test_cancel_twice_is_idempotent(self):
        cancel_offering(self.offering)
        self.assertEqual(cancel_offering(self.offering), 0)
        self.assertEqual(len(pop_promotion_notices(self.bob)), 1)

    def test_reopen_after_cancel_keeps_students_dropped(self):
        cancel_offering(self.offering)
        self.admin_save("OPEN")
        self.assert_all_dropped()

    def test_admin_save_cancelled_status_cancels(self):
        self.admin_save("CANCELLED")
        self.assert_all_dropped()

    def test_admin_cancel_action(self):
        messages = []
        self.offering_admin.message_user = lambda request, message, *args, **kwargs: messages.append(message)

        self.offering_admin.cancel_selected_offerings(self.request, CourseOffering.objects.all())

        self.assert_all_dropped()
        self.assertEqual(messages, ["Cancelled 1 offering(s); dropped 2 student(s)."])


class CancellationReviewFixesTest(TestCase):
    def setUp(self):
        self.instructor = make_instructor()
        self.offering = make_offering(make_course("CS101"), make_semester(), capacity=2, instructor=self.instructor)
        self.alice = make_student("alice")
        enroll_student(self.alice, self.offering)
        cancel_offering(self.offering)
        self.offering.refresh_from_db()

    def reopen(self):
        self.offering.status = "OPEN"
        self.offering.save()

    def test_reenrolled_student_gets_no_stale_cancel_notice(self):
        self.reopen()
        enroll_student(self.alice, self.offering)
        self.assertEqual(pop_promotion_notices(self.alice), [])

    def test_admin_reenrolled_student_gets_no_stale_cancel_notice(self):
        self.reopen()
        request = RequestFactory().post("/admin/")
        request.user = get_user_model().objects.create_superuser("root", password="x")
        enrollment = Enrollment.objects.get(student=self.alice)
        enrollment.status = "ENROLLED"
        admin.site._registry[Enrollment].save_model(request, enrollment, form=None, change=True)
        self.assertEqual(pop_promotion_notices(self.alice), [])

    def test_dashboard_marks_cancelled_offering(self):
        self.client.force_login(self.instructor.user)
        response = self.client.get(reverse("instructor_dashboard"))
        self.assertContains(response, "Cancelled")
        self.assertNotContains(response, reverse("roster_csv", args=[self.offering.id]))
