import os
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

from config.wsgi import application

try:
    _marker = os.path.join(BASE_DIR, "tmp", ".migrated_vendor_0008")
    if not os.path.exists(_marker):
        from django.core.management import call_command
        call_command("migrate", "vendor", "--noinput")
        os.makedirs(os.path.dirname(_marker), exist_ok=True)
        with open(_marker, "w") as _f:
            _f.write("ok")
except Exception:
    pass
