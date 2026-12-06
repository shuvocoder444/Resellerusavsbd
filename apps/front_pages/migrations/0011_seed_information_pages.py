from django.db import migrations


INFORMATION_PAGES = [
    {
        'title': 'Help & Support',
        'slug': 'help-support',
        'menu_group': 'footer_2',
        'order': 0,
        'content': (
            '<h2>Order support</h2>'
            '<p>To check or change your order, visit the Orders page in your account.</p>'
            '<h2>Contact us</h2>'
            '<p>Contact our support team with your order number, name, and a brief '
            'description of the issue.</p>'
        ),
    },
    {
        'title': 'Delivery Options',
        'slug': 'delivery-options',
        'menu_group': 'footer_2',
        'order': 1,
        'content': (
            '<h2>Delivery areas</h2>'
            '<p>Delivery is available in selected areas across Dhaka and Bangladesh. '
            'Availability and charges will be shown at checkout.</p>'
            '<h2>Delivery time</h2>'
            '<p>Delivery typically takes 2–7 working days, depending on the product '
            'and location.</p>'
        ),
    },
    {
        'title': 'Careers',
        'slug': 'careers',
        'menu_group': 'footer_1',
        'order': 0,
        'content': (
            '<h2>Join our team</h2>'
            '<p>DeshDoor is growing, and we are looking for talented people in '
            'technology, customer service, sales, and marketing.</p>'
            '<p>To apply for a role, contact support and include your CV and preferred '
            'area of interest.</p>'
        ),
    },
    {
        'title': 'Terms & Conditions',
        'slug': 'terms-conditions',
        'menu_group': 'footer_3',
        'order': 0,
        'content': (
            '<h2>General terms</h2>'
            '<p>By using DeshDoor, you agree to provide accurate information, use '
            'valid payment methods, and comply with applicable laws.</p>'
            '<h2>Orders and pricing</h2>'
            '<p>Availability, prices, and delivery information may change. Your order '
            'is confirmed after acceptance.</p>'
        ),
    },
    {
        'title': 'Privacy Policy',
        'slug': 'privacy-policy',
        'menu_group': 'footer_3',
        'order': 1,
        'content': (
            '<h2>Information we collect</h2>'
            '<p>We may collect your name, phone number, address, and other necessary '
            'information for accounts, orders, delivery, and support.</p>'
            '<h2>How we use information</h2>'
            '<p>Information is used to process orders, arrange delivery, provide '
            'customer support, and improve the website.</p>'
        ),
    },
    {
        'title': 'Track Your Order',
        'slug': 'track-your-order',
        'menu_group': 'footer_4',
        'order': 0,
        'content': (
            '<h2>View order status</h2>'
            '<p>Visit the Orders section of your account to view all orders and their '
            'current delivery status.</p>'
            '<p><a href="/accounts/customer/orders/">View My Orders</a></p>'
        ),
    },
    {
        'title': 'Return & Refund',
        'slug': 'return-refund',
        'menu_group': 'footer_4',
        'order': 1,
        'content': (
            '<h2>Return policy</h2>'
            '<p>You may request a return for an incorrect or defective product within '
            'the return period after delivery.</p>'
            '<h2>Refund</h2>'
            '<p>After verification and approval, refunds will be processed through '
            'the original payment method.</p>'
            '<p><a href="/accounts/customer/returns/">Submit a return request</a></p>'
        ),
    },
]


def create_information_pages(apps, schema_editor):
    Page = apps.get_model('front_pages', 'Page')
    for page_data in INFORMATION_PAGES:
        Page.objects.get_or_create(
            slug=page_data['slug'],
            defaults={
                key: value
                for key, value in page_data.items()
                if key != 'slug'
            },
        )


class Migration(migrations.Migration):

    dependencies = [
        ('front_pages', '0010_seed_about_deshdoor_page'),
    ]

    operations = [
        migrations.RunPython(create_information_pages, migrations.RunPython.noop),
    ]
