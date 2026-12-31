"""Views for the standalone Negade administrator interface (/admin/)."""

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required, user_passes_test
from django.core.exceptions import ValidationError
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from store.models import Category, Order, Payment, Product

from .admin_forms import (
    AdminCategoryForm,
    AdminIpBlockForm,
    AdminNotificationForm,
    AdminProductForm,
    AdminUserCreateForm,
    AdminUserEditForm,
)
from .models import BlockedIP, Notification, SecurityEvent, Shop, UserProfile
from .security import block_ip
from .services import create_notification
from .views import _is_admin

User = get_user_model()

ADMIN_NAV = [
    ('dashboard', 'Overview', 'admin_ui:dashboard', 'grid'),
    ('shops', 'Shops & Approvals', 'admin_ui:shops', 'shop'),
    ('payments', 'Payments', 'admin_ui:payments', 'card'),
    ('orders', 'Orders', 'admin_ui:orders', 'cart'),
    ('products', 'Products', 'admin_ui:products', 'box'),
    ('categories', 'Categories', 'admin_ui:categories', 'tag'),
    ('users', 'Users', 'admin_ui:users', 'user'),
    ('notifications', 'Notifications', 'admin_ui:notifications', 'bell'),
    ('security', 'Security', 'admin_ui:security', 'shield'),
]


def _admin_render(request, template, active, **extra):
    context = {
        'admin_nav': ADMIN_NAV,
        'admin_active': active,
        'unread_notifications': request.user.notifications.filter(is_read=False).count(),
    }
    context.update(extra)
    return render(request, f'admin_ui/{template}', context)


def _admin_required(view):
    return login_required(user_passes_test(_is_admin)(view))


@_admin_required
def dashboard(request):
    orders = Order.objects.select_related('user', 'payment')
    revenue = orders.exclude(status='cancelled').aggregate(total=Sum('total_amount'))['total'] or 0
    pending_shops = Shop.objects.filter(status='pending').select_related('owner')
    pending_payments = Order.objects.filter(payment__status='pending').select_related('user', 'payment')
    return _admin_render(request, 'dashboard.html', 'dashboard',
        stats={
            'revenue': revenue,
            'orders': orders.count(),
            'products': Product.objects.count(),
            'categories': Category.objects.count(),
            'shops': Shop.objects.count(),
            'pending_shops': pending_shops.count(),
            'pending_payments': pending_payments.count(),
            'users': User.objects.count(),
            'blocked_ips': BlockedIP.objects.count(),
            'unread_notifications': request.user.notifications.filter(is_read=False).count(),
        },
        pending_shops=pending_shops[:8],
        pending_payments=pending_payments[:8],
        recent_orders=orders[:10],
        recent_events=SecurityEvent.objects.all()[:8],
    )


@_admin_required
def shops(request):
    status = request.GET.get('status', '')
    all_shops = Shop.objects.select_related('owner', 'reviewed_by').order_by('-created_at')
    if status in dict(Shop.STATUS_CHOICES):
        all_shops = all_shops.filter(status=status)
    return _admin_render(request, 'shops.html', 'shops',
        shops=all_shops[:100],
        status_filter=status,
        status_choices=Shop.STATUS_CHOICES,
        pending_count=Shop.objects.filter(status='pending').count(),
        review_form=None,
    )


@_admin_required
def payments(request):
    status = request.GET.get('status', '')
    all_payments = Payment.objects.select_related('order', 'order__user', 'verified_by').order_by('-created_at')
    if status in dict(Payment.STATUS_CHOICES):
        all_payments = all_payments.filter(status=status)
    return _admin_render(request, 'payments.html', 'payments',
        payments=all_payments[:100],
        status_filter=status,
        status_choices=Payment.STATUS_CHOICES,
        pending_count=Payment.objects.filter(status='pending').count(),
    )


@_admin_required
def orders(request):
    status = request.GET.get('status', '')
    q = request.GET.get('q', '').strip()
    all_orders = Order.objects.select_related('user', 'payment').order_by('-created_at')
    if status in dict(Order.STATUS_CHOICES):
        all_orders = all_orders.filter(status=status)
    if q:
        all_orders = all_orders.filter(
            Q(pk__icontains=q) | Q(full_name__icontains=q)
            | Q(email__icontains=q) | Q(city__icontains=q)
            | Q(user__username__icontains=q)
        )
    return _admin_render(request, 'orders.html', 'orders',
        orders=all_orders[:100],
        status_filter=status,
        status_choices=Order.STATUS_CHOICES,
        q=q,
    )


@_admin_required
def products(request):
    q = request.GET.get('q', '').strip()
    category_id = request.GET.get('category', '')
    all_products = Product.objects.select_related('category', 'shop').order_by('-created_at')
    if q:
        all_products = all_products.filter(Q(name__icontains=q) | Q(slug__icontains=q))
    if category_id.isdigit():
        all_products = all_products.filter(category_id=int(category_id))
    return _admin_render(request, 'products.html', 'products',
        products=all_products[:150],
        categories=Category.objects.all(),
        category_filter=category_id,
        q=q,
    )


