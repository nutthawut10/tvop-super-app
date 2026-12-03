"""Uniform shop — employee clothing catalog, cart, orders, and admin."""
from __future__ import annotations

import json
import os
import re
import tempfile
import uuid
from datetime import datetime
from functools import wraps

from flask import (
    Blueprint, render_template, redirect, url_for, flash, request,
    jsonify, send_file, abort, g, has_request_context, session,
)
from flask_login import current_user, login_required
from flask_wtf.csrf import CSRFError
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload, noload, selectinload

from app import db
from app.models import (
    User, log_action,
    UniformCampaign, UniformProduct, UniformVariant, UniformPackage,
    UniformPackageItem, UniformCartItem, UniformOrder, UniformOrderItem,
    UniformFavorite, UniformSizeProfile, UniformSizeHistory, UniformOrgRule,
)
from app.uniform_catalog import (
    seed_catalog, import_survey_excel, import_size_workbook, build_size_workbook, default_excel_path,
    profiles_for_employee, suggestion_label, record_order_history, job_group_for_user, job_profile_for_user,
    entitlement_boards, ensure_campaign_packages, packages_for_campaign,
    package_editor_dict, rebuild_package_items, package_qtys,
    WAIST_SIZES, FEMALE_PANT_SIZES, SET_CUTS, POLO_PANTS, CUT_LABELS, describe_extra,
    cuts_for_product,
)
from app.uniform_org import (
    SET_CHOICES, assign_user_uniform, delete_org_rule, save_org_rule,
    sync_org_units_from_excel,
)
from app.uniform_org_excel import (
    publish_workbook, remember_before_sync, restore_version, store_after_sync,
    version_rows, workbook_for_version,
)
from app.uniform_report import assemble_uniform_report, viz_payload, workbook_bytes

uniform_bp = Blueprint('uniform_bp', __name__, url_prefix='/uniform')

UPLOAD_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static', 'uploads', 'uniform')
ALLOWED_IMAGE = {'png', 'jpg', 'jpeg', 'gif', 'webp'}
MAX_QTY = 20
MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_XLSX_BYTES = 8 * 1024 * 1024
ORDER_STATUSES = ('submitted', 'confirmed', 'packing', 'ready', 'received', 'cancelled')
STATUS_LABELS = {
    'submitted': 'ส่งคำขอแล้ว',
    'confirmed': 'ยืนยันแล้ว',
    'packing': 'กำลังจัดชุด',
    'ready': 'พร้อมรับ',
    'received': 'รับแล้ว',
    'cancelled': 'ยกเลิก',
}
STATUS_NEXT = {
    'submitted': ('confirmed', 'ยืนยัน'),
    'confirmed': ('packing', 'เริ่มจัด'),
    'packing': ('ready', 'พร้อมรับ'),
    'ready': ('received', 'รับแล้ว'),
}


def _admin_required(f):
    @wraps(f)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.has_uniform_access:
            if request.is_json or request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'success': False, 'message': 'ไม่มีสิทธิ์ผู้ดูแล'}), 403
            flash('คุณไม่มีสิทธิ์เข้าถึงหน้านี้', 'warning')
            return redirect(url_for('main.index'))
        return f(*args, **kwargs)
    return wrapped


def shopper():
    """Employee whose uniform cart this request uses. Admins may shop on behalf."""
    if not getattr(current_user, 'is_authenticated', False):
        return current_user
    if not getattr(current_user, 'has_uniform_access', False):
        return current_user
    raw = session.get('uf_proxy_user_id')
    try:
        uid = int(raw)
    except (TypeError, ValueError):
        return current_user
    if uid == current_user.id:
        session.pop('uf_proxy_user_id', None)
        return current_user
    person = User.query.get(uid)
    if not person or person.is_active is False:
        session.pop('uf_proxy_user_id', None)
        return current_user
    return person


def _json_error(message, code=400):
    return jsonify({'success': False, 'message': message}), code


def _parse_int(value, default=0, min_v=0, max_v=MAX_QTY):
    try:
        n = int(value)
    except (TypeError, ValueError):
        return default
    return max(min_v, min(max_v, n))


def _wants_json():
    path = request.path or ''
    return (
        request.is_json
        or request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        or '/api/' in path
        or path.rstrip('/').endswith('/status')
    )


def _file_too_big(file_storage, max_bytes):
    if not file_storage:
        return False
    length = getattr(file_storage, 'content_length', None)
    if length and length > max_bytes:
        return True
    stream = getattr(file_storage, 'stream', None)
    if stream is None:
        return False
    try:
        pos = stream.tell()
        stream.seek(0, os.SEEK_END)
        size = stream.tell()
        stream.seek(pos)
        return size > max_bytes
    except (OSError, AttributeError):
        return False


def _split_set_extra(extra):
    raw = (extra or '').strip()
    if '|' in raw:
        cut, waist = raw.split('|', 1)
        return cut.strip(), waist.strip()
    return '', raw


def set_extra_complete(product, extra):
    if not product or product.size_mode != 'set':
        return True
    cut, waist = _split_set_extra(extra)
    cuts = cuts_for_product(product)
    if cuts and cut not in {code for code, _label in cuts}:
        return False
    return bool(waist) and waist in WAIST_SIZES


def line_missing_size(item):
    if not item.variant_id:
        return True
    product = item.product
    if product and product.size_mode == 'set' and not set_extra_complete(product, item.extra_size):
        return True
    return False


def _plant_staff(user):
    if not user:
        return False
    blob = ' '.join(filter(None, (
        getattr(user, 'department', None),
        getattr(user, 'org_unit_l3', None),
        getattr(user, 'job_title', None),
    )))
    return any(word in blob for word in ('ผลิต', 'โรงงาน', 'Factory', 'factory', 'Production'))


def product_allowed_for_group(product, group, user=None):
    eligible = (product.eligible_group or 'all') if product else 'all'
    if eligible == 'all':
        return True
    if eligible == 'plant':
        if group == 'factory_jl1_4':
            return True
        who = user if user is not None else (current_user if getattr(current_user, 'is_authenticated', False) else None)
        return _plant_staff(who)
    return eligible == group


def package_allowed_for_group(pkg, group):
    eligible = (pkg.eligible_group or 'all') if pkg else 'all'
    if eligible == 'all':
        return True
    return eligible == group


def lock_reason_for_product(product, profile, user=None):
    who = user if user is not None else (current_user if getattr(current_user, 'is_authenticated', False) else None)
    if product_allowed_for_group(product, profile.get('group') if isinstance(profile, dict) else profile, who):
        return ''
    eligible = (product.eligible_group or '') if product else ''
    if eligible == 'office_jl5':
        return 'สำหรับหน่วยงานที่ได้ชุดซาฟารีเท่านั้น'
    if eligible == 'factory_jl1_4':
        return 'สำหรับหน่วยงานที่ได้ชุดเอวจั๊ม/เวสปอยท์เท่านั้น'
    if eligible == 'plant':
        return 'สำหรับฝ่ายผลิตและโรงงานเท่านั้น'
    return 'ไม่ตรงกับชุดของหน่วยงานคุณ'


@uniform_bp.context_processor
def uf_proxy_context():
    person = shopper() if getattr(current_user, 'is_authenticated', False) else None
    proxy = person if person is not None and getattr(person, 'id', None) != getattr(current_user, 'id', None) else None
    return {
        'uf_proxy': proxy,
        'uniform_image': display_image_path,
        'stored_image_missing': stored_image_missing,
    }


@uniform_bp.before_request
def uf_json_auth():
    ep = request.endpoint or ''
    if not (ep.startswith('uniform_bp.api_') or ep in (
        'uniform_bp.admin_order_status',
        'uniform_bp.admin_order_note',
        'uniform_bp.admin_product_toggle',
        'uniform_bp.admin_campaign_toggle',
        'uniform_bp.admin_campaign_package_create',
        'uniform_bp.admin_campaign_package_save',
        'uniform_bp.admin_campaign_package_toggle',
        'uniform_bp.admin_campaign_package_delete',
        'uniform_bp.admin_campaign_packages_seed',
        'uniform_bp.admin_campaign_delete',
        'uniform_bp.admin_campaign_activate',
    )):
        return None
    if not current_user.is_authenticated:
        return _json_error('กรุณาเข้าสู่ระบบ', 401)
    return None


@uniform_bp.errorhandler(CSRFError)
def uf_csrf_error(exc):
    if _wants_json():
        return _json_error('เซสชันหมดอายุ กรุณารีเฟรชหน้าแล้วลองใหม่', 400)
    flash('เซสชันหมดอายุ กรุณารีเฟรชหน้าแล้วลองใหม่', 'warning')
    return redirect(request.referrer or url_for('uniform_bp.shop'))


@uniform_bp.context_processor
def inject_uf_nav():
    count = 0
    if current_user.is_authenticated:
        campaign = get_active_campaign()
        if campaign:
            who = shopper()
            count = db.session.query(func.coalesce(func.sum(UniformCartItem.qty), 0)).filter_by(
                user_id=who.id, campaign_id=campaign.id
            ).scalar() or 0
    return {'uf_cart_count': int(count)}


_CAMPAIGN_MISS = object()


def _request_cache(key, factory):
    if not has_request_context():
        return factory()
    cached = getattr(g, key, _CAMPAIGN_MISS)
    if cached is not _CAMPAIGN_MISS:
        return cached
    value = factory()
    setattr(g, key, value)
    return value


def get_open_campaign():
    """รอบที่ร้านเปิดรับคำขอได้จริง — เปิดใช้งานและอยู่ในช่วงวันที่"""
    def _load():
        now = datetime.now()
        return (
            UniformCampaign.query.filter(
                UniformCampaign.is_active.is_(True),
                or_(UniformCampaign.start_date.is_(None), UniformCampaign.start_date <= now),
                or_(UniformCampaign.end_date.is_(None), UniformCampaign.end_date >= now),
            )
            .order_by(UniformCampaign.id.desc())
            .first()
        )
    return _request_cache('_uf_open_campaign', _load)


def get_flagged_campaign():
    """รอบที่ติ๊กเปิดใช้งาน (อาจยังไม่ถึงวันเริ่ม)"""
    def _load():
        return UniformCampaign.query.filter_by(is_active=True).order_by(UniformCampaign.id.desc()).first()
    return _request_cache('_uf_flagged_campaign', _load)


def get_active_campaign():
    return get_open_campaign() or get_flagged_campaign()


TH_MONTHS = ('ม.ค.', 'ก.พ.', 'มี.ค.', 'เม.ย.', 'พ.ค.', 'มิ.ย.', 'ก.ค.', 'ส.ค.', 'ก.ย.', 'ต.ค.', 'พ.ย.', 'ธ.ค.')


def format_th_date(dt):
    if not dt:
        return ''
    return f'{dt.day} {TH_MONTHS[dt.month - 1]} {dt.year + 543}'


def campaign_period_text(campaign):
    if not campaign:
        return 'ไม่กำหนดช่วงวัน'
    start = format_th_date(campaign.start_date)
    end = format_th_date(campaign.end_date)
    if start and end:
        return f'{start} – {end}'
    if start:
        return f'เริ่ม {start}'
    if end:
        return f'ถึง {end}'
    return 'ไม่กำหนดช่วงวัน'


def campaign_banner(campaign):
    if not campaign:
        return None
    code, label = campaign_status(campaign)
    period = campaign_period_text(campaign)
    return {
        'id': campaign.id,
        'title': campaign.title,
        'year': campaign.year,
        'period': period,
        'status': code,
        'status_label': label,
        'notes': campaign.notes or '',
        'shirt_quota': campaign.shirt_quota,
        'pants_quota': campaign.pants_quota,
        'hemming_fee': campaign.hemming_fee,
        'is_open': bool(campaign.is_open),
        'is_active': bool(campaign.is_active),
    }


def load_campaigns():
    try:
        items = UniformCampaign.query.order_by(UniformCampaign.year.desc(), UniformCampaign.id.desc()).all()
    except Exception:
        db.session.rollback()
        items = UniformCampaign.query.order_by(UniformCampaign.id.desc()).all()
    if not items:
        from app.uniform_catalog import seed_catalog
        seed_catalog()
        items = UniformCampaign.query.order_by(UniformCampaign.id.desc()).all()
    return items


def campaign_status(campaign):
    if not campaign:
        return 'off', 'ยังไม่มีรอบ'
    if not campaign.is_active:
        return 'off', 'ปิดใช้งาน'
    if campaign.is_open:
        return 'open', 'เปิดรับคำขอ'
    now = datetime.now()
    if campaign.start_date and now < campaign.start_date:
        return 'soon', 'ยังไม่ถึงวันเริ่ม'
    return 'ended', 'หมดรอบแล้ว'


def campaign_to_dict(campaign, order_count=0, cart_count=0):
    code, label = campaign_status(campaign)
    return {
        'id': campaign.id,
        'title': campaign.title or '',
        'year': campaign.year or datetime.now().year,
        'shirt_quota': campaign.shirt_quota,
        'pants_quota': campaign.pants_quota,
        'hemming_fee': campaign.hemming_fee,
        'start_date': campaign.start_date.strftime('%Y-%m-%d') if campaign.start_date else '',
        'end_date': campaign.end_date.strftime('%Y-%m-%d') if campaign.end_date else '',
        'period': campaign_period_text(campaign),
        'notes': campaign.notes or '',
        'is_active': bool(campaign.is_active),
        'is_open': bool(campaign.is_open),
        'status': code,
        'status_label': label,
        'order_count': int(order_count or 0),
        'cart_count': int(cart_count or 0),
        'can_delete': int(order_count or 0) == 0,
    }


def _apply_campaign_form(campaign):
    title = (request.form.get('title') or '').strip()[:120]
    if not title:
        return 'กรุณากรอกชื่อรอบ'
    campaign.title = title
    campaign.year = _parse_int(request.form.get('year'), campaign.year or datetime.now().year, 2020, 2100)
    campaign.shirt_quota = _parse_int(request.form.get('shirt_quota'), campaign.shirt_quota or 6, 1, 20)
    campaign.pants_quota = _parse_int(request.form.get('pants_quota'), campaign.pants_quota or 5, 1, 20)
    campaign.hemming_fee = _parse_int(request.form.get('hemming_fee'), campaign.hemming_fee or 30, 0, 500)
    campaign.notes = (request.form.get('notes') or '').strip() or None
    campaign.is_active = (request.form.get('is_active') or '0').strip() in ('1', 'true', 'on', 'yes')
    start = (request.form.get('start_date') or '').strip()
    end = (request.form.get('end_date') or '').strip()
    try:
        campaign.start_date = datetime.strptime(start, '%Y-%m-%d') if start else None
        campaign.end_date = datetime.strptime(end, '%Y-%m-%d') if end else None
        if campaign.end_date:
            campaign.end_date = campaign.end_date.replace(hour=23, minute=59, second=59)
        if campaign.start_date and campaign.end_date and campaign.start_date > campaign.end_date:
            return 'วันที่เริ่มต้องไม่เกินวันที่สิ้นสุด'
    except ValueError:
        return 'รูปแบบวันที่ไม่ถูกต้อง'
    return None


def _deactivate_other_campaigns(keep_id):
    others = UniformCampaign.query.filter(
        UniformCampaign.id != keep_id,
        UniformCampaign.is_active.is_(True),
    ).all()
    for other in others:
        other.is_active = False


def generate_order_no():
    prefix = f"UF-{datetime.now().strftime('%Y%m')}"
    last = UniformOrder.query.filter(UniformOrder.order_no.like(f"{prefix}%")).order_by(UniformOrder.id.desc()).first()
    n = 1
    if last:
        try:
            n = int(last.order_no.replace(prefix, '')) + 1
        except ValueError:
            n = 1
    for _ in range(30):
        candidate = f"{prefix}{n:04d}"
        if not UniformOrder.query.filter_by(order_no=candidate).first():
            return candidate
        n += 1
    return f"{prefix}{n:04d}"


def _cart_shirt_charts(items, user):
    """ตารางวัดของเสื้อในตะกร้า ให้เทียบไซซ์ก่อนเลือก"""
    profiles = profiles_for_employee(user.employee_id) if user and user.employee_id else []
    charts = {}
    for it in items:
        product = it.product
        if not product or product.id in charts or product.category == 'pants':
            continue
        rows = size_chart(product)
        cols = _ordered_chart_cols(rows, chart_labels(product)) if rows else []
        if not any(col['key'] in ('chest', 'length', 'shoulder') or col['key'].startswith('c') for col in cols):
            continue
        charts[product.id] = {
            'rows': rows,
            'cols': [{
                'key': col['key'],
                'short': _col_short(col),
            } for col in cols],
            'recommended': recommended_sizes(user, product, profiles),
        }
    return charts


def _load_chart(product):
    cached = getattr(product, '_chart_cache', None)
    if cached is not None:
        return cached
    rows, labels = [], {}
    raw = product.size_chart_json
    if raw:
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            data = []
        if isinstance(data, list):
            for item in data:
                if not isinstance(item, dict):
                    continue
                if '__labels' in item and not item.get('size'):
                    extra = item.get('__labels') or {}
                    if isinstance(extra, dict):
                        labels.update({str(k): str(v) for k, v in extra.items() if v})
                    continue
                if item.get('size'):
                    rows.append(item)
    product._chart_cache = (rows, labels)
    return product._chart_cache


def size_chart(product):
    return _load_chart(product)[0]


def chart_labels(product):
    return _load_chart(product)[1]


