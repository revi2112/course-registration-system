from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.contrib.auth.decorators import login_required

from course_registration.models import *
from course_registration.services.enrollment_service import EnrollmentError, enroll_student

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

@login_required
def student_dashboard(request):
    semesters = Semester.objects.all().order_by("-start_date")
    student = request.user.studentprofile

    if request.method == "POST":
        semester_id = request.POST.get("semester_id")
        semester = get_object_or_404(Semester, id=semester_id)
        today = timezone.localdate()

        if not (semester.registration_open_date <= today <= semester.registration_close_date):
            messages.error(request, "Registration is not open for this semester.")
            return redirect("student_dashboard")

        return redirect("course_offering_list", semester_id=semester.id)

    return render(request, "course_registration/student_dashboard.html", {"student": student, "semesters": semesters})

@login_required
def course_offering_list(request, semester_id):
    student = request.user.studentprofile # if any related name is given in student model while binding use we can use that 
    
    semester = get_object_or_404(Semester, id = semester_id) # raises 404 if not found. semester = none
    
    today = timezone.localdate()
    if not (semester.registration_open_date <= today <= semester.registration_close_date):
        messages.error(request, "Registration is not open for this semester.")
        return redirect("student_dashboard")
 
        #prefetch is used in reverse fk or mamy to many #in djngo orm model instance = instance or id = id 
    course_offerings = CourseOffering.objects.filter(semester = semester).\
                            select_related("course", "instructor__user", "classroom").\
                            prefetch_related("meetings").\
                            order_by("course__course_code")
    
    
    active_enrollements = Enrollment.objects.filter(student = student, 
                                                    course_offering__semester = semester, status = "ENROLLED").\
                                                        values_list("course_offering_id", flat=True)
    
    context = {
        "student": student, 
        "semester": semester,
        "course_list": course_offerings,
        "active_enrollments": active_enrollements
    }

    return render(request, "course_registration/course_offering_list.html", context)    
    
@login_required                  
def enroll_in_course(request, offering_id):
    if request.method != "POST":
        return redirect("student_dashboard")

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

    return redirect("course_offering_list", semester_id=course_offering.semester.id)


@login_required    
def my_enrollments(request):
    student = request.user.studentprofile

    enrollments = (
        Enrollment.objects.filter(student=student, status="ENROLLED")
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

    return render(
        request,
        "course_registration/my_enrollments.html",
        {
            "student": student,
            "enrollments": enrollments,
        },
    )
    
@login_required
def student_registration(request, semester_id):
    semester = get_object_or_404(Semester, id=semester_id)
    return render(request, "student/student_registration.html", {"semester": semester})

@login_required
def instructor_dashboard(request):
    return render(request, "instructor/instructor_dashboard.html")