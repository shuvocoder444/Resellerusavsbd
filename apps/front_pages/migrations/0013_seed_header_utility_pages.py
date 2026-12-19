from django.db import migrations


def seed_header_pages(apps, schema_editor):
    Page = apps.get_model("front_pages", "Page")
    items = [
        ("deshdoor-live", "DeshDoor Live", 1),
        ("customer-service", "Customer Service", 2),
        ("todays-deals", "Today's Deals", 3),
    ]
    for slug, title, order in items:
        Page.objects.get_or_create(
            slug=slug,
            defaults={
                "title": title,
                "content": f"<h2>{title}</h2>",
                "menu_group": "header",
                "order": order,
            },
        )


def unseed_header_pages(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("front_pages", "0012_contactmessage_customerservicesettings"),
    ]

    operations = [
        migrations.RunPython(seed_header_pages, unseed_header_pages),
    ]