def recommended_sizes(user, product, profiles=None):
    labels = []
    for p in (profiles if profiles is not None else profiles_for_employee(user.employee_id)):
        if product.style == 'polo' and p.style == 'polo':
            raw = (p.size_label or '').replace('ชาย', '').replace('หญิง', '').strip()
            if product.gender == 'male' and 'ชาย' in (p.size_label or ''):
                labels.append(raw)
            elif product.gender == 'female' and 'หญิง' in (p.size_label or ''):
                labels.append(raw)
            elif product.gender == 'unisex':
                labels.append(raw)
        elif product.style == 'office_pants' and p.category == 'pants':
            m = re.search(r'เอว\s*(\d+)', p.size_label or '')
            if m:
                labels.append(m.group(1))
        elif product.size_mode in ('waist', 'set') and p.category == 'pants':
            m = re.search(r'เอว\s*(\d+)', p.size_label or '')
            if m:
                labels.append(m.group(1))
        elif product.style == 'female_pants' and p.category == 'pants' and p.style == 'female_pants':
            raw = (p.size_label or '').strip()
            if raw and not raw.startswith('เอว'):
                labels.append(raw)
        elif p.style == product.style and p.category != 'pants':
            raw = (p.size_label or '').replace('ชาย', '').replace('หญิง', '').strip()
            if raw and not raw.startswith('เอว'):
                labels.append(raw)
    seen = []
    for x in labels:
        if x and x not in seen:
            seen.append(x)
    return seen


def _rec_text(rec, size_labels):
    """ข้อความไซซ์ที่เคยเลือกบนการ์ด แยกเอวของชุดเซ็ตให้ชัด"""
    picked = [r for r in (rec or []) if r in size_labels]
    waist = [r for r in (rec or []) if r not in size_labels and r.isdigit()]
    other = [r for r in (rec or []) if r not in picked and r not in waist]
    parts = []
    if picked:
        parts.append(', '.join(picked))
    if waist:
        parts.append('เอว ' + ', '.join(waist))
    parts.extend(other)
    return ' · '.join(parts)


def cart_totals(items, campaign):
    shirts = sum((it.product.shirt_units or 0) * it.qty for it in items if it.product)
    pants = sum((it.product.pants_units or 0) * it.qty for it in items if it.product)
    hemming = sum(it.qty for it in items if it.want_hemming and it.product and it.product.needs_hemming)
    fee = (campaign.hemming_fee if campaign else 30) * hemming
    missing_size = any(line_missing_size(it) for it in items)
    return {
        'shirts': shirts,
        'pants': pants,
        'shirt_quota': campaign.shirt_quota if campaign else 6,
        'pants_quota': campaign.pants_quota if campaign else 5,
        'hemming_qty': hemming,
        'hemming_amount': fee,
        'count': sum(it.qty for it in items),
        'missing_size': missing_size,
    }


def _cart_groups(items):
    """รวมแถวที่เป็นสินค้าเดียวกัน ให้เลือกหลายขนาดในใบเดียว"""
    groups = []
    by_product = {}
    for it in items:
        group = by_product.get(it.product_id)
        if not group:
            group = {'product': it.product, 'lines': [], 'picked': []}
            by_product[it.product_id] = group
            groups.append(group)
        group['lines'].append(it)
        if it.variant and (it.variant.size_label or '').strip():
            group['picked'].append(it.variant.size_label.strip())
    for group in groups:
        product = group['product']
        sizes = [v for v in (product.variants or []) if v.is_available] if product else []
        group['can_add'] = bool(
            sizes
            and len(group['lines']) < len(sizes)
            and all(line.variant_id for line in group['lines'])
        )
    return groups


def user_cart(user_id, campaign_id):
    return (
        UniformCartItem.query
        .options(
            joinedload(UniformCartItem.product).selectinload(UniformProduct.variants),
            joinedload(UniformCartItem.variant),
        )
        .filter_by(user_id=user_id, campaign_id=campaign_id)
        .order_by(UniformCartItem.id)
        .all()
    )


def active_order(user_id, campaign_id):
    return UniformOrder.query.filter(
        UniformOrder.user_id == user_id,
        UniformOrder.campaign_id == campaign_id,
        UniformOrder.status != 'cancelled',
    ).order_by(UniformOrder.id.desc()).first()


def product_to_card(p, fav_ids=None, rec=None):
    fav_ids = fav_ids or set()
    return {
        'id': p.id,
        'sku': p.sku,
        'slug': p.slug,
        'name': p.name,
        'category': p.category,
        'gender': p.gender,
        'style': p.style,
        'fabric': p.fabric,
        'pleat': p.pleat,
        'eligible_group': p.eligible_group,
        'description': p.description,
        'image_path': display_image_path(p),
        'accent_color': p.accent_color or '#1e3a5f',
        'icon': p.icon or 'fas fa-shirt',
        'is_featured': p.is_featured,
        'needs_hemming': p.needs_hemming,
        'size_mode': p.size_mode,
        'counts_as': p.counts_as,
        'shirt_units': p.shirt_units or 0,
        'pants_units': p.pants_units or 0,
        'favorited': p.id in fav_ids,
        'recommended': rec or [],
    }


def polo_sku_for_user(user):
    profiles = profiles_for_employee(user.employee_id)
    for p in profiles:
        gender = (getattr(p, 'gender', None) or '').strip().lower()
        if gender in ('หญิง', 'female'):
            return 'UF-POLO-W'
        if gender in ('ชาย', 'male'):
            return 'UF-POLO-M'
    name = (user.name or '') + ' ' + (user.thai_name or '')
    female_hints = ('นางสาว', 'นาง', 'น.ส.', 'นส.', 'miss', 'mrs')
    if any(h.lower() in name.lower() for h in female_hints):
        return 'UF-POLO-W'
    return 'UF-POLO-M'


# ── User pages ────────────────────────────────────────────────

@uniform_bp.route('/')
@login_required
def shop():
    campaign = get_active_campaign()
    cat = (request.args.get('cat') or 'all').strip()
    if cat not in ('shirt', 'pants', 'set'):
        cat = 'all'
    gender = (request.args.get('gender') or '').strip()
    if gender not in ('male', 'female', 'unisex'):
        gender = ''
    q = (request.args.get('q') or '').strip()[:80]
    who = shopper()
    group = job_group_for_user(who)
    profile = job_profile_for_user(who)

    query = UniformProduct.query.filter_by(is_active=True)
    if cat in ('shirt', 'pants', 'set'):
        query = query.filter_by(category=cat)
    if gender in ('male', 'female', 'unisex'):
        query = query.filter(or_(UniformProduct.gender == gender, UniformProduct.gender == 'unisex'))
    if q:
        like = f'%{q}%'
        query = query.filter(or_(
            UniformProduct.name.ilike(like),
            UniformProduct.description.ilike(like),
            UniformProduct.sku.ilike(like),
        ))
    products = query.order_by(UniformProduct.sort_order, UniformProduct.id).all()

    fav_ids = {f.product_id for f in UniformFavorite.query.filter_by(user_id=who.id).all()}
    profiles = profiles_for_employee(who.employee_id)
    cards = []
    for p in products:
        rec = recommended_sizes(who, p, profiles)
        card = product_to_card(p, fav_ids, rec)
        card['allowed'] = product_allowed_for_group(p, group, who)
        card['lock_reason'] = lock_reason_for_product(p, profile, who)
        sizes = [
            {'id': v.id, 'label': v.size_label}
            for v in (p.variants or [])
            if v.is_available and (v.size_label or '').strip()
        ]
        card['sizes'] = sizes
        card['picked_size'] = next((s['id'] for s in sizes if s['label'] in (rec or [])), None)
        card['quick'] = p.size_mode != 'set' and bool(sizes)
        card['rec_text'] = _rec_text(rec, [s['label'] for s in sizes])
        cards.append(card)
    cards.sort(key=lambda c: (0 if c['allowed'] else 1))

    boards = entitlement_boards(campaign=campaign) if campaign else entitlement_boards()

    cart_items = user_cart(who.id, campaign.id) if campaign else []
    totals = cart_totals(cart_items, campaign)
    order = active_order(who.id, campaign.id) if campaign else None
    cart_qty = {}
    for it in cart_items:
        cart_qty[it.product_id] = cart_qty.get(it.product_id, 0) + (it.qty or 0)
    for card in cards:
        card['cart_qty'] = cart_qty.get(card['id'], 0)
    last_order = None
    if campaign and campaign.is_open and not order:
        prev = (
            UniformOrder.query
            .options(selectinload(UniformOrder.items), joinedload(UniformOrder.campaign))
            .filter(
                UniformOrder.user_id == who.id,
                UniformOrder.campaign_id != campaign.id,
                UniformOrder.status != 'cancelled',
            )
            .order_by(UniformOrder.submitted_at.desc(), UniformOrder.id.desc())
            .first()
        )
        if prev and prev.items:
            last_order = {
                'order_no': prev.order_no,
                'title': prev.campaign.title if prev.campaign else 'รอบก่อน',
                'count': sum(it.qty or 0 for it in prev.items),
            }
    peek_slugs = (
        'safari-set', 'jump-set', 'vestpoint-set',
        'polo-men', 'polo-women', 'slack-pants', 'coverall',
    )
    peeks = {}
    for product in UniformProduct.query.filter(UniformProduct.slug.in_(peek_slugs)).all():
        peeks[product.slug] = {
            'name': product.name,
            'image': _product_image_url(product),
            'href': url_for('uniform_bp.product_detail', slug=product.slug),
        }

    return render_template(
        'uniform_shop.html',
        campaign=campaign,
        products=cards,
        job_group=group,
        job_profile=profile,
        entitlement=boards,
        peeks=peeks,
        cat=cat,
        gender=gender,
        q=q,
        totals=totals,
        order=order,
        profiles=profiles,
        suggestion_note=suggestion_label(profiles),
        status_labels=STATUS_LABELS,
        campaign_open=bool(campaign and campaign.is_open),
        round_info=campaign_banner(campaign),
        last_order=last_order,
    )


@uniform_bp.route('/product/<slug>')
@login_required
def product_detail(slug):
    product = UniformProduct.query.filter_by(slug=slug, is_active=True).first_or_404()
    campaign = get_active_campaign()
    who = shopper()
    group = job_group_for_user(who)
    fav = UniformFavorite.query.filter_by(user_id=who.id, product_id=product.id).first()
    rec = recommended_sizes(who, product)
    variants = [v for v in (product.variants or []) if v.is_available]
    related = (
        UniformProduct.query
        .options(noload(UniformProduct.variants))
        .filter(
            UniformProduct.is_active.is_(True),
            UniformProduct.id != product.id,
            or_(
                UniformProduct.category == product.category,
                UniformProduct.gender == product.gender,
            ),
            or_(
                UniformProduct.eligible_group == 'all',
                UniformProduct.eligible_group == group,
                *([UniformProduct.eligible_group == 'plant'] if group == 'factory_jl1_4' or _plant_staff(who) else []),
            ),
        )
        .order_by(UniformProduct.sort_order)
        .limit(4)
        .all()
    )
    cart_items = user_cart(who.id, campaign.id) if campaign else []
    totals = cart_totals(cart_items, campaign)
    extra_sizes = WAIST_SIZES if product.size_mode == 'set' else []
    cuts = cuts_for_product(product)
    pants_follow = []
    if product.category == 'shirt' and product.style == 'polo':
        slugs = list(POLO_PANTS.get(product.gender) or ())
        if group == 'factory_jl1_4' or _plant_staff(who):
            slugs.extend(['pants-factory-navy', 'pants-factory-gray'])
        if slugs:
            found = {
                row.slug: row for row in UniformProduct.query.filter(
                    UniformProduct.slug.in_(slugs), UniformProduct.is_active.is_(True),
                ).all()
            }
            pants_follow = [found[slug] for slug in slugs if slug in found]
    order = active_order(who.id, campaign.id) if campaign else None
    profile = job_profile_for_user(who)
    chart = size_chart(product)
    return render_template(
        'uniform_product.html',
        product=product,
        variants=variants,
        chart=chart,
        chart_cols=_chart_columns(chart, chart_labels(product)),
        recommended=rec,
        suggestion_note=suggestion_label(profiles_for_employee(who.employee_id)),
        favorited=bool(fav),
        related=related,
        campaign=campaign,
        totals=totals,
        extra_sizes=extra_sizes,
        cuts=cuts,
        pants_follow=pants_follow,
        campaign_open=bool(campaign and campaign.is_open),
        job_group=group,
        job_profile=profile,
        allowed=product_allowed_for_group(product, group, who),
        lock_reason=lock_reason_for_product(product, profile, who),
        order=order,
    )


@uniform_bp.route('/cart')
@login_required
def cart():
    campaign = get_active_campaign()
    if not campaign:
        flash('ยังไม่เปิดรอบเลือกชุดยูนิฟอร์ม', 'info')
        return redirect(url_for('uniform_bp.shop'))
    who = shopper()
    items = user_cart(who.id, campaign.id)
    totals = cart_totals(items, campaign)
    order = active_order(who.id, campaign.id)
    group = job_group_for_user(who)
    blocked = [it for it in items if it.product and not product_allowed_for_group(it.product, group, who)]
    catalog = _choice_products(who)
    groups = _cart_groups(items)
    for bucket in groups:
        product = bucket.get('product')
        slot = (product.option_group or '') if product else ''
        options = list(catalog.get(slot) or [])
        if product and slot in ('shirt', 'pants') and all(row.id != product.id for row in options):
            options.insert(0, product)
        bucket['swaps'] = options if len(options) > 1 else []
    slot_rank = {'shirt': 0, 'pants': 1, 'set': 2}
    groups.sort(key=lambda bucket: slot_rank.get(
        ((bucket.get('product').option_group or bucket.get('product').category or '') if bucket.get('product') else ''),
        9,
    ))
    return render_template(
        'uniform_cart.html',
        campaign=campaign,
        items=items,
        totals=totals,
        order=order,
        campaign_open=campaign.is_open,
        round_info=campaign_banner(campaign),
        status_labels=STATUS_LABELS,
        extra_sizes=WAIST_SIZES,
        job_profile=job_profile_for_user(who),
        blocked_items=blocked,
        shirt_charts=_cart_shirt_charts(items, who),
        cart_groups=groups,
        cut_labels=CUT_LABELS,
        cuts_for=cuts_for_product,
    )


@uniform_bp.route('/my')
@login_required
def my_page():
    campaign = get_active_campaign()
    orders = (
        UniformOrder.query.filter_by(user_id=current_user.id)
        .options(selectinload(UniformOrder.items), joinedload(UniformOrder.campaign))
        .order_by(UniformOrder.submitted_at.desc())
        .limit(30)
        .all()
    )
    favs = (
        UniformFavorite.query.filter_by(user_id=current_user.id)
        .options(joinedload(UniformFavorite.product))
        .order_by(UniformFavorite.created_at.desc())
        .all()
    )
    profiles = profiles_for_employee(current_user.employee_id)
    cart_items = user_cart(current_user.id, campaign.id) if campaign else []
    totals = cart_totals(cart_items, campaign)
    current = active_order(current_user.id, campaign.id) if campaign else None
    return render_template(
        'uniform_my.html',
        campaign=campaign,
        campaign_open=bool(campaign and campaign.is_open),
        current_order=current,
        orders=orders,
        favorites=favs,
        profiles=profiles,
        suggestion_note=suggestion_label(profiles),
        totals=totals,
        status_labels=STATUS_LABELS,
        status_flow=('submitted', 'confirmed', 'packing', 'ready', 'received'),
        job_group=job_group_for_user(current_user),
        job_profile=job_profile_for_user(current_user),
        round_info=campaign_banner(campaign),
    )


@uniform_bp.route('/order/<int:order_id>')
@login_required
def order_view(order_id):
    order = (
        UniformOrder.query.options(
            joinedload(UniformOrder.user),
            joinedload(UniformOrder.campaign),
            selectinload(UniformOrder.items).joinedload(UniformOrderItem.product),
        )
        .filter_by(id=order_id)
        .first_or_404()
    )
    if order.user_id != current_user.id and not current_user.has_uniform_access:
        abort(403)
    return render_template(
        'uniform_order.html',
        order=order,
        status_labels=STATUS_LABELS,
        statuses=ORDER_STATUSES,
        is_admin=current_user.has_uniform_access,
        campaign_open=bool(order.campaign and order.campaign.is_open),
    )


_CHART_COL_TH = {
    'size': 'ไซซ์',
    'chest': 'รอบอก (ซม.)',
    'length': 'ความยาว (ซม.)',
    'waist': 'รอบเอว (นิ้ว)',
    'hip': 'สะโพก (ซม.)',
    'shoulder': 'ไหล่ (ซม.)',
}
_CHART_COL_SHORT = {
    'chest': 'รอบอก',
    'length': 'ความยาว',
    'waist': 'รอบเอว',
    'hip': 'สะโพก',
    'shoulder': 'ไหล่',
}


def _chart_columns(rows, labels=None):
    labels = labels or {}
    keys = []
    for row in rows or []:
        for k in row.keys():
            if k != 'size' and k not in keys and _chart_key_ok(k):
                keys.append(k)
    return [{'key': k, 'label': labels.get(k) or _CHART_COL_TH.get(k, k)} for k in keys]


def _chart_key_ok(key):
    return key in _CHART_COL_TH or bool(re.fullmatch(r'c\d+', key or ''))


def _col_short(col):
    label = col.get('label') or ''
    if col.get('key') in _CHART_COL_SHORT and label == _CHART_COL_TH.get(col['key']):
        return _CHART_COL_SHORT[col['key']]
    bare = re.sub(r'\s*\([^)]*\)\s*', '', label).strip()
    return bare or label or col.get('key')


def _product_size_labels(product):
    if product.size_mode == 'waist':
        return list(WAIST_SIZES)
    if product.size_mode == 'female':
        return list(FEMALE_PANT_SIZES)
    labels = [v.size_label for v in (product.variants or []) if v.is_available]
    if labels:
        return labels
    rows = size_chart(product)
    return [r.get('size') for r in rows if r.get('size')]


