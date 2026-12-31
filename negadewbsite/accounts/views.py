from io import BytesIO

import qrcode
import qrcode.image.svg
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth.decorators import login_required, user_passes_test
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from store.forms import ProductForm, StyledAuthenticationForm
from store.models import Order, Product

from .captcha import captcha_image
from .forms import MfaCodeForm, MfaMethodForm, ShopRegistrationForm, ShopReviewForm
from .security import record_failed_auth, record_successful_auth, unblock_ip
from .mfa import (
    build_otpauth_uri,
    generate_email_code,
    generate_totp_secret,
    send_mfa_email,
    verify_totp,
)
from .models import (
    BlockedIP, MfaChallenge, MfaProfile, Notification, SecurityEvent, Shop, UserProfile,
)
from .services import (
    create_notification,
    get_admin_emails,
    notify_admins,
    notify_payment_status,
    notify_shop_decision,
    notify_shop_registration,
)

User = get_user_model()


def _is_admin(user):
    return user.is_authenticated and (user.is_superuser or user.is_staff)


def _safe_next(request):
    candidate = request.POST.get('next') or request.GET.get('next') or request.session.get('mfa_next')
    if candidate and candidate.startswith('/') and not candidate.startswith('//'):
        return candidate
    return ''


def _is_admin_target(url):
    return bool(url) and (url.startswith('/admin/') or url.startswith('/django-admin/'))


def _auth_base_template(request):
    return 'admin_ui/base_auth.html' if _is_admin_target(_safe_next(request)) else 'base.html'


def _complete_mfa(request):
    request.session['mfa_verified'] = True
    request.session.pop('mfa_setup_method', None)
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    if request.user.is_superuser:
        profile.role = 'admin'
        profile.save(update_fields=['role'])


def _consume_next(request):
    target = _safe_next(request) or 'home'
    request.session.pop('mfa_next', None)
    return target


def _issue_email_challenge(user, purpose):
    code = generate_email_code()
    challenge = MfaChallenge.create_for_user(user, code, purpose=purpose)
    send_mfa_email(user, code, purpose=purpose)
    return challenge


def _get_valid_challenge(user, purpose):
    challenge = MfaChallenge.objects.filter(
        user=user, purpose=purpose, is_used=False
    ).order_by('-created_at').first()
    if not challenge or not challenge.is_valid:
        challenge = _issue_email_challenge(user, purpose)
    return challenge


def _qr_svg(uri):
    image = qrcode.make(uri, image_factory=qrcode.image.svg.SvgPathImage)
    buffer = BytesIO()
    image.save(buffer)
    return buffer.getvalue().decode('utf-8')


def login_view(request, admin_mode=False):
    """Password + CAPTCHA step; every successful login must then complete MFA."""
    target = _safe_next(request)
    if admin_mode and not target:
        target = '/admin/'
    if request.user.is_authenticated and request.session.get('mfa_verified'):
        return redirect(target or 'home')

    form = StyledAuthenticationForm(request, data=request.POST or None)
    if request.method == 'POST':
        username = request.POST.get('username', '')[:150]
        if form.is_valid():
            user = form.get_user()
            if admin_mode and not (user.is_superuser or user.is_staff):
                form.add_error(None, 'This sign-in page is restricted to administrators.')
                record_failed_auth(
                    request, username=username, event_type='login_failed',
                    details=f'Non-admin attempted admin login as {username}',
                )
            else:
                record_successful_auth(request, username=user.username, user=user)
                login(request, user)
                request.session['mfa_verified'] = False
                request.session['mfa_next'] = target

                profile, _ = MfaProfile.objects.get_or_create(user=user)
                if not profile.is_enabled:
                    messages.info(request, 'Set up multi-factor authentication to secure your account.')
                    return redirect('mfa_setup')
                if profile.method == 'email':
                    _issue_email_challenge(user, 'login')
                return redirect('mfa_verify')

        event_type = 'captcha_failed' if 'captcha' in form.errors else 'login_failed'
        record_failed_auth(
            request, username=username, event_type=event_type,
            details=f'Failed login for {username or "unknown user"}',
        )

    template = 'admin_ui/login.html' if (admin_mode or _is_admin_target(target)) else 'registration/login.html'
    return render(request, template, {
        'form': form,
        'next': target,
        'base_template': _auth_base_template(request),
    })


def admin_login_view(request):
    """Dedicated administrator sign-in page with its own interface."""
    return login_view(request, admin_mode=True)


