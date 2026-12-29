from django.contrib import admin
from django.utils import timezone
from django.utils.html import format_html

from accounts.admin_site import negade_admin_site
from accounts.services import notify_payment_status

from .models import Category, Order, OrderItem, Payment, Product


@admin.register(Category, site=negade_admin_site)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'order')
    prepopulated_fields = {'slug': ('name',)}


@admin.register(Product, site=negade_admin_site)
class ProductAdmin(admin.ModelAdmin):
    list_display = ('name', 'category', 'shop', 'price', 'stock', 'is_featured', 'is_active')
    list_filter = ('category', 'shop', 'is_featured', 'is_active')
    list_editable = ('price', 'stock', 'is_featured', 'is_active')
    search_fields = ('name', 'description')
    prepopulated_fields = {'slug': ('name',)}


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ('product_name', 'price', 'quantity')


class PaymentInline(admin.StackedInline):
    model = Payment
    extra = 0
    readonly_fields = ('created_at', 'verified_at', 'verified_by')


@admin.register(Order, site=negade_admin_site)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        'id', 'user', 'full_name', 'city', 'location', 'total_amount', 'status',
        'payment_status', 'created_at',
    )
    list_filter = ('status', 'city', 'payment__status', 'payment__method')
    list_editable = ('status',)
    search_fields = ('id', 'full_name', 'email', 'phone', 'city', 'location', 'user__username')
    inlines = (OrderItemInline, PaymentInline)

    @admin.display(description='Payment')
    def payment_status(self, obj):
        payment = getattr(obj, 'payment', None)
        return payment.get_status_display() if payment else '—'


@admin.register(Payment, site=negade_admin_site)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ('order', 'method', 'sender_account', 'reference', 'status', 'created_at')
    list_filter = ('method', 'status')
    search_fields = ('reference', 'sender_account', 'order__id', 'order__full_name')
    readonly_fields = ('verified_at', 'verified_by', 'created_at')
    actions = ('mark_verified', 'mark_rejected')

    def _decide(self, request, queryset, status):
        for payment in queryset:
            payment.status = status
            payment.verified_by = request.user
            payment.verified_at = timezone.now()
            payment.save()
            if status == 'verified' and payment.order.status == 'awaiting_payment':
                payment.order.status = 'processing'
                payment.order.save(update_fields=['status'])
            notify_payment_status(payment)
        self.message_user(request, f'{queryset.count()} payment(s) marked {status}.')

    @admin.action(description='Verify selected bank/Telebirr payments')
    def mark_verified(self, request, queryset):
        self._decide(request, queryset, 'verified')

    @admin.action(description='Reject selected bank/Telebirr payments')
    def mark_rejected(self, request, queryset):
        self._decide(request, queryset, 'rejected')
