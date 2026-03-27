'''
EnrollmentError PrerequisiteNotMetError ScheduleConflictError AlreadyEnrolledError SectionCapacityError
'''

from course_registration.models import *
from django.db.models import F
from django.db import transaction


class EnrollmentError(Exception):
    pass

class AlreadyEnrolledError(EnrollmentError):
    pass

class PrerequisiteNotMetError(EnrollmentError):
    pass

class ScheduleConflictError(EnrollmentError):
    pass

class CapacityFullError(EnrollmentError):
    pass

class OfferingClosedError(EnrollmentError):
    pass


def check_already_enrolled(student, course_offering):
    existing = Enrollment.objects.filter(student = student, 
                                         course_offering = course_offering,
                                         status__in =["ENROLLED", "WAITLISTED"]).exists()
    
    if existing:
        raise AlreadyEnrolledError("Student is already enrolled or waitlisted for this course offering.")


def check_offering_open(course_offering):
    if course_offering.status != 'OPEN':
        raise OfferingClosedError("This course offering is not open for enrollment.")

def check_capacity(course_offering):
    if course_offering.enrolled_count >= course_offering.max_capacity:
        raise CapacityFullError("This course offering is already full.")

def check_prerequisites(student, course_offering):
    prereq_links = CoursePrerequisite.objects.filter(
        course=course_offering.course
    ).select_related("prerequisite_course")
    print(prereq_links)
    completed_course_ids = set(
        CompletedCourse.objects.filter(student=student)
        .values_list("course_id", flat=True)
    )

    missing = []

    for prereq_link in prereq_links:
        required_course = prereq_link.prerequisite_course

        if required_course.id not in completed_course_ids:
            missing.append(required_course.course_code)
    print(missing, "misssingsss")
    if missing:
        raise PrerequisiteNotMetError(
            f"Missing prerequisite(s): {', '.join(missing)}"
        )
        
def meetings_overlap(meeting1, meeting2):
    return (
        meeting1.day_of_week == meeting2.day_of_week
        and meeting1.start_time < meeting2.end_time
        and meeting2.start_time < meeting1.end_time
    )
    
def check_schedule_conflict(student, course_offering):
    course_meetings = list(course_offering.meetings.all())
    
    #in this sem
    student_active_enrollments = Enrollment.objects.filter(
                                 student = student,
                                 status = "ENROLLED",
                                 course_offering__semester = course_offering.semester).select_related("course_offering", 
                                                                                                      "course_offering__course")
    
    for enrollment in student_active_enrollments:
        existing_offering = enrollment.course_offering
        existing_meetings = list(existing_offering.meetings.all())
        
        for meeting in course_meetings:
            for ext_meeting in existing_meetings:
                if meetings_overlap(meeting, ext_meeting):
                    raise ScheduleConflictError(
                            f"Schedule conflict with {existing_offering.course.course_code}"
                        )

#Treat everything inside this function as one all-or-nothing database transaction.
@transaction.atomic
def enroll_student(student, course_offering):
    check_already_enrolled(student, course_offering)
    check_offering_open(course_offering)
    check_capacity(course_offering)
    check_prerequisites(student, course_offering)
    check_schedule_conflict(student, course_offering)

    enrollment = Enrollment.objects.create(student = student, course_offering = course_offering, status = "ENROLLED")
    
    #F() is a Django way to refer to the current value in the database. safer for concurrent updates instead of +=
    course_offering.enrolled_count = F("enrolled_count") + 1
    course_offering.save(update_fields = ["enrolled_count"])
    return enrollment

@transaction.atomic
def drop_enrollment(student, course_offering):
    enrollment = Enrollment.objects.filter(
        student=student,
        course_offering=course_offering,
        course_offering__semester = course_offering.semester,
        status="ENROLLED",
    ).first()
    
    if not enrollment:
        raise EnrollmentError("Active enrollment not found.")
    
    enrollment.status = "DROPPED"
    enrollment.save(update_fields=["status"])
    
    CourseOffering.objects.filter(id = course_offering.id, enrolled_count__gt = 0 ).update(enrolled_count=F("enrolled_count") - 1)
    
    return enrollment

#slect_related , prefetch_related