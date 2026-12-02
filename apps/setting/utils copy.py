# import logging

# import requests

# from .models import AttendenceSetting

# # লগ ট্র্যাকিং সেটআপ
# logger = logging.getLogger(__name__)

# def send_sms(phone_number, message_text):
#     """
#     JBD IT New JSON SMS API এর মাধ্যমে এসএমএস পাঠানোর গ্লোবাল হেল্পার ফাংশন।
#     """
#     try:
#         # ডাটাবেজ থেকে লেটেস্ট টোকেন এবং সেন্ডার আইডি (website_name) তুলে আনা
#         settings = AttendenceSetting.objects.first()

#         if not settings or not settings.send_id_token:
#             logger.error("SMS Failed: Attendance Settings অথবা send_id_token ডাটাবেজে পাওয়া যায়নি।")
#             return False, "Settings or Token not configured."

#         # 🟢 JBD IT এর নতুন সঠিক API এন্ডপয়েন্ট ইউআরএল
#         api_url = "https://sms.jbdit.net/api/http/sms/send"

#         # নাম্বার ফরম্যাট ভ্যালিডেশন (প্রয়োজন হলে সামনে 880 যোগ করার লজিক)
#         clean_phone = str(phone_number).strip()
#         if not clean_phone.startswith('880') and clean_phone.startswith('01'):
#             clean_phone = '88' + clean_phone

#         # 🟢 নতুন রিকোয়েস্ট হেডার (JSON ডেটার জন্য)
#         headers = {
#             "Content-Type": "application/json",
#             "Accept": "application/json",
#         }

#         # 🟢 নতুন এপিআই অনুযায়ী ডাটা স্ট্রাকচার (Payload)
#         payload = {
#             "api_token": settings.send_id_token,      # আপনার send_id_token-ই api_token
#             "recipient": clean_phone,                #contacts এর বদলে recipient
#             "sender_id": settings.website_name,       # senderid এর বদলে sender_id
#             "type": "plain",                          # text এর বদলে plain
#             "message": message_text                   # msg এর বদলে message
#         }

#         # 🟢 ডেটা json=payload হিসেবে POST করা হচ্ছে
#         response = requests.post(api_url, json=payload, headers=headers, timeout=10)

#         # ডিবাগিং প্রিন্ট: টার্মিনালে চেক করার জন্য
#         print("--- SMS GATEWAY DEBUG START ---")
#         print("Status Code:", response.status_code)
#         print("Response Text:", response.text)
#         print("--- SMS GATEWAY DEBUG END ---")

#         response_data = response.json()

#         # নতুন এপিআই এর রেসপন্স চেক করা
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



import random

from apps.setting.models import AttendenceSetting
from apps.setting.utils import send_sms  # আপনার বিদ্যমান send_sms


def generate_and_send_otp(phone_number):
    from apps.accounts.models import PhoneOTP

    otp = str(random.randint(100000, 999999))
    PhoneOTP.objects.filter(phone=phone_number).delete()
    PhoneOTP.objects.create(phone=phone_number, otp=otp)

    message = f"আপনার ভেরিফিকেশন ওটিপি (OTP) কোড হলো: {otp}। মেয়াদ ৫ মিনিট।"
    return send_sms(phone_number, message)


def send_custom_sms(phone_number, sms_type, context_data):
    """
    sms_type: 'reg' অথবা 'order'
    context_data: {'name': '...', 'phone': '...', 'order_id': '...'}
    """
    settings = AttendenceSetting.objects.first()
    if not settings:
        return False, "Settings not found"

    template = settings.reg_sms if sms_type == 'reg' else settings.order_sms
    if not template:
        return False, "Template empty"

    # টেমপ্লেট ট্যাগ রিপ্লেস
    message = template.replace("[name]", str(context_data.get('name', 'Customer')))
    message = message.replace("[phone]", str(context_data.get('phone', '')))
    message = message.replace("[order_id]", str(context_data.get('order_id', '')))

    return send_sms(phone_number, message)
