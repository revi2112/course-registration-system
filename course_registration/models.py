from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

# Create your models here.

class Department(models.Model):
    
    name = models.CharField(max_length = 100)
    code = models.CharField(max_length = 3, unique = True)
    def __str__(self):
        return self.code
    

class StudentProfile(models.Model):
    
    YEAR_CHOICES = [
        ("FR", "Freshman"), 
        ("SO", "Sophomore"), 
        ("JR", "Junior"), 
        ("SR", "Senior"), 
        ("GR", "Graduate")
    ]
    
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete= models.CASCADE)
    department = models.ForeignKey(Department, on_delete=models.PROTECT)
    student_id = models.CharField(max_length=20, unique=True)
    year_of_study = models.CharField(max_length = 2, choices = YEAR_CHOICES)
    
    def __str__(self):
        return f"{self.user.get_full_name()} ({self.student_id})"
 
class InstructorProfile(models.Model):
    
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete= models.CASCADE)
    department = models.ForeignKey(Department, on_delete=models.PROTECT)
    employee_id = models.CharField(max_length=20, unique=True)
    designation = models.CharField(max_length=100)

    def __str__(self):
        return f"{self.user.get_full_name()} ({self.employee_id})"
    

class Course(models.Model):
    title = models.CharField(max_length = 100)
    course_code = models.CharField(max_length=20, unique=True)
    description = models.TextField(blank = True)
    credits = models.PositiveIntegerField()
    department = models.ForeignKey(Department, on_delete=models.PROTECT)
    
    def __str__(self):
        return f"{self.title} ({self.course_code})"
    

# each course can have mul prereq ; CoursePrerequisite is a self-join table for Course.


class CoursePrerequisite(models.Model):
    #what ML requires rows that Ml is main course 
    #The course that requires prerequisites
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="prerequisites") #course that needs pre req
    prerequisite_course = models.ForeignKey(
        Course, on_delete = models.CASCADE, related_name = "required_for"
    ) #  where Linear Algebra is used as a prerequisite
    
    def clean(self):
        if self.course_id and self.prerequisite_course_id and creates_prerequisite_cycle(
            self.course, self.prerequisite_course
        ):
            raise ValidationError({"prerequisite_course": "This would create a prerequisite cycle."})

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition= ~models.Q(course = models.F("prerequisite_course")),
                name="course_cannot_be_its_own_prerequisite",
            ), 
            models.UniqueConstraint(
                fields=["course", "prerequisite_course"],
                name = "unique_course_prerequisite"
            ),
        ]
    


def creates_prerequisite_cycle(course, prerequisite):
    """True if `course` is already (transitively) a prerequisite of `prerequisite`."""
    seen, frontier = set(), {prerequisite.pk}
    while frontier:
        if course.pk in frontier:
            return True
        seen |= frontier
        frontier = set(
            CoursePrerequisite.objects.filter(course_id__in=frontier).values_list("prerequisite_course_id", flat=True)
        ) - seen
    return False


class Semester(models.Model):
    name = models.CharField(max_length = 100)
    start_date = models.DateField()
    end_date = models.DateField()
    registration_open_date = models.DateField()
    registration_close_date = models.DateField()
    max_credits = models.PositiveIntegerField(default=18, help_text="Most credits a student may enroll in this semester.")

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end_date__gt=models.F("start_date")),
                name="semester_ends_after_start",
            ),
            models.CheckConstraint(
                condition=models.Q(registration_open_date__lte=models.F("registration_close_date")),
                name="registration_window_ordered",
            ),
            models.CheckConstraint(
                condition=models.Q(registration_close_date__lte=models.F("end_date")),
                name="registration_closes_before_term_ends",
            ),
        ]

    def __str__(self):
        return self.name
    

class Classroom(models.Model):
    building_name = models.CharField(max_length=100)
    room_number = models.CharField(max_length=20)
    capacity = models.PositiveIntegerField()

    def __str__(self):
        return f"{self.building_name}-{self.room_number}"  
    
