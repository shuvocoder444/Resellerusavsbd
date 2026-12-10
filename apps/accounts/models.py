from django.conf import settings
from django.contrib.auth.models import AbstractUser, UserManager
from django.db import models


def __getattr__(name):
    if name == 'VendorStore':
        from apps.vendor.models import VendorStore
        return VendorStore
    raise AttributeError(f'module {__name__!r} has no attribute {name!r}')


class AccountManager(UserManager):
    def create_superuser(self, username, email=None, password=None, **extra_fields):
        extra_fields.setdefault('role', 'SUPER_ADMIN')
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        return super().create_superuser(username, email, password, **extra_fields)

    def create_user(self, username, email=None, password=None, **extra_fields):
        extra_fields.setdefault('role', 'CUSTOMER')
        return super().create_user(username, email, password, **extra_fields)


class Account(AbstractUser):
    class Role(models.TextChoices):
        SUPER_ADMIN = 'SUPER_ADMIN', 'Super Admin'
        ADMIN = 'ADMIN', 'Admin'
        SELLER = 'SELLER', 'Seller'
        BD_VENDOR = 'BD_VENDOR', 'Bangladesh Vendor'
        USA_VENDOR = 'USA_VENDOR', 'USA Vendor'
        WMS = 'WMS', 'Warehouse Management'
        CUSTOMER = 'CUSTOMER', 'Customer'

    # Backward compatibility alias
    Role.VENDOR = 'SELLER'

    class Meta:
        permissions = [
            ('admin_access', 'Can access admin dashboard'),
            ('users_manage', 'Can manage user accounts'),
            ('catalog_manage', 'Can manage the product catalog'),
            ('orders_manage', 'Can manage all orders'),
            ('vendors_manage', 'Can manage vendors'),
            ('wms_access', 'Can access warehouse management'),
            ('vendor_access', 'Can access vendor portal'),
            ('products_manage_own', 'Can manage own products'),
            ('orders_manage_own', 'Can manage own orders'),
            ('customer_access', 'Can access customer portal'),
        ]

    class VendorStatus(models.TextChoices):
        NOT_APPLICABLE = 'NOT_APPLICABLE', 'Not applicable'
        PENDING = 'PENDING', 'Pending approval'
        APPROVED = 'APPROVED', 'Approved'
        REJECTED = 'REJECTED', 'Rejected'

    SellerStatus = VendorStatus

    # Override email to allow blank and null values
    email = models.EmailField(blank=True, null=True, unique=True) # Optional: keep unique=True if emails must still be unique when provided

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.CUSTOMER,
        db_index=True
    )
    phone_number = models.CharField(max_length=20, blank=True, null=True)
    vendor_status = models.CharField(
        max_length=20,
        choices=VendorStatus.choices,
        default=VendorStatus.NOT_APPLICABLE,
        db_index=True,
        verbose_name="সেলার স্ট্যাটাস"
    )
    is_paimart_verified = models.BooleanField(
        default=False,
        verbose_name="DeshiDoor ভেরিফাইড সেলার?"
    )
    avatar = models.ImageField(
        upload_to='avatars/',
        blank=True,
        null=True,
        verbose_name="প্রোফাইল ছবি"
    )
    gender = models.CharField(
        max_length=10,
        choices=[
            ('male', 'Male / পুরুষ'),
            ('female', 'Female / মহিলা'),
            ('other', 'Other / অন্যান্য'),
        ],
        blank=True,
        null=True,
        verbose_name="লিঙ্গ"
    )
    date_of_birth = models.DateField(
        blank=True,
        null=True,
        verbose_name="জন্ম তারিখ"
    )

    objects = AccountManager()

    def save(self, *args, **kwargs):
        if self.email == '':
            self.email = None

        # Map legacy 'VENDOR' string to 'SELLER'
        if self.role == 'VENDOR':
            self.role = self.Role.SELLER

        # 1. Automatic role detection for superuser
        if self.is_superuser:
            self.role = self.Role.SUPER_ADMIN

        # 2. Synchronize permissions based on role
        if self.role == self.Role.SUPER_ADMIN:
            self.is_superuser = True
            self.is_staff = True
        elif self.role == self.Role.ADMIN:
            self.is_staff = True
            if not self.is_superuser:
                self.is_superuser = False
        elif self.role in [self.Role.CUSTOMER, self.Role.SELLER, self.Role.BD_VENDOR, self.Role.USA_VENDOR, self.Role.WMS]:
            if not self.is_superuser:
                self.is_staff = False
                self.is_superuser = False

        if self.role not in [self.Role.SELLER, self.Role.BD_VENDOR, self.Role.USA_VENDOR]:
            self.vendor_status = self.VendorStatus.NOT_APPLICABLE
        elif self.vendor_status == self.VendorStatus.NOT_APPLICABLE:
            self.vendor_status = self.VendorStatus.PENDING
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.username} ({self.get_role_display()})"


class CustomerAddress(models.Model):
    class AddressType(models.TextChoices):
        HOME = 'HOME', 'Home / বাসা'
        OFFICE = 'OFFICE', 'Office / অফিস'
        OTHER = 'OTHER', 'Other / অন্যান্য'

    user = models.ForeignKey(
        'accounts.Account',
        on_delete=models.CASCADE,
        related_name='addresses',
        verbose_name="কাস্টমার"
    )
    full_name = models.CharField(max_length=150, verbose_name="প্রাপকের নাম")
    phone_number = models.CharField(max_length=20, verbose_name="ফোন নম্বর")
    district = models.CharField(max_length=100, verbose_name="জেলা")
    thana = models.CharField(max_length=100, verbose_name="থানা / উপজেলা")
    address = models.TextField(verbose_name="বিস্তারিত ঠিকানা (বাড়ি, রোড, এলাকা)")
    landmark = models.CharField(max_length=200, blank=True, null=True, verbose_name="নিকটস্থ পরিচিত স্থান (ঐচ্ছিক)")
    address_type = models.CharField(
        max_length=20,
        choices=AddressType.choices,
        default=AddressType.HOME,
        verbose_name="ঠিকানার ধরণ"
    )
    is_default_shipping = models.BooleanField(default=False, verbose_name="ডিফল্ট শিপিং ঠিকানা")
    is_default_billing = models.BooleanField(default=False, verbose_name="ডিফল্ট বিলিং ঠিকানা")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-is_default_shipping', '-created_at']
        verbose_name = "কাস্টমার ঠিকানা"
        verbose_name_plural = "কাস্টমার ঠিকানাসমূহ"

    def save(self, *args, **kwargs):
        if self.is_default_shipping:
            CustomerAddress.objects.filter(user=self.user, is_default_shipping=True).exclude(pk=self.pk).update(is_default_shipping=False)
        if self.is_default_billing:
            CustomerAddress.objects.filter(user=self.user, is_default_billing=True).exclude(pk=self.pk).update(is_default_billing=False)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.full_name} - {self.district}, {self.thana}"


from datetime import timedelta

from django.db import models
from django.utils import timezone


class PhoneOTP(models.Model):
    phone = models.CharField(max_length=15)
    otp = models.CharField(max_length=6)
    is_verified = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def is_valid(self):
        # OTP ৫ মিনিটের জন্য ভ্যালিড থাকবে
        return (timezone.now() - self.created_at) < timedelta(minutes=5)

    def __str__(self):
        return f"{self.phone} - {self.otp}"


class EmailVerificationOTP(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='email_verification_otp',
    )
    otp_hash = models.CharField(max_length=128, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    last_sent_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Email verification for {self.user.email}"
