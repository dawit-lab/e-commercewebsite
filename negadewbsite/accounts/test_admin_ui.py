"""Tests for the standalone custom administrator interface."""

from django.contrib.auth import get_user_model
from django.core import signing
from django.test import TestCase
from django.urls import reverse

from .captcha import SALT
from .models import BlockedIP, MfaProfile, UserProfile
from store.models import Category, Product

User = get_user_model()


class CustomAdminUiTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('uiadmin', 'admin@example.com', 'StrongPass123!')
        MfaProfile.objects.create(user=self.admin, method='email', is_enabled=True)
        UserProfile.objects.create(user=self.admin, role='admin')
        self.buyer = User.objects.create_user('buyer1', 'buyer@example.com', 'StrongPass123!')
        MfaProfile.objects.create(user=self.buyer, method='email', is_enabled=True)

    def _verified_admin(self):
        self.client.force_login(self.admin)
        session = self.client.session
        session['mfa_verified'] = True
        session.save()

    def test_dedicated_admin_login_uses_custom_interface(self):
        response = self.client.get('/admin/login/')
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'admin_ui/login.html')
        self.assertContains(response, 'Administrator sign in')
        self.assertContains(response, '/static/css/admin.css')
        self.assertContains(response, '/captcha/')
        self.assertNotContains(response, 'Free shipping on orders')

    def test_admin_login_alias_and_django_admin_login_use_custom_page(self):
        self.assertContains(self.client.get('/accounts/login/?next=/admin/'), 'Administrator sign in')
        self.assertContains(self.client.get('/login/'), 'Welcome back')
        response = self.client.get('/django-admin/login/?next=/django-admin/')
        self.assertRedirects(response, '/admin/login/?next=%2Fdjango-admin%2F', fetch_redirect_response=False)

    def test_admin_requires_staff_and_mfa(self):
        response = self.client.get('/admin/')
        self.assertEqual(response.status_code, 302)
        self.assertIn('/accounts/login/', response.url)

        self.client.force_login(self.buyer)
        session = self.client.session
        session['mfa_verified'] = True
        session.save()
        self.assertEqual(self.client.get('/admin/').status_code, 302)

        self.client.force_login(self.admin)
        session = self.client.session
        session['mfa_verified'] = False
        session.save()
        response = self.client.get('/admin/')
        self.assertRedirects(response, '/accounts/mfa/verify/?next=%2Fadmin%2F', fetch_redirect_response=False)

    def test_admin_login_rejects_non_staff_account(self):
        self.client.get(reverse('captcha_image'))
        answer = signing.loads(self.client.session['captcha'], salt=SALT)
        response = self.client.post('/admin/login/', {
            'username': 'buyer1',
            'password': 'StrongPass123!',
            'captcha': answer,
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'restricted to administrators')

    def test_all_admin_sections_render_custom_shell(self):
        self._verified_admin()
        for path in [
            '/admin/', '/admin/shops/', '/admin/payments/', '/admin/orders/',
            '/admin/products/', '/admin/categories/', '/admin/users/',
            '/admin/notifications/', '/admin/security/',
        ]:
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200, path)
            self.assertTemplateUsed(response, 'admin_ui/base.html')
            self.assertContains(response, 'admin-sidebar')

    def test_admin_pages_include_back_to_home_link(self):
        self._verified_admin()
        for path in ['/admin/', '/admin/orders/']:
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200, path)
            self.assertContains(response, 'admin-home-link', msg_prefix=path)
            self.assertContains(response, 'Back to Home', msg_prefix=path)
            self.assertContains(response, f'href="{reverse("home")}"', msg_prefix=path)

    def test_django_admin_full_crud_uses_original_django_templates(self):
        """Full CRUD stays on Django's stock admin interface, not the custom shell."""
        self._verified_admin()
        for path in [
            '/django-admin/',
            '/django-admin/store/product/',
            '/django-admin/store/product/add/',
            '/django-admin/accounts/shop/',
        ]:
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200, path)
            self.assertTemplateUsed(response, 'admin/base_site.html')
            self.assertNotContains(response, 'admin-sidebar', msg_prefix=path)
            self.assertNotContains(response, '/static/css/admin.css', msg_prefix=path)
            self.assertContains(response, 'Negade Django Admin', msg_prefix=path)

    def test_admin_pages_include_mobile_logout_and_closable_sidebar(self):
        self._verified_admin()
        response = self.client.get('/admin/')
        self.assertContains(response, 'admin-topbar-logout')
        self.assertContains(response, f'action="{reverse("logout")}"')
        self.assertContains(response, 'data-admin-close')
        self.assertContains(response, 'data-admin-backdrop')

    def test_category_and_product_crud(self):
        self._verified_admin()
        response = self.client.post('/admin/categories/new/', {
            'name': 'Handmade Textiles', 'icon': 'textiles', 'order': 9,
        })
        self.assertRedirects(response, '/admin/categories/')
        category = Category.objects.get(name='Handmade Textiles')
        self.assertEqual(category.slug, 'handmade-textiles')

        response = self.client.post('/admin/products/new/', {
            'name': 'Woven Scarf', 'category': category.pk, 'price': '24.50', 'stock': 12,
            'is_featured': 'on', 'is_active': 'on',
        })
        self.assertRedirects(response, '/admin/products/')
        product = Product.objects.get(name='Woven Scarf')
        self.assertEqual(product.category, category)

        self.assertEqual(self.client.get(f'/admin/products/{product.pk}/edit/').status_code, 200)
        self.assertRedirects(
            self.client.post(f'/admin/products/{product.pk}/delete/'),
            '/admin/products/',
        )
        self.assertFalse(Product.objects.filter(pk=product.pk).exists())
        self.assertRedirects(
            self.client.post(f'/admin/categories/{category.pk}/delete/'),
            '/admin/categories/',
        )
        self.assertFalse(Category.objects.filter(pk=category.pk).exists())

    def test_user_create_edit_and_delete(self):
        self._verified_admin()
        response = self.client.post('/admin/users/new/', {
            'username': 'staff1', 'email': 'staff@example.com',
            'password1': 'StrongPass123!', 'password2': 'StrongPass123!',
            'is_staff': 'on',
        })
        self.assertRedirects(response, '/admin/users/')
        staff = User.objects.get(username='staff1')
        self.assertTrue(staff.is_staff)

        self.assertEqual(self.client.get(f'/admin/users/{staff.pk}/edit/').status_code, 200)
        self.assertRedirects(
            self.client.post(f'/admin/users/{self.admin.pk}/delete/'),
            '/admin/users/',
        )
        self.assertTrue(User.objects.filter(pk=self.admin.pk).exists())
        self.assertRedirects(
            self.client.post(f'/admin/users/{staff.pk}/delete/'),
            '/admin/users/',
        )
        self.assertFalse(User.objects.filter(pk=staff.pk).exists())

    def test_security_block_and_unblock(self):
        self._verified_admin()
        response = self.client.post('/admin/security/', {
            'ip': '198.51.100.23', 'reason': 'Suspicious traffic', 'permanent': 'on',
        })
        self.assertRedirects(response, '/admin/security/')
        self.assertTrue(BlockedIP.objects.filter(ip='198.51.100.23', is_permanent=True).exists())

        self.assertRedirects(
            self.client.post(reverse('security_unblock_ip'), {
                'ip': '198.51.100.23', 'next': '/admin/security/',
            }),
            '/admin/security/',
        )
        self.assertFalse(BlockedIP.objects.filter(ip='198.51.100.23').exists())
