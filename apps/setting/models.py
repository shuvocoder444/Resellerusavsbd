
from django.db import models


class AttendenceSetting(models.Model):
    website_name = models.CharField(max_length=255, default="My Institute Portal Layout", null=True, blank=True)
    send_id_token = models.CharField(max_length=255, null=True, blank=True)

    reg_sms = models.TextField(
        null=True,
        blank=True,
        default="প্রিয় [name], স্বাগতম! পোর্টালে লগইন করতে ব্যবহার করুন Username: [phone] এবং Password: [phone]",
        verbose_name="Registration SMS",
    )
    login_sms = models.TextField(
        null=True,
        blank=True,
        default="প্রিয় [name], আপনার লগইন ওটিপি কোড হলো [otp]",
        verbose_name="Login SMS Template",
    )
    order_sms = models.TextField(
        null=True,
        blank=True,
        default="প্রিয় [name], আপনার অর্ডার #[order_id] সফলভাবে কনফার্ম হয়েছে। ধন্যবাদ!",
        verbose_name="Order Confirm SMS",
    )

    def __str__(self):
        return self.website_name or "SMS Settings"



    created_at = models.DateTimeField(auto_now_add=True, null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True, null=True, blank=True)

    def __str__(self):
        return self.website_name or "Attendance Setting"





# apps/setting/models.py (অথবা আপনার সুবিধাজনক কোনো অ্যাপের models.py তে)
from django.db import models


class SMSLog(models.Model):
    SMS_TYPES = [
        ('registration', 'Registration Welcome'),
        ('approval', 'Admission Approval'),
    ]

    student_name = models.CharField(max_length=255, blank=True, null=True)
    phone = models.CharField(max_length=20)
    message = models.TextField()
    sms_type = models.CharField(max_length=20, choices=SMS_TYPES, default='registration')
    status = models.CharField(max_length=20, default='success') # success, failed
    error_message = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at'] # নতুন এসএমএসগুলো সবার উপরে দেখাবে

    def __str__(self):
        return f"{self.student_name} - {self.phone} ({self.get_sms_type_display()})"





from django.db import models


class SiteSetting(models.Model):
    # --- Institution Information ---
    institution_name = models.CharField(max_length=250, blank=True, null=True, default="JBDIT")
    email = models.EmailField(max_length=105, blank=True, null=True, default="JBDIT@gmail.com")
    post_office = models.CharField(max_length=101, blank=True, null=True, default="JBDIT")
    location_address = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        verbose_name="Location Address"
    )
    upozila = models.CharField(max_length=100, blank=True, null=True, default="JBDIT")
    district = models.CharField(max_length=100, blank=True, null=True, default="Rajshahi")
    eiin = models.CharField(max_length=20, blank=True, null=True)
    school_code = models.CharField(max_length=50, blank=True, null=True)
    established_at = models.CharField(max_length=10, blank=True, null=True)
    phone_number = models.CharField(max_length=20, blank=True, null=True)
    map_link = models.URLField(max_length=500, blank=True, null=True)

    # --- Extra Institution Details ---
    description = models.TextField(blank=True, null=True, verbose_name="Institution Description")
    copyright_text = models.CharField(max_length=255, blank=True, null=True, verbose_name="Copyright Text")

    # --- Weekend & Status ---
    friday = models.BooleanField(default=True,blank=True, null=True, verbose_name="Friday")
    saturday = models.BooleanField(default=True,blank=True, null=True, verbose_name="Saturday")
    sunday = models.BooleanField(default=False, blank=True, null=True,verbose_name="Sunday")
    monday = models.BooleanField(default=False,blank=True, null=True, verbose_name="Monday")
    tuesday = models.BooleanField(default=False, blank=True, null=True, verbose_name="Tuesday")
    wednesday = models.BooleanField(default=False, blank=True, null=True, verbose_name="Wednesday")
    thursday = models.BooleanField(default=False, blank=True, null=True, verbose_name="Thursday")



# --- Media Elements ---
    banner = models.ImageField(upload_to='site_settings/', blank=True, null=True)

    left_banner = models.ImageField(upload_to='site_settings/banners/', blank=True, null=True, verbose_name="Left Banner")
    left_banner_url = models.URLField(max_length=500, blank=True, null=True, verbose_name="Left Banner Link")

    right_banner = models.ImageField(upload_to='site_settings/banners/', blank=True, null=True, verbose_name="Right Banner")
    right_banner_url = models.URLField(max_length=500, blank=True, null=True, verbose_name="Right Banner Link")

    logo = models.ImageField(upload_to='site_settings/logo_fav/', blank=True, null=True)
    favicon = models.ImageField(upload_to='site_settings/logo_fav/', blank=True, null=True)

    # --- Payment & App Images ---
    payment_image = models.ImageField(upload_to='site_settings/payment/', blank=True, null=True, verbose_name="Payment Gateway/Methods Image")
    android_app_image = models.ImageField(upload_to='site_settings/apps/', blank=True, null=True, verbose_name="Android App QR/Badge Image")
    apple_app_image = models.ImageField(upload_to='site_settings/apps/', blank=True, null=True, verbose_name="Apple App QR/Badge Image")

    # --- Social Media Links ---
    facebook_url = models.URLField(blank=True, null=True, verbose_name="Facebook Link")
    twitter_url = models.URLField(blank=True, null=True, verbose_name="Twitter Link")
    linkedin_url = models.URLField(blank=True, null=True, verbose_name="LinkedIn Link")
    instagram_url = models.URLField(blank=True, null=True, verbose_name="Instagram Link")
    youtube_url = models.URLField(blank=True, null=True, verbose_name="YouTube Link")

    # --- Custom Button Field ---
    button_text = models.CharField(max_length=50, blank=True, null=True, verbose_name="Button Text")
    button_url = models.URLField(blank=True, null=True, verbose_name="Button URL/Link")

    # --- PDF Banners ---
    student_admission_pdf_banner = models.ImageField(upload_to="pdf/banners/", blank=True, null=True)
    invoice_pdf_banner = models.ImageField(upload_to="pdf/banners/", blank=True, null=True)

    def __str__(self):
        return str(self.institution_name)

    class Meta:
        verbose_name = "Site Setting"
        verbose_name_plural = "Site Settings"


