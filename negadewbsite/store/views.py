from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.services import notify_order_placed

from .cart import Cart
from .forms import CheckoutForm, PaymentForm
from .models import Category, Order, OrderItem, Payment, Product

FREE_SHIPPING_THRESHOLD = Decimal('100.00')
SHIPPING_FLAT_RATE = Decimal('7.99')


def _shipping_and_total(subtotal):
    shipping = Decimal('0.00') if subtotal >= FREE_SHIPPING_THRESHOLD or subtotal == 0 else SHIPPING_FLAT_RATE
    return shipping, subtotal + shipping


def _is_admin(user):
    return bool(user and user.is_authenticated and (user.is_superuser or user.is_staff))


def _visible_products(request):
    """Administrators can view and manage inactive/hidden products on every page."""
    queryset = Product.objects.all()
    if not _is_admin(request.user):
        queryset = queryset.filter(is_active=True)
    return queryset


def _redirect_back(request, fallback='home'):
    next_url = request.POST.get('next') or request.META.get('HTTP_REFERER')
    if next_url and next_url.startswith('/'):
        return HttpResponseRedirect(next_url)
    return redirect(fallback)


def home(request):
    visible = _visible_products(request)
    featured_products = visible.filter(is_featured=True).select_related('category')[:8]
    new_arrivals = visible.select_related('category').order_by('-created_at', '-id')[:8]
    categories = Category.objects.all().prefetch_related('products')
    context = {
        'featured_products': featured_products,
        'new_arrivals': new_arrivals,
        'home_categories': categories,
        'total_products': visible.count(),
    }
    return render(request, 'store/home.html', context)


def product_list(request, slug=None):
    products = _visible_products(request).select_related('category')
    current_category = None
    category_slug = slug or request.GET.get('category')
    if category_slug:
        current_category = get_object_or_404(Category, slug=category_slug)
        products = products.filter(category=current_category)

    query = request.GET.get('q', '').strip()
    if query:
        products = products.filter(
            Q(name__icontains=query)
            | Q(description__icontains=query)
            | Q(short_description__icontains=query)
            | Q(category__name__icontains=query)
        ).distinct()

    if request.GET.get('featured') == '1':
        products = products.filter(is_featured=True)

    sort = request.GET.get('sort', '')
    if sort == 'price_asc':
        products = products.order_by('price', 'name')
    elif sort == 'price_desc':
        products = products.order_by('-price', 'name')
    elif sort == 'name':
        products = products.order_by('name')
    elif sort == 'newest':
        products = products.order_by('-created_at')
    else:
        products = products.order_by('-is_featured', 'id')

    paginator = Paginator(products, 12)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    # Build query string for pagination links preserving filters
    params = request.GET.copy()
    params.pop('page', None)
    query_string = params.urlencode()

    context = {
        'page_obj': page_obj,
        'products': page_obj.object_list,
        'current_category': current_category,
        'search_query': query,
        'current_sort': sort,
        'categories': Category.objects.all(),
        'query_string': query_string,
        'result_count': paginator.count,
    }
    return render(request, 'store/product_list.html', context)


def product_detail(request, slug):
    product = get_object_or_404(
        _visible_products(request).select_related('category', 'shop'), slug=slug
    )
    related_products = _visible_products(request).filter(
        category=product.category
    ).exclude(pk=product.pk)[:4]
    return render(request, 'store/product_detail.html', {
        'product': product,
        'related_products': related_products,
        'is_admin': _is_admin(request.user),
    })


def cart_detail(request):
    cart = Cart(request)
    items = cart.items()
    subtotal = sum((item['total_price'] for item in items), Decimal('0.00'))
    shipping, grand_total = _shipping_and_total(subtotal)
    return render(request, 'store/cart.html', {
        'cart_items': items,
        'subtotal': subtotal,
        'shipping_cost': shipping,
        'grand_total': grand_total,
        'free_shipping_threshold': FREE_SHIPPING_THRESHOLD,
    })


@require_POST
def cart_add(request, product_id):
    product = get_object_or_404(Product, id=product_id, is_active=True)
    if product.stock == 0:
        messages.warning(request, f'"{product.name}" is currently out of stock.')
        return _redirect_back(request)

    try:
        quantity = max(1, int(request.POST.get('quantity', 1)))
    except (ValueError, TypeError):
        quantity = 1

    cart = Cart(request)
    cart.add(product, quantity=quantity)
    messages.success(request, f'Added "{product.name}" to your cart.')

    if request.POST.get('buy_now') == '1':
        return redirect('cart_detail')
    return _redirect_back(request)


