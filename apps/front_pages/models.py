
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

    def __str__(self):
        return self.title

    class Meta:
        verbose_name = "স্লাইডার"
        verbose_name_plural = "স্লাইডারসমূহ"
        ordering = ['-created_at']
