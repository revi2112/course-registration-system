from django.urls import path
from .views import *
from course_registration import views

urlpatterns = [
    path('', home, name="home"),
    #In path(), NEVER start with / — Django already assumes it.
    path('student/student_dashboard', views.student_dashboard, name = "student_dashboard"),
    path("student/register/<int:semester_id>/", views.student_registration, name="student_registration"),
    path("student/offerings/<int:offering_id>/enroll/", views.enroll_in_course, name="enroll_in_course"),
    path("student/offerings/<int:offering_id>/waitlist/", views.join_waitlist_for_course, name="join_waitlist"),
    path("student/transcript/", views.transcript, name="transcript"),
    path("student/enrollments/", views.my_enrollments, name="my_enrollments"),
    path("student/drop/<int:offering_id>/", views.drop_course, name="drop_course"),

    
    path("instructor/dashboard/", instructor_dashboard, name="instructor_dashboard"),
    path("instructor/offerings/<int:offering_id>/roster.csv", views.roster_csv, name="roster_csv"),

]
