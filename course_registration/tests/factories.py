"""Plain helper functions that build saved model instances for tests."""
from datetime import time, timedelta
from typing import Iterable

from django.contrib.auth import get_user_model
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

PASSWORD = "pass12345"


def make_department(code: str = "CS") -> Department:
    department, _ = Department.objects.get_or_create(code=code, defaults={"name": f"Department {code}"})
    return department


def _make_user(username: str):
    return get_user_model().objects.create_user(
        username=username,
        password=PASSWORD,
        first_name=username.capitalize(),
        last_name="Test",
    )


def make_student(username: str = "student1", year: str = "FR") -> StudentProfile:
    return StudentProfile.objects.create(
        user=_make_user(username),
        department=make_department(),
        student_id=f"S-{username}",
        year_of_study=year,
    )


def make_instructor(username: str = "prof1") -> InstructorProfile:
    return InstructorProfile.objects.create(
        user=_make_user(username),
        department=make_department(),
        employee_id=f"E-{username}",
        designation="Professor",
    )


def make_course(code: str, prereqs: Iterable[Course] = (), credits: int = 3) -> Course:
    course = Course.objects.create(
        title=f"Course {code}", course_code=code, credits=credits, department=make_department()
    )
    for prereq in prereqs:
        CoursePrerequisite.objects.create(course=course, prerequisite_course=prereq)
    return course


def make_semester(name: str = "Spring 2027", registration_open: bool = True) -> Semester:
    today = timezone.localdate()
    if registration_open:
        reg_open, reg_close = today - timedelta(days=7), today + timedelta(days=7)
    else:
        reg_open, reg_close = today - timedelta(days=30), today - timedelta(days=10)
    return Semester.objects.create(
        name=name,
        start_date=today - timedelta(days=7),
        end_date=today + timedelta(days=90),
        registration_open_date=reg_open,
        registration_close_date=reg_close,
    )


def make_offering(
    course: Course,
    semester: Semester,
    capacity: int = 30,
    status: str = "OPEN",
    meetings: Iterable[tuple[str, str, str]] = (("MON", "09:00", "10:00"),),
    instructor: InstructorProfile | None = None,
) -> CourseOffering:
    offering = CourseOffering.objects.create(
        course=course, semester=semester, max_capacity=capacity, status=status, instructor=instructor
    )
    for day, start, end in meetings:
        CourseMeeting.objects.create(
            course_offering=offering,
            day_of_week=day,
            start_time=time.fromisoformat(start),
            end_time=time.fromisoformat(end),
        )
    return offering


def complete(student: StudentProfile, course: Course, grade: str = "A") -> CompletedCourse:
    return CompletedCourse.objects.create(
        student=student, course=course, grade=grade, completed_on=timezone.localdate()
    )
