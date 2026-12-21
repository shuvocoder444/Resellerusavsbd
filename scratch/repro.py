import django, os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()
from django.test import Client
from apps.accounts.models import Account
u = Account.objects.get(username='admin')
c = Client()
c.force_login(u)
for url in ['/accounts/dashboard/admin/vendors/', '/accounts/dashboard/admin/customers/', '/accounts/dashboard/admin/users/']:
    r = c.get(url)
    print(url, r.status_code)
    if r.status_code >= 400:
        print(r.content.decode('utf-8', 'replace')[:4000])