class CompletedCourse(models.Model):
    GRADE_CHOICES = [
        (grade, grade)
        for grade in ["A+", "A", "A-", "B+", "B", "B-", "C+", "C", "C-", "D+", "D", "D-", "F", "P", "NP", "W", "I"]
    ]

    student = models.ForeignKey(StudentProfile, on_delete=models.PROTECT)
    course = models.ForeignKey(Course, on_delete=models.PROTECT)
    semester = models.ForeignKey(Semester, on_delete = models.SET_NULL, null = True, blank = True)
    grade = models.CharField(max_length=5, choices=GRADE_CHOICES)
    completed_on = models.DateField()   
    
    def __str__(self):
        return f"{self.course.title}-{self.semester.name if self.semester else 'N/A'}"  
    
    
class CourseOffering(models.Model):
    
    STATUS_CHOICES = [
        ("OPEN", "Open"), 
        ("CLOSED", "Closed"),
        ("CANCELLED", "Cancelled")
    ]
    
    course = models.ForeignKey(Course, on_delete=models.PROTECT)
    semester = models.ForeignKey(Semester, on_delete=models.PROTECT)
    instructor = models.ForeignKey(InstructorProfile, on_delete=models.SET_NULL, null=True, blank=True)
    classroom = models.ForeignKey(Classroom, on_delete=models.SET_NULL, null=True, blank=True)
    
    max_capacity = models.PositiveIntegerField()
    enrolled_count = models.IntegerField(default=0)
    
    status = models.CharField(max_length = 10, choices= STATUS_CHOICES, default = "OPEN" )

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(enrolled_count__gte=0), name="enrolled_count_not_negative"),
        ]

    def clean(self):
        if self.classroom_id and self.max_capacity is not None and self.max_capacity > self.classroom.capacity:
            raise ValidationError(
                {"max_capacity": f"Exceeds classroom capacity ({self.classroom.capacity})."}
            )
    
    def __str__(self):
        return f"{self.course.course_code} - {self.semester.name}"
    

class Enrollment(models.Model):
    STATUS_CHOICES = [
        ("ENROLLED", "Enrolled"),
        ("WAITLISTED", "Waitlisted"),
        ("DROPPED", "Dropped"),
    ]

    student = models.ForeignKey(StudentProfile, on_delete=models.CASCADE)
    course_offering = models.ForeignKey(CourseOffering, on_delete=models.PROTECT)

    status = models.CharField(max_length=15, choices=STATUS_CHOICES)
    enrolled_at = models.DateTimeField(auto_now_add=True)
    # Queue order for WAITLISTED rows; None for any other status.
    waitlisted_at = models.DateTimeField(null=True, blank=True)
    # Set when promoted off the waitlist; cleared once the student has been told.
    promotion_unseen = models.BooleanField(default=False)
    # Set when the course was cancelled; cleared once the student has been told.
    cancellation_unseen = models.BooleanField(default=False)
    
    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields = ["student", "course_offering"],
                name="unique_student_course_offering",
            )
        ]
    
    def __str__(self):
        return f"{self.student.student_id} - {self.course_offering}"

class CourseMeeting(models.Model):
    
    DAY_CHOICES = [
        ("MON","Monday"),
        ("TUE","Tuesday"),
        ("WED","Wednesday"),
        ("THU","Thursday"),
        ("FRI","Friday"),      
    ]
    
    #oferings.meeting.all() #meeting is a set by django
    course_offering = models.ForeignKey(CourseOffering, on_delete = models.CASCADE, related_name = "meetings")
    
    day_of_week = models.CharField(max_length = 3, choices = DAY_CHOICES)
    start_time = models.TimeField()
    end_time = models.TimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end_time__gt=models.F("start_time")),
                name="meeting_ends_after_start",
            ),
        ]

    def __str__(self):
        return f"{self.course_offering} - {self.day_of_week}"
    

