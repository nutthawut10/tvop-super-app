from flask import Blueprint, render_template, redirect, url_for, flash, request, jsonify, current_app, send_file, make_response
from flask_login import login_user, current_user, logout_user, login_required
from app import db, bcrypt, limiter, csrf
from app.models import User, OilPeriod, TransactionLog, QRCode, SpecialExemption, SystemSetting, AllowedDomain, get_setting, AuditLog, log_action, LoginActivity, AppFeedback, FeedbackRound, UniformOrgRule
from app.utils import get_current_active_period, check_user_quota, generate_qr_token, verify_qr_token
from datetime import datetime
import os
from urllib.parse import urlparse, urljoin
import qrcode
import io
import base64
import traceback
import openpyxl
import requests as http_requests
from openpyxl.styles import Font, Alignment

def _is_safe_redirect_url(target):
    """Allow same-host redirects (relative path or absolute URL)."""
    if not target:
        return False
    target = str(target).strip()
    if target.startswith('//'):
        return False
    ref_url = urlparse(request.host_url)
    if target.startswith('/'):
        test_url = urlparse(urljoin(request.host_url, target))
    else:
        test_url = urlparse(target)
    return test_url.scheme in ('http', 'https') and ref_url.netloc == test_url.netloc


def _relative_redirect_path(target):
    """Normalize a safe next URL to path + query (keeps /scan prefix)."""
    if not target or not _is_safe_redirect_url(target):
        return None
    target = str(target).strip()
    parsed = urlparse(target if '://' in target else urljoin(request.host_url, target))
    path = parsed.path or '/'
    if parsed.query:
        path = f'{path}?{parsed.query}'
    return path


def _store_login_next(target=None):
    """Keep the page the user wanted (e.g. /scan/lms/lesson/33) across SSO."""
    from flask import session as flask_session
    path = _relative_redirect_path(target if target is not None else request.args.get('next'))
    if path:
        flask_session['login_next'] = path
    return path


def _consume_login_next():
    """Return stored/requested next path after login, or None."""
    from flask import session as flask_session
    target = flask_session.pop('login_next', None) or request.args.get('next')
    return _relative_redirect_path(target)

# --- Google Translate Helper for Thai Names ---
def translate_name_to_thai(english_name):
    """Translate/transliterate an English name to Thai using Google Translate API."""
    if not english_name:
        return None
    # Skip if already contains Thai characters
    if any('\u0e00' <= c <= '\u0e7f' for c in english_name):
        return english_name
    try:
        url = 'https://translate.googleapis.com/translate_a/single'
        params = {
            'client': 'gtx',
            'sl': 'en',
            'tl': 'th',
            'dt': 't',
            'q': english_name
        }
        resp = http_requests.get(url, params=params, timeout=5)
        if resp.status_code == 200:
            result = resp.json()[0][0][0]
            return result
    except Exception as e:
        print(f'[TTS] Translation error for "{english_name}": {e}')
    return None

from flask_wtf.csrf import CSRFError
from app.i18n import attach_locale_cookie, flash_t, parse_lang, remember_locale, DEFAULT_LOCALE, t

# Blueprints
auth = Blueprint('auth', __name__)
main = Blueprint('main', __name__)
admin = Blueprint('admin', __name__)


@main.route('/lang/<lang_code>')
def set_language(lang_code):
    """Switch Super App UI language (Thai default, English optional)."""
    lang = parse_lang(lang_code) or DEFAULT_LOCALE
    remember_locale(lang, user=current_user if current_user.is_authenticated else None)
    nxt = request.args.get('next') or request.referrer
    path = _relative_redirect_path(nxt)
    if not path or '/lang/' in path:
        path = url_for('main.index') if current_user.is_authenticated else url_for('auth.login', fallback=1)
    resp = redirect(path)
    return attach_locale_cookie(resp, lang)

@main.errorhandler(CSRFError)
def handle_csrf_error(e):
    return jsonify({'success': False, 'message': 'Session expired or invalid CSRF token. Please reload the page.'}), 400


# --- Global System Status & Access Middleware ---
@main.before_app_request
def check_global_access():
    """Block non-admin users when an app is in maintenance mode."""
    # Allow static files, login/logout, and maintenance page
    if request.endpoint and request.endpoint in ('main.maintenance_page',
                                                   'main.set_language',
                                                   'auth.login', 'auth.logout',
                                                   'auth.login_sso', 'auth.authorized',
                                                   'auth.login_oneid', 'auth.authorized_oneid',
                                                   'static'):
        return None
    
    # Check oil app routes
    oil_routes = ('main.entry_point', 'main.user_dashboard', 'main.scan_qr',
                  'main.claim_oil', 'admin.oil_dashboard', 'admin.manage_users',
                  'admin.manage_periods', 'admin.manage_exemptions')
    if request.endpoint and request.endpoint in oil_routes:
        oil_status = get_setting('oil_status', 'normal')
        if oil_status == 'maintenance':
            if current_user.is_authenticated and current_user.has_admin_access:
                return None
            return redirect(url_for('main.maintenance_page', app='oil'))
    
    # Check oil_sales app routes
    if request.endpoint and request.endpoint.startswith('oil_sales_bp.'):
        # Staff scanner routes always bypass maintenance (public links for external staff)
        staff_scan_routes = ('oil_sales_bp.staff_scan_page', 
                             'oil_sales_bp.staff_scan_lookup', 
                             'oil_sales_bp.staff_scan_confirm')
        if request.endpoint in staff_scan_routes:
            return None
        oil_sales_status = get_setting('oil_sales_status', 'normal')
        if oil_sales_status == 'maintenance':
            if current_user.is_authenticated and current_user.has_admin_access:
                return None
            return redirect(url_for('main.maintenance_page', app='oil_sales'))
    
    # Check kaizen app routes
    if request.endpoint and request.endpoint.startswith('kaizen_bp.'):
        kaizen_status = get_setting('kaizen_status', 'normal')
        if kaizen_status == 'maintenance':
            if current_user.is_authenticated and current_user.has_kaizen_access:
                return None
            return redirect(url_for('main.maintenance_page', app='kaizen'))

    if request.endpoint and request.endpoint.startswith('uniform_bp.'):
        uniform_status = get_setting('uniform_status', 'normal')
        if uniform_status == 'maintenance':
            if current_user.is_authenticated and current_user.has_uniform_access:
                return None
            wants_json = (
                request.is_json
                or request.headers.get('X-Requested-With') == 'XMLHttpRequest'
                or '/api/' in (request.path or '')
            )
            if wants_json:
                msg = get_setting('uniform_maintenance_message', '') or 'ระบบชุดยูนิฟอร์มปิดปรับปรุงชั่วคราว'
                return jsonify({'success': False, 'message': msg}), 503
            return redirect(url_for('main.maintenance_page', app='uniform'))

    if request.endpoint and request.endpoint.startswith('skill_bp.'):
        skill_status = get_setting('skill_status', 'normal')
        if skill_status == 'maintenance':
            if current_user.is_authenticated and current_user.has_skill_access:
                return None
            wants_json = (
                request.is_json
                or request.headers.get('X-Requested-With') == 'XMLHttpRequest'
                or '/api/' in (request.path or '')
            )
            if wants_json:
                msg = get_setting('skill_maintenance_message', '') or 'ระบบ Skill Matrix ปิดปรับปรุงชั่วคราว'
                return jsonify({'success': False, 'message': msg}), 503
            return redirect(url_for('main.maintenance_page', app='skill'))

    if request.endpoint and request.endpoint.startswith('recruit_bp.'):
        if request.endpoint in ('recruit_bp.careers_public', 'recruit_bp.apply_public', 'recruit_bp.apply_parse_resume'):
            return None
        recruit_status = get_setting('recruit_status', 'normal')
        if recruit_status == 'maintenance':
            if current_user.is_authenticated and current_user.has_recruit_access:
                return None
            return redirect(url_for('main.maintenance_page', app='recruit'))
    
    # --- Login Range Check (Session-wide Enforcement) ---
    if current_user.is_authenticated:
        allowed, msg = is_login_allowed(current_user)
        if not allowed:
            logout_user()
            flash(msg, 'warning')
            return redirect(url_for('auth.login', fallback=1))
        
        # --- SSO Session Identity Verification ---
        # Detect mismatch between SSO identity stored at login time and current user
        from flask import session as flask_session
        sso_emp = flask_session.get('sso_employee_id')
        if sso_emp and current_user.employee_id != sso_emp:
            print(f"[SSO-GUARD] ⚠️ SESSION MISMATCH! session.sso_employee_id={sso_emp} "
                  f"but current_user.employee_id={current_user.employee_id}. Forcing re-login.")
            log_action('sso.guard.session_mismatch', 'User', current_user.id, {
                'session_employee_id': sso_emp,
                'current_employee_id': current_user.employee_id,
                'action': 'forced_relogin'
            })
            logout_user()
            flash('ตรวจพบข้อมูลผู้ใช้ไม่ตรงกัน กรุณาเข้าสู่ระบบใหม่', 'warning')
            return redirect(url_for('auth.login', fallback=1))
        
        # --- Auto-Sync AD fields (background, rate-limited) ---
        try:
            _maybe_sync_ad(current_user)
        except Exception:
            pass  # Never block user access due to sync errors
            
    return None

@main.context_processor
def inject_system_status():
    """Inject per-app statuses into all templates."""
    from app.kaizen_branding import get_kaizen_branding
    from app.portal_branding import get_all_portal_branding, get_portal_branding_list
    kaizen_branding = get_kaizen_branding()
    portal_brands = get_all_portal_branding()
    if 'uniform' not in portal_brands:
        try:
            from app.portal_branding import get_portal_app_branding
            portal_brands['uniform'] = get_portal_app_branding('uniform')
        except Exception:
            portal_brands['uniform'] = {
                'name': 'ชุดยูนิฟอร์ม',
                'portal_desc': 'เลือกดูเสื้อ กางเกง และชุดฟอร์มพนักงาน',
                'icon': 'fas fa-shirt',
                'color': '#c4a35a',
                'logo_url': '',
            }
    return {
        'oil_status': get_setting('oil_status', 'normal'),
        'car_status': get_setting('car_status', 'normal'),
        'lms_status': get_setting('lms_status', 'normal'),
        'oil_sales_status': get_setting('oil_sales_status', 'normal'),
        'kaizen_status': get_setting('kaizen_status', 'normal'),
        'uniform_status': get_setting('uniform_status', 'normal'),
        'skill_status': get_setting('skill_status', 'normal'),
        'recruit_status': get_setting('recruit_status', 'normal'),
        'oil_maintenance_message': get_setting('oil_maintenance_message', ''),
        'car_maintenance_message': get_setting('car_maintenance_message', ''),
        'lms_maintenance_message': get_setting('lms_maintenance_message', ''),
        'oil_sales_maintenance_message': get_setting('oil_sales_maintenance_message', ''),
        'kaizen_maintenance_message': get_setting('kaizen_maintenance_message', ''),
        'uniform_maintenance_message': get_setting('uniform_maintenance_message', ''),
        'skill_maintenance_message': get_setting('skill_maintenance_message', ''),
        'recruit_maintenance_message': get_setting('recruit_maintenance_message', ''),
        'kaizen_branding': kaizen_branding,
        'kz_app_name': kaizen_branding['app_name'],
        'kz_app_tagline': kaizen_branding['tagline'],
        'kz_app_logo_url': kaizen_branding['logo_url'],
        'portal_brands': portal_brands,
        'portal_brand_apps': get_portal_branding_list(),
    }

@admin.context_processor
def inject_admin_system_status():
    return inject_system_status()

def is_login_allowed(user):
    """Checks if a user is allowed to login based on employee ID ranges and bypass list."""
    if not user:
        return True, ""
        
    # 1. Superadmin always bypassed
    if user.is_superadmin:
        return True, ""

    access_range_enabled = get_setting('access_range_enabled', 'false') == 'true'
    if not access_range_enabled:
        return True, ""

    # 2. Check bypass list
    bypass_ids_str = get_setting('access_bypass_ids', '')
    bypass_ids = [s.strip() for s in bypass_ids_str.split(',') if s.strip()]
    if user.employee_id in bypass_ids:
        return True, ""

    # 3. Check range
    range_start = get_setting('access_range_start', '').strip()
    range_end = get_setting('access_range_end', '').strip()

    if range_start and range_end:
        try:
            # Try to compare as numbers if both are numeric
            if user.employee_id.isdigit() and range_start.isdigit() and range_end.isdigit():
                emp_num = int(user.employee_id)
                start_num = int(range_start)
                end_num = int(range_end)
                if start_num <= emp_num <= end_num:
                    return True, ""
            else:
                # String comparison as fallback (e.g. if IDs have letters)
                if range_start <= user.employee_id <= range_end:
                    return True, ""
        except Exception:
            pass
    elif not range_start and not range_end:
        # If range is enabled but both start and end are empty, allow all
        return True, ""

    return False, "สิทธิ์การเข้าถึงระบบถูกจำกัด ขออภัย รหัสพนักงานของคุณไม่ได้อยู่ในกลุ่มที่ได้รับอนุญาตให้เข้าใช้งานในขณะนี้"

# --- Tide Monitoring ---
# Canonical station registry — single source of truth for routes that need
# server-side lat/lon (e.g. marine proxy) and validation (e.g. admin settings).
# The full harmonic constants still live in app/static/js/tide-engine.js since
# prediction runs client-side; only the metadata needed by the backend is here.
TIDE_STATIONS = {
    'samut_prakan': {'name': 'พระสมุทรเจดีย์ (ปากคลองบางปลากด)', 'short': 'พระสมุทรเจดีย์',
                     'region': 'อ่าวไทย', 'lat': 13.6003, 'lon': 100.5868},
    'bangkok':      {'name': 'ปากน้ำ กรุงเทพฯ',                  'short': 'กรุงเทพฯ',
                     'region': 'อ่าวไทย', 'lat': 13.55,   'lon': 100.57},
    'ko_sichang':   {'name': 'เกาะสีชัง',                         'short': 'เกาะสีชัง',
                     'region': 'อ่าวไทย', 'lat': 13.15,   'lon': 100.82},
    'pattaya':      {'name': 'พัทยา',                              'short': 'พัทยา',
                     'region': 'อ่าวไทย', 'lat': 12.93,   'lon': 100.88},
    'rayong':       {'name': 'ระยอง',                              'short': 'ระยอง',
                     'region': 'อ่าวไทย', 'lat': 12.70,   'lon': 101.30},
    'ko_samui':     {'name': 'เกาะสมุย',                           'short': 'เกาะสมุย',
                     'region': 'อ่าวไทย', 'lat': 9.52,    'lon': 100.06},
    'songkhla':     {'name': 'สงขลา',                              'short': 'สงขลา',
                     'region': 'อ่าวไทย', 'lat': 7.20,    'lon': 100.59},
    'narathiwat':   {'name': 'นราธิวาส',                           'short': 'นราธิวาส',
                     'region': 'อ่าวไทย', 'lat': 6.43,    'lon': 101.82},
    'phuket':       {'name': 'ภูเก็ต',                             'short': 'ภูเก็ต',
                     'region': 'ทะเลอันดามัน', 'lat': 7.88, 'lon': 98.40},
    'ranong':       {'name': 'ระนอง',                              'short': 'ระนอง',
                     'region': 'ทะเลอันดามัน', 'lat': 9.97, 'lon': 98.67},
    'krabi':        {'name': 'กระบี่',                             'short': 'กระบี่',
                     'region': 'ทะเลอันดามัน', 'lat': 8.08, 'lon': 98.91},
    'trang':        {'name': 'ตรัง',                               'short': 'ตรัง',
                     'region': 'ทะเลอันดามัน', 'lat': 7.56, 'lon': 99.62},
    'satun':        {'name': 'สตูล',                               'short': 'สตูล',
                     'region': 'ทะเลอันดามัน', 'lat': 6.63, 'lon': 99.69},
}

# Marine API response cache — TTL keyed by station_key. Open-Meteo updates
# hourly so 15-minute caching is more than safe and cuts upstream load by ~30x
# on the happy path. Survives in-process; lost on restart (acceptable).
_MARINE_CACHE = {}
_MARINE_CACHE_TTL_SECONDS = 15 * 60


def _marine_cache_get(key):
    import time
    entry = _MARINE_CACHE.get(key)
    if not entry:
        return None
    if time.time() - entry['ts'] > _MARINE_CACHE_TTL_SECONDS:
        return None
    return entry['data']


def _marine_cache_set(key, data):
    import time
    _MARINE_CACHE[key] = {'ts': time.time(), 'data': data}


def _resolve_tide_station():
    """รับเฉพาะสถานีที่รู้จัก กันการใช้ endpoint เป็น proxy ไปพิกัดอื่น"""
    station_key = request.args.get('station', '').strip()
    station = TIDE_STATIONS.get(station_key)
    if station:
        return station_key, station, None
    try:
        lat = float(request.args.get('lat', ''))
        lon = float(request.args.get('lon', ''))
    except (TypeError, ValueError):
        return None, None, (jsonify({'success': False, 'error': 'unknown station', 'data': None}), 400)
    best_key, best_dist = None, 1e9
    for key, item in TIDE_STATIONS.items():
        dist = (item['lat'] - lat) ** 2 + (item['lon'] - lon) ** 2
        if dist < best_dist:
            best_key, best_dist = key, dist
    if best_key is None or best_dist > 0.25 ** 2:
        return None, None, (jsonify({'success': False, 'error': 'coordinates out of range', 'data': None}), 400)
    return best_key, TIDE_STATIONS[best_key], None


def _bangkok_now():
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo('Asia/Bangkok')).replace(tzinfo=None)
    except Exception:
        return datetime.now()


_WMO_WEATHER = {
    0: ('ท้องฟ้าแจ่มใส', 'clear'),
    1: ('แจ่มใสเป็นส่วนมาก', 'clear'),
    2: ('มีเมฆบางส่วน', 'partly'),
    3: ('เมฆมาก', 'cloud'),
    45: ('หมอก', 'fog'),
    48: ('หมอกจัด', 'fog'),
    51: ('ฝนปรอยเล็กน้อย', 'drizzle'),
    53: ('ฝนปรอย', 'drizzle'),
    55: ('ฝนปรอยหนัก', 'drizzle'),
    61: ('ฝนเล็กน้อย', 'rain'),
    63: ('ฝนปานกลาง', 'rain'),
    65: ('ฝนหนัก', 'rain'),
    66: ('ฝนเยือกแข็ง', 'rain'),
    67: ('ฝนเยือกแข็งหนัก', 'rain'),
    71: ('หิมะเล็กน้อย', 'snow'),
    73: ('หิมะ', 'snow'),
    75: ('หิมะหนัก', 'snow'),
    80: ('ฝนซู่เล็กน้อย', 'shower'),
    81: ('ฝนซู่', 'shower'),
    82: ('ฝนซู่หนัก', 'shower'),
    95: ('พายุฝนฟ้าคะนอง', 'thunder'),
    96: ('พายุฝนลูกเห็บ', 'thunder'),
    99: ('พายุฝนฟ้าคะนองหนัก', 'thunder'),
}


def _weather_text(code):
    try:
        code = int(code)
    except (TypeError, ValueError):
        return 'ไม่มีข้อมูล', 'cloud'
    return _WMO_WEATHER.get(code, ('สภาพอากาศแปรปรวน', 'cloud'))


def _uv_level(uv):
    if uv is None:
        return '—'
    if uv < 3:
        return 'ต่ำ'
    if uv < 6:
        return 'ปานกลาง'
    if uv < 8:
        return 'สูง'
    if uv < 11:
        return 'สูงมาก'
    return 'อันตราย'


