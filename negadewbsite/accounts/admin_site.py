from urllib.parse import urlencode

from django.contrib.admin import AdminSite
from django.shortcuts import redirect
from django.urls import reverse


class NegadeAdminSite(AdminSite):
    site_header = 'Negade Administration'
    site_title = 'Negade Admin'
    index_title = 'Marketplace control'

    def login(self, request, extra_context=None):
        """Route admin sign-in through the MFA-protected application login."""
        next_url = request.GET.get('next') or request.get_full_path() or '/admin/'
        return redirect(f'{reverse("login")}?{urlencode({"next": next_url})}')


negade_admin_site = NegadeAdminSite(name='admin')
