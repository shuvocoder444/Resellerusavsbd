from django.utils.text import slugify

from .models import Product, Tag


def split_tags(value):
    return [tag.strip() for tag in (value or '').split(',') if tag.strip()]


def slugify_tag(value):
    return slugify(value, allow_unicode=True)


def get_public_tag_entries():
    tags_by_slug = {tag.slug: tag.name for tag in Tag.objects.filter(products__is_active=True, products__status=Product.StatusChoice.PUBLISHED).distinct()}
    product_tags = Product.objects.filter(
        is_active=True,
        status=Product.StatusChoice.PUBLISHED,
    ).exclude(tags__isnull=True).values_list('tags', flat=True)

    for product_tag_list in product_tags.iterator():
        for tag in split_tags(product_tag_list):
            tag_slug = slugify_tag(tag)
            if tag_slug:
                tags_by_slug.setdefault(tag_slug, tag)

    return [
        {'name': name, 'slug': tag_slug}
        for tag_slug, name in sorted(tags_by_slug.items(), key=lambda item: item[1].casefold())
    ]
