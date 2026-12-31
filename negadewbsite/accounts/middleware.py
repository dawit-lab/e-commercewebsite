import logging
from urllib.parse import urlencode

from django.conf import settings
from django.db import OperationalError, ProgrammingError
from django.http import HttpResponseForbidden
from django.shortcuts import redirect
from django.urls import resolve, reverse

from .security import get_client_ip, is_ip_blocked, log_security_event

MFA_EXEMPT_URL_NAMES = frozenset({
    'login',
    'login_short',
    'admin_login',
    'logout',
    'mfa_setup',
    'mfa_setup_confirm',
    'mfa_verify',
    'mfa_resend',
    'captcha_image',
    'health',
    'models',
})


class SecurityBlocklistMiddleware:
    """Reject requests from blacklisted IPs before they reach any view."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path
        if path.startswith(settings.STATIC_URL) or path.startswith(settings.MEDIA_URL):
            return self.get_response(request)
        if any(path.rstrip('/') == exempt.rstrip('/') for exempt in settings.BLACKLIST_EXEMPT_PATHS):
            return self.get_response(request)

        try:
            ip = get_client_ip(request)
            blocked = is_ip_blocked(ip)
        except (OperationalError, ProgrammingError):
            # Fail open while migrations are still running.
            return self.get_response(request)

        if blocked:
            log_security_event(
                'blacklist_hit', request=request,
                details=f'Rejected request from blacklisted IP {ip} ({blocked.reason or "blocked"})',
                level=logging.WARNING,
            )
            response = HttpResponseForbidden(
                'Access denied: this IP address has been blocked because of '
                'too many suspicious or failed attempts. Please try again later '
                'or contact the site administrator.'
            )
            if blocked.expires_at:
                from django.utils import timezone
                retry_after = max(1, int((blocked.expires_at - timezone.now()).total_seconds()))
                response['Retry-After'] = str(retry_after)
            return response
        return self.get_response(request)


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