def _compass_th(deg):
    if deg is None:
        return '—'
    names = ['เหนือ', 'ตะวันออกเฉียงเหนือ', 'ตะวันออก', 'ตะวันออกเฉียงใต้',
             'ใต้', 'ตะวันตกเฉียงใต้', 'ตะวันตก', 'ตะวันตกเฉียงเหนือ']
    idx = int((float(deg) + 22.5) // 45) % 8
    return names[idx]


def _num(value, digits=1):
    if value is None:
        return None
    try:
        return round(float(value), digits)
    except (TypeError, ValueError):
        return None


def _at(values, pos, digits=1):
    if not values or pos < 0 or pos >= len(values):
        return None
    return _num(values[pos], digits)


def _rain_windows(hours):
    """ช่วงฝนต่อเนื่องที่ควรเตรียมตัว จาก 36 ชั่วโมงแรก"""

    def wet(item):
        return item['mm'] >= 1 or ((item.get('pop') or 0) >= 55 and item['mm'] >= 0.3)

    found = []
    start = None
    for i, item in enumerate(list(hours) + [None]):
        if item and wet(item):
            if start is None:
                start = i
            continue
        if start is None:
            continue
        chunk = hours[start:i]
        total = round(sum(x['mm'] for x in chunk), 1)
        max_pop = max((x.get('pop') or 0) for x in chunk)
        if total >= 2 or max_pop >= 70:
            found.append({
                'start': chunk[0]['time'],
                'end': chunk[-1]['time'],
                'date': chunk[0]['date'],
                'end_date': chunk[-1]['date'],
                'mm': total,
                'pop': max_pop,
                'hours': len(chunk),
            })
        start = None
    found.sort(key=lambda item: item['mm'], reverse=True)
    top = found[:3]
    top.sort(key=lambda item: (item['date'], item['start']))
    return top


def _hour_rain(precip, rain_vals, pops, pos, stamp):
    mm = _at(precip, pos)
    if mm is None:
        mm = _at(rain_vals, pos)
    pop = _at(pops, pos, 0)
    return {
        'time': stamp[11:16],
        'date': stamp[:10],
        'mm': 0 if mm is None else mm,
        'pop': None if pop is None else int(pop),
    }


def _build_rain_outlook(hourly, daily, times, idx, daily_out):
    """คาดการณ์ปริมาณน้ำฝนรวม (precipitation) 48 ชั่วโมง 7 วัน และย้อนหลัง 7 วัน"""
    precip = hourly.get('precipitation') or []
    rain_vals = hourly.get('rain') or []
    pops = hourly.get('precipitation_probability') or []
    today = times[idx][:10] if times and 0 <= idx < len(times) else ''
    hours = []
    for offset in range(48):
        pos = idx + offset
        if pos >= len(times):
            break
        hours.append(_hour_rain(precip, rain_vals, pops, pos, times[pos]))
    by_date = {}
    for pos, stamp in enumerate(times):
        by_date.setdefault(stamp[:10], []).append(_hour_rain(precip, rain_vals, pops, pos, stamp))

    def total(rows):
        return round(sum(item['mm'] for item in rows), 1)

    next24 = hours[:24]
    sum6 = total(hours[:6])
    sum24 = total(next24)
    sum48 = total(hours)
    peak = max(hours, key=lambda item: (item['mm'], item['pop'] or 0)) if hours else None

    days = [{
        'date': day['date'],
        'mm': day.get('rain') or 0,
        'pop': day.get('pop') or 0,
    } for day in daily_out[:7]]
    precip_daily = daily.get('precipitation_sum') or []
    rain_daily = daily.get('rain_sum') or []
    pop_daily = daily.get('precipitation_probability_max') or []
    dtimes = daily.get('time') or []
    calendar = []
    for i, date in enumerate(dtimes):
        mm = _at(precip_daily, i)
        if mm is None:
            mm = _at(rain_daily, i)
        pop = _at(pop_daily, i, 0)
        calendar.append({
            'date': date,
            'mm': mm or 0,
            'pop': None if pop is None else int(pop),
            'past': bool(today and date < today),
            'hours': by_date.get(date, []),
        })
    history = [item for item in calendar if item['past']]
    hist_sum = round(sum(item['mm'] for item in history), 1)
    hist_peak = max(history, key=lambda item: item['mm']) if history else None
    heaviest = max(days, key=lambda item: item['mm']) if days else None
    max_hour = peak['mm'] if peak else 0
    max_day = heaviest['mm'] if heaviest else 0
    likely = any((item['pop'] or 0) >= 70 and item['mm'] >= 1 for item in next24)

    if max_hour >= 20 or sum24 >= 70 or max_day >= 90:
        level, title = 'severe', 'แบบจำลองชี้ฝนหนักมาก'
        advice = 'เตรียมระบายน้ำ ตรวจจุดลุ่ม และเลื่อนงานกลางแจ้งในช่วงที่ปริมาณสูงสุด'
    elif max_hour >= 8 or sum24 >= 35 or max_day >= 50:
        level, title = 'heavy', 'คาดฝนตกหนักในพื้นที่'
        advice = 'เตรียมกันน้ำไว้ก่อนถึงชั่วโมงพีค และเลี่ยงที่น้ำขัง'
    elif max_hour >= 2.5 or sum24 >= 10 or max_day >= 20 or likely:
        level, title = 'watch', 'มีโอกาสฝนเป็นช่วง'
        advice = 'เฝ้าดูชั่วโมงที่โอกาสฝนสูง และเตรียมกันน้ำไว้ใกล้ตัว'
    else:
        level, title = 'calm', 'แนวโน้มฝนเบามาก'
        advice = 'ปริมาณคาดการณ์ยังน้อย ยังดูกราฟต่อได้หากเมฆก่อตัวช่วงบ่ายถึงเย็น'

    return {
        'level': level,
        'title': title,
        'advice': advice,
        'sum_6h': sum6,
        'sum_24h': sum24,
        'sum_48h': sum48,
        'peak': peak,
        'heaviest_day': heaviest,
        'history_sum': hist_sum,
        'history_peak': None if not hist_peak else {
            'date': hist_peak['date'], 'mm': hist_peak['mm'], 'pop': hist_peak['pop'],
        },
        'hours': hours,
        'days': days,
        'calendar': calendar,
        'windows': _rain_windows(hours[:36]),
    }


def _build_weather_payload(raw, station_key, station):
    """ย่อผล Open-Meteo ให้หน้าสถานีอากาศใช้ได้โดยไม่ส่งก้อนข้อมูลดิบทั้งก้อน"""
    now = _bangkok_now()
    current = raw.get('current') or {}
    hourly = raw.get('hourly') or {}
    daily = raw.get('daily') or {}
    times = hourly.get('time') or []
    hour_key = now.strftime('%Y-%m-%dT%H:00')
    today = now.strftime('%Y-%m-%d')
    idx = 0
    for i, stamp in enumerate(times):
        if stamp >= hour_key:
            idx = i
            break
    else:
        idx = max(len(times) - 1, 0)

    def h(field, offset=0, digits=1):
        values = hourly.get(field) or []
        pos = idx + offset
        if pos < 0 or pos >= len(values):
            return None
        return _num(values[pos], digits)

    rain_vals = hourly.get('rain') or []
    precip_vals = hourly.get('precipitation') or rain_vals
    rain_today = 0.0
    for stamp, amount in zip(times, precip_vals):
        if stamp.startswith(today) and stamp <= hour_key and amount:
            rain_today += float(amount)

    code = current.get('weather_code')
    if code is None:
        code = h('weather_code', 0, 0)
    label, kind = _weather_text(code)
    wind_dir = _num(current.get('wind_direction_10m'), 0)
    if wind_dir is None:
        wind_dir = h('wind_direction_10m', 0, 0)

    hourly_out = []
    for offset in range(0, 24):
        pos = idx + offset
        if pos >= len(times):
            break
        hcode = (hourly.get('weather_code') or [None])[pos] if pos < len(hourly.get('weather_code') or []) else None
        hlabel, hkind = _weather_text(hcode)
        hour_rain = _at(precip_vals, pos)
        if hour_rain is None:
            hour_rain = _at(rain_vals, pos)
        hourly_out.append({
            'time': times[pos][11:16],
            'temp': _num((hourly.get('temperature_2m') or [None])[pos] if pos < len(hourly.get('temperature_2m') or []) else None),
            'rain': hour_rain,
            'pop': _num((hourly.get('precipitation_probability') or [None])[pos] if pos < len(hourly.get('precipitation_probability') or []) else None, 0),
            'wind': _num((hourly.get('wind_speed_10m') or [None])[pos] if pos < len(hourly.get('wind_speed_10m') or []) else None),
            'humidity': _num((hourly.get('relative_humidity_2m') or [None])[pos] if pos < len(hourly.get('relative_humidity_2m') or []) else None, 0),
            'uv': _num((hourly.get('uv_index') or [None])[pos] if pos < len(hourly.get('uv_index') or []) else None),
            'label': hlabel,
            'kind': hkind,
        })

    rain_bars = []
    for offset in range(0, 12):
        pos = idx + offset
        if pos >= len(times):
            break
        bar_mm = _at(precip_vals, pos)
        if bar_mm is None:
            bar_mm = _at(rain_vals, pos)
        rain_bars.append({
            'time': times[pos][11:16],
            'mm': bar_mm or 0,
        })

    daily_out = []
    dtimes = daily.get('time') or []
    precip_daily = daily.get('precipitation_sum') or []
    rain_daily = daily.get('rain_sum') or []
    today_i = 0
    for i, day in enumerate(dtimes):
        if day >= today:
            today_i = i
            break
    for offset, day in enumerate(dtimes[today_i:today_i + 7]):
        i = today_i + offset
        codes = daily.get('weather_code') or []
        dcode = codes[i] if i < len(codes) else None
        dlabel, dkind = _weather_text(dcode)
        day_rain = _at(precip_daily, i)
        if day_rain is None:
            day_rain = _at(rain_daily, i)
        mins = daily.get('temperature_2m_min') or []
        maxs = daily.get('temperature_2m_max') or []
        pops = daily.get('precipitation_probability_max') or []
        uvs = daily.get('uv_index_max') or []
        winds = daily.get('wind_speed_10m_max') or []
        daily_out.append({
            'date': day,
            'label': dlabel,
            'kind': dkind,
            'tmin': _num(mins[i] if i < len(mins) else None),
            'tmax': _num(maxs[i] if i < len(maxs) else None),
            'rain': day_rain,
            'pop': _num(pops[i] if i < len(pops) else None, 0),
            'uv': _num(uvs[i] if i < len(uvs) else None),
            'wind': _num(winds[i] if i < len(winds) else None),
        })

    uv_now = h('uv_index')
    if station_key == 'samut_prakan':
        place = 'ตำบลปากคลองบางปลากด อำเภอพระสมุทรเจดีย์ จังหวัดสมุทรปราการ'
        place_short = 'ตำบลปากคลองบางปลากด'
    else:
        place = station['name']
        place_short = station.get('short') or station['name']

    return {
        'place': place,
        'place_short': place_short,
        'lat': station['lat'],
        'lon': station['lon'],
        'observed_at': current.get('time') or hour_key,
        'current': {
            'temp': _num(current.get('temperature_2m')),
            'feels': _num(current.get('apparent_temperature')),
            'humidity': _num(current.get('relative_humidity_2m'), 0),
            'dewpoint': _num(current.get('dew_point_2m')),
            'pressure': _num(current.get('pressure_msl'), 0),
            'wind': _num(current.get('wind_speed_10m')),
            'gust': _num(current.get('wind_gusts_10m')),
            'wind_deg': wind_dir,
            'wind_dir': _compass_th(wind_dir),
            'rain': _num(current.get('rain')),
            'cloud': _num(current.get('cloud_cover'), 0),
            'is_day': bool(current.get('is_day', 1)),
            'code': code,
            'label': label,
            'kind': kind,
            'uv': uv_now,
            'uv_level': _uv_level(uv_now),
        },
        'rain': {
            'today_mm': round(rain_today, 1),
            'last_hour_mm': (_at(precip_vals, idx) if _at(precip_vals, idx) is not None else h('rain')) or 0,
            'today_forecast_mm': (daily_out[0]['rain'] if daily_out else None),
            'today_probability': (daily_out[0]['pop'] if daily_out else None),
        },
        'hourly': hourly_out,
        'rain_bars': rain_bars,
        'daily': daily_out,
        'rain_outlook': _build_rain_outlook(hourly, daily, times, idx, daily_out),
        'source': 'Open-Meteo',
    }


@main.route('/tide')
@login_required
def tide_page():
    # Honor admin maintenance switch server-side. Without this gate, the page
    # still loads with all features and only shows a dismissible banner —
    # users can simply close it and keep using the system.
    if get_setting('tide_status', 'normal') == 'maintenance':
        return redirect(url_for('main.maintenance_page', app='tide'))
    return render_template('tide.html')


@main.route('/api/tide/stations')
@login_required
def api_tide_stations():
    """Canonical station list. Frontend should load this on init instead of
    hardcoding the dropdown options (preventing the 3-way drift between
    tide-engine.js, tide.html and admin_tide.html)."""
    return jsonify({
        'primary': 'samut_prakan',
        'stations': [
            {'key': k, **{kk: v[kk] for kk in ('name', 'short', 'region', 'lat', 'lon')}}
            for k, v in TIDE_STATIONS.items()
        ],
    })


@main.route('/api/tide-marine')
@login_required
@limiter.limit('30 per hour;10 per minute')
def get_tide_marine():
    """Proxy to Open-Meteo Marine API for sea conditions data.

    Hardened against open-proxy abuse: callers pass a station_key only.
    Legacy lat/lon args are still accepted but clamped to the nearest known
    station so unknown coordinates can't be queried through this endpoint.
    Responses are cached per station for 15 minutes.
    """
    station_key, station, error = _resolve_tide_station()
    if error:
        return error

    cached = _marine_cache_get(station_key)
    if cached is not None:
        return jsonify({'success': True, 'cached': True, 'station': station_key, 'data': cached})

    try:
        resp = http_requests.get(
            'https://marine-api.open-meteo.com/v1/marine',
            params={
                'latitude': station['lat'],
                'longitude': station['lon'],
                'hourly': 'wave_height,wave_direction,wave_period,wind_wave_height,swell_wave_height,swell_wave_direction,swell_wave_period',
                'daily': 'wave_height_max,wave_period_max,wave_direction_dominant',
                'timezone': 'Asia/Bangkok',
                'forecast_days': 3,
            },
            headers={'User-Agent': 'Oil3Unit-Tide/1.0 (+internal monitoring)'},
            timeout=12,
        )
        resp.raise_for_status()
        data = resp.json()
        _marine_cache_set(station_key, data)
        return jsonify({'success': True, 'cached': False, 'station': station_key, 'data': data})
    except Exception:
        current_app.logger.exception('tide marine upstream failed')
        return jsonify({'success': False, 'error': 'โหลดสภาพทะเลไม่สำเร็จ', 'data': None}), 502


@main.route('/api/tide-weather')
@login_required
@limiter.limit('60 per hour;12 per minute')
def get_tide_weather():
    """พยากรณ์อากาศและฝนจาก Open-Meteo (ฟรี ไม่ใช้คีย์) ที่พิกัดสถานี

    สถานีหลักคือตำบลปากคลองบางปลากด อำเภอพระสมุทรเจดีย์
    แคช 15 นาที และไม่รับพิกัดอิสระ
    """
    station_key, station, error = _resolve_tide_station()
    if error:
        return error

    cache_key = 'wx:v3:' + station_key
    cached = _marine_cache_get(cache_key)
    if cached is not None:
        return jsonify({'success': True, 'cached': True, 'station': station_key, 'data': cached})

    try:
        resp = http_requests.get(
            'https://api.open-meteo.com/v1/forecast',
            params={
                'latitude': station['lat'],
                'longitude': station['lon'],
                'timezone': 'Asia/Bangkok',
                'forecast_days': 7,
                'past_days': 7,
                'wind_speed_unit': 'kmh',
                'precipitation_unit': 'mm',
                'current': ','.join([
                    'temperature_2m', 'relative_humidity_2m', 'apparent_temperature',
                    'is_day', 'precipitation', 'rain', 'weather_code', 'cloud_cover',
                    'pressure_msl', 'wind_speed_10m', 'wind_direction_10m',
                    'wind_gusts_10m', 'dew_point_2m',
                ]),
                'hourly': ','.join([
                    'temperature_2m', 'relative_humidity_2m', 'apparent_temperature',
                    'precipitation', 'rain', 'precipitation_probability', 'weather_code',
                    'wind_speed_10m', 'wind_direction_10m', 'wind_gusts_10m',
                    'uv_index', 'pressure_msl', 'cloud_cover', 'dew_point_2m',
                ]),
                'daily': ','.join([
                    'weather_code', 'temperature_2m_max', 'temperature_2m_min',
                    'precipitation_sum', 'rain_sum', 'precipitation_probability_max',
                    'uv_index_max', 'wind_speed_10m_max', 'wind_gusts_10m_max',
                    'wind_direction_10m_dominant', 'sunrise', 'sunset',
                ]),
            },
            headers={'User-Agent': 'Oil3Unit-Tide/1.0 (+internal monitoring)'},
            timeout=12,
        )
        resp.raise_for_status()
        payload = _build_weather_payload(resp.json(), station_key, station)
        _marine_cache_set(cache_key, payload)
        return jsonify({'success': True, 'cached': False, 'station': station_key, 'data': payload})
    except Exception:
        current_app.logger.exception('tide weather upstream failed')
        return jsonify({'success': False, 'error': 'โหลดพยากรณ์อากาศไม่สำเร็จ', 'data': None}), 502

# --- Common Routes ---
@main.route('/')
def index():
    if not current_user.is_authenticated:
        return redirect(url_for('auth.login'))
    return render_template('portal.html')

# --- Portal Stats API ---
@main.route('/api/portal-stats')
@login_required
def portal_stats():
    from app.models import TransactionLog, OilPeriod, CarBooking, LMSEnrollment, Car
    from datetime import datetime
    now = datetime.now()
    month_key = now.strftime('%Y-%m')

    # 1. Oil quota — check real system status & active period
    oil_sys_status = get_setting('oil_status', 'normal')
    active_period = OilPeriod.query.filter(
        OilPeriod.is_active_period == True,
        OilPeriod.start_date <= now,
        OilPeriod.end_date >= now
    ).first()
    oil_is_open = (oil_sys_status != 'maintenance' and active_period is not None)

    if oil_is_open:
        oil_used = TransactionLog.query.filter_by(
            user_id=current_user.id, period_month=active_period.month_year
        ).count()
        oil_info = {'used': oil_used * 3, 'quota': 3, 'open': True, 'period': active_period.title}
    else:
        oil_info = {'used': 0, 'quota': 3, 'open': False}

    # 2. Next car booking / pending status
    next_booking = CarBooking.query.filter(
        CarBooking.user_id == current_user.id,
        CarBooking.status.in_(['pending', 'approved']),
        CarBooking.end_time >= now,
    ).order_by(CarBooking.start_time).first()
    pending_count = CarBooking.query.filter(
        CarBooking.user_id == current_user.id,
        CarBooking.status == 'pending',
        CarBooking.end_time >= now,
    ).count()
    car_info = None
    if next_booking:
        car_label = next_booking.car.registration if next_booking.car else 'รอจัดรถ'
        car_info = {
            'title': next_booking.title,
            'date': next_booking.start_time.strftime('%d/%m/%Y'),
            'time': next_booking.start_time.strftime('%H:%M'),
            'status': next_booking.status,
            'car': car_label,
            'pending_count': pending_count,
        }
    elif pending_count:
        car_info = {
            'title': None,
            'date': None,
            'time': None,
            'status': 'pending_only',
            'car': None,
            'pending_count': pending_count,
        }

    # 3. LMS courses in progress
    lms_in_progress = LMSEnrollment.query.filter_by(user_id=current_user.id, status='in_progress').count()
    lms_completed = LMSEnrollment.query.filter_by(user_id=current_user.id, status='completed').count()

    # 4. Dynamic announcements — based on REAL data
    announcements = []

    if oil_is_open:
        announcements.append({
            'icon': '🛢️',
            'text': f'รอบน้ำมัน {active_period.title} เปิดรับแล้ว',
            'color': '#f59e0b'
        })
    elif oil_sys_status == 'maintenance':
        announcements.append({
            'icon': '🔧',
            'text': 'ระบบน้ำมันพืชปิดปรับปรุงชั่วคราว',
            'color': '#ef4444'
        })
    else:
        announcements.append({
            'icon': '🛢️',
            'text': 'ยังไม่เปิดรอบน้ำมัน — รอประกาศเร็วๆ นี้',
            'color': '#94a3b8'
        })

    try:
        car_sys_status = get_setting('car_status', 'normal')
        if car_sys_status != 'maintenance':
            available_cars = Car.query.filter_by(is_active=True).count()
            if available_cars > 0:
                announcements.append({
                    'icon': '🚗',
                    'text': f'รถบริษัท {available_cars} คันพร้อมให้จอง',
                    'color': '#3b82f6'
                })
    except Exception:
        pass

    announcements.append({
        'icon': '📚',
        'text': 'ระบบ LMS — เรียนหลักสูตรใหม่ พัฒนาทักษะออนไลน์',
        'color': '#6366f1'
    })

    # 5. Today's car bookings across company
    try:
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        today_end = now.replace(hour=23, minute=59, second=59, microsecond=999999)
        today_car_count = CarBooking.query.filter(
            CarBooking.status == 'approved',
            CarBooking.start_time >= today_start,
            CarBooking.start_time <= today_end
        ).count()
        if today_car_count > 0:
            announcements.append({
                'icon': '📅',
                'text': f'วันนี้มีการจองรถทั้งหมด {today_car_count} รายการ',
                'color': '#3b82f6'
            })
    except Exception:
        pass

    # 6. Latest featured LMS course
    try:
        from app.models import LMSCourse
        latest_course = LMSCourse.query.filter_by(is_published=True).order_by(LMSCourse.created_at.desc()).first()
        if latest_course:
            announcements.append({
                'icon': '🎓',
                'text': f'คอร์สใหม่: {latest_course.title}',
                'color': '#6366f1'
            })
    except Exception:
        pass

    # 7. User's LMS certificates earned
    try:
        from app.models import LMSCertificate
        cert_count = LMSCertificate.query.filter_by(user_id=current_user.id).count()
        if cert_count > 0:
            announcements.append({
                'icon': '🏆',
                'text': f'คุณได้รับใบประกาศนียบัตรแล้ว {cert_count} ฉบับ',
                'color': '#10b981'
            })
    except Exception:
        pass

    # 8. Total registered users
    try:
        from app.models import User
        total_users = User.query.count()
        announcements.append({
            'icon': '👥',
            'text': f'พนักงานในระบบทั้งหมด {total_users} คน',
            'color': '#64748b'
        })
    except Exception:
        pass

    # 9. User's pending oil sales orders
    try:
        from app.models import OilSalesOrder
        pending_orders = OilSalesOrder.query.filter_by(
            user_id=current_user.id, status='pending'
        ).count()
        if pending_orders > 0:
            announcements.append({
                'icon': '🛒',
                'text': f'คุณมีคำสั่งซื้อน้ำมันรอดำเนินการ {pending_orders} รายการ',
                'color': '#f59e0b'
            })
    except Exception:
        pass

    return jsonify({
        'oil': oil_info,
        'car': car_info,
        'lms': {'in_progress': lms_in_progress, 'completed': lms_completed},
        'announcements': announcements
    })

# --- Favorites API ---
@main.route('/api/favorites')
@login_required
def get_favorites():
    from app.models import UserFavorite
    favs = UserFavorite.query.filter_by(user_id=current_user.id).order_by(UserFavorite.created_at).all()
    return jsonify([{
        'id': f.service_id,
        'name': f.service_name,
        'icon': f.service_icon,
        'color': f.service_color,
        'url': f.service_url,
        'logo': f.service_logo,
    } for f in favs])

@main.route('/api/favorites', methods=['POST'])
@login_required
def add_favorite():
    from app.models import UserFavorite
    data = request.get_json(silent=True) or {}
    sid = (data.get('id') or '').strip()
    if not sid:
        return jsonify({'success': False, 'message': 'Missing service id'}), 400
    name = (data.get('name') or '').strip()
    icon = (data.get('icon') or '').strip()
    color = (data.get('color') or '').strip()
    url = (data.get('url') or '').strip()
    logo = (data.get('logo') or '').strip() or None
    if not url:
        return jsonify({'success': False, 'message': 'Missing service url'}), 400
    existing = UserFavorite.query.filter_by(user_id=current_user.id, service_id=sid).first()
    if existing:
        existing.service_name = name or existing.service_name
        existing.service_icon = icon or existing.service_icon
        existing.service_color = color or existing.service_color
        existing.service_url = url
        existing.service_logo = logo or existing.service_logo
        db.session.commit()
        return jsonify({'success': True, 'message': 'Already favorited'})
    fav = UserFavorite(
        user_id=current_user.id,
        service_id=sid,
        service_name=name,
        service_icon=icon,
        service_color=color,
        service_url=url,
        service_logo=logo,
    )
    db.session.add(fav)
    db.session.commit()
    return jsonify({'success': True})

@main.route('/api/favorites/<service_id>', methods=['DELETE'])
@login_required
def remove_favorite(service_id):
    from app.models import UserFavorite
    fav = UserFavorite.query.filter_by(user_id=current_user.id, service_id=service_id).first()
    if fav:
        db.session.delete(fav)
        db.session.commit()
    return jsonify({'success': True})

@main.route('/maintenance')
def maintenance_page():
    app_name = request.args.get('app', '')
    labels = {
        'oil': t('maint.app.oil'),
        'car': t('maint.app.car'),
        'oil_sales': t('maint.app.oil_sales'),
        'tide': t('maint.app.tide'),
        'kaizen': t('maint.app.kaizen'),
        'uniform': t('maint.app.uniform'),
        'skill': t('maint.app.skill'),
        'recruit': 'TVOP Smart Recruit',
    }
    if app_name == 'oil':
        message = get_setting('oil_maintenance_message', '')
    elif app_name == 'car':
        message = get_setting('car_maintenance_message', '')
    elif app_name == 'oil_sales':
        message = get_setting('oil_sales_maintenance_message', '')
    elif app_name == 'tide':
        message = get_setting('tide_maintenance_message', '')
    elif app_name == 'kaizen':
        message = get_setting('kaizen_maintenance_message', '')
    elif app_name == 'uniform':
        message = get_setting('uniform_maintenance_message', '')
    elif app_name == 'skill':
        message = get_setting('skill_maintenance_message', '')
    elif app_name == 'recruit':
        message = get_setting('recruit_maintenance_message', '')
    else:
        message = ''
    app_label = labels.get(app_name, t('maint.app.generic'))
    return render_template('maintenance.html', message=message, app_label=app_label), 503

@main.route('/app/oil')
@login_required
def entry_point():
    # Admin also lands on User Dashboard (Scan Page) first as requested
    return redirect(url_for('main.user_dashboard'))

# --- Login Tracking Helper ---
def _track_login(user, method='manual'):
    """Record a login event."""
    try:
        activity = LoginActivity(
            user_id=user.id,
            ip_address=request.remote_addr or request.headers.get('X-Forwarded-For', ''),
            user_agent=(request.user_agent.string or '')[:300],
            method=method
        )
        db.session.add(activity)
        db.session.commit()
    except Exception as e:
        print(f"[LOGIN-TRACK] Error: {e}")
        db.session.rollback()

def _profile_own_apps(uid, result):
    """กิจกรรมของเจ้าของบัญชีเท่านั้น — ไม่ดึงข้อมูลพนักงานคนอื่น"""
    summary = result.setdefault('summary', {})
    oil = result.get('oil') or {}
    summary['oil_claims'] = oil.get('total_claims') or 0
    summary['car_total'] = result.get('car_total') or 0

    try:
        from app.models import KaizenSubmission
        from app.kaizen_workflow import STATUS_LABELS
        total = KaizenSubmission.query.filter(
            KaizenSubmission.user_id == uid,
            KaizenSubmission.status != 'draft',
        ).count()
        points = db.session.query(db.func.coalesce(db.func.sum(KaizenSubmission.points), 0)).filter(
            KaizenSubmission.user_id == uid,
            KaizenSubmission.status != 'draft',
        ).scalar() or 0
        rows = (
            KaizenSubmission.query.filter(
                KaizenSubmission.user_id == uid,
                KaizenSubmission.status != 'draft',
            )
            .order_by(KaizenSubmission.updated_at.desc())
            .limit(4)
            .all()
        )
        status_rows = (
            db.session.query(KaizenSubmission.status, db.func.count())
            .filter(KaizenSubmission.user_id == uid, KaizenSubmission.status != 'draft')
            .group_by(KaizenSubmission.status)
            .all()
        )
        result['kaizen'] = {
            'total': total,
            'points': int(points),
            'by_status': [{
                'status': status,
                'label': STATUS_LABELS.get(status, status),
                'count': int(count),
            } for status, count in status_rows if count],
            'items': [{
                'code': s.code,
                'title': s.title,
                'status': s.status,
                'status_label': STATUS_LABELS.get(s.status, s.status),
                'points': s.points or 0,
                'url': url_for('kaizen_bp.kaizen_view', submission_id=s.id),
            } for s in rows],
        }
    except Exception as e:
        result['kaizen'] = {'total': 0, 'points': 0, 'items': []}
        print(f"[PROFILE-API] Kaizen error: {e}")
    summary['kaizen'] = result['kaizen']['total']
    summary['kaizen_points'] = result['kaizen']['points']

    sales_labels = {
        'pending': 'รอชำระ', 'paid': 'ชำระแล้ว', 'received': 'รับของแล้ว', 'cancelled': 'ยกเลิก',
    }
    try:
        from app.models import OilSalesOrder
        orders = (
            OilSalesOrder.query.filter_by(user_id=uid)
            .order_by(OilSalesOrder.created_at.desc())
            .limit(5)
            .all()
        )
        sale_rows = (
            db.session.query(
                OilSalesOrder.status,
                db.func.count(),
                db.func.coalesce(db.func.sum(OilSalesOrder.total_amount), 0),
            )
            .filter(OilSalesOrder.user_id == uid)
            .group_by(OilSalesOrder.status)
            .all()
        )
        result['oil_sales'] = {
            'total': OilSalesOrder.query.filter_by(user_id=uid).count(),
            'by_status': [{
                'status': status,
                'label': sales_labels.get(status, status),
                'count': int(count),
                'amount': int(amount or 0),
            } for status, count, amount in sale_rows if count],
            'items': [{
                'no': o.order_no,
                'status': o.status,
                'status_label': sales_labels.get(o.status, o.status),
                'amount': int(o.total_amount or 0),
                'date': o.created_at.strftime('%d/%m/%Y') if o.created_at else '',
                'package': o.package.name if o.package else '',
            } for o in orders],
        }
    except Exception as e:
        result['oil_sales'] = {'total': 0, 'items': []}
        print(f"[PROFILE-API] Oil sales error: {e}")
    summary['oil_sales'] = result['oil_sales']['total']

    uni_labels = {
        'submitted': 'ส่งคำขอ', 'confirmed': 'ยืนยันแล้ว', 'packing': 'กำลังจัด',
        'ready': 'พร้อมรับ', 'received': 'รับแล้ว', 'cancelled': 'ยกเลิก',
    }
    try:
        from app.models import UniformOrder
        from app.uniform_catalog import profiles_for_employee
        latest = (
            UniformOrder.query.filter_by(user_id=uid)
            .order_by(UniformOrder.submitted_at.desc())
            .limit(4)
            .all()
        )
        uni_rows = (
            db.session.query(
                UniformOrder.status,
                db.func.count(),
                db.func.coalesce(db.func.sum(UniformOrder.shirt_total), 0),
                db.func.coalesce(db.func.sum(UniformOrder.pants_total), 0),
            )
            .filter(UniformOrder.user_id == uid)
            .group_by(UniformOrder.status)
            .all()
        )
        sizes = []
        for row in profiles_for_employee(current_user.employee_id)[:6]:
            sizes.append({
                'category': getattr(row, 'category', '') or '',
                'style': getattr(row, 'style', '') or '',
                'size': getattr(row, 'size_label', '') or '',
            })
        result['uniform'] = {
            'total': UniformOrder.query.filter_by(user_id=uid).count(),
            'shirts': int(sum(int(shirts or 0) for _status, _count, shirts, _pants in uni_rows)),
            'pants': int(sum(int(pants or 0) for _status, _count, _shirts, pants in uni_rows)),
            'by_status': [{
                'status': status,
                'label': uni_labels.get(status, status),
                'count': int(count),
            } for status, count, _shirts, _pants in uni_rows if count],
            'sizes': sizes,
            'items': [{
                'no': o.order_no,
                'status': o.status,
                'status_label': uni_labels.get(o.status, o.status),
                'shirts': o.shirt_total or 0,
                'pants': o.pants_total or 0,
                'date': o.submitted_at.strftime('%d/%m/%Y') if o.submitted_at else '',
                'url': url_for('uniform_bp.order_view', order_id=o.id),
            } for o in latest],
        }
    except Exception as e:
        result['uniform'] = {'total': 0, 'sizes': [], 'items': []}
        print(f"[PROFILE-API] Uniform error: {e}")
    summary['uniform'] = result['uniform']['total']

    try:
        from app.skill_logic import active_cycle, find_employee_for_user, individual_dashboard
        emp = find_employee_for_user(current_user)
        cycle = active_cycle()
        if emp and cycle is not None and getattr(cycle, 'id', None):
            dash = individual_dashboard(emp, cycle)
            snap = dash.get('summary') or {}
            result['skill'] = {
                'jd': emp.jd_code or '',
                'position': emp.position_title or '',
                'cycle': cycle.name or '',
                'assessed': snap.get('assessed') or 0,
                'passed': snap.get('pass') or 0,
                'develop': snap.get('develop') or 0,
                'critical': snap.get('critical') or 0,
                'achievement': snap.get('achievement') or 0,
                'open_idp': dash.get('open_idp') or 0,
                'gaps': [{
                    'name': g.get('name') or '',
                    'gap': g.get('gap') or 0,
                } for g in (dash.get('gaps') or [])[:3]],
            }
        else:
            result['skill'] = None
    except Exception as e:
        result['skill'] = None
        print(f"[PROFILE-API] Skill error: {e}")


# --- Profile Page ---
@main.route('/profile')
@login_required
def profile():
    return render_template('profile.html')

@main.route('/api/update-thai-name', methods=['POST'])
@login_required
def update_thai_name():
    """Allow user to update their own Thai name."""
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({'success': False, 'error': 'ชื่อไม่ถูกต้อง (1-100 ตัวอักษร)'}), 400
    thai_name = (data.get('thai_name') or '').strip()
    if not thai_name or len(thai_name) > 100:
        return jsonify({'success': False, 'error': 'ชื่อไม่ถูกต้อง (1-100 ตัวอักษร)'}), 400
    current_user.thai_name = thai_name
    db.session.commit()
    return jsonify({'success': True, 'thai_name': thai_name})

@main.route('/api/profile-data')
@login_required
def profile_data_api():
    """API endpoint returning all profile enhancement data."""
    uid = current_user.id
    go_live = current_app.config.get('GO_LIVE_DATE', '2026-04')
    now = datetime.now()
    result = {}
    
    # ── 1. Oil Claim Stats ──
    try:
        all_periods = OilPeriod.query.filter(
            OilPeriod.end_date < now,
            OilPeriod.month_year >= go_live
        ).order_by(OilPeriod.start_date.desc()).all()
        
        history = TransactionLog.query.filter_by(user_id=uid, status='approved').all()
        claimed_months = {h.period_month for h in history}
        
        # Streak
        streak = 0
        for p in all_periods:
            if p.month_year in claimed_months:
                streak += 1
            else:
                break
        
        # Missed
        missed = [p.title for p in all_periods if p.month_year not in claimed_months][:3]
        
        # Chart (last 6)
        recent_6 = OilPeriod.query.filter(
            OilPeriod.start_date <= now, OilPeriod.month_year >= go_live
        ).order_by(OilPeriod.start_date.desc()).limit(6).all()
        recent_6.reverse()
        chart_labels = [p.title for p in recent_6]
        chart_data = [3 if p.month_year in claimed_months else 0 for p in recent_6]
        
        result['oil'] = {
            'total_claims': len(claimed_months),
            'total_bottles': len(claimed_months) * 3,
            'streak': streak,
            'missed': missed,
            'chart_labels': chart_labels,
            'chart_data': chart_data
        }
    except Exception as e:
        result['oil'] = None
        print(f"[PROFILE-API] Oil stats error: {e}")
    
    # ── 2. In-Progress LMS Courses ──
    try:
        from app.models import LMSEnrollment, LMSCourse, LMSCertificate
        from app.lms_extensions import lms_media_url
        from app.lms_routes import _bulk_enrollment_progress

        enrollments = LMSEnrollment.query.filter_by(
            user_id=uid, status='in_progress'
        ).order_by(LMSEnrollment.enrolled_at.desc()).limit(5).all()
        progress_map = _bulk_enrollment_progress([(e,) for e in enrollments])

        completed_count = LMSEnrollment.query.filter_by(
            user_id=uid, status='completed'
        ).count()
        cert_count = LMSCertificate.query.filter_by(user_id=uid).count()

        courses_data = []
        for en in enrollments:
            course = en.course
            if course:
                courses_data.append({
                    'id': course.id,
                    'title': course.title,
                    'thumbnail': lms_media_url(course.display_thumbnail_url) if course.display_thumbnail_url else None,
                    'progress': progress_map.get(en.id, 0),
                    'total_lessons': course.total_lessons,
                    'enrolled_at': en.enrolled_at.strftime('%d/%m/%Y') if en.enrolled_at else '',
                    'url': url_for('lms_bp.course_detail', course_id=course.id),
                })
        result['courses'] = courses_data
        result['summary'] = {
            'lms_in_progress': len(enrollments),
            'lms_completed': completed_count,
            'certificates': cert_count,
        }
    except Exception as e:
        result['courses'] = []
        result['summary'] = {'lms_in_progress': 0, 'lms_completed': 0, 'certificates': 0}
        print(f"[PROFILE-API] Courses error: {e}")
    
    # ── 3. Badges / Achievements ──
    try:
        from app.models import LMSUserBadge, LMSBadge, LMSEnrollment as LMSEn2, LMSQuizAttempt
        
        # LMS badges earned
        user_badges = LMSUserBadge.query.filter_by(user_id=uid).all()
        badges = []
        for ub in user_badges:
            b = ub.badge
            if b:
                badges.append({
                    'name': b.name,
                    'icon': b.icon,
                    'color': b.color,
                    'earned_at': ub.earned_at.strftime('%d/%m/%Y') if ub.earned_at else ''
                })
        
        # Auto-computed achievements
        achievements = []
        
        # Oil achievements
        oil_count = result.get('oil', {}).get('total_claims', 0) if result.get('oil') else 0
        if oil_count >= 1:
            achievements.append({'name': 'เบิกน้ำมันครั้งแรก', 'icon': 'fas fa-oil-can', 'color': '#f59e0b'})
        if oil_count >= 6:
            achievements.append({'name': 'เบิกครบ 6 เดือน', 'icon': 'fas fa-trophy', 'color': '#ef4444'})
        if oil_count >= 12:
            achievements.append({'name': 'เบิกครบ 12 เดือน', 'icon': 'fas fa-crown', 'color': '#8b5cf6'})
        
        # Course achievements
        completed_courses = LMSEn2.query.filter_by(user_id=uid, status='completed').count()
        if completed_courses >= 1:
            achievements.append({'name': 'เรียนจบหลักสูตรแรก', 'icon': 'fas fa-graduation-cap', 'color': '#10b981'})
        if completed_courses >= 5:
            achievements.append({'name': 'เรียนจบ 5 หลักสูตร', 'icon': 'fas fa-star', 'color': '#6366f1'})
        
        # Quiz achievements
        try:
            quiz_passes = LMSQuizAttempt.query.filter_by(user_id=uid, passed=True).count()
            if quiz_passes >= 1:
                achievements.append({'name': 'สอบผ่าน Quiz แรก', 'icon': 'fas fa-check-double', 'color': '#3b82f6'})
        except Exception:
            pass
        
        result['badges'] = badges
        result['achievements'] = achievements
    except Exception as e:
        result['badges'] = []
        result['achievements'] = []
        print(f"[PROFILE-API] Badges error: {e}")
    
    # ── 4. Car Bookings ──
    try:
        from app.models import CarBooking, Car
        bookings = CarBooking.query.filter_by(user_id=uid).order_by(
            CarBooking.created_at.desc()
        ).limit(5).all()
        car_rows = (
            db.session.query(CarBooking.status, db.func.count())
            .filter(CarBooking.user_id == uid)
            .group_by(CarBooking.status)
            .all()
        )
        result['car_status'] = [{'status': status, 'count': int(count)} for status, count in car_rows if count]
        
        car_data = []
        for b in bookings:
            car_data.append({
                'title': b.title,
                'car': b.car.registration if b.car else (b.custom_car_detail or '—'),
                'start': b.start_time.strftime('%d/%m/%Y %H:%M') if b.start_time else '',
                'end': b.end_time.strftime('%d/%m/%Y %H:%M') if b.end_time else '',
                'status': b.status
            })
        result['car_bookings'] = car_data
        result['car_total'] = CarBooking.query.filter_by(user_id=uid).count()
    except Exception as e:
        result['car_bookings'] = []
        result['car_status'] = []
        result['car_total'] = 0
        print(f"[PROFILE-API] Car bookings error: {e}")
    
    # ── 5. Login Activity ──
    try:
        activities = LoginActivity.query.filter_by(user_id=uid).order_by(
            LoginActivity.login_at.desc()
        ).limit(5).all()
        
        login_data = []
        for a in activities:
            ua = a.user_agent or ''
            # Simplify user agent
            if 'Mobile' in ua:
                device = 'Mobile'
            elif 'Tablet' in ua:
                device = 'Tablet'
            else:
                device = 'Desktop'
            
            login_data.append({
                'date': a.login_at.strftime('%d/%m/%Y %H:%M') if a.login_at else '',
                'ip': a.ip_address or '—',
                'device': device,
                'method': a.method or 'manual'
            })
        result['login_activity'] = login_data
    except Exception as e:
        result['login_activity'] = []
        print(f"[PROFILE-API] Login activity error: {e}")

    _profile_own_apps(uid, result)
    return jsonify(result)

def _profile_photo_disk_path(stored):
    """เฉพาะไฟล์ใน uploads/profiles — ไม่ลบไฟล์นอกโฟลเดอร์นี้"""
    rel = str(stored or '').replace('\\', '/').strip().lstrip('/')
    if rel.startswith('static/'):
        rel = rel[len('static/'):]
    if not rel.startswith('uploads/profiles/'):
        return None
    root = os.path.realpath(os.path.join(current_app.root_path, 'static', 'uploads', 'profiles'))
    path = os.path.realpath(os.path.join(current_app.root_path, 'static', rel))
    if os.path.dirname(path) != root:
        return None
    return path


def _image_bytes_match(head, ext):
    if ext in ('jpg', 'jpeg'):
        return head.startswith(b'\xff\xd8\xff')
    if ext == 'png':
        return head.startswith(b'\x89PNG\r\n\x1a\n')
    if ext == 'gif':
        return head.startswith((b'GIF87a', b'GIF89a'))
    if ext == 'webp':
        return len(head) >= 12 and head.startswith(b'RIFF') and head[8:12] == b'WEBP'
    return False


@main.route('/profile/upload-photo', methods=['POST'])
@login_required
def upload_profile_photo():
    if 'photo' not in request.files:
        flash_t('flash.pick_image', 'danger')
        return redirect(url_for('main.profile'))

    file = request.files['photo']
    if file.filename == '':
        flash_t('flash.pick_image', 'danger')
        return redirect(url_for('main.profile'))

    allowed = {'png', 'jpg', 'jpeg', 'gif', 'webp'}
    ext = file.filename.rsplit('.', 1)[-1].lower() if '.' in file.filename else ''
    if ext not in allowed:
        flash_t('flash.photo_type', 'danger')
        return redirect(url_for('main.profile'))

    file.seek(0, os.SEEK_END)
    size = file.tell()
    file.seek(0)
    if size <= 0 or size > 5 * 1024 * 1024:
        flash_t('flash.photo_size', 'danger')
        return redirect(url_for('main.profile'))
    head = file.read(16)
    file.seek(0)
    if not _image_bytes_match(head, ext):
        flash_t('flash.photo_type', 'danger')
        return redirect(url_for('main.profile'))

    upload_dir = os.path.join(current_app.root_path, 'static', 'uploads', 'profiles')
    os.makedirs(upload_dir, exist_ok=True)
    filename = f'profile_{current_user.id}.{ext}'
    filepath = os.path.join(upload_dir, filename)
    file.save(filepath)

    old_rel = current_user.profile_picture
    current_user.profile_picture = f'uploads/profiles/{filename}'
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception('profile photo save failed')
        flash_t('flash.photo_type', 'danger')
        return redirect(url_for('main.profile'))

    old_path = _profile_photo_disk_path(old_rel)
    new_path = os.path.realpath(filepath)
    if old_path and old_path != new_path and os.path.exists(old_path):
        os.remove(old_path)

    flash_t('flash.photo_ok', 'success')
    return redirect(url_for('main.profile'))

@main.route('/profile/remove-photo', methods=['POST'])
@login_required
def remove_profile_photo():
    if current_user.profile_picture:
        old_path = _profile_photo_disk_path(current_user.profile_picture)
        if old_path and os.path.exists(old_path):
            os.remove(old_path)
        current_user.profile_picture = None
        db.session.commit()
        flash_t('flash.photo_removed', 'success')
    return redirect(url_for('main.profile'))

# --- User Routes ---
def oil_store_rating():
    """คะแนนรีวิวของแอปสแกนน้ำมัน รวมชื่อเก่า oil_claim"""
    from sqlalchemy import func
    aliases = feedback_name_aliases('oil') or ['oil', 'oil_claim']
    dist = {star: 0 for star in range(1, 6)}
    total = 0
    total_sum = 0
    rows = db.session.query(
        AppFeedback.rating, func.count(AppFeedback.id)
    ).filter(AppFeedback.app_name.in_(aliases)).group_by(AppFeedback.rating).all()
    for rating, cnt in rows:
        try:
            star = int(rating)
        except (TypeError, ValueError):
            continue
        if not 1 <= star <= 5:
            continue
        n = int(cnt or 0)
        dist[star] += n
        total += n
        total_sum += star * n
    avg = round(total_sum / total, 1) if total else None
    peak = max(dist.values()) if total else 0
    info = feedback_catalog().get('oil') or {}
    return {
        'name': info.get('name') or 'สแกนรับน้ำมันพืช',
        'avg': avg,
        'avg_text': f'{avg:.1f}' if avg is not None else '—',
        'count': total,
        'fill': int(round(((avg or 0) / 5) * 100)),
        'bars': [
            {
                'star': star,
                'count': dist[star],
                'width': int(round(dist[star] / peak * 100)) if peak else 0,
            }
            for star in (5, 4, 3, 2, 1)
        ],
    }


@main.route('/dashboard')
@login_required
def user_dashboard():
    period = get_current_active_period()
    is_eligible = False
    status_msg = t('oil.no_period')

    if period:
        eligible, msg = check_user_quota(current_user.id, period.month_year)
        is_eligible = eligible
        status_msg = msg

    # History — approved claims only, same set the quota and bottle totals use
    history = TransactionLog.query.filter_by(
        user_id=current_user.id, status='approved'
    ).order_by(TransactionLog.timestamp.desc()).all()
    
    # Go-Live Date Filter — ไม่นับ periods ก่อนระบบเปิดใช้งานจริง
    go_live_date = current_app.config.get('GO_LIVE_DATE', '2026-04')
    
    # Calculate Missed Periods
    all_periods = OilPeriod.query.filter(
        OilPeriod.end_date < datetime.now(),
        OilPeriod.month_year >= go_live_date
    ).order_by(OilPeriod.start_date.desc()).all()
    claimed_months = {h.period_month for h in history if h.status == 'approved'}
    
    missed_periods = []
    for p in all_periods:
        if p.month_year not in claimed_months:
            missed_periods.append(p)
            
    # Stats — yearly cumulative
    current_year = str(datetime.now().year)
    yearly_claimed = {m for m in claimed_months if m.startswith(current_year)}
    yearly_bottles = len(yearly_claimed) * 3

    # --- Insight Analysis ---
    # 1. Chart Data (Last 6 Months) — เฉพาะหลัง Go-live
    recent_periods = OilPeriod.query.filter(
        OilPeriod.start_date <= datetime.now(),
        OilPeriod.month_year >= go_live_date
    ).order_by(OilPeriod.start_date.desc()).limit(6).all()
    recent_periods.reverse() # now [oldest ... newest]

    chart_labels = []
    chart_data = []

    for p in recent_periods:
        chart_labels.append(p.title)
        # Check if claimed in this period
        if p.month_year in claimed_months:
            chart_data.append(3)
        else:
            chart_data.append(0)
    
    # 2. Streak Calculation — เฉพาะหลัง Go-live
    current_streak = 0
    sorted_all_periods = OilPeriod.query.filter(
        OilPeriod.start_date <= datetime.now(),
        OilPeriod.month_year >= go_live_date
    ).order_by(OilPeriod.start_date.desc()).all()
    
    for i, p in enumerate(sorted_all_periods):
        if p.month_year in claimed_months:
            current_streak += 1
        else:
            # If it's the very first one (current period) and we haven't claimed yet,
            # and it is still active (end_date > now), we don't break the streak yet.
            # But if it is ended, or it's a past period, we break.
            is_current_active = (i == 0) and (p.end_date > datetime.now())
            if not is_current_active:
                break

    # 3. Participation — เฉพาะรอบที่แสดง และยังไม่นับรอบที่เปิดอยู่ถ้ายังไม่ได้เบิก
    period_months = {p.month_year for p in sorted_all_periods}
    claimed_in_list = claimed_months & period_months
    open_unclaimed = None
    if period and period.month_year in period_months and period.month_year not in claimed_in_list:
        open_unclaimed = period.month_year
    closed_months = period_months - ({open_unclaimed} if open_unclaimed else set())
    claimed_closed = claimed_in_list & closed_months
    participation_rate = 0
    if closed_months:
        participation_rate = min(100, int((len(claimed_closed) / len(closed_months)) * 100))
    missed_count = len(closed_months - claimed_in_list)
    claimed_count = len(claimed_in_list)
    list_bottles = claimed_count * 3

    # Build list of all periods with claimed status (for the modern UI)
    all_period_status = []
    for p in sorted_all_periods:
        all_period_status.append({
            'month_year': p.month_year,
            'title': p.title,
            'claimed': p.month_year in claimed_months,
            'is_current': period and p.month_year == period.month_year
        })

    return render_template('dashboard_user.html', 
                         user=current_user, 
                         period=period,
                         app_rating=oil_store_rating(),
                         is_eligible=is_eligible,
                         status_msg=status_msg,
                         history=history,
                         missed_periods=missed_periods,
                         total_bottles=yearly_bottles,
                         current_year=current_year,
                         chart_labels=chart_labels,
                         chart_data=chart_data,
                         current_streak=current_streak,
                         participation_rate=participation_rate,
                         all_period_status=all_period_status,
                         claimed_count=claimed_count,
                         missed_count=missed_count,
                         list_bottles=list_bottles,
                         total_period_count=len(sorted_all_periods))

@main.route('/dashboard/history/print')
@login_required
def print_history():
    # Allow all logged in users (admins might want to test)
        
    history = TransactionLog.query.filter_by(
        user_id=current_user.id, status='approved'
    ).order_by(TransactionLog.timestamp.desc()).all()
    
    return render_template('pdf_user_history.html',
                         history=history,
                         print_date=datetime.now().strftime('%d/%m/%Y %H:%M'))

@main.route('/api/claim', methods=['POST'])
@login_required
@limiter.limit("10 per minute")
def claim_oil():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'success': False, 'message': t('oil.bad_request')}), 400
    token = data.get('token')

    if not token:
        return jsonify({'success': False, 'message': t('oil.no_token')}), 400
        
    # 1. Verify Token
    location = verify_qr_token(token)
    if not location:
        return jsonify({'success': False, 'message': t('oil.qr_bad')}), 400

    # 1.1 Check if token exists in DB (for revocation support)
    valid_qr = QRCode.query.filter_by(token=token).first()
    if not valid_qr:
        return jsonify({'success': False, 'message': t('oil.qr_revoked')}), 400
        
    # 2. Check Period or Special Exemption
    period = get_current_active_period()
    exemption = None
    period_month_to_use = None
    
    if period:
        period_month_to_use = period.month_year
    else:
        # ไม่มี active period → เช็ค exemption
        exemption = SpecialExemption.query.filter_by(
            user_id=current_user.id,
            is_used=False
        ).filter(
            db.or_(
                SpecialExemption.expires_at == None,
                SpecialExemption.expires_at >= datetime.now()
            )
        ).first()
        
        if exemption:
            period_month_to_use = exemption.period_month
        else:
            return jsonify({'success': False, 'message': t('oil.no_window')}), 400
        
    # 3. Check Quota
    eligible, msg = check_user_quota(current_user.id, period_month_to_use)
    if not eligible:
        return jsonify({'success': False, 'message': msg}), 400
        
    # 4. Process Claim — lock this user so two scans cannot both pass the quota check
    try:
        db.session.query(User).filter_by(id=current_user.id).with_for_update().one()
        eligible, msg = check_user_quota(current_user.id, period_month_to_use)
        if not eligible:
            db.session.rollback()
            return jsonify({'success': False, 'message': msg}), 400
        if exemption:
            exemption = db.session.query(SpecialExemption).filter_by(
                id=exemption.id, is_used=False
            ).with_for_update().first()
            if not exemption:
                db.session.rollback()
                return jsonify({'success': False, 'message': t('oil.no_window')}), 400

        new_claim = TransactionLog(
            user_id=current_user.id,
            status='approved',
            location_info=location,
            period_month=period_month_to_use
        )
        db.session.add(new_claim)

        if exemption:
            exemption.is_used = True
            exemption.used_at = datetime.now()

        db.session.commit()

        if exemption:
            return jsonify({'success': True, 'message': t('oil.claim_ok_special')})
        return jsonify({
            'success': True,
            'message': t('oil.claim_ok'),
            'transaction': {
                'id': new_claim.id,
                'timestamp': new_claim.timestamp.strftime('%d %b %Y %H:%M'),
                'location': location,
                'user_name': current_user.name,
                'item': t('oil.item3'),
                'ref_no': f"TX-{new_claim.id:06d}"
            }
        })
    except Exception:
        db.session.rollback()
        current_app.logger.exception('oil claim failed')
        return jsonify({'success': False, 'message': t('oil.claim_fail')}), 500

