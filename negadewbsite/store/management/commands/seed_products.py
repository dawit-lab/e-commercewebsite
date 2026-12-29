from django.core.management.base import BaseCommand

from store.models import Category, Product

CATEGORIES = [
    {
        'name': 'Coffee & Spices',
        'slug': 'coffee-spices',
        'description': 'Freshly roasted Ethiopian coffee beans, aromatic spice blends, and pure honey.',
        'icon': 'coffee',
        'order': 1,
    },
    {
        'name': 'Traditional Clothing',
        'slug': 'traditional-clothing',
        'description': 'Handwoven cotton shemma, netela wraps, and classic Habesha attire.',
        'icon': 'clothing',
        'order': 2,
    },
    {
        'name': 'Handicrafts & Decor',
        'slug': 'handicrafts-decor',
        'description': 'Authentic jebena coffee sets, colorful woven baskets, and artisan home decor.',
        'icon': 'craft',
        'order': 3,
    },
    {
        'name': 'Leather & Jewelry',
        'slug': 'leather-jewelry',
        'description': 'Handcrafted leather bags, backpacks, and gold-plated jewelry.',
        'icon': 'bag',
        'order': 4,
    },
    {
        'name': 'Electronics',
        'slug': 'electronics',
        'description': 'Wireless headphones, smart watches, earbuds, and portable speakers.',
        'icon': 'electronics',
        'order': 5,
    },
    {
        'name': 'Beauty & Wellness',
        'slug': 'beauty-wellness',
        'description': 'Natural shea butter, botanical oils, and signature fragrances.',
        'icon': 'beauty',
        'order': 6,
    },
]

