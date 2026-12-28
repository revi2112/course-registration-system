from django.db.models.signals import post_delete
from django.dispatch import receiver

from course_registration.models import Enrollment
from course_registration.services.enrollment_service import sync_offerings


@receiver(post_delete, sender=Enrollment)
def resync_after_enrollment_delete(sender, instance, **kwargs):
    """Any deleted enrollment (admin, bulk, or cascaded from a deleted student) frees its seat."""
    sync_offerings([instance.course_offering_id])
