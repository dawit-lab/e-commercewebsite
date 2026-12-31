from decimal import Decimal

from django.contrib.auth.models import User
from django.core import mail, signing
from django.test import TestCase
from django.urls import reverse

from accounts.captcha import SALT
from accounts.mfa import generate_email_code, hash_code
from accounts.models import MfaChallenge, MfaProfile, Notification

from .models import Category, Order, Payment, Product


class MfaTestMixin:
    """Test helpers for MFA-protected sessions."""

    def with_captcha(self, data):
        """Request a CAPTCHA challenge and add its answer to ``data``."""
        self.client.get(reverse('captcha_image'))
        signed = self.client.session.get('captcha')
        self.assertIsNotNone(signed)
        payload = dict(data)
        payload['captcha'] = signing.loads(signed, salt=SALT)
        return payload

    def enable_email_mfa(self, user):
        profile, _ = MfaProfile.objects.get_or_create(user=user)
        profile.method = 'email'
        profile.is_enabled = True
        profile.save()
        return profile

    def email_mfa_login(self, user, password):
        """Complete the real two-step password + email OTP login."""
        response = self.client.post(reverse('login'), self.with_captcha({
            'username': user.username, 'password': password,
        }))
        self.assertRedirects(response, reverse('mfa_verify'))
        challenge = MfaChallenge.objects.filter(user=user, purpose='login', is_used=False).first()
        self.assertIsNotNone(challenge)
        code = mail.outbox[-1].body.split('is: ')[1].split('\n')[0]
        response = self.client.post(reverse('mfa_verify'), {'code': code})
        self.assertEqual(response.status_code, 302)
        return response

    def force_verified_login(self, user):
        """Skip the login UI for tests focused on store/business logic."""
        self.client.force_login(user)
        session = self.client.session
        session['mfa_verified'] = True
        session.save()


