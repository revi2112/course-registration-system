from decimal import ROUND_HALF_UP, Decimal

from course_registration.models import CompletedCourse
from course_registration.services.enrollment_service import FAILING_GRADES

GRADE_POINTS = {
    "A": Decimal("4.0"),
    "A-": Decimal("3.7"),
    "B+": Decimal("3.3"),
    "B": Decimal("3.0"),
    "B-": Decimal("2.7"),
    "C+": Decimal("2.3"),
    "C": Decimal("2.0"),
    "C-": Decimal("1.7"),
    "D+": Decimal("1.3"),
    "D": Decimal("1.0"),
    "F": Decimal("0.0"),
}


def transcript_summary(student):
    """Completed courses, credits earned (non-failing grades) and credit-weighted GPA (None if no GPA grades)."""
    records = list(
        CompletedCourse.objects.filter(student=student)
        .select_related("course", "semester")
        .order_by("-completed_on", "course__course_code")
    )
    credits_earned = 0
    quality_points = Decimal("0")
    gpa_credits = 0
    for record in records:
        grade = record.grade.strip().upper()
        credits = record.course.credits
        if grade not in FAILING_GRADES:
            credits_earned += credits
        if grade in GRADE_POINTS:
            quality_points += GRADE_POINTS[grade] * credits
            gpa_credits += credits

    gpa = None
    if gpa_credits:
        gpa = (quality_points / gpa_credits).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return {"records": records, "credits_earned": credits_earned, "gpa": gpa}
