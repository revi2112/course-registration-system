from django.apps import AppConfig


class CourseRegistrationConfig(AppConfig):
    name = 'course_registration'

    def ready(self):
        from course_registration import signals  # noqa: F401  (registers receivers)