class EmailOTPSettings(models.Model):
    email_otp_enabled = models.BooleanField(
        default=False,
        verbose_name="Require email OTP for registration",
    )
    smtp_host = models.CharField(max_length=255, blank=True, default="cpsrv.webskill.com")
    smtp_port = models.PositiveIntegerField(default=465)
    smtp_username = models.EmailField(blank=True)
    smtp_password_encrypted = models.TextField(blank=True, editable=False)
    from_email = models.EmailField(blank=True)
    use_ssl = models.BooleanField(default=True)
    use_tls = models.BooleanField(default=False)
    otp_expiry_minutes = models.PositiveSmallIntegerField(default=5)
    resend_cooldown_seconds = models.PositiveSmallIntegerField(default=60)
    max_otp_attempts = models.PositiveSmallIntegerField(default=5)
    email_otp_subject = models.CharField(
        max_length=200,
        blank=True,
        default="DeshDoor email verification code",
        verbose_name="Email OTP Subject",
    )
    email_otp_template = models.TextField(
        blank=True,
        default=(
            "Your DeshDoor verification OTP: [otp]\n\n"
            "Use this code within [expiry] minutes. "
            "If you did not create an account, please ignore this email."
        ),
        verbose_name="Email OTP Message Template",
        help_text="Available variables: [otp] and [expiry] (minutes)",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Email OTP Settings"
        verbose_name_plural = "Email OTP Settings"

    @classmethod
    def get_solo(cls):
        return cls.objects.get_or_create(pk=1)[0]

    def set_smtp_password(self, password):
        if password:
            from apps.setting.secrets import encrypt_secret

            self.smtp_password_encrypted = encrypt_secret(password)

    def get_smtp_password(self):
        if not self.smtp_password_encrypted:
            return ""

        from apps.setting.secrets import decrypt_secret

        return decrypt_secret(self.smtp_password_encrypted)

    def __str__(self):
        return "Email OTP Settings"


class StripeSettings(models.Model):
    """Stripe payment gateway settings, controlled from the admin dashboard."""

    class Mode(models.TextChoices):
        TEST = "test", "Test (Sandbox)"
        LIVE = "live", "Live"

    is_enabled = models.BooleanField(default=True, verbose_name="Enable card payments")
    mode = models.CharField(
        max_length=10,
        choices=Mode.choices,
        default=Mode.TEST,
        verbose_name="Mode",
        help_text="Use Test (Sandbox) while testing. Switch to Live only when real payments are ready.",
    )
    publishable_key = models.CharField(
        max_length=255, blank=True, default="", verbose_name="Publishable key (pk_...)"
    )
    secret_key_encrypted = models.TextField(blank=True, editable=False)
    webhook_secret_encrypted = models.TextField(blank=True, editable=False)
    currency = models.CharField(max_length=3, default="usd", verbose_name="Currency")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Stripe Settings"
        verbose_name_plural = "Stripe Settings"

    @classmethod
    def get_solo(cls):
        return cls.objects.get_or_create(pk=1)[0]

    def set_secret_key(self, value):
        if value:
            from apps.setting.secrets import encrypt_secret

            self.secret_key_encrypted = encrypt_secret(value)

    def get_secret_key(self):
        if not self.secret_key_encrypted:
            return ""
        from apps.setting.secrets import decrypt_secret

        return decrypt_secret(self.secret_key_encrypted)

    def set_webhook_secret(self, value):
        if value:
            from apps.setting.secrets import encrypt_secret

            self.webhook_secret_encrypted = encrypt_secret(value)

    def get_webhook_secret(self):
        if not self.webhook_secret_encrypted:
            return ""
        from apps.setting.secrets import decrypt_secret

        return decrypt_secret(self.webhook_secret_encrypted)

    @property
    def has_secret_key(self):
        return bool(self.secret_key_encrypted)

    @property
    def has_webhook_secret(self):
        return bool(self.webhook_secret_encrypted)

    @property
    def is_configured(self):
        return bool(self.is_enabled and self.publishable_key and self.secret_key_encrypted)

    def __str__(self):
        return "Stripe Settings"
