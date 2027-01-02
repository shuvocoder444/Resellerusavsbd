
from django.db import models
from django.utils.text import slugify
from django_ckeditor_5.fields import CKEditor5Field


class Page(models.Model):
    MENU_GROUPS = (
            ('none', 'None / Unassigned'),
            ('header', 'Header Menu'),
            ('footer_1', 'Footer 1'),
            ('footer_2', 'Footer 2'),
            ('footer_3', 'Footer 3'),
            ('footer_4', 'Footer 4'),
            ('all_categories', 'All Categories Menu'),
        )

    title = models.CharField(max_length=200)
    slug = models.SlugField(unique=True, blank=True, null=True)
    content = CKEditor5Field('Content', config_name='extends')
    menu_group = models.CharField(
            max_length=50,
            choices=MENU_GROUPS,
            default='none',
            null=True,
            blank=True
        )
    order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.title)
            slug = base_slug
            counter = 1
            while Page.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base_slug}-{counter}"
                counter += 1
            self.slug = slug
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.title} ({self.get_menu_group_display()})"






from django.db import models


class Slider(models.Model):
    title = models.CharField(max_length=200,blank=True, null=True, verbose_name="স্লাইডার টাইটেল")
    subtitle = models.CharField(max_length=300, blank=True, null=True, verbose_name="সাবটাইটেল")
    image = models.ImageField(upload_to='sliders/', verbose_name="স্লাইডার ইমেজ")
    button_text = models.CharField(max_length=50, blank=True, null=True, verbose_name="বাটনের লেখা")
    button_url = models.URLField(blank=True, null=True, verbose_name="বাটনের লিংক")
    is_active = models.BooleanField(default=True, verbose_name="সক্রিয় আছে কি?")
    created_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        from apps.products.image_utils import BANNER_MAX, optimize_model_images

        optimize_model_images(self, [('image', BANNER_MAX)])
        super().save(*args, **kwargs)

    def __str__(self):
        return self.title

    class Meta:
        verbose_name = "স্লাইডার"
        verbose_name_plural = "স্লাইডারসমূহ"
        ordering = ['-created_at']


class CustomerServiceSettings(models.Model):
    """Admin-controlled Customer Service & Contact Page configuration."""

    hero_title = models.CharField(max_length=150, default="DeshDoor Customer Service")
    hero_subtitle = models.CharField(
        max_length=300,
        default="Need help with an order, shipping (USA to BD), or seller support? Our team is ready to assist you.",
    )
    support_email = models.EmailField(default="support@deshidoor.com")
    bd_phone = models.CharField(max_length=40, default="+880 1700-000000")
    usa_phone = models.CharField(max_length=40, default="+1 (555) 000-0000")
    whatsapp_number = models.CharField(max_length=40, blank=True, default="+880 1700-000000")
    bd_office_address = models.CharField(max_length=255, default="Dhaka, Bangladesh")
    usa_office_address = models.CharField(max_length=255, default="New York, USA")
    support_hours = models.CharField(max_length=120, default="Sat – Thu · 9:00 AM – 8:00 PM (BST)")
    is_contact_form_enabled = models.BooleanField(default=True)
    announcement_note = models.TextField(blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Customer Service Setting"
        verbose_name_plural = "Customer Service Settings"

    @classmethod
    def get_solo(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def __str__(self):
        return self.hero_title


class ContactMessage(models.Model):
    """Customer inquiry / support ticket submitted from Customer Service contact form."""

    class Status(models.TextChoices):
        NEW = 'NEW', 'New'
        IN_PROGRESS = 'IN_PROGRESS', 'In Progress'
        RESOLVED = 'RESOLVED', 'Resolved'

    name = models.CharField(max_length=120)
    email = models.EmailField()
    phone = models.CharField(max_length=30, blank=True)
    order_id = models.CharField(max_length=60, blank=True)
    subject = models.CharField(max_length=200)
    message = models.TextField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.NEW, db_index=True)
    admin_note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Contact Message"
        verbose_name_plural = "Contact Messages"
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.subject} ({self.name} - {self.status})"