@require_POST
def cart_update(request, product_id):
    product = get_object_or_404(Product, id=product_id, is_active=True)
    try:
        quantity = int(request.POST.get('quantity', 1))
    except (ValueError, TypeError):
        quantity = 1
    cart = Cart(request)
    cart.update(product, quantity)
    messages.success(request, f'Updated "{product.name}" quantity.')
    return redirect('cart_detail')


@require_POST
def cart_remove(request, product_id):
    product = get_object_or_404(Product, id=product_id)
    cart = Cart(request)
    cart.remove(product)
    messages.info(request, f'Removed "{product.name}" from your cart.')
    return redirect('cart_detail')


@login_required
def checkout(request):
    cart = Cart(request)
    items = cart.items()
    if not items:
        messages.info(request, 'Your cart is empty. Add some products before checking out.')
        return redirect('product_list')

    subtotal = sum((item['total_price'] for item in items), Decimal('0.00'))
    shipping, grand_total = _shipping_and_total(subtotal)

    initial = {}
    if request.method == 'GET':
        full_name = f'{request.user.first_name} {request.user.last_name}'.strip()
        initial = {
            'full_name': full_name or request.user.username,
            'email': request.user.email,
        }

    form = CheckoutForm(request.POST or None, initial=initial)
    payment_form = PaymentForm(request.POST or None)
    if request.method == 'POST' and form.is_valid() and payment_form.is_valid():
        with transaction.atomic():
            order = form.save(commit=False)
            order.user = request.user
            order.total_amount = grand_total
            order.status = 'awaiting_payment'
            order.save()

            for item in items:
                product = item['product']
                quantity = item['quantity']
                OrderItem.objects.create(
                    order=order,
                    product=product,
                    product_name=product.name,
                    price=product.price,
                    quantity=quantity,
                )
                if product.stock is not None and product.stock >= quantity:
                    product.stock -= quantity
                    product.save(update_fields=['stock'])

            payment = payment_form.save(commit=False)
            payment.order = order
            payment.save()

            cart.clear()

        # Notify shop(s), admins, and buyer after the transaction is committed.
        transaction.on_commit(lambda: notify_order_placed(order))
        messages.success(
            request,
            f'Thank you! Your order #{order.id} has been placed. '
            'Complete your bank or Telebirr transfer so an administrator can verify payment.',
        )
        return redirect('order_detail', order_id=order.id)

    return render(request, 'store/checkout.html', {
        'form': form,
        'payment_form': payment_form,
        'cart_items': items,
        'subtotal': subtotal,
        'shipping_cost': shipping,
        'grand_total': grand_total,
        'bank_name': settings.PAYMENT_BANK_NAME,
        'bank_account_name': settings.PAYMENT_BANK_ACCOUNT_NAME,
        'bank_account_number': settings.PAYMENT_BANK_ACCOUNT_NUMBER,
        'telebirr_number': settings.PAYMENT_TELEBIRR_NUMBER,
        'telebirr_name': settings.PAYMENT_TELEBIRR_NAME,
    })


@login_required
def order_history(request):
    # Administrators can inspect every order; buyers see only their own.
    orders = (
        Order.objects.all() if _is_admin(request.user) else request.user.orders.all()
    ).select_related('payment').prefetch_related('items')
    return render(request, 'store/order_history.html', {
        'orders': orders,
        'is_admin': _is_admin(request.user),
    })


@login_required
def order_detail(request, order_id):
    queryset = Order.objects.all() if _is_admin(request.user) else Order.objects.filter(user=request.user)
    order = get_object_or_404(
        queryset.prefetch_related('items', 'items__product', 'payment'),
        id=order_id,
    )
    subtotal = sum((item.line_total for item in order.items.all()), Decimal('0.00'))
    shipping_cost = max(Decimal('0.00'), order.total_amount - subtotal)
    return render(request, 'store/order_detail.html', {
        'order': order,
        'subtotal': subtotal,
        'shipping_cost': shipping_cost,
        'is_admin': _is_admin(request.user),
    })
