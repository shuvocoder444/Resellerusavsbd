import django, os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()
from django.test import Client
from apps.accounts.models import Account
u = Account.objects.get(username='admin')
c = Client()
c.force_login(u)
urls = [
 '/accounts/dashboard/admin/vendors/?country=BD',
 '/accounts/dashboard/admin/vendors/?country=US',
 '/accounts/dashboard/admin/vendors/?status=pending',
 '/accounts/dashboard/admin/vendors/?q=test',
 '/accounts/dashboard/admin/customers/?q=test',
 '/accounts/dashboard/admin/customers/?status=active',
]
for url in urls:
    r = c.get(url)
    print(url, r.status_code)
    if r.status_code >= 400:
        print(r.content.decode('utf-8','replace')[:2000])