# --- Admin Routes ---
@admin.route('/admin/tide')
@login_required
def tide_admin():
    if not current_user.is_superadmin:
        flash_t('flash.access_denied', 'danger')
        return redirect(url_for('main.index'))
    return render_template('admin_tide.html',
        tide_default_station   = get_setting('tide_default_station',       'samut_prakan'),
        tide_alert_high        = get_setting('tide_alert_high_threshold',  '3.0'),
        tide_alert_low         = get_setting('tide_alert_low_threshold',   '0.5'),
        tide_alert_enabled     = get_setting('tide_alert_enabled',         'true') == 'true',
        tide_alert_low_enabled = get_setting('tide_alert_low_enabled',     'true') == 'true',
        tide_portal_alert      = get_setting('tide_portal_alert_enabled',  'true') == 'true',
        tide_status            = get_setting('tide_status',                'normal'),
        tide_maintenance_msg   = get_setting('tide_maintenance_message',   ''),
    )

@admin.route('/admin/dashboard')
@login_required
def dashboard():
    if not current_user.has_admin_access:
        flash_t('flash.access_denied', 'danger')
        return redirect(url_for('main.index'))
    return render_template('admin_portal.html')

@admin.route('/admin/oil')
@login_required
def oil_dashboard():
    if not current_user.has_oil_access:
        flash_t('flash.access_denied', 'danger')
        return redirect(url_for('main.index'))
        
    period = get_current_active_period()
    periods = OilPeriod.query.order_by(OilPeriod.start_date.desc()).all()
    
    # Basic Stats
    total_users = User.query.count()
    if period:
        claimed = TransactionLog.query.filter_by(period_month=period.month_year, status='approved').count()
        pending = total_users - claimed
    else:
        claimed = 0
        pending = total_users
    
    # Claim Rate %
    claim_rate = int((claimed / total_users * 100)) if total_users > 0 else 0
    
    # All-time totals
    total_claims_alltime = TransactionLog.query.filter_by(status='approved').count()
    total_bottles_alltime = total_claims_alltime * 3
    
    # Month-over-month growth
    prev_period_claims = 0
    if len(periods) >= 2:
        prev_month_year = periods[1].month_year if period and periods[0].month_year == period.month_year else (periods[0].month_year if periods else None)
        if not period and periods:
            prev_month_year = periods[0].month_year
        elif period and len(periods) >= 2:
            prev_month_year = periods[1].month_year
        if prev_month_year:
            prev_period_claims = TransactionLog.query.filter_by(period_month=prev_month_year, status='approved').count()
    
    if prev_period_claims > 0:
        growth_pct = int(((claimed - prev_period_claims) / prev_period_claims) * 100)
    else:
        growth_pct = 100 if claimed > 0 else 0
    
    # Monthly Trend (last 6 periods)
    recent_periods = OilPeriod.query.filter(OilPeriod.start_date <= datetime.now())\
        .order_by(OilPeriod.start_date.desc()).limit(6).all()
    recent_periods.reverse()
    
    trend_labels = []
    trend_data = []
    trend_totals = []
    for p in recent_periods:
        trend_labels.append(p.title)
        p_claimed = TransactionLog.query.filter_by(period_month=p.month_year, status='approved').count()
        trend_data.append(p_claimed)
        trend_totals.append(total_users)
    
    # Department Breakdown
    dept_labels = []
    dept_data = []
    if period:
        dept_stats = db.session.query(User.department, db.func.count(TransactionLog.id))\
            .join(TransactionLog, TransactionLog.user_id == User.id)\
            .filter(TransactionLog.period_month == period.month_year, TransactionLog.status == 'approved')\
            .group_by(User.department).all()
        for dept_name, count in dept_stats:
            dept_labels.append(dept_name or 'ไม่ระบุ')
            dept_data.append(count)
    
    # Location Distribution
    loc_labels = []
    loc_data = []
    if period:
        loc_stats = db.session.query(TransactionLog.location_info, db.func.count(TransactionLog.id))\
            .filter(TransactionLog.period_month == period.month_year, TransactionLog.status == 'approved')\
            .group_by(TransactionLog.location_info).all()
        for loc_name, count in loc_stats:
            loc_labels.append(loc_name or 'ไม่ระบุ')
            loc_data.append(count)
            
        recent_tx = TransactionLog.query.filter_by(period_month=period.month_year).order_by(TransactionLog.timestamp.desc()).all()
    else:
        recent_tx = TransactionLog.query.order_by(TransactionLog.timestamp.desc()).limit(100).all()
        
    qr_codes = QRCode.query.order_by(QRCode.created_at.desc()).all()
    
    return render_template('dashboard_admin.html', 
                         user=current_user,
                         period=period,
                         periods=periods,
                         claimed=claimed,
                         pending=pending,
                         total_users=total_users,
                         claim_rate=claim_rate,
                         growth_pct=growth_pct,
                         total_claims_alltime=total_claims_alltime,
                         total_bottles_alltime=total_bottles_alltime,
                         trend_labels=trend_labels,
                         trend_data=trend_data,
                         trend_totals=trend_totals,
                         dept_labels=dept_labels,
                         dept_data=dept_data,
                         loc_labels=loc_labels,
                         loc_data=loc_data,
                         recent_tx=recent_tx,
                         qr_codes=qr_codes)