@login_required
def mfa_setup(request):
    """First-time MFA enrollment (email OTP or Google Authenticator)."""
    profile, _ = MfaProfile.objects.get_or_create(user=request.user)
    if request.session.get('mfa_verified') or profile.is_enabled:
        return redirect(_consume_next(request))

    form = MfaMethodForm(request.POST or None, initial={'method': profile.method})
    if request.method == 'POST' and form.is_valid():
        method = form.cleaned_data['method']
        profile.method = method
        profile.is_enabled = False
        if method == 'authenticator':
            profile.totp_secret = generate_totp_secret()
        else:
            profile.totp_secret = ''
        profile.save()
        request.session['mfa_setup_method'] = method
        if method == 'email':
            _issue_email_challenge(request.user, 'setup')
        return redirect('mfa_setup_confirm')

    return render(request, 'accounts/mfa_setup.html', {
        'form': form,
        'profile': profile,
        'base_template': _auth_base_template(request),
    })


@login_required
def mfa_setup_confirm(request):
    """Confirm the first MFA code to activate the chosen authenticator."""
    profile, _ = MfaProfile.objects.get_or_create(user=request.user)
    if request.session.get('mfa_verified') or profile.is_enabled:
        return redirect(_consume_next(request))

    method = request.session.get('mfa_setup_method') or profile.method
    if method not in dict(MfaProfile.METHOD_CHOICES):
        return redirect('mfa_setup')

    if method == 'authenticator' and not profile.totp_secret:
        profile.totp_secret = generate_totp_secret()
        profile.save(update_fields=['totp_secret'])

    challenge = _get_valid_challenge(request.user, 'setup') if method == 'email' else None
    form = MfaCodeForm(request.POST or None)

    if request.method == 'POST' and form.is_valid():
        code = form.cleaned_data['code']
        verified = (
            challenge.check_code(code)
            if method == 'email'
            else verify_totp(profile.totp_secret, code)
        )
        if verified:
            profile.method = method
            profile.is_enabled = True
            if method == 'email':
                profile.totp_secret = ''
            profile.save()
            _complete_mfa(request)
            record_successful_auth(
                request, username=request.user.username, user=request.user, event_type='mfa_success',
            )
            messages.success(request, 'Multi-factor authentication is now enabled on your account.')
            return redirect(_consume_next(request))
        record_failed_auth(
            request, username=request.user.username, user=request.user, event_type='mfa_failed',
            details='Invalid MFA setup code',
        )
        form.add_error('code', 'Invalid or expired verification code. Please try again.')

    otpauth_uri = build_otpauth_uri(request.user, profile.totp_secret) if method == 'authenticator' else None
    return render(request, 'accounts/mfa_setup_confirm.html', {
        'form': form,
        'method': method,
        'secret': profile.totp_secret if method == 'authenticator' else '',
        'otpauth_uri': otpauth_uri,
        'qr_svg': _qr_svg(otpauth_uri) if otpauth_uri else None,
        'challenge': challenge,
        'user_email': request.user.email,
        'base_template': _auth_base_template(request),
    })


@login_required
def mfa_verify(request):
    """Second login step: email one-time code or Google Authenticator TOTP."""
    profile, _ = MfaProfile.objects.get_or_create(user=request.user)
    if request.session.get('mfa_verified'):
        return redirect(_consume_next(request))
    if not profile.is_enabled:
        return redirect('mfa_setup')

    is_email = profile.method == 'email'
    challenge = _get_valid_challenge(request.user, 'login') if is_email else None
    form = MfaCodeForm(request.POST or None)

    if request.method == 'POST' and form.is_valid():
        code = form.cleaned_data['code']
        verified = (
            challenge.check_code(code)
            if is_email
            else verify_totp(profile.totp_secret, code)
        )
        if verified:
            _complete_mfa(request)
            record_successful_auth(
                request, username=request.user.username, user=request.user, event_type='mfa_success',
            )
            return redirect(_consume_next(request))
        record_failed_auth(
            request, username=request.user.username, user=request.user, event_type='mfa_failed',
            details='Invalid MFA login code',
        )
        form.add_error('code', 'That code is incorrect or expired. Request a new code if needed.')

    return render(request, 'accounts/mfa_verify.html', {
        'form': form,
        'method': profile.method,
        'challenge': challenge,
        'user_email': request.user.email,
        'base_template': _auth_base_template(request),
    })


