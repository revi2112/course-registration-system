from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied


def _profile_required(profile_attr, before_view=None):
    def decorator(view):
        @login_required
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if not hasattr(request.user, profile_attr):
                raise PermissionDenied
            if before_view:
                before_view(request)
            return view(request, *args, **kwargs)

        return wrapper

    return decorator


def _show_promotion_notices(request):
    from course_registration.services.enrollment_service import pop_promotion_notices

    for notice in pop_promotion_notices(request.user.studentprofile):
        messages.info(request, notice)


student_required = _profile_required("studentprofile", before_view=_show_promotion_notices)
instructor_required = _profile_required("instructorprofile")
