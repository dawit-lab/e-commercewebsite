"""Notification and email helpers for admins, shops, and buyers."""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import send_mail
from django.template.loader import render_to_string

from .models import Notification, Shop

User = get_user_model()


def get_admin_users():
    """All active administrators (superusers first, then staff)."""
    return User.objects.filter(is_active=True, is_superuser=True) | User.objects.filter(
        is_active=True, is_staff=True
    ).exclude(is_superuser=True)


def get_admin_emails():
    emails = list(settings.ADMIN_ALERT_EMAILS)
    for user in get_admin_users():
        if user.email and user.email not in emails:
            emails.append(user.email)
    return emails


def send_templated_email(recipients, subject, template_name, context):
    recipients = [address for address in dict.fromkeys(recipients) if address]
    if not recipients:
        return 0
    body = render_to_string(template_name, context)
    return send_mail(
        subject=subject,
        message=body.strip(),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=recipients,
        fail_silently=True,
    )


def create_notification(
    user, category, title, message, link='', email_template=None, email_subject=None,
    **email_context,
):
    """Create an in-app notification and optionally email the same content."""
    if not user:
        return None
    notification = Notification.objects.create(
        recipient=user, category=category, title=title, message=message, link=link
    )
    if user.email and email_template:
        context = {'user': user, 'title': title, 'message': message, 'link': link}
        context.update(email_context)
        send_templated_email([user.email], email_subject or title, email_template, context)
    return notification


def notify_admins(
    category, title, message, link='', email_template=None, email_subject=None,
    **email_context,
):
    """Notify every administrator in-app and by email."""
    admin_users = list(get_admin_users())
    for admin in admin_users:
        Notification.objects.create(
            recipient=admin, category=category, title=title, message=message, link=link
        )
    context = {'title': title, 'message': message, 'link': link, 'user': None}
    context.update(email_context)
    send_templated_email(
        get_admin_emails(),
        email_subject or title,
        email_template or 'accounts/emails/notification.txt',
        context,
    )


def notify_shop_registration(shop):
    """Alert admins with links to review the shop's submitted documents."""
    review_url = shop.get_admin_review_url()
    title = f'New shop awaiting approval: {shop.shop_name}'
    message = (
        f'{shop.owner.get_full_name() or shop.owner.username} registered '
        f'"{shop.shop_name}" ({shop.city}, {shop.country}) and submitted ID and '
        f'trade licence documents. Review and approve or reject the application.'
    )
    notify_admins(
        category='shop_registration',
        title=title,
        message=message,
        link=review_url,
        email_template='accounts/emails/shop_registration.txt',
        email_subject=f'[Negade] Shop approval needed: {shop.shop_name}',
        shop=shop,
    )


def notify_shop_decision(shop):
    approved = shop.status == 'approved'
    title = f'Shop application {"approved" if approved else "rejected"}: {shop.shop_name}'
    message = (
        f'Your registration for "{shop.shop_name}" has been {shop.status}.'
        + (f' Reviewer note: {shop.review_note}' if shop.review_note else '')
    )
    create_notification(
        shop.owner,
        category='shop_approval',
        title=title,
        message=message,
        link='/shops/status/',
        email_template='accounts/emails/shop_decision.txt',
        email_subject=f'[Negade] {title}',
        shop=shop,
    )
    notify_admins(
        category='shop_approval',
        title=title,
        message=f'Admin decision recorded for {shop.shop_name}: {shop.status}.',
        link=shop.get_admin_review_url(),
        email_template='accounts/emails/notification.txt',
    )


def _order_link_for_admin(order):
    from django.urls import reverse
    return reverse('admin:store_order_change', args=[order.pk])


def notify_order_placed(order):
    """Notify the shop(s), administrators, and buyer when an order is placed."""
    from store.models import Order  # avoid import cycles at module load

    shops = list(
        {item.product.shop for item in order.items.select_related('product__shop')
         if item.product and item.product.shop}
    )
    if not shops:
        # Marketplace-wide fulfilment when no product is linked to a specific shop.
        shops = list(Shop.objects.filter(status='approved').select_related('owner'))

    title = f'New order #{order.pk} — ${order.total_amount}'
    message = (
        f'{order.full_name} placed order #{order.pk} for {order.item_count} item(s), '
        f'total ${order.total_amount}. Delivery location: {order.location}, {order.city}. '
        f'Payment via {order.payment.get_method_display() if hasattr(order, "payment") else "bank"}.'
    )
    admin_link = _order_link_for_admin(order)

    # Notify shop owners (in-app + email) with a link to the order detail page.
    for shop in shops:
        if shop.owner:
            create_notification(
                shop.owner,
                category='order',
                title=title,
                message=message,
                link=f'/orders/{order.pk}/',
                email_template='accounts/emails/order_shop.txt',
                email_subject=f'[Negade] New order #{order.pk} for {shop.shop_name}',
                order=order,
                shop=shop,
            )

    # Notify administrators (in-app + email) with a direct admin order link.
    notify_admins(
        category='order',
        title=title,
        message=message,
        link=admin_link,
        email_template='accounts/emails/order_admin.txt',
        email_subject=f'[Negade] New order #{order.pk} received',
        order=order,
    )

    # Buyer confirmation email.
    create_notification(
        order.user,
        category='order',
        title=f'Order #{order.pk} received',
        message=(
            f'Thank you, {order.full_name}! Your order #{order.pk} (${order.total_amount}) '
            'has been received. Complete your bank or Telebirr transfer and enter the '
            'reference so we can verify your payment.'
        ),
        link=f'/orders/{order.pk}/',
        email_template='accounts/emails/order_buyer.txt',
        email_subject=f'[Negade] Order #{order.pk} confirmed',
        order=order,
    )


def notify_payment_status(payment):
    """Let the buyer and admins know when a bank/Telebirr payment is verified/rejected."""
    approved = payment.status == 'verified'
    title = (
        f'Payment verified for order #{payment.order_id}'
        if approved
        else f'Payment rejected for order #{payment.order_id}'
    )
    message = (
        f'Your {payment.get_method_display()} payment '
        f'(reference: {payment.reference or "not provided"}) was {payment.status}.'
    )
    if payment.note:
        message += f' Note: {payment.note}'
    create_notification(
        payment.order.user,
        category='payment',
        title=title,
        message=message,
        link=f'/orders/{payment.order_id}/',
        email_template='accounts/emails/payment_status.txt',
        email_subject=f'[Negade] {title}',
    )
    notify_admins(
        category='payment',
        title=title,
        message=f'Order #{payment.order_id}: payment marked {payment.status}.',
        link=_order_link_for_admin(payment.order),
        email_template='accounts/emails/notification.txt',
    )
