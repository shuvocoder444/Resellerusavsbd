from django.contrib.sitemaps import Sitemap

from .models import Product, Category
from .tag_utils import get_public_tag_entries


class ProductSitemap(Sitemap):
    changefreq = 'daily'
    priority = 0.9
    protocol = 'https'

    def items(self):
        return Product.objects.filter(
            is_active=True,
            status=Product.StatusChoice.PUBLISHED
        ).order_by('-updated_at')

    def lastmod(self, obj):
        return obj.updated_at


class CategorySitemap(Sitemap):
    changefreq = 'weekly'
    priority = 0.7
    protocol = 'https'

    def items(self):
        return Category.objects.filter(is_active=True).order_by('name')

    def lastmod(self, obj):
        return obj.created_at


class TagSitemap(Sitemap):
    changefreq = 'weekly'
    priority = 0.6
    protocol = 'https'

    def items(self):
        return get_public_tag_entries()

    def location(self, item):
        return f"/tag/{item['slug']}/"
