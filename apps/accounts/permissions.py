from functools import wraps

from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied

from apps.accounts.models import User


def role_required(*allowed_roles: str):
    """Require authenticated user having one of the specified roles (or superuser)."""

    def decorator(view_func):
        @wraps(view_func)
        @login_required
        def _wrapped(request, *args, **kwargs):
            user = request.user
            if user.is_superuser or user.role in allowed_roles:
                return view_func(request, *args, **kwargs)
            raise PermissionDenied("Vous n'avez pas l'autorisation d'accéder à cette page.")

        return _wrapped

    return decorator


admin_required = role_required(User.Role.ADMIN)
hr_or_admin_required = role_required(User.Role.ADMIN, User.Role.HR_MANAGER)


class RoleRequiredMixin(LoginRequiredMixin):
    allowed_roles: tuple[str, ...] = ()

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if request.user.is_superuser or request.user.role in self.allowed_roles:
            return super().dispatch(request, *args, **kwargs)
        raise PermissionDenied("Vous n'avez pas l'autorisation d'accéder à cette page.")
