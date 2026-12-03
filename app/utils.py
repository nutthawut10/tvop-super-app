from datetime import datetime
from app.models import OilPeriod, TransactionLog
from app import db
from flask import current_app
from itsdangerous import URLSafeTimedSerializer

def get_current_active_period():
    """
    Returns the currently active OilPeriod object if today is within range.
    """
    now = datetime.now()
    return OilPeriod.query.filter(
        OilPeriod.start_date <= now,
        OilPeriod.end_date >= now,
        OilPeriod.is_active_period == True
    ).first()

def check_user_quota(user_id, period_month_str):
    """
    Check if user has claimed in this month/period.
    Returns: (bool is_eligible, str message)
    """
    existing_claim = TransactionLog.query.filter_by(
        user_id=user_id, 
        period_month=period_month_str,
        status='approved'
    ).first()
    
    if existing_claim:
        from app.i18n import t
        return False, t('quota.used')
    
    from app.i18n import t
    return True, t('quota.ok')

def generate_qr_token(location_name):
    """
    Generates a signed token containing the location name.
    """
    s = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
    return s.dumps({'loc': location_name}, salt='qr-claim')

def verify_qr_token(token): 
    """
    Verifies the token. Returns location name if valid, else None.
    No expiration limit (max_age=None) because we want permanent QR codes.
    Revocation is handled by checking the DB (QRCode model).
    """
    s = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
    try:
        data = s.loads(token, salt='qr-claim', max_age=None)
        return data.get('loc')
    except:
        return None

def format_thai_date(date_obj, include_time=False):
    """
    Format date for the active UI language.
    Thai: 25 ม.ค. 2569   English: 25 Jan 2026
    """
    if not date_obj: return ""

    locale = 'th'
    try:
        from app.i18n import get_locale
        locale = get_locale()
    except Exception:
        locale = 'th'

    if locale == 'en':
        en_months = (
            'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
            'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec',
        )
        date_str = f"{date_obj.day} {en_months[date_obj.month - 1]} {date_obj.year}"
    else:
        thai_months = [
            "ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.",
            "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค."
        ]
        date_str = f"{date_obj.day} {thai_months[date_obj.month - 1]} {date_obj.year + 543}"
    
    if include_time:
        try:
            time_str = date_obj.strftime('%H:%M')
            return f"{date_str}, {time_str}"
        except:
            return date_str
            
    return date_str

def generate_booking_id():
    """
    Generates a unique booking ID using prefix, date, and random string.
    Format: CB-YYMMDD-XXXX
    """
    import secrets
    import string
    from app.models import CarBooking

    now = datetime.now()
    date_str = now.strftime('%y%m%d')
    chars = string.ascii_uppercase + string.digits
    for _ in range(20):
        random_str = ''.join(secrets.choice(chars) for _ in range(4))
        booking_id = f"CB-{date_str}-{random_str}"
        if not CarBooking.query.filter_by(booking_id=booking_id).first():
            return booking_id

    random_str = ''.join(secrets.choice(chars) for _ in range(8))
    return f"CB-{date_str}-{random_str}"
