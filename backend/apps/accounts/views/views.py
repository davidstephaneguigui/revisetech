from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect

from apps.accounts.decorators import primary_space


@login_required
def dashboard_redirect(request):
    """
    Redirects users to their specific dashboard based on their group.
    """
    user = request.user

    if user.is_superuser:
        return redirect('admin:index')

    return redirect(primary_space(user))
