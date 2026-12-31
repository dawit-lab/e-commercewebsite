"""Idempotent first-run setup for local development and Render deployments.

Runs migrations, seeds categories/products, creates the initial administrator
with MFA enabled, and applies any configured permanent IP blacklist entries.
"""

import os

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import BaseCommand

from accounts.mfa import build_otpauth_uri, generate_totp_secret
from accounts.models import MfaProfile, UserProfile
from accounts.security import block_ip, normalize_ip

User = get_user_model()


class Command(BaseCommand):
    help = 'Run migrations, seed the catalogue, create the admin account, and apply IP blocks.'

    def handle(self, *args, **options):
        call_command('migrate', interactive=False, verbosity=0)
        call_command('seed_products', verbosity=0)
        self._ensure_admin()
        self._apply_blocked_ips()
        self.stdout.write(self.style.SUCCESS('Bootstrap complete.'))

    def _ensure_admin(self):
        if User.objects.filter(is_superuser=True).exists():
            self.stdout.write('Administrator already exists; keeping credentials and MFA settings.')
            return

        username = os.environ.get('ADMIN_USERNAME', '').strip()
        password = os.environ.get('ADMIN_PASSWORD', '').strip()
        email = os.environ.get('ADMIN_EMAIL', '').strip()
        if not username or not password:
            self.stdout.write(self.style.WARNING(
                'No superuser exists. Set ADMIN_USERNAME and ADMIN_PASSWORD to create one '
                'automatically, or run: python manage.py createsuperuser'
            ))
            return

        admin = User.objects.create_superuser(
            username=username,
            email=email or 'admin@example.com',
            password=password,
        )
        UserProfile.objects.update_or_create(user=admin, defaults={'role': 'admin'})

        method = os.environ.get('ADMIN_MFA_METHOD', 'authenticator').strip().lower()
        if method not in dict(MfaProfile.METHOD_CHOICES):
            method = 'authenticator'
        secret = ''
        if method == 'authenticator':
            secret = os.environ.get('ADMIN_MFA_TOTP_SECRET', '').strip() or generate_totp_secret()
        profile, _ = MfaProfile.objects.update_or_create(
            user=admin,
            defaults={'method': method, 'totp_secret': secret, 'is_enabled': True},
        )

        if method == 'authenticator' and not os.environ.get('ADMIN_MFA_TOTP_SECRET', '').strip():
            self.stdout.write(self.style.WARNING(
                'Generated a new TOTP secret for the administrator. Add it to your authenticator '
                'app now and store it in ADMIN_MFA_TOTP_SECRET so rebuilds keep working:\n'
                f'  Provisioning URI: {build_otpauth_uri(admin, profile.totp_secret)}\n'
                f'  Secret: {profile.totp_secret}'
            ))
        elif method == 'email' and os.environ.get('EMAIL_BACKEND', '').endswith('console.EmailBackend'):
            self.stdout.write(self.style.WARNING(
                'Administrator uses email MFA but EMAIL_BACKEND is console: verification codes '
                'will only appear in the application logs. Configure SMTP_* for real email delivery.'
            ))
        self.stdout.write(self.style.SUCCESS(f'Created superuser "{username}" with {method} MFA.'))

    def _apply_blocked_ips(self):
        raw = os.environ.get('INITIAL_BLOCKED_IPS', '')
        for item in raw.split(','):
            ip = normalize_ip(item)
            if ip:
                block_ip(ip, reason='Configured by administrator', permanent=True)
