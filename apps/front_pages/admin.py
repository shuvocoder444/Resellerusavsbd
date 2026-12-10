from django.contrib import admin
from .models import ContactMessage, CustomerServiceSettings, Page, Slider

admin.site.register(Page)
admin.site.register(Slider)
admin.site.register(CustomerServiceSettings)
admin.site.register(ContactMessage)
