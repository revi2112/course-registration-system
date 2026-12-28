import csv

from django.contrib import messages
from django.db.models import Count, Prefetch, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST

from course_registration.decorators import instructor_required, student_required

from course_registration.models import *
from course_registration.services.enrollment_service import (
    EnrollmentError,
    check_registration_open,
    drop_enrollment,
    enrolled_credits,
    enroll_student,
    join_waitlist,
    missing_prerequisites,
    passed_course_ids,
    waitlist_position,
    waitlist_positions,
)
from course_registration.services.schedule import build_weekly_schedule
from course_registration.services.transcript import transcript_summary

# Create your views here.

@login_required
def home(request):
    user = request.user
    
    if hasattr(user, "studentprofile"):
        return redirect("student_dashboard")
    
    if hasattr(user, "instructorprofile"):
        return redirect("instructor_dashboard")
    if user.is_staff:
        return redirect("admin:index")
    
    return render(request, 'base/home.html')

def _parse_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


@student_required
def student_dashboard(request):
    student = request.user.studentprofile
    today = timezone.localdate()

    if request.method == "POST":
        semester = Semester.objects.filter(pk=_parse_int(request.POST.get("semester_id"))).first()
        if semester is None:
            messages.error(request, "Please choose a valid semester.")
            return redirect("student_dashboard")
        try:
            check_registration_open(semester)
        except EnrollmentError as e:
            messages.error(request, str(e))
            return redirect("student_dashboard")
        return redirect("student_registration", semester_id=semester.id)

    context = {
        "student": student,
        "open_semesters": Semester.objects.filter(
            registration_open_date__lte=today, registration_close_date__gte=today
        ).order_by("registration_close_date"),
        "upcoming_semesters": Semester.objects.filter(registration_open_date__gt=today).order_by(
            "registration_open_date"
        ),
    }
    return render(request, "student/student_dashboard.html", context)

def _offering_state(offering, my_status):
    if my_status in ("ENROLLED", "WAITLISTED"):
        return my_status.lower()
    if offering.status != "OPEN":
        return "closed"
    if offering.enrolled_count >= offering.max_capacity:
        return "full"
    return "available"


@student_required
def student_registration(request, semester_id):
    student = request.user.studentprofile
    semester = get_object_or_404(Semester, id=semester_id)
    try:
        check_registration_open(semester)
    except EnrollmentError as e:
        messages.error(request, str(e))
        return redirect("student_dashboard")

    course_offerings = (
        CourseOffering.objects.filter(semester=semester)
        .select_related("course", "instructor__user", "classroom")
        .prefetch_related("meetings", "course__prerequisites__prerequisite_course")
        .order_by("course__course_code")
    )
    passed_ids = passed_course_ids(student)
    my_enrollments = {
        e.course_offering_id: e
        for e in Enrollment.objects.filter(
            student=student, course_offering__semester=semester, status__in=["ENROLLED", "WAITLISTED"]
        )
    }

    positions = waitlist_positions(list(my_enrollments.values()))
    rows = []
    for offering in course_offerings:
        mine = my_enrollments.get(offering.id)
        rows.append({
            "offering": offering,
            "seats_left": max(offering.max_capacity - offering.enrolled_count, 0),
            "missing_prereqs": missing_prerequisites(student, offering.course, passed_ids),
            "state": _offering_state(offering, mine.status if mine else None),
            "position": positions.get(mine.id) if mine else None,
        })

    active_enrollments = [e for e in my_enrollments.values() if e.status == "ENROLLED"]
    context = {
        "student": student,
        "semester": semester,
        "enrolled_credits": enrolled_credits(student, semester),
        "max_credits": semester.max_credits,
        "rows": rows,
        "active_enrollments": active_enrollments,
    }
    return render(request, "student/student_registration.html", context)


@student_required
@require_POST
def enroll_in_course(request, offering_id):
    student = request.user.studentprofile
    course_offering = get_object_or_404(
        CourseOffering.objects.select_related("semester", "course"),
        id=offering_id,
    )
    try:
        enroll_student(student, course_offering)
        messages.success(request, "Enrollment successful.")
    except EnrollmentError as e:
        messages.error(request, str(e))

    return redirect("student_registration", semester_id=course_offering.semester.id)


@student_required
@require_POST
def join_waitlist_for_course(request, offering_id):
    student = request.user.studentprofile
    course_offering = get_object_or_404(
        CourseOffering.objects.select_related("semester", "course"),
        id=offering_id,
    )
    try:
        enrollment = join_waitlist(student, course_offering)
        messages.success(request, f"Added to waitlist (position {waitlist_position(enrollment)}).")
    except EnrollmentError as e:
        messages.error(request, str(e))

    return redirect("student_registration", semester_id=course_offering.semester.id)


