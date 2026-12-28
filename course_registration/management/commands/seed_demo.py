"""Create a small, idempotent demo dataset: `python manage.py seed_demo`."""
from datetime import time, timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from course_registration.models import (
    CompletedCourse,
    Course,
    CourseMeeting,
    CourseOffering,
    CoursePrerequisite,
    Department,
    InstructorProfile,
    Semester,
    StudentProfile,
)

PASSWORD = "demo12345"

COURSES = [
    # code, title, prerequisite code
    ("CS101", "Intro to Programming", None),
    ("CS201", "Data Structures", "CS101"),
    ("CS301", "Algorithms", "CS201"),
]

OFFERINGS = {
    # code: (capacity, [(day, start, end), ...])
    "CS101": (30, [("MON", "09:00", "10:00"), ("WED", "09:00", "10:00")]),
    "CS201": (1, [("MON", "09:30", "10:30")]),
    "CS301": (20, [("TUE", "13:00", "14:30")]),
}


class Command(BaseCommand):
    help = "Create demo department, courses, semester, offerings and users (safe to run repeatedly)."

    @transaction.atomic
    def handle(self, *args, **options):
        today = timezone.localdate()
        dept, _ = Department.objects.get_or_create(code="CS", defaults={"name": "Computer Science"})

        courses = {}
        for code, title, prereq in COURSES:
            courses[code], _ = Course.objects.get_or_create(
                course_code=code, defaults={"title": title, "credits": 3, "department": dept}
            )
            if prereq:
                CoursePrerequisite.objects.get_or_create(course=courses[code], prerequisite_course=courses[prereq])

        semester, _ = Semester.objects.get_or_create(
            name="Demo Semester",
            defaults={
                "start_date": today - timedelta(days=7),
                "end_date": today + timedelta(days=90),
                "registration_open_date": today - timedelta(days=7),
                "registration_close_date": today + timedelta(days=7),
            },
        )

        prof = self._profile(InstructorProfile, "prof1", "Pat", "Professor", dept, employee_id="E-1001", designation="Professor")
        student1 = self._profile(StudentProfile, "student1", "Sam", "Student", dept, student_id="S-1001", year_of_study="SO")
        self._profile(StudentProfile, "student2", "Riley", "Student", dept, student_id="S-1002", year_of_study="FR")

        for code, (capacity, meetings) in OFFERINGS.items():
            offering, created = CourseOffering.objects.get_or_create(
                course=courses[code],
                semester=semester,
                defaults={"instructor": prof, "max_capacity": capacity},
            )
            if created:
                for day, start, end in meetings:
                    CourseMeeting.objects.create(
                        course_offering=offering,
                        day_of_week=day,
                        start_time=time.fromisoformat(start),
                        end_time=time.fromisoformat(end),
                    )

        CompletedCourse.objects.get_or_create(
            student=student1, course=courses["CS101"], defaults={"grade": "A", "completed_on": today - timedelta(days=120)}
        )

        User = get_user_model()
        if not User.objects.filter(username="admin").exists():
            User.objects.create_superuser("admin", password=PASSWORD)

        self.stdout.write(self.style.SUCCESS(
            f"Demo data ready. Log in as student1 / prof1 / admin with password {PASSWORD}."
        ))

    def _profile(self, model, username, first, last, dept, **fields):
        user, created = get_user_model().objects.get_or_create(
            username=username, defaults={"first_name": first, "last_name": last}
        )
        if created:
            user.set_password(PASSWORD)
            user.save()
        profile, _ = model.objects.get_or_create(user=user, defaults={"department": dept, **fields})
        return profile
