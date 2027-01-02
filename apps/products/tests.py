import base64
import io
import os
import shutil
import tempfile
from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from apps.accounts.models import Account
from apps.orders.models import Cart, CartItem, Order, OrderItem
from apps.products.forms import CategoryForm, ProductForm
from apps.products.models import Category, DealCampaign, DeliverySettings, Product, ProductVariant, Size
from apps.vendor.models import VendorStore


class CategoryFormTests(TestCase):
    def test_parent_category_choices_include_subcategory_ancestry(self):
        main_category = Category.objects.create(name='Electronics', slug='electronics')
        subcategory = Category.objects.create(
            name='Phones',
            slug='phones',
            parent=main_category,
        )
        nested_subcategory = Category.objects.create(
            name='Android',
            slug='android',
            parent=subcategory,
        )

        choices = dict(CategoryForm().fields['parent'].choices)

        self.assertEqual(choices[main_category.pk], 'Electronics')
        self.assertEqual(choices[subcategory.pk], 'Electronics > Phones')
        self.assertEqual(choices[nested_subcategory.pk], 'Electronics > Android')

    def test_name_is_optional_and_slug_is_required(self):
        form = CategoryForm(data={
            'name': '',
            'slug': 'category-without-name',
            'category_type': 'physical',
            'order': 0,
        })

        self.assertTrue(form.is_valid(), form.errors)

        missing_slug_form = CategoryForm(data={
            'name': 'Category',
            'category_type': 'physical',
            'order': 0,
        })
        self.assertFalse(missing_slug_form.is_valid())
        self.assertIn('slug', missing_slug_form.errors)

    def test_duplicate_slug_is_rejected(self):
        Category.objects.create(name='Existing Category', slug='existing-category')
        form = CategoryForm(data={'name': 'Another Category', 'slug': 'existing-category'})

        self.assertFalse(form.is_valid())
        self.assertIn('slug', form.errors)


class SizeManagementTests(TestCase):
    def setUp(self):
        admin = Account.objects.create_superuser(
            username='size_admin',
            email='size_admin@example.com',
            password='StrongPass123!',
        )
        self.client.force_login(admin)

    def test_size_crud_pages_create_update_list_and_delete_sizes(self):
        response = self.client.post(reverse('size_create'), {'name': 'XL'})
        self.assertRedirects(response, reverse('size_list'))
        size = Size.objects.get(name='XL')
        self.assertContains(self.client.get(reverse('size_list')), 'XL')

        response = self.client.post(
            reverse('size_update', args=[size.pk]),
            {'name': 'XXL'},
        )
        self.assertRedirects(response, reverse('size_list'))
        size.refresh_from_db()
        self.assertEqual(size.name, 'XXL')

        response = self.client.post(reverse('size_delete', args=[size.pk]))
        self.assertRedirects(response, reverse('size_list'))
        self.assertFalse(Size.objects.filter(pk=size.pk).exists())

    def test_product_variant_size_uses_managed_size_and_nulls_when_deleted(self):
        vendor = Account.objects.create_user(
            username='size_vendor',
            password='StrongPass123!',
            role=Account.Role.VENDOR,
            vendor_status=Account.VendorStatus.APPROVED,
        )
        product = Product.objects.create(
            vendor=vendor,
            title='Size test product',
            description='Product with a managed size.',
            price=Decimal('100.00'),
            image='products/test.jpg',
        )
        size = Size.objects.create(name='Medium')
        variant = ProductVariant.objects.create(
            product=product,
            size=size,
            price=Decimal('100.00'),
        )

        self.assertContains(
            self.client.get(reverse('product_edit', args=[product.pk])),
            f'<option value="{size.pk}" selected>Medium</option>',
        )

        size.delete()
        variant.refresh_from_db()
        self.assertIsNone(variant.size)

    def test_product_create_saves_selected_managed_size_to_variant(self):
        vendor = Account.objects.create_user(
            username='size_product_vendor',
            password='StrongPass123!',
            role=Account.Role.VENDOR,
            vendor_status=Account.VendorStatus.APPROVED,
        )
        size = Size.objects.create(name='Large')
        image_bytes = base64.b64decode('R0lGODlhAQABAAD/ACwAAAAAAQABAAACADs=')

        response = self.client.post(
            reverse('product_add'),
            {
                'vendor': vendor.pk,
                'title': 'Managed size product',
                'description': 'A product with a managed size.',
                'price': '150.00',
                'hs_code': '620442',
                'weight_unit': 'kg',
                'dimension_unit': 'cm',
                'product_in_transit': '0',
                'status': Product.StatusChoice.PUBLISHED,
                'shipping_type': Product.ShippingType.SELLER,
                'product_id_type': Product.ProductIDType.ISBN,
                'bsti_approval_status': 'none',
                'stock_qty': '',
                'variant_size[]': str(size.pk),
                'variant_price[]': '150.00',
                'variant_stock[]': '3',
                'image': SimpleUploadedFile(
                    'managed-size.gif',
                    image_bytes,
                    content_type='image/gif',
                ),
            },
        )

        self.assertEqual(response.status_code, 302)
        variant = ProductVariant.objects.get(product__title='Managed size product')
        self.assertEqual(variant.size, size)
        self.assertEqual(variant.product.hs_code, '620442')


