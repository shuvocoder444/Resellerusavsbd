import logging

from django.utils import timezone

from apps.setting.emailing import send_configured_email, send_dynamic_email
from apps.setting.models import EmailOTPSettings

logger = logging.getLogger(__name__)


def create_tracking_event(
    *, order, stage, title, message, location='', tracking_code='', actor=None,
    show_to_customer=True, notify_customer=True, request=None,
):
    """Persist one tracking update and safely email its customer notice."""
    from .models import OrderTrackingEvent

    event = OrderTrackingEvent.objects.create(
        order=order,
        stage=stage,
        title=title[:140],
        message=message,
        location=location[:180],
        tracking_code=tracking_code[:120],
        show_to_customer=show_to_customer,
        notify_customer=notify_customer,
        created_by=actor,
    )
    if not show_to_customer or not notify_customer:
        return event

    recipient = (order.email or (order.user.email if order.user_id else '') or '').strip()
    if not recipient:
        event.notification_error = 'Customer email is unavailable; notice remains in the order timeline.'
        event.save(update_fields=['notification_error'])
        return event

    email_settings = EmailOTPSettings.get_solo()
    if not (email_settings.smtp_host and email_settings.smtp_username and email_settings.smtp_password_encrypted):
        event.notification_error = 'Email service is not configured; notice remains in the order timeline.'
        event.save(update_fields=['notification_error'])
        return event

    order_url = ''
    if request:
        try:
            from django.urls import reverse
            order_url = request.build_absolute_uri(reverse('customer_order_detail', args=[order.pk]))
        except Exception:
            pass
    body_lines = [f"Order {order.order_id} tracking update", '', title, message]
    if event.location:
        body_lines.append(f'Location: {event.location}')
    if event.tracking_code:
        body_lines.append(f'Tracking code: {event.tracking_code}')
    if order_url:
        body_lines.extend(['', f'View order: {order_url}'])
    body = '\n'.join(body_lines)
    try:
        send_dynamic_email(
            'order_tracking_update',
            recipient,
            {
                'name': order.user.get_full_name() if order.user_id else '',
                'order_id': order.order_id,
                'status': title,
                'tracking_url': order_url or '',
            },
            fallback_subject=f"Order {order.order_id}: {title}",
            fallback_body=body,
        )
        event.email_sent_at = timezone.now()
        event.notification_error = ''
    except Exception as exc:
        logger.warning('Tracking notice email failed for order %s: %s', order.order_id, exc)
        event.notification_error = f'Email could not be sent ({exc.__class__.__name__}); notice remains in the order timeline.'
    event.save(update_fields=['email_sent_at', 'notification_error'])
    return event
