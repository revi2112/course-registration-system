from course_registration.models import CourseMeeting


def build_weekly_schedule(enrollments):
    """[(day label, meetings sorted by start time)] for MON..FRI, from ENROLLED enrollments only."""
    by_day = {code: [] for code, _ in CourseMeeting.DAY_CHOICES}
    for enrollment in enrollments:
        if enrollment.status != "ENROLLED":
            continue
        for meeting in enrollment.course_offering.meetings.all():
            by_day[meeting.day_of_week].append(meeting)
    return [
        (label, sorted(by_day[code], key=lambda m: m.start_time))
        for code, label in CourseMeeting.DAY_CHOICES
    ]