PRODUCTS = [
    # Coffee & Spices
    dict(name='Yirgacheffe Whole Bean Coffee 1kg', category='coffee-spices', price='24.99', compare_at_price='29.99',
         stock=65, image='images/products/coffee.svg', is_featured=True,
         short_description='Single-origin Ethiopian Arabica with floral notes and a bright citrus finish.',
         description='Sourced from smallholder farms in the Yirgacheffe highlands, this specialty-grade Arabica coffee is medium-roasted to preserve its delicate jasmine aroma, bergamot brightness, and clean honeyed sweetness. Ideal for pour-over, French press, or traditional jebena brewing.'),
    dict(name='Sidamo Dark Roast Coffee 500g', category='coffee-spices', price='14.50', compare_at_price='',
         stock=90, image='images/products/coffee-roast.svg', is_featured=False,
         short_description='Rich, full-bodied dark roast with notes of dark chocolate and spice.',
         description='A bold, full-bodied roast from the Sidamo region. Deep cocoa undertones and a velvety crema make it perfect for espresso lovers. Freshly packed in a 500g valve-sealed bag to lock in aroma.'),
    dict(name='Berbere Spice Blend 200g', category='coffee-spices', price='11.99', compare_at_price='14.00',
         stock=140, image='images/products/berbere.svg', is_featured=True,
         short_description='Authentic sun-dried chili blend with korarima, garlic, and fenugreek.',
         description='The heart of Ethiopian cooking. Our berbere blend combines sun-dried red chilies with cardamom, korarima, fenugreek, ginger, and holy basil. Perfect for stews, marinades, and roasted vegetables.'),
    dict(name='Pure White Honey 1kg', category='coffee-spices', price='28.00', compare_at_price='32.00',
         stock=45, image='images/products/honey.svg', is_featured=False,
         short_description='Raw, unfiltered white honey from the highlands of Bale.',
         description='Creamy, delicate, and naturally sweet. Harvested from wild forest blossoms in the Bale mountains, this raw white honey is cold-extracted and never heated, preserving all its natural enzymes.'),

    # Traditional Clothing
    dict(name='Handwoven Shemma Wrap', category='traditional-clothing', price='39.99', compare_at_price='49.99',
         stock=40, image='images/products/shemma.svg', is_featured=True,
         short_description='Soft hand-loomed cotton wrap with traditional colorful tibeb border.',
         description='Woven by skilled artisans on traditional wooden looms, this lightweight cotton shemma is breathable, soft on the skin, and finished with an authentic multi-colored tibeb border. Wear it as a wrap, shawl, or layered over modern outfits.'),
    dict(name='Gold-Border Netela Shawl', category='traditional-clothing', price='44.00', compare_at_price='',
         stock=35, image='images/products/netela.svg', is_featured=False,
         short_description='Elegant two-panel cotton shawl finished with shimmering gold-thread trim.',
         description='A classic ceremonial netela featuring fine Ethiopian cotton and a golden woven tibeb border. Generously sized at 180 x 100 cm and finished with hand-twisted fringe.'),

    # Handicrafts & Decor
    dict(name='Traditional Jebena Coffee Set', category='handicrafts-decor', price='54.00', compare_at_price='65.00',
         stock=25, image='images/products/jebena.svg', is_featured=True,
         short_description='Handcrafted black clay jebena pot with four decorated sini cups.',
         description='Complete your coffee ceremony with a hand-molded clay jebena and four hand-painted porcelain sini cups on saucers. Each pot is shaped and fired by artisans in Addis Ababa.'),
    dict(name='Colorful Mesob Basket', category='handicrafts-decor', price='34.50', compare_at_price='',
         stock=30, image='images/products/basket.svg', is_featured=True,
         short_description='Handwoven serving basket with geometric patterns and lid.',
         description='A vibrant, hand-woven mesob basket made from natural grasses and palm leaves dyed with traditional pigments. Use it for serving injera and flatbreads, or as a striking decorative piece.'),
    dict(name='Brass Accent Lantern', category='handicrafts-decor', price='42.00', compare_at_price='52.00',
         stock=22, image='images/products/lantern.svg', is_featured=False,
         short_description='Warm-glow decorative lantern with hand-finished metalwork.',
         description='Cast-metal frame with glass panels that diffuse candlelight into a warm, cozy glow. Suitable for indoor side tables, patios, and special occasions.'),

    # Leather & Jewelry
    dict(name='Premium Leather Satchel Bag', category='leather-jewelry', price='89.00', compare_at_price='115.00',
         stock=28, image='images/products/leather-bag.svg', is_featured=True,
         short_description='Full-grain leather messenger bag with brass buckles and padded strap.',
         description='Crafted from vegetable-tanned full-grain Ethiopian leather that develops a rich patina over time. Fits a 15-inch laptop, documents, and daily essentials, with solid brass hardware.'),
    dict(name='Leather Travel Backpack', category='leather-jewelry', price='109.00', compare_at_price='',
         stock=20, image='images/products/backpack.svg', is_featured=False,
         short_description='Spacious tan leather backpack with multiple compartments.',
         description='A rugged yet refined everyday backpack made from supple tan leather. Features a padded laptop sleeve, quick-access front pocket, and adjustable shoulder straps.'),
    dict(name='Gold-Plated Cross Pendant Necklace', category='leather-jewelry', price='49.00', compare_at_price='60.00',
         stock=50, image='images/products/cross-necklace.svg', is_featured=False,
         short_description='Intricate Ethiopian cross pendant in 18k gold plating on a fine chain.',
         description='Inspired by historic Ethiopian processional crosses, this detailed openwork pendant is plated in 18-karat gold and hangs from a durable 50 cm chain. Hypoallergenic and tarnish-resistant.'),

    # Electronics
    dict(name='Wireless Noise-Cancelling Headphones', category='electronics', price='79.99', compare_at_price='99.99',
         stock=60, image='images/products/headphones.svg', is_featured=True,
         short_description='Over-ear Bluetooth headphones with active noise cancellation and 40h battery.',
         description='Immersive sound with active noise cancellation, plush memory-foam ear cushions, and up to 40 hours of playback on a single charge. Includes USB-C fast charging and built-in microphone for clear calls.'),
    dict(name='Smart Fitness Watch', category='electronics', price='59.99', compare_at_price='',
         stock=75, image='images/products/watch.svg', is_featured=False,
         short_description='Touchscreen smartwatch with heart-rate tracking and sleep monitor.',
         description='Track workouts, heart rate, blood oxygen, and sleep quality on a vibrant color touchscreen. Water-resistant up to 5ATM with 10-day battery life and smartphone notifications.'),
    dict(name='True Wireless Earbuds', category='electronics', price='34.99', compare_at_price='45.00',
         stock=110, image='images/products/earbuds.svg', is_featured=False,
         short_description='Compact Bluetooth earbuds with charging case and touch controls.',
         description='Crisp audio in a pocket-sized design. Enjoy 6 hours of listening per charge plus 24 extra hours with the charging case. Touch controls handle music, calls, and voice assistants.'),
    dict(name='Portable Bluetooth Speaker', category='electronics', price='29.99', compare_at_price='',
         stock=85, image='images/products/speaker.svg', is_featured=False,
         short_description='Punchy waterproof speaker with 12-hour battery life.',
         description='Take big sound anywhere with this compact IPX6 water-resistant speaker. Delivers deep bass, crisp highs, and Bluetooth 5.3 connectivity up to 15 meters.'),

    # Beauty & Wellness
    dict(name='Natural Shea Butter & Argan Oil Set', category='beauty-wellness', price='26.50', compare_at_price='32.00',
         stock=48, image='images/products/sheabutter.svg', is_featured=False,
         short_description='Whipped unrefined shea butter paired with pure cold-pressed argan oil.',
         description='Deeply nourish dry skin and hair with raw unrefined shea butter and pure Moroccan argan oil. Free from parabens, sulfates, and synthetic fragrances.'),
    dict(name='Oud Amber Eau de Parfum', category='beauty-wellness', price='62.00', compare_at_price='',
         stock=32, image='images/products/perfume.svg', is_featured=False,
         short_description='Warm amber, oud wood, and spice fragrance in an elegant glass bottle.',
         description='A rich, long-lasting eau de parfum blending smoky oud, golden amber, cardamom, and vanilla. Presented in a heavyweight glass bottle with a matte black cap.'),
]


class Command(BaseCommand):
    help = 'Seed categories and sample products for the Negade storefront.'

    def handle(self, *args, **options):
        category_map = {}
        for data in CATEGORIES:
            category, _ = Category.objects.update_or_create(
                slug=data['slug'],
                defaults={
                    'name': data['name'],
                    'description': data['description'],
                    'icon': data['icon'],
                    'order': data['order'],
                },
            )
            category_map[data['slug']] = category

        created_count = 0
        for data in PRODUCTS:
            defaults = dict(data)
            category_slug = defaults.pop('category')
            defaults['category'] = category_map[category_slug]
            if defaults.get('compare_at_price') == '':
                defaults['compare_at_price'] = None

            _, created = Product.objects.update_or_create(
                slug=self._slugify(data['name']),
                defaults=defaults,
            )
            if created:
                created_count += 1

        self.stdout.write(self.style.SUCCESS(
            f'Seeded {len(CATEGORIES)} categories and {len(PRODUCTS)} products ({created_count} new).'
        ))

    @staticmethod
    def _slugify(name):
        from django.utils.text import slugify
        return slugify(name)
