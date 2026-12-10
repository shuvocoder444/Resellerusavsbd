import smtplib

from django.core.mail import EmailMessage, get_connection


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