@admin.route('/admin/create_period', methods=['POST'])
@login_required
def create_period():
    if not current_user.has_oil_access: return redirect(url_for('main.index'))
    
    title = request.form.get('title')
    start = request.form.get('start_date')
    end = request.form.get('end_date')
    
    # Helper to parse date
    try:
        s_date = datetime.strptime(start, '%Y-%m-%d')
        e_date = datetime.strptime(end, '%Y-%m-%d')
        month_yr = s_date.strftime('%Y-%m') # Use start date month as key
        
        # Deactivate previous periods? Optional, but good practice
        # OilPeriod.query.update({OilPeriod.is_active_period: False})
        
        new_period = OilPeriod(title=title, start_date=s_date, end_date=e_date, month_year=month_yr)
        db.session.add(new_period)
        db.session.commit()
        log_action('period.create', 'Period', new_period.id, {'title': title, 'start': start, 'end': end})
        flash('สร้างรอบการเบิกใหม่เรียบร้อยแล้ว', 'success')
    except Exception as e:
        flash(f'เกิดข้อผิดพลาดในการสร้างรอบการเบิก: {e}', 'danger')
        
    return redirect(url_for('admin.oil_dashboard'))

@admin.route('/admin/create_yearly_periods', methods=['POST'])
@login_required
def create_yearly_periods():
    if not current_user.has_oil_access: return redirect(url_for('main.index'))
    
    print(f"[{datetime.now()}] Received request to create annual periods.") # Logging
    
    year_str = request.form.get('year')
    if not year_str:
        flash('กรุณาระบุปี', 'danger')
        return redirect(url_for('admin.manage_periods'))
        
    try:
        year = int(year_str)
        print(f"[{datetime.now()}] Creating periods for Year: {year}") # Logging

        thai_months = [
            "มกราคม", "กุมภาพันธ์", "มีนาคม", "เมษายน", "พฤษภาคม", "มิถุนายน",
            "กรกฎาคม", "สิงหาคม", "กันยายน", "ตุลาคม", "พฤศจิกายน", "ธันวาคม"
        ]
        
        created_count = 0
        from calendar import monthrange
        from datetime import timedelta

        for i, month_name in enumerate(thai_months):
            month = i + 1
            
            # Start Date: Last day of the current month
            # Request: "Jan starts Jan 31"
            _, last_day_of_month = monthrange(year, month)
            start_date = datetime(year, month, last_day_of_month)
            
            # End Date Calculation: Until the 6th of the next month
            # Request: "until Feb 6"
            # 31 Jan + 6 days = 6 Feb
            end_date = start_date + timedelta(days=6)
            
            # Title: Month Name + Buddhist Year
            buddhist_year = year + 543
            title = f"{month_name} {buddhist_year}"
            
            # Ensure month_year corresponds to the intended month
            month_year = f"{year}-{month:02d}"
            
            # Check for duplicate
            # Note: month_year might still be '2026-01' because 7th is in Jan. 
            # Existing logic used 1st, so month_year is same.
            existing = OilPeriod.query.filter_by(month_year=month_year).first()
            if not existing:
                new_period = OilPeriod(
                    title=title,
                    start_date=start_date,
                    end_date=end_date,
                    month_year=month_year
                )
                db.session.add(new_period)
                created_count += 1
        
        db.session.commit()
        print(f"[{datetime.now()}] Created {created_count} new periods.") # Logging
        if created_count > 0:
            log_action('period.create_yearly', 'Period', None, {'year': year, 'count': created_count})

        if created_count > 0:
            flash(f'สร้างรอบการเบิกรายปีเรียบร้อยแล้ว ({created_count} รอบ)', 'success')
        else:
            # Changed from warning to info/success to ensure visibility, and explained clearly
            flash(f'ไม่พบรอบการเบิกใหม่ที่ต้องสร้าง (เนื่องจากรอบของปี {year} มีอยู่ในระบบครบถ้วนแล้ว)', 'info')
            
    except Exception as e:
        print(f"[{datetime.now()}] Error creating periods: {e}") # Logging
        traceback.print_exc() # Print full stack trace
        flash(f'เกิดข้อผิดพลาด: {e}', 'danger')
        
    return redirect(url_for('admin.manage_periods'))

@admin.route('/admin/periods/delete_all', methods=['POST'])
@login_required
def delete_all_periods():
    if not current_user.has_oil_access: return redirect(url_for('main.index'))
    
    try:
        num_deleted = OilPeriod.query.delete()
        db.session.commit()
        log_action('period.delete_all', 'Period', None, {'count': num_deleted})
        flash(f'ลบข้อมูลรอบการเบิกทั้งหมดเรียบร้อยแล้ว ({num_deleted} รายการ)', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'เกิดข้อผิดพลาดในการลบข้อมูล: {e}', 'danger')
        
    return redirect(url_for('admin.manage_periods'))

@admin.route('/admin/qr/create', methods=['POST'])
@login_required
def create_qr():
    if not current_user.has_oil_access: return redirect(url_for('main.index'))
    
    location = request.form.get('location')
    if not location:
        flash('กรุณาระบุชื่อสถานที่', 'danger')
        return redirect(url_for('admin.oil_dashboard'))
        
    token = generate_qr_token(location)
    new_qr = QRCode(location=location, token=token)
    db.session.add(new_qr)
    db.session.commit()
    log_action('qr.create', 'QRCode', new_qr.id, {'location': location})
    
    flash('สร้าง QR Code เรียบร้อยแล้ว', 'success')
    return redirect(url_for('admin.oil_dashboard'))

@admin.route('/admin/qr/edit/<int:qr_id>', methods=['POST'])
@login_required
def edit_qr(qr_id):
    if not current_user.has_oil_access: return redirect(url_for('main.index'))
    
    qr = QRCode.query.get_or_404(qr_id)
    new_location = request.form.get('location')
    
    if new_location and new_location != qr.location:
        qr.location = new_location
        qr.token = generate_qr_token(new_location) # Regenerate token
        db.session.commit()
        log_action('qr.edit', 'QRCode', qr.id, {'new_location': new_location})
        flash('แก้ไขและสร้าง QR Code ใหม่เรียบร้อยแล้ว', 'success')
    
    return redirect(url_for('admin.oil_dashboard'))

@admin.route('/admin/qr/delete/<int:qr_id>', methods=['POST'])
@login_required
def delete_qr(qr_id):
    if not current_user.has_oil_access: return redirect(url_for('main.index'))
    
    qr = QRCode.query.get_or_404(qr_id)
    qr_location = qr.location
    db.session.delete(qr)
    db.session.commit()
    log_action('qr.delete', 'QRCode', qr_id, {'location': qr_location})
    flash('ลบ QR Code เรียบร้อยแล้ว', 'success')
    return redirect(url_for('admin.oil_dashboard'))

from flask import send_file

@admin.route('/admin/qr/view/<int:qr_id>')
@login_required
def view_qr(qr_id):
    """Serve QR code image inline for display in <img> tags."""
    if not current_user.has_oil_access: return redirect(url_for('main.index'))
    
    qr_entry = QRCode.query.get_or_404(qr_id)
    
    qr = qrcode.QRCode(version=1, box_size=10, border=5)
    qr.add_data(qr_entry.token)
    qr.make(fit=True)
    img = qr.make_image(fill='black', back_color='white')
    
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    buffer.seek(0)
    
    return send_file(buffer, mimetype='image/png')

@admin.route('/admin/qr/download/<int:qr_id>')
@login_required
def download_qr(qr_id):
    if not current_user.has_oil_access: return redirect(url_for('main.index'))
    
    qr_entry = QRCode.query.get_or_404(qr_id)
    
    qr = qrcode.QRCode(version=1, box_size=10, border=5)
    qr.add_data(qr_entry.token)
    qr.make(fit=True)
    img = qr.make_image(fill='black', back_color='white')
    
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    buffer.seek(0)
    
    return send_file(buffer, mimetype='image/png', as_attachment=True, download_name=f'qrcode_{qr_entry.location}.png')


@admin.route('/admin/report/claim_status')
@login_required
def report_claim_status():
    if not current_user.has_oil_access:
        return redirect(url_for('main.index'))
    
    # 1. Get Selected Month (default to current active period or latest)
    selected_month = request.args.get('month')
    
    periods = OilPeriod.query.order_by(OilPeriod.start_date.desc()).all()
    active_period = get_current_active_period()
    
    if not selected_month:
        if active_period:
            selected_month = active_period.month_year
        elif periods:
            selected_month = periods[0].month_year
        else:
            selected_month = None # No periods at all
            
    # 2. Fetch Data
    users = User.query.order_by(User.employee_id).all()
    user_statuses = []
    
    claimed_count = 0
    
    if selected_month:
        # Get transactions for this month
        transactions = TransactionLog.query.filter_by(
            period_month=selected_month, 
            status='approved'
        ).all()
        
        # Map user_id -> transaction
        tx_map = {tx.user_id: tx for tx in transactions}
        
        for u in users:
            tx = tx_map.get(u.id)
            status = 'claimed' if tx else 'not_claimed'
            if tx: claimed_count += 1
            
            user_statuses.append({
                'user': u,
                'status': status,
                'transaction': tx
            })
    
    total_users = len(users)
    not_claimed_count = total_users - claimed_count
    
    return render_template('admin_report_claim.html',
                         periods=periods,
                         selected_month=selected_month,
                         user_statuses=user_statuses,
                         total_users=total_users,
                         claimed_count=claimed_count,
                         not_claimed_count=not_claimed_count)

@admin.route('/admin/report/claim_status/export')
@login_required
def export_claim_report():
    if not current_user.has_oil_access:
        return redirect(url_for('main.index'))
        
    selected_month = request.args.get('month')
    if not selected_month:
        return redirect(url_for('admin.report_claim_status'))
        
    # Reuse Logic (Refactoring would be better but keeping it simple)
    users = User.query.order_by(User.employee_id).all()
    transactions = TransactionLog.query.filter_by(
        period_month=selected_month, 
        status='approved'
    ).all()
    tx_map = {tx.user_id: tx for tx in transactions}
    
    # Create Excel
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = f"Report {selected_month}"
    
    # Headers
    headers = ["No", "Employee ID", "Name", "Email", "Status", "Claim Date", "Location"]
    ws.append(headers)
    
    # Style Header
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.alignment = Alignment(horizontal='center')
        
    row_num = 1
    for u in users:
        tx = tx_map.get(u.id)
        
        status_text = "Claimed" if tx else "Not Claimed"
        claim_date = tx.timestamp.strftime('%Y-%m-%d %H:%M:%S') if tx else ""
        location = tx.location_info if tx else ""
        
        ws.append([
            row_num,
            u.employee_id,
            u.name,
            u.email or "",
            status_text,
            claim_date,
            location
        ])
        row_num += 1
        
    # Auto-adjust column width
    for col in ws.columns:
        max_length = 0
        column = col[0].column_letter # Get the column name
        for cell in col:
            try:
                if len(str(cell.value)) > max_length:
                    max_length = len(str(cell.value))
            except:
                pass
        adjusted_width = (max_length + 2)
        ws.column_dimensions[column].width = adjusted_width
        
    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    
    return send_file(
        buffer, 
        as_attachment=True, 
        download_name=f'Claim_Report_{selected_month}.xlsx',
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )

@admin.route('/admin/report/claim_status/export_pdf')
@login_required
def export_claim_report_pdf():
    if not current_user.has_oil_access:
        return redirect(url_for('main.index'))
        
    selected_month = request.args.get('month')
    if not selected_month:
        return redirect(url_for('admin.report_claim_status'))
        
    # Data Fetching
    users = User.query.order_by(User.employee_id).all()
    transactions = TransactionLog.query.filter_by(
        period_month=selected_month, 
        status='approved'
    ).all()
    tx_map = {tx.user_id: tx for tx in transactions}
    
    user_statuses = []
    claimed_count = 0
    
    for u in users:
        tx = tx_map.get(u.id)
        status = 'claimed' if tx else 'not_claimed'
        if tx: claimed_count += 1
        
        user_statuses.append({
            'user': u,
            'status': status,
            'transaction': tx
        })
        
    # Get Period Title
    period = OilPeriod.query.filter_by(month_year=selected_month).first()
    title = period.title if period else selected_month
    
    # Render HTML for Print
    return render_template('pdf_claim_report.html',
                         period_title=title,
                         print_date=datetime.now().strftime('%d/%m/%Y %H:%M'),
                         user_statuses=user_statuses,
                         total=len(users),
                         claimed=claimed_count,
                         unclaimed=len(users) - claimed_count)

# --- Auth Routes ---
import msal
import requests
import uuid

def _build_msal_app(cache=None, authority=None):
    return msal.ConfidentialClientApplication(
        current_app.config['MS_CLIENT_ID'], 
        authority=authority or current_app.config['MS_AUTHORITY'],
        client_credential=current_app.config['MS_CLIENT_SECRET'], 
        token_cache=cache
    )

def _maybe_sync_ad(user):
    """Check if AD sync is needed and trigger it (max once per hour)."""
    if not user.ad_oid:
        return  # Not an AD user
    
    now = datetime.now()
    if user.last_ad_sync and (now - user.last_ad_sync).total_seconds() < 3600:
        return  # Already synced within last hour
    
    try:
        sync_user_from_ad(user)
    except Exception as e:
        print(f"[AD-SYNC] Error syncing user {user.employee_id}: {e}")

def sync_user_from_ad(user):
    """Sync user fields from MS Graph API using Client Credentials (app-only token)."""
    if not user.ad_oid:
        return
    
    try:
        # 1. Get app-only token via Client Credentials Flow
        msal_app = _build_msal_app()
        result = msal_app.acquire_token_for_client(
            scopes=["https://graph.microsoft.com/.default"]
        )
        
        if "access_token" not in result:
            print(f"[AD-SYNC] Failed to get app token: {result.get('error_description', 'unknown')}")
            return
        
        token = result["access_token"]
        
        # 2. Fetch user data from Graph API
        headers = {"Authorization": f"Bearer {token}"}
        graph_url = f"https://graph.microsoft.com/v1.0/users/{user.ad_oid}?$select=displayName,mail,employeeId,department,jobTitle,officeLocation"
        resp = requests.get(graph_url, headers=headers, timeout=10)
        
        if resp.status_code != 200:
            print(f"[AD-SYNC] Graph API error {resp.status_code} for user {user.employee_id}")
            # Update last_ad_sync anyway to prevent hammering on errors
            user.last_ad_sync = datetime.now()
            db.session.commit()
            return
        
        data = resp.json()
        
        # 3. Cross-validate: AD's employeeId must match our record
        #    If mismatched, the ad_oid was linked to the wrong user → unlink it!
        ad_employee_id = data.get('employeeId')
        if ad_employee_id and user.employee_id != ad_employee_id:
            print(f"[AD-SYNC] ⚠️ MISMATCH DETECTED: user record {user.employee_id} "
                  f"has ad_oid linked to AD employee {ad_employee_id}. "
                  f"Unlinking ad_oid to prevent name-swap!")
            user.ad_oid = None
            user.last_ad_sync = datetime.now()
            db.session.commit()
            return  # Stop sync — do NOT overwrite any fields
        
        # 4. Update fields if changed
        changed = False
        
        name = data.get('displayName')
        if name and name != user.name:
            user.name = name
            changed = True
        
        email = data.get('mail')
        if email and email != user.email:
            user.email = email
            changed = True
        
        department = data.get('department')
        if department:
            department = department[:50]
            if department != user.department:
                user.department = department
                changed = True
        
        job_title = data.get('jobTitle')
        if job_title:
            job_title = job_title[:100]
            if job_title != user.job_title:
                user.job_title = job_title
                changed = True
        
        office_location = data.get('officeLocation')
        if office_location:
            office_location = office_location[:100]
            if office_location != user.office_location:
                user.office_location = office_location
                changed = True
        
        employee_id = data.get('employeeId')
        if employee_id and user.employee_id != employee_id and user.employee_id.startswith('ONEID_'):
            user.employee_id = employee_id
            changed = True
        
        # 4. Update sync timestamp
        user.last_ad_sync = datetime.now()
        db.session.commit()
        
        if changed:
            print(f"[AD-SYNC] Updated user {user.employee_id}: name={name}, dept={department}, title={job_title}")
    
    except Exception as e:
        print(f"[AD-SYNC] Exception for user {user.employee_id}: {e}")
        # Still update last_ad_sync to avoid retrying on every request
        try:
            user.last_ad_sync = datetime.now()
            db.session.commit()
        except Exception:
            db.session.rollback()


