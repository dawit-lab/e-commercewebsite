"""IP identification, security event logging, rate limiting, and IP blacklisting."""

import ipaddress
import logging
import time
from datetime import timedelta

from django.conf import settings
from django.db.models import F, Q
from django.utils import timezone

from .models import BlockedIP, SecurityEvent

security_logger = logging.getLogger('security')

FAILURE_EVENTS = (
    'login_failed', 'register_failed', 'captcha_failed', 'mfa_failed',
)
SUCCESS_EVENTS = (
    'login_success', 'register_success', 'mfa_success',
)

_last_prune = 0.0


def normalize_ip(value):
    """Return a clean IP string or None for junk headers."""
    if not value:
        return None
    value = str(value).strip()
    # Strip an optional port (e.g. "1.2.3.4:5678").
    if value.startswith('['):
        value = value.split(']', 1)[0].lstrip('[')
    elif value.count(':') == 1:
        value = value.split(':', 1)[0]
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        return None


def get_client_ip(request):
    """Resolve the visitor IP, honouring X-Forwarded-For when behind Render's proxy."""
    if settings.TRUST_X_FORWARDED_FOR:
        forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
        for candidate in forwarded.split(','):
            ip = normalize_ip(candidate)
            if ip:
                return ip
    remote = request.META.get('REMOTE_ADDR', '')
    return normalize_ip(remote) or (remote[:45] or 'unknown')


def prune_old_events(force=False):
    """Keep the security tables bounded (runs at most once an hour)."""
    global _last_prune
    now_ts = time.monotonic()
    if not force and now_ts - _last_prune < 3600:
        return
    _last_prune = now_ts
    cutoff = timezone.now() - timedelta(days=settings.SECURITY_LOG_RETENTION_DAYS)
    SecurityEvent.objects.filter(created_at__lt=cutoff).delete()
    BlockedIP.objects.filter(
        is_permanent=False, expires_at__lt=cutoff
    ).delete()


def log_security_event(event_type, request=None, username='', user=None, details='', level=logging.INFO):
    """Write a security event both to logs/security.log and the database."""
    ip = get_client_ip(request) if request is not None else ''
    user_agent = (request.META.get('HTTP_USER_AGENT', '')[:400] if request is not None else '')
    path = (request.path[:255] if request is not None else '')
    label = username or (user.username if user is not None and getattr(user, 'username', None) else '')

    security_logger.log(
        level,
        details or event_type,
        extra={
            'ip': ip or '-',
            'user': label or '-',
            'event': event_type,
        },
    )
    try:
        SecurityEvent.objects.create(
            event_type=event_type,
            ip=ip,
            username=label[:150],
            user=user if user is not None and getattr(user, 'is_authenticated', False) else None,
            path=path,
            user_agent=user_agent,
            details=details[:2000],
        )
        prune_old_events()
    except Exception:
        # Security logging must never take down a login or a storefront page.
        security_logger.exception('Could not persist security event')


def is_ip_blocked(ip):
    """Return the active BlockedIP entry for ``ip``, or None."""
    if not ip or ip == 'unknown':
        return None
    now = timezone.now()
    return BlockedIP.objects.filter(ip=ip).filter(
        Q(is_permanent=True) | Q(expires_at__isnull=True) | Q(expires_at__gt=now)
    ).first()


def block_ip(ip, reason='', minutes=None, permanent=False, request=None, username=''):
    """Add or extend an IP blacklist entry and record the event."""
    if not ip or ip == 'unknown':
        return None
    now = timezone.now()
    expires_at = None if permanent else now + timedelta(
        minutes=settings.AUTH_BAN_MINUTES if minutes is None else minutes
    )
    entry, created = BlockedIP.objects.get_or_create(
        ip=ip,
        defaults={
            'reason': reason[:255],
            'is_permanent': permanent,
            'expires_at': expires_at,
            'hits': 1,
        },
    )
    if not created:
        entry.reason = reason[:255] or entry.reason
        entry.is_permanent = entry.is_permanent or permanent
        if entry.is_permanent:
            entry.expires_at = None
        elif expires_at and (entry.expires_at is None or entry.expires_at < expires_at):
            entry.expires_at = expires_at
        BlockedIP.objects.filter(pk=entry.pk).update(hits=F('hits') + 1)
    log_security_event(
        'ip_blocked', request=request, username=username,
        details=f'Blocked IP {ip}: {reason or "manual block"}',
        level=logging.WARNING,
    )
    return entry


def unblock_ip(ip, request=None, username='', permanent_only=False):
    """Remove an IP from the blacklist."""
    qs = BlockedIP.objects.filter(ip=ip)
    if permanent_only:
        qs = qs.filter(is_permanent=True)
    deleted, _ = qs.delete()
    if deleted:
        log_security_event(
            'ip_unblocked', request=request, username=username,
            details=f'Unblocked IP {ip}',
        )
    return deleted


def _recent_failure_count(ip):
    window_start = timezone.now() - timedelta(minutes=settings.AUTH_FAILURE_WINDOW_MINUTES)
    last_success = SecurityEvent.objects.filter(
        ip=ip, event_type__in=SUCCESS_EVENTS
    ).order_by('-created_at').first()
    failures = SecurityEvent.objects.filter(
        ip=ip, event_type__in=FAILURE_EVENTS, created_at__gte=window_start
    )
    if last_success:
        failures = failures.filter(created_at__gt=last_success.created_at)
    return failures.count()


def is_rate_limited(ip, request=None, username=''):
    """Block an IP that exceeded the authentication failure threshold."""
    blocked = is_ip_blocked(ip)
    if blocked:
        return True
    if not ip or ip == 'unknown':
        return False
    failures = _recent_failure_count(ip)
    if failures >= settings.AUTH_FAILURE_LIMIT:
        block_ip(
            ip,
            reason=f'Too many failed authentication attempts ({failures} in '
                   f'{settings.AUTH_FAILURE_WINDOW_MINUTES} min)',
            request=request,
            username=username,
        )
        log_security_event(
            'rate_limited', request=request, username=username,
            details=f'Rate limit reached for {ip} after {failures} failures',
            level=logging.WARNING,
        )
        return True
    return False


def record_failed_auth(request, username='', event_type='login_failed', details='', user=None):
    """Log a failed auth attempt and auto-blacklist the IP when the limit is hit."""
    ip = get_client_ip(request)
    log_security_event(
        event_type, request=request, username=username, user=user,
        details=details or f'Failed {event_type.replace("_", " ")} for {username or "unknown user"}',
        level=logging.WARNING,
    )
    return is_rate_limited(ip, request=request, username=username)


def record_successful_auth(request, username='', user=None, event_type='login_success'):
    log_security_event(
        event_type, request=request, username=username, user=user,
        details=f'Successful {event_type.replace("_", " ")} for {username}',
    )
