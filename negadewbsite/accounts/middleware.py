from urllib.parse import urlencode

from django.conf import settings
from django.shortcuts import redirect
from django.urls import resolve, reverse

MFA_EXEMPT_URL_NAMES = frozenset({
    'login',
    'logout',
    'mfa_setup',
    'mfa_setup_confirm',
    'mfa_verify',
    'mfa_resend',
    'health',
    'models',
})


class MfaEnforcementMiddleware:
    """Require a completed MFA challenge before accessing any authenticated page.

    Applies to buyers, shop owners, and administrators alike. Password login
    alone never grants access to protected pages.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, 'user', None)
        if user is not None and user.is_authenticated and not request.session.get('mfa_verified'):
            path = request.path
            is_exempt = (
                path.startswith(settings.STATIC_URL)
                or path.startswith(settings.MEDIA_URL)
            )
            if not is_exempt:
                try:
                    url_name = resolve(path).url_name
                except Exception:
                    url_name = None
                if url_name not in MFA_EXEMPT_URL_NAMES:
                    from .models import MfaProfile
                    profile, _ = MfaProfile.objects.get_or_create(user=user)
                    target = 'mfa_setup' if not profile.is_enabled else 'mfa_verify'
                    next_url = request.get_full_path()
                    return redirect(f'{reverse(target)}?{urlencode({"next": next_url})}')
        return self.get_response(request)