def _sso_find_or_create_user(ad_oid=None, oneid_id=None, email=None,
                              employee_id=None, name=None,
                              department=None, job_title=None,
                              office_location=None):
    """
    Centralized user lookup & creation for SSO login (MS AD / OneID).
    
    Implements comprehensive cross-validation to prevent name-swap bugs:
    1. Primary lookup by SSO provider ID (ad_oid or oneid_id)
    2. Cross-validate employee_id against matched record
    3. Fallback lookup by email → cross-validate
    4. Fallback lookup by employee_id → most accurate
    5. Clear stale SSO links from OTHER users before linking
    6. NEVER overwrite user.name during login
    """
    user = None
    provider = 'msad' if ad_oid else 'oneid'
    sso_id = ad_oid or oneid_id
    
    # ──────────────────────────────────────────────
    # Step 1: Lookup by SSO Provider ID (most direct)
    # ──────────────────────────────────────────────
    if ad_oid:
        user = User.query.filter_by(ad_oid=ad_oid).first()
    elif oneid_id:
        user = User.query.filter_by(oneid_account_id=oneid_id).first()
    
    # Cross-validate: if found by SSO ID, verify employee_id matches
    if user and employee_id and user.employee_id != employee_id:
        print(f"[SSO-GUARD] ⚠️ {provider} ID matched user {user.employee_id} "
              f"but provider says employeeId={employee_id}. Unlinking stale SSO ID.")
        log_action('sso.guard.unlink_mismatch', 'User', user.id, {
            'provider': provider,
            'sso_id': sso_id,
            'db_employee_id': user.employee_id,
            'ad_employee_id': employee_id,
            'action': 'unlinked_stale_sso_id'
        })
        if ad_oid:
            user.ad_oid = None
        else:
            user.oneid_account_id = None
        db.session.commit()
        user = None  # Force re-lookup by employee_id
    
    # ──────────────────────────────────────────────
    # Step 2: Fallback lookup by Email (with cross-validation)
    # ──────────────────────────────────────────────
    if not user and email:
        user = User.query.filter_by(email=email).first()
        # Cross-validate: if provider gives employee_id, it MUST match
        if user and employee_id and user.employee_id != employee_id:
            print(f"[SSO-GUARD] ⚠️ Email {email} matched user {user.employee_id} "
                  f"but {provider} says employeeId={employee_id}. Skipping email match.")
            log_action('sso.guard.email_mismatch', 'User', user.id, {
                'provider': provider,
                'email': email,
                'db_employee_id': user.employee_id,
                'ad_employee_id': employee_id,
                'action': 'skipped_email_match'
            })
            user = None  # Refuse to link — would cause name-swap
    
    # ──────────────────────────────────────────────
    # Step 3: Fallback lookup by Employee ID (most accurate)
    # ──────────────────────────────────────────────
    if not user and employee_id:
        user = User.query.filter_by(employee_id=employee_id).first()
    
    # ──────────────────────────────────────────────
    # Step 4: Update or Create
    # ──────────────────────────────────────────────
    if user:
        # 4a. Link SSO ID — only if employee_id matches (prevents cross-linking)
        if ad_oid and not user.ad_oid:
            if not employee_id or user.employee_id == employee_id:
                # Safety: clear this ad_oid from ANY other user first
                other = User.query.filter(User.ad_oid == ad_oid, User.id != user.id).first()
                if other:
                    print(f"[SSO-GUARD] Clearing stale ad_oid from user {other.employee_id} "
                          f"(now belongs to {user.employee_id})")
                    other.ad_oid = None
                user.ad_oid = ad_oid
                print(f"[SSO] Linked ad_oid for user {user.employee_id}")
            else:
                print(f"[SSO-GUARD] ⚠️ Refusing to link ad_oid for user {user.employee_id} "
                      f"(AD says employeeId={employee_id})")
        
        if oneid_id and not user.oneid_account_id:
            if not employee_id or user.employee_id == employee_id:
                # Safety: clear this oneid_id from ANY other user first
                other = User.query.filter(User.oneid_account_id == oneid_id, User.id != user.id).first()
                if other:
                    print(f"[SSO-GUARD] Clearing stale oneid_id from user {other.employee_id} "
                          f"(now belongs to {user.employee_id})")
                    other.oneid_account_id = None
                user.oneid_account_id = oneid_id
                print(f"[SSO] Linked oneid_account_id for user {user.employee_id}")
            else:
                print(f"[SSO-GUARD] ⚠️ Refusing to link oneid_id for user {user.employee_id} "
                      f"(provider says employeeId={employee_id})")
        
        # Update email if missing
        if not user.email and email:
            user.email = email
        
        # NEVER overwrite name during login to prevent name-swap bugs
        # Name updates happen only via AD Sync (which has cross-validation)
        
        # Update Employee ID only if still using ONEID_ prefix and we got a real code
        if employee_id and user.employee_id != employee_id and user.employee_id.startswith('ONEID_'):
            user.employee_id = employee_id
        
        # Update metadata fields from provider
        if department and user.department != department:
            user.department = department
        if job_title and getattr(user, 'job_title', None) != job_title:
            user.job_title = job_title
        if office_location and getattr(user, 'office_location', None) != office_location:
            user.office_location = office_location
        
        # Auto-translate name to Thai if not set
        if not user.thai_name and user.name:
            user.thai_name = translate_name_to_thai(user.name)
        
        db.session.commit()
    else:
        # 4b. Create New User
        if not employee_id:
            if email and '@' in email:
                employee_id = email.split('@')[0]
            else:
                employee_id = f"SSO_{str(sso_id)[:12]}"
        
        import secrets
        random_pw = secrets.token_urlsafe(16)
        hashed_pw = bcrypt.generate_password_hash(random_pw).decode('utf-8')
        
        user = User(
            employee_id=employee_id,
            name=name or 'SSO User',
            email=email,
            ad_oid=ad_oid,
            oneid_account_id=oneid_id,
            password_hash=hashed_pw,
            role='user',
            department=department or 'General',
            job_title=job_title,
            office_location=office_location
        )
        db.session.add(user)
        db.session.commit()
        
        # Auto-translate name to Thai for new user
        if not user.thai_name and user.name:
            user.thai_name = translate_name_to_thai(user.name)
            db.session.commit()
        
        log_action('sso.user_created', 'User', user.id, {
            'provider': provider,
            'employee_id': employee_id,
            'email': email,
            'name': name
        })
        print(f"[SSO] Created new user: {employee_id} via {provider}")
    
    return user


@auth.route('/login/oneid')
def login_oneid():
    """Redirect user to OneID login page (OAuth2 Authorization Code flow)."""
    client_id = current_app.config['ONEID_CLIENT_ID']
    base_url = current_app.config['ONEID_BASE_URL']
    redirect_url = current_app.config['ONEID_REDIRECT_URL']
    
    if not client_id:
        flash('OneID Client ID is not configured', 'danger')
        return redirect(url_for('auth.login', fallback=1))

    # OneID authorize URL format (from official SDK: get_login_link)
    # https://one.th/api/oauth/getcode?client_id=...&response_type=code&scope=
    import urllib.parse
    params = {
        'client_id': client_id,
        'response_type': 'code',
        'scope': '',
    }
    # Add redirect_url if needed by OneID
    if redirect_url:
        params['redirect_url'] = redirect_url
    
    auth_url = f"{base_url}/api/oauth/getcode?{urllib.parse.urlencode(params)}"
    _store_login_next()
    return redirect(auth_url)

@auth.route('/login/oneid/callback')
def authorized_oneid():
    """Handle OneID OAuth2 callback - exchange code for token & get profile."""
    code = request.args.get('code')
    if not code:
        flash('OneID login failed or cancelled', 'danger')
        return redirect(url_for('auth.login', fallback=1))
    
    base_url = current_app.config['ONEID_BASE_URL']
    client_id = current_app.config['ONEID_CLIENT_ID']
    client_secret = current_app.config['ONEID_CLIENT_SECRET']
    redirect_url = current_app.config['ONEID_REDIRECT_URL']
    
    try:
        # Step 1: Exchange authorization code for access token
        # SDK uses: POST /oauth/token with JSON body
        token_url = f"{base_url}/oauth/token"
        token_data = {
            'grant_type': 'authorization_code',
            'client_id': client_id,
            'client_secret': client_secret,
            'redirect_url': redirect_url,
            'code': code,
            'scope': '',
        }
        
        token_headers = {
            'Content-Type': 'application/json',
        }
        
        token_resp = requests.post(token_url, json=token_data, headers=token_headers, timeout=20)
        token_json = token_resp.json()

        if token_json.get('result') != 'Success' and 'access_token' not in token_json:
            error_msg = token_json.get('errorMessage', token_resp.text)
            print(f"[ERROR] OneID Token Error: {error_msg}")
            flash(f'Failed to get access token from OneID: {error_msg}', 'danger')
            return redirect(url_for('auth.login', fallback=1))
        
        access_token = token_json['access_token']
        account_id = token_json.get('account_id')  # OneID returns account_id in token response
        
        # Step 2: Get user profile
        # SDK uses: GET /api/account with Authorization: Bearer header
        profile_url = f"{base_url}/api/account"
        profile_headers = {
            'Authorization': f'Bearer {access_token}',
        }
        
        profile_resp = requests.get(profile_url, headers=profile_headers, timeout=20)
        profile_json = profile_resp.json()

        # Extract user information from profile
        # Profile fields: id, first_name_th, last_name_th, first_name_eng, last_name_eng,
        #                  thai_email, name_on_document_th, name_on_document_eng, etc.
        profile_id = profile_json.get('id') or account_id
        
        # Build name from profile
        first_name_th = profile_json.get('first_name_th') or ''
        last_name_th = profile_json.get('last_name_th') or ''
        name = f"{first_name_th} {last_name_th}".strip()
        
        if not name:
            # Fallback to name_on_document
            name = profile_json.get('name_on_document_th') or profile_json.get('name_on_document_eng')
        
        if not name:
            # Fallback to English name
            first_eng = profile_json.get('first_name_eng') or ''
            last_eng = profile_json.get('last_name_eng') or ''
            name = f"{first_eng} {last_eng}".strip()
        
        if not name:
            name = token_json.get('username', 'OneID User')
        
        # Get email
        email = profile_json.get('thai_email')
        if not email:
            # Check email array
            emails = profile_json.get('email', [])
            if emails and isinstance(emails, list) and len(emails) > 0:
                email = emails[0].get('email')
        
        # Validate Domain - ตรวจสอบกับรายการ Domain ที่อนุญาตในระบบ (ถ้าเปิดใช้งาน)
        domain_check_enabled = get_setting('domain_check_enabled', 'true')
        if domain_check_enabled == 'true':
            allowed_domains = [d.domain.lower() for d in AllowedDomain.query.filter_by(is_active=True).all()]
            email_domain = email.lower().split('@')[-1] if email and '@' in email else ''
            if not email or email_domain not in allowed_domains:
                domains_text = ', '.join([f'@{d}' for d in allowed_domains]) or 'ไม่มี Domain ที่อนุญาต'
                flash(f'ขออภัย ระบบอนุญาตเฉพาะบัญชี {domains_text} เท่านั้น', 'warning')
                return redirect(url_for('auth.login', fallback=1))
        
        # Step 2.5: Get employee code from Business Account API
        employee_code = None
        try:
            ref_code = current_app.config.get('ONEID_REFCODE')
            if ref_code:
                biz_url = f"{base_url}/api/account/business/{ref_code}"
                biz_resp = requests.get(biz_url, headers=profile_headers, timeout=20)
                biz_json = biz_resp.json()
                employee_code = biz_json.get('reference_code') or biz_json.get('employee_code') or biz_json.get('ref_code')
        except Exception as biz_err:
            print(f"[WARN] OneID Business API error (non-fatal): {biz_err}")
        
        # Step 3: Find or Create User — using centralized cross-validated function
        user = _sso_find_or_create_user(
            oneid_id=profile_id, email=email, employee_id=employee_code, name=name
        )
        
        from flask import session as flask_session
        flask_session.permanent = True
        
        # Access Control Check
        allowed, msg = is_login_allowed(user)
        if not allowed:
            flash(msg, 'warning')
            return redirect(url_for('auth.login', fallback=1))

        login_user(user, remember=True)
        flask_session['login_time'] = datetime.now().timestamp()
        
        # Store SSO identity in session for runtime mismatch detection
        flask_session['sso_employee_id'] = employee_code
        flask_session['sso_provider'] = 'oneid'
        
        if user.force_reauth:
            user.force_reauth = False
            db.session.commit()
        _track_login(user, 'oneid')
        
        # Audit log for OneID login
        log_action('sso.login', 'User', user.id, {
            'method': 'oneid',
            'oneid_id': profile_id,
            'employee_id': employee_code,
            'email': email,
            'oneid_name': name
        })
        
        flash(f'เข้าสู่ระบบด้วย OneID สำเร็จ ยินดีต้อนรับ {user.name}', 'success')
        dest = _consume_login_next()
        return redirect(dest or url_for('main.index'))
        
    except Exception as e:
        print(f"[ERROR] OneID Callback Exception: {e}")
        traceback.print_exc()
        flash(f'OneID Login Error: {str(e)}', 'danger')
        return redirect(url_for('auth.login', fallback=1))


@auth.route('/login/sso')
def login_sso():
    # Force HTTPS for redirect URI if configured (or rely on ForceScriptName/ProxyFix)
    # Using _external=True with proper proxy middleware should work.
    redirect_uri = url_for('auth.authorized', _external=True)
    
    # [HOTFIX] Force '/scan' prefix if missing (for Nginx reverse proxy)
    if '/scan' not in redirect_uri and 'cook.co.th' in redirect_uri:
        redirect_uri = redirect_uri.replace('/login/callback', '/scan/login/callback')
    
    # 1. Build MSAL App
    msal_app = _build_msal_app()
    
    # 2. Generate Auth URL with CSRF state
    from flask import session as flask_session
    extra_params = {}
    _store_login_next()
    if flask_session.pop('force_reauth_flag', None):
        extra_params['prompt'] = 'login'  # Force MS to ask for credentials
    
    # Generate and store state for CSRF validation
    state = str(uuid.uuid4())
    flask_session['sso_state'] = state
    
    auth_url = msal_app.get_authorization_request_url(
        current_app.config['MS_SCOPE'],
        redirect_uri=redirect_uri,
        state=state,
        **extra_params
    )
    
    return redirect(auth_url)

@auth.route('/login/callback')
def authorized():
    from flask import session as flask_session
    
    # 0. Validate CSRF state
    returned_state = request.args.get('state')
    expected_state = flask_session.pop('sso_state', None)
    if not returned_state or returned_state != expected_state:
        print(f"[SSO-GUARD] ⚠️ State mismatch! expected={expected_state}, got={returned_state}")
        flash('การเข้าสู่ระบบไม่ถูกต้อง (CSRF check failed) กรุณาลองใหม่', 'danger')
        return redirect(url_for('auth.login', fallback=1))
    
    # 1. Get Code
    code = request.args.get('code')
    if not code:
        flash('การเข้าสู่ระบบถูกยกเลิกหรือไม่สำเร็จ', 'danger')
        return redirect(url_for('auth.login'))
        
    redirect_uri = url_for('auth.authorized', _external=True)
    
    # [HOTFIX] Force '/scan' prefix if missing (Match the one sent in login_sso)
    if '/scan' not in redirect_uri and 'cook.co.th' in redirect_uri:
        redirect_uri = redirect_uri.replace('/login/callback', '/scan/login/callback')
    
    # 2. Exchange Code for Token
    msal_app = _build_msal_app()
    result = msal_app.acquire_token_by_authorization_code(
        code,
        scopes=current_app.config['MS_SCOPE'],
        redirect_uri=redirect_uri
    )
    
    if "error" in result:
        flash(f"Login Failed: {result.get('error_description')}", 'danger')
        return redirect(url_for('auth.login'))
    
    # 3. Get User Info from Graph API
    token = result.get('access_token')
    headers = {'Authorization': 'Bearer ' + token}
    
    # Select specific fields including onPremisesSamAccountName as fallback
    graph_data = requests.get(
        'https://graph.microsoft.com/v1.0/me?$select=displayName,mail,employeeId,userPrincipalName,id,onPremisesSamAccountName,department,jobTitle,officeLocation,companyName,employeeType',
        headers=headers,
        timeout=20,
    ).json()
    
    if 'error' in graph_data:
         flash(f"Error getting user info: {graph_data.get('error')}", 'danger')
         return redirect(url_for('auth.login'))
         
    # 4. Process User Data
    email = graph_data.get('mail') or graph_data.get('userPrincipalName')
    
    # Try employeeId first, then onPremisesSamAccountName as fallback
    employee_id = graph_data.get('employeeId') or graph_data.get('onPremisesSamAccountName')
    print(f"[SSO-LOGIN] Employee ID from AD: {employee_id}, AD OID: {graph_data.get('id')}")
    
    name = graph_data.get('displayName')
    ad_oid = graph_data.get('id')
    department = graph_data.get('department')
    if department:
        department = department[:50]
    job_title = graph_data.get('jobTitle')
    if job_title:
        job_title = job_title[:100]
    office_location = graph_data.get('officeLocation')
    if office_location:
        office_location = office_location[:100]
    
    # Validate Domain - ตรวจสอบกับรายการ Domain ที่อนุญาตในระบบ (ถ้าเปิดใช้งาน)
    domain_check_enabled = get_setting('domain_check_enabled', 'true')
    if domain_check_enabled == 'true':
        allowed_domains = [d.domain.lower() for d in AllowedDomain.query.filter_by(is_active=True).all()]
        email_domain = email.lower().split('@')[-1] if email and '@' in email else ''
        if not email or email_domain not in allowed_domains:
            domains_text = ', '.join([f'@{d}' for d in allowed_domains]) or 'ไม่มี Domain ที่อนุญาต'
            flash(f'ขออภัย ระบบอนุญาตเฉพาะบัญชี {domains_text} เท่านั้น', 'warning')
            return redirect(url_for('auth.login'))
    
    # 5. Find or Create User — with comprehensive cross-validation
    user = _sso_find_or_create_user(
        ad_oid=ad_oid, email=email, employee_id=employee_id, name=name,
        department=department, job_title=job_title, office_location=office_location
    )
        
    # 6. Login
    flask_session.permanent = True
    
    # Access Control Check
    allowed, msg = is_login_allowed(user)
    if not allowed:
        flash(msg, 'warning')
        return redirect(url_for('auth.login', fallback=1))

    login_user(user, remember=True)
    flask_session['login_time'] = datetime.now().timestamp()
    
    # Store SSO identity in session for runtime mismatch detection
    flask_session['sso_employee_id'] = employee_id
    flask_session['sso_ad_oid'] = ad_oid
    
    # Clear force_reauth flag after successful login
    if user.force_reauth:
        user.force_reauth = False
        db.session.commit()
    _track_login(user, 'sso')
    
    # Audit log for SSO login
    log_action('sso.login', 'User', user.id, {
        'method': 'msad',
        'ad_oid': ad_oid,
        'employee_id': employee_id,
        'email': email,
        'ad_name': name
    })
    
    dest = _consume_login_next()
    return redirect(dest or url_for('main.index'))

@auth.route('/login', methods=['GET', 'POST'])
@limiter.limit("5 per minute", methods=["POST"])
def login():
    if current_user.is_authenticated:
        allowed, msg = is_login_allowed(current_user)
        if not allowed:
            logout_user()
            flash(msg, 'warning')
            return redirect(url_for('auth.login', fallback=1))
        dest = _consume_login_next() or _relative_redirect_path(request.args.get('next'))
        return redirect(dest or url_for('main.index'))
    
    sso_type = get_setting('sso_type', 'oneid')
    
    # Auto-redirect based on selected SSO unless fallback mode is requested
    # When SSO fails, it redirects back with ?fallback=1 to show the manual login page
    if request.method == 'GET' and not request.args.get('fallback'):
        if sso_type == 'oneid':
            auto_login = get_setting('auto_login_oneid', 'true')
            if auto_login == 'true':
                _store_login_next()
                return redirect(url_for('auth.login_oneid'))
        elif sso_type == 'msad':
            auto_login = get_setting('auto_login_msad', 'true')
            if auto_login == 'true':
                _store_login_next()
                return redirect(url_for('auth.login_sso'))
    
    if request.method == 'POST':
        employee_id = request.form.get('employee_id')
        password = request.form.get('password')
        
        user = User.query.filter_by(employee_id=employee_id).first()
        if user and bcrypt.check_password_hash(user.password_hash, password):
            from flask import session as flask_session
            flask_session.permanent = True
            
            # Access Control Check
            allowed, msg = is_login_allowed(user)
            if not allowed:
                flash(msg, 'warning')
                return redirect(url_for('auth.login', fallback=1))

            login_user(user, remember=True)
            flask_session['login_time'] = datetime.now().timestamp()
            # Auto-translate name to Thai if not set
            if not user.thai_name and user.name:
                user.thai_name = translate_name_to_thai(user.name)
            if user.force_reauth:
                user.force_reauth = False
            db.session.commit()
            _track_login(user, 'manual')
            next_page = _consume_login_next() or _relative_redirect_path(request.args.get('next'))
            if next_page:
                return redirect(next_page)
            return redirect(url_for('main.index'))
        else:
            flash_t('flash.login_fail', 'danger')
            
    employee_count = User.query.count()
    
    # System status announcements for login page
    announcements = []
    oil_status = get_setting('oil_status', 'normal')
    car_status = get_setting('car_status', 'normal')
    
    if oil_status == 'maintenance':
        announcements.append({
            'type': 'warning',
            'icon': 'fas fa-wine-bottle',
            'title': 'สวัสดิการน้ำมัน',
            'message': get_setting('oil_maintenance_message', 'ระบบปิดปรับปรุงชั่วคราว')
        })
    if car_status == 'maintenance':
        announcements.append({
            'type': 'warning',
            'icon': 'fas fa-car-side',
            'title': 'จองรถบริษัท',
            'message': get_setting('car_maintenance_message', 'ระบบปิดปรับปรุงชั่วคราว')
        })
    
    return render_template('login.html', sso_type=sso_type, 
                          employee_count=employee_count,
                          announcements=announcements)

@auth.route('/logout')
def logout():
    logout_user()
    return redirect(url_for('auth.login', fallback=1))

# --- Force Logoff API ---
@admin.route('/api/force-logoff/<int:user_id>', methods=['POST'])
@login_required
def force_logoff_user(user_id):
    """Force logoff a single user (soft or force mode)."""
    if not current_user.is_superadmin:
        return jsonify({'success': False, 'message': 'ไม่มีสิทธิ์'}), 403
    
    user = User.query.get_or_404(user_id)
    if user.id == current_user.id:
        return jsonify({'success': False, 'message': 'ไม่สามารถ logoff ตัวเองได้'}), 400
    
    data = request.get_json() or {}
    mode = data.get('mode', 'soft')  # 'soft' or 'force'
    
    user.force_logout_at = datetime.now()
    user.force_reauth = (mode == 'force')
    db.session.commit()
    
    mode_label = 'Force Logoff (ต้อง login ใหม่)' if mode == 'force' else 'Soft Logoff'
    return jsonify({'success': True, 'message': f'{mode_label}: {user.name} สำเร็จ'})


@admin.route('/api/force-logoff-all', methods=['POST'])
@login_required
def force_logoff_all():
    """Force logoff all users except current admin."""
    if not current_user.is_superadmin:
        return jsonify({'success': False, 'message': 'ไม่มีสิทธิ์'}), 403
    
    data = request.get_json() or {}
    mode = data.get('mode', 'soft')
    
    now = datetime.now()
    users = User.query.filter(User.id != current_user.id).all()
    count = 0
    for u in users:
        u.force_logout_at = now
        u.force_reauth = (mode == 'force')
        count += 1
    db.session.commit()
    
    mode_label = 'Force Logoff' if mode == 'force' else 'Soft Logoff'
    return jsonify({'success': True, 'message': f'{mode_label}: ทั้งหมด {count} คน สำเร็จ'})


# --- User Management Routes ---
@admin.route('/users')
@login_required
# @admin_required # Custom decorator not implemented yet, rely on check inside function or implement it
def manage_users():
    if not current_user.is_superadmin: return redirect(url_for('main.index'))
    
    # Fetch distinct departments from the database
    db_departments = db.session.query(User.department).filter(User.department.isnot(None), User.department != '').distinct().all()
    dynamic_departments = sorted([dept[0] for dept in db_departments])
    if 'General' not in dynamic_departments:
        dynamic_departments.append('General')
    
    # Filter by department if specified
    dept_filter = request.args.get('department', '')
    if dept_filter and dept_filter in dynamic_departments:
        users = User.query.filter_by(department=dept_filter).all()
    else:
        users = User.query.all()

    # Summary stats
    total_users = len(users)
    total_admins = sum(1 for u in users if u.role in ('admin', 'superadmin'))
    total_departments = len(dynamic_departments)
    role_counts = {
        'superadmin': sum(1 for u in users if u.role == 'superadmin'),
        'admin': sum(1 for u in users if u.role == 'admin'),
        'user': sum(1 for u in users if u.role == 'user'),
    }

    from app.uniform_catalog import job_profile_for_user
    uniform_profiles = {u.id: job_profile_for_user(u) for u in users}
    org_rules = UniformOrgRule.query.order_by(UniformOrgRule.org_unit_l3).all()

    return render_template('admin_users.html', users=users, departments=dynamic_departments,
                         current_dept=dept_filter, total_users=total_users,
                         total_admins=total_admins, total_departments=total_departments,
                         role_counts=role_counts,
                         org_rules=org_rules,
                         uniform_profiles=uniform_profiles,
                         kaizen_reviewers=User.query.filter(
                             User.is_active.is_(True),
                             db.or_(User.can_review_kaizen.is_(True), User.role == 'superadmin')
                         ).order_by(User.name).all())

