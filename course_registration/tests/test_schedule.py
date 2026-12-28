from datetime import time

from django.test import TestCase

from course_registration.models import Enrollment
from course_registration.services.schedule import build_weekly_schedule
from course_registration.tests.factories import make_course, make_offering, make_semester, make_student


class WeeklyScheduleTest(TestCase):
    def setUp(self):
        self.student = make_student()
        self.semester = make_semester()

    def enroll(self, code, meetings, status="ENROLLED"):
        offering = make_offering(make_course(code), self.semester, meetings=meetings)
        return Enrollment.objects.create(student=self.student, course_offering=offering, status=status)

    def test_schedule_orders_days_and_times(self):
        a = self.enroll("CS101", [("TUE", "13:00", "14:00"), ("MON", "10:00", "11:00")])
        b = self.enroll("CS102", [("MON", "09:00", "09:50")])

        schedule = build_weekly_schedule([a, b])

        self.assertEqual([day for day, _ in schedule], ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"])
        self.assertEqual([m.start_time for m in schedule[0][1]], [time(9), time(10)])
        self.assertEqual([m.start_time for m in schedule[1][1]], [time(13)])
        self.assertEqual(schedule[2][1], [])

    def test_schedule_ignores_dropped_and_waitlisted(self):
        dropped = self.enroll("CS101", [("MON", "09:00", "10:00")], status="DROPPED")
        waitlisted = self.enroll("CS102", [("TUE", "09:00", "10:00")], status="WAITLISTED")

        schedule = build_weekly_schedule([dropped, waitlisted])

        self.assertTrue(all(meetings == [] for _, meetings in schedule))
