from urllib.parse import urlencode

from django.contrib.admin import AdminSite
from django.shortcuts import redirect
from django.urls import reverse


class NegadeAdminSite(AdminSite):
    site_header = 'Negade Administration (Django Admin)'
    site_title = 'Negade Django Admin'
    index_title = 'Full database CRUD'

    def login(self, request, extra_context=None):
        """Route Django admin sign-in through the MFA-protected custom admin login."""
        next_url = request.GET.get('next') or request.get_full_path() or '/django-admin/'
        return redirect(f'{reverse("admin_login")}?{urlencode({"next": next_url})}')


negade_admin_site = NegadeAdminSite(name='admin')