@admin.route('/users/export')
@login_required
def export_users():
    if not current_user.is_superadmin: return redirect(url_for('main.index'))
    
    # Filter by department if specified
    dept_filter = request.args.get('department', '')
    if dept_filter:
        users = User.query.filter_by(department=dept_filter).all()
    else:
        users = User.query.all()
        
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Users"
    
    from app.uniform_catalog import job_profile_for_user
    headers = ['รหัสพนักงาน', 'ชื่อ', 'อีเมล', 'แผนก', 'สำนักงาน (AD Office)', 'หน่วยงานที่ 3', 'ชุดยูนิฟอร์ม', 'ระดับสิทธิ์']
    ws.append(headers)
    
    # Style headers
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.alignment = Alignment(horizontal='center')
        
    for user in users:
        role_map = {'superadmin': 'Super Admin', 'admin': 'Admin', 'user': 'ผู้ใช้งานทั่วไป'}
        role_label = role_map.get(user.role, user.role)
        if user.role == 'admin':
            perms = []
            if user.can_manage_oil: perms.append('เบิกน้ำมัน')
            if user.can_manage_car: perms.append('ระบบรถ')
            if user.can_manage_lms: perms.append('LMS')
            if user.can_manage_kaizen: perms.append('Kaizen')
            if user.can_manage_ai: perms.append('AI Chat')
            if getattr(user, 'can_manage_uniform', False): perms.append('ชุดยูนิฟอร์ม')
            if getattr(user, 'can_manage_skill', False): perms.append('Skill Matrix')
            if getattr(user, 'can_manage_recruit', False): perms.append('Recruit')
            if perms:
                role_label += f" ({', '.join(perms)})"
        
        uniform_profile = job_profile_for_user(user)
        ws.append([
            user.employee_id,
            user.name,
            user.email or '-',
            user.department,
            user.office_location or '-',
            user.org_unit_l3 or '-',
            uniform_profile.get('track') or '-',
            role_label
        ])
        
    # Auto-adjust column widths
    for col in ws.columns:
        max_length = 0
        column = col[0].column_letter # Get the column name
        for cell in col:
            try:
                if cell.value and len(str(cell.value)) > max_length:
                    max_length = len(str(cell.value))
            except:
                pass
        adjusted_width = (max_length + 2)
        # Check against a max width to prevent super wide cols
        ws.column_dimensions[column].width = min(adjusted_width, 50)

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)
    
    filename = f"users_export_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    if dept_filter:
        filename = f"users_export_{dept_filter}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
        
    return send_file(output, as_attachment=True, download_name=filename, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

@admin.route('/users/add', methods=['POST'])
@login_required
def add_user():
    if not current_user.is_superadmin: return redirect(url_for('main.index'))
    employee_id = request.form.get('employee_id')
    name = request.form.get('name')
    password = request.form.get('password')
    role = request.form.get('role')
    department = request.form.get('department', 'General')
    
    if User.query.filter_by(employee_id=employee_id).first():
        flash('รหัสพนักงานนี้มีอยู่ในระบบแล้ว', 'danger')
        return redirect(url_for('admin.manage_users'))
    
    user_email = request.form.get('email')
    
    # Process permissions
    can_manage_oil = request.form.get('can_manage_oil') == 'true' if role == 'admin' else False
    can_manage_car = request.form.get('can_manage_car') == 'true' if role == 'admin' else False
    can_manage_lms = request.form.get('can_manage_lms') == 'true' if role == 'admin' else False
    can_manage_kaizen = request.form.get('can_manage_kaizen') == 'true' if role == 'admin' else False
    can_manage_ai = request.form.get('can_manage_ai') == 'true' if role == 'admin' else False
    can_manage_uniform = request.form.get('can_manage_uniform') == 'true' if role == 'admin' else False
    can_manage_skill = request.form.get('can_manage_skill') == 'true' if role == 'admin' else False
    wanted_eid = (employee_id or '').strip().lower()
    if wanted_eid in ('admin', '0949') and not current_user.is_recruit_owner:
        flash('รหัส admin และ 0949 สงวนเป็นผู้ดูแลสูงสุดของระบบรับสมัคร มีเพียงสองบัญชีนี้ที่กำหนดได้', 'danger')
        return redirect(url_for('admin.manage_users'))
    can_manage_recruit = (
        request.form.get('can_manage_recruit') == 'true'
        and role == 'admin'
        and current_user.is_recruit_owner
        and wanted_eid not in ('admin', '0949')
    )
    can_review_kaizen = request.form.get('can_review_kaizen') == 'true'
    kaizen_supervisor_id = request.form.get('kaizen_supervisor_id', type=int) or None

    from app.uniform_org import assign_user_uniform
    
    hashed_pw = bcrypt.generate_password_hash(password).decode('utf-8')
    new_user = User(
        employee_id=employee_id, 
        name=name, 
        thai_name=request.form.get('thai_name') or translate_name_to_thai(name),
        email=user_email or None, 
        password_hash=hashed_pw, 
        role=role, 
        department=department,
        can_manage_oil=can_manage_oil,
        can_manage_car=can_manage_car,
        can_manage_lms=can_manage_lms,
        can_manage_kaizen=can_manage_kaizen,
        can_manage_ai=can_manage_ai,
        can_manage_uniform=can_manage_uniform,
        can_manage_skill=can_manage_skill,
        can_manage_recruit=can_manage_recruit,
        can_review_kaizen=can_review_kaizen,
        kaizen_supervisor_id=kaizen_supervisor_id,
    )
    try:
        assign_user_uniform(
            new_user,
            request.form.get('org_unit_l3'),
            request.form.get('uniform_group_override'),
        )
    except ValueError as exc:
        flash(str(exc), 'danger')
        return redirect(url_for('admin.manage_users'))
    db.session.add(new_user)
    db.session.commit()
    log_action('user.create', 'User', new_user.id, {'employee_id': employee_id, 'name': name, 'role': role, 'department': department})
    flash('เพิ่มผู้ใช้เรียบร้อยแล้ว', 'success')
    return redirect(url_for('admin.manage_users'))

@admin.route('/api/batch-translate-names', methods=['POST'])
@login_required
def batch_translate_names():
    """Batch translate all users without thai_name."""
    if not current_user.is_superadmin:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403
    
    users = User.query.filter(
        (User.thai_name.is_(None)) | (User.thai_name == '')
    ).all()
    
    translated = 0
    errors = 0
    for user in users:
        if user.name:
            result = translate_name_to_thai(user.name)
            if result:
                user.thai_name = result
                translated += 1
            else:
                errors += 1
    
    db.session.commit()
    return jsonify({
        'success': True,
        'translated': translated,
        'errors': errors,
        'total': len(users)
    })

@admin.route('/users/delete/<int:user_id>', methods=['POST'])
@login_required
def delete_user(user_id):
    if not current_user.is_superadmin: return redirect(url_for('main.index'))
    user = User.query.get_or_404(user_id)
    if user.is_recruit_owner:
        flash('ไม่สามารถลบบัญชีผู้ดูแลสูงสุดของระบบรับสมัคร (admin และ 0949)', 'danger')
    else:
        user_name = user.name
        user_eid = user.employee_id
        
        # Expunge from ORM to prevent cascade
        db.session.expunge(user)
        
        from sqlalchemy import text
        try:
            # Disable FK checks, delete user + all orphaned refs, re-enable
            db.session.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
            db.session.execute(text("DELETE FROM users WHERE id = :uid"), {'uid': user_id})
            db.session.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
            db.session.commit()
            log_action('user.delete', 'User', user_id, {'name': user_name, 'employee_id': user_eid})
            flash('ลบผู้ใช้เรียบร้อยแล้ว', 'success')
        except Exception as e:
            db.session.rollback()
            db.session.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
            flash(f'ลบผู้ใช้ไม่สำเร็จ: {str(e)}', 'danger')
    return redirect(url_for('admin.manage_users'))

@admin.route('/users/edit/<int:user_id>', methods=['POST'])
@login_required
def edit_user(user_id):
    if not current_user.is_superadmin: return redirect(url_for('main.index'))
    user = User.query.get_or_404(user_id)
    
    # Update Fields
    wanted_eid = (request.form.get('employee_id') or '').strip()
    current_eid = (user.employee_id or '').strip()
    if user.is_recruit_owner and not current_user.is_recruit_owner:
        wanted_eid = current_eid
    elif wanted_eid.lower() in ('admin', '0949') and wanted_eid.lower() != current_eid.lower():
        flash('รหัส admin และ 0949 เป็นผู้ดูแลสูงสุดของระบบรับสมัคร ย้ายให้บัญชีอื่นไม่ได้', 'danger')
        wanted_eid = current_eid
    elif user.is_recruit_owner and wanted_eid.lower() != current_eid.lower():
        flash('รหัสผู้ดูแลสูงสุดของระบบรับสมัครเปลี่ยนไม่ได้', 'danger')
        wanted_eid = current_eid
    user.employee_id = wanted_eid
    user.name = request.form.get('name')
    user.thai_name = request.form.get('thai_name') or translate_name_to_thai(user.name)
    user.email = request.form.get('email') or None
    
    # Do not let superadmins demote themselves
    if not (current_user.id == user.id and user.role == 'superadmin'):
        user.role = request.form.get('role')
        user.can_manage_oil = request.form.get('can_manage_oil') == 'true' if user.role == 'admin' else False
        user.can_manage_car = request.form.get('can_manage_car') == 'true' if user.role == 'admin' else False
        user.can_manage_lms = request.form.get('can_manage_lms') == 'true' if user.role == 'admin' else False
        user.can_manage_kaizen = request.form.get('can_manage_kaizen') == 'true' if user.role == 'admin' else False
        user.can_manage_ai = request.form.get('can_manage_ai') == 'true' if user.role == 'admin' else False
        user.can_manage_uniform = request.form.get('can_manage_uniform') == 'true' if user.role == 'admin' else False
        user.can_manage_skill = request.form.get('can_manage_skill') == 'true' if user.role == 'admin' else False
        if current_user.is_recruit_owner and user.role == 'admin' and not user.is_recruit_owner:
            user.can_manage_recruit = request.form.get('can_manage_recruit') == 'true'
        
    user.can_review_kaizen = request.form.get('can_review_kaizen') == 'true'
    sup_id = request.form.get('kaizen_supervisor_id', type=int) or None
    if sup_id == user.id:
        sup_id = None
    user.kaizen_supervisor_id = sup_id
        
    user.department = request.form.get('department', 'General')

    from app.uniform_org import assign_user_uniform
    try:
        assign_user_uniform(
            user,
            request.form.get('org_unit_l3'),
            request.form.get('uniform_group_override'),
        )
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), 'danger')
        return redirect(url_for('admin.manage_users'))
    
    # Check if password change is requested
    password = request.form.get('password')
    if password:
        user.password_hash = bcrypt.generate_password_hash(password).decode('utf-8')
        
    try:
        db.session.commit()
        log_action('user.edit', 'User', user_id, {'name': user.name, 'employee_id': user.employee_id, 'role': user.role, 'department': user.department})
        flash('อัปเดตข้อมูลผู้ใช้เรียบร้อยแล้ว', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'เกิดข้อผิดพลาดในการอัปเดตข้อมูลผู้ใช้: {e}', 'danger')
        
    return redirect(url_for('admin.manage_users'))

# --- Period Management Routes ---
@admin.route('/periods')
@login_required
def manage_periods():
    if not current_user.has_oil_access: return redirect(url_for('main.index'))
    periods = OilPeriod.query.order_by(OilPeriod.start_date.desc()).all()
    return render_template('admin_periods.html', periods=periods)

@admin.route('/periods/delete/<int:period_id>', methods=['POST'])
@login_required
def delete_period(period_id):
    if not current_user.has_oil_access: return redirect(url_for('main.index'))
    period = OilPeriod.query.get_or_404(period_id)
    period_title = period.title
    db.session.delete(period)
    db.session.commit()
    log_action('period.delete', 'Period', period_id, {'title': period_title})
    flash('ลบรอบการเบิกเรียบร้อยแล้ว', 'success')
    return redirect(url_for('admin.manage_periods'))

@admin.route('/periods/edit/<int:period_id>', methods=['POST'])
@login_required
def edit_period(period_id):
    if not current_user.has_oil_access: return redirect(url_for('main.index'))
    period = OilPeriod.query.get_or_404(period_id)
    period.title = request.form.get('title')
    period.start_date = datetime.strptime(request.form.get('start_date'), '%Y-%m-%d').date()
    period.end_date = datetime.strptime(request.form.get('end_date'), '%Y-%m-%d').date()
    db.session.commit()
    log_action('period.edit', 'Period', period_id, {'title': period.title})
    flash('อัปเดตรอบการเบิกเรียบร้อยแล้ว', 'success')
    return redirect(url_for('admin.manage_periods'))

@admin.route('/users/<int:user_id>/history')
@login_required
def user_history(user_id):
    if not current_user.has_oil_access: return redirect(url_for('main.index'))
    user = User.query.get_or_404(user_id)
    history = TransactionLog.query.filter_by(user_id=user.id).order_by(TransactionLog.timestamp.desc()).all()
    return render_template('admin_user_history.html', user=user, history=history)

# --- System Settings Routes ---
@admin.route('/admin/settings')
@login_required
def system_settings():
    if not current_user.is_superadmin: return redirect(url_for('main.index'))
    
    sso_type = get_setting('sso_type', 'oneid')
    auto_login = get_setting('auto_login_oneid', 'true')
    auto_login_msad = get_setting('auto_login_msad', 'false')
    domain_check = get_setting('domain_check_enabled', 'true')
    domains = AllowedDomain.query.order_by(AllowedDomain.created_at.desc()).all()
    
    oil_status = get_setting('oil_status', 'normal')
    oil_maintenance_message = get_setting('oil_maintenance_message', '')
    car_status = get_setting('car_status', 'normal')
    car_maintenance_message = get_setting('car_maintenance_message', '')
    lms_status = get_setting('lms_status', 'normal')
    lms_maintenance_message = get_setting('lms_maintenance_message', '')
    oil_sales_status = get_setting('oil_sales_status', 'normal')
    oil_sales_maintenance_message = get_setting('oil_sales_maintenance_message', '')
    kaizen_status = get_setting('kaizen_status', 'normal')
    kaizen_maintenance_message = get_setting('kaizen_maintenance_message', '')
    uniform_status = get_setting('uniform_status', 'normal')
    uniform_maintenance_message = get_setting('uniform_maintenance_message', '')
    skill_status = get_setting('skill_status', 'normal')
    skill_maintenance_message = get_setting('skill_maintenance_message', '')
    recruit_status = get_setting('recruit_status', 'normal')
    recruit_maintenance_message = get_setting('recruit_maintenance_message', '')
    
    # Access Control Settings
    access_range_enabled = get_setting('access_range_enabled', 'false') == 'true'
    access_range_start = get_setting('access_range_start', '')
    access_range_end = get_setting('access_range_end', '')
    access_bypass_ids = get_setting('access_bypass_ids', '')

    from app.kaizen_branding import get_kaizen_branding, SPARK_ITEMS, DEFAULT_APP_NAME, DEFAULT_TAGLINE, DEFAULT_LOGO_PATH
    from app.portal_branding import get_portal_branding_list
    kaizen_branding = get_kaizen_branding()
    portal_brand_apps = get_portal_branding_list()

    return render_template('admin_settings.html',
                         sso_type=sso_type,
                         auto_login_oneid=(auto_login == 'true'),
                         auto_login_msad=(auto_login_msad == 'true'),
                         domain_check_enabled=(domain_check == 'true'),
                         domains=domains,
                         oil_status=oil_status,
                         oil_maintenance_message=oil_maintenance_message,
                         car_status=car_status,
                         car_maintenance_message=car_maintenance_message,
                         lms_status=lms_status,
                         lms_maintenance_message=lms_maintenance_message,
                         oil_sales_status=oil_sales_status,
                         oil_sales_maintenance_message=oil_sales_maintenance_message,
                         kaizen_status=kaizen_status,
                         kaizen_maintenance_message=kaizen_maintenance_message,
                         uniform_status=uniform_status,
                         uniform_maintenance_message=uniform_maintenance_message,
                         skill_status=skill_status,
                         skill_maintenance_message=skill_maintenance_message,
                         recruit_status=recruit_status,
                         recruit_maintenance_message=recruit_maintenance_message,
                         access_range_enabled=access_range_enabled,
                         access_range_start=access_range_start,
                         access_range_end=access_range_end,
                         access_bypass_ids=access_bypass_ids,
                         kaizen_branding=kaizen_branding,
                         portal_brand_apps=portal_brand_apps,
                         kaizen_spark_items=SPARK_ITEMS,
                         kaizen_default_app_name=DEFAULT_APP_NAME,
                         kaizen_default_tagline=DEFAULT_TAGLINE,
                         kaizen_default_logo_path=DEFAULT_LOGO_PATH)

@admin.route('/admin/settings/portal-branding/<app_id>', methods=['POST'])
@login_required
def update_portal_branding(app_id):
    if not current_user.is_superadmin:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403

    from app.portal_branding import PORTAL_APP_REGISTRY, save_portal_app_branding

    if app_id not in PORTAL_APP_REGISTRY:
        return jsonify({'success': False, 'message': 'ไม่พบแอป'}), 404

    data = request.get_json(silent=True) or {}
    ok, result = save_portal_app_branding(
        app_id,
        data.get('name'),
        desc=data.get('desc'),
        tagline=data.get('tagline'),
    )
    if not ok:
        return jsonify({'success': False, 'message': result}), 400

    log_action('setting.update_portal_branding', 'SystemSetting', None, {
        'app_id': app_id,
        'name': result['name'],
    })
    return jsonify({'success': True, 'branding': result})


@admin.route('/admin/settings/portal-logo/<app_id>', methods=['POST'])
@login_required
def upload_portal_logo(app_id):
    if not current_user.is_superadmin:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403

    from app.portal_branding import PORTAL_APP_REGISTRY, upload_portal_app_logo

    if app_id not in PORTAL_APP_REGISTRY:
        return jsonify({'success': False, 'message': 'ไม่พบแอป'}), 404

    ok, result, setting_id = upload_portal_app_logo(app_id, request.files.get('logo'))
    if not ok:
        return jsonify({'success': False, 'message': result}), 400

    log_action('setting.upload_portal_logo', 'SystemSetting', setting_id, {
        'app_id': app_id,
        'logo_path': result['logo_path'],
    })
    return jsonify({'success': True, 'branding': result})


@admin.route('/admin/settings/portal-logo/<app_id>/reset', methods=['POST'])
@login_required
def reset_portal_logo(app_id):
    if not current_user.is_superadmin:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403

    from app.portal_branding import PORTAL_APP_REGISTRY, reset_portal_app_logo

    if app_id not in PORTAL_APP_REGISTRY:
        return jsonify({'success': False, 'message': 'ไม่พบแอป'}), 404

    ok, result, setting_id = reset_portal_app_logo(app_id)
    if not ok:
        return jsonify({'success': False, 'message': result}), 400

    log_action('setting.reset_portal_logo', 'SystemSetting', setting_id, {
        'app_id': app_id,
        'logo_path': result['logo_path'],
    })
    return jsonify({'success': True, 'branding': result})


@admin.route('/admin/settings/kaizen-branding', methods=['POST'])
@login_required
def update_kaizen_branding():
    if not current_user.is_superadmin:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403

    data = request.get_json(silent=True) or {}
    from app.portal_branding import save_portal_app_branding

    ok, result = save_portal_app_branding(
        'kaizen',
        data.get('app_name') or data.get('name'),
        tagline=data.get('tagline'),
    )
    if not ok:
        return jsonify({'success': False, 'message': result}), 400

    log_action('setting.update_kaizen_branding', 'SystemSetting', None, {
        'app_name': result['name'],
        'tagline': result['tagline'],
    })
    return jsonify({
        'success': True,
        'app_name': result['name'],
        'tagline': result['tagline'],
        'branding': result,
    })


@admin.route('/admin/settings/kaizen-logo', methods=['POST'])
@login_required
def upload_kaizen_logo():
    if not current_user.is_superadmin:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403

    from app.portal_branding import upload_portal_app_logo

    ok, result, setting_id = upload_portal_app_logo('kaizen', request.files.get('logo'))
    if not ok:
        return jsonify({'success': False, 'message': result}), 400

    log_action('setting.upload_kaizen_logo', 'SystemSetting', setting_id, {'logo_path': result['logo_path']})
    return jsonify({
        'success': True,
        'logo_path': result['logo_path'],
        'logo_url': result['logo_url'],
        'branding': result,
    })


@admin.route('/admin/settings/kaizen-logo/reset', methods=['POST'])
@login_required
def reset_kaizen_logo():
    if not current_user.is_superadmin:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403

    from app.portal_branding import reset_portal_app_logo

    ok, result, setting_id = reset_portal_app_logo('kaizen')
    if not ok:
        return jsonify({'success': False, 'message': result}), 400

    log_action('setting.reset_kaizen_logo', 'SystemSetting', setting_id, {'logo_path': result['logo_path']})
    return jsonify({
        'success': True,
        'logo_path': result['logo_path'],
        'logo_url': result['logo_url'],
        'branding': result,
    })

@admin.route('/admin/settings/update-access-control', methods=['POST'])
@login_required
def update_access_control():
    if not current_user.is_superadmin:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403
        
    data = request.get_json()
    start = data.get('range_start', '')
    end = data.get('range_end', '')
    bypass = data.get('bypass_ids', '')
    
    # Update Start
    s_start = SystemSetting.query.filter_by(key='access_range_start').first()
    if not s_start:
        s_start = SystemSetting(key='access_range_start', value='')
        db.session.add(s_start)
    s_start.value = start
    s_start.updated_at = datetime.now()
    
    # Update End
    s_end = SystemSetting.query.filter_by(key='access_range_end').first()
    if not s_end:
        s_end = SystemSetting(key='access_range_end', value='')
        db.session.add(s_end)
    s_end.value = end
    s_end.updated_at = datetime.now()
    
    # Update Bypass List (Superadmin check is redundant here but safe)
    s_bypass = SystemSetting.query.filter_by(key='access_bypass_ids').first()
    if not s_bypass:
        s_bypass = SystemSetting(key='access_bypass_ids', value='')
        db.session.add(s_bypass)
    s_bypass.value = bypass
    s_bypass.updated_at = datetime.now()
    
    db.session.commit()
    log_action('setting.update_access_control', 'SystemSetting', None, {'range': f"{start}-{end}", 'bypass_count': len(bypass.split(','))})
    
    return jsonify({'success': True})

@admin.route('/admin/settings/toggle-access-range', methods=['POST'])
@login_required
def toggle_access_range():
    if not current_user.is_superadmin:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403
    
    setting = SystemSetting.query.filter_by(key='access_range_enabled').first()
    if not setting:
        setting = SystemSetting(key='access_range_enabled', value='false')
        db.session.add(setting)
    
    new_value = 'false' if setting.value == 'true' else 'true'
    setting.value = new_value
    setting.updated_at = datetime.now()
    db.session.commit()
    log_action('setting.toggle_access_range', 'SystemSetting', setting.id, {'new_value': new_value})
    
    return jsonify({'success': True, 'enabled': new_value == 'true'})

@admin.route('/admin/settings/update-system-status', methods=['POST'])
@login_required
def update_system_status():
    if not current_user.is_superadmin:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403
    
    data = request.get_json()
    app_key = data.get('app', '')  # 'oil' or 'car'
    new_status = data.get('status', 'normal')
    new_message = data.get('message', '')
    
    if app_key not in ('oil', 'car', 'lms', 'oil_sales', 'kaizen', 'uniform', 'skill', 'recruit'):
        return jsonify({'success': False, 'message': 'Invalid app'}), 400
    if new_status not in ('normal', 'maintenance', 'testing'):
        return jsonify({'success': False, 'message': 'Invalid status'}), 400
    
    status_key = f'{app_key}_status'
    msg_key = f'{app_key}_maintenance_message'
    
    # Update status
    setting = SystemSetting.query.filter_by(key=status_key).first()
    if not setting:
        setting = SystemSetting(key=status_key, value='normal')
        db.session.add(setting)
    setting.value = new_status
    setting.updated_at = datetime.now()
    
    # Update message
    msg_setting = SystemSetting.query.filter_by(key=msg_key).first()
    if not msg_setting:
        msg_setting = SystemSetting(key=msg_key, value='')
        db.session.add(msg_setting)
    msg_setting.value = new_message
    msg_setting.updated_at = datetime.now()
    
    db.session.commit()
    log_action('setting.update_app_status', 'SystemSetting', setting.id, {'app': app_key, 'status': new_status})
    
    return jsonify({'success': True, 'status': new_status, 'app': app_key})

@admin.route('/admin/settings/toggle-auto-login', methods=['POST'])
@login_required
def toggle_auto_login():
    if not current_user.is_superadmin:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403
    
    setting = SystemSetting.query.filter_by(key='auto_login_oneid').first()
    if not setting:
        setting = SystemSetting(key='auto_login_oneid', value='true')
        db.session.add(setting)
    
    # Toggle value
    new_value = 'false' if setting.value == 'true' else 'true'
    setting.value = new_value
    setting.updated_at = datetime.now()
    db.session.commit()
    log_action('setting.toggle_autologin', 'SystemSetting', setting.id, {'new_value': new_value})
    
    return jsonify({'success': True, 'enabled': new_value == 'true'})

@admin.route('/admin/settings/toggle-auto-login-msad', methods=['POST'])
@login_required
def toggle_auto_login_msad():
    if not current_user.is_superadmin:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403
    
    setting = SystemSetting.query.filter_by(key='auto_login_msad').first()
    if not setting:
        setting = SystemSetting(key='auto_login_msad', value='false') # default is false
        db.session.add(setting)
    
    # Toggle value
    new_value = 'false' if setting.value == 'true' else 'true'
    setting.value = new_value
    setting.updated_at = datetime.now()
    db.session.commit()
    log_action('setting.toggle_autologin_msad', 'SystemSetting', setting.id, {'new_value': new_value})
    
    return jsonify({'success': True, 'enabled': new_value == 'true'})

