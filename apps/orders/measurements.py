"""Three-piece custom measurement field definitions and helpers."""

from decimal import Decimal, InvalidOperation

MEASUREMENT_FIELDS = [
    # Kameez (1-12)
    {
        'key': 'shoulder', 'number': 1, 'group': 'kameez',
        'en': 'Shoulder', 'bn': 'কাঁধ',
        'help_en': 'Across the top of the back, shoulder to shoulder.',
        'help_bn': 'পিঠের উপরে কাঁধ থেকে কাঁধ পর্যন্ত চওড়া।',
    },
    {
        'key': 'bust', 'number': 2, 'group': 'kameez',
        'en': 'Bust', 'bn': 'বুক',
        'help_en': 'Fullest part of the chest, all the way around.',
        'help_bn': 'বুকের সবচেয়ে বড় অংশের চারপাশের মাপ।',
    },
    {
        'key': 'waist', 'number': 3, 'group': 'kameez',
        'en': 'Waist', 'bn': 'কোমর',
        'help_en': 'Natural waistline, all the way around.',
        'help_bn': 'কোমরের চারপাশের মাপ।',
    },
    {
        'key': 'hip', 'number': 4, 'group': 'kameez',
        'en': 'Hip', 'bn': 'হিপ',
        'help_en': 'Fullest part of the hip, all the way around.',
        'help_bn': 'হিপের সবচেয়ে বড় অংশের চারপাশের মাপ।',
    },
    {
        'key': 'length', 'number': 5, 'group': 'kameez',
        'en': 'Length', 'bn': 'জামার লম্বা',
        'help_en': 'From the top of the shoulder to the bottom hem.',
        'help_bn': 'কাঁধের উপর থেকে জামার নিচের অংশ পর্যন্ত।',
    },
    {
        'key': 'sleeve', 'number': 6, 'group': 'kameez',
        'en': 'Sleeve', 'bn': 'হাতার লম্বা',
        'help_en': 'From the shoulder point to the sleeve end.',
        'help_bn': 'কাঁধ থেকে হাতার শেষ পর্যন্ত।',
    },
    {
        'key': 'armhole', 'number': 7, 'group': 'kameez',
        'en': 'Armhole', 'bn': 'আর্মহোল',
        'help_en': 'Around the arm opening, all the way around.',
        'help_bn': 'হাতার মুখের চারপাশের মাপ।',
    },
    {
        'key': 'upper_arm', 'number': 8, 'group': 'kameez',
        'en': 'Upper arm', 'bn': 'বাহুর ঘের',
        'help_en': 'Around the widest part of the upper arm.',
        'help_bn': 'বাহুর সবচেয়ে মোটা অংশের চারপাশের মাপ।',
    },
    {
        'key': 'cuff', 'number': 9, 'group': 'kameez',
        'en': 'Cuff', 'bn': 'হাতার মুখ',
        'help_en': 'Around the sleeve opening at the wrist.',
        'help_bn': 'হাতার শেষ মুখের চারপাশের মাপ।',
    },
    {
        'key': 'neck_width', 'number': 10, 'group': 'kameez',
        'en': 'Neck width', 'bn': 'গলার চওড়া',
        'help_en': 'Across the back of the neck, side to side.',
        'help_bn': 'গলার পেছনের দিক থেকে পাশাপাশি চওড়া।',
    },
    {
        'key': 'front_depth', 'number': 11, 'group': 'kameez',
        'en': 'Front depth', 'bn': 'সামনের গলা',
        'help_en': 'From the shoulder neck point to the front neckline.',
        'help_bn': 'গলার কাঁধের বিন্দু থেকে সামনের গলা পর্যন্ত।',
    },
    {
        'key': 'back_depth', 'number': 12, 'group': 'kameez',
        'en': 'Back depth', 'bn': 'পেছনের গলা',
        'help_en': 'From the shoulder neck point to the back neckline.',
        'help_bn': 'গলার কাঁধের বিন্দু থেকে পেছনের গলা পর্যন্ত।',
    },
    # Salwar / Pant (13-19)
    {
        'key': 'pant_waist', 'number': 13, 'group': 'pant',
        'en': 'Waist', 'bn': 'প্যান্টের কোমর',
        'help_en': 'Around the waist where the pant sits.',
        'help_bn': 'প্যান্ট যে জায়গায় পড়ে সেই কোমরের চারপাশের মাপ।',
    },
    {
        'key': 'pant_hip', 'number': 14, 'group': 'pant',
        'en': 'Hip', 'bn': 'হিপ',
        'help_en': 'Around the fullest part of the hip.',
        'help_bn': 'হিপের সবচেয়ে বড় অংশের চারপাশের মাপ।',
    },
    {
        'key': 'pant_length', 'number': 15, 'group': 'pant',
        'en': 'Length', 'bn': 'প্যান্টের লম্বা',
        'help_en': 'From the waist to the bottom hem.',
        'help_bn': 'কোমর থেকে প্যান্টের নিচের অংশ পর্যন্ত।',
    },
    {
        'key': 'thigh', 'number': 16, 'group': 'pant',
        'en': 'Thigh', 'bn': 'থাই',
        'help_en': 'Around the widest part of the thigh.',
        'help_bn': 'থাইয়ের সবচেয়ে মোটা অংশের চারপাশের মাপ।',
    },
    {
        'key': 'knee', 'number': 17, 'group': 'pant',
        'en': 'Knee', 'bn': 'হাঁটু',
        'help_en': 'Around the knee.',
        'help_bn': 'হাঁটুর চারপাশের মাপ।',
    },
    {
        'key': 'bottom', 'number': 18, 'group': 'pant',
        'en': 'Bottom', 'bn': 'পায়ের মুখ',
        'help_en': 'Around the bottom opening of the leg.',
        'help_bn': 'প্যান্টের পায়ের মুখের চারপাশের মাপ।',
    },
    {
        'key': 'front_rise', 'number': 19, 'group': 'pant',
        'en': 'Front rise', 'bn': 'রাইজ',
        'help_en': 'From the front waist to the crotch seam.',
        'help_bn': 'সামনের কোমর থেকে ক্রচের সেলাই পর্যন্ত।',
    },
]