class ProductCategoryLabelTests(TestCase):
    def setUp(self):
        self.main_category = Category.objects.create(
            name='Electronics',
            slug='electronics',
        )
        self.subcategory = Category.objects.create(
            name='Phones',
            slug='phones',
            parent=self.main_category,
        )

    def test_product_category_choices_show_main_and_subcategory_relationship(self):
        field = ProductForm().fields['category']

        self.assertEqual(
            field.label_from_instance(self.main_category),
            'Main Category: Electronics',
        )
        self.assertEqual(
            field.label_from_instance(self.subcategory),
            'Electronics > Phones',
        )

    def test_edit_form_shows_parent_for_selected_subcategory(self):
        form = ProductForm(instance=Product(category=self.subcategory))

        self.assertIn('Electronics &gt; Phones', str(form['category']))
        self.assertIn('selected', str(form['category']))


class ProductTagTests(TestCase):
    def setUp(self):
        self.vendor = Account.objects.create_user(
            username='tag_vendor',
            password='StrongPass123!',
            role=Account.Role.VENDOR,
            vendor_status=Account.VendorStatus.APPROVED,
        )
        self.product = Product.objects.create(
            vendor=self.vendor,
            title='Fashion Jacket',
            slug='fashion-jacket',
            description='A jacket.',
            price=Decimal('1200.00'),
            image='products/test.jpg',
            tags='Fashion, Men Fashion',
            is_active=True,
            status=Product.StatusChoice.PUBLISHED,
        )

    def test_offer_badge_is_shown_for_discounted_cart_items(self):
        self.product.old_price = Decimal('1500.00')
        self.product.save(update_fields=['old_price'])
        cart = Cart.objects.create(user=self.vendor)
        item = CartItem.objects.create(cart=cart, product=self.product)

        self.assertEqual(item.offer_badge_text, 'SPECIAL OFFER')
        self.assertEqual(item.offer_original_price, Decimal('1500.00'))

    def test_order_item_keeps_campaign_name_after_campaign_ends(self):
        campaign = DealCampaign.objects.create(
            name='Flash Sale',
            product_badge='FLASH SALE',
        )
        campaign.featured_products.add(self.product)
        cart = Cart.objects.create(user=self.vendor)
        cart_item = CartItem.objects.create(cart=cart, product=self.product)
        order = Order.objects.create(user=self.vendor)
        order_item = OrderItem.objects.create(
            order=order,
            product=self.product,
            quantity=cart_item.quantity,
            price=self.product.price,
            offer_badge_text=cart_item.offer_badge_text,
            offer_original_price=cart_item.offer_original_price,
        )

        campaign.is_active = False
        campaign.save(update_fields=['is_active'])

        self.assertEqual(order_item.offer_badge_text, 'Flash Sale')

    def test_existing_order_item_can_resolve_current_campaign_name(self):
        campaign = DealCampaign.objects.create(name='Flash Sale')
        campaign.featured_products.add(self.product)
        order = Order.objects.create(user=self.vendor)
        order_item = OrderItem.objects.create(
            order=order,
            product=self.product,
            quantity=1,
            price=self.product.price,
        )

        self.assertEqual(order_item.offer_display_name, 'Flash Sale')

    def test_product_in_campaign_category_shows_campaign_name(self):
        category = Category.objects.create(name='FMCG', slug='fmcg')
        self.product.category = category
        self.product.save(update_fields=['category'])
        campaign = DealCampaign.objects.create(
            name='Flash Sale',
            end_time=timezone.now() - timedelta(days=1),
        )
        campaign.categories.add(category)
        cart = Cart.objects.create(user=self.vendor)
        item = CartItem.objects.create(cart=cart, product=self.product)

        self.assertEqual(item.offer_badge_text, 'Flash Sale')

    def test_product_form_normalizes_and_deduplicates_tags(self):
        form = ProductForm(data={'tags': ' Fashion, men fashion, FASHION, , '})

        self.assertFalse(form.is_valid())
        self.assertEqual(form.cleaned_data['tags'], 'Fashion, men fashion')

    def test_product_variant_stock_defaults_to_unlimited(self):
        variant = ProductVariant.objects.create(
            product=self.product,
            price=Decimal('1200.00'),
        )

        self.assertIsNone(variant.stock)

    def test_blank_product_stock_defaults_to_unlimited_and_keeps_entered_value(self):
        self.assertIsNone(ProductForm()['stock_qty'].value())

        blank_stock_form = ProductForm(data={'stock_qty': ''})
        blank_stock_form.full_clean()
        self.assertIsNone(blank_stock_form.cleaned_data['stock_qty'])

        entered_stock_form = ProductForm(data={'stock_qty': '25'})
        entered_stock_form.full_clean()
        self.assertEqual(entered_stock_form.cleaned_data['stock_qty'], 25)

    def test_product_without_stock_quantity_is_unlimited_and_available(self):
        self.assertIsNone(self.product.stock_qty)
        self.assertTrue(self.product.is_in_stock)
        self.assertTrue(self.product.has_unlimited_stock)

    def test_product_slug_form_normalizes_bengali_text_and_rejects_empty_slug(self):
        form = ProductForm(data={'slug': 'আমি খাবো'})
        form.full_clean()
        self.assertEqual(form.cleaned_data['slug'], 'আমি-খাবো')

        invalid_form = ProductForm(data={'slug': '---'})
        invalid_form.full_clean()
        self.assertIn('slug', invalid_form.errors)

    def test_tag_archive_lists_exactly_matching_public_products(self):
        response = self.client.get(reverse('public_product_tag', args=['fashion']))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.product.title)
        self.assertContains(response, '<title>Fashion Products | DeshDoor</title>')

    def test_tag_archive_excludes_unpublished_products(self):
        draft = Product.objects.create(
            vendor=self.vendor,
            title='Draft Fashion Item',
            slug='draft-fashion-item',
            description='Not public.',
            price=Decimal('500.00'),
            image='products/test.jpg',
            tags='fashion',
            status=Product.StatusChoice.DRAFT,
        )

        response = self.client.get(reverse('public_product_tag', args=['fashion']))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.product.title)
        self.assertNotContains(response, draft.title)

    def test_tag_suggestions_include_matching_public_tags(self):
        response = self.client.get(reverse('tag_suggestions'), {'q': 'men'})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['tags'], [{'name': 'Men Fashion', 'slug': 'men-fashion'}])

    def test_tag_archive_is_in_sitemap(self):
        response = self.client.get(reverse('django.contrib.sitemaps.views.sitemap'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'https://testserver/tag/fashion/')

    def test_product_detail_links_to_tag_archives(self):
        response = self.client.get(reverse('product_detail', args=[self.product.slug]))

        self.assertContains(response, reverse('public_product_tag', args=['fashion']))
        self.assertContains(response, reverse('public_product_tag', args=['men-fashion']))


class PublicStorefrontTests(TestCase):
    def setUp(self):
        self.vendor = Account.objects.create_user(
            username='shop_vendor',
            password='StrongPass123!',
            role=Account.Role.VENDOR,
            vendor_status=Account.VendorStatus.APPROVED,
        )
        self.category = Category.objects.create(name='Electronics', slug='electronics')
        self.product = Product.objects.create(
            vendor=self.vendor,
            category=self.category,
            title='Smart Headphones',
            description='Noise cancelling headphones.',
            price=Decimal('1499.00'),
            old_price=Decimal('1899.00'),
            image='products/test.jpg',
            is_active=True,
            status=Product.StatusChoice.PUBLISHED,
        )

    def test_public_shop_page_loads(self):
        response = self.client.get(reverse('public_product_list'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Explore Products')

    def test_category_archive_page_loads_for_active_category_by_slug(self):
        response = self.client.get(reverse('category_detail', args=[self.category.slug]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.category.name)
        self.assertContains(response, f'<title>{self.category.name}</title>')
        self.assertNotContains(response, f'<title>{self.category.name} | DeshDoor</title>')

    def test_bengali_product_title_generates_a_resolvable_unicode_slug(self):
        self.product.title = 'বাংলা হেডফোন'
        self.product.slug = ''
        self.product.save()

        self.assertEqual(self.product.slug, 'বাংলা-হেডফোন')
        response = self.client.get(reverse('product_detail', args=[self.product.slug]))
        self.assertEqual(response.status_code, 200)

    def test_mobile_product_detail_add_to_cart_updates_cart(self):
        response = self.client.post(
            reverse('add_to_cart', args=[self.product.pk]),
            {'quantity': '1', 'next': reverse('cart')},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
            HTTP_ACCEPT='application/json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['cart_count'], 1)
        self.assertTrue(CartItem.objects.filter(product=self.product, quantity=1).exists())

        product_response = self.client.get(reverse('product_detail', args=[self.product.slug]))
        self.assertContains(product_response, 'id="mobileTopCartBadge">1</span>')

    def test_unlimited_stock_product_allows_cart_quantity_over_one_hundred(self):
        response = self.client.post(
            reverse('add_to_cart', args=[self.product.pk]),
            {'quantity': '150'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
            HTTP_ACCEPT='application/json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            CartItem.objects.filter(product=self.product, quantity=150).exists()
        )

    def test_shop_page_has_store_filter_section(self):
        response = self.client.get(reverse('public_product_list'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Store')

    def test_product_detail_page_loads_and_has_real_product_url(self):
        response = self.client.get(reverse('product_detail', args=[self.product.slug]))
        self.assertEqual(self.product.get_absolute_url(), f'/products/{self.product.slug}/')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.product.title)
        self.assertContains(response, f'<title>{self.product.title}</title>')
        self.assertNotContains(response, f'<title>{self.product.title} - DeshDoor</title>')
        self.assertContains(response, reverse('category_detail', args=[self.category.slug]))

    def test_product_detail_gallery_uses_object_fit_contain(self):
        response = self.client.get(reverse('product_detail', args=[self.product.slug]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '.main-image-container img#mainZoomImage')
        self.assertContains(response, 'object-fit: contain;')
        self.assertContains(response, 'aspect-ratio: 1 / 1;')
        self.assertContains(response, 'background: #ffffff;')

    def test_mobile_product_page_search_links_to_shop_search(self):
        response = self.client.get(reverse('product_detail', args=[self.product.slug]))

        self.assertContains(response, 'class="mobile-product-search"')
        self.assertContains(response, f'action="{reverse("public_product_list")}"')
        self.assertContains(response, 'type="search" name="q"')

        search_response = self.client.get(
            reverse('public_product_list'),
            {'q': self.product.title},
        )
        self.assertContains(search_response, self.product.title)

    def test_same_title_products_use_the_store_slug_in_their_urls(self):
        first_store = VendorStore.objects.create(
            owner=self.vendor,
            name='Headphone House',
            slug='headphone-house',
        )
        second_vendor = Account.objects.create_user(
            username='another_shop',
            password='StrongPass123!',
            role=Account.Role.VENDOR,
            vendor_status=Account.VendorStatus.APPROVED,
        )
        second_store = VendorStore.objects.create(
            owner=second_vendor,
            name='Audio Corner',
            slug='audio-corner',
        )
        first_product = Product.objects.create(
            vendor=self.vendor,
            title='Shared Headphones',
            description='First product.',
            price=Decimal('1000.00'),
            image='products/test.jpg',
        )
        second_product = Product.objects.create(
            vendor=second_vendor,
            title='Shared Headphones',
            description='Second product.',
            price=Decimal('1200.00'),
            image='products/test.jpg',
        )

        self.assertEqual(first_product.slug, second_product.slug)
        self.assertEqual(first_product.store_slug, first_store.slug)
        self.assertEqual(second_product.store_slug, second_store.slug)
        self.assertEqual(first_product.get_absolute_url(), f'/products/{first_product.slug}/')
        self.assertEqual(
            second_product.get_absolute_url(),
            f'/products/{second_product.slug}/{second_store.name.lower().replace(" ", "-")}/',
        )
        self.assertNotEqual(first_product.get_absolute_url(), second_product.get_absolute_url())
        self.assertEqual(self.client.get(first_product.get_absolute_url()).status_code, 200)
        second_response = self.client.get(second_product.get_absolute_url())
        self.assertEqual(second_response.status_code, 200)
        self.assertContains(second_response, second_product.title)

    def test_same_vendor_duplicate_title_adds_text_suffix_only_to_store_url(self):
        VendorStore.objects.create(
            owner=self.vendor,
            name='Headphone House',
            slug='headphone-house',
        )
        Product.objects.create(
            vendor=self.vendor,
            title='Repeated Headphones',
            description='First product.',
            price=Decimal('1000.00'),
            image='products/test.jpg',
        )
        duplicate = Product.objects.create(
            vendor=self.vendor,
            title='Repeated Headphones',
            description='Second product.',
            price=Decimal('1200.00'),
            image='products/test.jpg',
        )
        third_duplicate = Product.objects.create(
            vendor=self.vendor,
            title='Repeated Headphones',
            description='Third product.',
            price=Decimal('1300.00'),
            image='products/test.jpg',
        )

        self.assertEqual(duplicate.slug, 'repeated-headphones')
        self.assertEqual(
            duplicate.get_absolute_url(),
            '/products/repeated-headphones/headphone-house/',
        )
        self.assertRegex(
            third_duplicate.get_absolute_url(),
            r'^/products/repeated-headphones/headphone-house-[a-z]{12}/$',
        )
        duplicate_response = self.client.get(duplicate.get_absolute_url())
        self.assertEqual(duplicate_response.status_code, 200)
        self.assertContains(duplicate_response, duplicate.description)
        third_response = self.client.get(third_duplicate.get_absolute_url())
        self.assertEqual(third_response.status_code, 200)
        self.assertContains(third_response, third_duplicate.description)

    def test_product_create_post_accepts_duplicate_title(self):
        admin = Account.objects.create_superuser(
            username='product_admin',
            email='product_admin@example.com',
            password='StrongPass123!',
        )
        self.client.force_login(admin)
        image_bytes = base64.b64decode(
            'R0lGODlhAQABAAD/ACwAAAAAAQABAAACADs='
        )
        created_products = []

        for description in ('First description.', 'Second description.'):
            response = self.client.post(
                reverse('product_add'),
                {
                    'vendor': self.vendor.pk,
                    'title': 'Duplicate Product Title',
                    'description': description,
                    'price': '100.00',
                    'product_in_transit': '0',
                    'status': Product.StatusChoice.PUBLISHED,
                    'shipping_type': Product.ShippingType.SELLER,
                    'product_id_type': Product.ProductIDType.ISBN,
                    'bsti_approval_status': 'none',
                    'stock_qty': '',
                    'image': SimpleUploadedFile(
                        f'{description.split()[0].lower()}.gif',
                        image_bytes,
                        content_type='image/gif',
                    ),
                },
            )
            self.assertEqual(response.status_code, 302)
            created_products.append(Product.objects.get(description=description))

        self.assertEqual(created_products[0].slug, created_products[1].slug)

    def test_product_delivery_charges_use_global_settings_by_default(self):
        settings = DeliverySettings.objects.create()
        self.assertEqual(self.product.effective_delivery_charge_inside_dhaka, Decimal('60.00'))

        settings.inside_dhaka_charge = Decimal('100.00')
        settings.outside_dhaka_charge = Decimal('200.00')
        settings.save()
        product = Product.objects.get(pk=self.product.pk)

        self.assertEqual(product.effective_delivery_charge_inside_dhaka, Decimal('100.00'))
        self.assertEqual(product.effective_delivery_charge_outside_dhaka, Decimal('200.00'))

    def test_product_delivery_charge_can_override_global_settings(self):
        DeliverySettings.objects.create(
            inside_dhaka_charge=Decimal('100.00'),
            outside_dhaka_charge=Decimal('200.00'),
        )
        self.product.delivery_charge_inside_dhaka = Decimal('75.00')
        self.product.save()

        self.assertEqual(self.product.effective_delivery_charge_inside_dhaka, Decimal('75.00'))
        self.assertEqual(self.product.effective_delivery_charge_outside_dhaka, Decimal('200.00'))

    def test_product_cards_use_real_product_urls(self):
        response = self.client.get(reverse('public_product_list'))
        self.assertContains(response, self.product.get_absolute_url())
        self.assertContains(response, 'bx-cart-add')

    def test_frontend_layout_includes_header_and_footer(self):
        response = self.client.get(reverse('public_product_list'))
        self.assertContains(response, 'Pai')
        self.assertContains(response, 'About us')


class ImageOptimizationTests(TestCase):
    def setUp(self):
        self._media_dir = tempfile.mkdtemp()
        self._media_override = override_settings(MEDIA_ROOT=self._media_dir)
        self._media_override.enable()
        self.addCleanup(self._media_override.disable)
        self.addCleanup(shutil.rmtree, self._media_dir, True)
        self.vendor = Account.objects.create_user(
            username='image_vendor',
            password='StrongPass123!',
            role=Account.Role.VENDOR,
            vendor_status=Account.VendorStatus.APPROVED,
        )

    def _make_upload(self, width, height, fmt='JPEG', mode='RGB', name='large.jpg'):
        color = (200, 40, 40) if mode == 'RGB' else (200, 40, 40, 128)
        buffer = io.BytesIO()
        Image.new(mode, (width, height), color).save(buffer, format=fmt)
        raw = buffer.getvalue()
        content_type = 'image/png' if fmt == 'PNG' else 'image/jpeg'
        return SimpleUploadedFile(name, raw, content_type=content_type), len(raw)

    def test_oversized_product_image_is_resized_and_compressed(self):
        upload, original_size = self._make_upload(2400, 1600, fmt='JPEG', name='phone-photo.jpg')
        product = Product.objects.create(
            vendor=self.vendor,
            title='Optimized Photo Product',
            description='Image optimization test product.',
            price=Decimal('100.00'),
            image=upload,
        )

        product.refresh_from_db()
        self.assertTrue(product.image.name.endswith('.webp'))
        with Image.open(product.image.path) as saved:
            self.assertEqual(saved.format, 'WEBP')
            self.assertEqual(saved.size, (1200, 800))
        self.assertLess(os.path.getsize(product.image.path), original_size)

    def test_optimizer_keeps_alpha_and_limits_gallery_image_size(self):
        upload, _ = self._make_upload(2000, 1000, fmt='PNG', mode='RGBA', name='transparent.png')
        product = Product.objects.create(
            vendor=self.vendor,
            title='Transparent Image Product',
            description='Alpha preservation test product.',
            price=Decimal('100.00'),
            image=upload,
        )
        gallery_upload, _ = self._make_upload(1800, 900, fmt='PNG', mode='RGBA', name='gallery.png')
        gallery_image = product.gallery_images.create(image=gallery_upload)

        gallery_image.refresh_from_db()
        self.assertTrue(gallery_image.image.name.endswith('.webp'))
        with Image.open(gallery_image.image.path) as saved:
            self.assertEqual(saved.format, 'WEBP')
            self.assertEqual(saved.mode, 'RGBA')
            self.assertEqual(saved.size, (1200, 600))


class ProductWeightAndCartonTests(TestCase):
    def setUp(self):
        self.vendor = Account.objects.create_user(
            username='weight_vendor',
            password='StrongPass123!',
            role=Account.Role.BD_VENDOR,
            vendor_status=Account.VendorStatus.APPROVED,
        )
        self.category = Category.objects.create(name='Logistics', slug='logistics')

    def test_actual_and_volumetric_weight_calculation(self):
        product = Product.objects.create(
            vendor=self.vendor,
            category=self.category,
            title='Carton Box Item',
            price=Decimal('1200.00'),
            actual_weight=Decimal('1.500'),
            weight_unit='kg',
            carton_length=Decimal('30.00'),
            carton_width=Decimal('20.00'),
            carton_height=Decimal('25.00'),
            dimension_unit='cm',
        )
        # (30 * 20 * 25) / 5000 = 3.000 kg
        self.assertEqual(product.actual_weight_kg, Decimal('1.500'))
        self.assertEqual(product.volumetric_weight_kg, Decimal('3.000'))
        self.assertEqual(product.chargeable_weight_kg, Decimal('3.000'))

    def test_hs_code_is_saved_and_validated(self):
        product = Product.objects.create(
            vendor=self.vendor,
            category=self.category,
            title='Classified Item',
            price=Decimal('500.00'),
            hs_code='620442',
        )
        product.refresh_from_db()
        self.assertEqual(product.hs_code, '620442')
        hs_code_field = Product._meta.get_field('hs_code')
        self.assertEqual(hs_code_field.clean('620442', product), '620442')
        with self.assertRaises(ValidationError):
            hs_code_field.clean('12345', product)

    def test_variant_stores_weight_and_carton_dimensions(self):
        product = Product.objects.create(
            vendor=self.vendor,
            category=self.category,
            title='Variant Carton Item',
            price=Decimal('800.00'),
        )
        variant = ProductVariant.objects.create(
            product=product,
            color_name='Black',
            price=Decimal('850.00'),
            stock=10,
            variant_sku='VCI-BLK',
            actual_weight=Decimal('0.750'),
            carton_length=Decimal('20.00'),
            carton_width=Decimal('15.00'),
            carton_height=Decimal('10.00'),
        )
        self.assertEqual(variant.actual_weight, Decimal('0.750'))
        self.assertEqual(variant.carton_length, Decimal('20.00'))
        self.assertEqual(variant.carton_width, Decimal('15.00'))
        self.assertEqual(variant.carton_height, Decimal('10.00'))


class ProductApprovalProfitMarginAndAlertTests(TestCase):
    def setUp(self):
        self.admin = Account.objects.create_superuser(
            username='prod_admin', email='prod_admin@deshidoor.com', password='StrongPass123!'
        )
        self.vendor = Account.objects.create_user(
            username='margin_vendor',
            email='margin_vendor@example.com',
            phone_number='01700000099',
            password='StrongPass123!',
            role=Account.Role.BD_VENDOR,
            vendor_status=Account.VendorStatus.APPROVED,
        )
        self.category = Category.objects.create(name='MarginCat', slug='margin-cat')

    def test_effective_profit_margin_uses_subscription_commission_and_override(self):
        from apps.vendor.models import CommissionSetting, SellerSubscription, SubscriptionPlan
        CommissionSetting.objects.create(default_rate=Decimal('12.00'))
        plan = SubscriptionPlan.objects.create(
            name='Gold Plan', price=Decimal('500.00'), commission_rate=Decimal('7.50')
        )
        SellerSubscription.objects.create(seller=self.vendor, plan=plan, status='active')

        prod = Product.objects.create(
            vendor=self.vendor,
            category=self.category,
            title='Margin Test Item',
            price=Decimal('1000.00'),
            status=Product.StatusChoice.PENDING_APPROVAL,
        )
        # Uses active subscription commission rate (7.50%)
        self.assertEqual(prod.effective_profit_margin_percent, Decimal('7.50'))

        # Admin approves with per-product margin override (9.00%)
        self.client.force_login(self.admin)
        res = self.client.post(reverse('admin_product_approval'), {
            'product_id': prod.pk,
            'action': 'approve',
            'profit_margin_percent': '9.00',
            'approval_note': 'Approved with 9% margin',
        })
        self.assertEqual(res.status_code, 302)
        prod.refresh_from_db()
        self.assertEqual(prod.status, Product.StatusChoice.PUBLISHED)
        self.assertEqual(prod.effective_profit_margin_percent, Decimal('9.00'))

    def test_vendor_dashboard_shows_bd_usa_inventory_and_low_stock_alert(self):
        from apps.inventory_ledger.models import Currency, Warehouse, WarehouseStock
        bdt = Currency.objects.create(code='BDT', name='Taka', symbol='৳', is_base=True)
        usd = Currency.objects.create(code='USD', name='Dollar', symbol='$', is_base=False)
        bd_wh = Warehouse.objects.create(code='BD', name='BD WH', country_code='BD', default_currency=bdt)
        us_wh = Warehouse.objects.create(code='US', name='US WH', country_code='US', default_currency=usd)

        prod = Product.objects.create(
            vendor=self.vendor,
            category=self.category,
            title='Low Stock Alert Item',
            price=Decimal('500.00'),
        )
        WarehouseStock.objects.create(warehouse=bd_wh, product=prod, quantity_on_hand=2, reorder_level=5, cost_currency=bdt)
        WarehouseStock.objects.create(warehouse=us_wh, product=prod, quantity_on_hand=15, reorder_level=3, cost_currency=usd)

        self.client.force_login(self.vendor)
        res = self.client.get(reverse('vendor_dashboard'))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, 'BD Stock: 2')
        self.assertContains(res, 'USA Stock: 15')
        self.assertContains(res, 'Low Stock Alert Item')


class ProductShippingPlanSellerTests(TestCase):
    def setUp(self):
        self.admin = Account.objects.create_superuser(
            username='plan_admin',
            email='plan_admin@example.com',
            password='StrongPass123!',
        )
        self.usa_vendor = Account.objects.create_user(
            username='plan_usa_vendor',
            password='StrongPass123!',
            role=Account.Role.USA_VENDOR,
            vendor_status=Account.VendorStatus.APPROVED,
        )
        VendorStore.objects.create(owner=self.usa_vendor, name='USA Plan Store', slug='usa-plan-store', country='US')
        self.bd_vendor = Account.objects.create_user(
            username='plan_bd_vendor',
            password='StrongPass123!',
            role=Account.Role.BD_VENDOR,
            vendor_status=Account.VendorStatus.APPROVED,
        )
        VendorStore.objects.create(owner=self.bd_vendor, name='BD Plan Store', slug='bd-plan-store', country='BD')

    def test_usa_seller_plan_is_optional_but_bd_seller_plan_is_required(self):
        usa_form = ProductForm(user=self.usa_vendor)
        bd_form = ProductForm(user=self.bd_vendor)

        self.assertFalse(usa_form.fields['shipping_rate_plan'].required)
        self.assertTrue(bd_form.fields['shipping_rate_plan'].required)

    def test_usa_seller_can_create_product_without_shipping_rate_plan(self):
        self.client.force_login(self.usa_vendor)
        image_bytes = base64.b64decode('R0lGODlhAQABAAD/ACwAAAAAAQABAAACADs=')
        response = self.client.post(
            reverse('product_add'),
            {
                'vendor': self.usa_vendor.pk,
                'title': 'USA No Plan Product',
                'description': 'Product without shipping rate plan.',
                'price': '150.00',
                'product_in_transit': '0',
                'status': Product.StatusChoice.PUBLISHED,
                'shipping_type': Product.ShippingType.SELLER,
                'product_id_type': Product.ProductIDType.ISBN,
                'custom_measurement_type': 'both',
                'bsti_approval_status': 'none',
                'stock_qty': '',
                'image': SimpleUploadedFile('usa-no-plan.gif', image_bytes, content_type='image/gif'),
            },
        )
        self.assertEqual(response.status_code, 302)
        product = Product.objects.get(title='USA No Plan Product')
        self.assertIsNone(product.shipping_rate_plan)

    def test_add_product_template_has_tags_in_pricing_and_no_tax_option(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse('product_add'))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode('utf-8')

        self.assertNotIn('Tax Option', html)
        self.assertNotIn('Charge Tax', html)
        pricing_index = html.index('Base Pricing & Inventory')
        tags_index = html.index('tagDropdownContainer')
        shipping_card_index = html.index('shippingRatePlanCard')
        self.assertLess(pricing_index, tags_index)
        self.assertLess(tags_index, shipping_card_index)