@require_POST
@login_required
def mfa_resend(request):
    profile, _ = MfaProfile.objects.get_or_create(user=request.user)
    if not profile.is_enabled and profile.method == 'email':
        _issue_email_challenge(request.user, 'setup')
        messages.info(request, 'A fresh setup code has been emailed to you.')
        return redirect('mfa_setup_confirm')
    if profile.is_enabled and profile.method == 'email':
        _issue_email_challenge(request.user, 'login')
        messages.info(request, 'A fresh verification code has been emailed to you.')
    return redirect('mfa_verify')


@login_required
def shop_register(request):
    """Shop owners submit business details and verification documents for admin approval."""
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    if profile.role == 'admin' and not hasattr(request.user, 'shop'):
        pass  # Administrators may also register a shop if desired.
    if hasattr(request.user, 'shop'):
        return redirect('shop_status')

    form = ShopRegistrationForm(request.POST or None, request.FILES or None)
    if request.method == 'POST' and form.is_valid():
        shop = form.save(commit=False)
        shop.owner = request.user
        if not shop.email:
            shop.email = request.user.email
        shop.save()
        if profile.role != 'admin':
            profile.role = 'shop'
            profile.save(update_fields=['role'])
        notify_shop_registration(shop)
        messages.success(
            request,
            'Registration submitted. An administrator will review your ID and trade licence '
            'and email you the decision.',
        )
        return redirect('shop_status')

    return render(request, 'accounts/shop_register.html', {
        'form': form,
        'bank_details': {
            'bank': settings.PAYMENT_BANK_NAME,
            'account_name': settings.PAYMENT_BANK_ACCOUNT_NAME,
            'account_number': settings.PAYMENT_BANK_ACCOUNT_NUMBER,
            'telebirr': settings.PAYMENT_TELEBIRR_NUMBER,
        },
    })


@login_required
def shop_status(request):
    shop = getattr(request.user, 'shop', None)
    if not shop:
        return redirect('shop_register')
    return render(request, 'accounts/shop_status.html', {'shop': shop})


@login_required
def shop_dashboard(request):
    shop = getattr(request.user, 'shop', None)
    if not shop or not shop.is_approved:
        messages.warning(request, 'Your shop must be approved by an administrator first.')
        return redirect('shop_status')
    products = Product.objects.filter(shop=shop).select_related('category')
    return render(request, 'accounts/shop_dashboard.html', {
        'shop': shop, 'products': products,
    })


@login_required
def shop_product_form(request, product_id=None):
    shop = getattr(request.user, 'shop', None)
    if not shop or not shop.is_approved:
        messages.warning(request, 'Your shop must be approved by an administrator first.')
        return redirect('shop_status')
    product = None
    if product_id:
        product = get_object_or_404(Product, pk=product_id, shop=shop)
    form = ProductForm(request.POST or None, request.FILES or None, instance=product)
    if request.method == 'POST' and form.is_valid():
        saved = form.save(commit=False)
        saved.shop = shop
        saved.save()
        messages.success(request, f'"{saved.name}" saved.')
        return redirect('shop_dashboard')
    return render(request, 'accounts/shop_product_form.html', {
        'form': form, 'product': product, 'shop': shop,
    })


@require_POST
@login_required
def shop_product_delete(request, product_id):
    shop = getattr(request.user, 'shop', None)
    if not shop or not shop.is_approved:
        return redirect('shop_status')
    product = get_object_or_404(Product, pk=product_id, shop=shop)
    name = product.name
    product.delete()
    messages.success(request, f'Deleted "{name}".')
    return redirect('shop_dashboard')


@login_required
def notifications_list(request):
    notifications = request.user.notifications.all()
    return render(request, 'accounts/notifications.html', {
        'notifications': notifications,
    })


@require_POST
@login_required
def notification_mark_read(request, pk):
    notification = get_object_or_404(Notification, pk=pk)
    if notification.recipient == request.user or _is_admin(request.user):
        notification.is_read = True
        notification.save(update_fields=['is_read'])
    return redirect('notifications_list')


