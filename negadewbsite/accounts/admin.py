from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin
from django.utils import timezone
from django.utils.html import format_html

from .admin_site import negade_admin_site
from .models import (
    BlockedIP, MfaChallenge, MfaProfile, Notification, SecurityEvent, Shop, UserProfile,
)
from .security import unblock_ip
from .services import notify_shop_decision

User = get_user_model()


class UserProfileInline(admin.StackedInline):
    model = UserProfile
    can_delete = False
    extra = 0
    readonly_fields = ('created_at',)


class MfaProfileInline(admin.StackedInline):
    model = MfaProfile
    can_delete = False
    extra = 0
    readonly_fields = ('created_at', 'updated_at')


@admin.register(User, site=negade_admin_site)
class NegadeUserAdmin(UserAdmin):
    inlines = (UserProfileInline, MfaProfileInline)
    list_display = UserAdmin.list_display + ('is_mfa_enabled', 'user_role')
    list_filter = UserAdmin.list_filter + ('profile__role', 'mfa_profile__is_enabled')

    @admin.display(boolean=True, description='MFA enabled')
    def is_mfa_enabled(self, obj):
        return getattr(getattr(obj, 'mfa_profile', None), 'is_enabled', False)

    @admin.display(description='Role')
    def user_role(self, obj):
        profile = getattr(obj, 'profile', None)
        return profile.get_role_display() if profile else '—'


@admin.register(Shop, site=negade_admin_site)
class ShopAdmin(admin.ModelAdmin):
    list_display = ('shop_name', 'owner', 'status', 'city', 'created_at', 'documents')
    list_filter = ('status', 'city', 'country')
    search_fields = ('shop_name', 'owner__username', 'owner__email', 'email', 'city')
    readonly_fields = ('reviewed_by', 'reviewed_at', 'created_at', 'updated_at')
    actions = ('approve_selected_shops', 'reject_selected_shops')

    @admin.display(description='Submitted documents')
    def documents(self, obj):
        links = []
        for label, field in (
            ('ID', obj.id_document),
            ('Trade licence', obj.trade_license),
            ('Other', obj.other_document),
        ):
            if field:
                links.append(format_html('<a href="{}" target="_blank">{}</a>', field.url, label))
        return format_html(' &middot; '.join(str(link) for link in links)) if links else '—'

    def _decide(self, request, queryset, status):
        for shop in queryset:
            if status == 'approved' and (not shop.id_document or not shop.trade_license):
                self.message_user(request, f'{shop.shop_name}: missing required documents.', level='error')
                continue
            shop.status = status
            shop.reviewed_by = request.user
            shop.reviewed_at = timezone.now()
            shop.save()
            if status == 'approved':
                profile, _ = UserProfile.objects.get_or_create(user=shop.owner)
                profile.role = 'shop'
                profile.save(update_fields=['role'])
            notify_shop_decision(shop)
        self.message_user(request, f'{queryset.count()} shop application(s) marked {status}.')

    @admin.action(description='Approve selected shops')
    def approve_selected_shops(self, request, queryset):
        self._decide(request, queryset, 'approved')

    @admin.action(description='Reject selected shops')
    def reject_selected_shops(self, request, queryset):
        self._decide(request, queryset, 'rejected')


@admin.register(MfaProfile, site=negade_admin_site)
class MfaProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'method', 'is_enabled', 'updated_at')
    list_filter = ('method', 'is_enabled')
    search_fields = ('user__username', 'user__email')
    readonly_fields = ('created_at', 'updated_at')


@admin.register(MfaChallenge, site=negade_admin_site)
class MfaChallengeAdmin(admin.ModelAdmin):
    list_display = ('user', 'purpose', 'created_at', 'expires_at', 'attempts', 'is_used')
    list_filter = ('purpose', 'is_used')
    readonly_fields = ('user', 'purpose', 'code_hash', 'created_at', 'expires_at', 'attempts', 'is_used')

    def has_add_permission(self, request):
        return False


@admin.register(Notification, site=negade_admin_site)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ('recipient', 'category', 'title', 'is_read', 'created_at')
    list_filter = ('category', 'is_read')
    search_fields = ('title', 'message', 'recipient__username')


@admin.register(BlockedIP, site=negade_admin_site)
class BlockedIPAdmin(admin.ModelAdmin):
    list_display = ('ip', 'reason', 'is_permanent', 'is_active', 'hits', 'blocked_at', 'expires_at')
    list_filter = ('is_permanent', 'blocked_at')
    search_fields = ('ip', 'reason')
    readonly_fields = ('hits', 'blocked_at', 'updated_at')
    actions = ('unblock_selected_ips',)

    @admin.action(description='Remove selected IPs from the blacklist')
    def unblock_selected_ips(self, request, queryset):
        count = 0
        for entry in queryset:
            count += unblock_ip(entry.ip, request=request, username=request.user.username)
        self.message_user(request, f'{count} IP(s) unblocked.')


@admin.register(SecurityEvent, site=negade_admin_site)
class SecurityEventAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'event_type', 'ip', 'username', 'path', 'details')
    list_filter = ('event_type', 'created_at')
    search_fields = ('ip', 'username', 'details', 'path')
    readonly_fields = (
        'event_type', 'ip', 'username', 'user', 'path', 'user_agent',
        'details', 'created_at',
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