@student_required
def my_enrollments(request):
    student = request.user.studentprofile

    enrollments = (
        Enrollment.objects.filter(student=student, status__in=["ENROLLED", "WAITLISTED"])
        .select_related(
            "course_offering",
            "course_offering__course",
            "course_offering__semester",
            "course_offering__instructor__user",
            "course_offering__classroom",
        )
        .prefetch_related("course_offering__meetings")
        .order_by(
            "-course_offering__semester__start_date",
            "course_offering__course__course_code",
        )
    )

    today = timezone.localdate()
    enrollments = list(enrollments)
    positions = waitlist_positions(enrollments)
    for enrollment in enrollments:
        enrollment.position = positions.get(enrollment.id)
        semester = enrollment.course_offering.semester
        enrollment.can_change = semester.registration_open_date <= today <= semester.registration_close_date

    # The timetable and credit total cover the most recent semester the student is enrolled in.
    enrolled = [e for e in enrollments if e.status == "ENROLLED"]
    if enrolled:
        latest_semester_id = enrolled[0].course_offering.semester_id
        enrolled = [e for e in enrolled if e.course_offering.semester_id == latest_semester_id]

    return render(
        request,
        "student/my_enrollments.html",
        {
            "student": student,
            "enrollments": enrollments,
            "schedule": build_weekly_schedule(enrolled),
            "schedule_semester": enrolled[0].course_offering.semester if enrolled else None,
            "total_credits": sum(e.course_offering.course.credits for e in enrolled),
        },
    )
    
@student_required
def transcript(request):
    context = {"student": request.user.studentprofile, **transcript_summary(request.user.studentprofile)}
    return render(request, "student/transcript.html", context)


@student_required
@require_POST
def drop_course(request, offering_id):
    student = request.user.studentprofile
    # without select related djnago will do another db fectch to get the course and semester table concents when using the object
    course_offering = get_object_or_404(CourseOffering.objects.select_related("course", "semester") , id = offering_id)
    
    try:
        drop_enrollment(student, course_offering)
        messages.success(request, f"Dropped {course_offering.course.course_code} successfully")
    except EnrollmentError as e:
        messages.error(request, str(e))
        
    return redirect("my_enrollments")

@instructor_required
def instructor_dashboard(request):
    instructor = request.user.instructorprofile
    today = timezone.localdate()

    offerings = (
        CourseOffering.objects.filter(instructor=instructor, semester__end_date__gte=today)
        .select_related("course", "semester", "classroom")
        .prefetch_related(
            "meetings",
            Prefetch(
                "enrollment_set",
                queryset=Enrollment.objects.filter(status="ENROLLED")
                .select_related("student__user")
                .order_by("student__student_id"),
                to_attr="roster",
            ),
        )
        .annotate(waitlist_count=Count("enrollment", filter=Q(enrollment__status="WAITLISTED")))
        .order_by("semester__start_date", "course__course_code")
    )

    # [(semester, [offerings])] for the current and upcoming semesters, in date order.
    semesters = {}
    for offering in offerings:
        semesters.setdefault(offering.semester, []).append(offering)

    return render(
        request,
        "instructor/instructor_dashboard.html",
        {"instructor": instructor, "semesters": list(semesters.items())},
    )


ROSTER_HEADER = ["Student ID", "Last name", "First name", "Email", "Year", "Status", "Waitlist position"]


@instructor_required
def roster_csv(request, offering_id):
    offering = get_object_or_404(
        CourseOffering.objects.select_related("course"),
        id=offering_id,
        instructor=request.user.instructorprofile,
    )
    rows = Enrollment.objects.filter(course_offering=offering).select_related("student__user")
    enrolled = rows.filter(status="ENROLLED").order_by("student__student_id")
    waitlisted = rows.filter(status="WAITLISTED").order_by("waitlisted_at", "id")

    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="{offering.course.course_code}-roster.csv"'
    writer = csv.writer(response)
    writer.writerow(ROSTER_HEADER)
    for position, enrollment in [(None, e) for e in enrolled] + list(enumerate(waitlisted, start=1)):
        student, user = enrollment.student, enrollment.student.user
        writer.writerow([
            student.student_id,
            user.last_name,
            user.first_name,
            user.email,
            student.get_year_of_study_display(),
            enrollment.get_status_display(),
            position or "",
        ])
    return response
