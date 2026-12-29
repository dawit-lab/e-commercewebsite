"""Multi-factor authentication helpers (RFC 6238 TOTP + email one-time codes).

Google Authenticator / Authy / any RFC 6238 compatible app works with the
generated ``otpauth://`` URI. Email codes are delivered through Django's email
framework (Gmail SMTP when configured).
"""

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

from django.conf import settings
from django.core.mail import send_mail

TOTP_STEP_SECONDS = 30
TOTP_DIGITS = 6


def generate_totp_secret():
    """Return a fresh 160-bit Base32 secret (no padding)."""
    return base64.b32encode(secrets.token_bytes(20)).decode('ascii').rstrip('=')


def _hotp(secret, counter):
    padded = secret.upper() + '=' * (-len(secret) % 8)
    key = base64.b32decode(padded, casefold=True)
    message = struct.pack('>Q', counter)
    digest = hmac.new(key, message, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    binary = struct.unpack('>I', digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(binary % (10 ** TOTP_DIGITS)).zfill(TOTP_DIGITS)


def totp_code(secret, timestamp=None, step=TOTP_STEP_SECONDS):
    """Compute the 6-digit TOTP code for the given timestamp (default: now)."""
    counter = int((time.time() if timestamp is None else timestamp) // step)
    return _hotp(secret, counter)


def verify_totp(secret, code, window=1, step=TOTP_STEP_SECONDS):
    """Verify a 6-digit code allowing +/- ``window`` time steps for clock skew."""
    if not secret or not code or not str(code).isdigit():
        return False
    code = str(code).strip().zfill(TOTP_DIGITS)
    if len(code) != TOTP_DIGITS:
        return False
    now = time.time()
    for offset in range(-window, window + 1):
        expected = totp_code(secret, timestamp=now + offset * step, step=step)
        if hmac.compare_digest(expected, code):
            return True
    return False


def build_otpauth_uri(user, secret):
    """Build the provisioning URI consumed by Google Authenticator."""
    issuer = settings.MFA_ISSUER_NAME
    label = quote(f'{issuer}:{user.email or user.username}', safe='')
    return (
        f'otpauth://totp/{label}'
        f'?secret={secret}&issuer={quote(issuer)}'
        '&algorithm=SHA1&digits=6&period=30'
    )


def generate_email_code():
    return str(secrets.randbelow(10 ** TOTP_DIGITS)).zfill(TOTP_DIGITS)


def hash_code(code):
    return hashlib.sha256(f'{settings.SECRET_KEY}:{code}'.encode('utf-8')).hexdigest()


def send_mfa_email(user, code, purpose='login'):
    subject = (
        'Your Negade sign-in verification code'
        if purpose == 'login'
        else 'Verify your Negade account (MFA setup)'
    )
    body = (
        f'Hello {user.first_name or user.username},\n\n'
        f'Your one-time verification code is: {code}\n\n'
        f'This code expires in {settings.MFA_CODE_VALIDITY_SECONDS // 60} minutes. '
        'Do not share it with anyone.\n\n'
        'If you did not request this code, you can safely ignore this email.\n\n'
        '— Negade Marketplace'
    )
    return send_mail(
        subject=subject,
        message=body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[user.email],
        fail_silently=True,
    )