@admin.route('/admin/settings/update-sso-type', methods=['POST'])
@login_required
def update_sso_type():
    if not current_user.is_superadmin:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403
        
    data = request.get_json()
    new_type = data.get('sso_type')
    if new_type not in ['oneid', 'msad']:
        return jsonify({'success': False, 'message': 'ประเภท SSO ไม่ถูกต้อง'}), 400
        
    setting = SystemSetting.query.filter_by(key='sso_type').first()
    if not setting:
        setting = SystemSetting(key='sso_type', value='oneid')
        db.session.add(setting)
        
    setting.value = new_type
    setting.updated_at = datetime.now()
    db.session.commit()
    log_action('setting.update_sso_type', 'SystemSetting', setting.id, {'new_type': new_type})
    
    return jsonify({'success': True, 'sso_type': new_type})

@admin.route('/admin/settings/toggle-domain-check', methods=['POST'])
@login_required
def toggle_domain_check():
    if not current_user.is_superadmin:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403
    
    setting = SystemSetting.query.filter_by(key='domain_check_enabled').first()
    if not setting:
        setting = SystemSetting(key='domain_check_enabled', value='true')
        db.session.add(setting)
    
    # Toggle value
    new_value = 'false' if setting.value == 'true' else 'true'
    setting.value = new_value
    setting.updated_at = datetime.now()
    db.session.commit()
    log_action('setting.toggle_domain_check', 'SystemSetting', setting.id, {'new_value': new_value})
    
    return jsonify({'success': True, 'enabled': new_value == 'true'})

@admin.route('/admin/settings/domains/add', methods=['POST'])
@login_required
def add_domain():
    if not current_user.is_superadmin: return redirect(url_for('main.index'))
    
    domain = request.form.get('domain', '').strip().lower()
    
    # Clean up: remove @ prefix if user included it
    if domain.startswith('@'):
        domain = domain[1:]
    
    if not domain:
        flash('กรุณาระบุ Domain Email', 'danger')
        return redirect(url_for('admin.system_settings'))
    
    # Check duplicate
    existing = AllowedDomain.query.filter_by(domain=domain).first()
    if existing:
        flash(f'Domain @{domain} มีอยู่ในระบบแล้ว', 'warning')
        return redirect(url_for('admin.system_settings'))
    
    new_domain = AllowedDomain(domain=domain, is_active=True)
    db.session.add(new_domain)
    db.session.commit()
    log_action('domain.add', 'AllowedDomain', new_domain.id, {'domain': domain})
    
    flash(f'เพิ่ม Domain @{domain} เรียบร้อยแล้ว', 'success')
    return redirect(url_for('admin.system_settings'))

@admin.route('/admin/settings/domains/<int:domain_id>/toggle', methods=['POST'])
@login_required
def toggle_domain(domain_id):
    if not current_user.is_superadmin:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403
    
    domain = AllowedDomain.query.get_or_404(domain_id)
    domain.is_active = not domain.is_active
    db.session.commit()
    log_action('domain.toggle', 'AllowedDomain', domain_id, {'domain': domain.domain, 'is_active': domain.is_active})
    
    return jsonify({'success': True, 'is_active': domain.is_active, 'domain': domain.domain})

@admin.route('/admin/settings/domains/<int:domain_id>/delete', methods=['POST'])
@login_required
def delete_domain(domain_id):
    if not current_user.is_superadmin: return redirect(url_for('main.index'))
    
    domain = AllowedDomain.query.get_or_404(domain_id)
    domain_name = domain.domain
    db.session.delete(domain)
    db.session.commit()
    log_action('domain.delete', 'AllowedDomain', domain_id, {'domain': domain_name})
    
    flash(f'ลบ Domain @{domain_name} เรียบร้อยแล้ว', 'success')
    return redirect(url_for('admin.system_settings'))

@admin.route('/admin/exemptions')
@login_required
def manage_exemptions():
    if not current_user.has_oil_access: return redirect(url_for('main.index'))
    
    try:
        exemptions = SpecialExemption.query.order_by(SpecialExemption.approved_at.desc()).all()
        users = User.query.filter_by(role='user').order_by(User.name).all()
        periods = OilPeriod.query.order_by(OilPeriod.start_date.desc()).all()
        
        return render_template('admin_exemptions.html', 
                             exemptions=exemptions, 
                             users=users, 
                             periods=periods)
    except Exception as e:
        try:
            with open('app/error.log', 'a', encoding='utf-8') as f:
                f.write(f"\n[{datetime.now()}] Error in manage_exemptions:\n")
                f.write(traceback.format_exc())
                f.write("-" * 50 + "\n")
        except:
            pass # Fallback if logging fails
        raise e

@admin.route('/admin/exemptions/add', methods=['POST'])
@login_required
def add_exemption():
    if not current_user.has_oil_access: return redirect(url_for('main.index'))
    
    user_id = request.form.get('user_id')
    period_month = request.form.get('period_month')
    reason = request.form.get('reason')
    expires_at_str = request.form.get('expires_at')
    
    if not user_id or not period_month:
        flash('กรุณาเลือกพนักงานและเดือนที่ต้องการอนุมัติ', 'danger')
        return redirect(url_for('admin.manage_exemptions'))
    
    # Check if exemption already exists for this user and period
    existing = SpecialExemption.query.filter_by(
        user_id=user_id, 
        period_month=period_month,
        is_used=False
    ).first()
    
    if existing:
        flash('พนักงานคนนี้มีสิทธิ์พิเศษสำหรับเดือนนี้อยู่แล้ว', 'warning')
        return redirect(url_for('admin.manage_exemptions'))
    
    # Parse expires_at if provided
    expires_at = None
    if expires_at_str:
        try:
            expires_at = datetime.strptime(expires_at_str, '%Y-%m-%d')
        except:
            pass
    
    new_exemption = SpecialExemption(
        user_id=user_id,
        period_month=period_month,
        reason=reason,
        approved_by=current_user.id,
        expires_at=expires_at
    )
    
    db.session.add(new_exemption)
    db.session.commit()
    log_action('exemption.create', 'SpecialExemption', new_exemption.id, {'user_id': int(user_id), 'period_month': period_month, 'reason': reason})
    
    flash('เพิ่มสิทธิ์พิเศษเรียบร้อยแล้ว', 'success')
    return redirect(url_for('admin.manage_exemptions'))

@admin.route('/admin/exemptions/delete/<int:exemption_id>', methods=['POST'])
@login_required
def delete_exemption(exemption_id):
    if not current_user.has_oil_access: return redirect(url_for('main.index'))
    
    exemption = SpecialExemption.query.get_or_404(exemption_id)
    
    if exemption.is_used:
        flash('ไม่สามารถลบสิทธิ์พิเศษที่ถูกใช้แล้ว', 'danger')
        return redirect(url_for('admin.manage_exemptions'))
    
    exemption_user_id = exemption.user_id
    exemption_month = exemption.period_month
    db.session.delete(exemption)
    db.session.commit()
    log_action('exemption.delete', 'SpecialExemption', exemption_id, {'user_id': exemption_user_id, 'period_month': exemption_month})
    flash('ลบสิทธิ์พิเศษเรียบร้อยแล้ว', 'success')
    return redirect(url_for('admin.manage_exemptions'))


# --- Audit Log Routes ---
@admin.route('/admin/audit-logs')
@login_required
def audit_logs():
    if current_user.role not in ['admin', 'superadmin']:
        flash_t('flash.access_denied', 'danger')
        return redirect(url_for('main.index'))
    
    from sqlalchemy import func
    import json
    
    today = datetime.now().date()
    from datetime import timedelta
    week_ago = today - timedelta(days=7)
    
    stats = {
        'today': AuditLog.query.filter(func.date(AuditLog.timestamp) == today).count(),
        'week': AuditLog.query.filter(func.date(AuditLog.timestamp) >= week_ago).count(),
        'total': AuditLog.query.count()
    }
    
    return render_template('admin_audit_log.html', stats=stats)


@admin.route('/admin/audit-logs/api')
@login_required
def audit_logs_api():
    if current_user.role not in ['admin', 'superadmin']:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403
    
    import json
    
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    action_filter = request.args.get('action', '')
    date_from = request.args.get('date_from', '')
    date_to = request.args.get('date_to', '')
    
    query = AuditLog.query
    
    if action_filter:
        query = query.filter(AuditLog.action.like(f'{action_filter}%'))
    
    if date_from:
        try:
            d_from = datetime.strptime(date_from, '%Y-%m-%d')
            query = query.filter(AuditLog.timestamp >= d_from)
        except: pass
    
    if date_to:
        try:
            d_to = datetime.strptime(date_to, '%Y-%m-%d')
            d_to = d_to.replace(hour=23, minute=59, second=59)
            query = query.filter(AuditLog.timestamp <= d_to)
        except: pass
    
    total = query.count()
    logs = query.order_by(AuditLog.timestamp.desc()).offset((page - 1) * per_page).limit(per_page).all()
    
    result = []
    for log in logs:
        user_name = log.user.name if log.user else 'System'
        details = json.loads(log.details) if log.details else {}
        result.append({
            'id': log.id,
            'user_name': user_name,
            'action': log.action,
            'target_type': log.target_type,
            'target_id': log.target_id,
            'details': details,
            'ip_address': log.ip_address,
            'timestamp': log.timestamp.strftime('%Y-%m-%d %H:%M:%S')
        })
    
    return jsonify({
        'success': True,
        'logs': result,
        'total': total,
        'page': page,
        'per_page': per_page,
        'has_more': (page * per_page) < total
    })

# --- Staff Tracking Routes ---
@main.route('/staff/tracking')
def staff_tracking():
    """
    Staff tracking dashboard. Accessible without login.
    Full-screen display with real-time TTS notifications.
    """
    latest_tx = TransactionLog.query.order_by(TransactionLog.id.desc()).first()
    latest_id = latest_tx.id if latest_tx else 0
    tts_template = get_setting('tts_announce_template', 'คุณ {name} รับ{amount}เรียบร้อยแล้วค่ะ')
    active_period = get_current_active_period()
    
    return render_template('staff_tracking.html',
                           latest_id=latest_id,
                           tts_template=tts_template,
                           active_period=active_period)


@main.route('/api/staff/latest_transactions')
@limiter.exempt
def api_latest_transactions():
    """
    API endpoint to get latest approved transactions for staff tracking.
    Query params:
        since_id (int): Return transactions with ID > since_id
    """
    try:
        since_id = request.args.get('since_id', default=0, type=int)
        
        # Get active period to only show current month's claims if needed,
        # but for real-time tracking, just getting latest is usually fine.
        # We will just get the latest few if since_id is 0, otherwise all new ones.
        
        from sqlalchemy.orm import joinedload
        from datetime import timedelta

        query = TransactionLog.query.options(
            joinedload(TransactionLog.user)
        ).filter(
            TransactionLog.status == 'approved'
        )

        if since_id > 0:
            transactions = query.filter(
                TransactionLog.id > since_id
            ).order_by(TransactionLog.id.asc()).limit(200).all()
        else:
            # หน้าจอสดใช้กรองวันนี้–เดือนนี้ ไม่ต้องดึงประวัติทั้งตาราง
            cutoff = datetime.now() - timedelta(days=180)
            transactions = query.filter(
                TransactionLog.timestamp >= cutoff
            ).order_by(TransactionLog.id.desc()).limit(800).all()
            transactions.reverse()
            
        result = []
        for tx in transactions:
            user = tx.user
            result.append({
                'id': tx.id,
                'user_name': user.name if user else 'Unknown',
                'thai_name': user.thai_name if user and user.thai_name else None,
                'employee_id': user.employee_id if user else '',
                'department': user.department if user else '',
                'office_location': user.office_location if user else '',
                'timestamp': tx.timestamp.strftime('%H:%M:%S'),
                'date': tx.timestamp.strftime('%d/%m/%Y'),
                'location': tx.location_info,
                'period_month': tx.period_month,
                'amount_text': 'น้ำมันพืช 3 ขวด'
            })
            
        return jsonify({
            'success': True,
            'transactions': result,
            'latest_id': result[-1]['id'] if result else since_id
        })
        
    except Exception:
        current_app.logger.exception('staff latest_transactions failed')
        return jsonify({'success': False, 'message': 'โหลดรายการไม่สำเร็จ'}), 500


import threading
_TTS_AUDIO_CACHE = {}
_TTS_AUDIO_ORDER = []
_TTS_AUDIO_LOCK = threading.Lock()
_TTS_AUDIO_MAX = 128


@main.route('/api/tts')
@limiter.limit('60 per minute')
def api_tts():
    """
    Server-side Thai TTS using gTTS.
    Returns MP3 audio for the given Thai text.
    GET /api/tts?text=สวัสดีครับ
    """
    text = request.args.get('text', '').strip()
    if not text or len(text) > 500:
        return 'Invalid text', 400

    try:
        import hashlib

        etag = hashlib.md5(text.encode('utf-8')).hexdigest()
        if request.if_none_match and etag in request.if_none_match:
            response = make_response('', 304)
            response.headers['ETag'] = etag
            return response

        with _TTS_AUDIO_LOCK:
            audio = _TTS_AUDIO_CACHE.get(etag)

        if audio is None:
            from gtts import gTTS
            import io
            tts = gTTS(text=text, lang='th', slow=False)
            audio_buffer = io.BytesIO()
            tts.write_to_fp(audio_buffer)
            audio = audio_buffer.getvalue()
            with _TTS_AUDIO_LOCK:
                if etag not in _TTS_AUDIO_CACHE:
                    _TTS_AUDIO_CACHE[etag] = audio
                    _TTS_AUDIO_ORDER.append(etag)
                    while len(_TTS_AUDIO_ORDER) > _TTS_AUDIO_MAX:
                        old = _TTS_AUDIO_ORDER.pop(0)
                        _TTS_AUDIO_CACHE.pop(old, None)

        response = make_response(audio)
        response.headers['Content-Type'] = 'audio/mpeg'
        response.headers['Cache-Control'] = 'public, max-age=86400'
        response.headers['ETag'] = etag
        return response

    except Exception:
        current_app.logger.exception('TTS failed')
        return 'สร้างเสียงไม่สำเร็จ', 500


@main.route('/api/staff/tts-template', methods=['POST'])
@limiter.limit('20 per hour')
def save_tts_template():
    """Save custom TTS announcement template. Page must send the CSRF token."""
    import re
    payload = request.get_json(silent=True) or {}
    template = str(payload.get('template') or '').strip()
    if not template or len(template) > 500:
        return jsonify({'success': False, 'message': 'ข้อความต้องไม่เกิน 500 ตัวอักษร'}), 400
    if re.search(r'[<>]', template):
        return jsonify({'success': False, 'message': 'ข้อความต้องไม่มีเครื่องหมาย < หรือ >'}), 400
    from app.models import set_setting
    set_setting('tts_announce_template', template)
    return jsonify({'success': True})


# ═══════════════════════════════════════════════════════════════
# ═══ App Feedback & Rating System ═════════════════════════════
# ═══════════════════════════════════════════════════════════════

# คะแนนเก่าใช้ชื่อนี้ — รวมเข้าแอปปัจจุบันตอนแสดงผลและตอนเช็คว่าให้คะแนนแล้ว
FEEDBACK_LEGACY_TO_CANONICAL = {
    'oil_claim': 'oil',
    'car_booking': 'car',
}


def feedback_catalog():
    """ทุกแอปในพอร์ทัล ใช้ชื่อ/ไอคอน/สีเดียวกับหน้าแรก"""
    from app.portal_branding import PORTAL_APP_ORDER, PORTAL_APP_REGISTRY, get_portal_app_branding
    apps = {}
    for app_id in PORTAL_APP_ORDER:
        cfg = PORTAL_APP_REGISTRY.get(app_id) or {}
        try:
            branding = get_portal_app_branding(app_id)
            name = branding.get('name') or cfg.get('default_name') or app_id
            icon = branding.get('icon') or cfg.get('icon') or 'fas fa-cube'
            color = branding.get('color') or cfg.get('color') or '#6366f1'
        except Exception:
            name = cfg.get('default_name') or app_id
            icon = cfg.get('icon') or 'fas fa-cube'
            color = cfg.get('color') or '#6366f1'
        apps[app_id] = {'name': name, 'icon': icon, 'color': color}
    return apps


def canonical_feedback_app(app_name):
    if not app_name:
        return None
    key = FEEDBACK_LEGACY_TO_CANONICAL.get(str(app_name), str(app_name))
    if key not in feedback_catalog():
        return None
    return key


def feedback_name_aliases(app_name):
    canonical = canonical_feedback_app(app_name)
    if not canonical:
        return []
    names = [canonical]
    for legacy, canon in FEEDBACK_LEGACY_TO_CANONICAL.items():
        if canon == canonical:
            names.append(legacy)
    return names


def _feedback_app_enabled(app_key):
    raw = get_setting(f'feedback_enabled_{app_key}', '')
    if raw in ('true', 'false'):
        return raw == 'true'
    for legacy, canon in FEEDBACK_LEGACY_TO_CANONICAL.items():
        if canon == app_key:
            legacy_raw = get_setting(f'feedback_enabled_{legacy}', '')
            if legacy_raw in ('true', 'false'):
                return legacy_raw == 'true'
    return True


def _feedback_app_setting(prefix, app_key):
    direct = get_setting(f'{prefix}_{app_key}', '') or ''
    if direct:
        return direct
    for legacy, canon in FEEDBACK_LEGACY_TO_CANONICAL.items():
        if canon == app_key:
            legacy_val = get_setting(f'{prefix}_{legacy}', '') or ''
            if legacy_val:
                return legacy_val
    return ''

@main.route('/api/feedback/status/<app_name>')
@login_required
def feedback_status(app_name):
    """Check if feedback system is enabled and if user already gave feedback for this app"""
    from datetime import date
    canonical = canonical_feedback_app(app_name)
    if not canonical:
        return jsonify({'enabled': False})
    global_enabled = get_setting('feedback_enabled', 'false') == 'true'
    app_enabled = _feedback_app_enabled(canonical)
    force = get_setting('feedback_force_all', 'false') == 'true'
    
    if not global_enabled or not app_enabled:
        return jsonify({'enabled': False})
    
    # Check date range schedule
    start_str = _feedback_app_setting('feedback_start', canonical)
    end_str = _feedback_app_setting('feedback_end', canonical)
    if start_str and end_str:
        today = date.today().isoformat()
        if today < start_str or today > end_str:
            return jsonify({'enabled': False})
    
    # Find active round
    active_round = FeedbackRound.query.filter_by(is_active=True).order_by(FeedbackRound.id.desc()).first()
    
    # Check if user already gave feedback for this app in this round
    # รวมชื่อเก่า (oil_claim / car_booking) เพื่อไม่ให้เด้งซ้ำ
    aliases = feedback_name_aliases(canonical)
    fb_query = AppFeedback.query.filter(
        AppFeedback.user_id == current_user.id,
        AppFeedback.app_name.in_(aliases),
    )
    if active_round:
        fb_query = fb_query.filter_by(round_id=active_round.id)
    existing = fb_query.first()
    
    return jsonify({
        'enabled': True,
        'force': force,
        'already_rated': existing is not None,
        'app_info': feedback_catalog().get(canonical, {}),
        'round': {'id': active_round.id, 'name': active_round.name} if active_round else None,
    })

@main.route('/api/feedback/submit', methods=['POST'])
@login_required
def feedback_submit():
    """Submit star rating + optional comment"""
    data = request.get_json(silent=True) or {}
    app_name = canonical_feedback_app(data.get('app_name'))
    rating = data.get('rating')
    comment = data.get('comment') or ''
    if not isinstance(comment, str):
        comment = str(comment)
    comment = comment.strip()[:2000]
    
    if not app_name:
        return jsonify({'error': 'Invalid app'}), 400
    try:
        rating = int(rating)
    except (TypeError, ValueError):
        return jsonify({'error': 'Rating must be 1-5'}), 400
    if not (1 <= rating <= 5):
        return jsonify({'error': 'Rating must be 1-5'}), 400
    
    # Update or create
    # Find active round
    active_round = FeedbackRound.query.filter_by(is_active=True).order_by(FeedbackRound.id.desc()).first()
    round_id = active_round.id if active_round else None
    
    aliases = feedback_name_aliases(app_name)
    fb_query = AppFeedback.query.filter(
        AppFeedback.user_id == current_user.id,
        AppFeedback.app_name.in_(aliases),
    )
    if round_id:
        fb_query = fb_query.filter_by(round_id=round_id)
    existing = fb_query.first()
    
    if existing:
        existing.app_name = app_name
        existing.rating = int(rating)
        existing.comment = comment or existing.comment
        existing.created_at = datetime.now()
    else:
        fb = AppFeedback(
            user_id=current_user.id,
            app_name=app_name,
            rating=int(rating),
            comment=comment if comment else None,
            round_id=round_id
        )
        db.session.add(fb)
    
    db.session.commit()
    return jsonify({'success': True, 'message': 'ขอบคุณสำหรับคะแนน!'})

# ── Admin Feedback Dashboard ──

@admin.route('/feedback')
@login_required
def feedback_dashboard():
    if not current_user.is_superadmin:
        return redirect(url_for('main.index'))
    
    from sqlalchemy import func
    
    enabled = get_setting('feedback_enabled', 'false') == 'true'
    force = get_setting('feedback_force_all', 'false') == 'true'
    total_users = User.query.filter_by(is_active=True).count()
    
    # Round filtering
    all_rounds = FeedbackRound.query.order_by(FeedbackRound.id.desc()).all()
    selected_round_id = request.args.get('round', type=int)
    
    # Base query for filtering
    base_query = AppFeedback.query
    if selected_round_id:
        base_query = base_query.filter_by(round_id=selected_round_id)
    
    catalog = feedback_catalog()
    count_q = db.session.query(
        AppFeedback.app_name,
        func.count(AppFeedback.id),
        func.avg(AppFeedback.rating),
    )
    dist_q = db.session.query(
        AppFeedback.app_name,
        AppFeedback.rating,
        func.count(AppFeedback.id),
    )
    trend_q = db.session.query(
        func.date(AppFeedback.created_at),
        func.count(AppFeedback.id),
        func.avg(AppFeedback.rating),
    )
    if selected_round_id:
        count_q = count_q.filter(AppFeedback.round_id == selected_round_id)
        dist_q = dist_q.filter(AppFeedback.round_id == selected_round_id)
        trend_q = trend_q.filter(AppFeedback.round_id == selected_round_id)

    merged_count = {key: 0 for key in catalog}
    merged_sum = {key: 0.0 for key in catalog}
    merged_dist = {key: [0, 0, 0, 0, 0] for key in catalog}
    for app_name, cnt, avg_r in count_q.group_by(AppFeedback.app_name).all():
        key = canonical_feedback_app(app_name)
        if not key:
            continue
        n = int(cnt or 0)
        merged_count[key] = merged_count.get(key, 0) + n
        merged_sum[key] = merged_sum.get(key, 0.0) + float(avg_r or 0) * n
    for app_name, rating, cnt in dist_q.group_by(AppFeedback.app_name, AppFeedback.rating).all():
        key = canonical_feedback_app(app_name)
        if not key:
            continue
        try:
            star = int(rating)
        except (TypeError, ValueError):
            continue
        if 1 <= star <= 5:
            merged_dist[key][star - 1] += int(cnt or 0)

    app_stats = {}
    for app_key, app_info in catalog.items():
        count = merged_count.get(app_key, 0)
        avg = (merged_sum.get(app_key, 0) / count) if count else 0
        app_stats[app_key] = {
            **app_info,
            'count': count,
            'avg': round(avg, 1),
            'dist': merged_dist.get(app_key, [0, 0, 0, 0, 0]),
            'response_rate': round(count / total_users * 100, 1) if total_users else 0,
            'app_enabled': _feedback_app_enabled(app_key),
            'schedule_start': _feedback_app_setting('feedback_start', app_key),
            'schedule_end': _feedback_app_setting('feedback_end', app_key),
        }

    trend_labels, trend_counts, trend_avgs = [], [], []
    trend_rows = trend_q.group_by(func.date(AppFeedback.created_at)).order_by(
        func.date(AppFeedback.created_at)
    ).all()
    for day, cnt, avg_r in trend_rows:
        if day is None:
            continue
        trend_labels.append(day.isoformat() if hasattr(day, 'isoformat') else str(day)[:10])
        trend_counts.append(int(cnt or 0))
        trend_avgs.append(round(float(avg_r or 0), 2))
    
    # Recent feedbacks (all, pagination handled by JS)
    recent = base_query.order_by(AppFeedback.created_at.desc()).all()
    
    # Overall (filtered)
    total_fb = base_query.count()
    overall_avg_q = db.session.query(func.avg(AppFeedback.rating))
    if selected_round_id:
        overall_avg_q = overall_avg_q.filter(AppFeedback.round_id == selected_round_id)
    overall_avg = overall_avg_q.scalar() or 0
    
    # Per-department stats (filtered)
    dept_q = db.session.query(
        User.department,
        func.count(AppFeedback.id),
        func.avg(AppFeedback.rating)
    ).join(User, AppFeedback.user_id == User.id)
    if selected_round_id:
        dept_q = dept_q.filter(AppFeedback.round_id == selected_round_id)
    dept_rows = dept_q.group_by(User.department).all()
    dept_stats = []
    for dept, cnt, avg_r in dept_rows:
        dept_stats.append({
            'name': dept or 'ไม่ระบุ',
            'count': cnt,
            'avg': round(float(avg_r or 0), 1),
        })
    dept_stats.sort(key=lambda x: x['count'], reverse=True)
    
    # Per-PC (Personal Class / job_title) stats (filtered)
    pc_q = db.session.query(
        User.job_title,
        func.count(AppFeedback.id),
        func.avg(AppFeedback.rating)
    ).join(User, AppFeedback.user_id == User.id)
    if selected_round_id:
        pc_q = pc_q.filter(AppFeedback.round_id == selected_round_id)
    pc_rows = pc_q.group_by(User.job_title).all()
    pc_stats = []
    for loc, cnt, avg_r in pc_rows:
        pc_stats.append({
            'name': loc or 'ไม่ระบุ',
            'count': cnt,
            'avg': round(float(avg_r or 0), 1),
        })
    pc_stats.sort(key=lambda x: x['count'], reverse=True)
    
    overall_dist = [0, 0, 0, 0, 0]
    for dist in merged_dist.values():
        for i, n in enumerate(dist):
            overall_dist[i] += n
    top_depts = dept_stats[:12]
    chart_payload = {
        'labels': [app_stats[k]['name'] for k in catalog],
        'avg': [app_stats[k]['avg'] for k in catalog],
        'counts': [app_stats[k]['count'] for k in catalog],
        'colors': [app_stats[k]['color'] for k in catalog],
        'dist': overall_dist,
        'trend_labels': trend_labels,
        'trend_counts': trend_counts,
        'trend_avg': trend_avgs,
        'dept_labels': [d['name'] for d in top_depts],
        'dept_avg': [d['avg'] for d in top_depts],
        'dept_counts': [d['count'] for d in top_depts],
        'pc_labels': [p['name'] for p in pc_stats[:12]],
        'pc_avg': [p['avg'] for p in pc_stats[:12]],
        'pc_counts': [p['count'] for p in pc_stats[:12]],
    }

    return render_template('admin_feedback.html',
        enabled=enabled, force=force,
        app_stats=app_stats, feedback_apps=catalog,
        feedback_aliases=FEEDBACK_LEGACY_TO_CANONICAL,
        chart_payload=chart_payload,
        recent=recent, total_fb=total_fb,
        overall_avg=round(float(overall_avg), 1),
        total_users=total_users,
        dept_stats=dept_stats, pc_stats=pc_stats,
        all_rounds=all_rounds, selected_round_id=selected_round_id)

