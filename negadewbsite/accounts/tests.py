import logging
import os
import runpy
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail, signing
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from .captcha import SALT
from .models import BlockedIP, MfaProfile, SecurityEvent
from .security import block_ip, get_client_ip, unblock_ip

User = get_user_model()
TEST_IP = '203.0.113.42'


class CaptchaTests(TestCase):
    def test_captcha_image_returns_signed_svg_challenge(self):
        response = self.client.get(reverse('captcha_image'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'image/svg+xml')
        self.assertEqual(response['Cache-Control'], 'no-store, no-cache, must-revalidate, max-age=0')
        self.assertIn(b'<svg', response.content)
        answer = signing.loads(self.client.session['captcha'], salt=SALT)
        self.assertEqual(len(answer), 5)

    def test_captcha_is_required_and_single_use(self):
        self.client.get('/accounts/login/')
        self.assertContains(self.client.get('/accounts/login/'), '/captcha/')

        # Wrong CAPTCHA is rejected and logged.
        self.client.get(reverse('captcha_image'))
        user = User.objects.create_user(username='bob', password='Pass12345!')
        response = self.client.post(reverse('login'), {
            'username': 'bob', 'password': 'Pass12345!', 'captcha': 'XXXXX',
        })
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertTrue(SecurityEvent.objects.filter(event_type='captcha_failed').exists())

        # Correct CAPTCHA passes the form (login then continues to MFA setup).
        self.client.get(reverse('captcha_image'))
        answer = signing.loads(self.client.session['captcha'], salt=SALT)
        response = self.client.post(reverse('login'), {
            'username': 'bob', 'password': 'Pass12345!', 'captcha': answer.lower(),
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.session['_auth_user_id'], str(user.pk))

        # Replaying the same answer fails (challenge consumed).
        response = self.client.post(reverse('login'), {
            'username': 'bob', 'password': 'Pass12345!', 'captcha': answer,
        })
        self.assertEqual(response.status_code, 200)


@override_settings(AUTH_FAILURE_LIMIT=3)
class BlacklistAndLoggingTests(TestCase):
    def _captcha_login(self, username, password, ip=TEST_IP):
        self.client.get(reverse('captcha_image'), REMOTE_ADDR=ip)
        answer = signing.loads(self.client.session['captcha'], salt=SALT)
        return self.client.post(reverse('login'), {
            'username': username, 'password': password, 'captcha': answer,
        }, REMOTE_ADDR=ip)

    def test_repeated_failures_auto_block_ip(self):
        User.objects.create_user(username='target', password='Pass12345!')
        for _ in range(3):
            response = self._captcha_login('target', 'wrong-password')
            self.assertEqual(response.status_code, 200)

        entry = BlockedIP.objects.get(ip=TEST_IP)
        self.assertFalse(entry.is_permanent)
        self.assertIn('failed authentication', entry.reason)
        self.assertTrue(SecurityEvent.objects.filter(event_type='ip_blocked', ip=TEST_IP).exists())

        # Blocked IP cannot reach the site, but health checks still work.
        blocked = self.client.get(reverse('home'), REMOTE_ADDR=TEST_IP)
        self.assertEqual(blocked.status_code, 403)
        self.assertIn('Retry-After', blocked)
        self.assertEqual(self.client.get('/health', REMOTE_ADDR=TEST_IP).status_code, 200)
        self.assertTrue(SecurityEvent.objects.filter(event_type='blacklist_hit', ip=TEST_IP).exists())

        # Another IP is unaffected.
        self.assertEqual(self.client.get(reverse('home'), REMOTE_ADDR='198.51.100.7').status_code, 200)

    def test_permanent_block_and_unblock(self):
        block_ip(TEST_IP, reason='Spam bot', permanent=True)
        self.assertEqual(self.client.get(reverse('home'), REMOTE_ADDR=TEST_IP).status_code, 403)
        self.assertTrue(BlockedIP.objects.get(ip=TEST_IP).is_active)
        unblock_ip(TEST_IP)
        self.assertEqual(self.client.get(reverse('home'), REMOTE_ADDR=TEST_IP).status_code, 200)

    def test_manual_block_is_visible_in_control_panel_and_can_be_unblocked(self):
        admin = User.objects.create_superuser('boss', 'boss@example.com', 'Pass12345!')
        MfaProfile.objects.create(user=admin, method='email', is_enabled=True)
        self.client.force_login(admin)
        session = self.client.session
        session['mfa_verified'] = True
        session.save()

        block_ip(TEST_IP, reason='Abuse', permanent=True)
        response = self.client.get(reverse('control_panel'), REMOTE_ADDR='198.51.100.7')
        self.assertContains(response, TEST_IP)

        response = self.client.post(
            reverse('security_unblock_ip'), {'ip': TEST_IP},
            REMOTE_ADDR='198.51.100.7',
        )
        self.assertRedirects(response, reverse('control_panel'))
        self.assertFalse(BlockedIP.objects.filter(ip=TEST_IP).exists())

    def test_x_forwarded_for_uses_client_ip_and_security_log_file_exists(self):
        response = self.client.get(
            reverse('home'),
            REMOTE_ADDR='10.0.0.1',
            HTTP_X_FORWARDED_FOR=f'{TEST_IP}, 10.0.0.1',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(get_client_ip(response.wsgi_request), TEST_IP)

        file_handlers = [
            h for h in logging.getLogger('security').handlers
            if isinstance(h, logging.handlers.RotatingFileHandler)
        ]
        self.assertTrue(file_handlers)
        for handler in file_handlers:
            self.assertTrue(os.path.exists(handler.baseFilename))


class SessionSettingsTests(TestCase):
    def test_production_env_enables_secure_sessions_and_postgres(self):
        settings_path = Path(__file__).resolve().parent.parent / 'negadewbsite' / 'settings.py'
        with patch.dict(os.environ, {
            'DEBUG': 'false',
            'DJANGO_SECRET_KEY': 'test-secret-key',
            'DATABASE_URL': 'postgresql://user:pass@db.internal:5432/negade',
            'ALLOWED_HOSTS': 'example.com,.onrender.com',
        }, clear=False):
            config = runpy.run_path(str(settings_path))

        self.assertFalse(config['DEBUG'])
        self.assertEqual(config['ALLOWED_HOSTS'], ['example.com', '.onrender.com'])
        self.assertEqual(config['DATABASES']['default']['ENGINE'], 'django.db.backends.postgresql')
        self.assertEqual(config['DATABASES']['default']['NAME'], 'negade')
        self.assertEqual(config['DATABASES']['default']['HOST'], 'db.internal')
        self.assertTrue(config['SESSION_COOKIE_SECURE'])
        self.assertTrue(config['SESSION_COOKIE_HTTPONLY'])
        self.assertEqual(config['SESSION_COOKIE_SAMESITE'], 'Lax')
        self.assertTrue(config['CSRF_COOKIE_SECURE'])
        self.assertTrue(config['SECURE_SSL_REDIRECT'])
        self.assertEqual(
            config['SECURE_PROXY_SSL_HEADER'], ('HTTP_X_FORWARDED_PROTO', 'https')
        )
        self.assertEqual(
            config['SESSION_SERIALIZER'], 'django.contrib.sessions.serializers.JSONSerializer'
        )
        self.assertIn('file_security', config['LOGGING']['handlers'])

    def test_mfa_verified_session_is_required(self):
        user = User.objects.create_user('buyer', 'buyer@example.com', 'Pass12345!')
        MfaProfile.objects.create(user=user, method='email', is_enabled=True)
        self.client.force_login(user)
        response = self.client.get(reverse('control_panel'), follow=False)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('mfa_verify'), response.url)


class BootstrapCommandTests(TestCase):
    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    @patch.dict(os.environ, {
        'ADMIN_USERNAME': 'renderadmin',
        'ADMIN_EMAIL': 'admin@example.com',
        'ADMIN_PASSWORD': 'VeryStrongPass123!',
        'ADMIN_MFA_METHOD': 'email',
    })
    def test_bootstrap_creates_admin_catalogue_and_is_idempotent(self):
        call_command('bootstrap', verbosity=0)
        admin = User.objects.get(username='renderadmin')
        self.assertTrue(admin.is_superuser)
        self.assertTrue(MfaProfile.objects.get(user=admin).is_enabled)
        self.assertEqual(mail.outbox, [])
        from store.models import Category, Product
        self.assertGreaterEqual(Category.objects.count(), 6)
        self.assertGreaterEqual(Product.objects.count(), 18)

        # Re-running does not duplicate or reset the admin.
        call_command('bootstrap', verbosity=0)
        self.assertEqual(User.objects.filter(username='renderadmin').count(), 1)