@_admin_required
def categories(request):
    return _admin_render(request, 'categories.html', 'categories',
        categories=Category.objects.annotate(product_count=Count('products')),
    )


@_admin_required
def users(request):
    q = request.GET.get('q', '').strip()
    all_users = User.objects.select_related('profile', 'mfa_profile').order_by('-date_joined')
    if q:
        all_users = all_users.filter(
            Q(username__icontains=q) | Q(email__icontains=q) | Q(first_name__icontains=q)
        )
    return _admin_render(request, 'users.html', 'users',
        users=all_users[:150],
        q=q,
    )


@_admin_required
def notifications(request):
    all_notifications = Notification.objects.select_related('recipient').order_by('-created_at')
    form = AdminNotificationForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        notice = form.save(commit=False)
        recipient = form.cleaned_data.get('recipient')
        targets = [recipient] if recipient else list(User.objects.filter(is_active=True))
        for target in targets:
            create_notification(
                target, category=notice.category, title=notice.title,
                message=notice.message, link=notice.link,
            )
        messages.success(request, f'Notification sent to {len(targets)} account(s).')
        return redirect('admin_ui:notifications')
    return _admin_render(request, 'notifications.html', 'notifications',
        notifications=all_notifications[:100],
        form=form,
    )


@_admin_required
def security(request):
    form = AdminIpBlockForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        block_ip(
            form.cleaned_data['ip'],
            reason=form.cleaned_data['reason'] or 'Blocked by administrator',
            permanent=form.cleaned_data['permanent'],
            request=request,
            username=request.user.username,
        )
        messages.success(request, f"{form.cleaned_data['ip']} has been blocked.")
        return redirect('admin_ui:security')
    return _admin_render(request, 'security.html', 'security',
        blocked_ips=BlockedIP.objects.all()[:50],
        events=SecurityEvent.objects.all()[:60],
        form=form,
    )


@_admin_required
def category_form(request, pk=None):
    instance = get_object_or_404(Category, pk=pk) if pk else None
    form = AdminCategoryForm(request.POST or None, instance=instance)
    if request.method == 'POST' and form.is_valid():
        try:
            saved = form.save()
        except ValidationError as exc:
            form.add_error('slug', exc)
        else:
            messages.success(request, f'Category "{saved.name}" saved.')
            return redirect('admin_ui:categories')
    return _admin_render(request, 'form.html', 'categories',
        form=form,
        form_title='Edit category' if instance else 'Add category',
        form_subtitle='Categories appear in the storefront navigation and category dropdown.',
        back_url=reverse('admin_ui:categories'),
        submit_label='Save category',
    )


@require_POST
@_admin_required
def category_delete(request, pk):
    category = get_object_or_404(Category, pk=pk)
    count = category.products.count()
    name = category.name
    category.delete()
    messages.success(request, f'Deleted category "{name}" and {count} associated product(s).')
    return redirect('admin_ui:categories')


@_admin_required
def product_form(request, pk=None):
    instance = get_object_or_404(Product, pk=pk) if pk else None
    form = AdminProductForm(request.POST or None, instance=instance)
    if request.method == 'POST' and form.is_valid():
        saved = form.save()
        messages.success(request, f'Product "{saved.name}" saved.')
        return redirect('admin_ui:products')
    return _admin_render(request, 'form.html', 'products',
        form=form,
        form_title='Edit product' if instance else 'Add product',
        form_subtitle='Manage products shown in the storefront catalogue.',
        back_url=reverse('admin_ui:products'),
        submit_label='Save product',
    )


@require_POST
@_admin_required
def product_delete(request, pk):
    product = get_object_or_404(Product, pk=pk)
    name = product.name
    product.delete()
    messages.success(request, f'Deleted product "{name}".')
    return redirect('admin_ui:products')


@_admin_required
def user_form(request, pk=None):
    instance = get_object_or_404(User, pk=pk) if pk else None
    form_class = AdminUserEditForm if instance else AdminUserCreateForm
    form = form_class(request.POST or None, instance=instance)
    if request.method == 'POST' and form.is_valid():
        saved = form.save()
        if not instance:
            UserProfile.objects.get_or_create(user=saved)
        messages.success(request, f'Account "{saved.username}" saved.')
        return redirect('admin_ui:users')
    return _admin_render(request, 'form.html', 'users',
        form=form,
        form_title='Edit account' if instance else 'Add account',
        form_subtitle='Control login credentials, staff access, and active status.',
        back_url=reverse('admin_ui:users'),
        submit_label='Save account',
    )


@require_POST
@_admin_required
def user_delete(request, pk):
    target = get_object_or_404(User, pk=pk)
    if target == request.user or (target.is_superuser and User.objects.filter(is_superuser=True).count() <= 1):
        messages.error(request, 'You cannot delete your own account or the last superuser.')
        return redirect('admin_ui:users')
    username = target.username
    target.delete()
    messages.success(request, f'Deleted account "{username}".')
    return redirect('admin_ui:users')
