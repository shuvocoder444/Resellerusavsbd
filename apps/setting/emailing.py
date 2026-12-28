import smtplib

from django.core.mail import EmailMultiAlternatives, get_connection


def format_otp_box(otp):
    """Return a large, easy-to-copy OTP box for HTML emails."""
    import html as html_lib

    safe_otp = html_lib.escape(str(otp or ''))
    return (
        '<div style="font-family: \'Courier New\', Courier, monospace; '
        'font-size: 30px; font-weight: 800; letter-spacing: 6px; '
        'user-select: all; -webkit-user-select: all; color: rgb(3, 148, 2); '
        'background: #f3faf3; border: 2px dashed rgb(250, 144, 1); '
        'border-radius: 10px; padding: 14px 24px; display: inline-block;">'
        f'{safe_otp}</div>'
    )


def build_branded_email_html(subject, body):
    """Wrap any plain-text or HTML email body in the modern DeshDoor editorial HTML layout."""
    import datetime
    import html as html_lib
    import re

    from django.template.loader import render_to_string

    body_str = str(body or "")
    subject_str = str(subject or "")
    looks_like_html = bool(re.search(r'<[a-z][\s\S]*>', body_str, re.IGNORECASE))
    if looks_like_html:
        formatted_body = body_str
    else:
        escaped = html_lib.escape(body_str)
        escaped = re.sub(
            r'(https?://[^\s<]+)',
            r'<a href="\1" style="color:#039402;font-weight:700;text-decoration:underline;">\1</a>',
            escaped,
        )
        formatted_body = escaped.replace('\n', '<br>')

    # Format 6-digit OTP codes in an easy-to-copy box in OTP emails.
    otp_context = bool(re.search(r'otp|verification code|one[- ]time', f'{subject_str} {body_str}', re.IGNORECASE))
    if otp_context and '2px dashed rgb(250, 144, 1)' not in formatted_body:
        otp_pattern = re.compile(r'(?<!\d)(\d{6})(?!\d)')
        if looks_like_html:
            parts = re.split(r'(<[^>]+>)', formatted_body)
            for idx in range(0, len(parts), 2):
                parts[idx] = otp_pattern.sub(lambda m: format_otp_box(m.group(1)), parts[idx])
            formatted_body = ''.join(parts)
        else:
            formatted_body = otp_pattern.sub(lambda m: format_otp_box(m.group(1)), formatted_body)

    site_name = "DeshDoor"
    site_tagline = "Authentic Bangladeshi & USA Marketplace"
    logo_url = ""
    support_email = "support@deshdoor.com"
    support_phone = ""
    support_hours = ""
    social_links = []
    base_url = "https://deshdoor.com"

    try:
        from .models import SiteSetting
        site = SiteSetting.objects.first()
        if site:
            if getattr(site, "site_name", None):
                site_name = site.site_name
            if getattr(site, "logo", None) and getattr(site.logo, "url", None):
                logo_url = f"{base_url}{site.logo.url}" if site.logo.url.startswith("/") else site.logo.url
            for field, label in [
                ("facebook_url", "Facebook"),
                ("instagram_url", "Instagram"),
                ("twitter_url", "Twitter"),
                ("youtube_url", "YouTube"),
            ]:
                val = getattr(site, field, "") or ""
                if val.strip():
                    social_links.append({"label": label, "url": val.strip()})
    except Exception:
        pass

    try:
        from apps.front_pages.models import CustomerServiceSettings
        cs = CustomerServiceSettings.objects.first()
        if cs:
            if cs.support_email:
                support_email = cs.support_email
            if cs.usa_phone or cs.bd_phone:
                support_phone = cs.usa_phone or cs.bd_phone
            if cs.support_hours:
                support_hours = cs.support_hours
    except Exception:
        pass

    return render_to_string(
        "emails/branded_base.html",
        {
            "site_name": site_name,
            "site_tagline": site_tagline,
            "logo_url": logo_url,
            "preheader": str(subject or site_name),
            "body_html": formatted_body,
            "browse_url": f"{base_url}/products/shop/",
            "track_url": f"{base_url}/page/track-your-order/",
            "shipping_url": f"{base_url}/page/shipping-rates-policies/",
            "contact_url": f"{base_url}/page/customer-service/",
            "support_email": support_email,
            "support_phone": support_phone,
            "support_hours": support_hours,
            "social_links": social_links,
            "current_year": datetime.date.today().year,
        },
    )


