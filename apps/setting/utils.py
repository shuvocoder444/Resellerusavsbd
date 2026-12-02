# import logging
# import random

# import requests

# from .models import AttendenceSetting

# # লগ ট্র্যাকিং সেটআপ
# logger = logging.getLogger(__name__)


# def send_sms(phone_number, message_text):
#     """
#     JBD IT New JSON SMS API এর মাধ্যমে এসএমএস পাঠানোর গ্লোবাল হেল্পার ফাংশন।
#     """
#     try:
#         settings = AttendenceSetting.objects.first()

#         if not settings or not settings.send_id_token:
#             logger.error("SMS Failed: Attendance Settings অথবা send_id_token ডাটাবেজে পাওয়া যায়নি।")
#             return False, "Settings or Token not configured."

#         api_url = "https://sms.jbdit.net/api/http/sms/send"

#         # নাম্বার ফরম্যাট ভ্যালিডেশন
#         clean_phone = str(phone_number).strip()
#         if not clean_phone.startswith('880') and clean_phone.startswith('01'):
#             clean_phone = '88' + clean_phone

#         headers = {
#             "Content-Type": "application/json",
#             "Accept": "application/json",
#         }

#         payload = {
#             "api_token": settings.send_id_token,
#             "recipient": clean_phone,
#             "sender_id": settings.website_name,
#             "type": "plain",
#             "message": message_text,
#         }

#         response = requests.post(api_url, json=payload, headers=headers, timeout=10)
#         response_data = response.json()

#         if response.status_code == 200 and response_data.get("status") == "success":
#             logger.info(f"SMS Successfully Sent to {clean_phone}")
#             return True, "Success"
#         else:
#             error_msg = response_data.get("error_message") or response_data.get("message") or "Unknown API Error"
#             logger.error(f"SMS API Error: {error_msg}")
#             return False, error_msg

#     except requests.exceptions.RequestException as req_err:
#         logger.error(f"SMS Network Error: {req_err!s}")
#         return False, f"Network Error: {req_err!s}"
#     except Exception as e:
#         logger.error(f"SMS Unexpected Error: {e!s}")
#         return False, str(e)


# def generate_and_send_otp(phone_number):
#     """
#     ৬ ডিজিটের ওটিপি তৈরি এবং ইউজারের ফোনে পাঠানো
#     """
#     # সার্কুলার ইমপোর্ট এড়াতে ফাংশনের ভেতরে মডেল আনা হয়েছে
#     from apps.accounts.models import PhoneOTP

#     clean_phone = str(phone_number).strip()
#     otp = str(random.randint(100000, 999999))

#     # পূর্বের ওটিপি ডিলিট করে নতুন রেকর্ড তৈরি
#     PhoneOTP.objects.filter(phone=clean_phone).delete()
#     PhoneOTP.objects.create(phone=clean_phone, otp=otp)

#     message = f"আপনার ভেরিফিকেশন ওটিপি (OTP) কোড হলো: {otp}। মেয়াদ ৫ মিনিট।"
#     return send_sms(clean_phone, message)


# def send_custom_sms(phone_number, sms_type, context_data):
#     """
#     sms_type: 'reg' অথবা 'order'
#     context_data: {'name': '...', 'phone': '...', 'order_id': '...'}
#     """
#     settings = AttendenceSetting.objects.first()
#     if not settings:
#         return False, "Settings not found"

#     template = settings.reg_sms if sms_type == 'reg' else getattr(settings, 'order_sms', '')
#     if not template:
#         return False, "Template empty"

#     message = template.replace("[name]", str(context_data.get('name', 'Customer')))
#     message = message.replace("[phone]", str(context_data.get('phone', '')))
#     message = message.replace("[order_id]", str(context_data.get('order_id', '')))

#     return send_sms(phone_number, message)













import logging
import random

import requests

from .models import AttendenceSetting

logger = logging.getLogger(__name__)