@admin.route('/feedback/api/stats')
@login_required
def feedback_api_stats():
    if not current_user.is_superadmin:
        return jsonify({'error': 'Forbidden'}), 403
    
    from sqlalchemy import func
    
    catalog = feedback_catalog()
    stats = {key: {'count': 0, 'sum': 0.0} for key in catalog}
    rows = db.session.query(
        AppFeedback.app_name,
        func.count(AppFeedback.id),
        func.avg(AppFeedback.rating),
    ).group_by(AppFeedback.app_name).all()
    for app_name, cnt, avg_r in rows:
        key = canonical_feedback_app(app_name)
        if not key or key not in stats:
            continue
        n = int(cnt or 0)
        stats[key]['count'] += n
        stats[key]['sum'] += float(avg_r or 0) * n
    payload = {}
    for key, row in stats.items():
        count = row['count']
        payload[key] = {
            'count': count,
            'avg': round(row['sum'] / count, 1) if count else 0,
        }
    return jsonify(payload)

@admin.route('/feedback/toggle', methods=['POST'])
@login_required
def feedback_toggle():
    if not current_user.is_superadmin:
        return jsonify({'error': 'Forbidden'}), 403
    
    from app.models import set_setting
    current = get_setting('feedback_enabled', 'false')
    new_val = 'false' if current == 'true' else 'true'
    set_setting('feedback_enabled', new_val)
    db.session.commit()
    return jsonify({'enabled': new_val == 'true'})

@admin.route('/feedback/toggle-force', methods=['POST'])
@login_required
def feedback_toggle_force():
    if not current_user.is_superadmin:
        return jsonify({'error': 'Forbidden'}), 403
    
    from app.models import set_setting
    current = get_setting('feedback_force_all', 'false')
    new_val = 'false' if current == 'true' else 'true'
    set_setting('feedback_force_all', new_val)
    db.session.commit()
    return jsonify({'force': new_val == 'true'})

@admin.route('/feedback/delete/<int:fb_id>', methods=['DELETE'])
@login_required 
def feedback_delete(fb_id):
    if not current_user.is_superadmin:
        return jsonify({'error': 'Forbidden'}), 403
    
    fb = AppFeedback.query.get_or_404(fb_id)
    db.session.delete(fb)
    db.session.commit()
    return jsonify({'success': True})

@admin.route('/feedback/toggle-app/<app_name>', methods=['POST'])
@login_required
def feedback_toggle_app(app_name):
    if not current_user.is_superadmin:
        return jsonify({'error': 'Forbidden'}), 403
    app_name = canonical_feedback_app(app_name)
    if not app_name:
        return jsonify({'error': 'Invalid app'}), 400
    
    from app.models import set_setting
    key = f'feedback_enabled_{app_name}'
    new_val = 'false' if _feedback_app_enabled(app_name) else 'true'
    set_setting(key, new_val)
    # Clear schedule dates when toggling off
    if new_val == 'false':
        set_setting(f'feedback_start_{app_name}', '')
        set_setting(f'feedback_end_{app_name}', '')
    db.session.commit()
    return jsonify({'app_name': app_name, 'enabled': new_val == 'true'})

@admin.route('/feedback/schedule-app/<app_name>', methods=['POST'])
@login_required
def feedback_schedule_app(app_name):
    """Set date range schedule for per-app feedback"""
    if not current_user.is_superadmin:
        return jsonify({'error': 'Forbidden'}), 403
    app_name = canonical_feedback_app(app_name)
    if not app_name:
        return jsonify({'error': 'Invalid app'}), 400
    
    data = request.get_json(silent=True) or {}
    start = data.get('start', '')
    end = data.get('end', '')
    
    from app.models import set_setting
    set_setting(f'feedback_start_{app_name}', start)
    set_setting(f'feedback_end_{app_name}', end)
    # Auto-enable when schedule is set
    if start and end:
        set_setting(f'feedback_enabled_{app_name}', 'true')
    db.session.commit()
    return jsonify({'success': True, 'app_name': app_name, 'start': start, 'end': end})

@admin.route('/feedback/rounds/create', methods=['POST'])
@login_required
def feedback_round_create():
    if not current_user.is_superadmin:
        return jsonify({'error': 'Forbidden'}), 403
    data = request.get_json(silent=True) or {}
    name = data.get('name', '').strip()
    if not name:
        return jsonify({'error': 'กรุณาตั้งชื่อรอบ'}), 400
    
    from datetime import date
    start = data.get('start_date')
    end = data.get('end_date')
    
    rnd = FeedbackRound(
        name=name,
        start_date=date.fromisoformat(start) if start else None,
        end_date=date.fromisoformat(end) if end else None,
        is_active=data.get('is_active', True)
    )
    db.session.add(rnd)
    db.session.commit()
    return jsonify({'success': True, 'id': rnd.id, 'name': rnd.name})

@admin.route('/feedback/rounds/<int:round_id>/toggle', methods=['POST'])
@login_required
def feedback_round_toggle(round_id):
    if not current_user.is_superadmin:
        return jsonify({'error': 'Forbidden'}), 403
    rnd = FeedbackRound.query.get_or_404(round_id)
    rnd.is_active = not rnd.is_active
    db.session.commit()
    return jsonify({'success': True, 'is_active': rnd.is_active})

@admin.route('/feedback/rounds/<int:round_id>', methods=['DELETE'])
@login_required
def feedback_round_delete(round_id):
    if not current_user.is_superadmin:
        return jsonify({'error': 'Forbidden'}), 403
    rnd = FeedbackRound.query.get_or_404(round_id)
    db.session.delete(rnd)
    db.session.commit()
    return jsonify({'success': True})

# --- Tide App Settings API ---
@main.route('/api/tide-settings')
@login_required
def api_tide_settings():
    """Serve tide app settings as JSON so tide.html can load them."""
    return jsonify({
        'default_station':     get_setting('tide_default_station',       'samut_prakan'),
        'alert_high_threshold': float(get_setting('tide_alert_high_threshold', '3.0')),
        'alert_low_threshold':  float(get_setting('tide_alert_low_threshold',  '0.5')),
        'alert_enabled':       get_setting('tide_alert_enabled',         'true') == 'true',
        'alert_low_enabled':   get_setting('tide_alert_low_enabled',     'true') == 'true',
        'portal_alert_enabled':get_setting('tide_portal_alert_enabled',  'true') == 'true',
        'status':              get_setting('tide_status',                'normal'),
        'maintenance_message': get_setting('tide_maintenance_message',   ''),
        'primary_station': {
            'key': 'samut_prakan',
            'name': 'พระสมุทรเจดีย์ (ปากคลองบางปลากด)',
            'location': 'ตำบลปากคลองบางปลากด อำเภอพระสมุทรเจดีย์ จังหวัดสมุทรปราการ',
            'lat': 13.6003,
            'lon': 100.5868,
        },
    })

@admin.route('/admin/settings/tide', methods=['POST'])
@login_required
def save_tide_settings():
    """Save tide app settings (superadmin only).

    Validates each field against a known whitelist / numeric range before
    persisting. Returns 400 with the offending field name on bad input —
    no partial writes.
    """
    if not current_user.is_superadmin:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403
    from app.models import set_setting
    data = request.get_json(silent=True) or {}

    # Each entry: (setting_key, validator) where validator returns the
    # normalized string to persist, or raises ValueError with a Thai message.
    def _v_station(v):
        if v not in TIDE_STATIONS:
            raise ValueError('สถานีไม่ถูกต้อง')
        return v

    def _v_high(v):
        f = float(v)
        if not (1.0 <= f <= 5.5):
            raise ValueError('เกณฑ์น้ำขึ้นต้องอยู่ระหว่าง 1.0–5.5 ม.')
        return f'{f:.2f}'

    def _v_low(v):
        f = float(v)
        if not (-1.5 <= f <= 2.0):
            raise ValueError('เกณฑ์น้ำลงต้องอยู่ระหว่าง -1.5–2.0 ม.')
        return f'{f:.2f}'

    def _v_bool(v):
        if isinstance(v, bool):
            return 'true' if v else 'false'
        s = str(v).strip().lower()
        if s in ('true', '1', 'yes', 'on'):
            return 'true'
        if s in ('false', '0', 'no', 'off'):
            return 'false'
        raise ValueError('ต้องเป็น true/false')

    def _v_status(v):
        if v not in ('normal', 'maintenance'):
            raise ValueError('สถานะต้องเป็น normal หรือ maintenance')
        return v

    def _v_msg(v):
        s = ('' if v is None else str(v)).strip()
        if len(s) > 500:
            raise ValueError('ข้อความเกิน 500 ตัวอักษร')
        return s

    schema = {
        'default_station':      ('tide_default_station',       _v_station),
        'alert_high_threshold': ('tide_alert_high_threshold',  _v_high),
        'alert_low_threshold':  ('tide_alert_low_threshold',   _v_low),
        'alert_enabled':        ('tide_alert_enabled',         _v_bool),
        'alert_low_enabled':    ('tide_alert_low_enabled',     _v_bool),
        'portal_alert_enabled': ('tide_portal_alert_enabled',  _v_bool),
        'status':               ('tide_status',                _v_status),
        'maintenance_message':  ('tide_maintenance_message',   _v_msg),
    }

    normalized = {}
    for field, (key, validator) in schema.items():
        if field not in data:
            continue
        try:
            normalized[key] = validator(data[field])
        except (ValueError, TypeError) as e:
            return jsonify({'success': False, 'field': field, 'message': str(e)}), 400

    for key, value in normalized.items():
        set_setting(key, value)

    log_action('tide.settings_update', 'SystemSetting', None, data)
    return jsonify({'success': True})


# ผู้ที่ลบประวัติการเบิกน้ำมันได้ เมื่อรายการมีปัญหาและต้องให้พนักงานเบิกใหม่
OIL_CLAIM_EDITORS = frozenset({'admin', '0949'})


def _oil_claim_editor():
    return (getattr(current_user, 'employee_id', None) or '').strip().lower() in OIL_CLAIM_EDITORS


def _oil_claim_viewer():
    return bool(getattr(current_user, 'has_oil_access', False)) or _oil_claim_editor()


@admin.route('/admin/oil/claims')
@login_required
def oil_claim_history():
    """ค้นหาผู้ใช้แล้วดูประวัติการเบิกน้ำมัน"""
    if not _oil_claim_viewer():
        flash_t('flash.access_denied', 'danger')
        return redirect(url_for('main.index'))

    q = (request.args.get('q') or '').strip()
    user_id = request.args.get('user', type=int)
    matches = []
    if q:
        matches = User.query.filter(
            db.or_(
                User.name.ilike(f'%{q}%'),
                User.thai_name.ilike(f'%{q}%'),
                User.employee_id.ilike(f'%{q}%'),
                User.email.ilike(f'%{q}%'),
                User.department.ilike(f'%{q}%'),
            )
        ).order_by(User.name).limit(20).all()

    selected = User.query.get(user_id) if user_id else None
    if selected is None and len(matches) == 1:
        selected = matches[0]

    history = []
    period_titles = {}
    current_period = get_current_active_period()
    claimed_this_period = None
    if selected:
        history = TransactionLog.query.filter_by(user_id=selected.id).order_by(
            TransactionLog.timestamp.desc()
        ).all()
        months = {row.period_month for row in history}
        if months:
            period_titles = {
                period.month_year: period.title
                for period in OilPeriod.query.filter(OilPeriod.month_year.in_(months)).all()
            }
        if current_period:
            claimed_this_period = next(
                (row for row in history if row.period_month == current_period.month_year and row.status == 'approved'),
                None,
            )

    return render_template(
        'admin_oil_claims.html',
        q=q,
        matches=matches,
        selected=selected,
        history=history,
        period_titles=period_titles,
        current_period=current_period,
        claimed_this_period=claimed_this_period,
        can_delete=_oil_claim_editor(),
    )


@admin.route('/admin/oil/claims/<int:tx_id>/delete', methods=['POST'])
@login_required
def oil_claim_delete(tx_id):
    """ลบประวัติการเบิกหนึ่งรายการ เพื่อให้พนักงานเบิกเดือนนั้นใหม่ได้"""
    if not _oil_claim_editor():
        flash('บัญชีนี้ลบประวัติการเบิกไม่ได้', 'danger')
        return redirect(url_for('admin.oil_claim_history'))

    claim = TransactionLog.query.get_or_404(tx_id)
    reason = (request.form.get('reason') or '').strip()
    if len(reason) < 4:
        flash('ระบุเหตุผลอย่างน้อย 4 ตัวอักษรก่อนลบ', 'warning')
        return redirect(url_for('admin.oil_claim_history', user=claim.user_id, q=request.form.get('q') or ''))

    user = User.query.get(claim.user_id)
    period_month = claim.period_month
    claim_id = claim.id
    location = claim.location_info or ''
    stamped = claim.timestamp.strftime('%d/%m/%Y %H:%M') if claim.timestamp else ''

    exemption = SpecialExemption.query.filter_by(
        user_id=claim.user_id, period_month=period_month, is_used=True
    ).first()
    if exemption:
        exemption.is_used = False
        exemption.used_at = None

    db.session.delete(claim)
    db.session.commit()
    log_action('oil.claim_delete', 'TransactionLog', claim_id, {
        'user_id': user.id if user else None,
        'employee_id': user.employee_id if user else '',
        'user_name': user.name if user else '',
        'period_month': period_month,
        'location': location,
        'timestamp': stamped,
        'reason': reason[:200],
        'exemption_reset': bool(exemption),
        'by': current_user.employee_id,
    })
    who = user.name if user else 'ผู้ใช้'
    flash(f'ลบประวัติการเบิก {period_month} ของ {who} แล้ว สามารถเบิกเดือนนี้ใหม่ได้', 'success')
    return redirect(url_for('admin.oil_claim_history', user=user.id if user else None, q=request.form.get('q') or ''))


# ============================================================
#  Admin Manual Oil Pickup (ตัดยอดค้างรับน้ำมันด้วยมือ)
# ============================================================

@admin.route('/admin/oil/manual-pickup')
@login_required
def admin_manual_oil_pickup():
    """Admin page to manually mark oil as received for users."""
    if not current_user.has_oil_access:
        flash_t('flash.access_denied', 'danger')
        return redirect(url_for('main.index'))

    # Go-Live Date Filter
    go_live_date = current_app.config.get('GO_LIVE_DATE', '2026-04')

    # Get all periods (for filter dropdown)
    periods = OilPeriod.query.filter(
        OilPeriod.month_year >= go_live_date
    ).order_by(OilPeriod.start_date.desc()).all()

    # Basic stats
    total_users = User.query.count()
    total_claims = TransactionLog.query.filter_by(status='approved').count()

    # Count users with pending months
    claimed_users_set = set()
    for p in periods:
        tx = TransactionLog.query.filter_by(period_month=p.month_year, status='approved').all()
        for t in tx:
            claimed_users_set.add(t.user_id)

    return render_template('admin_manual_oil.html',
                         periods=periods,
                         total_users=total_users,
                         total_claims=total_claims)


@admin.route('/admin/oil/manual-pickup/api/search-users')
@login_required
def admin_manual_search_users():
    """Search users for manual oil pickup."""
    if not current_user.has_oil_access:
        return jsonify({'success': False, 'message': 'Access denied'}), 403

    q = request.args.get('q', '').strip()
    if len(q) < 1:
        return jsonify({'success': True, 'users': []})

    # Search by name, employee_id, or email
    users = User.query.filter(
        db.or_(
            User.name.ilike(f'%{q}%'),
            User.employee_id.ilike(f'%{q}%'),
            User.email.ilike(f'%{q}%')
        )
    ).order_by(User.name).limit(20).all()

    go_live_date = current_app.config.get('GO_LIVE_DATE', '2026-04')

    # For each user, compute pending months
    all_periods = OilPeriod.query.filter(
        OilPeriod.end_date < datetime.now(),
        OilPeriod.month_year >= go_live_date
    ).order_by(OilPeriod.start_date.desc()).all()

    result = []
    for u in users:
        claimed_months = {t.period_month for t in TransactionLog.query.filter_by(
            user_id=u.id, status='approved'
        ).all()}

        pending_count = sum(1 for p in all_periods if p.month_year not in claimed_months)

        result.append({
            'id': u.id,
            'employee_id': u.employee_id,
            'name': u.name,
            'department': u.department or '—',
            'office_location': u.office_location or '',
            'profile_picture': u.profile_picture,
            'pending_count': pending_count,
            'claimed_count': len(claimed_months),
            'total_periods': len(all_periods)
        })

    return jsonify({'success': True, 'users': result})


@admin.route('/admin/oil/manual-pickup/api/user-periods/<int:user_id>')
@login_required
def admin_manual_user_periods(user_id):
    """Get all periods and claim status for a specific user."""
    if not current_user.has_oil_access:
        return jsonify({'success': False, 'message': 'Access denied'}), 403

    user = User.query.get_or_404(user_id)
    go_live_date = current_app.config.get('GO_LIVE_DATE', '2026-04')

    all_periods = OilPeriod.query.filter(
        OilPeriod.month_year >= go_live_date
    ).order_by(OilPeriod.start_date.desc()).all()

    # Get all claims for this user
    claims = TransactionLog.query.filter_by(user_id=user.id, status='approved').all()
    claim_map = {}
    for c in claims:
        claim_map[c.period_month] = {
            'id': c.id,
            'timestamp': c.timestamp.strftime('%d/%m/%Y %H:%M'),
            'location': c.location_info or '—'
        }

    now = datetime.now()
    periods_data = []
    for p in all_periods:
        is_ended = p.end_date < now
        is_active = p.start_date <= now <= p.end_date
        claimed = p.month_year in claim_map

        periods_data.append({
            'month_year': p.month_year,
            'title': p.title,
            'start_date': p.start_date.strftime('%d/%m/%Y'),
            'end_date': p.end_date.strftime('%d/%m/%Y'),
            'is_ended': is_ended,
            'is_active': is_active,
            'claimed': claimed,
            'claim_info': claim_map.get(p.month_year)
        })

    return jsonify({
        'success': True,
        'user': {
            'id': user.id,
            'employee_id': user.employee_id,
            'name': user.name,
            'department': user.department or '—',
            'office_location': user.office_location or '',
            'profile_picture': user.profile_picture
        },
        'periods': periods_data
    })


@admin.route('/admin/oil/manual-pickup/api/confirm', methods=['POST'])
@login_required
def admin_manual_confirm_pickup():
    """Admin manually marks a user's oil as received for a specific month."""
    if not current_user.has_oil_access:
        return jsonify({'success': False, 'message': 'Access denied'}), 403

    data = request.get_json(silent=True) or {}
    user_id = data.get('user_id')
    period_month = data.get('period_month')
    note = data.get('note', '')

    if not user_id or not period_month:
        return jsonify({'success': False, 'message': 'ข้อมูลไม่ครบ'}), 400

    user = User.query.get(user_id)
    if not user:
        return jsonify({'success': False, 'message': 'ไม่พบผู้ใช้งาน'}), 404

    # Check if already claimed
    existing = TransactionLog.query.filter_by(
        user_id=user_id, period_month=period_month, status='approved'
    ).first()
    if existing:
        return jsonify({'success': False, 'message': f'ผู้ใช้นี้ได้รับน้ำมันเดือน {period_month} แล้ว'}), 400

    # Verify period exists
    period = OilPeriod.query.filter_by(month_year=period_month).first()
    if not period:
        return jsonify({'success': False, 'message': f'ไม่พบรอบการเบิกเดือน {period_month}'}), 404

    try:
        location_text = f'Admin Manual — {current_user.name}'
        if note:
            location_text += f' ({note})'

        new_claim = TransactionLog(
            user_id=user_id,
            status='approved',
            location_info=location_text,
            period_month=period_month
        )
        db.session.add(new_claim)
        db.session.commit()

        log_action('oil.manual_pickup', 'TransactionLog', new_claim.id, {
            'user_id': user_id,
            'user_name': user.name,
            'period_month': period_month,
            'note': note,
            'admin': current_user.name
        })

        return jsonify({
            'success': True,
            'message': f'บันทึกการรับน้ำมันเดือน {period.title} สำหรับ {user.name} เรียบร้อยแล้ว',
            'claim': {
                'id': new_claim.id,
                'timestamp': new_claim.timestamp.strftime('%d/%m/%Y %H:%M'),
                'location': location_text
            }
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'เกิดข้อผิดพลาด: {str(e)}'}), 500


@admin.route('/admin/oil/manual-pickup/api/revoke', methods=['POST'])
@login_required
def admin_manual_revoke_pickup():
    """Admin revokes a previously recorded manual pickup."""
    if not current_user.has_oil_access:
        return jsonify({'success': False, 'message': 'Access denied'}), 403

    data = request.get_json(silent=True) or {}
    user_id = data.get('user_id')
    period_month = data.get('period_month')

    if not user_id or not period_month:
        return jsonify({'success': False, 'message': 'ข้อมูลไม่ครบ'}), 400

    claim = TransactionLog.query.filter_by(
        user_id=user_id, period_month=period_month, status='approved'
    ).first()
    if not claim:
        return jsonify({'success': False, 'message': 'ไม่พบรายการที่ต้องการยกเลิก'}), 404

    user = User.query.get(user_id)
    claim_id = claim.id

    db.session.delete(claim)
    db.session.commit()

    log_action('oil.manual_revoke', 'TransactionLog', claim_id, {
        'user_id': user_id,
        'user_name': user.name if user else '—',
        'period_month': period_month,
        'admin': current_user.name
    })

    return jsonify({
        'success': True,
        'message': f'ยกเลิกรายการรับน้ำมันเดือน {period_month} เรียบร้อยแล้ว'
    })