def _guide_variant(product):
    tags = []
    if product.fabric == 'thick':
        tags.append('ผ้าหนา')
    elif product.fabric == 'thin':
        tags.append('ผ้าบาง')
    if product.pleat == 'pleated':
        tags.append('มีจีบ')
    elif product.pleat == 'none':
        tags.append('ไม่จีบ')
    if product.button_count:
        tags.append(f'กระดุม {product.button_count} เม็ด')
    if product.needs_hemming:
        tags.append('ตัดขาได้')
    return {
        'name': product.name,
        'slug': product.slug,
        'tags': tags,
        'accent': product.accent_color or '#1e3a5f',
        'icon': product.icon or 'fas fa-shirt',
        'image': display_image_path(product),
    }


def _size_guide_cards(user):
    products = (
        UniformProduct.query.filter_by(is_active=True)
        .order_by(UniformProduct.sort_order, UniformProduct.id)
        .all()
    )
    profiles = profiles_for_employee(user.employee_id)
    cards = []
    grouped = {}
    for product in products:
        rec = recommended_sizes(user, product, profiles)
        if product.style in ('office_pants', 'female_pants'):
            key = product.style
            card = grouped.get(key)
            if not card:
                card = {
                    'key': key,
                    'category': 'pants',
                    'name': 'กางเกงสำนักงานชาย' if key == 'office_pants' else 'กางเกงหญิง',
                    'gender': 'male' if key == 'office_pants' else 'female',
                    'icon': product.icon or 'fas fa-person',
                    'image': display_image_path(product),
                    'accent': product.accent_color or '#1e293b',
                    'note': (
                        'เลือกตามเอวจริง (นิ้ว) ช่วง 29–49 — ถ้าระหว่างไซซ์ให้เลือกใหญ่กว่า'
                        if key == 'office_pants'
                        else 'ไซซ์ SS, S, M, L, XL, 2XL และ SP มีแบบกระดุม 1 เม็ด และ 2 เม็ด'
                    ),
                    'slug': product.slug,
                    'product_id': None,
                    'kind': 'waist' if key == 'office_pants' else 'female',
                    'rows': [],
                    'cols': [],
                    'sizes': list(WAIST_SIZES if key == 'office_pants' else FEMALE_PANT_SIZES),
                    'waist_span': '',
                    'extra_sizes': [],
                    'recommended': [],
                    'variants': [],
                    'needs_hemming': bool(product.needs_hemming),
                }
                grouped[key] = card
                cards.append(card)
            for label in rec:
                if label not in card['recommended']:
                    card['recommended'].append(label)
            chart_rows = size_chart(product)
            if chart_rows and not card['rows']:
                card['kind'] = 'chart'
                card['rows'] = chart_rows
                card['cols'] = _ordered_chart_cols(chart_rows, chart_labels(product))
                card['product_id'] = product.id
                card['sizes'] = []
            card['variants'].append(_guide_variant(product))
            if not card.get('image'):
                card['image'] = display_image_path(product)
            card['needs_hemming'] = card['needs_hemming'] or bool(product.needs_hemming)
            continue
        rows = size_chart(product)
        cols = _ordered_chart_cols(rows, chart_labels(product)) if rows else []
        has_waist = any(col['key'] == 'waist' for col in cols)
        sizes = _product_size_labels(product) if not rows else []
        cards.append({
            'key': f'p-{product.id}',
            'product_id': product.id,
            'category': product.category,
            'name': product.name,
            'gender': product.gender,
            'icon': product.icon or 'fas fa-shirt',
            'image': display_image_path(product),
            'accent': product.accent_color or '#1e3a5f',
            'note': product.fabric_info or product.description or '',
            'slug': product.slug,
            'kind': 'chart' if rows else 'chips',
            'rows': rows,
            'cols': cols,
            'sizes': sizes,
            'extra_sizes': [],
            'waist_span': (
                f'{WAIST_SIZES[0]}–{WAIST_SIZES[-1]}'
                if product.size_mode == 'set' and not has_waist else ''
            ),
            'recommended': rec,
            'variants': [],
            'needs_hemming': bool(product.needs_hemming),
        })
    return cards


@uniform_bp.route('/size-guide')
@login_required
def size_guide():
    campaign = get_active_campaign()
    return render_template(
        'uniform_size_guide.html',
        cards=_size_guide_cards(current_user),
        profiles=profiles_for_employee(current_user.employee_id),
        suggestion_note=suggestion_label(profiles_for_employee(current_user.employee_id)),
        job_profile=job_profile_for_user(current_user),
        campaign=campaign,
        campaign_open=bool(campaign and campaign.is_open),
        round_info=campaign_banner(campaign),
        hemming_fee=campaign.hemming_fee if campaign else 30,
    )


# ── User APIs ─────────────────────────────────────────────────

@uniform_bp.route('/api/cart', methods=['POST'])
@login_required
def api_cart_add():
    who = shopper()
    campaign = get_active_campaign()
    if not campaign or not campaign.is_open:
        return _json_error('ขณะนี้ยังไม่เปิดรอบเลือกชุด', 400)
    if active_order(who.id, campaign.id):
        named = who.thai_name or who.name
        if who.id != current_user.id:
            return _json_error(f'{named} ส่งคำขอในรอบนี้แล้ว หากต้องการแก้ ให้ยกเลิกคำขอก่อน', 400)
        return _json_error('คุณส่งคำขอในรอบนี้แล้ว หากต้องการแก้ กรุณายกเลิกคำขอก่อน', 400)

    data = request.get_json(silent=True) or {}
    product_id = _parse_int(data.get('product_id'), 0, 0, 10**9)
    variant_id = _parse_int(data.get('variant_id'), 0, 0, 10**9)
    qty = _parse_int(data.get('qty'), 1, 1, MAX_QTY)
    extra_size = str(data.get('extra_size') or '').strip()[:40]
    want_hemming = bool(data.get('want_hemming'))

    product = UniformProduct.query.filter_by(id=product_id, is_active=True).first()
    if not product:
        return _json_error('ไม่พบสินค้า')
    if not product_allowed_for_group(product, job_group_for_user(who), who):
        return _json_error(lock_reason_for_product(product, job_profile_for_user(who), who) or 'สินค้านี้ไม่ตรงกับชุดของหน่วยงานคุณ')
    variant = UniformVariant.query.filter_by(id=variant_id, product_id=product.id, is_available=True).first()
    if not variant:
        return _json_error('กรุณาเลือกขนาด')
    if product.size_mode == 'set' and not set_extra_complete(product, extra_size):
        cuts = cuts_for_product(product)
        cut_code, _waist = _split_set_extra(extra_size)
        if cuts and cut_code not in {code for code, _label in cuts}:
            return _json_error('กรุณาเลือกแบบแขนและขากางเกง')
        return _json_error('กรุณาเลือกขนาดกางเกง (เอว) ของชุด')

    items = user_cart(who.id, campaign.id)
    shirts = sum((it.product.shirt_units or 0) * it.qty for it in items if it.product)
    pants = sum((it.product.pants_units or 0) * it.qty for it in items if it.product)

    existing = UniformCartItem.query.filter_by(
        user_id=who.id,
        campaign_id=campaign.id,
        product_id=product.id,
        variant_id=variant.id,
        extra_size=extra_size,
    ).first()
    if not existing:
        existing = UniformCartItem.query.filter(
            UniformCartItem.user_id == who.id,
            UniformCartItem.campaign_id == campaign.id,
            UniformCartItem.product_id == product.id,
            UniformCartItem.variant_id.is_(None),
            UniformCartItem.extra_size == extra_size,
        ).first()
        if existing:
            existing.variant_id = variant.id
    add_qty = qty
    if existing:
        add_qty = existing.qty + qty

    new_shirts = shirts - ((existing.product.shirt_units or 0) * existing.qty if existing else 0) + (product.shirt_units or 0) * add_qty
    new_pants = pants - ((existing.product.pants_units or 0) * existing.qty if existing else 0) + (product.pants_units or 0) * add_qty
    if new_shirts > campaign.shirt_quota:
        return _json_error(f'เกินโควต้าเสื้อ ({campaign.shirt_quota} ตัว)')
    if new_pants > campaign.pants_quota:
        return _json_error(f'เกินโควต้ากางเกง ({campaign.pants_quota} ตัว)')

    if existing:
        existing.qty = add_qty
        existing.want_hemming = want_hemming if product.needs_hemming else False
    else:
        db.session.add(UniformCartItem(
            user_id=who.id,
            campaign_id=campaign.id,
            product_id=product.id,
            variant_id=variant.id,
            extra_size=extra_size,
            qty=qty,
            want_hemming=want_hemming if product.needs_hemming else False,
        ))
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        existing = UniformCartItem.query.filter_by(
            user_id=who.id,
            campaign_id=campaign.id,
            product_id=product.id,
            variant_id=variant.id,
            extra_size=extra_size,
        ).first()
        if not existing:
            return _json_error('ไม่สามารถเพิ่มลงตะกร้าได้ กรุณาลองใหม่')
        merged = min(MAX_QTY, existing.qty + qty)
        others = [it for it in user_cart(who.id, campaign.id) if it.id != existing.id]
        shirts = sum((it.product.shirt_units or 0) * it.qty for it in others if it.product)
        pants = sum((it.product.pants_units or 0) * it.qty for it in others if it.product)
        if shirts + (product.shirt_units or 0) * merged > campaign.shirt_quota:
            return _json_error(f'เกินโควต้าเสื้อ ({campaign.shirt_quota} ตัว)')
        if pants + (product.pants_units or 0) * merged > campaign.pants_quota:
            return _json_error(f'เกินโควต้ากางเกง ({campaign.pants_quota} ตัว)')
        existing.qty = merged
        existing.want_hemming = want_hemming if product.needs_hemming else existing.want_hemming
        db.session.commit()
    items = user_cart(who.id, campaign.id)
    added = 'เพิ่มลงตะกร้าแล้ว'
    if who.id != current_user.id:
        added = f'เพิ่มในตะกร้าของ {who.thai_name or who.name} แล้ว'
    return jsonify({'success': True, 'message': added, 'totals': cart_totals(items, campaign)})


def _variant_for_reorder(product, item):
    variants = [v for v in (product.variants or []) if v.is_available]
    if item.variant_id:
        hit = next((v for v in variants if v.id == item.variant_id), None)
        if hit:
            return hit
    label = (item.size_label or '').split('·')[0].strip()
    if label:
        return next((v for v in variants if (v.size_label or '').strip() == label), None)
    return None


@uniform_bp.route('/api/cart/reorder', methods=['POST'])
@login_required
def api_cart_reorder():
    """เติมตะกร้าจากคำขอรอบก่อน โดยไม่ทับรายการที่อยู่ในตะกร้าแล้ว"""
    who = shopper()
    campaign = get_active_campaign()
    if not campaign or not campaign.is_open:
        return _json_error('ขณะนี้ยังไม่เปิดรอบเลือกชุด', 400)
    if active_order(who.id, campaign.id):
        return _json_error('ส่งคำขอในรอบนี้แล้ว หากต้องการแก้ ให้ยกเลิกคำขอก่อน', 400)
    prev = (
        UniformOrder.query
        .options(selectinload(UniformOrder.items))
        .filter(
            UniformOrder.user_id == who.id,
            UniformOrder.campaign_id != campaign.id,
            UniformOrder.status != 'cancelled',
        )
        .order_by(UniformOrder.submitted_at.desc(), UniformOrder.id.desc())
        .first()
    )
    if not prev or not prev.items:
        return _json_error('ยังไม่มีคำขอจากรอบก่อน')

    group = job_group_for_user(who)
    profile = job_profile_for_user(who)
    items = user_cart(who.id, campaign.id)
    shirts = sum((it.product.shirt_units or 0) * it.qty for it in items if it.product)
    pants = sum((it.product.pants_units or 0) * it.qty for it in items if it.product)
    existing_keys = {
        (it.product_id, it.variant_id, it.extra_size or '')
        for it in items
    }
    added = 0
    skipped = []
    for line in prev.items:
        name = line.product_name or 'สินค้า'
        product = UniformProduct.query.filter_by(id=line.product_id, is_active=True).first() if line.product_id else None
        if not product:
            skipped.append(f'{name} ไม่มีในร้านแล้ว')
            continue
        if not product_allowed_for_group(product, group, who):
            skipped.append(lock_reason_for_product(product, profile, who) or f'{name} ไม่ตรงชุดของหน่วยงาน')
            continue
        variant = _variant_for_reorder(product, line)
        if not variant:
            skipped.append(f'{name} ไม่มีไซซ์เดิมแล้ว')
            continue
        extra = (line.extra_size or '').strip()
        if product.size_mode == 'set' and not set_extra_complete(product, extra):
            skipped.append(f'{name} ต้องเลือกแบบและเอวใหม่')
            continue
        if product.size_mode != 'set':
            extra = ''
        key = (product.id, variant.id, extra)
        if key in existing_keys:
            skipped.append(f'{product.name} ไซซ์ {variant.size_label} อยู่ในตะกร้าแล้ว')
            continue
        qty = max(1, min(MAX_QTY, int(line.qty or 1)))
        add_shirts = (product.shirt_units or 0) * qty
        add_pants = (product.pants_units or 0) * qty
        if shirts + add_shirts > campaign.shirt_quota or pants + add_pants > campaign.pants_quota:
            skipped.append(f'{product.name} เกินโควต้า')
            continue
        db.session.add(UniformCartItem(
            user_id=who.id,
            campaign_id=campaign.id,
            product_id=product.id,
            variant_id=variant.id,
            extra_size=extra,
            qty=qty,
            want_hemming=bool(line.want_hemming) and bool(product.needs_hemming),
        ))
        existing_keys.add(key)
        shirts += add_shirts
        pants += add_pants
        added += 1
    if not added:
        db.session.rollback()
        return _json_error(skipped[0] if len(skipped) == 1 else 'เติมจากรอบที่แล้วไม่ได้')
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return _json_error('ไม่สามารถเติมตะกร้าได้ กรุณาลองใหม่')
    fresh = user_cart(who.id, campaign.id)
    message = f'เติม {added} รายการจากรอบที่แล้วแล้ว'
    if skipped:
        message += f' · ข้าม {len(skipped)} รายการ'
    return jsonify({
        'success': True,
        'message': message,
        'skipped': skipped[:6],
        'totals': cart_totals(fresh, campaign),
    })


@uniform_bp.route('/api/cart/clear', methods=['POST'])
@login_required
def api_cart_clear():
    who = shopper()
    campaign = get_active_campaign()
    if not campaign:
        return _json_error('ยังไม่มีรอบเลือกชุด')
    if active_order(who.id, campaign.id):
        return _json_error('ไม่สามารถแก้ไขตะกร้าหลังส่งคำขอแล้ว')
    UniformCartItem.query.filter_by(user_id=who.id, campaign_id=campaign.id).delete(synchronize_session='fetch')
    db.session.commit()
    items = user_cart(who.id, campaign.id)
    message = 'ลบสินค้าในตะกร้าทั้งหมดแล้ว'
    if who.id != current_user.id:
        message = f'ลบสินค้าในตะกร้าของ {who.thai_name or who.name} ทั้งหมดแล้ว'
    return jsonify({'success': True, 'message': message, 'totals': cart_totals(items, campaign)})


@uniform_bp.route('/api/cart/<int:item_id>', methods=['POST'])
@login_required
def api_cart_update(item_id):
    who = shopper()
    campaign = get_active_campaign()
    item = UniformCartItem.query.get_or_404(item_id)
    if item.user_id != who.id:
        return _json_error('ไม่มีสิทธิ์', 403)
    if not campaign or item.campaign_id != campaign.id:
        return _json_error('รอบไม่ถูกต้อง')
    if active_order(who.id, campaign.id):
        return _json_error('ไม่สามารถแก้ไขตะกร้าหลังส่งคำขอแล้ว')

    data = request.get_json(silent=True) or {}
    action = (data.get('action') or 'update').strip()
    if action != 'remove' and not campaign.is_open:
        return _json_error('ขณะนี้ยังไม่เปิดรอบเลือกชุด', 400)
    if action == 'remove':
        db.session.delete(item)
        db.session.commit()
        items = user_cart(who.id, campaign.id)
        return jsonify({'success': True, 'totals': cart_totals(items, campaign)})

    if action == 'add_size':
        product = item.product
        if not product:
            return _json_error('ไม่พบสินค้า')
        siblings = UniformCartItem.query.filter_by(
            user_id=item.user_id,
            campaign_id=item.campaign_id,
            product_id=item.product_id,
        ).all()
        if any(row.variant_id is None for row in siblings):
            return _json_error('เลือกขนาดของแถวที่เพิ่มไว้ก่อน')
        available = [v for v in (product.variants or []) if v.is_available]
        if len(siblings) >= len(available):
            return _json_error('เพิ่มครบทุกขนาดของสินค้านี้แล้ว')
        donor = item if item.qty > 1 else next((row for row in siblings if row.qty > 1), None)
        if donor:
            donor.qty -= 1
        else:
            others = [row for row in user_cart(who.id, campaign.id)]
            shirts = sum((row.product.shirt_units or 0) * row.qty for row in others if row.product) + (product.shirt_units or 0)
            pants = sum((row.product.pants_units or 0) * row.qty for row in others if row.product) + (product.pants_units or 0)
            if shirts > campaign.shirt_quota:
                return _json_error(f'โควต้าเสื้อเต็ม ({campaign.shirt_quota} ตัว) ลดจำนวนขนาดเดิมก่อน แล้วค่อยเพิ่มขนาด')
            if pants > campaign.pants_quota:
                return _json_error(f'โควต้ากางเกงเต็ม ({campaign.pants_quota} ตัว) ลดจำนวนขนาดเดิมก่อน แล้วค่อยเพิ่มขนาด')
        db.session.add(UniformCartItem(
            user_id=item.user_id,
            campaign_id=item.campaign_id,
            product_id=item.product_id,
            variant_id=None,
            extra_size='',
            qty=1,
            want_hemming=False,
        ))
        db.session.commit()
        items = user_cart(who.id, campaign.id)
        return jsonify({'success': True, 'message': 'เพิ่มขนาดแล้ว เลือกไซซ์และจำนวนได้เลย', 'totals': cart_totals(items, campaign)})

    if 'qty' in data:
        try:
            requested = int(data.get('qty'))
        except (TypeError, ValueError):
            requested = item.qty
        if requested > MAX_QTY:
            return _json_error(f'สั่งได้สูงสุด {MAX_QTY} ชิ้นต่อรายการ')
        qty = _parse_int(data.get('qty'), item.qty, 0, MAX_QTY)
        if qty <= 0:
            db.session.delete(item)
            db.session.commit()
            items = user_cart(who.id, campaign.id)
            return jsonify({'success': True, 'totals': cart_totals(items, campaign)})
        others = [it for it in user_cart(who.id, campaign.id) if it.id != item.id]
        shirts = sum((it.product.shirt_units or 0) * it.qty for it in others if it.product) + (item.product.shirt_units or 0) * qty
        pants = sum((it.product.pants_units or 0) * it.qty for it in others if it.product) + (item.product.pants_units or 0) * qty
        if shirts > campaign.shirt_quota:
            return _json_error(f'เกินโควต้าเสื้อ ({campaign.shirt_quota} ตัว)')
        if pants > campaign.pants_quota:
            return _json_error(f'เกินโควต้ากางเกง ({campaign.pants_quota} ตัว)')
        item.qty = qty

    if 'variant_id' in data:
        vid = _parse_int(data.get('variant_id'), 0, 0, 10**9)
        variant = UniformVariant.query.filter_by(id=vid, product_id=item.product_id, is_available=True).first()
        if not variant:
            return _json_error('ขนาดไม่ถูกต้อง')
        item.variant_id = variant.id
    if 'swap_product_id' in data:
        return _swap_cart_product(item, who, campaign, data.get('swap_product_id'))

    if 'extra_size' in data:
        extra_size = str(data.get('extra_size') or '').strip()[:40]
        if item.product and item.product.size_mode == 'set':
            cut, waist = _split_set_extra(extra_size)
            cuts = {code for code, _label in cuts_for_product(item.product)}
            if cuts and cut and cut not in cuts:
                return _json_error('แบบชุดไม่ถูกต้อง')
            if waist and waist not in WAIST_SIZES:
                return _json_error('ขนาดเอวไม่ถูกต้อง')
        item.extra_size = extra_size
    if 'want_hemming' in data:
        item.want_hemming = bool(data.get('want_hemming')) and bool(item.product and item.product.needs_hemming)

    dup = UniformCartItem.query.filter(
        UniformCartItem.user_id == item.user_id,
        UniformCartItem.campaign_id == item.campaign_id,
        UniformCartItem.product_id == item.product_id,
        UniformCartItem.variant_id == item.variant_id,
        UniformCartItem.extra_size == (item.extra_size or ''),
        UniformCartItem.id != item.id,
    ).first()
    if dup:
        merged_qty = min(MAX_QTY, dup.qty + item.qty)
        others = [it for it in user_cart(who.id, campaign.id) if it.id not in (item.id, dup.id)]
        shirts = sum((it.product.shirt_units or 0) * it.qty for it in others if it.product) + (item.product.shirt_units or 0) * merged_qty
        pants = sum((it.product.pants_units or 0) * it.qty for it in others if it.product) + (item.product.pants_units or 0) * merged_qty
        if shirts > campaign.shirt_quota:
            db.session.rollback()
            return _json_error(f'เกินโควต้าเสื้อ ({campaign.shirt_quota} ตัว)')
        if pants > campaign.pants_quota:
            db.session.rollback()
            return _json_error(f'เกินโควต้ากางเกง ({campaign.pants_quota} ตัว)')
        dup.qty = merged_qty
        dup.want_hemming = dup.want_hemming or item.want_hemming
        db.session.delete(item)

    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return _json_error('ขนาดนี้มีในตะกร้าแล้ว กรุณารีเฟรชหน้า')
    items = user_cart(who.id, campaign.id)
    return jsonify({'success': True, 'totals': cart_totals(items, campaign), 'merged': bool(dup)})


@uniform_bp.route('/api/favorite/<int:product_id>', methods=['POST'])
@login_required
def api_favorite(product_id):
    product = UniformProduct.query.get_or_404(product_id)
    who = shopper()
    existing = UniformFavorite.query.filter_by(user_id=who.id, product_id=product.id).first()
    if existing:
        db.session.delete(existing)
        db.session.commit()
        return jsonify({'success': True, 'favorited': False})
    db.session.add(UniformFavorite(user_id=who.id, product_id=product.id))
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({'success': True, 'favorited': True})
    return jsonify({'success': True, 'favorited': True})


def _choice_products(who):
    group = job_group_for_user(who)
    rows = (
        UniformProduct.query
        .filter(UniformProduct.is_active.is_(True), UniformProduct.option_group.in_(('shirt', 'pants')))
        .order_by(UniformProduct.sort_order, UniformProduct.id)
        .all()
    )
    out = {'shirt': [], 'pants': []}
    for product in rows:
        if product.option_group in out and product_allowed_for_group(product, group, who):
            out[product.option_group].append(product)
    return out


_SAMPLE_IMAGE = {
    'UF-POLO-M': 'uploads/uniform/uf-polo-men.png',
    'UF-POLO-W': 'uploads/uniform/uf-polo-women.png',
    'UF-SAFARI': 'uploads/uniform/uf-safari.png',
    'UF-JUMP': 'uploads/uniform/uf-jump.png',
    'UF-VEST': 'uploads/uniform/uf-vest.png',
    'UF-COVER': 'uploads/uniform/uf-coverall.png',
    'UF-SLACK': 'uploads/uniform/uf-slack.png',
}


def _uniform_file_exists(rel):
    path = (rel or '').strip().replace('\\', '/')
    if not path or '://' in path or path.startswith('/') or '..' in path:
        return False
    full = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static', *path.split('/'))
    return os.path.isfile(full)


def _sample_image_path(product):
    if not product:
        return ''
    sample = _SAMPLE_IMAGE.get(product.sku or '')
    if sample:
        return sample
    if product.category == 'pants':
        return 'uploads/uniform/uf-pants-women.png' if product.gender == 'female' else 'uploads/uniform/uf-pants-men.png'
    return ''


def display_image_path(product):
    """Relative static path that exists on disk. Admin upload wins; sample photo fills a missing file."""
    if not product:
        return ''
    stored = (getattr(product, 'image_path', None) or '').strip()
    if _uniform_file_exists(stored):
        return stored
    sample = _sample_image_path(product)
    return sample if _uniform_file_exists(sample) else ''


def stored_image_missing(product):
    stored = (getattr(product, 'image_path', None) or '').strip() if product else ''
    return bool(stored) and not _uniform_file_exists(stored)


def _product_image_url(product):
    path = display_image_path(product)
    return url_for('static', filename=path) if path else ''


def _choice_payload(product):
    return {
        'id': product.id,
        'name': product.name,
        'gender': product.gender or 'unisex',
        'sku': product.sku,
        'image': _product_image_url(product),
    }


def _package_set(pkg):
    for line in pkg.items or []:
        product = line.product
        if product and product.category == 'set' and (line.qty or 0) > 0:
            return product
    return None


def _pants_picks(data, slack_qty, gender, group, who):
    """หลายแบบกางเกงในรูปแบบเดียว จำนวนรวมต้องเท่ากับจำนวนในรูปแบบ"""
    raw = data.get('pants')
    pairs = []
    if isinstance(raw, list):
        for row in raw:
            if not isinstance(row, dict):
                continue
            pid = _parse_int(row.get('id'), 0, 0, 10**9)
            qty = _parse_int(row.get('qty'), 0, 1, MAX_QTY)
            if pid and qty:
                pairs.append((pid, qty))
    if not pairs and data.get('pants_product_id'):
        pairs = [(_parse_int(data.get('pants_product_id'), 0, 0, 10**9), slack_qty)]
    if not pairs:
        return None, 'กรุณาเลือกกางเกงอย่างน้อย 1 แบบ'
    if sum(qty for _pid, qty in pairs) != slack_qty:
        return None, f'จำนวนกางเกงรวมกันต้องเท่ากับ {slack_qty} ตัว'
    seen = set()
    resolved = []
    for pid, qty in pairs:
        if pid in seen:
            return None, 'เลือกกางเกงแบบเดียวกันซ้ำ'
        seen.add(pid)
        product = UniformProduct.query.get(pid)
        if not _match_package_choice(product, 'pants', gender, group, who):
            return None, 'กรุณาเลือกกางเกงที่ตรงกับเพศ'
        resolved.append((product, qty))
    return resolved, None


def _match_package_choice(product, slot, gender, group, who):
    if not product or not product.is_active or (product.option_group or '') != slot:
        return False
    if (product.gender or 'unisex') not in (gender, 'unisex'):
        return False
    return product_allowed_for_group(product, group, who)


def _swap_cart_product(item, who, campaign, raw_id):
    new = UniformProduct.query.filter_by(
        id=_parse_int(raw_id, 0, 0, 10**9), is_active=True,
    ).first()
    old = item.product
    slot = (old.option_group or '') if old else ''
    if not new or not slot or (new.option_group or '') != slot:
        return _json_error('เปลี่ยนชนิดนี้ไม่ได้')
    group = job_group_for_user(who)
    if not product_allowed_for_group(new, group, who):
        return _json_error(f'{new.name} ไม่ได้อยู่ในชุดของหน่วยงานคุณ')
    siblings = UniformCartItem.query.filter_by(
        user_id=item.user_id, campaign_id=item.campaign_id, product_id=old.id,
    ).all()
    qty = sum(row.qty for row in siblings)
    if qty > MAX_QTY:
        return _json_error(f'สั่งได้สูงสุด {MAX_QTY} ชิ้นต่อรายการ')
    others = [row for row in user_cart(who.id, campaign.id) if row.product_id != old.id]
    shirts = sum((row.product.shirt_units or 0) * row.qty for row in others if row.product) + (new.shirt_units or 0) * qty
    pants = sum((row.product.pants_units or 0) * row.qty for row in others if row.product) + (new.pants_units or 0) * qty
    if shirts > campaign.shirt_quota:
        return _json_error(f'เกินโควต้าเสื้อ ({campaign.shirt_quota} ตัว)')
    if pants > campaign.pants_quota:
        return _json_error(f'เกินโควต้ากางเกง ({campaign.pants_quota} ตัว)')
    keeper = siblings[0]
    keeper.product_id = new.id
    keeper.variant_id = None
    keeper.extra_size = ''
    keeper.qty = qty
    keeper.want_hemming = False
    for row in siblings[1:]:
        db.session.delete(row)
    db.session.flush()
    dup = UniformCartItem.query.filter(
        UniformCartItem.user_id == keeper.user_id,
        UniformCartItem.campaign_id == keeper.campaign_id,
        UniformCartItem.product_id == new.id,
        UniformCartItem.variant_id.is_(None),
        UniformCartItem.extra_size == '',
        UniformCartItem.id != keeper.id,
    ).first()
    if dup:
        dup.qty = min(MAX_QTY, dup.qty + keeper.qty)
        db.session.delete(keeper)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return _json_error('ชนิดนี้มีในตะกร้าแล้ว กรุณารีเฟรชหน้า')
    return jsonify({
        'success': True,
        'message': f'เปลี่ยนเป็น {new.name} แล้ว เลือกขนาดใหม่ได้เลย',
        'totals': cart_totals(user_cart(who.id, campaign.id), campaign),
    })


@uniform_bp.route('/api/package-choices/<int:pkg_id>', methods=['POST'])
@login_required
def api_package_choices(pkg_id):
    who = shopper()
    campaign = get_active_campaign()
    pkg = UniformPackage.query.filter_by(id=pkg_id, is_active=True).first()
    if not campaign or not pkg or pkg.campaign_id != campaign.id:
        return _json_error('ไม่พบรูปแบบชุด')
    group = job_group_for_user(who)
    if not package_allowed_for_group(pkg, group):
        return _json_error('รูปแบบนี้ไม่ตรงกับชุดของหน่วยงานคุณ')
    qtys = package_qtys(pkg)
    catalog = _choice_products(who)
    set_product = _package_set(pkg)
    set_image = _product_image_url(set_product)
    cuts = [
        {'code': code, 'label': label, 'image': set_image}
        for code, label in cuts_for_product(set_product)
    ] if set_product else []
    return jsonify({
        'success': True,
        'name': pkg.name,
        'gender': 'female' if polo_sku_for_user(who) == 'UF-POLO-W' else 'male',
        'needs_shirt': qtys['polo'] > 0,
        'needs_pants': qtys['slack'] > 0,
        'shirts': [_choice_payload(p) for p in catalog['shirt']],
        'pants': [_choice_payload(p) for p in catalog['pants']],
        'cuts': cuts,
        'set_name': set_product.name if set_product else '',
        'pants_count': qtys['slack'],
    })


@uniform_bp.route('/api/apply-package', methods=['POST'])
@login_required
def api_apply_package():
    who = shopper()
    campaign = get_active_campaign()
    if not campaign or not campaign.is_open:
        return _json_error('ยังไม่เปิดรอบเลือกชุด')
    if active_order(who.id, campaign.id):
        return _json_error('คุณส่งคำขอในรอบนี้แล้ว')
    data = request.get_json(silent=True) or {}
    pkg_id = _parse_int(data.get('package_id'), 0, 0, 10**9)
    pkg = UniformPackage.query.filter_by(id=pkg_id, is_active=True).first()
    if not pkg:
        return _json_error('ไม่พบรูปแบบชุด')
    if pkg.campaign_id != campaign.id:
        return _json_error('รูปแบบนี้ไม่ใช่ของรอบปัจจุบัน')
    if not pkg.items:
        return _json_error('รูปแบบนี้เป็นเลือกเอง — เลือกสินค้าจากร้านค้า')
    group = job_group_for_user(who)
    if not package_allowed_for_group(pkg, group):
        return _json_error('รูปแบบนี้ไม่ตรงกับชุดของหน่วยงานคุณ')

    gender = (data.get('gender') or '').strip().lower()
    if gender not in ('male', 'female'):
        return _json_error('กรุณาเลือกเพศ')
    qtys = package_qtys(pkg)
    shirt = pants_choice = None
    if qtys['polo'] > 0:
        shirt = UniformProduct.query.get(_parse_int(data.get('shirt_product_id'), 0, 0, 10**9))
        if not _match_package_choice(shirt, 'shirt', gender, group, who):
            return _json_error('กรุณาเลือกเสื้อที่ตรงกับเพศ')
    pants_picks = []
    if qtys['slack'] > 0:
        pants_picks, pants_err = _pants_picks(data, qtys['slack'], gender, group, who)
        if pants_err:
            return _json_error(pants_err)
    set_product = _package_set(pkg)
    cut = (data.get('cut') or '').strip()
    cuts = {code for code, _label in cuts_for_product(set_product)} if set_product else set()
    if cuts and cut not in cuts:
        return _json_error('กรุณาเลือกแบบชุด')

    staged_lines = []
    for line in pkg.items:
        product = line.product
        if product and (product.option_group == 'shirt' or (product.sku or '').startswith('UF-POLO-')):
            product = shirt or product
        elif product and (product.option_group == 'pants' or product.sku == 'UF-SLACK'):
            for chosen, piece_qty in pants_picks:
                if not product_allowed_for_group(chosen, group, who):
                    return _json_error(f'{chosen.name} ไม่ได้อยู่ในชุดของหน่วยงานคุณ')
                staged_lines.append((chosen, piece_qty, ''))
            continue
        if not product or not product.is_active:
            continue
        if not product_allowed_for_group(product, group, who):
            return _json_error(f'{product.name} ไม่ได้อยู่ในชุดของหน่วยงานคุณ')
        extra = f'{cut}|' if product.category == 'set' and cut else ''
        staged_lines.append((product, max(1, min(MAX_QTY, line.qty or 1)), extra))

    UniformCartItem.query.filter_by(user_id=who.id, campaign_id=campaign.id).delete(
        synchronize_session='fetch'
    )
    db.session.flush()

    for product, qty, extra in staged_lines:
        db.session.add(UniformCartItem(
            user_id=who.id,
            campaign_id=campaign.id,
            product_id=product.id,
            variant_id=None,
            extra_size=extra,
            qty=qty,
            want_hemming=bool(product.needs_hemming),
        ))
    db.session.flush()
    staged = user_cart(who.id, campaign.id)
    totals = cart_totals(staged, campaign)
    if totals['shirts'] > campaign.shirt_quota or totals['pants'] > campaign.pants_quota:
        db.session.rollback()
        return _json_error(
            f'รูปแบบนี้เกินโควต้า (เสื้อ {totals["shirts"]}/{campaign.shirt_quota} '
            f'กางเกง {totals["pants"]}/{campaign.pants_quota})'
        )
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return _json_error('ไม่สามารถใส่รูปแบบได้ กรุณาลองใหม่')
    items = user_cart(who.id, campaign.id)
    return jsonify({
        'success': True,
        'message': f'ใส่ {pkg.name} ในตะกร้าแล้ว กรุณาเลือกขนาดแต่ละรายการ',
        'redirect': url_for('uniform_bp.cart'),
        'totals': cart_totals(items, campaign),
    })


@uniform_bp.route('/checkout', methods=['POST'])
@login_required
def checkout():
    who = shopper()
    campaign = get_active_campaign()
    if not campaign or not campaign.is_open:
        flash('ยังไม่เปิดรอบเลือกชุด', 'warning')
        return redirect(url_for('uniform_bp.shop'))
    if active_order(who.id, campaign.id):
        flash('คุณส่งคำขอในรอบนี้แล้ว', 'info')
        return redirect(url_for('uniform_bp.my_page'))

    items = user_cart(who.id, campaign.id)
    if not items:
        flash('ตะกร้าว่าง กรุณาเลือกสินค้า', 'warning')
        return redirect(url_for('uniform_bp.shop'))
    if any(line_missing_size(it) for it in items):
        flash('กรุณาเลือกขนาดให้ครบทุกชิ้นก่อนส่งคำขอ', 'warning')
        return redirect(url_for('uniform_bp.cart'))
    group = job_group_for_user(who)
    if any(it.product and not product_allowed_for_group(it.product, group, who) for it in items):
        flash('ตะกร้ามีสินค้าที่ไม่ตรงกับชุดของหน่วยงานคุณ กรุณาลบออกก่อนส่งคำขอ', 'warning')
        return redirect(url_for('uniform_bp.cart'))

    totals = cart_totals(items, campaign)
    if totals['shirts'] > campaign.shirt_quota or totals['pants'] > campaign.pants_quota:
        flash('จำนวนเกินโควต้าที่กำหนด', 'danger')
        return redirect(url_for('uniform_bp.cart'))
    if totals['shirts'] == 0 and totals['pants'] == 0:
        flash('กรุณาเลือกเสื้อหรือกางเกงอย่างน้อย 1 รายการ', 'warning')
        return redirect(url_for('uniform_bp.cart'))

    User.query.filter_by(id=who.id).with_for_update().first()
    if active_order(who.id, campaign.id):
        flash('คุณส่งคำขอในรอบนี้แล้ว', 'info')
        return redirect(url_for('uniform_bp.my_page'))

    note = (request.form.get('note') or '').strip()
    proxy = who.id != current_user.id
    if proxy:
        tag = f"สั่งแทนโดย {current_user.name}"
        note = f"{tag} · {note}" if note else tag
    note = note[:400]
    order = UniformOrder(
        order_no=generate_order_no(),
        user_id=who.id,
        campaign_id=campaign.id,
        status='submitted',
        note=note or None,
        shirt_total=totals['shirts'],
        pants_total=totals['pants'],
        hemming_qty=totals['hemming_qty'],
        hemming_amount=totals['hemming_amount'],
        submitted_at=datetime.now(),
        org_unit_l3=(job_profile_for_user(who).get('org_unit_l3') or None),
        uniform_group=group if group in ('office_jl5', 'factory_jl1_4') else None,
    )
    db.session.add(order)
    db.session.flush()
    for it in items:
        size = it.variant.size_label if it.variant else '—'
        if it.extra_size:
            size = f"{size} · {describe_extra(it.extra_size, it.product)}"
        db.session.add(UniformOrderItem(
            order_id=order.id,
            product_id=it.product_id,
            variant_id=it.variant_id,
            product_name=it.product.name if it.product else '',
            size_label=size,
            extra_size=it.extra_size or None,
            qty=it.qty,
            counts_as=it.product.counts_as if it.product else 'shirt',
            shirt_units=it.product.shirt_units if it.product else 0,
            pants_units=it.product.pants_units if it.product else 0,
            want_hemming=bool(it.want_hemming),
        ))
    record_order_history(who, order, items)
    for it in items:
        db.session.delete(it)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        flash('ไม่สามารถบันทึกคำขอได้ กรุณาลองอีกครั้ง', 'danger')
        return redirect(url_for('uniform_bp.cart'))
    if proxy:
        session.pop('uf_proxy_user_id', None)
        log_action('uniform.order.proxy', 'UniformOrder', order.id, {
            'order_no': order.order_no, 'for_user': who.id,
        })
        flash(f'ส่งคำขอแทน {who.thai_name or who.name} แล้ว · {order.order_no}', 'success')
    else:
        log_action('uniform.order.submit', 'UniformOrder', order.id, {'order_no': order.order_no})
        flash(f'ส่งคำขอชุดยูนิฟอร์ม {order.order_no} เรียบร้อย', 'success')
    return redirect(url_for('uniform_bp.order_view', order_id=order.id))


@uniform_bp.route('/order/<int:order_id>/cancel', methods=['POST'])
@login_required
def cancel_order(order_id):
    order = UniformOrder.query.get_or_404(order_id)
    if order.user_id != current_user.id and not current_user.has_uniform_access:
        abort(403)
    campaign = order.campaign
    if order.status in ('received', 'cancelled'):
        flash('ไม่สามารถยกเลิกคำขอนี้ได้', 'warning')
        return redirect(url_for('uniform_bp.order_view', order_id=order.id))
    if order.user_id == current_user.id and campaign and not campaign.is_open and not current_user.has_uniform_access:
        flash('ปิดรอบแล้ว ไม่สามารถยกเลิกได้', 'warning')
        return redirect(url_for('uniform_bp.order_view', order_id=order.id))
    if order.status in ('packing', 'ready') and not current_user.has_uniform_access:
        flash('คำขออยู่ระหว่างจัดชุด กรุณาติดต่อผู้ดูแล', 'warning')
        return redirect(url_for('uniform_bp.order_view', order_id=order.id))
    reason = (request.form.get('reason') or '').strip()[:255]
    order.status = 'cancelled'
    order.cancelled_at = datetime.now()
    order.cancel_reason = reason or 'ผู้ใช้ยกเลิก'
    db.session.commit()
    log_action('uniform.order.cancel', 'UniformOrder', order.id, {'reason': order.cancel_reason})
    flash('ยกเลิกคำขอแล้ว สามารถเลือกชุดใหม่ได้', 'info')
    return redirect(url_for('uniform_bp.shop'))


# ── Admin ─────────────────────────────────────────────────────

@uniform_bp.route('/admin/groups', methods=['GET', 'POST'])
@login_required
@_admin_required
def admin_groups():
    """แก้กฎหน่วยงานที่ 3 และชุดรายคน — ไม่สร้างผู้ใช้"""
    back_q = (request.values.get('q') or '').strip()
    back_org = (request.values.get('org') or '').strip()
    back_page = request.values.get('page', type=int) or 1

    def _back():
        return redirect(url_for(
            'uniform_bp.admin_groups',
            q=back_q or None,
            org=back_org or None,
            page=back_page if back_page > 1 else None,
        ))

    if request.method == 'POST':
        action = (request.form.get('action') or '').strip()
        try:
            if action == 'save_rule':
                save_org_rule(
                    request.form.get('org_unit_l3'),
                    request.form.get('uniform_group'),
                    request.form.get('rule_id') or None,
                )
                db.session.commit()
                flash('บันทึกกฎชุดแล้ว', 'success')
            elif action == 'delete_rule':
                delete_org_rule(request.form.get('rule_id'))
                db.session.commit()
                flash('ลบกฎชุดแล้ว', 'success')
            elif action == 'save_user':
                user = User.query.get_or_404(request.form.get('user_id', type=int))
                assign_user_uniform(
                    user,
                    request.form.get('org_unit_l3'),
                    request.form.get('uniform_group_override'),
                )
                db.session.commit()
                log_action('uniform.org.assign', 'User', user.id, {
                    'employee_id': user.employee_id,
                    'org_unit_l3': user.org_unit_l3,
                    'override': user.uniform_group_override,
                })
                flash(f'อัปเดตชุดของ {user.employee_id} แล้ว', 'success')
            elif action == 'sync':
                remember_before_sync(current_user.id)
                result = sync_org_units_from_excel(only_blank=False)
                if result.get('updated'):
                    store_after_sync(current_user.id)
                    db.session.commit()
                else:
                    db.session.rollback()
                flash(result.get('message') or 'อัปเดตจากไฟล์แล้ว', 'success' if result.get('ok') else 'warning')
            elif action == 'upload_org':
                upload = request.files.get('file')
                if not upload or not upload.filename:
                    raise ValueError('เลือกไฟล์ .xlsx ก่อนอัปโหลด')
                if not upload.filename.lower().endswith('.xlsx'):
                    raise ValueError('รองรับเฉพาะไฟล์ .xlsx — ดาวน์โหลดแบบฟอร์มจากหน้านี้')
                if _file_too_big(upload, MAX_XLSX_BYTES):
                    raise ValueError('ไฟล์ใหญ่เกิน 8 MB')
                outcome = publish_workbook(
                    upload,
                    current_user.id,
                    note=request.form.get('note'),
                    filename=upload.filename,
                )
                db.session.commit()
                if outcome.get('changed'):
                    flash(
                        f"ทับข้อมูลแล้ว เป็นเวอร์ชัน {outcome['version'].version_no} "
                        f"· กฎ {outcome.get('rules', 0)} · พนักงานในไฟล์ {outcome.get('people', 0)}",
                        'success',
                    )
                else:
                    flash('ไฟล์ตรงกับข้อมูลปัจจุบัน ไม่ได้ทับ', 'warning')
            elif action == 'rollback_org':
                outcome = restore_version(request.form.get('version_id', type=int), current_user.id)
                db.session.commit()
                if outcome.get('changed'):
                    flash(f"ย้อนไปใช้เวอร์ชัน {outcome.get('from_no')} แล้ว เก็บเป็นเวอร์ชัน {outcome['version'].version_no}", 'success')
                else:
                    flash('เวอร์ชันนี้คือข้อมูลที่ใช้อยู่แล้ว', 'warning')
            else:
                flash('ไม่รู้จักคำสั่ง', 'danger')
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), 'danger')
        except Exception as exc:
            db.session.rollback()
            flash(f'บันทึกไม่สำเร็จ: {exc}', 'danger')
        return _back()

    q = back_q
    org_filter = back_org
    page = max(1, back_page)
    per_page = 30
    query = User.query
    if q:
        like = f'%{q}%'
        query = query.filter(or_(
            User.name.ilike(like),
            User.thai_name.ilike(like),
            User.employee_id.ilike(like),
            User.org_unit_l3.ilike(like),
        ))
    if org_filter == '__none__':
        query = query.filter(or_(User.org_unit_l3.is_(None), User.org_unit_l3 == ''))
    elif org_filter:
        query = query.filter(User.org_unit_l3 == org_filter)
    total = query.count()
    pages = max(1, (total + per_page - 1) // per_page)
    page = min(page, pages)
    people = (
        query.order_by(User.employee_id)
        .offset((page - 1) * per_page)
        .limit(per_page)
        .all()
    )
    unassigned = User.query.filter(or_(User.org_unit_l3.is_(None), User.org_unit_l3 == '')).count()
    roster_count = User.query.filter(User.employee_id.isnot(None), User.employee_id != '').count()
    rules = UniformOrgRule.query.order_by(UniformOrgRule.org_unit_l3).all()
    profiles = {u.id: job_profile_for_user(u) for u in people}
    return render_template(
        'uniform_admin_groups.html',
        rules=rules,
        set_choices=SET_CHOICES,
        people=people,
        profiles=profiles,
        q=q,
        org_filter=org_filter,
        page=page,
        pages=pages,
        total=total,
        unassigned=unassigned,
        roster_count=roster_count,
        versions=version_rows(),
    )


@uniform_bp.route('/admin/groups/export')
@login_required
@_admin_required
def admin_groups_export():
    try:
        bio, filename = workbook_for_version(request.args.get('version', type=int))
    except ValueError as exc:
        flash(str(exc), 'danger')
        return redirect(url_for('uniform_bp.admin_groups'))
    return send_file(
        bio,
        as_attachment=True,
        download_name=filename,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )


@uniform_bp.route('/admin/import/export')
@login_required
@_admin_required
def admin_import_export():
    return send_file(
        build_size_workbook(),
        as_attachment=True,
        download_name='ไซซ์พนักงาน-ปัจจุบัน.xlsx',
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )


_CHART_COL_ORDER = ('chest', 'length', 'waist', 'hip', 'shoulder')


def _ordered_chart_cols(rows, labels=None):
    labels = labels or {}
    present = {c['key'] for c in _chart_columns(rows, labels)}
    keys = [k for k in _CHART_COL_ORDER if k in present]
    keys.extend(k for k in present if k not in keys)
    return [{'key': k, 'label': labels.get(k) or _CHART_COL_TH.get(k, k)} for k in keys]


def _parse_size_chart():
    cols = []
    labels = {}
    names = request.form.getlist('col_label')
    for index, key in enumerate(request.form.getlist('col')):
        key = (key or '').strip()
        if not _chart_key_ok(key) or key == 'size' or key in cols:
            continue
        name = ((names[index] if index < len(names) else '') or '').strip()[:40]
        if not name:
            raise ValueError('ใส่ชื่อช่องวัดให้ครบ')
        cols.append(key)
        labels[key] = name
    seen_names = set()
    for name in labels.values():
        token = name.casefold()
        if token in seen_names:
            raise ValueError(f'ชื่อช่อง {name} ซ้ำ')
        seen_names.add(token)
    sizes = request.form.getlist('size')
    values = {key: request.form.getlist(key) for key in cols}
    drop = set(request.form.getlist('drop', type=int))
    rows = []
    seen = set()
    for i, raw in enumerate(sizes):
        if i in drop:
            continue
        size = (raw or '').strip()[:40]
        if not size or size.casefold() in seen:
            continue
        seen.add(size.casefold())
        row = {'size': size}
        for key in cols:
            bucket = values[key]
            row[key] = ((bucket[i] if i < len(bucket) else '') or '').strip()[:40]
        rows.append(row)
    return rows, cols, labels


@uniform_bp.route('/admin/sizes', methods=['GET', 'POST'])
@login_required
@_admin_required
def admin_sizes():
    """แก้ตารางไซซ์ที่พนักงานเห็นในหน้าตารางไซซ์"""
    if request.method == 'POST':
        product = UniformProduct.query.get_or_404(request.form.get('product_id', type=int))
        action = (request.form.get('action') or 'save').strip()
        try:
            if action == 'clear':
                product.size_chart_json = None
                db.session.commit()
                flash(f'ลบตารางไซซ์ของ {product.name} แล้ว', 'success')
            else:
                rows, cols, labels = _parse_size_chart()
                drop_col = (request.form.get('drop_col') or '').strip()
                if drop_col:
                    if drop_col not in cols:
                        raise ValueError('ไม่พบช่องวัดนี้')
                    if len(cols) <= 1:
                        raise ValueError('ต้องเหลือช่องวัดอย่างน้อย 1 คอลัมน์')
                    gone_label = labels.get(drop_col) or _CHART_COL_TH.get(drop_col, drop_col)
                    cols = [key for key in cols if key != drop_col]
                    labels.pop(drop_col, None)
                    for row in rows:
                        row.pop(drop_col, None)
                if action == 'add_col':
                    if not rows:
                        raise ValueError('ใส่ไซซ์อย่างน้อย 1 แถว แล้วค่อยเพิ่มคอลัมน์')
                    label = (request.form.get('new_col_label') or '').strip()[:40]
                    preset = (request.form.get('new_col') or '').strip()
                    if not label and preset in _CHART_COL_TH:
                        label = _CHART_COL_TH[preset]
                    if not label:
                        raise ValueError('ใส่ชื่อช่องวัด')
                    if any(name.casefold() == label.casefold() for name in labels.values()):
                        raise ValueError(f'มีช่อง {label} อยู่แล้ว')
                    known = next((k for k, name in _CHART_COL_TH.items() if k != 'size' and name.casefold() == label.casefold()), None)
                    if known and known not in cols:
                        key = known
                    else:
                        n = 1
                        while f'c{n}' in cols:
                            n += 1
                        key = f'c{n}'
                    if key not in cols:
                        cols.append(key)
                        for row in rows:
                            row.setdefault(key, '')
                    labels[key] = label
                if not rows:
                    if request.form.get('drop') is not None:
                        product.size_chart_json = None
                        db.session.commit()
                        flash(f'ลบไซซ์สุดท้ายของ {product.name} แล้ว', 'success')
                        return redirect(url_for('uniform_bp.admin_sizes', _anchor=f'p-{product.id}'))
                    raise ValueError('ใส่ไซซ์อย่างน้อย 1 แถวก่อนบันทึก')
                ordered = [k for k in _CHART_COL_ORDER if k in cols]
                ordered.extend(k for k in cols if k not in ordered)
                cleaned = []
                custom = {
                    key: labels.get(key) or _CHART_COL_TH.get(key, key)
                    for key in ordered
                    if (labels.get(key) or _CHART_COL_TH.get(key, key)) != _CHART_COL_TH.get(key)
                }
                if custom:
                    cleaned.append({'__labels': custom})
                for row in rows:
                    item = {'size': row['size']}
                    for key in ordered:
                        item[key] = row.get(key, '')
                    cleaned.append(item)
                product.size_chart_json = json.dumps(cleaned, ensure_ascii=False) if any(item.get('size') for item in cleaned) else None
                db.session.commit()
                log_action('uniform.sizechart.update', 'UniformProduct', product.id, {
                    'rows': sum(1 for item in cleaned if item.get('size')),
                    'dropped_col': drop_col or None,
                })
                if drop_col:
                    flash(f'ลบช่อง {gone_label} ของ {product.name} แล้ว', 'success')
                else:
                    flash(f'บันทึกตารางไซซ์ของ {product.name} แล้ว', 'success')
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), 'danger')
        except Exception as exc:
            db.session.rollback()
            flash(f'บันทึกไม่สำเร็จ: {exc}', 'danger')
        return redirect(url_for('uniform_bp.admin_sizes', _anchor=f'p-{product.id}'))

    products = UniformProduct.query.order_by(UniformProduct.sort_order, UniformProduct.id).all()
    boards = []
    for product in products:
        rows = size_chart(product)
        cols = _ordered_chart_cols(rows, chart_labels(product))
        if not cols:
            if product.category == 'set':
                starter = ('chest', 'length', 'waist')
            elif product.category == 'pants':
                starter = ('waist',)
            else:
                starter = ('chest', 'length')
            cols = [{'key': k, 'label': _CHART_COL_TH[k]} for k in starter]
        used = {c['key'] for c in cols}
        extra = [{'key': k, 'label': _CHART_COL_TH[k]} for k in _CHART_COL_ORDER if k not in used]
        boards.append({'product': product, 'rows': rows, 'cols': cols, 'extra': extra})
    return render_template(
        'uniform_admin_sizes.html',
        boards=boards,
        chart_count=sum(1 for b in boards if b['rows']),
        set_count=sum(1 for b in boards if b['product'].category == 'set'),
    )


def _apply_variant_labels(product):
    ids = request.form.getlist('variant_id', type=int)
    labels = request.form.getlist('size_label')
    available = set(request.form.getlist('available', type=int))
    by_id = {v.id: v for v in product.variants}
    pending = []
    seen = set()
    for index, (vid, raw) in enumerate(zip(ids, labels)):
        variant = by_id.get(vid)
        if not variant or variant.product_id != product.id:
            continue
        label = (raw or '').strip()[:40]
        if not label:
            raise ValueError('ชื่อขนาดว่างไม่ได้')
        key = label.casefold()
        if key in seen:
            raise ValueError(f'ขนาด {label} ซ้ำ')
        seen.add(key)
        pending.append((variant, label, vid in available, (index + 1) * 10))
    for variant, _label, _on, _sort in pending:
        variant.size_label = f'__tmp_{variant.id}'
    db.session.flush()
    for variant, label, on, sort in pending:
        variant.size_label = label
        variant.is_available = on
        variant.sort_order = sort
    return seen


def _add_variant(product, label, seen):
    label = (label or '').strip()[:40]
    if not label:
        raise ValueError('ใส่ชื่อขนาดก่อนเพิ่ม')
    if label.casefold() in seen or any(v.size_label.casefold() == label.casefold() for v in product.variants):
        raise ValueError(f'มีขนาด {label} อยู่แล้ว')
    sort = max((v.sort_order or 0) for v in product.variants) if product.variants else 0
    db.session.add(UniformVariant(
        product_id=product.id,
        size_label=label,
        sort_order=sort + 10,
        is_available=True,
    ))


@uniform_bp.route('/admin/products/<int:product_id>/sizes', methods=['POST'])
@login_required
@_admin_required
def admin_product_sizes(product_id):
    product = UniformProduct.query.get_or_404(product_id)
    action = (request.form.get('action') or 'save').strip()
    try:
        if action == 'delete':
            variant = UniformVariant.query.filter_by(
                id=request.form.get('variant_id', type=int),
                product_id=product.id,
            ).first_or_404()
            used = UniformOrderItem.query.filter_by(variant_id=variant.id).first()
            if used:
                variant.is_available = False
                db.session.commit()
                flash(f'ขนาด {variant.size_label} มีในคำขอแล้ว จึงปิดการขายแทนการลบ', 'warning')
            else:
                UniformCartItem.query.filter_by(variant_id=variant.id).delete()
                label = variant.size_label
                db.session.delete(variant)
                db.session.commit()
                flash(f'ลบขนาด {label} แล้ว', 'success')
        else:
            seen = _apply_variant_labels(product)
            new_size = request.form.get('new_size')
            if action == 'add' or (new_size or '').strip():
                _add_variant(product, new_size, seen)
            db.session.commit()
            log_action('uniform.product.sizes', 'UniformProduct', product.id, {'action': action})
            flash(f'บันทึกขนาดของ {product.name} แล้ว', 'success')
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), 'danger')
    except IntegrityError:
        db.session.rollback()
        flash('ขนาดซ้ำหรือถูกใช้งานอยู่ บันทึกไม่ได้', 'danger')
    return redirect(url_for('uniform_bp.admin_products', _anchor=f'p-{product.id}'))


@uniform_bp.route('/admin/entitlement/act', methods=['POST'])
@login_required
@_admin_required
def admin_entitlement_act():
    act = (request.form.get('act') or 'start').strip()
    if act == 'stop':
        session.pop('uf_proxy_user_id', None)
        flash('เลิกสั่งแทนแล้ว ตะกร้าของคุณกลับมาเป็นของตัวเอง', 'info')
        return redirect(url_for('uniform_bp.admin_entitlement'))
    person = User.query.get(_parse_int(request.form.get('user'), 0, 0, 10**9))
    if not person or person.is_active is False:
        flash('ไม่พบพนักงานที่ต้องการสั่งแทน', 'warning')
        return redirect(url_for('uniform_bp.admin_entitlement'))
    if person.id == current_user.id:
        session.pop('uf_proxy_user_id', None)
        return redirect(url_for('uniform_bp.shop'))
    session['uf_proxy_user_id'] = person.id
    log_action('uniform.proxy.start', 'User', person.id, {'name': person.name})
    slug = (request.form.get('slug') or '').strip()
    if slug and UniformProduct.query.filter_by(slug=slug, is_active=True).first():
        return redirect(url_for('uniform_bp.product_detail', slug=slug))
    return redirect(url_for('uniform_bp.shop'))


@uniform_bp.route('/admin/entitlement')
@login_required
@_admin_required
def admin_entitlement():
    q = (request.args.get('q') or '').strip()
    picked_id = _parse_int(request.args.get('user'), 0, 0, 10**9)
    people = []
    if q:
        like = f'%{q}%'
        people = (
            User.query.filter(
                User.is_active.isnot(False),
                or_(
                    User.name.ilike(like),
                    User.thai_name.ilike(like),
                    User.employee_id.ilike(like),
                    User.department.ilike(like),
                    User.job_title.ilike(like),
                    User.org_unit_l3.ilike(like),
                ),
            )
            .order_by(User.name)
            .limit(12)
            .all()
        )
    person = User.query.get(picked_id) if picked_id else None
    profile = job_profile_for_user(person) if person else None
    campaign = get_active_campaign()
    their_order = active_order(person.id, campaign.id) if person and campaign else None
    their_cart = len(user_cart(person.id, campaign.id)) if person and campaign else 0
    allowed = []
    locked = []
    if person:
        products = UniformProduct.query.filter_by(is_active=True).order_by(UniformProduct.sort_order, UniformProduct.id).all()
        for product in products:
            row = {
                'name': product.name,
                'sku': product.sku,
                'slug': product.slug,
                'category': product.category,
                'image': display_image_path(product),
                'icon': product.icon or 'fas fa-shirt',
                'reason': '',
            }
            if product_allowed_for_group(product, profile['group'], person):
                allowed.append(row)
            else:
                row['reason'] = lock_reason_for_product(product, profile, person) or 'ไม่ตรงสิทธิ์'
                locked.append(row)
    return render_template(
        'uniform_admin_entitlement.html',
        q=q,
        people=people,
        person=person,
        profile=profile,
        allowed=allowed,
        locked=locked,
        plant=_plant_staff(person) if person else False,
        campaign=campaign,
        campaign_open=bool(campaign and campaign.is_open),
        their_order=their_order,
        their_cart=their_cart,
    )


@uniform_bp.route('/admin')
@login_required
@_admin_required
def admin_dashboard():
    campaign, rounds, loose, show_loose, round_query = admin_round_context()
    total_products = UniformProduct.query.filter_by(is_active=True).count()
    scoped = orders_in_round(campaign, show_loose)
    total_orders = scoped.count()
    by_status = dict(
        scoped.with_entities(UniformOrder.status, func.count(UniformOrder.id))
        .group_by(UniformOrder.status)
        .all()
    )
    recent = (
        orders_in_round(campaign, show_loose).options(
            joinedload(UniformOrder.user),
            joinedload(UniformOrder.campaign),
            selectinload(UniformOrder.items),
        )
        .order_by(UniformOrder.submitted_at.desc())
        .limit(80)
        .all()
    )
    profile_count = UniformSizeProfile.query.count()
    submitted = by_status.get('submitted', 0)
    return render_template(
        'uniform_admin_dashboard.html',
        campaign=campaign,
        total_products=total_products,
        total_orders=total_orders,
        by_status=by_status,
        recent=recent,
        profile_count=profile_count,
        submitted=submitted,
        status_labels=STATUS_LABELS,
        status_next=STATUS_NEXT,
        statuses=ORDER_STATUSES,
        rounds=rounds,
        loose_orders=loose,
        show_loose=show_loose,
        round_query=round_query,
    )


def _chart_lookup(product):
    """ค่าวัดจากตารางไซซ์ จับคู่ด้วยชื่อไซซ์ เพื่อโชว์ในหน้าสินค้า"""
    rows = size_chart(product)
    cols = []
    for col in _ordered_chart_cols(rows, chart_labels(product)):
        cols.append({
            'key': col['key'],
            'label': col['label'],
            'short': _col_short(col),
        })
    by_size = {}
    preview = []
    for row in rows:
        key = (row.get('size') or '').strip().lower()
        if key:
            by_size[key] = row
        if len(preview) < 3 and key:
            bits = []
            for col in cols:
                value = (row.get(col['key']) or '').strip()
                if value:
                    bits.append({'short': col['short'], 'value': value})
            preview.append({'size': row.get('size') or '', 'bits': bits})
    return {'cols': cols, 'by_size': by_size, 'count': len(by_size), 'preview': preview}


@uniform_bp.route('/admin/products')
@login_required
@_admin_required
def admin_products():
    products = UniformProduct.query.order_by(UniformProduct.sort_order, UniformProduct.id).all()
    active_count = sum(1 for p in products if p.is_active)
    order_counts = dict(
        db.session.query(UniformOrderItem.product_id, func.count(UniformOrderItem.id))
        .filter(UniformOrderItem.product_id.isnot(None))
        .group_by(UniformOrderItem.product_id)
        .all()
    )
    return render_template(
        'uniform_admin_products.html',
        products=products,
        charts={p.id: _chart_lookup(p) for p in products},
        cuts_for=cuts_for_product,
        active_count=active_count,
        inactive_count=len(products) - active_count,
        order_counts=order_counts,
        open_create=request.args.get('new') == '1',
    )


@uniform_bp.route('/admin/products/<int:product_id>/toggle', methods=['POST'])
@login_required
@_admin_required
def admin_product_toggle(product_id):
    product = UniformProduct.query.get_or_404(product_id)
    data = request.get_json(silent=True) or request.form
    field = (data.get('field') or '').strip()
    allowed = {'is_active', 'is_featured', 'needs_hemming'}
    if field not in allowed:
        return _json_error('ไม่สามารถสลับค่านี้ได้')
    setattr(product, field, not bool(getattr(product, field)))
    db.session.commit()
    log_action('uniform.product.toggle', 'UniformProduct', product.id, {
        'field': field, 'value': getattr(product, field),
    })
    return jsonify({'success': True, 'field': field, 'value': bool(getattr(product, field))})


_PRODUCT_CATEGORIES = ('shirt', 'pants', 'set')
_PRODUCT_GENDERS = ('male', 'female', 'unisex')
_PRODUCT_GROUPS = ('all', 'office_jl5', 'factory_jl1_4', 'plant')
_OPTION_GROUPS = ('', 'shirt', 'pants')
_PRODUCT_SIZE_MODES = ('single', 'waist', 'female', 'set')
_PRODUCT_COUNTS = ('shirt', 'pants', 'both')


def _clean_sku(raw):
    sku = re.sub(r'[^A-Za-z0-9_-]+', '', (raw or '').strip().upper())
    return sku[:40]


def _unique_slug(seed, ignore_id=None):
    root = re.sub(r'[^a-z0-9]+', '-', (seed or '').lower()).strip('-')[:64] or 'item'
    slug = root
    n = 2
    while True:
        query = UniformProduct.query.filter_by(slug=slug)
        if ignore_id:
            query = query.filter(UniformProduct.id != ignore_id)
        if query.first() is None:
            return slug
        slug = f'{root[:58]}-{n}'
        n += 1
        if n > 50:
            return f'{root[:50]}-{uuid.uuid4().hex[:8]}'


def _starter_sizes(size_mode):
    if size_mode == 'waist':
        return [str(n) for n in range(30, 41, 2)]
    if size_mode == 'female':
        return ['SS', 'S', 'M', 'L', 'XL']
    return ['S', 'M', 'L', 'XL', '2XL']


def _save_product_image(file):
    if not file or not file.filename:
        return None, None
    ext = file.filename.rsplit('.', 1)[-1].lower() if '.' in file.filename else ''
    if ext not in ALLOWED_IMAGE:
        return None, 'รองรับเฉพาะ PNG, JPG, GIF, WEBP'
    if _file_too_big(file, MAX_IMAGE_BYTES):
        return None, 'ไฟล์รูปใหญ่เกิน 5 MB'
    os.makedirs(UPLOAD_FOLDER, exist_ok=True)
    name = f'{uuid.uuid4().hex}.{ext}'
    file.save(os.path.join(UPLOAD_FOLDER, name))
    return f'uploads/uniform/{name}', None


def _choice(raw, allowed):
    value = (raw or '').strip()
    return value if value in allowed else None


def _optional_count(raw, max_v):
    text = (raw or '').strip()
    if not text:
        return None
    n = _parse_int(text, 0, 0, max_v)
    return n or None


def _cuts_json_from_form():
    codes = request.form.getlist('cut_code')
    labels = request.form.getlist('cut_label')
    pairs = []
    used = set()
    n = 1
    for code, label in zip(codes, labels):
        label = (label or '').strip()[:80]
        if not label:
            continue
        code = re.sub(r'[^a-z0-9_-]+', '', (code or '').strip().lower())[:20]
        if not code or code in used:
            while f'c{n}' in used:
                n += 1
            code = f'c{n}'
            n += 1
        used.add(code)
        pairs.append({'code': code, 'label': label})
    return json.dumps(pairs, ensure_ascii=False)


def _catalog_from_form(product=None):
    """Shared catalog fields for create and edit. Returns (data, error)."""
    name = (request.form.get('name') or '').strip()[:120]
    if not name:
        return None, 'กรุณาระบุชื่อสินค้า'
    sku = _clean_sku(request.form.get('sku') or (product.sku if product else ''))
    if len(sku) < 2:
        return None, 'รหัส SKU ใช้อักษร ตัวเลข หรือขีด อย่างน้อย 2 ตัว'
    taken = UniformProduct.query.filter(func.lower(UniformProduct.sku) == sku.lower())
    if product:
        taken = taken.filter(UniformProduct.id != product.id)
    if taken.first():
        return None, f'รหัส {sku} มีอยู่แล้ว'
    category = (request.form.get('category') or (product.category if product else 'shirt')).strip()
    if category not in _PRODUCT_CATEGORIES:
        return None, 'ประเภทสินค้าไม่ถูกต้อง'
    gender = (request.form.get('gender') or (product.gender if product else 'unisex')).strip()
    if gender not in _PRODUCT_GENDERS:
        return None, 'เพศไม่ถูกต้อง'
    group = (request.form.get('eligible_group') or (product.eligible_group if product else 'all')).strip()
    if group not in _PRODUCT_GROUPS:
        return None, 'สายงานไม่ถูกต้อง'
    size_mode = (request.form.get('size_mode') or (product.size_mode if product else 'single')).strip()
    if size_mode not in _PRODUCT_SIZE_MODES:
        return None, 'แบบไซซ์ไม่ถูกต้อง'
    style = re.sub(r'[^a-z0-9_-]+', '', (request.form.get('style') or '').strip().lower())[:40]
    if not style:
        style = (product.style if product else '') or category
    counts_as = (request.form.get('counts_as') or '').strip()
    if counts_as not in _PRODUCT_COUNTS:
        counts_as = {'shirt': 'shirt', 'pants': 'pants'}.get(category, 'both')
    defaults = {'shirt': (1, 0), 'pants': (0, 1), 'set': (1, 1), 'both': (1, 1)}
    shirt_default, pants_default = defaults.get(counts_as, (1, 0))
    if product and 'shirt_units' not in request.form:
        shirt_default = product.shirt_units
        pants_default = product.pants_units
    data = {
        'name': name,
        'sku': sku,
        'category': category,
        'gender': gender,
        'eligible_group': group,
        'size_mode': size_mode,
        'style': style,
        'counts_as': counts_as,
        'shirt_units': _parse_int(request.form.get('shirt_units'), shirt_default, 0, 20),
        'pants_units': _parse_int(request.form.get('pants_units'), pants_default, 0, 20),
        'sort_order': _parse_int(request.form.get('sort_order'), product.sort_order if product else 0, 0, 9999),
        'fabric': _choice(request.form.get('fabric'), ('thick', 'thin')),
        'pleat': _choice(request.form.get('pleat'), ('none', 'pleated')),
        'button_count': _optional_count(request.form.get('button_count'), 6),
        'option_group': (request.form.get('option_group') or '').strip() if (request.form.get('option_group') or '').strip() in _OPTION_GROUPS else '',
        'description': (request.form.get('description') or '').strip()[:800] or None,
        'care_notes': (request.form.get('care_notes') or '').strip()[:300] or None,
        'fabric_info': (request.form.get('fabric_info') or '').strip()[:200] or None,
        'is_active': request.form.get('is_active') == '1',
        'is_featured': request.form.get('is_featured') == '1',
        'needs_hemming': request.form.get('needs_hemming') == '1',
    }
    if request.form.get('cuts_present') == '1':
        data['cuts_json'] = _cuts_json_from_form()
    return data, None


def _apply_catalog(product, data):
    for key, value in data.items():
        setattr(product, key, value)


def _products_redirect(anchor=None, open_create=False):
    return redirect(url_for(
        'uniform_bp.admin_products',
        new=1 if open_create else None,
        _anchor=anchor,
    ))


@uniform_bp.route('/admin/products/new', methods=['POST'])
@login_required
@_admin_required
def admin_product_create():
    data, err = _catalog_from_form()
    if err:
        flash(err, 'danger')
        return _products_redirect(open_create=True)
    image_path, image_err = _save_product_image(request.files.get('image'))
    if image_err:
        flash(image_err, 'danger')
        return _products_redirect(open_create=True)
    max_sort = db.session.query(func.max(UniformProduct.sort_order)).scalar() or 0
    if not request.form.get('sort_order'):
        data['sort_order'] = int(max_sort) + 10
    product = UniformProduct(slug=_unique_slug(data['sku']), image_path=image_path, icon='fas fa-shirt')
    _apply_catalog(product, data)
    db.session.add(product)
    db.session.flush()
    for index, label in enumerate(_starter_sizes(product.size_mode)):
        db.session.add(UniformVariant(
            product_id=product.id,
            size_label=label,
            sort_order=(index + 1) * 10,
            is_available=True,
        ))
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        flash('บันทึกสินค้าไม่สำเร็จ เพราะรหัสซ้ำ', 'danger')
        return _products_redirect(open_create=True)
    log_action('uniform.product.create', 'UniformProduct', product.id, {'sku': product.sku, 'name': product.name})
    flash(f'เพิ่ม {product.name} แล้ว พร้อมไซซ์เริ่มต้น เปิดขายได้เมื่อพร้อม', 'success')
    return _products_redirect(anchor=f'p-{product.id}')


@uniform_bp.route('/admin/products/<int:product_id>/delete', methods=['POST'])
@login_required
@_admin_required
def admin_product_delete(product_id):
    product = UniformProduct.query.get_or_404(product_id)
    name = product.name
    sku = product.sku
    image_path = product.image_path
    variant_ids = [v.id for v in product.variants]
    order_rows = UniformOrderItem.query.filter_by(product_id=product.id).update({
        UniformOrderItem.product_id: None,
        UniformOrderItem.variant_id: None,
    }, synchronize_session=False)
    if variant_ids:
        order_rows += UniformOrderItem.query.filter(
            UniformOrderItem.variant_id.in_(variant_ids)
        ).update({
            UniformOrderItem.product_id: None,
            UniformOrderItem.variant_id: None,
        }, synchronize_session=False)
        UniformCartItem.query.filter(
            UniformCartItem.variant_id.in_(variant_ids)
        ).delete(synchronize_session=False)
    UniformCartItem.query.filter_by(product_id=product.id).delete(synchronize_session=False)
    UniformFavorite.query.filter_by(product_id=product.id).delete(synchronize_session=False)
    UniformPackageItem.query.filter_by(product_id=product.id).delete(synchronize_session=False)
    db.session.delete(product)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        flash('ลบสินค้านี้ไม่ได้ เพราะยังถูกอ้างอิงอยู่ ปิดการขายแทนได้', 'danger')
        return _products_redirect(anchor=f'p-{product_id}')
    if image_path and image_path.startswith('uploads/uniform/'):
        try:
            full = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static', image_path.replace('/', os.sep))
            if os.path.isfile(full):
                os.remove(full)
        except OSError:
            pass
    log_action('uniform.product.delete', 'UniformProduct', product_id, {
        'sku': sku, 'name': name, 'orders_kept': order_rows,
    })
    extra = f' ประวัติคำสั่งซื้อ {order_rows} รายการยังเก็บชื่อไว้' if order_rows else ''
    flash(f'ลบ {name} แล้ว{extra}', 'success')
    return _products_redirect()


@uniform_bp.route('/admin/products/<int:product_id>', methods=['POST'])
@login_required
@_admin_required
def admin_product_save(product_id):
    product = UniformProduct.query.get_or_404(product_id)
    data, err = _catalog_from_form(product)
    if err:
        flash(err, 'danger')
        return _products_redirect(anchor=f'p-{product.id}')
    image_path, image_err = _save_product_image(request.files.get('image'))
    if image_err:
        flash(image_err, 'danger')
        return _products_redirect(anchor=f'p-{product.id}')
    _apply_catalog(product, data)
    if image_path:
        product.image_path = image_path
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        flash('บันทึกไม่สำเร็จ เพราะรหัสซ้ำ', 'danger')
        return _products_redirect(anchor=f'p-{product.id}')
    log_action('uniform.product.update', 'UniformProduct', product.id, {'name': product.name, 'sku': product.sku})
    flash('บันทึกสินค้าแล้ว', 'success')
    return _products_redirect(anchor=f'p-{product.id}')


@uniform_bp.route('/admin/orders')
@login_required
@_admin_required
def admin_orders():
    campaign, rounds, loose, show_loose, round_query = admin_round_context()
    status = (request.args.get('status') or '').strip()
    q = (request.args.get('q') or '').strip()
    query = orders_in_round(campaign, show_loose)
    if status in ORDER_STATUSES:
        query = query.filter_by(status=status)
    if q:
        like = f'%{q}%'
        query = query.join(User, UniformOrder.user_id == User.id).filter(or_(
            UniformOrder.order_no.ilike(like),
            User.name.ilike(like),
            User.employee_id.ilike(like),
            User.department.ilike(like),
        ))
    orders = (
        query.options(
            joinedload(UniformOrder.user),
            joinedload(UniformOrder.campaign),
            selectinload(UniformOrder.items),
        )
        .order_by(UniformOrder.submitted_at.desc())
        .limit(300)
        .all()
    )
    counts = dict(
        orders_in_round(campaign, show_loose)
        .with_entities(UniformOrder.status, func.count(UniformOrder.id))
        .group_by(UniformOrder.status)
        .all()
    )
    waiting_here = sum(1 for o in orders if o.status == 'submitted')
    return render_template(
        'uniform_admin_orders.html',
        orders=orders,
        status=status,
        q=q,
        status_labels=STATUS_LABELS,
        status_next=STATUS_NEXT,
        statuses=ORDER_STATUSES,
        counts=counts,
        order_total=sum(counts.values()),
        waiting_here=waiting_here,
        capped=len(orders) >= 300,
        campaign=campaign,
        rounds=rounds,
        loose_orders=loose,
        show_loose=show_loose,
        round_query=round_query,
    )


def _set_order_status(order, new_status, reason=None):
    prev = order.status
    if prev == new_status:
        return prev
    order.status = new_status
    if new_status == 'received':
        order.received_at = datetime.now()
    elif prev == 'received':
        order.received_at = None
    if new_status == 'cancelled':
        order.cancelled_at = datetime.now()
        order.cancel_reason = ((reason or 'ผู้ดูแลยกเลิก')[:255]) or 'ผู้ดูแลยกเลิก'
    elif prev == 'cancelled':
        order.cancelled_at = None
        order.cancel_reason = None
    return prev


@uniform_bp.route('/admin/orders/bulk-status', methods=['POST'])
@login_required
@_admin_required
def admin_orders_bulk_status():
    data = request.get_json(silent=True) or {}
    new_status = (data.get('status') or '').strip()
    if new_status not in ORDER_STATUSES:
        return _json_error('สถานะไม่ถูกต้อง')
    raw_ids = data.get('ids') or []
    if not isinstance(raw_ids, list) or not raw_ids:
        return _json_error('ยังไม่ได้เลือกคำขอ')
    if len(raw_ids) > 300:
        return _json_error('เลือกได้ครั้งละไม่เกิน 300 รายการ')
    ids = []
    for raw in raw_ids:
        try:
            ids.append(int(raw))
        except (TypeError, ValueError):
            continue
    if not ids:
        return _json_error('ยังไม่ได้เลือกคำขอ')
    orders = UniformOrder.query.filter(UniformOrder.id.in_(ids)).all()
    updated = []
    for order in orders:
        prev = _set_order_status(order, new_status, reason=data.get('reason'))
        if prev != new_status:
            updated.append(order.id)
    db.session.commit()
    log_action('uniform.order.bulk_status', 'UniformOrder', None, {
        'status': new_status, 'ids': updated, 'count': len(updated),
    })
    return jsonify({
        'success': True,
        'status': new_status,
        'label': STATUS_LABELS.get(new_status, new_status),
        'updated': updated,
        'count': len(updated),
    })


@uniform_bp.route('/admin/orders/<int:order_id>/delete', methods=['POST'])
@login_required
@_admin_required
def admin_order_delete(order_id):
    order = UniformOrder.query.get_or_404(order_id)
    data = request.get_json(silent=True) or request.form
    typed = (data.get('confirm') or '').strip()
    if typed != (order.order_no or ''):
        return _json_error('พิมพ์เลขที่คำขอให้ตรงก่อนลบ')
    order_no = order.order_no
    UniformSizeHistory.query.filter_by(order_id=order.id).update(
        {UniformSizeHistory.order_id: None}, synchronize_session=False,
    )
    db.session.delete(order)
    db.session.commit()
    log_action('uniform.order.delete', 'UniformOrder', order_id, {'order_no': order_no})
    return jsonify({'success': True, 'message': f'ลบ {order_no} แล้ว'})


@uniform_bp.route('/admin/orders/<int:order_id>/status', methods=['POST'])
@login_required
@_admin_required
def admin_order_status(order_id):
    order = UniformOrder.query.get_or_404(order_id)
    data = request.get_json(silent=True) or request.form
    new_status = (data.get('status') or '').strip()
    if new_status not in ORDER_STATUSES:
        return _json_error('สถานะไม่ถูกต้อง')
    prev_status = _set_order_status(order, new_status, reason=data.get('reason'))
    note = data.get('admin_note')
    if note is not None:
        order.admin_note = (str(note).strip()[:400]) or None
    db.session.commit()
    log_action('uniform.order.status', 'UniformOrder', order.id, {'status': new_status, 'from': prev_status})
    if _wants_json() and not request.form:
        return jsonify({
            'success': True,
            'status': new_status,
            'label': STATUS_LABELS.get(new_status, new_status),
            'next': STATUS_NEXT.get(new_status),
        })
    flash('อัปเดตสถานะแล้ว', 'success')
    return redirect(url_for('uniform_bp.order_view', order_id=order.id))


@uniform_bp.route('/admin/orders/<int:order_id>/note', methods=['POST'])
@login_required
@_admin_required
def admin_order_note(order_id):
    """หมายเหตุส่งร้าน แก้จากหน้ารายงานแล้วไปกับไฟล์ Excel รอบนี้"""
    order = UniformOrder.query.get_or_404(order_id)
    data = request.get_json(silent=True) or request.form
    text = str(data.get('admin_note') or '').strip()[:400]
    order.admin_note = text or None
    db.session.commit()
    log_action('uniform.order.note', 'UniformOrder', order.id, {'len': len(text)})
    return jsonify({'success': True, 'admin_note': order.admin_note or ''})


@uniform_bp.route('/admin/import', methods=['GET', 'POST'])
@login_required
@_admin_required
def admin_import():
    result = None
    if request.method == 'POST':
        action = request.form.get('action') or 'excel'
        if action == 'seed':
            created = seed_catalog(force=True)
            result = {'ok': True, 'message': f"พร้อมแคตตาล็อก (สินค้าใหม่ {created['products']} รูปแบบ {created['packages']})"}
        elif action == 'upload_sizes':
            file = request.files.get('file')
            tmp = None
            if not file or not file.filename or not file.filename.lower().endswith('.xlsx'):
                result = {'ok': False, 'message': 'เลือกไฟล์ .xlsx ที่ดาวน์โหลดไปแก้แล้ว'}
            elif _file_too_big(file, MAX_XLSX_BYTES):
                result = {'ok': False, 'message': 'ไฟล์ Excel ใหญ่เกิน 8 MB'}
            else:
                fd, tmp = tempfile.mkstemp(prefix='uf_sizes_', suffix='.xlsx')
                os.close(fd)
                file.save(tmp)
                result = import_size_workbook(tmp)
            if tmp and os.path.isfile(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass
            if result and result.get('ok'):
                log_action('uniform.import.sizes', 'UniformSizeProfile', None, result)
        else:
            file = request.files.get('file')
            path = None
            tmp = None
            if file and file.filename and file.filename.lower().endswith('.xlsx'):
                if _file_too_big(file, MAX_XLSX_BYTES):
                    flash('ไฟล์ Excel ใหญ่เกิน 8 MB', 'danger')
                    return redirect(url_for('uniform_bp.admin_import'))
                # เก็บไว้นอก static/ เพื่อไม่ให้ไฟล์พนักงานถูกเสิร์ฟผ่าน URL ระหว่างนำเข้า
                fd, tmp = tempfile.mkstemp(prefix='uf_import_', suffix='.xlsx')
                os.close(fd)
                file.save(tmp)
                path = tmp
            else:
                path = default_excel_path()
            result = import_survey_excel(path)
            if tmp and os.path.isfile(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass
            if result.get('ok'):
                log_action('uniform.import', 'UniformSizeProfile', None, result)
    profile_count = UniformSizeProfile.query.count()
    rows = (
        UniformSizeProfile.query
        .order_by(UniformSizeProfile.employee_code, UniformSizeProfile.category, UniformSizeProfile.id)
        .all()
    )
    people = []
    by_code = {}
    for row in rows:
        code = (row.employee_code or '').strip()
        person = by_code.get(code)
        if person is None:
            person = {
                'code': row.employee_code or '',
                'name': row.employee_name or '',
                'department': row.department or '',
                'items': [],
            }
            by_code[code] = person
            people.append(person)
        elif row.employee_name and not person['name']:
            person['name'] = row.employee_name
        if row.department and not person['department']:
            person['department'] = row.department
        person['items'].append({
            'kind': 'shirt' if row.category == 'shirt' else 'pants',
            'style': 'เสื้อโปโล' if row.style == 'polo' else (row.style or ''),
            'size': row.size_label or '',
            'qty': row.qty or 1,
        })

    def _size_key(label):
        text = re.sub(r'\s*จำนวน\s*\d+\s*ตัว', '', label or '').strip()
        return text or (label or '')

    def _top(category):
        def ranked(source=None):
            query = db.session.query(UniformSizeHistory.size_label).filter(
                UniformSizeHistory.category == category
            )
            if source:
                query = query.filter(UniformSizeHistory.source == source)
            counts = {}
            for (label,) in query.all():
                key = _size_key(label)
                counts[key] = counts.get(key, 0) + 1
            return sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:6]

        picked = ranked('order')
        if picked:
            return picked, 'คำขอ'
        return ranked(), 'สำรวจ'

    top_shirts, shirt_from = _top('shirt')
    top_pants, pants_from = _top('pants')
    history_recent = (
        UniformSizeHistory.query
        .filter_by(source='order')
        .order_by(UniformSizeHistory.created_at.desc(), UniformSizeHistory.id.desc())
        .limit(8)
        .all()
    )
    return render_template(
        'uniform_admin_import.html',
        result=result,
        profile_count=profile_count,
        people=people,
        people_count=len(people),
        default_path=os.path.basename(default_excel_path() or '') or None,
        roster_count=User.query.filter(User.employee_id.isnot(None), User.employee_id != '').count(),
        history_total=UniformSizeHistory.query.count(),
        history_survey=UniformSizeHistory.query.filter_by(source='survey').count(),
        history_order=UniformSizeHistory.query.filter_by(source='order').count(),
        top_shirts=top_shirts,
        top_pants=top_pants,
        shirt_from=shirt_from,
        pants_from=pants_from,
        history_recent=history_recent,
    )


def admin_round_context():
    """รอบที่คิวหลังบ้านกำลังเปิดดู ค่าเริ่มต้นคือรอบที่เปิดอยู่"""
    campaigns = load_campaigns()
    counts = dict(
        db.session.query(UniformOrder.campaign_id, func.count(UniformOrder.id))
        .group_by(UniformOrder.campaign_id)
        .all()
    )
    loose = int(counts.get(None) or 0)
    raw = (request.args.get('campaign') or '').strip()
    show_loose = raw == 'none'
    chosen = None
    if not show_loose and raw.isdigit():
        wanted = int(raw)
        chosen = next((c for c in campaigns if c.id == wanted), None)
    if chosen is None and not show_loose:
        active = get_active_campaign()
        chosen = next((c for c in campaigns if active and c.id == active.id), None)
        if chosen is None and campaigns:
            chosen = campaigns[0]
    rounds = []
    for camp in campaigns:
        code, label = campaign_status(camp)
        rounds.append({
            'id': camp.id,
            'title': camp.title,
            'year': camp.year,
            'period': campaign_period_text(camp),
            'status': code,
            'status_label': label,
            'orders': int(counts.get(camp.id) or 0),
            'current': bool(chosen and camp.id == chosen.id),
        })
    if loose:
        rounds.append({
            'id': 'none',
            'title': 'ไม่ได้ผูกกับรอบ',
            'year': '',
            'period': 'คำขอที่ไม่มีรอบ',
            'status': 'off',
            'status_label': 'ไม่มีรอบ',
            'orders': loose,
            'current': show_loose,
        })
    round_query = 'none' if show_loose else (chosen.id if chosen else None)
    return chosen, rounds, loose, show_loose, round_query


def orders_in_round(campaign, show_loose):
    query = UniformOrder.query
    if show_loose:
        return query.filter(UniformOrder.campaign_id.is_(None))
    if campaign is not None:
        return query.filter(UniformOrder.campaign_id == campaign.id)
    return query.filter(UniformOrder.id.is_(None))


def report_round_context():
    """รอบที่เลือกในรายงาน ถ้าไม่ระบุใช้รอบที่เปิดอยู่"""
    campaigns = load_campaigns()
    counts = dict(
        db.session.query(UniformOrder.campaign_id, func.count(UniformOrder.id))
        .filter(UniformOrder.status != 'cancelled')
        .group_by(UniformOrder.campaign_id)
        .all()
    )
    loose = (
        UniformOrder.query.filter(
            UniformOrder.campaign_id.is_(None),
            UniformOrder.status != 'cancelled',
        ).count()
    )
    wanted = request.args.get('campaign', type=int)
    chosen = next((c for c in campaigns if wanted and c.id == wanted), None)
    if chosen is None:
        active = get_active_campaign()
        chosen = next((c for c in campaigns if active and c.id == active.id), None)
    if chosen is None and campaigns:
        chosen = campaigns[0]
    rounds = []
    for camp in campaigns:
        code, label = campaign_status(camp)
        rounds.append({
            'id': camp.id,
            'title': camp.title,
            'year': camp.year,
            'period': campaign_period_text(camp),
            'status': code,
            'status_label': label,
            'orders': int(counts.get(camp.id) or 0),
            'current': bool(chosen and camp.id == chosen.id),
        })
    return chosen, rounds, loose


@uniform_bp.route('/admin/reports')
@login_required
@_admin_required
def admin_reports():
    campaign, rounds, loose = report_round_context()
    report = assemble_uniform_report(campaign)
    return render_template(
        'uniform_admin_reports.html',
        campaign=campaign,
        rounds=rounds,
        loose_orders=loose,
        report=report,
        status_labels=STATUS_LABELS,
    )


@uniform_bp.route('/admin/reports/dashboard')
@login_required
@_admin_required
def admin_report_viz():
    campaign, rounds, loose = report_round_context()
    report = assemble_uniform_report(campaign)
    return render_template(
        'uniform_admin_viz.html',
        campaign=campaign,
        rounds=rounds,
        loose_orders=loose,
        payload=viz_payload(report),
    )


@uniform_bp.route('/admin/reports/export')
@login_required
@_admin_required
def admin_export():
    campaign, _rounds, _loose = report_round_context()
    bio, data = workbook_bytes(campaign)
    title = re.sub(r'[\\/:*?"<>|]+', ' ', (data.get('campaign_title') or 'uniform')).strip()
    filename = f"สรุปผลการสำรวจ {title}.xlsx"
    return send_file(
        bio,
        as_attachment=True,
        download_name=filename,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )


@uniform_bp.route('/admin/campaigns', methods=['GET', 'POST'])
@login_required
@_admin_required
def admin_campaigns():
    campaigns = load_campaigns()
    order_counts = dict(
        db.session.query(UniformOrder.campaign_id, func.count(UniformOrder.id))
        .group_by(UniformOrder.campaign_id)
        .all()
    )
    cart_counts = dict(
        db.session.query(UniformCartItem.campaign_id, func.count(UniformCartItem.id))
        .group_by(UniformCartItem.campaign_id)
        .all()
    )
    live = get_flagged_campaign()
    edit_id = request.args.get('id', type=int)
    creating = request.args.get('new') == '1'
    campaign = None
    if not creating and edit_id:
        campaign = UniformCampaign.query.get(edit_id)
    if not creating and not campaign:
        campaign = live or (campaigns[0] if campaigns else None)

    if request.method == 'POST':
        action = (request.form.get('action') or 'save').strip()
        raw_id = (request.form.get('campaign_id') or '').strip()
        try:
            cid = int(raw_id) if raw_id else 0
        except ValueError:
            cid = 0
        if action == 'save':
            target = UniformCampaign.query.get(cid) if cid else None
            is_new = target is None
            if is_new:
                target = UniformCampaign(
                    title='เครื่องแบบพนักงาน',
                    year=datetime.now().year,
                    shirt_quota=6,
                    pants_quota=5,
                    hemming_fee=30,
                    is_active=False,
                )
                db.session.add(target)
            err = _apply_campaign_form(target)
            if err:
                if _wants_json():
                    return _json_error(err)
                flash(err, 'danger')
                return redirect(url_for('uniform_bp.admin_campaigns', id=cid or None, new='1' if is_new and not cid else None))
            db.session.flush()
            if target.is_active:
                _deactivate_other_campaigns(target.id)
            db.session.commit()
            if is_new:
                ensure_campaign_packages(target)
            log_action(
                'uniform.campaign.create' if is_new else 'uniform.campaign.update',
                'UniformCampaign', target.id, {'title': target.title},
            )
            msg = 'สร้างรอบแล้ว' if is_new else 'บันทึกรอบแล้ว'
            if _wants_json():
                orders = UniformOrder.query.filter_by(campaign_id=target.id).count()
                carts = UniformCartItem.query.filter_by(campaign_id=target.id).count()
                return jsonify({
                    'success': True,
                    'message': msg,
                    'campaign': campaign_to_dict(target, orders, carts),
                })
            flash(msg, 'success')
            return redirect(url_for('uniform_bp.admin_campaigns', id=target.id))
        return redirect(url_for('uniform_bp.admin_campaigns'))

    rows = []
    seen = set()
    for c in campaigns:
        rows.append(campaign_to_dict(c, order_counts.get(c.id, 0), cart_counts.get(c.id, 0)))
        seen.add(c.id)
    if campaign and campaign.id not in seen:
        rows.insert(0, campaign_to_dict(
            campaign, order_counts.get(campaign.id, 0), cart_counts.get(campaign.id, 0),
        ))
    if request.method == 'GET' and request.args.get('format') == 'json':
        return jsonify({
            'success': True,
            'campaigns': rows,
            'live_id': live.id if live else None,
            'selected_id': campaign.id if campaign and not creating else None,
        })
    pkg_groups = None
    if campaign and not creating:
        ensure_campaign_packages(campaign)
        pkg_groups = _package_groups(campaign)
    return render_template(
        'uniform_admin_campaign.html',
        campaigns=rows,
        campaign=campaign,
        live=live,
        creating=creating or campaign is None,
        pkg_groups=pkg_groups,
    )


def _package_groups(campaign):
    groups = {'office': [], 'jump': [], 'vest': []}
    for pkg in packages_for_campaign(campaign, include_inactive=True):
        d = package_editor_dict(pkg)
        groups.get(d['track'], groups['office']).append(d)
    return groups


def _next_pkg_code(campaign_id, prefix):
    codes = {
        p.code for p in UniformPackage.query.filter_by(campaign_id=campaign_id).all()
        if (p.code or '').startswith(prefix)
    }
    n = 1
    while f'{prefix}{n}' in codes:
        n += 1
    return f'{prefix}{n}'


def _apply_pkg_payload(pkg, data):
    name = (data.get('name') or pkg.name or 'รูปแบบ').strip()[:80]
    pkg.name = name or pkg.name
    pkg.is_active = data.get('is_active', pkg.is_active)
    if isinstance(pkg.is_active, str):
        pkg.is_active = pkg.is_active in ('1', 'true', 'on', 'yes')
    elif isinstance(pkg.is_active, (int, float)):
        pkg.is_active = bool(int(pkg.is_active))
    current = package_qtys(pkg)

    def pick(key):
        if key not in data or data.get(key) is None:
            return current[key]
        return _parse_int(data.get(key), current[key], 0, 20)

    custom = bool(data.get('custom')) if 'custom' in data else current['custom']
    safari, polo, slack = pick('safari'), pick('polo'), pick('slack')
    jump, vest = pick('jump'), pick('vest')
    if 'sort_order' in data:
        pkg.sort_order = _parse_int(data.get('sort_order'), pkg.sort_order or 0, 0, 999)
    code = (pkg.code or '').lower()
    if code.startswith('v'):
        jump = 0
    elif code.startswith('j'):
        vest = 0
    elif (pkg.eligible_group or '') == 'office_jl5' or code.startswith('s'):
        jump = vest = 0
    rebuild_package_items(
        pkg, safari=safari, polo=polo, slack=slack,
        jump=jump, vest=vest, custom=custom,
    )


@uniform_bp.route('/admin/campaigns/<int:campaign_id>/packages')
@login_required
@_admin_required
def admin_campaign_packages(campaign_id):
    campaign = UniformCampaign.query.get_or_404(campaign_id)
    ensure_campaign_packages(campaign)
    groups = _package_groups(campaign)
    return jsonify({'success': True, 'campaign_id': campaign.id, 'groups': groups})


@uniform_bp.route('/admin/campaigns/<int:campaign_id>/packages', methods=['POST'])
@login_required
@_admin_required
def admin_campaign_package_create(campaign_id):
    campaign = UniformCampaign.query.get_or_404(campaign_id)
    data = request.get_json(silent=True) or {}
    track = (data.get('track') or 'office').strip()
    if track == 'jump':
        group, prefix, name = 'factory_jl1_4', 'j', 'เอวจั๊ม รูปแบบ'
        jump, vest, safari = 4, 0, 0
    elif track == 'vest':
        group, prefix, name = 'factory_jl1_4', 'v', 'เวสปอยท์ รูปแบบ'
        jump, vest, safari = 0, 4, 0
    else:
        group, prefix, name = 'office_jl5', 's', 'รูปแบบ'
        jump, vest, safari = 0, 0, 4
    code = _next_pkg_code(campaign.id, prefix)
    n = code[len(prefix):]
    pkg = UniformPackage(
        campaign_id=campaign.id,
        eligible_group=group,
        code=code,
        name=f'{name} {n}',
        sort_order=UniformPackage.query.filter_by(campaign_id=campaign.id).count(),
        is_active=True,
    )
    db.session.add(pkg)
    db.session.flush()
    custom = bool(data.get('custom'))
    rebuild_package_items(
        pkg,
        safari=0 if custom else safari,
        polo=0 if custom else 2,
        slack=0 if custom else 1,
        jump=0 if custom else jump,
        vest=0 if custom else vest,
        custom=custom,
    )
    db.session.commit()
    log_action('uniform.package.create', 'UniformPackage', pkg.id, {'code': pkg.code, 'campaign_id': campaign.id})
    return jsonify({'success': True, 'message': 'เพิ่มรูปแบบแล้ว', 'package': package_editor_dict(pkg), 'groups': _package_groups(campaign)})


@uniform_bp.route('/admin/campaigns/<int:campaign_id>/packages/<int:pkg_id>', methods=['POST'])
@login_required
@_admin_required
def admin_campaign_package_save(campaign_id, pkg_id):
    campaign = UniformCampaign.query.get_or_404(campaign_id)
    pkg = UniformPackage.query.get_or_404(pkg_id)
    if pkg.campaign_id not in (campaign.id, None):
        abort(404)
    pkg.campaign_id = campaign.id
    data = request.get_json(silent=True) or {}
    _apply_pkg_payload(pkg, data)
    db.session.commit()
    log_action('uniform.package.update', 'UniformPackage', pkg.id, {'name': pkg.name})
    return jsonify({'success': True, 'message': 'บันทึกรูปแบบแล้ว', 'package': package_editor_dict(pkg), 'groups': _package_groups(campaign)})


@uniform_bp.route('/admin/campaigns/<int:campaign_id>/packages/<int:pkg_id>/toggle', methods=['POST'])
@login_required
@_admin_required
def admin_campaign_package_toggle(campaign_id, pkg_id):
    campaign = UniformCampaign.query.get_or_404(campaign_id)
    pkg = UniformPackage.query.get_or_404(pkg_id)
    if pkg.campaign_id not in (campaign.id, None):
        abort(404)
    pkg.campaign_id = campaign.id
    pkg.is_active = not bool(pkg.is_active)
    db.session.commit()
    return jsonify({
        'success': True,
        'is_active': bool(pkg.is_active),
        'message': 'แสดงในหน้าร้าน' if pkg.is_active else 'ซ่อนจากหน้าร้านแล้ว',
        'package': package_editor_dict(pkg),
        'groups': _package_groups(campaign),
    })


@uniform_bp.route('/admin/campaigns/<int:campaign_id>/packages/<int:pkg_id>/delete', methods=['POST'])
@login_required
@_admin_required
def admin_campaign_package_delete(campaign_id, pkg_id):
    campaign = UniformCampaign.query.get_or_404(campaign_id)
    pkg = UniformPackage.query.get_or_404(pkg_id)
    if pkg.campaign_id not in (campaign.id, None):
        abort(404)
    used = UniformOrder.query.filter_by(package_id=pkg.id).count()
    if used:
        pkg.is_active = False
        db.session.commit()
        return jsonify({
            'success': True,
            'message': 'มีคำขอใช้รูปแบบนี้แล้ว จึงซ่อนจากหน้าร้านแทนการลบ',
            'groups': _package_groups(campaign),
        })
    name = pkg.name
    pkg.items.clear()
    db.session.delete(pkg)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        pkg = UniformPackage.query.get(pkg_id)
        if pkg:
            pkg.is_active = False
            db.session.commit()
        return jsonify({
            'success': True,
            'message': 'ลบไม่ได้เพราะยังถูกอ้างอิง — ซ่อนจากหน้าร้านแล้ว',
            'groups': _package_groups(campaign),
        })
    log_action('uniform.package.delete', 'UniformPackage', pkg_id, {'name': name})
    return jsonify({'success': True, 'message': 'ลบรูปแบบแล้ว', 'groups': _package_groups(campaign)})


@uniform_bp.route('/admin/campaigns/<int:campaign_id>/packages/seed', methods=['POST'])
@login_required
@_admin_required
def admin_campaign_packages_seed(campaign_id):
    campaign = UniformCampaign.query.get_or_404(campaign_id)
    if UniformPackage.query.filter_by(campaign_id=campaign.id).count():
        return _json_error('รอบนี้มีรูปแบบอยู่แล้ว — แก้จากตารางได้เลย')
    n = ensure_campaign_packages(campaign)
    return jsonify({'success': True, 'message': f'ใส่รูปแบบตั้งต้น {n} รายการ', 'groups': _package_groups(campaign)})


@uniform_bp.route('/admin/campaigns/<int:campaign_id>')
@login_required
@_admin_required
def admin_campaign_get(campaign_id):
    campaign = UniformCampaign.query.get_or_404(campaign_id)
    orders = UniformOrder.query.filter_by(campaign_id=campaign.id).count()
    carts = UniformCartItem.query.filter_by(campaign_id=campaign.id).count()
    payload = campaign_to_dict(campaign, orders, carts)
    if _wants_json() or request.args.get('format') == 'json':
        return jsonify({'success': True, 'campaign': payload})
    return redirect(url_for('uniform_bp.admin_campaigns', id=campaign.id))


@uniform_bp.route('/admin/campaigns/<int:campaign_id>/delete', methods=['POST'])
@login_required
@_admin_required
def admin_campaign_delete(campaign_id):
    campaign = UniformCampaign.query.get_or_404(campaign_id)
    orders = UniformOrder.query.filter_by(campaign_id=campaign.id).count()
    if orders:
        msg = f'ลบไม่ได้ เพราะมีคำขอ {orders} รายการ — ปิดใช้งานรอบนี้แทน'
        if _wants_json():
            return _json_error(msg)
        flash(msg, 'danger')
        return redirect(url_for('uniform_bp.admin_campaigns', id=campaign.id))
    if UniformCampaign.query.count() <= 1:
        msg = 'ต้องมีอย่างน้อย 1 รอบในระบบ'
        if _wants_json():
            return _json_error(msg)
        flash(msg, 'danger')
        return redirect(url_for('uniform_bp.admin_campaigns', id=campaign.id))
    UniformCartItem.query.filter_by(campaign_id=campaign.id).delete(synchronize_session=False)
    for pkg in UniformPackage.query.filter_by(campaign_id=campaign.id).all():
        pkg.items.clear()
        db.session.delete(pkg)
    title = campaign.title
    db.session.delete(campaign)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        msg = 'ลบไม่ได้ เพราะยังถูกอ้างอิงอยู่'
        if _wants_json():
            return _json_error(msg)
        flash(msg, 'danger')
        return redirect(url_for('uniform_bp.admin_campaigns', id=campaign_id))
    log_action('uniform.campaign.delete', 'UniformCampaign', campaign_id, {'title': title})
    if _wants_json():
        return jsonify({'success': True, 'message': 'ลบรอบแล้ว'})
    flash('ลบรอบแล้ว', 'success')
    return redirect(url_for('uniform_bp.admin_campaigns'))


@uniform_bp.route('/admin/campaigns/<int:campaign_id>/activate', methods=['POST'])
@login_required
@_admin_required
def admin_campaign_activate(campaign_id):
    campaign = UniformCampaign.query.get_or_404(campaign_id)
    campaign.is_active = True
    _deactivate_other_campaigns(campaign.id)
    db.session.commit()
    log_action('uniform.campaign.activate', 'UniformCampaign', campaign.id, {'title': campaign.title})
    if _wants_json():
        return jsonify({'success': True, 'message': f'เปิดรอบ {campaign.title} แล้ว', 'is_active': True})
    flash(f'ตั้ง «{campaign.title}» เป็นรอบที่ร้านใช้ตอนนี้แล้ว', 'success')
    return redirect(url_for('uniform_bp.admin_campaigns', id=campaign.id))


@uniform_bp.route('/admin/campaigns/<int:campaign_id>/toggle', methods=['POST'])
@login_required
@_admin_required
def admin_campaign_toggle(campaign_id):
    campaign = UniformCampaign.query.get_or_404(campaign_id)
    data = request.get_json(silent=True) or request.form or {}
    if 'is_active' in data and data.get('is_active') is not None and data.get('is_active') != '':
        want = data.get('is_active')
        campaign.is_active = want in (True, 1, '1', 'true', 'on', 'yes')
    else:
        campaign.is_active = not bool(campaign.is_active)
    if campaign.is_active:
        _deactivate_other_campaigns(campaign.id)
    db.session.commit()
    log_action('uniform.campaign.toggle', 'UniformCampaign', campaign.id, {
        'title': campaign.title, 'is_active': campaign.is_active,
    })
    msg = f'เปิดรอบ «{campaign.title}» แล้ว' if campaign.is_active else f'ปิดรอบ «{campaign.title}» แล้ว'
    return jsonify({
        'success': True,
        'message': msg,
        'is_active': bool(campaign.is_active),
        'is_open': bool(campaign.is_open),
        'campaign': campaign_to_dict(campaign),
    })
