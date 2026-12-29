from decimal import Decimal

from .models import Product

CART_SESSION_KEY = 'cart'


class Cart:
    """Session-backed shopping cart (works for guests and logged-in users)."""

    def __init__(self, request):
        self.request = request
        self.session = request.session
        cart = self.session.get(CART_SESSION_KEY)
        if cart is None:
            cart = self.session[CART_SESSION_KEY] = {}
        self.cart = cart

    def save(self):
        self.session[CART_SESSION_KEY] = self.cart
        self.session.modified = True

    def add(self, product, quantity=1, override=False):
        product_id = str(product.id)
        quantity = max(1, int(quantity))
        if override:
            self.cart[product_id] = quantity
        else:
            self.cart[product_id] = self.cart.get(product_id, 0) + quantity
        # Never exceed available stock
        if product.stock:
            self.cart[product_id] = min(self.cart[product_id], product.stock)
        self.save()

    def update(self, product, quantity):
        product_id = str(product.id)
        quantity = int(quantity)
        if quantity <= 0:
            self.cart.pop(product_id, None)
        else:
            if product.stock:
                quantity = min(quantity, product.stock)
            self.cart[product_id] = quantity
        self.save()

    def remove(self, product):
        product_id = str(product.id)
        if product_id in self.cart:
            del self.cart[product_id]
            self.save()

    def clear(self):
        self.cart.clear()
        self.save()

    def items(self):
        product_ids = self.cart.keys()
        user = getattr(self.request, 'user', None)
        product_qs = Product.objects.filter(id__in=product_ids)
        if not (user and user.is_authenticated and (user.is_superuser or user.is_staff)):
            product_qs = product_qs.filter(is_active=True)
        products = {str(p.id): p for p in product_qs}
        cart_items = []
        for product_id, quantity in self.cart.items():
            product = products.get(product_id)
            if product:
                cart_items.append({
                    'product': product,
                    'quantity': quantity,
                    'total_price': product.price * quantity,
                })
        return cart_items

    @property
    def count(self):
        return sum(self.cart.values())

    @property
    def total_price(self):
        return sum((item['total_price'] for item in self.items()), Decimal('0.00'))
