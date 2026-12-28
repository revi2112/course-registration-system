from django.test import TestCase
from django.urls import reverse

from course_registration.models import Enrollment
from course_registration.services.enrollment_service import (
    CreditLimitError,
    drop_enrollment,
    enroll_student,
    join_waitlist,
)
from course_registration.tests.factories import make_course, make_offering, make_semester, make_student

DAYS = ["MON", "TUE", "WED", "THU", "FRI"]


class CreditLimitTest(TestCase):
    def setUp(self):
        self.semester = make_semester()  # default max_credits = 18
        self.student = make_student()

    def offering(self, code, slot, capacity=30, credits=3):
        day, hour = DAYS[slot % 5], 8 + slot // 5
        return make_offering(
            make_course(code, credits=credits), self.semester, capacity=capacity,
            meetings=[(day, f"{hour:02d}:00", f"{hour:02d}:50")],
        )

    def enroll_credits(self, student, count, start=0):
        for i in range(count):
            enroll_student(student, self.offering(f"{student.student_id}-{start + i}", start + i))

    def test_credit_limit_boundary(self):
        self.enroll_credits(self.student, 5)  # 15 credits
        enroll_student(self.student, self.offering("AT-LIMIT", 10))  # 18 credits: allowed

        with self.assertRaisesMessage(
            CreditLimitError, "Enrolling would exceed the 18-credit limit for Spring 2027 (18 + 3 credits)."
        ):
            enroll_student(self.student, self.offering("OVER", 11))

    def test_waitlist_join_respects_limit(self):
        self.enroll_credits(self.student, 6)  # 18 credits
        full = self.offering("FULL", 12, capacity=0)
        with self.assertRaises(CreditLimitError):
            join_waitlist(self.student, full)

    def test_promotion_skips_over_limit_student(self):
        target = self.offering("TARGET", 20, capacity=1)
        holder, over, next_up = make_student("holder"), make_student("over"), make_student("next")
        enroll_student(holder, target)
        join_waitlist(over, target)
        join_waitlist(next_up, target)
        self.enroll_credits(over, 6, start=0)  # now at 18 credits

        drop_enrollment(holder, target)

        self.assertEqual(Enrollment.objects.get(student=over, course_offering=target).status, "WAITLISTED")
        self.assertEqual(Enrollment.objects.get(student=next_up, course_offering=target).status, "ENROLLED")

    def test_registration_page_shows_credit_total(self):
        self.enroll_credits(self.student, 1)
        self.client.force_login(self.student.user)

        response = self.client.get(reverse("student_registration", args=[self.semester.id]))

        self.assertContains(response, "Credits: 3 / 18")