MEASUREMENT_BY_KEY = {field['key']: field for field in MEASUREMENT_FIELDS}
MEASUREMENT_KEYS = [field['key'] for field in MEASUREMENT_FIELDS]


def parse_custom_measurements(post_data):
    """Parse and validate measurement values from POST data.

    Accepts either a JSON string in ``custom_measurements`` or individual
    ``measurement_<key>`` fields. Returns ``(data, error)``.
    """
    raw_json = (post_data.get('custom_measurements') or '').strip()
    values = {}
    garment_type = None
    if raw_json:
        import json
        try:
            decoded = json.loads(raw_json)
        except (TypeError, ValueError):
            return None, 'Custom measurements are not valid.'
        if isinstance(decoded, dict):
            if decoded.get('_garment_type') in ('both', 'kameez', 'pant'):
                garment_type = decoded.get('_garment_type')
            for key, value in decoded.items():
                if key in MEASUREMENT_BY_KEY:
                    values[key] = value
        if not values:
            return None, 'Enter at least one measurement.'

    if not garment_type and post_data.get('measurement_garment_type') in ('both', 'kameez', 'pant'):
        garment_type = post_data.get('measurement_garment_type')

    if not values:
        for key in MEASUREMENT_KEYS:
            value = post_data.get(f'measurement_{key}')
            if value is not None and str(value).strip() != '':
                values[key] = value

    if not values:
        return None, 'Please enter the custom measurements before adding to cart.'

    cleaned = {}
    for field in MEASUREMENT_FIELDS:
        key = field['key']
        if key not in values:
            continue
        raw_value = str(values[key]).strip()
        if raw_value == '':
            continue
        try:
            number = Decimal(raw_value)
        except (InvalidOperation, TypeError, ValueError):
            return None, f'Enter a valid number for {field["en"]}.'
        if number < 0:
            return None, f'{field["en"]} cannot be negative.'
        cleaned[key] = float(number.quantize(Decimal('0.1')))

    if not cleaned:
        return None, 'Please enter the custom measurements before adding to cart.'
    if garment_type:
        cleaned['_garment_type'] = garment_type
    return cleaned, None


def get_measurement_rows(data):
    """Return ordered measurement rows for template display."""
    if not isinstance(data, dict) or not data:
        return []
    rows = []
    seen = {'_garment_type'}
    gtype = data.get('_garment_type')
    if gtype in ('both', 'kameez', 'pant'):
        gtype_labels = {
            'both': ('Both (Kameez & Salwar)', 'উভয় (কামিজ ও সালোয়ার)'),
            'kameez': ('Kameez Only', 'শুধু কামিজ'),
            'pant': ('Salwar / Pant Only', 'শুধু সালোয়ার / প্যান্ট'),
        }
        en_lbl, bn_lbl = gtype_labels[gtype]
        rows.append({
            'number': '★',
            'key': '_garment_type',
            'label_en': 'Type',
            'label_bn': 'ধরন',
            'value': en_lbl,
        })
    for field in MEASUREMENT_FIELDS:
        key = field['key']
        if key in data and data[key] not in (None, ''):
            rows.append({
                'number': field['number'],
                'key': key,
                'label_en': field['en'],
                'label_bn': field['bn'],
                'value': data[key],
            })
            seen.add(key)
    for key, value in data.items():
        if key not in seen and value not in (None, ''):
            rows.append({
                'number': '',
                'key': key,
                'label_en': key.replace('_', ' ').title(),
                'label_bn': key.replace('_', ' ').title(),
                'value': value,
            })
    return rows
