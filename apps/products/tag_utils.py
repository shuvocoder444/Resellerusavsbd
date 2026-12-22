from django.utils.text import slugify

from .models import Product, Tag


def split_tags(value):
    return [tag.strip() for tag in (value or '').split(',') if tag.strip()]


def slugify_tag(value):
    return slugify(value, allow_unicode=True)


def get_public_tag_entries():
    tags_by_slug = {}
    for tag in Tag.objects.all():
        if tag.slug:
            tags_by_slug[tag.slug] = {
                'name': tag.name,
                'slug': tag.slug,
                'meta_title': tag.meta_title or tag.name,
                'meta_description': tag.meta_description or '',
            }

    product_tags = Product.objects.filter(
        is_active=True,
        status=Product.StatusChoice.PUBLISHED,
    ).exclude(tags__isnull=True).values_list('tags', flat=True)

    for product_tag_list in product_tags.iterator():
        for tag in split_tags(product_tag_list):
            tag_slug = slugify_tag(tag)
            if tag_slug and tag_slug not in tags_by_slug:
                tags_by_slug[tag_slug] = {
                    'name': tag,
                    'slug': tag_slug,
                    'meta_title': tag,
                    'meta_description': '',
                }

    return sorted(tags_by_slug.values(), key=lambda entry: (entry['name'] or '').casefold())