@login_required
@user_passes_test(_is_admin)
def control_panel(request):
    """Administrator dashboard for approvals, payments, orders, and security."""
    pending_shops = Shop.objects.filter(status='pending').select_related('owner')
    pending_payments = Order.objects.filter(
        payment__status='pending'
    ).select_related('user', 'payment').order_by('-created_at')
    recent_orders = Order.objects.all().select_related('user', 'payment').order_by('-created_at')[:20]
    return render(request, 'accounts/control_panel.html', {
        'pending_shops': pending_shops,
        'pending_payments': pending_payments,
        'recent_orders': recent_orders,
        'blocked_ips': BlockedIP.objects.all()[:20],
        'blocked_ip_count': BlockedIP.objects.count(),
        'recent_security_events': SecurityEvent.objects.all()[:15],
        'unread_notifications': request.user.notifications.filter(is_read=False).count(),
        'admin_emails': get_admin_emails(),
        'review_form': ShopReviewForm(),
    })


@require_POST
@login_required
@user_passes_test(_is_admin)
def security_unblock_ip(request):
    """Release an IP from the blacklist (permanent entries require explicit action)."""
    ip = request.POST.get('ip', '').strip()
    if ip:
        unblock_ip(ip, request=request, username=request.user.username)
        messages.success(request, f'{ip} has been removed from the blacklist.')
    next_url = request.POST.get('next', '')
    if next_url.startswith('/') and not next_url.startswith('//'):
        return redirect(next_url)
    return redirect('control_panel')


@require_POST
@login_required
@user_passes_test(_is_admin)
def shop_review(request, pk):
    shop = get_object_or_404(Shop, pk=pk)
    form = ShopReviewForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Invalid review decision.')
        return redirect('control_panel')
    decision = form.cleaned_data['decision']
    if decision == 'approved' and (not shop.id_document or not shop.trade_license):
        messages.error(request, 'Cannot approve a shop without ID and trade licence documents.')
        return redirect('control_panel')
    shop.status = decision
    shop.review_note = form.cleaned_data['review_note']
    shop.reviewed_by = request.user
    from django.utils import timezone
    shop.reviewed_at = timezone.now()
    shop.save()
    if decision == 'approved':
        profile, _ = UserProfile.objects.get_or_create(user=shop.owner)
        profile.role = 'shop'
        profile.save(update_fields=['role'])
    notify_shop_decision(shop)
    messages.success(request, f'{shop.shop_name} has been {decision}.')
    return redirect('control_panel')


@require_POST
@login_required
@user_passes_test(_is_admin)
def payment_review(request, pk):
    order = get_object_or_404(Order, pk=pk)
    payment = getattr(order, 'payment', None)
    if not payment:
        messages.error(request, 'No payment record found for this order.')
        return redirect('control_panel')
    decision = request.POST.get('decision')
    if decision not in ('verified', 'rejected'):
        messages.error(request, 'Invalid payment decision.')
        return redirect('control_panel')
    payment.status = decision
    payment.note = request.POST.get('note', '').strip()
    payment.verified_by = request.user
    from django.utils import timezone
    payment.verified_at = timezone.now()
    payment.save()
    if decision == 'verified' and order.status == 'awaiting_payment':
        order.status = 'processing'
        order.save(update_fields=['status'])
    notify_payment_status(payment)
    messages.success(request, f'Payment for order #{order.pk} marked {decision}.')
    next_url = request.POST.get('next', '')
    if next_url.startswith('/') and not next_url.startswith('//'):
        return redirect(next_url)
    return redirect('control_panel')


@require_POST
@login_required
@user_passes_test(_is_admin)
def order_status_update(request, pk):
    order = get_object_or_404(Order, pk=pk)
    status = request.POST.get('status')
    valid_statuses = dict(Order.STATUS_CHOICES)
    if status not in valid_statuses:
        messages.error(request, 'Invalid order status.')
        return redirect('control_panel')
    order.status = status
    order.save(update_fields=['status'])
    title = f'Order #{order.pk} is now {valid_statuses[status]}'
    message = f'The status of your order #{order.pk} has been updated to {valid_statuses[status]}.'
    create_notification(
        order.user, category='order', title=title, message=message,
        link=f'/orders/{order.pk}/',
        email_template='accounts/emails/notification.txt',
        email_subject=f'[Negade] {title}',
    )
    notify_admins(
        category='order', title=title,
        message=f'Order #{order.pk} status set to {status} by {request.user.username}.',
        link=reverse('admin:store_order_change', args=[order.pk]),
        email_template='accounts/emails/notification.txt',
    )
    messages.success(request, title)
    next_url = request.POST.get('next', '')
    if next_url.startswith('/') and not next_url.startswith('//'):
        return redirect(next_url)
    return redirect('control_panel')
