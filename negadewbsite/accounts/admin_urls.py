"""URLs for the custom Negade administrator interface."""

from django.urls import path

from . import admin_views

app_name = 'admin_ui'

urlpatterns = [
    path('', admin_views.dashboard, name='dashboard'),

    path('shops/', admin_views.shops, name='shops'),
    path('payments/', admin_views.payments, name='payments'),
    path('orders/', admin_views.orders, name='orders'),

    path('products/', admin_views.products, name='products'),
    path('products/new/', admin_views.product_form, name='product_new'),
    path('products/<int:pk>/edit/', admin_views.product_form, name='product_edit'),
    path('products/<int:pk>/delete/', admin_views.product_delete, name='product_delete'),

    path('categories/', admin_views.categories, name='categories'),
    path('categories/new/', admin_views.category_form, name='category_new'),
    path('categories/<int:pk>/edit/', admin_views.category_form, name='category_edit'),
    path('categories/<int:pk>/delete/', admin_views.category_delete, name='category_delete'),

    path('users/', admin_views.users, name='users'),
    path('users/new/', admin_views.user_form, name='user_new'),
    path('users/<int:pk>/edit/', admin_views.user_form, name='user_edit'),
    path('users/<int:pk>/delete/', admin_views.user_delete, name='user_delete'),

    path('notifications/', admin_views.notifications, name='notifications'),
    path('security/', admin_views.security, name='security'),
]
