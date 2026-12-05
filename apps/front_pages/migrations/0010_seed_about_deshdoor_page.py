from django.db import migrations


def create_about_page(apps, schema_editor):
    Page = apps.get_model('front_pages', 'Page')
    page, created = Page.objects.get_or_create(
        slug='about-deshdoor',
        defaults={
            'title': 'About DeshDoor',
            'content': (
                '<h2>About DeshDoor</h2>'
                '<p>Welcome to DeshDoor, your online destination for discovering '
                'and shopping for products.</p>'
                '<p>Explore our store to see the products currently available.</p>'
            ),
            'menu_group': 'footer_1',
            'order': 0,
        },
    )
    if not created and page.menu_group != 'footer_1':
        page.menu_group = 'footer_1'
        page.save(update_fields=['menu_group'])


class Migration(migrations.Migration):

    dependencies = [
        ('front_pages', '0009_alter_page_menu_group'),
    ]

    operations = [
        migrations.RunPython(create_about_page, migrations.RunPython.noop),
    ]
