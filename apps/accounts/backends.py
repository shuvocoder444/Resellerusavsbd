from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.db.models import Q

from apps.setting.utils import clean_bangladeshi_phone

User = get_user_model()


class PhoneOrEmailBackend(ModelBackend):
    """
    Custom authentication backend that allows all user types (Admin, Seller, Customer)
    to log in using either their Phone Number, Email, or Username (plus password).
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        if not username or not password:
            return None

        identifier = str(username).strip()

        # Build set of phone representations if identifier contains digits
        phone_variants = [identifier]
        digits = ''.join(filter(str.isdigit, identifier))
        if digits:
            clean_11, full_88 = clean_bangladeshi_phone(identifier)
            phone_variants.extend([digits, clean_11, full_88, f"+{full_88}"])
        phone_variants = list(set(phone_variants))

        # 1. Search candidates by username, email, or phone number variants
        q_filter = (
            Q(username__iexact=identifier) |
            Q(email__iexact=identifier) |
            Q(phone_number__in=phone_variants)
        )
        if len(digits) >= 10:
            q_filter |= Q(phone_number__endswith=digits[-10:])

        candidates = User.objects.filter(q_filter).distinct()


        # 2. Iterate candidates to verify password (handles multiple accounts with same phone or username fallback)
        for user in candidates:
            if user.check_password(password) and self.user_can_authenticate(user):
                return user

        return None
