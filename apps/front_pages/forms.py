from django import forms
from django_ckeditor_5.widgets import CKEditor5Widget

from .models import Page


class PageForm(forms.ModelForm):
    content = forms.CharField(widget=CKEditor5Widget(config_name='extends'))

    class Meta:
        model = Page
        fields = ['title', 'slug', 'menu_group', 'content']  # এখানে 'menu_group' যোগ করা হয়েছে
        widgets = {
            'title': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Enter page title here...'
            }),
            'slug': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Leave blank to auto-generate from title...'
            }),
            'menu_group': forms.Select(attrs={
                'class': 'form-select',  # ড্রপডাউনের জন্য বুটস্ট্রাপ ক্লাস
            }),
        }



from django import forms

from .models import Slider


class SliderForm(forms.ModelForm):
    class Meta:
        model = Slider
        fields = ['title', 'subtitle', 'image', 'button_text', 'button_url', 'is_active']
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'টাইটেল লিখুন'}),
            'subtitle': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'সাবটাইটেল লিখুন'}),
            'image': forms.ClearableFileInput(attrs={'class': 'form-control'}),
            'button_text': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'যেমন: Shop Now'}),
            'button_url': forms.URLIdField(attrs={'class': 'form-control', 'placeholder': 'https://example.com'}) if hasattr(forms, 'URLIdField') else forms.URLInput(attrs={'class': 'form-control', 'placeholder': 'https://example.com'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }
