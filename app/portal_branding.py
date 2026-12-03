"""Portal app branding — names, descriptions, and logos for Super App tiles."""

import os
import uuid

from flask import url_for
from werkzeug.utils import secure_filename

from app.models import get_setting

LOGO_ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp', 'svg'}
MAX_LOGO_BYTES = 5 * 1024 * 1024

KAIZEN_DEFAULT_NAME = 'TVOP SPARK Idea'
KAIZEN_DEFAULT_TAGLINE = 'Simplify • Productivity • Action • Result • Kaizen'
KAIZEN_DEFAULT_LOGO = 'uploads/branding/kaizen_logo.png'

KAIZEN_SPARK_ITEMS = [
    {'letter': 'S', 'word': 'Simplify'},
    {'letter': 'P', 'word': 'Productivity'},
    {'letter': 'A', 'word': 'Action'},
    {'letter': 'R', 'word': 'Result'},
    {'letter': 'K', 'word': 'Kaizen'},
]

PORTAL_APP_ORDER = ('oil', 'tide', 'kaizen', 'oil_sales', 'uniform', 'car', 'lms', 'skill', 'recruit', 'ai')

PORTAL_APP_REGISTRY = {
    'oil': {
        'id': 'oil',
        'admin_label': 'สแกนรับน้ำมันพืช',
        'setting_name': 'portal_oil_name',
        'setting_desc': 'portal_oil_desc',
        'setting_logo': 'portal_oil_logo',
        'default_name': 'สแกนรับน้ำมันพืช',
        'default_desc': 'เบิกสวัสดิการ 3 ขวด/เดือน — แตะเพื่อสแกน QR',
        'default_logo': '',
        'icon': 'fas fa-qrcode',
        'color': '#f59e0b',
    },
    'tide': {
        'id': 'tide',
        'admin_label': 'น้ำขึ้นน้ำลง',
        'setting_name': 'portal_tide_name',
        'setting_desc': 'portal_tide_desc',
        'setting_logo': 'portal_tide_logo',
        'default_name': 'น้ำขึ้นน้ำลง',
        'default_desc': 'ติดตามระดับน้ำและคาดการณ์',
        'default_logo': '',
        'icon': 'fas fa-water',
        'color': '#0ea5e9',
    },
    'kaizen': {
        'id': 'kaizen',
        'admin_label': 'TVOP SPARK Idea',
        'setting_name': 'kaizen_app_name',
        'setting_tagline': 'kaizen_app_tagline',
        'setting_logo': 'kaizen_app_logo',
        'default_name': KAIZEN_DEFAULT_NAME,
        'default_tagline': KAIZEN_DEFAULT_TAGLINE,
        'default_logo': KAIZEN_DEFAULT_LOGO,
        'default_desc': '',
        'icon': 'fas fa-lightbulb',
        'color': '#10b981',
        'has_tagline': True,
        'has_spark': True,
        'desc_prefix': 'ส่งไอเดียปรับปรุง · ',
        'portal_extra_class': 'sa-app-brand',
    },
    'oil_sales': {
        'id': 'oil_sales',
        'admin_label': 'สั่งซื้อน้ำมัน',
        'setting_name': 'portal_oil_sales_name',
        'setting_desc': 'portal_oil_sales_desc',
        'setting_logo': 'portal_oil_sales_logo',
        'default_name': 'สั่งซื้อน้ำมัน',
        'default_desc': 'ราคาพิเศษสำหรับพนักงาน',
        'default_logo': '',
        'icon': 'fas fa-shopping-cart',
        'color': '#8b5cf6',
    },
    'uniform': {
        'id': 'uniform',
        'admin_label': 'ชุดยูนิฟอร์ม',
        'setting_name': 'portal_uniform_name',
        'setting_desc': 'portal_uniform_desc',
        'setting_logo': 'portal_uniform_logo',
        'default_name': 'ชุดยูนิฟอร์ม',
        'default_desc': 'เลือกดูเสื้อ กางเกง และชุดฟอร์มพนักงาน',
        'default_logo': '',
        'icon': 'fas fa-shirt',
        'color': '#c4a35a',
    },
    'car': {
        'id': 'car',
        'admin_label': 'จองรถบริษัท',
        'setting_name': 'portal_car_name',
        'setting_desc': 'portal_car_desc',
        'setting_logo': 'portal_car_logo',
        'default_name': 'จองรถบริษัท',
        'default_desc': 'ปฏิทินและจองรถส่วนกลาง',
        'default_logo': '',
        'icon': 'fas fa-car-side',
        'color': '#3b82f6',
    },
    'lms': {
        'id': 'lms',
        'admin_label': 'เรียนรู้ออนไลน์',
        'setting_name': 'portal_lms_name',
        'setting_desc': 'portal_lms_desc',
        'setting_logo': 'portal_lms_logo',
        'default_name': 'เรียนรู้ออนไลน์',
        'default_desc': 'หลักสูตร LMS และ Certificate',
        'default_logo': '',
        'icon': 'fas fa-graduation-cap',
        'color': '#6366f1',
    },
    'skill': {
        'id': 'skill',
        'admin_label': 'Skill Matrix',
        'setting_name': 'portal_skill_name',
        'setting_desc': 'portal_skill_desc',
        'setting_logo': 'portal_skill_logo',
        'default_name': 'Skill Matrix',
        'default_desc': 'สมรรถนะ, JD, IDP และความพร้อมเลื่อนตำแหน่ง',
        'default_logo': '',
        'icon': 'fas fa-table-cells',
        'color': '#0f766e',
    },
    'recruit': {
        'id': 'recruit',
        'admin_label': 'TVOP Smart Recruit',
        'setting_name': 'portal_recruit_name',
        'setting_desc': 'portal_recruit_desc',
        'setting_logo': 'portal_recruit_logo',
        'default_name': 'TVOP Smart Recruit',
        'default_desc': 'รับสมัครงาน ติดตามผู้สมัคร และแนะนำพนักงาน',
        'default_logo': '',
        'icon': 'fas fa-user-plus',
        'color': '#0f3d32',
    },
    'ai': {
        'id': 'ai',
        'admin_label': 'ผู้ช่วย AI',
        'setting_name': 'portal_ai_name',
        'setting_desc': 'portal_ai_desc',
        'setting_logo': 'portal_ai_logo',
        'default_name': 'ผู้ช่วย AI',
        'default_desc': 'ถามข้อมูลระบบและเอกสารองค์กร',
        'default_logo': '',
        'icon': 'fas fa-wand-magic-sparkles',
        'color': '#7c3aed',
    },
}


def _static_logo_url(logo_path):
    if not logo_path:
        return ''
    try:
        return url_for('static', filename=logo_path)
    except RuntimeError:
        return f'/static/{logo_path}'


def _portal_desc(cfg, desc, tagline):
    if cfg.get('has_tagline'):
        prefix = cfg.get('desc_prefix', '')
        text = (tagline or cfg.get('default_tagline', '')).strip()
        return f'{prefix}{text}' if text else prefix.rstrip(' · ')
    return desc


_BRAND_CACHE = {}
_BRAND_TTL = 120


def invalidate_portal_branding_cache(app_id=None):
    if app_id:
        _BRAND_CACHE.pop(app_id, None)
    else:
        _BRAND_CACHE.clear()


def get_portal_app_branding(app_id):
    """Return branding dict for one portal app tile."""
    import time
    cached = _BRAND_CACHE.get(app_id)
    now = time.time()
    if cached and now - cached[0] < _BRAND_TTL:
        return cached[1]

    cfg = PORTAL_APP_REGISTRY.get(app_id)
    if not cfg:
        raise KeyError(f'Unknown portal app: {app_id}')

    name = (get_setting(cfg['setting_name'], cfg['default_name']) or cfg['default_name']).strip()
    if not name:
        name = cfg['default_name']

    tagline = ''
    if cfg.get('setting_tagline'):
        tagline = (get_setting(cfg['setting_tagline'], cfg.get('default_tagline', '')) or cfg.get('default_tagline', '')).strip()

    desc = cfg['default_desc']
    if cfg.get('setting_desc'):
        desc = (get_setting(cfg['setting_desc'], cfg['default_desc']) or cfg['default_desc']).strip()
    if not desc and not cfg.get('has_tagline'):
        desc = cfg['default_desc']

    logo_path = ''
    default_logo = cfg.get('default_logo', '')
    if cfg.get('setting_logo'):
        stored = (get_setting(cfg['setting_logo'], default_logo) or '').strip()
        logo_path = stored if stored else default_logo

    logo_url = _static_logo_url(logo_path) if logo_path else ''

    data = {
        'id': app_id,
        'admin_label': cfg['admin_label'],
        'name': name,
        'desc': desc,
        'tagline': tagline,
        'portal_desc': _portal_desc(cfg, desc, tagline),
        'logo_path': logo_path,
        'logo_url': logo_url,
        'has_custom_logo': bool(logo_url) and logo_path != default_logo,
        'icon': cfg['icon'],
        'color': cfg['color'],
        'has_tagline': bool(cfg.get('has_tagline')),
        'has_spark': bool(cfg.get('has_spark')),
        'spark_items': KAIZEN_SPARK_ITEMS if cfg.get('has_spark') else [],
        'portal_extra_class': cfg.get('portal_extra_class', ''),
        'defaults': {
            'name': cfg['default_name'],
            'desc': cfg.get('default_desc', ''),
            'tagline': cfg.get('default_tagline', ''),
            'logo_path': default_logo,
            'logo_url': _static_logo_url(default_logo) if default_logo else '',
        },
    }
    _BRAND_CACHE[app_id] = (now, data)
    return data


def get_all_portal_branding():
    """Return branding for every registered portal app (order first, then any extras)."""
    result = {}
    seen = []
    for app_id in list(PORTAL_APP_ORDER) + [k for k in PORTAL_APP_REGISTRY if k not in PORTAL_APP_ORDER]:
        if app_id in result or app_id not in PORTAL_APP_REGISTRY:
            continue
        try:
            result[app_id] = get_portal_app_branding(app_id)
            seen.append(app_id)
        except Exception:
            continue
    return result


def get_portal_branding_list():
    return [get_portal_app_branding(app_id) for app_id in PORTAL_APP_ORDER]


def _save_setting(key, value):
    from app import db
    from app.models import SystemSetting, invalidate_setting_cache
    from datetime import datetime

    setting = SystemSetting.query.filter_by(key=key).first()
    if not setting:
        setting = SystemSetting(key=key, value=value)
        db.session.add(setting)
    else:
        setting.value = value
    setting.updated_at = datetime.now()
    invalidate_setting_cache(key)
    invalidate_portal_branding_cache()
    return setting


def save_portal_app_branding(app_id, name, desc=None, tagline=None):
    cfg = PORTAL_APP_REGISTRY.get(app_id)
    if not cfg:
        return False, 'ไม่พบแอป'

    name = (name or '').strip()
    if not name:
        return False, 'กรุณาระบุชื่อแอป'
    if len(name) > 120:
        return False, 'ชื่อแอปยาวเกินไป (สูงสุด 120 ตัวอักษร)'

    from app import db

    _save_setting(cfg['setting_name'], name)

    if cfg.get('setting_desc') and desc is not None:
        desc = (desc or cfg['default_desc']).strip()
        if len(desc) > 200:
            return False, 'คำอธิบายยาวเกินไป (สูงสุด 200 ตัวอักษร)'
        _save_setting(cfg['setting_desc'], desc or cfg['default_desc'])

    if cfg.get('setting_tagline') and tagline is not None:
        tagline = (tagline or cfg.get('default_tagline', '')).strip()
        if len(tagline) > 200:
            return False, 'Tagline ยาวเกินไป (สูงสุด 200 ตัวอักษร)'
        _save_setting(cfg['setting_tagline'], tagline or cfg.get('default_tagline', ''))

    db.session.commit()
    return True, get_portal_app_branding(app_id)


def _remove_logo_file(logo_path, keep_path=None):
    if not logo_path or logo_path == keep_path:
        return
    from flask import current_app

    abs_path = os.path.join(current_app.static_folder, logo_path.replace('/', os.sep))
    if os.path.isfile(abs_path):
        try:
            os.remove(abs_path)
        except OSError:
            pass


def upload_portal_app_logo(app_id, file_storage):
    from flask import current_app
    from app import db

    cfg = PORTAL_APP_REGISTRY.get(app_id)
    if not cfg or not cfg.get('setting_logo'):
        return False, 'ไม่รองรับการอัปโหลดโลโก้สำหรับแอปนี้', None

    if not file_storage or not file_storage.filename:
        return False, 'กรุณาเลือกไฟล์โลโก้', None

    ext = file_storage.filename.rsplit('.', 1)[-1].lower() if '.' in file_storage.filename else ''
    if ext not in LOGO_ALLOWED_EXTENSIONS:
        return False, 'รองรับเฉพาะ PNG, JPG, GIF, WEBP, SVG', None

    file_storage.seek(0, os.SEEK_END)
    size = file_storage.tell()
    file_storage.seek(0)
    if size > MAX_LOGO_BYTES:
        return False, 'ไฟล์ใหญ่เกิน 5 MB', None

    upload_dir = os.path.join(current_app.static_folder, 'uploads', 'branding')
    os.makedirs(upload_dir, exist_ok=True)

    old_path = get_setting(cfg['setting_logo'], cfg.get('default_logo', ''))
    filename = secure_filename(f'{app_id}_logo_{uuid.uuid4().hex[:10]}.{ext}')
    abs_path = os.path.join(upload_dir, filename)
    file_storage.save(abs_path)

    rel_path = f'uploads/branding/{filename}'
    setting = _save_setting(cfg['setting_logo'], rel_path)
    db.session.commit()

    default_logo = cfg.get('default_logo', '')
    _remove_logo_file(old_path, keep_path=default_logo)

    branding = get_portal_app_branding(app_id)
    return True, branding, setting.id


def reset_portal_app_logo(app_id):
    from app import db

    cfg = PORTAL_APP_REGISTRY.get(app_id)
    if not cfg or not cfg.get('setting_logo'):
        return False, 'ไม่รองรับการรีเซ็ตโลโก้สำหรับแอปนี้', None

    old_path = get_setting(cfg['setting_logo'], cfg.get('default_logo', ''))
    default_logo = cfg.get('default_logo', '')
    setting = _save_setting(cfg['setting_logo'], default_logo)
    db.session.commit()

    _remove_logo_file(old_path, keep_path=default_logo)

    branding = get_portal_app_branding(app_id)
    return True, branding, setting.id
