from django.shortcuts import get_object_or_404, render, redirect
from django.contrib.auth.decorators import login_required

from course_registration.models import Semester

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
    print(semesters)
    print(request.method)
    if request.method == "POST":
        semester_id = request.POST.get("semester_id")
        if semester_id:
            #redirect() does not take request as first argument. no /smtg it takes as char %2f in url
            return redirect("student_registration", semester_id = semester_id)
    return render(request, "student/student_dashboard.html", {"semesters": semesters})

@login_required
def student_registration(request, semester_id):
    semester = get_object_or_404(Semester, id=semester_id)
    return render(request, "student/student_registration.html", {"semester": semester})

@login_required
def instructor_dashboard(request):
    return render(request, "instructor/instructor_dashboard.html")