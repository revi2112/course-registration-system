from django.urls import path
from .views import *

urlpatterns = [
    path('', home, name="home"),
    #In path(), NEVER start with / — Django already assumes it.
    path('student/student_dashboard', student_dashboard, name = "student_dashboard"),
    path("instructor/dashboard/", instructor_dashboard, name="instructor_dashboard"),
    path("student/register/<int:semester_id>/", student_registration, name="student_registration"),

    

]
