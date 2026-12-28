from types import SimpleNamespace

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase

from course_registration.models import CourseOffering, Enrollment
from course_registration.services.enrollment_service import enroll_student, join_waitlist
from course_registration.tests.factories import make_course, make_offering, make_semester, make_student


class AdminSeatSyncTest(TestCase):
    def setUp(self):
        self.request = RequestFactory().post("/admin/")
        self.request.user = get_user_model().objects.create_superuser("root", password="x")
        self.enrollment_admin = admin.site._registry[Enrollment]
        self.offering_admin = admin.site._registry[CourseOffering]
        self.offering = make_offering(make_course("CS101"), make_semester(), capacity=1)
        self.a = make_student("alice")
        self.enrollment = enroll_student(self.a, self.offering)

    def count(self):
        self.offering.refresh_from_db()
        return self.offering.enrolled_count

    def admin_set_status(self, enrollment, status):
        enrollment.status = status
        self.enrollment_admin.save_model(self.request, enrollment, form=None, change=True)

    def test_admin_status_change_recounts(self):
        self.admin_set_status(self.enrollment, "DROPPED")
        self.assertEqual(self.count(), 0)

    def test_admin_status_change_promotes_waitlist(self):
        bob = make_student("bob")
        join_waitlist(bob, self.offering)

        self.admin_set_status(self.enrollment, "DROPPED")

        self.assertEqual(Enrollment.objects.get(student=bob).status, "ENROLLED")
        self.assertEqual(self.count(), 1)

    def test_bulk_delete_recounts(self):
        self.offering.max_capacity = 2
        self.offering.save()
        enroll_student(make_student("bob"), self.offering)

        self.enrollment_admin.delete_queryset(self.request, Enrollment.objects.all())

        self.assertEqual(self.count(), 0)

    def test_raising_capacity_promotes_waitlist(self):
        waiting = [make_student("bob"), make_student("carol")]
        for student in waiting:
            join_waitlist(student, self.offering)

        self.offering.max_capacity = 3
        self.offering.save()
        form = SimpleNamespace(instance=self.offering, save_m2m=lambda: None)
        self.offering_admin.save_related(self.request, form, formsets=[], change=True)

        self.assertEqual(Enrollment.objects.filter(status="ENROLLED").count(), 3)
        self.assertEqual(self.count(), 3)
