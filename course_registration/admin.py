from django.contrib import admin
from django.utils import timezone

from .models import *
from .services.enrollment_service import fill_open_seats, recount_enrolled


def sync_offerings(offering_ids):
    """Recount seats and refill from the waitlist for each offering touched by an admin edit."""
    for offering in CourseOffering.objects.filter(pk__in=set(offering_ids)):
        recount_enrolled(offering)
        fill_open_seats(offering)

#course and course pre req, so make a class for child class and add fk of parent 
#
class CoursePrerequisiteInline(admin.TabularInline):
    model = CoursePrerequisite
    fk_name = "course" # when model 2 keys, imp to tell “Which ForeignKey connects this inline to the parent Course admin?”
    extra = 1
    #Instead of dropdown → you get search box for selecting prerequisite
    #the model admin must have search field as course title 
    autocomplete_fields = ["prerequisite_course"] #type and search kind

class CourseMeetingInline(admin.TabularInline):
    model = CourseMeeting
    extra = 1
    
@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ("code", "name")
    search_fields = ("code", "name")
    ordering = ("code",)


@admin.register(StudentProfile)
class StudentProfileAdmin(admin.ModelAdmin):
    #__ ORM lookup
    list_display = ("student_id", "user", "department", "year_of_study")
    search_fields = (
        "student_id",
        "user__username",
        "user__first_name",
        "user__last_name",
        "user__email",
        "department__name",
        "department__code",
    )
    list_filter = ("department", "year_of_study")
    autocomplete_fields = ["user", "department"]
    ordering = ("student_id",)


@admin.register(InstructorProfile)
class InstructorProfileAdmin(admin.ModelAdmin):
    list_display = ("employee_id", "user", "department", "designation")
    search_fields = (
        "employee_id",
        "designation",
        "user__username",
        "user__first_name",
        "user__last_name",
        "user__email",
        "department__name",
        "department__code",
    )
    list_filter = ("department",)
    autocomplete_fields = ["user", "department"]
    ordering = ("employee_id",)


@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    list_display = ("course_code", "title", "department", "credits")
    search_fields = ("course_code", "title", "description", "department__name", "department__code")
    list_filter = ("department", "credits")
    autocomplete_fields = ["department"]
    ordering = ("course_code",)
    inlines = [CoursePrerequisiteInline]


@admin.register(CoursePrerequisite)
class CoursePrerequisiteAdmin(admin.ModelAdmin):
    list_display = ("course", "prerequisite_course")
    search_fields = (
        "course__course_code",
        "course__title",
        "prerequisite_course__course_code",
        "prerequisite_course__title",
    )
    autocomplete_fields = ["course", "prerequisite_course"]


@admin.register(Semester)
class SemesterAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "start_date",
        "end_date",
        "registration_open_date",
        "registration_close_date",
    )
    search_fields = ("name",)
    ordering = ("-start_date",)


@admin.register(Classroom)
class ClassroomAdmin(admin.ModelAdmin):
    list_display = ("building_name", "room_number", "capacity")
    search_fields = ("building_name", "room_number")
    ordering = ("building_name", "room_number")


@admin.register(CompletedCourse)
class CompletedCourseAdmin(admin.ModelAdmin):
    list_display = ("student", "course", "semester", "grade", "completed_on")
    search_fields = (
        "student__student_id",
        "student__user__first_name",
        "student__user__last_name",
        "course__course_code",
        "course__title",
        "grade",
    )
    list_filter = ("semester", "grade", "course__department")
    autocomplete_fields = ["student", "course", "semester"]
    ordering = ("-completed_on",)


@admin.register(CourseOffering)
class CourseOfferingAdmin(admin.ModelAdmin):
    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        sync_offerings([obj.pk])

    # Maintained by the enrollment service; editing it by hand desyncs seats from real enrollments.
    readonly_fields = ("enrolled_count",)
    list_display = (
        "course",
        "semester",
        "instructor",
        "classroom",
        "max_capacity",
        "enrolled_count",
        "status",
    )
    search_fields = (
        "course__course_code",
        "course__title",
        "semester__name",
        "instructor__employee_id",
        "instructor__user__first_name",
        "instructor__user__last_name",
        "classroom__building_name",
        "classroom__room_number",
    )
    list_filter = ("status", "semester", "course__department")
    autocomplete_fields = ["course", "semester", "instructor", "classroom"]
    inlines = [CourseMeetingInline]


@admin.register(Enrollment)
class EnrollmentAdmin(admin.ModelAdmin):
    def save_model(self, request, obj, form, change):
        previous_offering_ids = list(
            Enrollment.objects.filter(pk=obj.pk).values_list("course_offering_id", flat=True)
        )
        if obj.status == "WAITLISTED" and obj.waitlisted_at is None:
            obj.waitlisted_at = timezone.now()
        super().save_model(request, obj, form, change)
        sync_offerings([obj.course_offering_id, *previous_offering_ids])

    def delete_model(self, request, obj):
        offering_id = obj.course_offering_id
        super().delete_model(request, obj)
        sync_offerings([offering_id])

    def delete_queryset(self, request, queryset):
        offering_ids = list(queryset.values_list("course_offering_id", flat=True))
        super().delete_queryset(request, queryset)
        sync_offerings(offering_ids)

    list_display = ("student", "course_offering", "status", "enrolled_at")
    search_fields = (
        "student__student_id",
        "student__user__first_name",
        "student__user__last_name",
        "course_offering__course__course_code",
        "course_offering__course__title",
    )
    list_filter = ("status", "course_offering__semester")
    autocomplete_fields = ["student", "course_offering"]
    readonly_fields = ("enrolled_at",)
    ordering = ("-enrolled_at",)


@admin.register(CourseMeeting)
class CourseMeetingAdmin(admin.ModelAdmin):
    list_display = ("course_offering", "day_of_week", "start_time", "end_time")
    search_fields = (
        "course_offering__course__course_code",
        "course_offering__course__title",
        "course_offering__semester__name",
    )
    list_filter = ("day_of_week",)
    autocomplete_fields = ["course_offering"]