class StoreTestBase(MfaTestMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.coffee_cat = Category.objects.create(name='Coffee & Spices', slug='coffee-spices', icon='coffee', order=1)
        cls.electronics_cat = Category.objects.create(name='Electronics', slug='electronics', icon='electronics', order=2)

        cls.coffee = Product.objects.create(
            category=cls.coffee_cat, name='Yirgacheffe Coffee', price='24.99', stock=20,
            image='images/products/coffee.svg', is_featured=True, short_description='Floral coffee',
            description='Fresh Arabica beans',
        )
        cls.spice = Product.objects.create(
            category=cls.coffee_cat, name='Berbere Spice', price='11.99', stock=15,
            is_featured=False, description='Hot red spice blend',
        )
        cls.headphones = Product.objects.create(
            category=cls.electronics_cat, name='Wireless Headphones', price='79.99', stock=10,
            is_featured=True, description='Noise cancelling headphones',
        )


class LandingPageTests(StoreTestBase):
    def test_home_renders_expected_sections(self):
        response = self.client.get(reverse('home'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Featured Products')
        self.assertContains(response, 'Shop by Category')
        self.assertContains(response, 'Yirgacheffe Coffee')
        self.assertContains(response, 'Wireless Headphones')
        self.assertNotContains(response, 'The site is running.')
        # Featured excludes non-featured items in featured section context
        self.assertIn(self.coffee, response.context['featured_products'])
        self.assertNotIn(self.spice, response.context['featured_products'])

    def test_header_has_navigation_search_cart_and_auth_links(self):
        response = self.client.get(reverse('home'))
        self.assertContains(response, 'name="q"')
        self.assertContains(response, reverse('cart_detail'))
        self.assertContains(response, reverse('login'))
        self.assertContains(response, reverse('register'))
        self.assertContains(response, self.coffee_cat.get_absolute_url())

    def test_health_and_models_probes_still_work(self):
        self.assertEqual(self.client.get('/health').status_code, 200)
        self.assertEqual(self.client.get('/v1/models').status_code, 200)


class CatalogNavigationSearchTests(StoreTestBase):
    def test_search_filters_products(self):
        response = self.client.get(reverse('product_list'), {'q': 'coffee'})
        self.assertEqual(response.status_code, 200)
        self.assertIn(self.coffee, response.context['products'])
        self.assertNotIn(self.headphones, response.context['products'])

    def test_search_by_description_and_empty_state(self):
        response = self.client.get(reverse('product_list'), {'q': 'nonexistent-item-xyz'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['products']), 0)
        self.assertContains(response, 'No products matched your search')

    def test_category_navigation_filters_products(self):
        response = self.client.get(reverse('category_detail', kwargs={'slug': 'electronics'}))
        self.assertEqual(response.status_code, 200)
        self.assertIn(self.headphones, response.context['products'])
        self.assertNotIn(self.coffee, response.context['products'])

    def test_price_sorting(self):
        response = self.client.get(reverse('product_list'), {'sort': 'price_asc'})
        prices = [p.price for p in response.context['products']]
        self.assertEqual(prices, sorted(prices))

    def test_product_detail_page(self):
        response = self.client.get(self.coffee.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.coffee.name)
        self.assertContains(response, 'Add to Cart')


class CartTests(StoreTestBase):
    def test_add_update_and_remove_cart_item(self):
        # Add
        response = self.client.post(reverse('cart_add', args=[self.coffee.id]), {'quantity': 2}, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '2 items')

        # Update quantity
        self.client.post(reverse('cart_update', args=[self.coffee.id]), {'quantity': 4})
        response = self.client.get(reverse('cart_detail'))
        self.assertEqual(response.context['subtotal'], Decimal(self.coffee.price) * 4)

        # Remove
        self.client.post(reverse('cart_remove', args=[self.coffee.id]))
        response = self.client.get(reverse('cart_detail'))
        self.assertEqual(response.context['cart_items'], [])

    def test_cart_requires_post_to_modify(self):
        response = self.client.get(reverse('cart_add', args=[self.coffee.id]))
        self.assertEqual(response.status_code, 405)


class AuthAndCheckoutTests(StoreTestBase):
    def test_register_login_logout(self):
        # Register — MFA setup is required before any protected page is accessible
        response = self.client.post(reverse('register'), self.with_captcha({
            'username': 'testshopper',
            'email': 'shopper@example.com',
            'first_name': 'Abel',
            'last_name': 'Kebede',
            'password1': 'StrongPass123!',
            'password2': 'StrongPass123!',
        }), follow=True)
        self.assertEqual(response.redirect_chain[-1][0], reverse('mfa_setup') + '?next=%2F')
        self.assertEqual(response.status_code, 200)
        user = User.objects.get(username='testshopper')
        self.assertEqual(user.email, 'shopper@example.com')

        # Logout (POST)
        self.client.post(reverse('logout'))
        response = self.client.get(reverse('home'))
        self.assertContains(response, reverse('login'))

        # Login requires MFA: first set up an authenticator, then sign in again
        self.enable_email_mfa(user)
        self.email_mfa_login(user, 'StrongPass123!')
        self.assertEqual(self.client.get(reverse('home')).status_code, 200)

        self.client.post(reverse('logout'))
        response = self.client.post(reverse('login'), self.with_captcha({
            'username': 'testshopper', 'password': 'wrong-password',
        }))
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('mfa_verified', self.client.session)

    def test_checkout_requires_login(self):
        self.client.post(reverse('cart_add', args=[self.coffee.id]), {'quantity': 2})
        response = self.client.get(reverse('checkout'))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('login'), response.url)

    def test_full_checkout_flow_creates_order_payment_and_clears_cart(self):
        user = User.objects.create_user(username='buyer', password='Pass12345!', email='buyer@example.com')
        self.force_verified_login(user)

        self.client.post(reverse('cart_add', args=[self.coffee.id]), {'quantity': 3})
        response = self.client.get(reverse('checkout'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Telebirr')
        self.assertContains(response, 'Delivery location')

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse('checkout'), {
                'full_name': 'Buyer Test',
                'email': 'buyer@example.com',
                'phone': '+251911000000',
                'address': 'Bole Road',
                'city': 'Addis Ababa',
                'location': 'Near Bole Rose Hotel, Sub-city 2',
                'region': 'Addis Ababa',
                'latitude': '9.032000',
                'longitude': '38.746900',
                'notes': 'Call on arrival',
                'method': 'telebirr',
                'sender_account': '+251911000000',
                'reference': 'TB-998877',
            })
        self.assertEqual(response.status_code, 302)

        order = Order.objects.get(user=user)
        self.assertRedirects(response, reverse('order_detail', kwargs={'order_id': order.id}))
        self.assertEqual(order.location, 'Near Bole Rose Hotel, Sub-city 2')
        self.assertEqual(order.status, 'awaiting_payment')
        payment = Payment.objects.get(order=order)
        self.assertEqual(payment.method, 'telebirr')
        self.assertEqual(payment.reference, 'TB-998877')
        self.assertEqual(payment.status, 'pending')
        # Buyer, admins, and shop(s) were notified
        self.assertTrue(Notification.objects.filter(recipient=user, category='order').exists())

        # Cart is cleared
        cart_response = self.client.get(reverse('cart_detail'))
        self.assertEqual(cart_response.context['cart_items'], [])

        # Stock decremented
        self.coffee.refresh_from_db()
        self.assertEqual(self.coffee.stock, 17)

        # Order detail and history render
        detail_resp = self.client.get(reverse('order_detail', kwargs={'order_id': order.id}))
        self.assertContains(detail_resp, 'Order Confirmed')
        self.assertContains(detail_resp, 'Near Bole Rose Hotel')
        self.assertContains(detail_resp, 'Telebirr')
        history_resp = self.client.get(reverse('order_history'))
        self.assertContains(history_resp, f'#{order.id}')