def send_configured_email(email_settings, subject, body, recipient):
    connection = get_connection(
        host=email_settings.smtp_host,
        port=email_settings.smtp_port,
        username=email_settings.smtp_username,
        password=email_settings.get_smtp_password(),
        use_tls=email_settings.use_tls,
        use_ssl=email_settings.use_ssl,
        timeout=20,
        fail_silently=False,
    )
    html_body = build_branded_email_html(subject, body)
    message = EmailMultiAlternatives(
        subject=subject,
        body=body,
        from_email=email_settings.from_email,
        to=[recipient],
        connection=connection,
    )
    message.attach_alternative(html_body, "text/html")
    if message.send(fail_silently=False) != 1:
        raise smtplib.SMTPException("SMTP server did not accept the email.")


def send_dynamic_email(template_key, recipient_email, context_dict, fallback_subject="", fallback_body=""):
    """Send a dynamic email using the DynamicEmailTemplate."""
    from .models import DynamicEmailTemplate

    try:
        template = DynamicEmailTemplate.objects.get(template_key=template_key)
    except DynamicEmailTemplate.DoesNotExist:
        # Fallback to provided subject/body if template not found
        if fallback_subject and fallback_body:
            subj = fallback_subject
            fallback = fallback_body
            for key, value in context_dict.items():
                placeholder = f"[{key}]"
                subj = subj.replace(placeholder, str(value) if value else "")
                fallback = fallback.replace(placeholder, str(value) if value else "")
            _send_plain_email(
                subj, fallback, recipient_email
            )
        return

    if not template.is_active:
        # Template is disabled, skip sending cleanly
        return

    # Replace [key] placeholders from context_dict
    subject = template.subject or ""
    body = template.body or ""

    # Replace placeholders safely - if key exists in context, replace it; otherwise keep placeholder
    for key, value in context_dict.items():
        placeholder = f"[{key}]"
        subject = subject.replace(placeholder, str(value) if value else "")
        body = body.replace(placeholder, str(value) if value else "")

    html_body = build_branded_email_html(subject, body)

    _send_dynamic_html_email(recipient_email, subject, html_body, body)


def _send_dynamic_html_email(recipient, subject, html_body, plain_body):
    """Send an HTML email with plain-text fallback using EmailOTPSettings SMTP."""
    from .models import EmailOTPSettings

    email_settings = EmailOTPSettings.get_solo()
    connection = get_connection(
        host=email_settings.smtp_host,
        port=email_settings.smtp_port,
        username=email_settings.smtp_username,
        password=email_settings.get_smtp_password(),
        use_tls=email_settings.use_tls,
        use_ssl=email_settings.use_ssl,
        timeout=20,
        fail_silently=False,
    )

    message = EmailMultiAlternatives(
        subject=subject,
        body=plain_body,
        from_email=email_settings.from_email,
        to=[recipient],
        connection=connection,
    )
    message.attach_alternative(html_body, "text/html")
    if message.send(fail_silently=False) != 1:
        raise smtplib.SMTPException("SMTP server did not accept the email.")


def _send_plain_email(subject, body, recipient):
    """Send a branded HTML email using EmailOTPSettings SMTP."""
    from .models import EmailOTPSettings
    email_settings = EmailOTPSettings.get_solo()
    send_configured_email(email_settings, subject, body, recipient)
