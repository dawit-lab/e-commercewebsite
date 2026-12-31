from django.urls import path

from . import views

urlpatterns = [
    # Multi-factor authentication
    path('accounts/mfa/setup/', views.mfa_setup, name='mfa_setup'),
    path('accounts/mfa/setup/confirm/', views.mfa_setup_confirm, name='mfa_setup_confirm'),
    path('accounts/mfa/verify/', views.mfa_verify, name='mfa_verify'),
    path('accounts/mfa/resend/', views.mfa_resend, name='mfa_resend'),

    # Shop onboarding & approval
    path('shops/register/', views.shop_register, name='shop_register'),
    path('shops/status/', views.shop_status, name='shop_status'),
    path('shops/dashboard/', views.shop_dashboard, name='shop_dashboard'),
    path('shops/products/new/', views.shop_product_form, name='shop_product_new'),
    path('shops/products/<int:product_id>/edit/', views.shop_product_form, name='shop_product_edit'),
    path('shops/products/<int:product_id>/delete/', views.shop_product_delete, name='shop_product_delete'),

    # Notifications
    path('notifications/', views.notifications_list, name='notifications_list'),
    path('notifications/<int:pk>/read/', views.notification_mark_read, name='notification_mark_read'),

    # Administrator control panel
    path('control-panel/', views.control_panel, name='control_panel'),
    path('control-panel/shops/<int:pk>/review/', views.shop_review, name='shop_review'),
    path('control-panel/payments/<int:pk>/review/', views.payment_review, name='payment_review'),
    path('control-panel/orders/<int:pk>/status/', views.order_status_update, name='order_status_update'),
    path('control-panel/security/unblock/', views.security_unblock_ip, name='security_unblock_ip'),
]
