from datetime import time, timedelta

from django.contrib.messages import get_messages
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.db.models import ProtectedError
from django.test import TestCase
from django.urls import reverse

from course_registration.models import (
    Classroom,
    CourseMeeting,
    CoursePrerequisite,
    CourseOffering,
    Department,
    Enrollment,
)
from course_registration.tests.factories import (
    complete,
    make_course,
    make_offering,
    make_semester,
    make_student,
)


class SemesterChoiceTest(TestCase):
    def setUp(self):
        self.client.force_login(make_student().user)

    def post_choice(self, value):
        response = self.client.post(reverse("student_dashboard"), {"semester_id": value})
        return response, [str(m) for m in get_messages(response.wsgi_request)]

    def test_empty_semester_choice_shows_error(self):
        response, messages = self.post_choice("")
        self.assertRedirects(response, reverse("student_dashboard"), fetch_redirect_response=False)
        self.assertIn("Please choose a valid semester.", messages)

    def test_non_numeric_semester_choice_shows_error(self):
        response, messages = self.post_choice("abc")
        self.assertEqual(response.status_code, 302)
        self.assertIn("Please choose a valid semester.", messages)


class ModelConstraintTest(TestCase):
    def test_meeting_end_before_start_rejected(self):
        offering = make_offering(make_course("CS101"), make_semester(), meetings=[])
        with self.assertRaises(IntegrityError):
            CourseMeeting.objects.create(
                course_offering=offering, day_of_week="MON", start_time=time(10), end_time=time(9)
            )

    def test_semester_registration_after_term_rejected(self):
        semester = make_semester()
        semester.registration_close_date = semester.end_date + timedelta(days=1)
        with self.assertRaises(ValidationError):
            semester.full_clean()

    def test_offering_over_classroom_capacity_rejected(self):
        room = Classroom.objects.create(building_name="Hall", room_number="101", capacity=20)
        offering = CourseOffering(
            course=make_course("CS101"), semester=make_semester(), classroom=room, max_capacity=25
        )
        with self.assertRaises(ValidationError) as ctx:
            offering.full_clean()
        self.assertIn("max_capacity", ctx.exception.message_dict)


class PrerequisiteCycleTest(TestCase):
    def setUp(self):
        self.cs101 = make_course("CS101")
        self.cs201 = make_course("CS201", prereqs=[self.cs101])

    def test_direct_cycle_rejected(self):
        link = CoursePrerequisite(course=self.cs101, prerequisite_course=self.cs201)
        with self.assertRaises(ValidationError) as ctx:
            link.full_clean()
        self.assertEqual(ctx.exception.message_dict["prerequisite_course"], ["This would create a prerequisite cycle."])

    def test_cycle_through_chain_rejected(self):
        cs301 = make_course("CS301", prereqs=[self.cs201])
        with self.assertRaises(ValidationError):
            CoursePrerequisite(course=self.cs101, prerequisite_course=cs301).full_clean()

    def test_unrelated_prereq_allowed(self):
        CoursePrerequisite(course=self.cs201, prerequisite_course=make_course("MA101")).full_clean()


class DeleteProtectionTest(TestCase):
    def test_department_with_students_cannot_be_deleted(self):
        student = make_student()
        with self.assertRaises(ProtectedError):
            student.department.delete()

    def test_course_with_history_cannot_be_deleted(self):
        course = make_course("CS101")
        complete(make_student(), course)
        with self.assertRaises(ProtectedError):
            course.delete()

    def test_offering_with_enrollments_cannot_be_deleted(self):
        offering = make_offering(make_course("CS101"), make_semester())
        Enrollment.objects.create(student=make_student(), course_offering=offering, status="ENROLLED")
        with self.assertRaises(ProtectedError):
            offering.delete()
