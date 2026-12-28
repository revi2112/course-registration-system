from unittest import mock

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import RequestFactory, TestCase, TransactionTestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from course_registration.models import CourseOffering, Enrollment
from course_registration.services import enrollment_service
from course_registration.services.enrollment_service import (
    drop_enrollment,
    enroll_student,
    join_waitlist,
    pop_promotion_notices,
    waitlist_positions,
)
from course_registration.tests.factories import make_course, make_offering, make_semester, make_student


class BulkDeleteAtomicityTest(TransactionTestCase):
    # Real transactions: the delete and its seat resync must commit or roll back together.
    def test_failed_resync_rolls_back_bulk_delete(self):
        offering = make_offering(make_course("CS101"), make_semester())
        enroll_student(make_student("alice"), offering)
        enroll_student(make_student("bob"), offering)
        request = RequestFactory().post("/admin/")
        request.user = get_user_model().objects.create_superuser("root", password="x")

        with mock.patch("course_registration.signals.sync_offerings", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                admin.site._registry[Enrollment].delete_queryset(request, Enrollment.objects.all())

        self.assertEqual(Enrollment.objects.count(), 2)
        offering.refresh_from_db()
        self.assertEqual(offering.enrolled_count, 2)


class PromotionNoticeClaimTest(TestCase):
    def test_notice_claimed_by_only_one_of_two_overlapping_reads(self):
        offering = make_offering(make_course("CS101"), make_semester(), capacity=1)
        alice, bob = make_student("alice"), make_student("bob")
        enroll_student(alice, offering)
        join_waitlist(bob, offering)
        drop_enrollment(alice, offering)

        # Another request read the unseen row too, and cleared it first.
        stale_read = list(Enrollment.objects.filter(student=bob, promotion_unseen=True))
        Enrollment.objects.filter(student=bob).update(promotion_unseen=False)

        with mock.patch.object(enrollment_service, "_unseen_promotions", return_value=stale_read):
            self.assertEqual(pop_promotion_notices(bob), [])


class StudentLockTest(TestCase):
    def test_enroll_and_waitlist_lock_the_student_row(self):
        semester = make_semester()
        student = make_student()
        full = make_offering(make_course("CS102"), semester, capacity=0, meetings=[("TUE", "09:00", "10:00")])
        with mock.patch.object(enrollment_service, "_lock_student", wraps=enrollment_service._lock_student) as lock:
            enroll_student(student, make_offering(make_course("CS101"), semester))
            join_waitlist(student, full)
        self.assertEqual(lock.call_count, 2)


class WaitlistPositionQueriesTest(TestCase):
    def setUp(self):
        self.semester = make_semester()
        self.student = make_student()
        self.client.force_login(self.student.user)

    def waitlist_for(self, codes):
        for i, code in enumerate(codes):
            offering = make_offering(make_course(code), self.semester, capacity=1,
                                     meetings=[("WED", f"{8 + i:02d}:00", f"{8 + i:02d}:50")])
            enroll_student(make_student(f"holder-{code}"), offering)
            join_waitlist(self.student, offering)

    def page_queries(self, url):
        with CaptureQueriesContext(connection) as ctx:
            self.client.get(url)
        return len(ctx.captured_queries)

    def test_my_enrollments_queries_constant(self):
        self.waitlist_for(["A1"])
        one = self.page_queries(reverse("my_enrollments"))
        self.waitlist_for(["B1", "B2", "B3"])
        self.assertEqual(self.page_queries(reverse("my_enrollments")), one)

    def test_registration_queries_constant_with_waitlists(self):
        self.waitlist_for(["A1"])
        url = reverse("student_registration", args=[self.semester.id])
        one = self.page_queries(url)
        self.waitlist_for(["B1", "B2", "B3"])
        self.assertEqual(self.page_queries(url), one)

    def test_waitlist_positions_bulk(self):
        offering = make_offering(make_course("CS101"), self.semester, capacity=1)
        enroll_student(make_student("holder"), offering)
        others = [join_waitlist(make_student(name), offering) for name in ("x", "y")]
        mine = join_waitlist(self.student, offering)
        self.assertEqual(waitlist_positions([mine, *others]), {mine.id: 3, others[0].id: 1, others[1].id: 2})
