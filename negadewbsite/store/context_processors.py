from .cart import Cart
from .models import Category


def global_nav(request):
    categories = Category.objects.all()
    cart = Cart(request)
    return {
        'nav_categories': categories,
        'cart_item_count': cart.count,
    }
