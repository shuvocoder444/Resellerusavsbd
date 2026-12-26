import smtplib

from django.core.mail import EmailMessage, EmailMultiAlternatives, get_connection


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
    message = EmailMessage(
        subject=subject,
        body=body,
        from_email=email_settings.from_email,
        to=[recipient],
        connection=connection,
    )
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
            _send_plain_email(
                fallback_subject, fallback_body, recipient_email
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

    # Format plain text line breaks safely while preserving custom HTML
    import html as html_lib
    import re
    looks_like_html = bool(re.search(r'<[a-z][\s\S]*>', body, re.IGNORECASE))
    formatted_body = body if looks_like_html else html_lib.escape(body).replace('\n', '<br>')

    # Build branded HTML email layout with green header (#049200) and orange accent (#fd9002)
    html_body = f"""<!DOCTYPE html>
<html>
<body style="margin:0;padding:0;background-color:#f8fafc;font-family:Arial,Helvetica,sans-serif;">
  <table width="100%" cellpadding="0" cellspacing="0" border="0" style="background-color:#f8fafc;padding:28px 12px;">
    <tr>
      <td align="center">
        <table width="600" cellpadding="0" cellspacing="0" border="0" style="max-width:600px;width:100%;background-color:#ffffff;border-radius:14px;overflow:hidden;border:1px solid #e2e8f0;">
          <tr>
            <td align="center" style="background:linear-gradient(135deg,#036800 0%,#049200 100%);background-color:#049200;padding:24px 20px;color:#ffffff;">
              <div style="font-size:24px;font-weight:800;letter-spacing:-0.02em;">DeshDoor</div>
              <div style="font-size:12px;opacity:0.88;margin-top:4px;">Bangladesh &amp; USA Marketplace</div>
            </td>
          </tr>
          <tr>
            <td style="padding:32px 34px;color:#1e293b;font-size:15px;line-height:1.7;">
              {formatted_body}
            </td>
          </tr>
          <tr>
            <td align="center" style="background-color:#fff7ed;border-top:3px solid #fd9002;padding:14px 20px;color:#475569;font-size:12px;">
              &copy; 2026 DeshDoor. All rights reserved.
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""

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
    """Send a plain-text email using EmailOTPSettings SMTP."""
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
    message = EmailMessage(
        subject=subject,
        body=body,
        from_email=email_settings.from_email,
        to=[recipient],
        connection=connection,
    )
    message.send(fail_silently=False)