def clean_bangladeshi_phone(phone_number):
    """ফোন নাম্বার থেকে অপ্রয়োজনীয় চিহ্ন সরিয়ে ১১ ডিজিট এবং ৮৮ ফরম্যাটে আনা"""
    digits = ''.join(filter(str.isdigit, str(phone_number)))
    if digits.startswith('880'):
        clean_11 = digits[2:]
        full_88 = digits
    elif digits.startswith('01'):
        clean_11 = digits
        full_88 = '88' + digits
    else:
        clean_11 = digits
        full_88 = '88' + digits
    return clean_11, full_88


def send_sms(phone_number, message_text):
    """
    SMS API এর মাধ্যমে এসএমএস পাঠানোর গ্লোবাল হেল্পার ফাংশন।
    """
    try:
        settings = AttendenceSetting.objects.first()

        if not settings or not settings.send_id_token:
            err = "SMS Settings অথবা send_id_token ডাটাবেজে কনফিগার করা নেই।"
            logger.error(err)
            return False, err

        api_url = "https://sms.jbdit.net/api/http/sms/send"
        clean_11, full_88 = clean_bangladeshi_phone(phone_number)

        sender_id = settings.website_name.strip() if settings.website_name else ""

        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        payload = {
            "api_token": settings.send_id_token.strip(),
            "recipient": full_88,
            "sender_id": sender_id,
            "type": "plain",
            "message": message_text,
        }

        response = requests.post(api_url, json=payload, headers=headers, timeout=12)

        try:
            response_data = response.json()
        except Exception:
            logger.error(f"Invalid API response: {response.text}")
            return False, f"Gateway Error: {response.text[:100]}"

        status = str(response_data.get("status", "")).lower()
        if response.status_code == 200 and status in ["success", "true", "1"]:
            logger.info(f"SMS Successfully Sent to {full_88}")
            return True, "Success"
        else:
            error_msg = (
                response_data.get("error_message")
                or response_data.get("message")
                or response_data.get("error")
                or f"API Error HTTP {response.status_code}"
            )
            logger.error(f"SMS API Error: {error_msg} | Response: {response_data}")
            return False, error_msg

    except requests.exceptions.RequestException as req_err:
        logger.error(f"SMS Network Error: {req_err}")
        return False, f"Network Error: {req_err}"
    except Exception as e:
        logger.error(f"SMS Unexpected Error: {e}")
        return False, str(e)


def generate_and_send_otp(phone_number):
    """
    ৬ ডিজিটের ওটিপি তৈরি, PhoneOTP মডেলে সংরক্ষণ এবং ইউজারের ফোনে পাঠানো
    """
    from apps.accounts.models import PhoneOTP

    clean_11, _ = clean_bangladeshi_phone(phone_number)
    otp = str(random.randint(100000, 999999))

    PhoneOTP.objects.filter(phone=clean_11).delete()
    PhoneOTP.objects.create(phone=clean_11, otp=otp)

    message = f"আপনার ভেরিফিকেশন ওটিপি (OTP) কোড হলো: {otp}। মেয়াদ ৫ মিনিট।"
    success, msg = send_sms(clean_11, message)
    return success, msg, otp


def send_custom_sms(phone_number, sms_type, context_data):
    """
    কাস্টম টেমপ্লেট অনুযায়ী এসএমএস পাঠানো:
    sms_type: 'reg' অথবা 'order'
    context_data: {'name': '...', 'phone': '...', 'order_id': '...'}
    """
    settings = AttendenceSetting.objects.first()
    if not settings:
        return False, "Settings not found"

    template = settings.reg_sms if sms_type == 'reg' else getattr(settings, 'order_sms', '')
    if not template:
        return False, "Template empty"

    message = template.replace("[name]", str(context_data.get('name', 'Customer')))
    message = message.replace("[phone]", str(context_data.get('phone', '')))
    message = message.replace("[order_id]", str(context_data.get('order_id', '')))

    return send_sms(phone_number, message)
