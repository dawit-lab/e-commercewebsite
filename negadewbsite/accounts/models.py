from datetime import timedelta

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from .mfa import hash_code


class UserProfile(models.Model):
    ROLE_CHOICES = [
        ('buyer', 'Buyer'),
        ('shop', 'Shop Owner'),
        ('admin', 'Administrator'),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='profile'
    )
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='buyer')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f'{self.user.username} ({self.get_role_display()})'


class MfaProfile(models.Model):
    METHOD_CHOICES = [
        ('email', 'Email (Gmail / one-time code)'),
        ('authenticator', 'Google Authenticator (TOTP app)'),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='mfa_profile'
    )
    method = models.CharField(max_length=20, choices=METHOD_CHOICES, default='email')
    totp_secret = models.CharField(max_length=64, blank=True)
    is_enabled = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'MFA for {self.user.username} ({self.get_method_display()})'


class MfaChallenge(models.Model):
    PURPOSE_CHOICES = [
        ('login', 'Login'),
        ('setup', 'MFA Setup'),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='mfa_challenges'
    )
    purpose = models.CharField(max_length=10, choices=PURPOSE_CHOICES, default='login')
    code_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    is_used = models.BooleanField(default=False)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'MFA challenge for {self.user.username} ({self.purpose})'

    @property
    def is_expired(self):
        return timezone.now() >= self.expires_at

    @property
    def is_valid(self):
        return not self.is_used and not self.is_expired and self.attempts < settings.MFA_MAX_ATTEMPTS

    def check_code(self, code):
        """Return True for a correct code; otherwise increment attempts."""
        if not self.is_valid or not code:
            return False
        self.attempts += 1
        matches = hash_code(str(code).strip()) == self.code_hash
        if matches:
            self.is_used = True
        self.save(update_fields=['attempts', 'is_used'])
        return matches

    @classmethod
    def create_for_user(cls, user, code, purpose='login'):
        cls.objects.filter(user=user, purpose=purpose, is_used=False).update(is_used=True)
        return cls.objects.create(
            user=user,
            purpose=purpose,
            code_hash=hash_code(code),
            expires_at=timezone.now() + timedelta(seconds=settings.MFA_CODE_VALIDITY_SECONDS),
        )


class Shop(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending Approval'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
    ]

    owner = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='shop'
    )
    shop_name = models.CharField(max_length=160)
    business_type = models.CharField(
        max_length=60, blank=True, help_text='e.g. Solo trader, PLC, Cooperative'
    )
    email = models.EmailField()
    phone = models.CharField(max_length=40)
    address = models.CharField(max_length=255)
    city = models.CharField(max_length=100)
    country = models.CharField(max_length=80, default='Ethiopia')
    description = models.TextField(blank=True)

    # Verification documents submitted by the shop owner for admin review.
    id_document = models.FileField(
        upload_to='shops/documents/id/',
        help_text='National ID, passport, or other government-issued ID',
    )
    trade_license = models.FileField(
        upload_to='shops/documents/license/',
        help_text='Business / trade licence issued by the relevant authority',
    )
    other_document = models.FileField(
        upload_to='shops/documents/other/', blank=True,
        help_text='Optional additional document (e.g. tax registration)',
    )

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    review_note = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='reviewed_shops',
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.shop_name} ({self.get_status_display()})'

    @property
    def is_approved(self):
        return self.status == 'approved'

    def get_absolute_url(self):
        return reverse('shop_status')

    def get_admin_review_url(self):
        return reverse('shop_review', kwargs={'pk': self.pk})


class Notification(models.Model):
    CATEGORY_CHOICES = [
        ('order', 'New Order'),
        ('shop_registration', 'Shop Registration'),
        ('shop_approval', 'Shop Approval'),
        ('payment', 'Payment Update'),
        ('system', 'System'),
    ]

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='notifications'
    )
    category = models.CharField(max_length=25, choices=CATEGORY_CHOICES, default='system')
    title = models.CharField(max_length=200)
    message = models.TextField()
    link = models.CharField(max_length=300, blank=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.title} → {self.recipient.username}'

    @property
    def is_unread(self):
        return not self.is_read


class BlockedIP(models.Model):
    """Manual or automatic IP blacklist entry."""

    ip = models.CharField(max_length=45, unique=True, db_index=True)
    reason = models.CharField(max_length=255, blank=True)
    is_permanent = models.BooleanField(default=False)
    hits = models.PositiveIntegerField(default=0)
    blocked_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    expires_at = models.DateTimeField(null=True, blank=True, db_index=True)

    class Meta:
        ordering = ['-updated_at']
        verbose_name = 'Blocked IP'
        verbose_name_plural = 'Blocked IPs'

    def __str__(self):
        scope = 'permanent' if self.is_permanent else f'until {self.expires_at}'
        return f'{self.ip} ({scope})'

    @property
    def is_active(self):
        if self.is_permanent:
            return True
        return self.expires_at is None or self.expires_at > timezone.now()


class SecurityEvent(models.Model):
    """Audit trail of authentication, CAPTCHA, and blacklist events."""

    EVENT_TYPES = [
        ('login_failed', 'Failed login'),
        ('login_success', 'Successful login'),
        ('register_failed', 'Failed registration'),
        ('register_success', 'Successful registration'),
        ('captcha_failed', 'Failed CAPTCHA'),
        ('mfa_failed', 'Failed MFA code'),
        ('mfa_success', 'Successful MFA code'),
        ('rate_limited', 'Rate limit reached'),
        ('blacklist_hit', 'Blocked IP request'),
        ('ip_blocked', 'IP added to blacklist'),
        ('ip_unblocked', 'IP removed from blacklist'),
    ]

    event_type = models.CharField(max_length=40, choices=EVENT_TYPES, db_index=True)
    ip = models.CharField(max_length=45, blank=True, db_index=True)
    username = models.CharField(max_length=150, blank=True, db_index=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='security_events',
    )
    path = models.CharField(max_length=255, blank=True)
    user_agent = models.CharField(max_length=400, blank=True)
    details = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['ip', 'event_type', 'created_at']),
        ]

    def __str__(self):
        return f'{self.get_event_type_display()} · {self.ip or "-"} · {self.username or "-"}'
