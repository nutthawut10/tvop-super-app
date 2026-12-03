from flask import Blueprint, render_template, redirect, url_for, flash, request, jsonify, session, abort, Response, send_from_directory, current_app
from app.i18n import flash_t
from flask_login import login_required, current_user
from flask_wtf.csrf import CSRFError
from app import db
from app.models import (
    User, LMSCategory, LMSCourse, LMSLesson, LMSEnrollment,
    LMSProgress, LMSCertificate, LMSCourseRating, LMSBadge,
    LMSUserBadge, LMSLearningPath, LMSPathCourse,
    LMSPathEnrollment, LMSPathCertificate,
    LMSNotification, LMSNotificationRead,
    LMSSettings, LMSQuiz, LMSQuizQuestion, LMSQuizAttempt,
    LMSQuestionBankItem, LMSQuestionTopic,
    VideoHeartbeat,
    get_setting, log_action
)
from datetime import datetime, timedelta, date
from sqlalchemy import func, desc, extract, or_
from sqlalchemy.exc import IntegrityError
from app.lms_upload import save_lms_image, normalize_lms_image_path, lms_image_from_request, lms_document_from_request
from app.lms_video import (
    get_video_embed_info, normalize_video_url, detect_video_type, extract_youtube_id,
    generate_lesson_stream_token, verify_lesson_stream_token,
    resolve_direct_video_source, local_video_abspath, is_safe_remote_video_url,
    fetch_youtube_duration_seconds, fetch_canva_duration_seconds,
)
import uuid
import io
import csv
import json
import os
import math
import requests as http_requests

lms_bp = Blueprint('lms_bp', __name__)


# ============================================================
# Helper Functions
# ============================================================

def lms_admin_required(f):
    """Decorator: ต้องเป็น LMS Admin หรือ Superadmin"""
    from functools import wraps
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for('auth.login'))
        if not current_user.has_lms_access:
            flash('คุณไม่มีสิทธิ์เข้าถึงหน้านี้', 'danger')
            return redirect(url_for('main.index'))
        return f(*args, **kwargs)
    return decorated


def lms_admin_api_required(f):
    """JSON API guard — same permission as lms_admin_required."""
    from functools import wraps
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user.is_authenticated:
            return jsonify({'error': 'unauthorized'}), 401
        if not current_user.has_lms_access:
            return jsonify({'error': 'unauthorized'}), 403
        return f(*args, **kwargs)
    return decorated


def generate_cert_code():
    """Generate unique certificate code like LMS-XXXXXXXX-XXXXXXXX"""
    return f"LMS-{uuid.uuid4().hex[:8].upper()}-{uuid.uuid4().hex[:8].upper()}"


def _notification_visible_to_user(n, user):
    """Whether a notification row is visible to the given user."""
    role = getattr(user, 'role', 'user')
    if n.to_user_id and n.to_user_id != user.id:
        return False
    if n.target == 'user':
        if n.to_user_id:
            return n.to_user_id == user.id
        return role not in ('admin', 'superadmin', 'it')
    if n.target == 'admin' and role not in ('admin', 'superadmin', 'it'):
        return False
    if n.target == 'superadmin' and role != 'superadmin':
        return False
    return True


def _escape_ilike_pattern(value):
    """Escape SQL LIKE wildcards in user search input."""
    return value.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')


def _valid_quiz_type(quiz_type):
    if quiz_type in ('pre_test', 'post_test'):
        return True
    return bool(quiz_type and str(quiz_type).startswith('lesson_'))


def _clamp_quiz_settings(data):
    """Validate quiz numeric settings."""
    out = dict(data)
    out['passing_score'] = max(0, min(100, int(out.get('passing_score', 60) or 60)))
    out['time_limit_minutes'] = max(0, min(480, int(out.get('time_limit_minutes', 0) or 0)))
    out['max_attempts'] = max(0, min(100, int(out.get('max_attempts', 0) or 0)))
    return out


def _validate_lms_session_token(lesson_id, client_token):
    """Require a valid per-lesson session token (anti-cheat)."""
    server_token = session.get(f'lms_token_{lesson_id}', '')
    if not server_token or not client_token:
        return False
    return client_token == server_token


def _get_enrollment(user_id, course_id):
    return LMSEnrollment.query.filter_by(user_id=user_id, course_id=course_id).first()


def _lesson_duration_seconds(lesson):
    """Prefer synced clip length; fall back to admin duration_minutes."""
    if lesson and lesson.video_duration_seconds and lesson.video_duration_seconds > 0:
        return int(lesson.video_duration_seconds)
    return max(int(lesson.duration_minutes or 0), 1) * 60


def _is_link_lesson(lesson):
    return bool(lesson) and (getattr(lesson, 'content_type', None) or '') == 'link'


def _lesson_resources(lesson):
    raw = getattr(lesson, 'resources_json', None) if lesson else None
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except (TypeError, ValueError, json.JSONDecodeError):
        return {}


def _parse_setting_bool(val, default=True):
    if val is None or val == '':
        return default
    if isinstance(val, bool):
        return val
    return str(val).strip().lower() in ('true', '1', 'yes', 'on')


def _link_global_settings():
    """Global LMS settings for external-link lessons."""
    return {
        'link_track_enabled': LMSSettings.get('link_track_enabled', 'true'),
        'link_require_open': LMSSettings.get('link_require_open', 'true'),
        'link_count_while_away': LMSSettings.get('link_count_while_away', 'true'),
        'link_use_lesson_duration': LMSSettings.get('link_use_lesson_duration', 'false'),
        'link_min_seconds': LMSSettings.get('link_min_seconds', '120'),
        'link_iframe_enabled': LMSSettings.get('link_iframe_enabled', 'true'),
        'link_iframe_auto_fallback': LMSSettings.get('link_iframe_auto_fallback', 'true'),
        'link_require_presence': LMSSettings.get('link_require_presence', 'true'),
        'link_idle_pause_seconds': LMSSettings.get('link_idle_pause_seconds', '90'),
    }


def _clamp_link_min_seconds(value, default=120):
    try:
        return max(10, min(7200, int(value)))
    except (TypeError, ValueError):
        return default


def _clamp_link_idle_pause(value, default=90):
    try:
        return max(30, min(600, int(value)))
    except (TypeError, ValueError):
        return default


# Hosts that commonly send X-Frame-Options / CSP blocking embeds.
_LINK_IFRAME_BLOCK_HOSTS = frozenset({
    'sites.google.com', 'docs.google.com', 'drive.google.com',
    'facebook.com', 'www.facebook.com', 'm.facebook.com', 'web.facebook.com',
    'linkedin.com', 'www.linkedin.com',
    'instagram.com', 'www.instagram.com',
    'twitter.com', 'www.twitter.com', 'x.com', 'www.x.com',
    'tiktok.com', 'www.tiktok.com',
    'accounts.google.com', 'login.microsoftonline.com',
})


def _link_embed_hint(url):
    """Return likely | unlikely | unknown for in-page iframe embedding."""
    from urllib.parse import urlparse
    try:
        host = (urlparse(url or '').netloc or '').lower()
    except Exception:
        return 'unknown'
    if not host:
        return 'unknown'
    bare = host[4:] if host.startswith('www.') else host
    for blocked in _LINK_IFRAME_BLOCK_HOSTS:
        b = blocked[4:] if blocked.startswith('www.') else blocked
        if host == blocked or bare == b or host.endswith('.' + b):
            return 'unlikely'
    return 'unknown'


def _parse_csp_frame_ancestors(csp_header):
    """Return frame-ancestors token set, or None if directive absent."""
    if not csp_header:
        return None
    for part in str(csp_header).split(';'):
        part = part.strip()
        if not part.lower().startswith('frame-ancestors'):
            continue
        tokens = part.split(None, 1)
        if len(tokens) < 2:
            return set()
        return {t.strip().lower() for t in tokens[1].split() if t.strip()}
    return None


def _probe_frame_headers(url, timeout=4):
    """
    Live-check remote framing policy.
    Returns likely | unlikely | unknown.
    """
    from urllib.parse import urlparse
    import urllib.request
    import ssl

    url = (url or '').strip()
    if not url:
        return 'unknown'
    try:
        scheme = (urlparse(url).scheme or '').lower()
    except Exception:
        return 'unknown'
    if scheme not in ('http', 'https'):
        return 'unknown'

    static = _link_embed_hint(url)
    if static == 'unlikely':
        return 'unlikely'

    ctx = ssl.create_default_context()
    headers = {
        'User-Agent': (
            'Mozilla/5.0 (compatible; LMSEmbedProbe/1.0; '
            '+https://localhost/lms)'
        ),
        'Accept': 'text/html,application/xhtml+xml;q=0.9,*/*;q=0.8',
    }

    def _classify(resp_headers):
        xfo = (resp_headers.get('X-Frame-Options') or '').strip().upper()
        if xfo in ('DENY', 'SAMEORIGIN'):
            return 'unlikely'
        csp = resp_headers.get('Content-Security-Policy') or ''
        csp_ro = resp_headers.get('Content-Security-Policy-Report-Only') or ''
        for blob in (csp, csp_ro):
            fa = _parse_csp_frame_ancestors(blob)
            if fa is None:
                continue
            if not fa or "'none'" in fa:
                return 'unlikely'
            # Only self / origin-like tokens without wild http(s) → usually blocks LMS host
            if fa == {"'self'"} or fa == {'self'}:
                return 'unlikely'
        if xfo:
            return 'unknown'
        return 'likely'

    for method in ('HEAD', 'GET'):
        try:
            req = urllib.request.Request(url, method=method, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
                hint = _classify(resp.headers)
                if method == 'GET':
                    # Consume little body so some servers finish cleanly
                    try:
                        resp.read(2048)
                    except Exception:
                        pass
                return hint
        except Exception:
            continue
    return 'unknown'


def _link_override_bool(resources, key, global_val):
    if key not in resources or resources[key] in (None, '', 'inherit'):
        return _parse_setting_bool(global_val)
    return _parse_setting_bool(resources[key])


def _link_lesson_config(lesson):
    """Effective tracking rules for a link lesson (global + per-lesson overrides)."""
    g = _link_global_settings()
    res = _lesson_resources(lesson)
    enabled = _link_override_bool(res, 'link_track_enabled', g['link_track_enabled'])
    require_open = _link_override_bool(res, 'link_require_open', g['link_require_open'])
    count_away = _link_override_bool(res, 'link_count_while_away', g['link_count_while_away'])
    use_duration = _parse_setting_bool(g['link_use_lesson_duration'], False)
    iframe_enabled = _parse_setting_bool(g['link_iframe_enabled'], True)
    iframe_fallback = _parse_setting_bool(g['link_iframe_auto_fallback'], True)
    require_presence = _parse_setting_bool(g['link_require_presence'], True)
    idle_pause = _clamp_link_idle_pause(g.get('link_idle_pause_seconds'), 90)
    global_min = _clamp_link_min_seconds(g.get('link_min_seconds'), 120)
    min_sec = global_min
    if res.get('link_min_seconds') not in (None, ''):
        min_sec = _clamp_link_min_seconds(res.get('link_min_seconds'), global_min)
    elif use_duration and lesson and (lesson.duration_minutes or 0) > 0:
        min_sec = max(global_min, int(lesson.duration_minutes) * 60)
    if not enabled:
        # Still require a tracked click so we know they opened the destination.
        require_open = True
        min_sec = 0
    url = (getattr(lesson, 'external_url', None) or '').strip()
    return {
        'enabled': enabled,
        'require_open': require_open,
        'count_while_away': count_away,
        'min_seconds': min_sec,
        'use_lesson_duration': use_duration,
        'iframe_enabled': iframe_enabled,
        'iframe_auto_fallback': iframe_fallback,
        'require_presence': require_presence,
        'idle_pause_seconds': idle_pause,
        'embed_hint': _link_embed_hint(url),
        'external_url': url,
    }


def _link_settings_readiness(settings=None):
    """Admin checklist: which link-lesson capabilities are configured."""
    s = settings or _link_global_settings()
    checks = [
        ('track', 'นับเวลาหลังเปิด/อ่าน', _parse_setting_bool(s.get('link_track_enabled'), True)),
        ('require_open', 'ต้องเปิดเนื้อหาก่อนจบ', _parse_setting_bool(s.get('link_require_open'), True)),
        ('iframe', 'อ่านในหน้า LMS (iframe)', _parse_setting_bool(s.get('link_iframe_enabled'), True)),
        ('fallback', 'สลับแท็บใหม่อัตโนมัติเมื่อฝังไม่ได้', _parse_setting_bool(s.get('link_iframe_auto_fallback'), True)),
        ('presence', 'หยุดนับเมื่อออกจากหน้า LMS (โหมดฝัง)', _parse_setting_bool(s.get('link_require_presence'), True)),
        ('min_time', 'กำหนดเวลาขั้นต่ำ', _clamp_link_min_seconds(s.get('link_min_seconds'), 120) >= 10),
    ]
    ready = sum(1 for _, _, ok in checks if ok)
    return {
        'checks': [{'id': i, 'label': label, 'ok': ok} for i, label, ok in checks],
        'ready': ready,
        'total': len(checks),
        'complete': ready == len(checks),
    }


def _link_effective_watch(progress, lesson, cfg=None):
    """Watch seconds for link lessons, optionally crediting wall-clock after open."""
    if not progress:
        return 0
    cfg = cfg or _link_lesson_config(lesson)
    watched = progress.watch_seconds or 0
    opened = getattr(progress, 'link_opened_at', None)
    if cfg.get('count_while_away') and opened:
        elapsed = int((datetime.now() - opened).total_seconds())
        cap = max(int(cfg.get('min_seconds') or 0) + 60, watched)
        watched = max(watched, min(max(elapsed, 0), cap))
    return watched


def _apply_link_watch_progress(progress, lesson, client_watch=None):
    cfg = _link_lesson_config(lesson)
    if client_watch is not None:
        try:
            client_watch = int(client_watch)
        except (TypeError, ValueError):
            client_watch = 0
        if client_watch > (progress.watch_seconds or 0):
            progress.watch_seconds = _cap_watch_increment(progress, client_watch)
    credited = _link_effective_watch(progress, lesson, cfg)
    if credited > (progress.watch_seconds or 0):
        progress.watch_seconds = credited
    return cfg


def _is_trackable_video_lesson(lesson):
    """YouTube / direct MP4 expose playback position for accurate watch tracking."""
    if not lesson:
        return False
    vt = (lesson.video_type or '').strip().lower()
    return vt in ('youtube', 'direct')


def _effective_watch_seconds(progress, lesson):
    """For trackable videos, furthest position reached counts toward completion."""
    watched = progress.watch_seconds or 0
    if _is_trackable_video_lesson(lesson):
        watched = max(watched, progress.max_position or 0)
    return watched


def _merge_trackable_watch_progress(progress, lesson):
    """Keep server watch_seconds aligned with max_position for YouTube/MP4."""
    if not progress or not _is_trackable_video_lesson(lesson):
        return
    cap = _lesson_duration_seconds(lesson)
    merged = min(_effective_watch_seconds(progress, lesson), cap)
    if merged > (progress.watch_seconds or 0):
        progress.watch_seconds = merged


def _apply_lesson_duration_seconds(lesson, duration_seconds):
    """Persist clip duration and keep duration_minutes in sync for sidebar labels."""
    duration_seconds = int(duration_seconds or 0)
    if duration_seconds < 30:
        return False
    changed = False
    if lesson.video_duration_seconds != duration_seconds:
        lesson.video_duration_seconds = duration_seconds
        changed = True
    minutes = max(1, int(math.ceil(duration_seconds / 60)))
    if lesson.duration_minutes != minutes:
        lesson.duration_minutes = minutes
        changed = True
    if changed:
        db.session.commit()
    return changed


def _sync_youtube_lesson_duration(lesson):
    """Server-side best-effort sync when opening the lesson player."""
    if (lesson.video_type or '').strip().lower() != 'youtube' or not lesson.video_url:
        return lesson
    if lesson.video_duration_seconds and lesson.video_duration_seconds > 0:
        return lesson
    vid = extract_youtube_id(lesson.video_url)
    if not vid:
        return lesson
    sec = fetch_youtube_duration_seconds(vid)
    if sec and sec > 0:
        _apply_lesson_duration_seconds(lesson, sec)
    return lesson


def _sync_canva_lesson_duration(lesson):
    """Pull real Canva clip length so required watch matches the video."""
    if (lesson.video_type or '').strip().lower() != 'canva' or not lesson.video_url:
        return lesson
    if lesson.video_duration_seconds and lesson.video_duration_seconds > 0:
        return lesson
    sec = fetch_canva_duration_seconds(lesson.video_url)
    if sec and sec >= 30:
        _apply_lesson_duration_seconds(lesson, sec)
    return lesson


LMS_AC_TOGGLE_KEYS = [
    'verify_enabled', 'ac_tab_switch', 'ac_multi_tab', 'ac_idle_detection',
    'ac_anti_skip', 'ac_rate_lock', 'ac_devtools_block', 'ac_context_block',
    'ac_clipboard_block', 'ac_print_block', 'ac_pip_block', 'ac_watermark',
    'ac_sequential_lessons',
]

LMS_AC_NUMERIC_KEYS = [
    'verify_rounds', 'verify_interval_min', 'verify_interval_max',
    'verify_timeout', 'auto_complete_percent', 'ac_idle_timeout',
]


LMS_AC_OFF_COMPLETE_PERCENT = '50'


def _is_embed_video_lesson(lesson):
    """SharePoint / Google Drive / Canva lessons use cross-origin iframe (no seek API)."""
    if not lesson:
        return False
    vt = (lesson.video_type or '').strip().lower()
    return vt in ('sharepoint', 'google_drive', 'canva')


def _embed_anti_skip_enabled(lesson):
    if not _is_embed_video_lesson(lesson):
        return False
    course = lesson.course if lesson else None
    settings = _ac_settings_for_course(course) if course else _global_ac_settings()
    return settings.get('ac_anti_skip') == 'true'


def _cap_embed_positions(lesson, progress, position, client_max=None):
    """Iframe embeds: reported position cannot exceed accumulated watch time."""
    if not _embed_anti_skip_enabled(lesson):
        if client_max is not None:
            return position, client_max
        return position
    ws = progress.watch_seconds or 0
    cap = ws + 15
    position = min(int(position or 0), cap)
    if client_max is not None:
        client_max = min(int(client_max or 0), cap)
        return position, client_max
    return position


def _heartbeat_cheat_params(lesson):
    """Derive heartbeat strictness from per-course anti-cheat settings."""
    if _is_link_lesson(lesson):
        return {
            'enabled': False,
            'multiplier': 99.0,
            'tolerance': 999,
            'grace_period': 99999,
            'min_elapsed': 999,
            'cheat_threshold': 999,
            'hard_block_flags': 999,
        }
    course = lesson.course if lesson else None
    mode = (course.ac_mode or 'global').strip().lower() if course else 'global'
    settings = _ac_settings_for_course(course) if course else _global_ac_settings()

    if mode == 'off':
        return {
            'enabled': False,
            'multiplier': 99.0,
            'tolerance': 999,
            'grace_period': 99999,
            'min_elapsed': 999,
            'cheat_threshold': 999,
            'hard_block_flags': 999,
        }

    multiplier = 2.5
    tolerance = 10
    grace = 60
    threshold = 3
    hard_block = 10

    anti_skip = settings.get('ac_anti_skip') == 'true'
    rate_lock = settings.get('ac_rate_lock') == 'true'
    verify = settings.get('verify_enabled') == 'true'
    is_embed = _is_embed_video_lesson(lesson)

    if anti_skip and rate_lock:
        multiplier = 1.8
        threshold = 2
    elif anti_skip and not is_embed:
        multiplier = 2.0
    elif is_embed:
        multiplier = 2.2
        grace = 90

    if verify:
        multiplier = min(multiplier, 2.2)
        threshold = min(threshold, 2)

    if not rate_lock:
        multiplier += 0.5

    return {
        'enabled': True,
        'multiplier': multiplier,
        'tolerance': tolerance,
        'grace_period': grace,
        'min_elapsed': 5,
        'cheat_threshold': threshold,
        'hard_block_flags': hard_block,
    }


def _global_ac_settings():
    """Load global anti-cheat settings from LMSSettings (string values for templates)."""
    return {
        'verify_enabled': LMSSettings.get('verify_enabled', 'true'),
        'verify_rounds': LMSSettings.get('verify_rounds', '3'),
        'verify_interval_min': LMSSettings.get('verify_interval_min', '8'),
        'verify_interval_max': LMSSettings.get('verify_interval_max', '15'),
        'verify_timeout': LMSSettings.get('verify_timeout', '60'),
        'auto_complete_percent': LMSSettings.get('auto_complete_percent', '70'),
        'ac_tab_switch': LMSSettings.get('ac_tab_switch', 'true'),
        'ac_multi_tab': LMSSettings.get('ac_multi_tab', 'true'),
        'ac_idle_detection': LMSSettings.get('ac_idle_detection', 'true'),
        'ac_idle_timeout': LMSSettings.get('ac_idle_timeout', '5'),
        'ac_anti_skip': LMSSettings.get('ac_anti_skip', 'true'),
        'ac_rate_lock': LMSSettings.get('ac_rate_lock', 'true'),
        'ac_devtools_block': LMSSettings.get('ac_devtools_block', 'true'),
        'ac_context_block': LMSSettings.get('ac_context_block', 'true'),
        'ac_clipboard_block': LMSSettings.get('ac_clipboard_block', 'true'),
        'ac_print_block': LMSSettings.get('ac_print_block', 'true'),
        'ac_pip_block': LMSSettings.get('ac_pip_block', 'true'),
        'ac_watermark': LMSSettings.get('ac_watermark', 'true'),
        'ac_sequential_lessons': LMSSettings.get('ac_sequential_lessons', 'true'),
    }


def _ac_settings_off():
    """All anti-cheat protections disabled; relaxed completion threshold."""
    settings = _global_ac_settings()
    for key in LMS_AC_TOGGLE_KEYS:
        settings[key] = 'false'
    settings['auto_complete_percent'] = LMS_AC_OFF_COMPLETE_PERCENT
    return settings


def _parse_course_ac_config(course):
    if not course or not course.ac_config_json:
        return {}
    try:
        data = json.loads(course.ac_config_json)
        return data if isinstance(data, dict) else {}
    except (TypeError, ValueError):
        return {}


def _ac_settings_for_course(course):
    """Effective anti-cheat settings for a course (global / custom / off)."""
    if not course:
        return _global_ac_settings()
    mode = (course.ac_mode or 'global').strip().lower()
    if mode == 'off':
        return _ac_settings_off()
    if mode != 'custom':
        return _global_ac_settings()
    base = _global_ac_settings()
    custom = _parse_course_ac_config(course)
    for key in LMS_AC_TOGGLE_KEYS:
        if key in custom:
            base[key] = 'true' if custom[key] in (True, 'true', '1', 1) else 'false'
    for key in LMS_AC_NUMERIC_KEYS:
        if key in custom and custom[key] is not None and custom[key] != '':
            base[key] = str(custom[key])
    return base


def _ac_settings_to_json_dict(settings):
    """Convert string settings dict to JSON-friendly types for storage."""
    out = {}
    for key in LMS_AC_TOGGLE_KEYS:
        out[key] = settings.get(key, 'false') in ('true', True, '1', 1)
    for key in LMS_AC_NUMERIC_KEYS:
        try:
            out[key] = int(settings.get(key, 0))
        except (TypeError, ValueError):
            out[key] = 0
    return out


def _save_course_ac_from_request(course, req):
    """Persist course anti-cheat mode and custom config from request/form/JSON."""
    defaults = _global_ac_settings()

    def _build_custom(payload):
        custom = {}
        for key in LMS_AC_TOGGLE_KEYS:
            if key in payload:
                custom[key] = payload[key] in (True, 'true', '1', 1)
            else:
                custom[key] = defaults.get(key, 'false') == 'true'
        for key in LMS_AC_NUMERIC_KEYS:
            if key in payload and payload[key] is not None and payload[key] != '':
                custom[key] = int(payload[key])
            else:
                custom[key] = int(defaults.get(key, 0))
        return custom

    data = req.get_json(silent=True) if req.is_json else None
    if data:
        mode = (data.get('mode') or 'global').strip().lower()
        course.ac_mode = mode if mode in ('global', 'custom', 'off') else 'global'
        if mode == 'custom':
            course.ac_config_json = json.dumps(_build_custom(data))
        else:
            course.ac_config_json = None
        return

    mode = (req.form.get('ac_mode') or 'global').strip().lower()
    course.ac_mode = mode if mode in ('global', 'custom', 'off') else 'global'
    if mode == 'custom':
        form_payload = {key: req.form.get(key, 'false') == 'true' for key in LMS_AC_TOGGLE_KEYS}
        for key in LMS_AC_NUMERIC_KEYS:
            form_payload[key] = req.form.get(key, defaults.get(key, 0))
        course.ac_config_json = json.dumps(_build_custom(form_payload))
    else:
        course.ac_config_json = None


def _validate_ac_numeric_settings(values):
    """Clamp anti-cheat numeric settings to sane ranges."""
    out = dict(values)
    out['verify_rounds'] = str(max(1, min(20, int(out.get('verify_rounds', 3) or 3))))
    vmin = max(1, min(120, int(out.get('verify_interval_min', 8) or 8)))
    vmax = max(1, min(120, int(out.get('verify_interval_max', 15) or 15)))
    if vmax < vmin:
        vmax = vmin
    out['verify_interval_min'] = str(vmin)
    out['verify_interval_max'] = str(vmax)
    out['verify_timeout'] = str(max(10, min(600, int(out.get('verify_timeout', 60) or 60))))
    out['auto_complete_percent'] = str(max(50, min(100, int(out.get('auto_complete_percent', 70) or 70))))
    out['ac_idle_timeout'] = str(max(1, min(60, int(out.get('ac_idle_timeout', 5) or 5))))
    return out


def _lesson_completion_threshold(lesson):
    if _is_link_lesson(lesson):
        return int(_link_lesson_config(lesson).get('min_seconds') or 0)
    # Canva has no seek API — require the real clip length so the timer matches the video.
    if (getattr(lesson, 'video_type', '') or '').strip().lower() == 'canva':
        sec = _lesson_duration_seconds(lesson)
        if sec > 0:
            return int(sec)
    course = lesson.course if lesson else None
    settings = _ac_settings_for_course(course) if course else _global_ac_settings()
    auto_pct = int(settings.get('auto_complete_percent', '70'))
    return int(_lesson_duration_seconds(lesson) * auto_pct / 100)


def _cap_watch_increment(progress, client_watch, max_per_request=120):
    """Cap watch_seconds increase per request (anti-cheat)."""
    current = progress.watch_seconds or 0
    if client_watch <= current:
        return current
    now = datetime.now()
    if progress.updated_at:
        elapsed = (now - progress.updated_at).total_seconds()
        allowed = min(int(elapsed) + 30, max_per_request)
    else:
        allowed = min(30, max_per_request)
    return min(int(client_watch), current + max(0, allowed))


def _pre_test_completed(user_id, quiz_id):
    """Any finished attempt counts — pre-test is diagnostic, not a gate to pass."""
    return LMSQuizAttempt.query.filter(
        LMSQuizAttempt.quiz_id == quiz_id,
        LMSQuizAttempt.user_id == user_id,
        LMSQuizAttempt.completed_at.isnot(None),
    ).first() is not None


def _pre_test_requirement_met(user_id, course_id):
    """Required pre-test must be completed before lessons (pass not required)."""
    pre_test = LMSQuiz.query.filter_by(
        course_id=course_id, quiz_type='pre_test', is_active=True
    ).first()
    if not pre_test or not getattr(pre_test, 'is_required', False):
        return True
    return _pre_test_completed(user_id, pre_test.id)


def _required_post_test_passed(user_id, course_id):
    """Required post-test must be passed before certificate / course completion."""
    post_test = LMSQuiz.query.filter_by(
        course_id=course_id, quiz_type='post_test', is_active=True
    ).first()
    if not post_test:
        return True
    if not getattr(post_test, 'is_required', True):
        return True
    return LMSQuizAttempt.query.filter_by(
        quiz_id=post_test.id, user_id=user_id, passed=True
    ).first() is not None


def _lesson_quiz_type(lesson_id):
    return f'lesson_{lesson_id}'


def _lesson_required_quiz(lesson_id, course_id):
    """Active required quiz tied to a lesson, if any."""
    return LMSQuiz.query.filter_by(
        course_id=course_id,
        quiz_type=_lesson_quiz_type(lesson_id),
        is_active=True,
        is_required=True,
    ).first()


def _required_lesson_quiz_passed(user_id, lesson_id, course_id):
    quiz = _lesson_required_quiz(lesson_id, course_id)
    if not quiz:
        return True
    return LMSQuizAttempt.query.filter_by(
        quiz_id=quiz.id, user_id=user_id, passed=True
    ).first() is not None


def _all_required_lesson_quizzes_passed(user_id, course_id):
    course = LMSCourse.query.get(course_id)
    if not course:
        return True
    for lesson in course.lessons:
        if not _required_lesson_quiz_passed(user_id, lesson.id, course_id):
            return False
    return True


def _lesson_fully_complete(user_id, lesson):
    """Lesson watch complete AND required lesson-quiz passed (if any)."""
    prog = LMSProgress.query.filter_by(user_id=user_id, lesson_id=lesson.id).first()
    if not prog or prog.status != 'completed':
        return False
    return _required_lesson_quiz_passed(user_id, lesson.id, lesson.course_id)


def _quiz_attempts_allowed(quiz, user_id):
    """Atomic max-attempt check (locks quiz row)."""
    if quiz.max_attempts <= 0:
        return True, None
    LMSQuiz.query.filter_by(id=quiz.id).with_for_update().first()
    count = LMSQuizAttempt.query.filter_by(quiz_id=quiz.id, user_id=user_id).count()
    if count >= quiz.max_attempts:
        return False, 'ทำแบบทดสอบครบจำนวนครั้งที่กำหนดแล้ว'
    return True, None


def _mask_cert_recipient_name(full_name):
    """Mask name on public certificate verify pages."""
    if not full_name:
        return 'ผู้เรียน'
    parts = str(full_name).strip().split()
    if len(parts) <= 1:
        return parts[0]
    return f'{parts[0]} {parts[-1][0]}.'


def _is_safe_notification_url(url):
    """Allow relative in-app paths only."""
    if not url:
        return True
    url = url.strip()
    return url.startswith('/') and not url.startswith('//')


def _user_can_access_learning_path(path, user):
    if not path.target_personal_classes:
        return True
    allowed = [pc.strip() for pc in path.target_personal_classes.split(',') if pc.strip()]
    if not allowed:
        return True
    job = (getattr(user, 'job_title', None) or '').strip()
    return job in allowed


def _ordered_lessons(course):
    return sorted(course.lessons, key=lambda l: (l.order_index, l.id))


def _resume_lesson_id(user_id, course_id):
    """First lesson not fully complete (watch + required quiz), or None."""
    course = LMSCourse.query.get(course_id)
    if not course:
        return None
    for lesson in _ordered_lessons(course):
        if not _lesson_fully_complete(user_id, lesson):
            return lesson.id
    return None


def _resume_target_for_course(user_id, course_id):
    """
    Next learning step for resume links.
    Returns ('lesson'|'pre_test'|'post_test'|'course', id).
    """
    course = LMSCourse.query.get(course_id)
    if not course:
        return 'course', course_id

    pre_test = LMSQuiz.query.filter_by(
        course_id=course_id, quiz_type='pre_test', is_active=True
    ).first()
    if pre_test and getattr(pre_test, 'is_required', False):
        if not _pre_test_completed(user_id, pre_test.id):
            return 'pre_test', course_id

    for lesson in _ordered_lessons(course):
        if not _lesson_fully_complete(user_id, lesson):
            return 'lesson', lesson.id

    post_test = LMSQuiz.query.filter_by(
        course_id=course_id, quiz_type='post_test', is_active=True
    ).first()
    if post_test and getattr(post_test, 'is_required', True):
        if not LMSQuizAttempt.query.filter_by(
            quiz_id=post_test.id, user_id=user_id, passed=True
        ).first():
            return 'post_test', course_id

    return 'course', course_id


def _resume_url_for_enrollment(enrollment):
    """Direct link to continue learning (lesson, quiz, or course hub)."""
    target_type, target_id = _resume_target_for_course(
        enrollment.user_id, enrollment.course_id
    )
    if target_type == 'lesson':
        return url_for('lms_bp.lesson_player', lesson_id=target_id)
    if target_type == 'pre_test':
        return url_for('lms_bp.take_quiz', course_id=target_id, quiz_type='pre_test')
    if target_type == 'post_test':
        return url_for('lms_bp.take_quiz', course_id=target_id, quiz_type='post_test')
    return url_for('lms_bp.course_detail', course_id=target_id)


def _resume_urls_map(enrollments):
    return {e.id: _resume_url_for_enrollment(e) for e in enrollments}


def _quiz_session_key(course_id, quiz_type):
    return f'lms_quiz_{course_id}_{quiz_type}'


def _prepare_quiz_questions(quiz):
    """Return question list according to quiz randomize settings."""
    import random as _rand
    questions = list(quiz.questions)
    if quiz.randomize_mode == 'shuffle':
        _rand.shuffle(questions)
    elif quiz.randomize_mode == 'random' and len(questions) > 1:
        _rand.shuffle(questions)
    return questions


def _try_complete_lesson(progress, lesson):
    """Mark lesson completed only when watch time meets the server threshold."""
    if progress.status == 'completed':
        return True
    if _is_link_lesson(lesson):
        cfg = _link_lesson_config(lesson)
        if cfg.get('require_open') and not getattr(progress, 'link_opened_at', None):
            return False
        watched = _link_effective_watch(progress, lesson, cfg)
        req_sec = int(cfg.get('min_seconds') or 0)
        if watched >= req_sec:
            progress.watch_seconds = max(progress.watch_seconds or 0, req_sec if req_sec else watched)
            progress.status = 'completed'
            progress.completed_at = datetime.now()
            return True
        return False
    req_sec = _lesson_completion_threshold(lesson)
    if _effective_watch_seconds(progress, lesson) >= req_sec:
        progress.status = 'completed'
        progress.completed_at = datetime.now()
        return True
    return False


def _parse_lesson_access_mode(value):
    mode = (value or 'inherit').strip().lower()
    return mode if mode in ('inherit', 'sequential', 'free') else 'inherit'


def _sequential_lessons_enabled(course=None):
    """Whether learners must finish prior lessons before opening the next.

    Per-course `lesson_access_mode` overrides global/custom AC when set to
    sequential or free; inherit uses ac_sequential_lessons from AC settings.
    """
    if course is not None:
        mode = _parse_lesson_access_mode(getattr(course, 'lesson_access_mode', None))
        if mode == 'free':
            return False
        if mode == 'sequential':
            return True
    settings = _ac_settings_for_course(course) if course else _global_ac_settings()
    return settings.get('ac_sequential_lessons', 'true') == 'true'


def _previous_incomplete_lesson(user_id, course, lesson):
    """First prior lesson (ordered) not completed, or None if sequential access OK."""
    if not _sequential_lessons_enabled(course):
        return None
    for prev in _ordered_lessons(course):
        if prev.id == lesson.id:
            return None
        if not _lesson_fully_complete(user_id, prev):
            return prev
    return None


def _lesson_progress_access(lesson_id, user_id):
    """
    Validate enrollment + course visibility + pre-test + sequential lock for progress APIs.
    Returns (lesson, error_message) — error_message is None when allowed.
    """
    lesson = LMSLesson.query.get(lesson_id)
    if not lesson:
        return None, 'Lesson not found'
    course = lesson.course
    if not course or not _course_visible_to_user(course):
        return None, 'Course not available'
    if not _get_enrollment(user_id, course.id):
        return None, 'Not enrolled'
    if not _pre_test_requirement_met(user_id, course.id):
        return None, 'Pre-test required'
    if _previous_incomplete_lesson(user_id, course, lesson):
        return None, 'Sequential lock'
    return lesson, None


def _lesson_stream_allowed(user_id, lesson):
    """Allow streaming for enrolled learners or published preview lessons."""
    course = lesson.course
    if not course or not _course_visible_to_user(course):
        return False
    if _get_enrollment(user_id, course.id):
        _, err = _lesson_progress_access(lesson.id, user_id)
        return err is None
    return bool(lesson.is_preview and course.is_published)


def _proxy_remote_video(remote_url):
    """Proxy external MP4 with Range support — raw URL never sent to client."""
    if not is_safe_remote_video_url(remote_url):
        abort(403)
    headers = {}
    range_header = request.headers.get('Range')
    if range_header:
        headers['Range'] = range_header
    try:
        upstream = http_requests.get(
            remote_url, headers=headers, stream=True, timeout=(5, 120)
        )
    except http_requests.RequestException:
        abort(502)
    if upstream.status_code not in (200, 206):
        upstream.close()
        abort(502)
    skip = {'content-encoding', 'transfer-encoding', 'connection'}
    resp_headers = {
        k: v for k, v in upstream.headers.items()
        if k.lower() not in skip
    }

    def generate():
        try:
            for chunk in upstream.iter_content(chunk_size=65536):
                if chunk:
                    yield chunk
        finally:
            upstream.close()

    return Response(generate(), status=upstream.status_code, headers=resp_headers)


def _serve_direct_lesson_video(lesson):
    """Stream direct MP4 from local static or proxied remote URL."""
    embed_url, vt = normalize_video_url(lesson.video_url, lesson.video_type)
    if vt != 'direct' or not embed_url:
        abort(400)
    kind, target = resolve_direct_video_source(embed_url)
    if kind == 'local':
        if not local_video_abspath(current_app, target):
            abort(404)
        return send_from_directory(
            os.path.join(current_app.root_path, 'static'),
            target,
            conditional=True,
        )
    if kind == 'remote':
        return _proxy_remote_video(target)
    abort(404)


def _get_or_create_session_token(user_id, lesson_id, progress):
    """Reuse recent session token on reload; rotate when stale."""
    token_key = f'lms_token_{lesson_id}'
    existing = session.get(token_key)
    if existing:
        hb = VideoHeartbeat.query.filter_by(
            session_token=existing, user_id=user_id, lesson_id=lesson_id
        ).first()
        if hb and hb.created_at and (datetime.now() - hb.created_at).total_seconds() < 7200:
            hb.last_heartbeat_at = datetime.now()
            db.session.commit()
            return existing
    VideoHeartbeat.query.filter_by(user_id=user_id, lesson_id=lesson_id).delete()
    session_token = str(uuid.uuid4())
    session[token_key] = session_token
    lesson = LMSLesson.query.get(lesson_id)
    if lesson and _embed_anti_skip_enabled(lesson):
        initial_client = float((progress.watch_seconds if progress else 0) or 0)
    else:
        initial_client = float((progress.last_position if progress else 0) or 0)
    heartbeat = VideoHeartbeat(
        user_id=user_id,
        lesson_id=lesson_id,
        session_token=session_token,
        last_heartbeat_at=datetime.now(),
        last_client_time=initial_client,
    )
    db.session.add(heartbeat)
    db.session.commit()
    return session_token


def _progress_json(progress, lesson, cert=None, badges_awarded=None):
    """Standard progress API payload."""
    watch = progress.watch_seconds if progress else 0
    payload = {
        'success': True,
        'max_position': progress.max_position if progress else 0,
        'watch_seconds': watch,
        'is_completed': progress.status == 'completed' if progress else False,
        'required_watch_seconds': _lesson_completion_threshold(lesson),
        'certificate_issued': cert is not None,
        'cert_code': cert.cert_code if cert else None,
        'badges_awarded': badges_awarded or [],
    }
    if _is_link_lesson(lesson):
        cfg = _link_lesson_config(lesson)
        payload['watch_seconds'] = _link_effective_watch(progress, lesson, cfg) if progress else 0
        payload['link_opened'] = bool(progress and getattr(progress, 'link_opened_at', None))
        payload['link_min_seconds'] = cfg.get('min_seconds') or 0
        payload['link_require_open'] = bool(cfg.get('require_open'))
        payload['link_count_while_away'] = bool(cfg.get('count_while_away'))
        payload['link_iframe_enabled'] = bool(cfg.get('iframe_enabled'))
        payload['link_iframe_auto_fallback'] = bool(cfg.get('iframe_auto_fallback'))
        payload['link_require_presence'] = bool(cfg.get('require_presence'))
        payload['link_idle_pause_seconds'] = int(cfg.get('idle_pause_seconds') or 90)
        payload['embed_hint'] = cfg.get('embed_hint') or 'unknown'
    return payload


def _parse_mandatory_targets(form):
    """Build mandatory_targets_json from admin form fields."""
    depts = [x.strip() for x in (form.get('mandatory_departments') or '').split(',') if x.strip()]
    pcs = [x.strip() for x in (form.get('mandatory_personal_classes') or '').split(',') if x.strip()]
    if not depts and not pcs:
        return None
    return json.dumps({'departments': depts, 'personal_classes': pcs}, ensure_ascii=False)


def _quiz_access_allowed(user_id, course, quiz, quiz_type):
    """Mirror take_quiz access rules for submit_quiz."""
    from app.lms_extensions import path_course_block_info
    if not _course_visible_to_user(course):
        return False, 'Course not available'
    enrollment = LMSEnrollment.query.filter_by(user_id=user_id, course_id=course.id).first()
    if not enrollment:
        return False, 'Please enroll first'

    block = path_course_block_info(user_id, course.id)
    if block:
        return False, block['message']

    if quiz_type != 'pre_test' and not _pre_test_requirement_met(user_id, course.id):
        return False, 'Please complete Pre-Test first'

    if quiz_type == 'post_test':
        for lesson in course.lessons:
            if not _lesson_fully_complete(user_id, lesson):
                return False, 'Please complete all lessons (and required quizzes) before taking the Post-Test'

    if str(quiz_type).startswith('lesson_'):
        lesson_id_str = str(quiz_type).replace('lesson_', '', 1)
        if lesson_id_str.isdigit():
            lesson = LMSLesson.query.get(int(lesson_id_str))
            if lesson:
                prev = _previous_incomplete_lesson(user_id, course, lesson)
                if prev:
                    return False, 'Please complete prior lessons first'

    allowed_attempts, attempt_msg = _quiz_attempts_allowed(quiz, user_id)
    if not allowed_attempts:
        return False, attempt_msg

    return True, None


def _course_visible_to_user(course):
    """Published courses are public; drafts only for LMS admins."""
    if course.is_published:
        return True
    return current_user.is_authenticated and current_user.has_lms_access


@lms_bp.errorhandler(CSRFError)
def lms_csrf_error(exc):
    wants_json = (
        request.is_json
        or request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        or (request.path or '').startswith('/lms/api/')
    )
    if wants_json:
        return jsonify({'error': 'csrf', 'message': 'เซสชันหมดอายุ กรุณารีเฟรชหน้า'}), 400
    flash('เซสชันหมดอายุ กรุณารีเฟรชหน้าแล้วลองใหม่', 'warning')
    return redirect(request.referrer or url_for('lms_bp.catalog')), 400


@lms_bp.before_request
def lms_maintenance_check():
    """Block LMS user routes during maintenance (admins exempt)."""
    if request.endpoint and request.endpoint.startswith('lms_bp.'):
        if request.endpoint in (
            'lms_bp.certificate_view',
            'lms_bp.verify_certificate',
        ):
            return None
        lms_status = get_setting('lms_status', 'normal')
        if lms_status == 'maintenance':
            if current_user.is_authenticated and current_user.has_lms_access:
                return None
            if current_user.is_authenticated:
                lms_msg = get_setting('lms_maintenance_message', 'ระบบ LMS ปิดปรับปรุงชั่วคราว')
                flash(lms_msg, 'warning')
                return redirect(url_for('main.index'))
            return redirect(url_for('auth.login'))
    return None


def check_and_issue_certificate(user_id, course_id):
    """Issue certificate when all lessons done, enrolled, and post-test passed (if required)."""
    course = LMSCourse.query.get(course_id)
    if not course or not course.lessons:
        return None

    enrollment = _get_enrollment(user_id, course_id)
    if not enrollment:
        return None

    if not _required_post_test_passed(user_id, course_id):
        return None

    if not _all_required_lesson_quizzes_passed(user_id, course_id):
        return None

    lesson_ids = [l.id for l in course.lessons]
    completed = LMSProgress.query.filter(
        LMSProgress.user_id == user_id,
        LMSProgress.lesson_id.in_(lesson_ids),
        LMSProgress.status == 'completed'
    ).count()

    if completed < len(lesson_ids):
        return None

    existing = LMSCertificate.query.filter_by(user_id=user_id, course_id=course_id).first()
    if existing:
        if enrollment.status != 'completed':
            enrollment.status = 'completed'
            enrollment.completed_at = datetime.now()
            db.session.commit()
        return existing

    if enrollment.status != 'completed':
        enrollment.status = 'completed'
        enrollment.completed_at = datetime.now()

    cert = LMSCertificate(
        user_id=user_id,
        course_id=course_id,
        cert_code=generate_cert_code()
    )
    db.session.add(cert)
    try:
        db.session.commit()
        return cert
    except IntegrityError:
        db.session.rollback()
        return LMSCertificate.query.filter_by(user_id=user_id, course_id=course_id).first()


# ============================================================
# User Routes — Course Catalog
# ============================================================

@lms_bp.route('/lms/')
@login_required
def catalog():
    """หน้าแคตตาล็อกหลักสูตร"""
    # Maintenance mode check
    lms_status = get_setting('lms_status', 'normal')
    if lms_status == 'maintenance' and not current_user.has_lms_access:
        lms_msg = get_setting('lms_maintenance_message', 'ระบบ LMS ปิดปรับปรุงชั่วคราว')
        flash(lms_msg, 'warning')
        return redirect(url_for('main.index'))
    search = request.args.get('q', '').strip()
    cat_id = request.args.get('category', type=int)
    difficulty = request.args.get('difficulty', '')

    query = LMSCourse.query.filter_by(is_published=True).filter(
        or_(LMSCourse.is_archived == False, LMSCourse.is_archived.is_(None))
    )

    if search:
        safe = _escape_ilike_pattern(search)
        query = query.filter(LMSCourse.title.ilike(f'%{safe}%', escape='\\'))
    if cat_id:
        query = query.filter_by(category_id=cat_id)
    if difficulty:
        query = query.filter_by(difficulty=difficulty)

    courses = query.order_by(LMSCourse.created_at.desc()).all()
    categories = LMSCategory.query.filter_by(is_active=True).order_by(LMSCategory.order_index).all()
    featured = LMSCourse.query.filter_by(is_published=True, is_featured=True).filter(
        or_(LMSCourse.is_archived == False, LMSCourse.is_archived.is_(None))
    ).limit(6).all()

    # Get user enrollments for "Continue Learning" section
    my_enrollments = []
    resume_urls = {}
    if current_user.is_authenticated:
        my_enrollments = LMSEnrollment.query.filter_by(
            user_id=current_user.id, status='in_progress'
        ).order_by(LMSEnrollment.enrolled_at.desc()).limit(4).all()
        resume_urls = _resume_urls_map(my_enrollments)

    from app.lms_extensions import recommend_courses
    recommendations = recommend_courses(current_user.id, 4) if current_user.is_authenticated else []

    return render_template('lms_catalog.html',
                           courses=courses, categories=categories,
                           featured=featured, my_enrollments=my_enrollments,
                           resume_urls=resume_urls, recommendations=recommendations,
                           search=search, selected_category=cat_id,
                           selected_difficulty=difficulty)


def _lesson_access_locked(user_id, course, lesson):
    """True when sequential mode blocks this lesson until prior lessons finish."""
    if not _sequential_lessons_enabled(course):
        return False
    for prev in _ordered_lessons(course):
        if prev.id == lesson.id:
            return False
        if not _lesson_fully_complete(user_id, prev):
            return True
    return False


def _lesson_progress_percent(progress, lesson):
    """Lesson watch % for course detail UI."""
    if not progress:
        return 0
    if progress.status == 'completed':
        return 100
    total_sec = lesson.display_duration_seconds
    watch_pct = (progress.watch_seconds or 0) / total_sec * 100
    pos_pct = (progress.max_position or 0) / total_sec * 100
    return min(100, max(watch_pct, pos_pct))


@lms_bp.route('/lms/course/<int:course_id>')
@login_required
def course_detail(course_id):
    """หน้ารายละเอียดหลักสูตร"""
    course = LMSCourse.query.get_or_404(course_id)
    if not _course_visible_to_user(course):
        flash('หลักสูตรนี้ยังไม่เปิดเผย', 'warning')
        return redirect(url_for('lms_bp.catalog'))
    enrollment = LMSEnrollment.query.filter_by(
        user_id=current_user.id, course_id=course_id
    ).first()

    # Progress per lesson (single query)
    lesson_progress = {}
    lesson_quiz_status = {}
    if enrollment and course.lessons:
        lesson_ids = [l.id for l in course.lessons]
        for prog in LMSProgress.query.filter(
            LMSProgress.user_id == current_user.id,
            LMSProgress.lesson_id.in_(lesson_ids),
        ).all():
            lesson_progress[prog.lesson_id] = prog
        for lesson in course.lessons:
            rq = _lesson_required_quiz(lesson.id, course_id)
            if rq:
                passed = LMSQuizAttempt.query.filter_by(
                    quiz_id=rq.id, user_id=current_user.id, passed=True
                ).first() is not None
                lesson_quiz_status[lesson.id] = {'required': True, 'passed': passed, 'quiz': rq}
            else:
                lesson_quiz_status[lesson.id] = {'required': False, 'passed': True, 'quiz': None}

    # Ratings
    ratings = LMSCourseRating.query.filter_by(course_id=course_id).order_by(
        LMSCourseRating.created_at.desc()
    ).limit(10).all()
    user_rating = LMSCourseRating.query.filter_by(
        user_id=current_user.id, course_id=course_id
    ).first()

    # Certificate
    certificate = LMSCertificate.query.filter_by(
        user_id=current_user.id, course_id=course_id
    ).first()

    # Quizzes
    pre_test = LMSQuiz.query.filter_by(course_id=course_id, quiz_type='pre_test', is_active=True).first()
    post_test = LMSQuiz.query.filter_by(course_id=course_id, quiz_type='post_test', is_active=True).first()
    pre_test_attempt = None
    post_test_attempt = None
    if pre_test:
        pre_test_attempt = LMSQuizAttempt.query.filter_by(
            quiz_id=pre_test.id, user_id=current_user.id
        ).order_by(LMSQuizAttempt.completed_at.desc()).first()
    if post_test:
        post_test_attempt = LMSQuizAttempt.query.filter_by(
            quiz_id=post_test.id, user_id=current_user.id
        ).order_by(LMSQuizAttempt.completed_at.desc()).first()

    # Pre-test enforcement flag (only after enrollment) — complete = unlock lessons
    pre_test_required_not_done = False
    if enrollment and pre_test and getattr(pre_test, 'is_required', False):
        if not _pre_test_completed(current_user.id, pre_test.id):
            pre_test_required_not_done = True

    # Check if all lessons are completed (for post-test lock)
    all_lessons_completed = False
    if enrollment and course.lessons:
        completed_count = sum(
            1 for lesson in course.lessons
            if _lesson_fully_complete(current_user.id, lesson)
        )
        all_lessons_completed = (completed_count >= len(list(course.lessons)))

    post_test_required_not_done = False
    if post_test and getattr(post_test, 'is_required', True) and all_lessons_completed:
        post_passed = LMSQuizAttempt.query.filter_by(
            quiz_id=post_test.id, user_id=current_user.id, passed=True
        ).first()
        if not post_passed:
            post_test_required_not_done = True

    from app.lms_extensions import path_course_block_info
    path_block = path_course_block_info(current_user.id, course_id)

    sorted_lessons = _ordered_lessons(course)
    lesson_locked = {}
    if enrollment:
        for lesson in sorted_lessons:
            lesson_locked[lesson.id] = _lesson_access_locked(current_user.id, course, lesson)

    lms_settings = _ac_settings_for_course(course)

    return render_template('lms_course_detail.html',
                           course=course, enrollment=enrollment,
                           sorted_lessons=sorted_lessons,
                           lesson_locked=lesson_locked,
                           sequential_lessons=_sequential_lessons_enabled(course),
                           lesson_progress=lesson_progress,
                           lesson_quiz_status=lesson_quiz_status,
                           lms_settings=lms_settings,
                           ratings=ratings,
                           user_rating=user_rating, certificate=certificate,
                           pre_test=pre_test, post_test=post_test,
                           pre_test_attempt=pre_test_attempt, post_test_attempt=post_test_attempt,
                           pre_test_required_not_done=pre_test_required_not_done,
                           post_test_required_not_done=post_test_required_not_done,
                           all_lessons_completed=all_lessons_completed,
                           path_block=path_block)


@lms_bp.route('/lms/course/<int:course_id>/enroll', methods=['POST'])
@login_required
def enroll(course_id):
    """ลงทะเบียนเรียน"""
    course = LMSCourse.query.get_or_404(course_id)
    if not _course_visible_to_user(course):
        flash('หลักสูตรนี้ยังไม่เปิดให้ลงทะเบียน', 'warning')
        return redirect(url_for('lms_bp.catalog'))
    from app.lms_extensions import prerequisite_met, path_course_block_info
    if not prerequisite_met(current_user.id, course):
        flash('กรุณาเรียนจบหลักสูตรที่กำหนดไว้ก่อน', 'warning')
        return redirect(url_for('lms_bp.course_detail', course_id=course_id))
    path_block = path_course_block_info(current_user.id, course_id)
    if path_block:
        flash(path_block['message'], 'warning')
        return redirect(url_for('lms_bp.course_detail', course_id=course_id))
    existing = LMSEnrollment.query.filter_by(user_id=current_user.id, course_id=course_id).first()
    if existing:
        flash('คุณลงทะเบียนหลักสูตรนี้แล้ว', 'info')
    else:
        try:
            enrollment = LMSEnrollment(
                user_id=current_user.id, course_id=course_id,
                enrollment_source='self'
            )
            db.session.add(enrollment)
            db.session.commit()
            flash(f'ลงทะเบียน "{course.title}" สำเร็จ!', 'success')
        except IntegrityError:
            db.session.rollback()
            flash('คุณลงทะเบียนหลักสูตรนี้แล้ว', 'info')
        except Exception:
            db.session.rollback()
            flash('ไม่สามารถลงทะเบียนได้ กรุณาลองใหม่', 'danger')
    return redirect(url_for('lms_bp.course_detail', course_id=course_id))


# ============================================================
# User Routes — Lesson Player
# ============================================================

@lms_bp.route('/lms/lesson')
@lms_bp.route('/lms/lesson/')
@login_required
def lesson_player_home():
    """`/lms/lesson/` has no id — continue the latest in-progress course."""
    enr = LMSEnrollment.query.filter_by(
        user_id=current_user.id, status='in_progress'
    ).order_by(LMSEnrollment.enrolled_at.desc()).first()
    if enr:
        return redirect(_resume_url_for_enrollment(enr))
    return redirect(url_for('lms_bp.my_courses'))


@lms_bp.route('/lms/lesson/<int:lesson_id>')
@login_required
def lesson_player(lesson_id):
    """หน้า Video Player"""
    lesson = LMSLesson.query.get_or_404(lesson_id)
    course = lesson.course
    preview_only = False

    enrollment = _get_enrollment(current_user.id, course.id)
    if not enrollment:
        if lesson.is_preview and course.is_published:
            preview_only = True
        else:
            flash('กรุณาลงทะเบียนก่อนเข้าเรียน', 'warning')
            return redirect(url_for('lms_bp.course_detail', course_id=course.id))
    elif not _course_visible_to_user(course):
        flash('หลักสูตรนี้ยังไม่เปิดเผย', 'warning')
        return redirect(url_for('lms_bp.catalog'))

    if enrollment:
        from app.lms_extensions import path_course_block_info
        path_block = path_course_block_info(current_user.id, course.id)
        if path_block:
            flash(path_block['message'], 'warning')
            return redirect(url_for('lms_bp.course_detail', course_id=course.id))

    if enrollment and not _pre_test_requirement_met(current_user.id, course.id):
        flash('กรุณาทำ Pre-Test ให้เสร็จก่อนเข้าเรียน (ไม่ต้องได้คะแนนผ่าน)', 'warning')
        return redirect(url_for('lms_bp.course_detail', course_id=course.id))

    progress = None
    if not preview_only:
        progress = LMSProgress.query.filter_by(
            user_id=current_user.id, lesson_id=lesson_id
        ).first()
        if not progress:
            progress = LMSProgress(
                user_id=current_user.id,
                lesson_id=lesson_id,
                status='in_progress',
                started_at=datetime.now()
            )
            db.session.add(progress)
            db.session.commit()

        blocked = _previous_incomplete_lesson(current_user.id, course, lesson)
        if blocked:
            flash('กรุณาเรียนบทเรียนก่อนหน้าให้เสร็จก่อน', 'warning')
            return redirect(url_for('lms_bp.lesson_player', lesson_id=blocked.id))

    all_lessons = _ordered_lessons(course)
    lesson_progresses = {}
    lesson_locked = {}
    lesson_fully_complete = {}
    for l in all_lessons:
        p = LMSProgress.query.filter_by(user_id=current_user.id, lesson_id=l.id).first()
        lesson_progresses[l.id] = p
        if not preview_only:
            lesson_locked[l.id] = _lesson_access_locked(current_user.id, course, l)
            lesson_fully_complete[l.id] = _lesson_fully_complete(current_user.id, l)
        else:
            lesson_locked[l.id] = False
            lesson_fully_complete[l.id] = False

    lms_settings = _ac_settings_for_course(course)
    link_cfg = _link_lesson_config(lesson) if _is_link_lesson(lesson) else None

    session_token = _get_or_create_session_token(
        current_user.id, lesson_id, progress
    ) if not preview_only else ''

    video_info = get_video_embed_info(lesson.video_url, lesson.video_type)
    has_video = bool(lesson.video_url and video_info.get('valid'))
    youtube_id = extract_youtube_id(video_info.get('embed_url') or lesson.video_url or '')
    if has_video and (lesson.video_type or '').strip().lower() == 'youtube':
        _sync_youtube_lesson_duration(lesson)
    elif has_video and (lesson.video_type or '').strip().lower() == 'canva':
        _sync_canva_lesson_duration(lesson)
    dur_sec = _lesson_duration_seconds(lesson)
    effective_duration = max(1, int(math.ceil(dur_sec / 60)))
    required_watch_seconds = _lesson_completion_threshold(lesson)

    direct_stream_url = None
    if video_info.get('video_type') == 'direct' and has_video:
        stream_tok = generate_lesson_stream_token(
            lesson.id, current_user.id, current_app.config['SECRET_KEY']
        )
        direct_stream_url = url_for(
            'lms_bp.lesson_stream', lesson_id=lesson.id, token=stream_tok
        )

    return render_template('lms_player.html',
                           lesson=lesson, course=course, progress=progress,
                           all_lessons=all_lessons, lesson_progresses=lesson_progresses,
                           lesson_locked=lesson_locked,
                           lesson_fully_complete=lesson_fully_complete,
                           enrollment=enrollment, preview_only=preview_only,
                           lms_settings=lms_settings,
                           session_token=session_token, video_info=video_info,
                           has_video=has_video, youtube_id=youtube_id,
                           effective_duration=effective_duration,
                           duration_seconds=dur_sec,
                           required_watch_seconds=required_watch_seconds,
                           direct_stream_url=direct_stream_url,
                           link_cfg=link_cfg,
                           cert_url_base=url_for('lms_bp.certificate_view', cert_code='__CERT__'))


@lms_bp.route('/lms/lesson/<int:lesson_id>/stream')
@login_required
def lesson_stream(lesson_id):
    """Signed proxy for direct MP4 — hides raw video URL from page source."""
    token = request.args.get('token', '')
    payload = verify_lesson_stream_token(token, current_app.config['SECRET_KEY'])
    if not payload or payload.get('lid') != lesson_id or payload.get('uid') != current_user.id:
        abort(403)
    lesson = LMSLesson.query.get_or_404(lesson_id)
    if not _lesson_stream_allowed(current_user.id, lesson):
        abort(403)
    return _serve_direct_lesson_video(lesson)


@lms_bp.route('/lms/lesson/<int:lesson_id>/stream-token', methods=['POST'])
@login_required
def lesson_stream_token_refresh(lesson_id):
    """Refresh signed stream URL (e.g. after token expiry during long sessions)."""
    lesson = LMSLesson.query.get_or_404(lesson_id)
    if not _lesson_stream_allowed(current_user.id, lesson):
        return jsonify({'error': 'Forbidden'}), 403
    _, vt = normalize_video_url(lesson.video_url, lesson.video_type)
    if vt != 'direct':
        return jsonify({'error': 'Not a direct video lesson'}), 400
    token = generate_lesson_stream_token(
        lesson.id, current_user.id, current_app.config['SECRET_KEY']
    )
    return jsonify({
        'token': token,
        'stream_url': url_for('lms_bp.lesson_stream', lesson_id=lesson.id, token=token),
    })


@lms_bp.route('/lms/lesson/<int:lesson_id>/progress', methods=['POST'])
@login_required
def update_progress(lesson_id):
    """AJAX: อัปเดตความก้าวหน้า"""
    data = request.get_json()
    if not data:
        return jsonify({'error': 'No data'}), 400

    # Validate session token (anti-cheat: prevents API replay)
    client_token = data.get('session_token', '')
    if not _validate_lms_session_token(lesson_id, client_token):
        print(f"[LMS Anti-Cheat] Invalid/missing token for user {current_user.id} lesson {lesson_id}")
        return jsonify({'error': 'Session expired, please reload'}), 403

    lesson, access_err = _lesson_progress_access(lesson_id, current_user.id)
    if access_err:
        code = 404 if access_err == 'Lesson not found' else 403
        return jsonify({'error': access_err}), code

    progress = LMSProgress.query.filter_by(
        user_id=current_user.id, lesson_id=lesson_id
    ).first()
    if not progress:
        progress = LMSProgress(
            user_id=current_user.id,
            lesson_id=lesson_id,
            started_at=datetime.now()
        )
        db.session.add(progress)

    position = data.get('position', 0)
    client_max = data.get('max_position', 0)

    position, client_max = _cap_embed_positions(lesson, progress, position, client_max)

    # Server-side validation: position can't jump too far beyond max_position
    allowed_max = (progress.max_position or 0) + 30  # 30s buffer for network delay
    if position > allowed_max:
        position = progress.max_position or 0

    progress.last_position = position

    # Update max_position — take the larger of server and client values
    # but never allow jumping more than 30s ahead of server's known max
    if client_max > (progress.max_position or 0):
        progress.max_position = min(client_max, allowed_max)
    if position > (progress.max_position or 0):
        progress.max_position = position

    # Save watch seconds with server-side rate limiting (never trust client status)
    client_watch = data.get('watch_seconds', 0)
    if _is_link_lesson(lesson):
        _apply_link_watch_progress(progress, lesson, client_watch)
    elif client_watch > (progress.watch_seconds or 0):
        progress.watch_seconds = _cap_watch_increment(progress, client_watch)
        _merge_trackable_watch_progress(progress, lesson)
    else:
        _merge_trackable_watch_progress(progress, lesson)

    if (getattr(lesson, 'content_type', None) or '') == 'checklist' and data.get('checklist_done'):
        if progress.status != 'completed':
            progress.status = 'completed'
            progress.completed_at = datetime.now()
    if progress.status != 'completed':
        progress.status = 'in_progress'
    _try_complete_lesson(progress, lesson)

    db.session.commit()

    # Check if all lessons completed → issue certificate
    cert = check_and_issue_certificate(current_user.id, lesson.course_id) if lesson else None

    # Auto-award badges on completion
    badges_awarded = []
    if cert:
        badges_awarded = check_and_award_badges(current_user.id)

    return jsonify(_progress_json(progress, lesson, cert, badges_awarded))


@lms_bp.route('/lms/lesson/<int:lesson_id>/link-open', methods=['POST'])
@login_required
def mark_link_open(lesson_id):
    """Record that the learner clicked to open an external-link lesson."""
    data = request.get_json(silent=True) or {}
    client_token = data.get('session_token', '')
    if not _validate_lms_session_token(lesson_id, client_token):
        return jsonify({'error': 'Session expired, please reload'}), 403

    lesson, access_err = _lesson_progress_access(lesson_id, current_user.id)
    if access_err:
        code = 404 if access_err == 'Lesson not found' else 403
        return jsonify({'error': access_err}), code
    if not _is_link_lesson(lesson) or not (lesson.external_url or '').strip():
        return jsonify({'error': 'Not an external-link lesson'}), 400

    progress = LMSProgress.query.filter_by(
        user_id=current_user.id, lesson_id=lesson_id
    ).first()
    if not progress:
        progress = LMSProgress(
            user_id=current_user.id,
            lesson_id=lesson_id,
            started_at=datetime.now(),
            status='in_progress',
        )
        db.session.add(progress)
    if not progress.link_opened_at:
        progress.link_opened_at = datetime.now()
    if progress.status != 'completed':
        progress.status = 'in_progress'
    _apply_link_watch_progress(progress, lesson, progress.watch_seconds or 0)
    _try_complete_lesson(progress, lesson)
    db.session.commit()

    cert = check_and_issue_certificate(current_user.id, lesson.course_id) if lesson else None
    badges_awarded = check_and_award_badges(current_user.id) if cert else []
    payload = _progress_json(progress, lesson, cert, badges_awarded)
    payload['external_url'] = lesson.external_url
    mode = (data.get('mode') or 'tab').strip().lower()
    if mode not in ('iframe', 'tab'):
        mode = 'tab'
    payload['mode'] = mode
    payload['embed_hint'] = _link_embed_hint(lesson.external_url)
    payload['ok'] = True
    return jsonify(payload)


@lms_bp.route('/lms/lesson/<int:lesson_id>/link-embed-probe', methods=['GET'])
@login_required
def link_embed_probe(lesson_id):
    """Probe whether an external-link lesson URL allows iframe embedding."""
    lesson, access_err = _lesson_progress_access(lesson_id, current_user.id)
    if access_err:
        code = 404 if access_err == 'Lesson not found' else 403
        return jsonify({'error': access_err}), code
    if not _is_link_lesson(lesson) or not (lesson.external_url or '').strip():
        return jsonify({'error': 'Not an external-link lesson'}), 400
    url = lesson.external_url.strip()
    static_hint = _link_embed_hint(url)
    live_hint = static_hint if static_hint == 'unlikely' else _probe_frame_headers(url)
    from urllib.parse import urlparse
    host = ''
    try:
        host = (urlparse(url).netloc or '').lower()
    except Exception:
        host = ''
    return jsonify({
        'ok': True,
        'external_url': url,
        'host': host,
        'embed_hint': live_hint,
        'static_hint': static_hint,
    })


@lms_bp.route('/lms/lesson/<int:lesson_id>/sync-duration', methods=['POST'])
@login_required
def sync_lesson_duration(lesson_id):
    """Sync clip duration from YouTube IFrame API or HTML5 metadata."""
    data = request.get_json() or {}
    client_token = data.get('session_token', '')
    if not _validate_lms_session_token(lesson_id, client_token):
        return jsonify({'error': 'Session expired, please reload'}), 403

    lesson, access_err = _lesson_progress_access(lesson_id, current_user.id)
    if access_err:
        code = 404 if access_err == 'Lesson not found' else 403
        return jsonify({'error': access_err}), code

    duration_seconds = int(data.get('duration_seconds', 0) or 0)
    if duration_seconds < 30 or duration_seconds > 86400:
        return jsonify({'error': 'Invalid duration'}), 400

    _apply_lesson_duration_seconds(lesson, duration_seconds)
    return jsonify({
        'ok': True,
        'duration_seconds': duration_seconds,
        'duration_minutes': lesson.duration_minutes,
        'required_watch_seconds': _lesson_completion_threshold(lesson),
    })


@lms_bp.route('/lms/heartbeat', methods=['POST'])
@login_required
def video_heartbeat():
    """
    Anti-Cheat Heartbeat: ตรวจสอบว่าเวลาที่ผ่านจริง (server wall-clock)
    สัมพันธ์กับเวลาที่ client รายงาน (video current_time) หรือไม่
    """
    data = request.get_json()
    if not data:
        return jsonify({'error': 'No data'}), 400

    client_token = data.get('session_token', '')
    current_time = float(data.get('current_time', 0))
    lesson_id = int(data.get('lesson_id', 0))

    if not client_token or not lesson_id:
        return jsonify({'error': 'Missing parameters'}), 400

    if not _validate_lms_session_token(lesson_id, client_token):
        return jsonify({'error': 'Invalid session, please reload'}), 403

    # Look up heartbeat record
    hb = VideoHeartbeat.query.filter_by(
        session_token=client_token,
        user_id=current_user.id,
        lesson_id=lesson_id
    ).first()

    if not hb:
        return jsonify({'error': 'Invalid session, please reload'}), 403

    lesson, access_err = _lesson_progress_access(lesson_id, current_user.id)
    if access_err:
        code = 404 if access_err == 'Lesson not found' else 403
        return jsonify({'error': access_err, 'ok': False}), code

    now = datetime.now()
    elapsed_seconds = (now - hb.last_heartbeat_at).total_seconds()
    cheat_params = _heartbeat_cheat_params(lesson)
    use_watch_tracking = _embed_anti_skip_enabled(lesson)

    if use_watch_tracking:
        client_delta = float(data.get('watch_seconds', 0)) - (hb.last_client_time or 0)
    else:
        client_delta = current_time - hb.last_client_time

    is_suspicious = False
    session_age = (now - hb.created_at).total_seconds() if hb.created_at else 999

    if (cheat_params['enabled']
        and session_age > cheat_params['grace_period']
        and client_delta > 0
        and elapsed_seconds >= cheat_params['min_elapsed']):
        limit = elapsed_seconds * cheat_params['multiplier'] + cheat_params['tolerance']
        if client_delta > limit:
            is_suspicious = True
            hb.cheat_flags = (hb.cheat_flags or 0) + 1
            print(f"[LMS Anti-Cheat] Suspicious: User {current_user.id} lesson {lesson_id}: "
                  f"client_delta={client_delta:.1f}s but elapsed={elapsed_seconds:.1f}s "
                  f"(flags: {hb.cheat_flags})")

            flags = hb.cheat_flags or 0
            if flags == 1 or flags % 3 == 0 or flags >= cheat_params['cheat_threshold']:
                from app.lms_extensions import log_anticheat_event
                log_anticheat_event(
                    current_user.id, 'heartbeat_cheat',
                    course_id=lesson.course_id, lesson_id=lesson_id,
                    details={
                        'flags': flags,
                        'client_delta': round(client_delta, 1),
                        'elapsed': round(elapsed_seconds, 1),
                    },
                    severity='high' if flags >= cheat_params['hard_block_flags'] else 'warning',
                )

            if hb.cheat_flags >= cheat_params['hard_block_flags']:
                return jsonify({
                    'ok': False,
                    'cheat_detected': True,
                    'message': 'ตรวจพบการโกง ระบบจะบันทึกและแจ้ง Admin'
                }), 403

    hb.last_heartbeat_at = now
    if use_watch_tracking:
        hb.last_client_time = float(data.get('watch_seconds', 0))
    else:
        hb.last_client_time = current_time

    # Update progress if valid
    progress = LMSProgress.query.filter_by(
        user_id=current_user.id, lesson_id=lesson_id
    ).first()

    cert = None
    if progress and not is_suspicious:
        if use_watch_tracking:
            client_ws = int(data.get('watch_seconds', 0))
            if client_ws > (progress.watch_seconds or 0):
                max_possible = _lesson_duration_seconds(lesson)
                capped = _cap_watch_increment(progress, client_ws)
                progress.watch_seconds = min(capped, max_possible)
            cap = (progress.watch_seconds or 0) + 15
            progress.last_position = min(progress.last_position or 0, cap)
            progress.max_position = min(progress.max_position or 0, cap)
        else:
            if current_time > (progress.last_position or 0):
                allowed_max = (progress.max_position or 0) + 15
                progress.last_position = min(int(current_time), allowed_max)

            if int(current_time) > (progress.max_position or 0):
                max_allowed = (progress.max_position or 0) + int(elapsed_seconds) + 5
                progress.max_position = min(int(current_time), max_allowed)

            client_ws = int(data.get('watch_seconds', 0))
            if _is_link_lesson(lesson):
                _apply_link_watch_progress(progress, lesson, client_ws)
            elif client_ws > (progress.watch_seconds or 0):
                max_possible = _lesson_duration_seconds(lesson)
                capped = _cap_watch_increment(progress, client_ws)
                progress.watch_seconds = min(capped, max_possible)

        if not _is_link_lesson(lesson):
            _merge_trackable_watch_progress(progress, lesson)

        if progress.status != 'completed':
            progress.status = 'in_progress'
        if _try_complete_lesson(progress, lesson):
            cert = check_and_issue_certificate(current_user.id, lesson.course_id)

    db.session.commit()

    report_cheat = is_suspicious and (hb.cheat_flags or 0) >= cheat_params['cheat_threshold']

    payload = _progress_json(progress, lesson, cert)
    payload['ok'] = True
    payload['cheat_detected'] = report_cheat
    return jsonify(payload)


# ============================================================
# User Routes — My Courses
# ============================================================

@lms_bp.route('/lms/my-courses')
@login_required
def my_courses():
    """หลักสูตรของฉัน"""
    all_in_progress = LMSEnrollment.query.filter_by(
        user_id=current_user.id, status='in_progress'
    ).order_by(LMSEnrollment.enrolled_at.desc()).all()

    assigned_in_progress = [e for e in all_in_progress if e.is_assigned]
    self_in_progress = [e for e in all_in_progress if not e.is_assigned]

    completed = LMSEnrollment.query.filter_by(
        user_id=current_user.id, status='completed'
    ).order_by(LMSEnrollment.completed_at.desc()).all()

    certificates = LMSCertificate.query.filter_by(
        user_id=current_user.id
    ).order_by(LMSCertificate.issue_date.desc()).all()

    total_minutes = db.session.query(func.sum(LMSLesson.duration_minutes)).join(
        LMSProgress, LMSProgress.lesson_id == LMSLesson.id
    ).filter(
        LMSProgress.user_id == current_user.id,
        LMSProgress.status == 'completed'
    ).scalar() or 0

    badges = LMSUserBadge.query.filter_by(user_id=current_user.id).all()
    resume_urls = _resume_urls_map(all_in_progress + completed)

    default_tab = request.args.get('tab', '')
    if default_tab not in ('assigned', 'self', 'completed', 'certs'):
        default_tab = 'assigned' if assigned_in_progress else 'self'

    return render_template('lms_my_courses.html',
                           assigned_in_progress=assigned_in_progress,
                           self_in_progress=self_in_progress,
                           in_progress=all_in_progress,
                           completed=completed,
                           certificates=certificates, total_minutes=total_minutes,
                           badges=badges, resume_urls=resume_urls,
                           default_tab=default_tab)


# ============================================================
# User Routes — Certificate & Rating
# ============================================================

@lms_bp.route('/lms/certificate/<cert_code>')
def certificate_view(cert_code):
    """Public page: ตรวจสอบใบประกาศผ่าน QR Code"""
    cert = LMSCertificate.query.filter_by(cert_code=cert_code).first_or_404()
    is_owner = current_user.is_authenticated and cert.user_id == current_user.id
    is_staff = current_user.is_authenticated and current_user.has_lms_access
    can_download = is_owner or is_staff
    public_masked = not (is_owner or is_staff)
    display_name = (
        _mask_cert_recipient_name(cert.user.name if cert.user else '')
        if public_masked
        else (cert.user.name if cert.user else 'ผู้เรียน')
    )
    return render_template(
        'lms_certificate_view.html',
        cert=cert,
        can_download=can_download,
        public_masked=public_masked,
        display_name=display_name,
    )


@lms_bp.route('/lms/certificate/<cert_code>/print')
@login_required
def certificate_print(cert_code):
    """Print-friendly certificate (Save as PDF via browser)."""
    cert = LMSCertificate.query.filter_by(cert_code=cert_code).first_or_404()
    if cert.user_id != current_user.id and not current_user.has_lms_access:
        flash('ไม่มีสิทธิ์พิมพ์ใบประกาศนี้', 'danger')
        return redirect(url_for('lms_bp.certificate_view', cert_code=cert_code))
    return render_template('lms_certificate_print.html', cert=cert, auto_print=request.args.get('auto') == '1')


@lms_bp.route('/lms/course/<int:course_id>/rate', methods=['POST'])
@login_required
def rate_course(course_id):
    """ให้คะแนนหลักสูตร"""
    enrollment = _get_enrollment(current_user.id, course_id)
    if not enrollment or enrollment.status != 'completed':
        flash('ต้องเรียนจบหลักสูตรก่อนจึงจะรีวิวได้', 'warning')
        return redirect(url_for('lms_bp.course_detail', course_id=course_id))

    score = request.form.get('score', type=int)
    comment = request.form.get('comment', '').strip()

    if not score or score < 1 or score > 5:
        flash('กรุณาให้คะแนน 1-5 ดาว', 'warning')
        return redirect(url_for('lms_bp.course_detail', course_id=course_id))

    existing = LMSCourseRating.query.filter_by(
        user_id=current_user.id, course_id=course_id
    ).first()
    if existing:
        existing.score = score
        existing.comment = comment
    else:
        rating = LMSCourseRating(
            user_id=current_user.id,
            course_id=course_id,
            score=score,
            comment=comment
        )
        db.session.add(rating)

    db.session.commit()
    flash('ขอบคุณสำหรับรีวิว!', 'success')
    return redirect(url_for('lms_bp.course_detail', course_id=course_id))


@lms_bp.route('/lms/course/<int:course_id>/rate/delete', methods=['POST'])
@login_required
def delete_rating(course_id):
    """ลบรีวิวของตัวเอง"""
    rating = LMSCourseRating.query.filter_by(
        user_id=current_user.id, course_id=course_id
    ).first()
    if rating:
        db.session.delete(rating)
        db.session.commit()
        flash('ลบรีวิวแล้ว', 'info')
    return redirect(url_for('lms_bp.course_detail', course_id=course_id))


# ============================================================
# User Routes — Leaderboard
# ============================================================

_LMS_THAI_MONTHS = (
    '', 'มกราคม', 'กุมภาพันธ์', 'มีนาคม', 'เมษายน', 'พฤษภาคม', 'มิถุนายน',
    'กรกฎาคม', 'สิงหาคม', 'กันยายน', 'ตุลาคม', 'พฤศจิกายน', 'ธันวาคม',
)


@lms_bp.route('/lms/leaderboard')
@login_required
def leaderboard():
    """Leaderboard ประจำเดือน"""
    from app.lms_extensions import leaderboard_data
    now = datetime.now()
    dept = request.args.get('department', '')
    pc = request.args.get('pc', '')
    top_learners = leaderboard_data(
        month_only=True, department=dept or None, pc=pc or None, limit=15)
    depts = db.session.query(User.department).distinct().order_by(User.department).all()
    pcs = db.session.query(User.job_title).filter(User.job_title.isnot(None)).distinct().all()
    total_certs = LMSCertificate.query.count()
    total_courses = LMSCourse.query.filter_by(is_published=True).count()
    current_month = f'{_LMS_THAI_MONTHS[now.month]} {now.year}'
    return render_template('lms_leaderboard.html',
                           top_learners=top_learners,
                           total_certs=total_certs,
                           total_courses=total_courses,
                           current_month=current_month,
                           depts=[d[0] for d in depts if d[0]],
                           pcs=[p[0] for p in pcs if p[0]],
                           selected_dept=dept, selected_pc=pc)


# ============================================================
# Admin Routes — Dashboard
# ============================================================

def _dash_short(text, max_len=28):
    text = (text or '').strip()
    if len(text) <= max_len:
        return text
    return text[: max(1, max_len - 1)] + '…'


@lms_bp.route('/lms/admin/')
@login_required
@lms_admin_required
def admin_dashboard():
    """LMS Admin Dashboard"""
    from app.models import LMSAntiCheatEvent

    total_courses = LMSCourse.query.filter(
        or_(LMSCourse.is_archived == False, LMSCourse.is_archived.is_(None))
    ).count()
    published_courses = LMSCourse.query.filter_by(is_published=True, is_archived=False).count()
    draft_courses = max(0, total_courses - published_courses)
    total_enrollments = LMSEnrollment.query.count()
    total_completed = LMSEnrollment.query.filter_by(status='completed').count()
    in_progress = LMSEnrollment.query.filter_by(status='in_progress').count()
    total_certificates = LMSCertificate.query.count()
    total_categories = LMSCategory.query.filter_by(is_active=True).count()
    completion_rate = round((total_completed / total_enrollments * 100) if total_enrollments > 0 else 0, 1)

    overdue_q = LMSEnrollment.query.filter(
        LMSEnrollment.due_date.isnot(None),
        LMSEnrollment.status != 'completed',
        func.date(LMSEnrollment.due_date) < date.today(),
    )
    overdue_count = overdue_q.count()

    week_ago = datetime.now() - timedelta(days=7)
    anticheat_week = LMSAntiCheatEvent.query.filter(
        LMSAntiCheatEvent.created_at >= week_ago
    ).count()
    learners_active = db.session.query(func.count(func.distinct(LMSEnrollment.user_id))).scalar() or 0

    # Top courses — short labels for chart axis
    top_raw = db.session.query(
        LMSCourse.title,
        func.count(LMSEnrollment.id).label('cnt')
    ).join(LMSEnrollment).group_by(LMSCourse.title).order_by(desc('cnt')).limit(6).all()
    top_courses = [(_dash_short(t, 30), int(c or 0)) for t, c in top_raw]
    top_courses_full = [(t or '', int(c or 0)) for t, c in top_raw]

    # Department completion rates (for doughnut)
    dept_raw = db.session.query(
        User.department,
        func.count(LMSEnrollment.id).label('total'),
        func.sum(db.case((LMSEnrollment.status == 'completed', 1), else_=0)).label('completed')
    ).join(LMSEnrollment, LMSEnrollment.user_id == User.id).group_by(
        User.department
    ).all()
    dept_stats = []
    for dept, total, completed in dept_raw:
        if not dept:
            continue
        total_i = int(total or 0)
        done_i = int(completed or 0)
        rate = round(done_i / total_i * 100) if total_i else 0
        dept_stats.append((_dash_short(dept, 14), total_i, done_i, rate))
    dept_stats.sort(key=lambda x: x[3], reverse=True)
    dept_stats = dept_stats[:8]

    # Monthly trend (6 months) — used by dashboard chart
    now = datetime.now()
    month_labels, month_enroll, month_complete = [], [], []
    thai_m = ['ม.ค.', 'ก.พ.', 'มี.ค.', 'เม.ย.', 'พ.ค.', 'มิ.ย.',
              'ก.ค.', 'ส.ค.', 'ก.ย.', 'ต.ค.', 'พ.ย.', 'ธ.ค.']
    for i in range(5, -1, -1):
        m = now.month - i
        y = now.year
        if m <= 0:
            m += 12
            y -= 1
        month_labels.append(f'{thai_m[m - 1]} {str(y)[2:]}')
        month_enroll.append(LMSEnrollment.query.filter(
            extract('year', LMSEnrollment.enrolled_at) == y,
            extract('month', LMSEnrollment.enrolled_at) == m
        ).count())
        month_complete.append(LMSEnrollment.query.filter(
            LMSEnrollment.status == 'completed',
            extract('year', LMSEnrollment.completed_at) == y,
            extract('month', LMSEnrollment.completed_at) == m
        ).count())

    recent_enrollments = LMSEnrollment.query.order_by(
        LMSEnrollment.enrolled_at.desc()
    ).limit(8).all()

    overdue_items = overdue_q.order_by(LMSEnrollment.due_date.asc()).limit(6).all()

    attention = []
    if overdue_count:
        attention.append({
            'tone': 'danger',
            'icon': 'fa-clock',
            'title': f'เกินกำหนด {overdue_count} รายการ',
            'hint': 'ตรวจ Compliance / มอบหมาย',
            'url': url_for('lms_bp.admin_compliance', overdue='1'),
        })
    if anticheat_week:
        attention.append({
            'tone': 'warning',
            'icon': 'fa-shield-virus',
            'title': f'Anti-Cheat {anticheat_week} ครั้ง / 7 วัน',
            'hint': 'ตรวจเหตุการณ์ล่าสุด',
            'url': url_for('lms_bp.admin_anticheat_report', days='7'),
        })
    if draft_courses:
        attention.append({
            'tone': 'info',
            'icon': 'fa-eye-slash',
            'title': f'ฉบับร่าง {draft_courses} หลักสูตร',
            'hint': 'ยังไม่เผยแพร่',
            'url': url_for('lms_bp.admin_courses'),
        })
    if in_progress and completion_rate < 30 and total_enrollments >= 5:
        attention.append({
            'tone': 'muted',
            'icon': 'fa-chart-line',
            'title': f'อัตราสำเร็จ {completion_rate}%',
            'hint': f'กำลังเรียน {in_progress} คน',
            'url': url_for('lms_bp.admin_enrollments'),
        })

    return render_template(
        'lms_admin_dashboard.html',
        total_courses=total_courses,
        published_courses=published_courses,
        draft_courses=draft_courses,
        total_enrollments=total_enrollments,
        total_completed=total_completed,
        in_progress=in_progress,
        total_certificates=total_certificates,
        total_categories=total_categories,
        completion_rate=completion_rate,
        overdue_count=overdue_count,
        anticheat_week=anticheat_week,
        learners_active=learners_active,
        top_courses=top_courses,
        top_courses_full=top_courses_full,
        dept_stats=dept_stats,
        recent_enrollments=recent_enrollments,
        overdue_items=overdue_items,
        attention=attention,
        month_labels=month_labels,
        month_enroll=month_enroll,
        month_complete=month_complete,
        today_label=datetime.now().strftime('%d/%m/%Y'),
    )


# ============================================================
# Admin Routes — Course CRUD
# ============================================================

def _course_edit_payload(course):
    """Serialize course fields for the admin edit modal (JSON-safe)."""
    targets = {}
    if course.mandatory_targets_json:
        try:
            targets = json.loads(course.mandatory_targets_json)
        except (json.JSONDecodeError, TypeError):
            targets = {}
    return {
        'id': course.id,
        'title': course.title or '',
        'shortDesc': course.short_description or '',
        'desc': course.description or '',
        'catId': course.category_id,
        'diff': course.difficulty or 'beginner',
        'hours': course.estimated_hours or 0,
        'thumb': (getattr(course, 'display_thumbnail_url', None) or course.thumbnail_url or ''),
        'thumbStored': course.thumbnail_url or '',
        'pub': bool(course.is_published),
        'feat': bool(course.is_featured),
        'mandatory': bool(course.is_mandatory),
        'mandatoryDepts': ', '.join(targets.get('departments', []) or []),
        'mandatoryPcs': ', '.join(targets.get('personal_classes', []) or []),
        'prereq': course.prerequisite_course_id,
        'lessonAccess': (getattr(course, 'lesson_access_mode', None) or 'inherit'),
    }


def _course_edit_payloads(courses):
    return {c.id: _course_edit_payload(c) for c in courses}


@lms_bp.route('/lms/admin/courses')
@login_required
@lms_admin_required
def admin_courses():
    """จัดการหลักสูตร"""
    courses = LMSCourse.query.order_by(LMSCourse.created_at.desc()).all()
    categories = LMSCategory.query.filter_by(is_active=True).order_by(LMSCategory.order_index).all()
    return render_template(
        'lms_admin_courses.html',
        courses=courses,
        categories=categories,
        course_edit_payloads=_course_edit_payloads(courses),
    )


@lms_bp.route('/lms/admin/courses/create', methods=['POST'])
@login_required
@lms_admin_required
def admin_create_course():
    """สร้างหลักสูตรใหม่"""
    title = request.form.get('title', '').strip()
    if not title:
        flash('กรุณากรอกชื่อหลักสูตร', 'warning')
        return redirect(url_for('lms_bp.admin_courses'))

    course = LMSCourse(
        title=title,
        short_description=request.form.get('short_description', '').strip(),
        description=request.form.get('description', '').strip(),
        category_id=request.form.get('category_id', type=int) or None,
        difficulty=request.form.get('difficulty', 'beginner'),
        estimated_hours=request.form.get('estimated_hours', 0, type=float),
        is_published='is_published' in request.form,
        is_featured='is_featured' in request.form,
        is_mandatory='is_mandatory' in request.form,
        prerequisite_course_id=request.form.get('prerequisite_course_id', type=int) or None,
        mandatory_targets_json=_parse_mandatory_targets(request.form) if 'is_mandatory' in request.form else None,
        lesson_access_mode=_parse_lesson_access_mode(request.form.get('lesson_access_mode')),
        created_by=current_user.id
    )
    thumb = lms_image_from_request(folder='courses')
    if thumb == '__invalid__':
        flash('ไม่สามารถอัปโหลดรูปปก — ใช้ JPG/PNG/WebP/GIF', 'warning')
        return redirect(url_for('lms_bp.admin_courses'))
    course.thumbnail_url = thumb
    db.session.add(course)
    db.session.commit()

    log_action('lms.course.create', 'LMSCourse', course.id, {'title': title})
    flash(f'สร้างหลักสูตร "{title}" สำเร็จ!', 'success')
    return redirect(url_for('lms_bp.admin_courses'))


@lms_bp.route('/lms/admin/courses/<int:course_id>/edit', methods=['POST'])
@login_required
@lms_admin_required
def admin_edit_course(course_id):
    """แก้ไขหลักสูตร"""
    course = LMSCourse.query.get_or_404(course_id)
    course.title = request.form.get('title', course.title).strip()
    course.short_description = request.form.get('short_description', '').strip()
    course.description = request.form.get('description', '').strip()
    course.category_id = request.form.get('category_id', type=int) or None
    course.difficulty = request.form.get('difficulty', course.difficulty)
    course.estimated_hours = request.form.get('estimated_hours', 0, type=float)
    thumb = lms_image_from_request(existing=course.thumbnail_url, folder='courses')
    if thumb == '__invalid__':
        flash('ไม่สามารถอัปโหลดรูปปก — ใช้ JPG/PNG/WebP/GIF', 'warning')
        return redirect(url_for('lms_bp.admin_courses'))
    course.thumbnail_url = thumb
    course.is_published = 'is_published' in request.form
    course.is_featured = 'is_featured' in request.form
    course.is_mandatory = 'is_mandatory' in request.form
    course.prerequisite_course_id = request.form.get('prerequisite_course_id', type=int) or None
    if course.is_mandatory:
        course.mandatory_targets_json = _parse_mandatory_targets(request.form)
    else:
        course.mandatory_targets_json = None
    course.lesson_access_mode = _parse_lesson_access_mode(request.form.get('lesson_access_mode'))

    db.session.commit()
    log_action('lms.course.edit', 'LMSCourse', course_id, {'title': course.title})
    flash(f'แก้ไขหลักสูตร "{course.title}" สำเร็จ!', 'success')
    return redirect(url_for('lms_bp.admin_courses'))


@lms_bp.route('/lms/admin/courses/<int:course_id>/anti-cheat', methods=['GET', 'POST'])
@login_required
@lms_admin_required
def admin_course_anti_cheat(course_id):
    """Get or save per-course anti-cheat settings."""
    course = LMSCourse.query.get_or_404(course_id)
    if request.method == 'POST':
        _save_course_ac_from_request(course, request)
        if course.ac_mode == 'custom' and course.ac_config_json:
            try:
                custom = json.loads(course.ac_config_json)
                validated = _validate_ac_numeric_settings(custom)
                for key in LMS_AC_NUMERIC_KEYS:
                    custom[key] = int(validated[key])
                course.ac_config_json = json.dumps(custom)
            except (TypeError, ValueError):
                pass
        db.session.commit()
        log_action('lms.course.anticheat', 'LMSCourse', course_id, {'mode': course.ac_mode})
        if request.is_json or request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({
                'success': True,
                'mode': course.ac_mode,
                'effective': _ac_settings_for_course(course),
            })
        flash(f'บันทึก Anti-Cheat สำหรับ "{course.title}" แล้ว', 'success')
        return redirect(url_for('lms_bp.admin_courses'))

    global_settings = _global_ac_settings()
    raw_custom = _parse_course_ac_config(course)
    custom = raw_custom
    if (course.ac_mode or 'global') == 'custom':
        merged = _ac_settings_to_json_dict(global_settings)
        for key in LMS_AC_TOGGLE_KEYS:
            if key in raw_custom:
                merged[key] = raw_custom[key] in (True, 'true', '1', 1)
        for key in LMS_AC_NUMERIC_KEYS:
            if key in raw_custom and raw_custom[key] is not None and raw_custom[key] != '':
                merged[key] = int(raw_custom[key])
        custom = merged
    effective = _ac_settings_for_course(course)
    return jsonify({
        'course_id': course.id,
        'course_title': course.title,
        'mode': course.ac_mode or 'global',
        'global_settings': global_settings,
        'custom_settings': custom,
        'effective_settings': effective,
    })


def _delete_course_dependencies(course):
    """Remove FK dependents before deleting a course."""
    from app.models import (
        LMSDiscussion, LMSDiscussionReply, LMSCourseVersion, LMSCourseRating,
        VideoHeartbeat, LMSProctorSession, LMSAntiCheatEvent,
    )
    course_id = course.id
    lesson_ids = [l.id for l in course.lessons]
    # Quizzes first (FK to lessons); cascade removes questions + attempts
    for quiz in LMSQuiz.query.filter_by(course_id=course_id).all():
        db.session.delete(quiz)
    db.session.flush()
    if lesson_ids:
        VideoHeartbeat.query.filter(VideoHeartbeat.lesson_id.in_(lesson_ids)).delete(
            synchronize_session=False
        )
        LMSProctorSession.query.filter(LMSProctorSession.lesson_id.in_(lesson_ids)).delete(
            synchronize_session=False
        )
        LMSAntiCheatEvent.query.filter(LMSAntiCheatEvent.lesson_id.in_(lesson_ids)).delete(
            synchronize_session=False
        )
    LMSAntiCheatEvent.query.filter_by(course_id=course_id).delete(synchronize_session=False)
    thread_ids = [
        t.id for t in LMSDiscussion.query.filter_by(course_id=course_id).all()
    ]
    if thread_ids:
        LMSDiscussionReply.query.filter(
            LMSDiscussionReply.thread_id.in_(thread_ids)
        ).delete(synchronize_session=False)
    LMSDiscussion.query.filter_by(course_id=course_id).delete(synchronize_session=False)
    LMSCertificate.query.filter_by(course_id=course_id).delete(synchronize_session=False)
    LMSCourseRating.query.filter_by(course_id=course_id).delete(synchronize_session=False)
    LMSCourseVersion.query.filter_by(course_id=course_id).delete(synchronize_session=False)
    LMSPathCourse.query.filter_by(course_id=course_id).delete(synchronize_session=False)
    LMSQuestionBankItem.query.filter_by(course_id=course_id).delete(synchronize_session=False)
    LMSQuestionTopic.query.filter_by(course_id=course_id).delete(synchronize_session=False)
    LMSCourse.query.filter_by(prerequisite_course_id=course_id).update(
        {'prerequisite_course_id': None}, synchronize_session=False
    )


@lms_bp.route('/lms/admin/courses/<int:course_id>/delete', methods=['POST'])
@login_required
@lms_admin_required
def admin_delete_course(course_id):
    """ลบหลักสูตร"""
    course = LMSCourse.query.get_or_404(course_id)
    title = course.title
    _delete_course_dependencies(course)
    db.session.delete(course)
    db.session.commit()
    log_action('lms.course.delete', 'LMSCourse', course_id, {'title': title})
    flash(f'ลบหลักสูตร "{title}" แล้ว', 'info')
    return redirect(url_for('lms_bp.admin_courses'))


# ============================================================
# Admin Routes — Lesson Management
# ============================================================

def _parse_checklist_items(raw):
    raw = (raw or '').strip()
    if not raw:
        return None
    try:
        data = json.loads(raw)
        if isinstance(data, list):
            items = [str(x).strip() for x in data if str(x).strip()]
            return json.dumps(items, ensure_ascii=False) if items else None
    except (json.JSONDecodeError, TypeError):
        pass
    items = [line.strip() for line in raw.splitlines() if line.strip()]
    return json.dumps(items, ensure_ascii=False) if items else None


def _apply_lesson_content_fields(lesson, existing_document=None):
    """Apply content fields for the selected type without wiping other types' data.

    Switching type only clears fields that belong to the previous type when the
    new type does not use them — so an accidental type toggle + save no longer
    silently destroys documents / link URLs / articles.
    """
    content_type = (request.form.get('content_type') or 'video').strip()
    if content_type not in ('video', 'article', 'document', 'link', 'checklist'):
        content_type = 'video'
    prev_type = (getattr(lesson, 'content_type', None) or 'video').strip()
    lesson.content_type = content_type

    if content_type == 'video':
        raw_url = request.form.get('video_url', '').strip()
        raw_type = request.form.get('video_type', 'sharepoint')
        # Keep existing video if the form left URL blank (title-only edits)
        if raw_url or prev_type != 'video':
            lesson.video_url, lesson.video_type = normalize_video_url(raw_url, raw_type)
        elif not lesson.video_type:
            lesson.video_type = 'sharepoint'
    else:
        # Leaving video type: clear video URL so player does not show stale clip
        if prev_type == 'video':
            lesson.video_url = None
        lesson.video_type = lesson.video_type or 'sharepoint'

        if content_type == 'article':
            body = request.form.get('article_body', '').strip()
            if body or prev_type != 'article':
                lesson.article_body = body or None
        elif content_type == 'document':
            doc = lms_document_from_request(existing=existing_document or getattr(lesson, 'document_path', None))
            if doc == '__invalid__':
                return 'ไม่สามารถอัปโหลดเอกสาร — ใช้ PDF/Office ไม่เกิน 25MB'
            lesson.document_path = doc
        elif content_type == 'link':
            url = request.form.get('external_url', '').strip()
            if url or prev_type != 'link':
                lesson.external_url = url or None
            _apply_link_lesson_overrides(lesson)
        elif content_type == 'checklist':
            raw_checklist = request.form.get('checklist_items', '')
            if (raw_checklist or '').strip() or prev_type != 'checklist':
                lesson.checklist_json = _parse_checklist_items(raw_checklist)

        # Clear link overrides when leaving link type
        if prev_type == 'link' and content_type != 'link':
            res = _lesson_resources(lesson)
            for key in ('link_track_enabled', 'link_require_open', 'link_count_while_away', 'link_min_seconds'):
                res.pop(key, None)
            lesson.resources_json = json.dumps(res, ensure_ascii=False) if res else None
    return None


def _delete_lesson_dependencies(lesson):
    """Remove FK dependents before deleting a lesson (avoids IntegrityError 500)."""
    from app.models import (
        VideoHeartbeat, LMSProctorSession, LMSAntiCheatEvent, LMSDiscussion,
    )
    lid = lesson.id
    quizzes = LMSQuiz.query.filter(
        db.or_(LMSQuiz.lesson_id == lid, LMSQuiz.quiz_type == f'lesson_{lid}')
    ).all()
    for quiz in quizzes:
        db.session.delete(quiz)

    VideoHeartbeat.query.filter_by(lesson_id=lid).delete(synchronize_session=False)
    LMSProctorSession.query.filter_by(lesson_id=lid).delete(synchronize_session=False)
    LMSAntiCheatEvent.query.filter_by(lesson_id=lid).delete(synchronize_session=False)
    LMSDiscussion.query.filter_by(lesson_id=lid).update(
        {'lesson_id': None}, synchronize_session=False
    )


def _form_inherit_bool(name):
    v = (request.form.get(name) or 'inherit').strip().lower()
    if v in ('true', '1', 'yes', 'on'):
        return True
    if v in ('false', '0', 'no', 'off'):
        return False
    return None


def _apply_link_lesson_overrides(lesson):
    """Store per-lesson link-tracking overrides in resources_json (inherit = omit)."""
    res = _lesson_resources(lesson)
    for key in ('link_track_enabled', 'link_require_open', 'link_count_while_away', 'link_min_seconds'):
        res.pop(key, None)
    for key in ('link_track_enabled', 'link_require_open', 'link_count_while_away'):
        parsed = _form_inherit_bool(key)
        if parsed is not None:
            res[key] = parsed
    raw_min = (request.form.get('link_min_seconds') or '').strip()
    if raw_min:
        res['link_min_seconds'] = _clamp_link_min_seconds(raw_min, 120)
    lesson.resources_json = json.dumps(res, ensure_ascii=False) if res else None


def _apply_lesson_thumbnail(lesson):
    thumb = lms_image_from_request(
        file_key='lesson_thumbnail_file',
        url_key='lesson_thumbnail_url',
        remove_key='remove_lesson_thumbnail',
        existing=getattr(lesson, 'thumbnail_url', None),
        folder='lessons',
    )
    if thumb == '__invalid__':
        return 'ไม่สามารถอัปโหลดรูปปกบทเรียน — ใช้ JPG/PNG/WebP/GIF'
    lesson.thumbnail_url = thumb
    return None


@lms_bp.route('/lms/admin/courses/<int:course_id>/lessons', methods=['GET', 'POST'])
@login_required
@lms_admin_required
def admin_lessons(course_id):
    """จัดการบทเรียนในหลักสูตร"""
    course = LMSCourse.query.get_or_404(course_id)

    if request.method == 'POST':
        action = request.form.get('action')

        if action == 'add':
            duration = request.form.get('duration_minutes', 0, type=int)
            if duration < 1:
                flash('ระยะเวลาบทเรียนต้องอย่างน้อย 1 นาที', 'warning')
                return redirect(url_for('lms_bp.admin_lessons', course_id=course_id))
            lesson = LMSLesson(
                course_id=course_id,
                title=request.form.get('title', '').strip(),
                description=request.form.get('description', '').strip(),
                duration_minutes=duration,
                order_index=request.form.get('order_index', 0, type=int),
                is_preview='is_preview' in request.form
            )
            err = _apply_lesson_content_fields(lesson)
            if err:
                flash(err, 'warning')
                return redirect(url_for('lms_bp.admin_lessons', course_id=course_id))
            err = _apply_lesson_thumbnail(lesson)
            if err:
                flash(err, 'warning')
                return redirect(url_for('lms_bp.admin_lessons', course_id=course_id))
            db.session.add(lesson)
            db.session.commit()
            flash(f'เพิ่มบทเรียน "{lesson.title}" สำเร็จ!', 'success')

        elif action == 'edit':
            lesson_id = request.form.get('lesson_id', type=int)
            lesson = LMSLesson.query.filter_by(id=lesson_id, course_id=course_id).first_or_404()
            lesson.title = request.form.get('title', '').strip()
            lesson.description = request.form.get('description', '').strip()
            duration = request.form.get('duration_minutes', 0, type=int)
            if duration < 1:
                flash('ระยะเวลาบทเรียนต้องอย่างน้อย 1 นาที', 'warning')
                return redirect(url_for('lms_bp.admin_lessons', course_id=course_id))
            lesson.duration_minutes = duration
            lesson.order_index = request.form.get('order_index', 0, type=int)
            lesson.is_preview = 'is_preview' in request.form
            err = _apply_lesson_content_fields(lesson, existing_document=lesson.document_path)
            if err:
                flash(err, 'warning')
                return redirect(url_for('lms_bp.admin_lessons', course_id=course_id))
            err = _apply_lesson_thumbnail(lesson)
            if err:
                flash(err, 'warning')
                return redirect(url_for('lms_bp.admin_lessons', course_id=course_id))
            db.session.commit()
            flash(f'แก้ไขบทเรียน "{lesson.title}" สำเร็จ!', 'success')

        elif action == 'delete':
            lesson_id = request.form.get('lesson_id', type=int)
            lesson = LMSLesson.query.filter_by(id=lesson_id, course_id=course_id).first_or_404()
            title = lesson.title
            _delete_lesson_dependencies(lesson)
            db.session.delete(lesson)
            db.session.commit()
            flash(f'ลบบทเรียน "{title}" แล้ว', 'info')

        return redirect(url_for('lms_bp.admin_lessons', course_id=course_id))

    lessons = LMSLesson.query.filter_by(course_id=course_id).order_by(LMSLesson.order_index).all()
    lesson_quiz_ids = {}
    for l in lessons:
        qz = LMSQuiz.query.filter_by(course_id=course_id, lesson_id=l.id).first()
        if qz:
            lesson_quiz_ids[l.id] = qz.id
    courses = LMSCourse.query.order_by(LMSCourse.created_at.desc()).all()
    return render_template('lms_admin_courses.html', course=course, lessons=lessons,
                           lesson_quiz_ids=lesson_quiz_ids,
                           categories=LMSCategory.query.filter_by(is_active=True).all(),
                           courses=courses,
                           course_edit_payloads=_course_edit_payloads(courses),
                           managing_lessons=True)


@lms_bp.route('/lms/admin/api/video-url/preview', methods=['POST'])
@login_required
@lms_admin_api_required
def admin_video_url_preview():
    """API: normalize video URL and return embed preview metadata for admin."""
    data = request.get_json(silent=True) or {}
    url = (data.get('url') or '').strip()
    video_type = data.get('video_type') or detect_video_type(url)
    info = get_video_embed_info(url, video_type)
    return jsonify(info)


@lms_bp.route('/lms/admin/api/upload-image', methods=['POST'])
@login_required
@lms_admin_api_required
def admin_upload_image():
    """Upload image to static/uploads/lms/ — returns relative path for forms."""
    file = request.files.get('file') or request.files.get('image')
    folder = (request.form.get('folder') or 'general').strip().lower()
    path = save_lms_image(file, folder)
    if not path:
        return jsonify({'error': 'invalid_file', 'message': 'ใช้ JPG/PNG/WebP/GIF เท่านั้น'}), 400
    return jsonify({
        'path': path,
        'url': url_for('static', filename=path),
    })


# ============================================================
# Admin Routes — Category CRUD
# ============================================================

@lms_bp.route('/lms/admin/categories', methods=['GET', 'POST'])
@login_required
@lms_admin_required
def admin_categories():
    """จัดการหมวดหมู่"""
    if request.method == 'POST':
        action = request.form.get('action')

        if action == 'add':
            cat = LMSCategory(
                name=request.form.get('name', '').strip(),
                description=request.form.get('description', '').strip(),
                icon=request.form.get('icon', 'fas fa-folder').strip(),
                color=request.form.get('color', '#6366f1').strip(),
                order_index=request.form.get('order_index', 0, type=int)
            )
            db.session.add(cat)
            db.session.commit()
            log_action('lms.category.create', 'LMSCategory', cat.id, {'name': cat.name})
            flash(f'เพิ่มหมวดหมู่ "{cat.name}" สำเร็จ!', 'success')

        elif action == 'edit':
            cat_id = request.form.get('category_id', type=int)
            cat = LMSCategory.query.get_or_404(cat_id)
            cat.name = request.form.get('name', cat.name).strip()
            cat.description = request.form.get('description', '').strip()
            cat.icon = request.form.get('icon', cat.icon).strip()
            cat.color = request.form.get('color', cat.color).strip()
            cat.order_index = request.form.get('order_index', 0, type=int)
            cat.is_active = 'is_active' in request.form
            db.session.commit()
            flash(f'แก้ไขหมวดหมู่ "{cat.name}" สำเร็จ!', 'success')

        elif action == 'delete':
            cat_id = request.form.get('category_id', type=int)
            cat = LMSCategory.query.get_or_404(cat_id)
            if cat.courses:
                flash('ไม่สามารถลบหมวดหมู่ที่มีหลักสูตรอยู่', 'danger')
            else:
                db.session.delete(cat)
                db.session.commit()
                flash('ลบหมวดหมู่แล้ว', 'info')

        return redirect(url_for('lms_bp.admin_categories'))

    categories = LMSCategory.query.order_by(LMSCategory.order_index).all()
    return render_template('lms_admin_categories.html', categories=categories)


# ============================================================
# Admin Routes — Enrollment Report (CSV Export)
# ============================================================

def _enrollment_from_row(row):
    """Extract LMSEnrollment from a row, tuple, or SQLAlchemy Row."""
    if isinstance(row, LMSEnrollment):
        return row
    return row[0]


def _bulk_enrollment_progress(enrollment_rows):
    """Compute progress_percent for many enrollments without N+1 queries."""
    enrollments = [_enrollment_from_row(row) for row in enrollment_rows]
    if not enrollments:
        return {}
    course_ids = {e.course_id for e in enrollments}
    user_ids = {e.user_id for e in enrollments}
    courses = {c.id: c for c in LMSCourse.query.filter(LMSCourse.id.in_(course_ids)).all()}
    lessons_by_course = {cid: list(courses[cid].lessons) for cid in courses}
    lesson_ids = [l.id for lessons in lessons_by_course.values() for l in lessons]
    progress_map = {}
    if lesson_ids:
        for p in LMSProgress.query.filter(
            LMSProgress.user_id.in_(user_ids),
            LMSProgress.lesson_id.in_(lesson_ids),
        ).all():
            progress_map[(p.user_id, p.lesson_id)] = p
    result = {}
    for enr in enrollments:
        lessons = lessons_by_course.get(enr.course_id, [])
        if not lessons:
            result[enr.id] = 0
            continue
        total_pct = 0
        for lesson in lessons:
            prog = progress_map.get((enr.user_id, lesson.id))
            if not prog:
                continue
            if prog.status == 'completed':
                total_pct += 100
            else:
                total_sec = max(int(lesson.duration_minutes or 0), 1) * 60
                watch_pct = (prog.watch_seconds or 0) / total_sec * 100
                pos_pct = (prog.max_position or 0) / total_sec * 100
                total_pct += min(100, max(watch_pct, pos_pct))
        result[enr.id] = round(total_pct / len(lessons))
    return result


@lms_bp.route('/lms/admin/export-enrollments')
@login_required
@lms_admin_required
def admin_export_enrollments():
    """Export enrollment data as CSV"""
    from flask import Response

    enrollments = db.session.query(
        LMSEnrollment, User, LMSCourse
    ).join(User, User.id == LMSEnrollment.user_id).join(
        LMSCourse, LMSCourse.id == LMSEnrollment.course_id
    ).order_by(LMSEnrollment.enrolled_at.desc()).all()

    progress_map = _bulk_enrollment_progress(enrollments)

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        'รหัสพนักงาน', 'ชื่อ', 'แผนก', 'หลักสูตร', 'หมวดหมู่',
        'สถานะ', 'ความก้าวหน้า (%)', 'วันลงทะเบียน', 'วันเรียนจบ'
    ])

    for enrollment, user, course in enrollments:
        cat_name = course.category.name if course.category else '-'
        status = 'เรียนจบ' if enrollment.status == 'completed' else 'กำลังเรียน'
        writer.writerow([
            user.employee_id,
            user.name,
            user.department or '-',
            course.title,
            cat_name,
            status,
            progress_map.get(enrollment.id, 0),
            enrollment.enrolled_at.strftime('%d/%m/%Y %H:%M') if enrollment.enrolled_at else '-',
            enrollment.completed_at.strftime('%d/%m/%Y %H:%M') if enrollment.completed_at else '-'
        ])

    output.seek(0)
    filename = f"lms_enrollments_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"

    # Add BOM for Excel Thai support
    bom = '\ufeff'
    return Response(
        bom + output.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': f'attachment; filename={filename}'}
    )


# ============================================================
# Admin Routes — Admin Enrollment Management
# ============================================================

@lms_bp.route('/lms/admin/enrollments')
@login_required
@lms_admin_required
def admin_enrollments():
    """จัดการการลงทะเบียนทั้งหมด"""
    course_id = request.args.get('course_id', type=int)
    status_filter = request.args.get('status', '')

    query = db.session.query(LMSEnrollment).join(
        User, User.id == LMSEnrollment.user_id
    ).join(LMSCourse, LMSCourse.id == LMSEnrollment.course_id)

    if course_id:
        query = query.filter(LMSEnrollment.course_id == course_id)
    if status_filter:
        query = query.filter(LMSEnrollment.status == status_filter)

    enrollments = query.order_by(User.name, LMSEnrollment.enrolled_at.desc()).limit(200).all()
    courses = LMSCourse.query.order_by(LMSCourse.title).all()
    progress_map = _bulk_enrollment_progress(enrollments)

    return render_template('lms_admin_enrollments.html',
                           enrollments=enrollments, courses=courses,
                           progress_map=progress_map,
                           selected_course=course_id, selected_status=status_filter)


@lms_bp.route('/lms/admin/enrollments/<int:enrollment_id>/reset', methods=['POST'])
@login_required
@lms_admin_required
def admin_reset_progress(enrollment_id):
    """Reset student progress for an enrollment"""
    enrollment = LMSEnrollment.query.get_or_404(enrollment_id)
    course = LMSCourse.query.get(enrollment.course_id)
    if not course:
        flash('ไม่พบหลักสูตรของการลงทะเบียนนี้', 'warning')
        return redirect(url_for('lms_bp.admin_enrollments'))

    # Delete all progress records for this user in this course
    lesson_ids = [l.id for l in course.lessons]
    if lesson_ids:
        LMSProgress.query.filter(
            LMSProgress.user_id == enrollment.user_id,
            LMSProgress.lesson_id.in_(lesson_ids)
        ).delete(synchronize_session=False)

    quiz_ids = [q.id for q in LMSQuiz.query.filter_by(course_id=enrollment.course_id).all()]
    if quiz_ids:
        LMSQuizAttempt.query.filter(
            LMSQuizAttempt.user_id == enrollment.user_id,
            LMSQuizAttempt.quiz_id.in_(quiz_ids)
        ).delete(synchronize_session=False)

    LMSCertificate.query.filter_by(
        user_id=enrollment.user_id, course_id=enrollment.course_id
    ).delete(synchronize_session=False)

    path_ids = [
        pc.path_id for pc in LMSPathCourse.query.filter_by(course_id=enrollment.course_id).all()
    ]
    if path_ids:
        LMSPathCertificate.query.filter(
            LMSPathCertificate.user_id == enrollment.user_id,
            LMSPathCertificate.path_id.in_(path_ids),
        ).delete(synchronize_session=False)
        for pe in LMSPathEnrollment.query.filter(
            LMSPathEnrollment.user_id == enrollment.user_id,
            LMSPathEnrollment.path_id.in_(path_ids),
        ).all():
            pe.status = 'in_progress'
            pe.completed_at = None

    enrollment.status = 'in_progress'
    enrollment.completed_at = None
    db.session.commit()

    log_action('lms.enrollment.reset', 'LMSEnrollment', enrollment_id,
               {'user_id': enrollment.user_id, 'course': course.title})
    flash(f'รีเซ็ตความก้าวหน้าเรียบร้อย', 'success')
    return redirect(url_for('lms_bp.admin_enrollments', course_id=enrollment.course_id))


@lms_bp.route('/lms/admin/enrollments/<int:enrollment_id>/delete', methods=['POST'])
@login_required
@lms_admin_required
def admin_unenroll(enrollment_id):
    """Unenroll a student"""
    enrollment = LMSEnrollment.query.get_or_404(enrollment_id)
    course = LMSCourse.query.get(enrollment.course_id)
    course_id = enrollment.course_id

    # Delete progress records
    lesson_ids = [l.id for l in course.lessons] if course else []
    if lesson_ids:
        LMSProgress.query.filter(
            LMSProgress.user_id == enrollment.user_id,
            LMSProgress.lesson_id.in_(lesson_ids)
        ).delete(synchronize_session=False)

    quiz_ids = [q.id for q in LMSQuiz.query.filter_by(course_id=course_id).all()]
    if quiz_ids:
        LMSQuizAttempt.query.filter(
            LMSQuizAttempt.user_id == enrollment.user_id,
            LMSQuizAttempt.quiz_id.in_(quiz_ids)
        ).delete(synchronize_session=False)

    # Delete certificate if exists
    LMSCertificate.query.filter_by(
        user_id=enrollment.user_id, course_id=course_id
    ).delete(synchronize_session=False)

    db.session.delete(enrollment)
    db.session.commit()
    flash('ยกเลิกการลงทะเบียนเรียบร้อย', 'info')
    return redirect(url_for('lms_bp.admin_enrollments', course_id=course_id))


# ============================================================
# Admin Routes — User Progress Detail
# ============================================================

@lms_bp.route('/lms/admin/user/<int:user_id>/progress')
@login_required
@lms_admin_required
def admin_user_progress(user_id):
    """ดู progress รายบุคคล แต่ละหลักสูตร แต่ละ lesson"""
    user = User.query.get_or_404(user_id)
    enrollments = LMSEnrollment.query.filter_by(user_id=user_id).all()

    # Build detailed progress data per course
    course_data = []
    total_completed_courses = 0
    total_certificates = 0

    for enr in enrollments:
        course = LMSCourse.query.get(enr.course_id)
        if not course:
            continue

        lessons_data = []
        for lesson in course.lessons:
            prog = LMSProgress.query.filter_by(
                user_id=user_id, lesson_id=lesson.id
            ).first()
            total_sec = max(int(lesson.duration_minutes or 0), 1) * 60
            if prog:
                if prog.status == 'completed':
                    pct = 100
                else:
                    watch_pct = (prog.watch_seconds or 0) / total_sec * 100
                    pos_pct = (prog.max_position or 0) / total_sec * 100
                    pct = min(100, round(max(watch_pct, pos_pct)))
            else:
                pct = 0
            lessons_data.append({
                'lesson': lesson,
                'progress': prog,
                'percent': pct,
                'total_sec': total_sec
            })

        cert = LMSCertificate.query.filter_by(
            user_id=user_id, course_id=course.id
        ).first()
        if cert:
            total_certificates += 1
        if enr.status == 'completed':
            total_completed_courses += 1

        course_data.append({
            'enrollment': enr,
            'course': course,
            'lessons': lessons_data,
            'certificate': cert
        })

    return render_template('lms_admin_user_progress.html',
                           target_user=user,
                           course_data=course_data,
                           total_completed=total_completed_courses,
                           total_certificates=total_certificates)


# ============================================================
# Admin Routes — Course Assignment
# ============================================================

@lms_bp.route('/lms/admin/assign', methods=['GET'])
@login_required
@lms_admin_required
def admin_assign_page():
    """หน้ามอบหมายหลักสูตรให้ user"""
    users = User.query.filter_by(is_active=True).order_by(User.name).all()
    courses = LMSCourse.query.filter_by(is_published=True).order_by(LMSCourse.title).all()

    recent = LMSEnrollment.query.filter_by(
        enrollment_source='assigned'
    ).order_by(
        LMSEnrollment.enrolled_at.desc()
    ).limit(20).all()

    # Distinct personal classes for grouping filter
    personal_classes = db.session.query(User.job_title).filter(
        User.is_active == True,
        User.job_title.isnot(None),
        User.job_title != ''
    ).distinct().order_by(User.job_title).all()
    personal_classes = [pc[0] for pc in personal_classes]

    return render_template('lms_admin_assign.html',
                           users=users, courses=courses, recent_assignments=recent,
                           personal_classes=personal_classes)


@lms_bp.route('/lms/admin/assign', methods=['POST'])
@login_required
@lms_admin_required
def admin_assign_course():
    """บันทึกการมอบหมายหลักสูตร"""
    user_ids = request.form.getlist('user_ids')
    course_id = request.form.get('course_id', type=int)
    due_date_str = request.form.get('due_date', '').strip()
    due_date = None
    if due_date_str:
        try:
            due_date = datetime.strptime(due_date_str, '%Y-%m-%d')
        except ValueError:
            pass

    if not user_ids or not course_id:
        flash('กรุณาเลือกผู้เรียนและหลักสูตร', 'warning')
        return redirect(url_for('lms_bp.admin_assign_page'))

    course = LMSCourse.query.get_or_404(course_id)
    assigned_count = 0
    updated_count = 0
    skipped_count = 0

    for uid in user_ids:
        try:
            uid = int(uid)
        except (TypeError, ValueError):
            skipped_count += 1
            continue
        existing = LMSEnrollment.query.filter_by(
            user_id=uid, course_id=course_id
        ).first()
        if existing:
            if due_date:
                existing.due_date = due_date
                existing.enrollment_source = 'assigned'
                updated_count += 1
            else:
                skipped_count += 1
            continue

        enrollment = LMSEnrollment(
            user_id=uid,
            course_id=course_id,
            enrolled_at=datetime.now(),
            status='in_progress',
            enrollment_source='assigned',
            due_date=due_date,
        )
        db.session.add(enrollment)
        assigned_count += 1

        # Create notification for the user
        create_lms_notification(
            title=f'มอบหมายหลักสูตรใหม่',
            message=f'คุณได้รับมอบหมายให้เรียนหลักสูตร "{course.title}"',
            type='enrollment',
            icon='fas fa-book-reader',
            color='#6366f1',
            target='user',
            to_user_id=uid,
            action_url=url_for('lms_bp.course_detail', course_id=course_id)
        )

    db.session.commit()
    flash(f'มอบหมายสำเร็จ {assigned_count} คน อัปเดต {updated_count} คน (ข้าม {skipped_count} คน)', 'success')
    return redirect(url_for('lms_bp.admin_assign_page'))


# ============================================================
# Admin Routes — Monthly Stats API (for dashboard charts)
# ============================================================

@lms_bp.route('/lms/admin/api/monthly-stats')
@login_required
@lms_admin_required
def admin_monthly_stats():
    """API: Get monthly enrollment and completion stats for charts"""
    now = datetime.now()
    months = []
    enrollments_data = []
    completions_data = []

    for i in range(5, -1, -1):
        m = now.month - i
        y = now.year
        if m <= 0:
            m += 12
            y -= 1
        month_label = f'{y}-{m:02d}'
        months.append(month_label)

        e_count = LMSEnrollment.query.filter(
            extract('year', LMSEnrollment.enrolled_at) == y,
            extract('month', LMSEnrollment.enrolled_at) == m
        ).count()
        enrollments_data.append(e_count)

        c_count = LMSEnrollment.query.filter(
            LMSEnrollment.status == 'completed',
            extract('year', LMSEnrollment.completed_at) == y,
            extract('month', LMSEnrollment.completed_at) == m
        ).count()
        completions_data.append(c_count)

    return jsonify({
        'months': months,
        'enrollments': enrollments_data,
        'completions': completions_data
    })


# ============================================================
# Badge Auto-Award System
# ============================================================

def check_and_award_badges(user_id):
    """Check and automatically award badges based on milestones"""
    badges_to_check = [
        {
            'name': 'First Course',
            'description': 'เรียนจบหลักสูตรแรก',
            'icon': 'fas fa-star',
            'color': '#f59e0b',
            'check': lambda uid: LMSEnrollment.query.filter_by(
                user_id=uid, status='completed').count() >= 1
        },
        {
            'name': '5 Courses',
            'description': 'เรียนจบ 5 หลักสูตร',
            'icon': 'fas fa-fire',
            'color': '#ef4444',
            'check': lambda uid: LMSEnrollment.query.filter_by(
                user_id=uid, status='completed').count() >= 5
        },
        {
            'name': 'Speed Learner',
            'description': 'เรียนจบ 3 หลักสูตรใน 1 เดือน',
            'icon': 'fas fa-bolt',
            'color': '#6366f1',
            'check': lambda uid: _speed_learner_check(uid)
        },
        {
            'name': 'All-Star',
            'description': 'มีคะแนนเฉลี่ย 5 ดาว ใน 3 รีวิว',
            'icon': 'fas fa-crown',
            'color': '#ec4899',
            'check': lambda uid: _all_star_check(uid)
        },
    ]

    awarded = []
    for badge_def in badges_to_check:
        # Ensure badge exists in DB
        badge = LMSBadge.query.filter_by(name=badge_def['name']).first()
        if not badge:
            badge = LMSBadge(
                name=badge_def['name'],
                description=badge_def['description'],
                icon=badge_def['icon'],
                color=badge_def['color']
            )
            db.session.add(badge)
            db.session.flush()

        # Check if already awarded
        existing = LMSUserBadge.query.filter_by(user_id=user_id, badge_id=badge.id).first()
        if existing:
            continue

        # Check milestone
        if badge_def['check'](user_id):
            ub = LMSUserBadge(user_id=user_id, badge_id=badge.id)
            db.session.add(ub)
            awarded.append(badge.name)

    if awarded:
        db.session.commit()
    from app.lms_extensions import award_badges_from_db
    awarded += award_badges_from_db(user_id)
    return awarded


def _speed_learner_check(user_id):
    """Check Speed Learner: 3 completions in same month"""
    now = datetime.now()
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    count = LMSEnrollment.query.filter(
        LMSEnrollment.user_id == user_id,
        LMSEnrollment.status == 'completed',
        LMSEnrollment.completed_at >= month_start
    ).count()
    return count >= 3


def _all_star_check(user_id):
    """Check All-Star: avg 5 stars in >= 3 reviews"""
    ratings = LMSCourseRating.query.filter_by(user_id=user_id).all()
    if len(ratings) < 3:
        return False
    avg = sum(r.score for r in ratings) / len(ratings)
    return avg >= 4.8


# ============================================================
# Learning Paths — Admin CRUD
# ============================================================

@lms_bp.route('/lms/admin/learning-paths', methods=['GET', 'POST'])
@login_required
@lms_admin_required
def admin_learning_paths():

    def _auto_enroll_path_users(path, pc_list, course_ids):
        """Auto-enroll users matching Personal Classes into path courses"""
        matching_users = User.query.filter(
            User.is_active == True,
            User.job_title.in_(pc_list)
        ).all()

        enrolled_count = 0
        for user in matching_users:
            user_new = 0
            for cid in course_ids:
                cid_int = int(cid)
                existing = LMSEnrollment.query.filter_by(
                    user_id=user.id, course_id=cid_int
                ).first()
                if existing:
                    continue

                enrollment = LMSEnrollment(
                    user_id=user.id,
                    course_id=cid_int,
                    enrolled_at=datetime.now(),
                    status='in_progress',
                    enrollment_source='assigned',
                )
                db.session.add(enrollment)
                enrolled_count += 1
                user_new += 1

            if user_new > 0:
                if not LMSPathEnrollment.query.filter_by(user_id=user.id, path_id=path.id).first():
                    db.session.add(LMSPathEnrollment(
                        user_id=user.id, path_id=path.id, enrolled_at=datetime.now(),
                    ))
                create_lms_notification(
                    title=f'มอบหมายเส้นทางเรียนรู้ใหม่',
                    message=f'คุณได้รับมอบหมายเส้นทาง "{path.title}" ({user_new} หลักสูตร)',
                    type='enrollment',
                    icon='fas fa-route',
                    color='#6366f1',
                    target='user',
                    to_user_id=user.id,
                    action_url=url_for('lms_bp.learning_paths')
                )

        db.session.commit()
        return enrolled_count

    """จัดการ Learning Paths"""
    if request.method == 'POST':
        action = request.form.get('action')

        if action == 'add':
            pc_list = request.form.getlist('target_pcs')
            is_pub = 'is_published' in request.form

            # Validate: publishing requires Personal Class
            if is_pub and not pc_list:
                flash('กรุณาเลือก Personal Class อย่างน้อย 1 กลุ่ม เพื่อเผยแพร่', 'warning')
                return redirect(url_for('lms_bp.admin_learning_paths'))

            path = LMSLearningPath(
                title=request.form.get('title', '').strip(),
                description=request.form.get('description', '').strip(),
                is_published=is_pub,
                target_personal_classes=','.join(pc_list) if pc_list else None,
            )
            db.session.add(path)
            db.session.commit()

            # Add courses to path
            course_ids = request.form.getlist('course_ids')
            for idx, cid in enumerate(course_ids):
                pc = LMSPathCourse(path_id=path.id, course_id=int(cid), order_index=idx)
                db.session.add(pc)
            db.session.commit()

            log_action('lms.path.create', 'LMSLearningPath', path.id, {'title': path.title})

            # Auto-enroll users if published
            if is_pub and pc_list and course_ids:
                enrolled_count = _auto_enroll_path_users(path, pc_list, course_ids)
                flash(f'สร้าง Learning Path "{path.title}" สำเร็จ! ลงทะเบียนอัตโนมัติ {enrolled_count} คน', 'success')
            else:
                flash(f'สร้าง Learning Path "{path.title}" สำเร็จ!', 'success')

        elif action == 'edit':
            path_id = request.form.get('path_id', type=int)
            path = LMSLearningPath.query.get_or_404(path_id)
            pc_list = request.form.getlist('target_pcs')
            is_pub = 'is_published' in request.form
            was_published = path.is_published

            # Validate: publishing requires Personal Class
            if is_pub and not pc_list:
                flash('กรุณาเลือก Personal Class อย่างน้อย 1 กลุ่ม เพื่อเผยแพร่', 'warning')
                return redirect(url_for('lms_bp.admin_learning_paths'))

            path.title = request.form.get('title', path.title).strip()
            path.description = request.form.get('description', '').strip()
            path.is_published = is_pub
            path.target_personal_classes = ','.join(pc_list) if pc_list else None

            # Re-order courses
            LMSPathCourse.query.filter_by(path_id=path_id).delete()
            course_ids = request.form.getlist('course_ids')
            for idx, cid in enumerate(course_ids):
                pc = LMSPathCourse(path_id=path_id, course_id=int(cid), order_index=idx)
                db.session.add(pc)
            db.session.commit()

            # Auto-enroll if newly published or PC changed
            if is_pub and pc_list and course_ids:
                enrolled_count = _auto_enroll_path_users(path, pc_list, course_ids)
                if enrolled_count > 0:
                    flash(f'แก้ไข Learning Path "{path.title}" สำเร็จ! ลงทะเบียนเพิ่ม {enrolled_count} คน', 'success')
                else:
                    flash(f'แก้ไข Learning Path "{path.title}" สำเร็จ! (ผู้เรียนทั้งหมดลงทะเบียนแล้ว)', 'success')
            else:
                flash(f'แก้ไข Learning Path "{path.title}" สำเร็จ!', 'success')

        elif action == 'delete':
            path_id = request.form.get('path_id', type=int)
            path = LMSLearningPath.query.get_or_404(path_id)
            LMSPathEnrollment.query.filter_by(path_id=path_id).delete(synchronize_session=False)
            LMSPathCertificate.query.filter_by(path_id=path_id).delete(synchronize_session=False)
            LMSPathCourse.query.filter_by(path_id=path_id).delete(synchronize_session=False)
            db.session.delete(path)
            db.session.commit()
            flash('ลบ Learning Path แล้ว', 'info')

        return redirect(url_for('lms_bp.admin_learning_paths'))

    paths = LMSLearningPath.query.order_by(LMSLearningPath.created_at.desc()).all()
    courses = LMSCourse.query.filter_by(is_published=True).order_by(LMSCourse.title).all()
    personal_classes = db.session.query(User.job_title).filter(
        User.job_title.isnot(None), User.job_title != ''
    ).distinct().order_by(User.job_title).all()
    personal_classes = [pc[0] for pc in personal_classes]
    return render_template('lms_admin_learning_paths.html',
                           paths=paths, courses=courses,
                           personal_classes=personal_classes)


# ============================================================
# Learning Paths — User View
# ============================================================

@lms_bp.route('/lms/learning-paths')
@login_required
def learning_paths():
    """User browse learning paths"""
    paths = LMSLearningPath.query.filter_by(is_published=True).order_by(
        LMSLearningPath.created_at.desc()
    ).all()
    paths = [p for p in paths if _user_can_access_learning_path(p, current_user)]

    from app.lms_extensions import path_course_block_info
    path_courses_map = {}
    all_course_ids = set()
    for path in paths:
        pcs = LMSPathCourse.query.filter_by(path_id=path.id).order_by(
            LMSPathCourse.order_index
        ).all()
        path_courses_map[path.id] = pcs
        all_course_ids.update(pc.course_id for pc in pcs)

    completed_course_ids = set()
    if all_course_ids:
        completed_course_ids = {
            e.course_id for e in LMSEnrollment.query.filter(
                LMSEnrollment.user_id == current_user.id,
                LMSEnrollment.course_id.in_(all_course_ids),
                LMSEnrollment.status == 'completed',
            ).all()
        }

    path_progress = {}
    for path in paths:
        path_courses = path_courses_map[path.id]
        total = len(path_courses)
        completed = sum(1 for pc in path_courses if pc.course_id in completed_course_ids)
        course_locks = {}
        for pc in path_courses:
            block = path_course_block_info(current_user.id, pc.course_id)
            if block:
                course_locks[pc.course_id] = block
        path_progress[path.id] = {
            'total': total,
            'completed': completed,
            'percent': round((completed / total * 100) if total > 0 else 0),
            'courses': path_courses,
            'course_locks': course_locks,
        }

    path_enrolled = {}
    for pe in LMSPathEnrollment.query.filter_by(user_id=current_user.id).all():
        path_enrolled[pe.path_id] = True

    return render_template('lms_learning_paths.html', paths=paths, path_progress=path_progress,
                           path_enrolled=path_enrolled)


# ============================================================
# LMS Notifications — Context Processor (unread count)
# ============================================================

@lms_bp.app_context_processor
def inject_lms_notifications():
    """Inject unread LMS notification count (LMS pages only)."""
    if not request.endpoint or not str(request.endpoint).startswith('lms_bp.'):
        return {'lms_unread_count': 0}
    if hasattr(current_user, 'id') and current_user.is_authenticated:
        unread = 0
        try:
            all_notifs = LMSNotification.query.filter_by(is_active=True).all()
            read_set = set(
                r[0] for r in db.session.query(LMSNotificationRead.notification_id).filter_by(
                    user_id=current_user.id
                ).all()
            )
            for n in all_notifs:
                if n.id in read_set:
                    continue
                if not _notification_visible_to_user(n, current_user):
                    continue
                unread += 1
        except Exception:
            unread = 0

        return {'lms_unread_count': unread}
    return {'lms_unread_count': 0}


# ============================================================
# LMS Notifications — User API
# ============================================================

@lms_bp.route('/lms/api/notifications')
@login_required
def api_notifications():
    """Get user's notifications"""
    read_set = set(
        r[0] for r in db.session.query(LMSNotificationRead.notification_id).filter_by(
            user_id=current_user.id
        ).all()
    )

    all_notifs = LMSNotification.query.filter_by(is_active=True).order_by(
        LMSNotification.created_at.desc()
    ).limit(50).all()

    result = []
    for n in all_notifs:
        if not _notification_visible_to_user(n, current_user):
            continue
        result.append({
            'id': n.id,
            'title': n.title,
            'message': n.message,
            'type': n.type,
            'icon': n.icon,
            'color': n.color,
            'action_url': n.action_url if _is_safe_notification_url(n.action_url) else None,
            'created_at': n.created_at.strftime('%d/%m/%Y %H:%M') if n.created_at else '',
            'is_read': n.id in read_set
        })

    return jsonify({'notifications': result[:20], 'unread': sum(1 for r in result if not r['is_read'])})


@lms_bp.route('/lms/api/notifications/read', methods=['POST'])
@login_required
def api_mark_read():
    """Mark notification(s) as read"""
    data = request.get_json(silent=True) or {}
    notif_id = data.get('notification_id')

    if notif_id == 'all':
        all_notifs = LMSNotification.query.filter_by(is_active=True).all()
        for n in all_notifs:
            if not _notification_visible_to_user(n, current_user):
                continue
            existing = LMSNotificationRead.query.filter_by(
                notification_id=n.id, user_id=current_user.id
            ).first()
            if not existing:
                db.session.add(LMSNotificationRead(
                    notification_id=n.id, user_id=current_user.id
                ))
        db.session.commit()
    elif notif_id:
        n = LMSNotification.query.get(int(notif_id))
        if not n or not _notification_visible_to_user(n, current_user):
            return jsonify({'error': 'not found'}), 404
        existing = LMSNotificationRead.query.filter_by(
            notification_id=int(notif_id), user_id=current_user.id
        ).first()
        if not existing:
            db.session.add(LMSNotificationRead(
                notification_id=int(notif_id), user_id=current_user.id
            ))
            db.session.commit()

    return jsonify({'success': True})


# ============================================================
# LMS Notifications — Admin CRUD
# ============================================================

@lms_bp.route('/lms/admin/notifications', methods=['GET', 'POST'])
@login_required
@lms_admin_required
def admin_notifications():
    """Admin: manage notification announcements"""
    if request.method == 'POST':
        action = request.form.get('action')

        if action == 'create':
            action_url = request.form.get('action_url', '').strip() or None
            if action_url and not _is_safe_notification_url(action_url):
                flash('ลิงก์ต้องเป็น path ภายในระบบเท่านั้น (ขึ้นต้นด้วย /)', 'warning')
                return redirect(url_for('lms_bp.admin_notifications'))
            target = request.form.get('target', 'all')
            notif = LMSNotification(
                title=request.form.get('title', '').strip(),
                message=request.form.get('message', '').strip(),
                type=request.form.get('type', 'info'),
                icon=request.form.get('icon', 'fas fa-bell'),
                color=request.form.get('color', '#6366f1'),
                action_url=action_url,
                target=target,
                created_by=current_user.id
            )
            db.session.add(notif)
            db.session.commit()
            log_action('lms.notification.create', 'LMSNotification', notif.id, {'title': notif.title})
            flash(f'สร้างการแจ้งเตือน "{notif.title}" สำเร็จ!', 'success')

        elif action == 'delete':
            notif_id = request.form.get('notif_id', type=int)
            notif = LMSNotification.query.get_or_404(notif_id)
            LMSNotificationRead.query.filter_by(notification_id=notif_id).delete()
            db.session.delete(notif)
            db.session.commit()
            flash('ลบการแจ้งเตือนแล้ว', 'info')

        elif action == 'toggle':
            notif_id = request.form.get('notif_id', type=int)
            notif = LMSNotification.query.get_or_404(notif_id)
            notif.is_active = not notif.is_active
            db.session.commit()
            flash(f'{"เปิด" if notif.is_active else "ปิด"}การแจ้งเตือนแล้ว', 'success')

        return redirect(url_for('lms_bp.admin_notifications'))

    notifications = LMSNotification.query.order_by(LMSNotification.created_at.desc()).all()
    return render_template('lms_admin_notifications.html', notifications=notifications)


# ============================================================
# Helper: Create auto-notification
# ============================================================

def create_lms_notification(title, message, type='info', icon='fas fa-bell',
                            color='#6366f1', target='all', to_user_id=None,
                            action_url=None):
    """Helper to programmatically create notifications"""
    if target == 'user' and not to_user_id:
        target = 'all'
    notif = LMSNotification(
        title=title, message=message, type=type,
        icon=icon, color=color, target=target,
        to_user_id=to_user_id, action_url=action_url
    )
    db.session.add(notif)
    db.session.commit()
    return notif


# ============================================================
# Admin Routes — LMS Settings
# ============================================================

@lms_bp.route('/lms/admin/settings', methods=['GET', 'POST'])
@login_required
@lms_admin_required
def admin_settings():
    """Admin: LMS Settings"""

    # All anti-cheat toggle keys (checkbox → 'true'/'false')
    ac_toggle_keys = LMS_AC_TOGGLE_KEYS

    if request.method == 'POST':
        # Numeric settings
        numeric_map = _validate_ac_numeric_settings({
            'verify_rounds': request.form.get('verify_rounds', '3'),
            'verify_interval_min': request.form.get('verify_interval_min', '8'),
            'verify_interval_max': request.form.get('verify_interval_max', '15'),
            'verify_timeout': request.form.get('verify_timeout', '60'),
            'auto_complete_percent': request.form.get('auto_complete_percent', '70'),
            'ac_idle_timeout': request.form.get('ac_idle_timeout', '5'),
        })
        for key, value in numeric_map.items():
            LMSSettings.set(key, value)

        # Toggle settings (checkbox: present = true, absent = false)
        for key in ac_toggle_keys:
            LMSSettings.set(key, request.form.get(key, 'false'))

        for key in (
            'link_track_enabled', 'link_require_open', 'link_count_while_away',
            'link_use_lesson_duration', 'link_iframe_enabled',
            'link_iframe_auto_fallback', 'link_require_presence',
        ):
            LMSSettings.set(key, request.form.get(key, 'false'))
        LMSSettings.set(
            'link_min_seconds',
            str(_clamp_link_min_seconds(request.form.get('link_min_seconds', '120'), 120)),
        )
        LMSSettings.set(
            'link_idle_pause_seconds',
            str(_clamp_link_idle_pause(request.form.get('link_idle_pause_seconds', '90'), 90)),
        )

        flash('บันทึกการตั้งค่าเรียบร้อย!', 'success')
        return redirect(url_for('lms_bp.admin_settings'))

    # Load current settings
    settings = _global_ac_settings()
    settings.update(_link_global_settings())
    link_readiness = _link_settings_readiness(settings)
    courses_with_custom = LMSCourse.query.filter(
        LMSCourse.ac_mode.in_(['custom', 'off'])
    ).order_by(LMSCourse.title).all()
    return render_template('lms_admin_settings.html', settings=settings,
                           courses_with_custom=courses_with_custom,
                           link_readiness=link_readiness)


@lms_bp.route('/lms/api/settings')
@login_required
def api_settings():
    """API: Get LMS settings for JS (admin only — learners receive settings via player template)."""
    if not current_user.has_lms_access:
        abort(403)
    gs = _global_ac_settings()
    return jsonify({
        'verify_enabled': gs['verify_enabled'] == 'true',
        'verify_rounds': int(gs['verify_rounds']),
        'verify_interval_min': int(gs['verify_interval_min']),
        'verify_interval_max': int(gs['verify_interval_max']),
        'verify_timeout': int(gs['verify_timeout']),
        'auto_complete_percent': int(gs['auto_complete_percent']),
        'ac_tab_switch': gs['ac_tab_switch'] == 'true',
        'ac_multi_tab': gs['ac_multi_tab'] == 'true',
        'ac_idle_detection': gs['ac_idle_detection'] == 'true',
        'ac_idle_timeout': int(gs['ac_idle_timeout']),
        'ac_anti_skip': gs['ac_anti_skip'] == 'true',
        'ac_rate_lock': gs['ac_rate_lock'] == 'true',
        'ac_devtools_block': gs['ac_devtools_block'] == 'true',
        'ac_context_block': gs['ac_context_block'] == 'true',
        'ac_clipboard_block': gs['ac_clipboard_block'] == 'true',
        'ac_print_block': gs['ac_print_block'] == 'true',
        'ac_pip_block': gs['ac_pip_block'] == 'true',
        'ac_watermark': gs['ac_watermark'] == 'true',
        'ac_sequential_lessons': gs['ac_sequential_lessons'] == 'true',
    })


# ============================================================
# Admin Routes — Skill Radar Analytics
# ============================================================

def _skill_active_categories():
    return LMSCategory.query.filter_by(is_active=True).order_by(LMSCategory.order_index).all()


def _skill_published_courses_by_category(categories):
    """category_id -> list of published LMSCourse."""
    by_cat = {cat.id: [] for cat in categories}
    if not categories:
        return by_cat
    cat_ids = [cat.id for cat in categories]
    courses = LMSCourse.query.filter(
        LMSCourse.category_id.in_(cat_ids),
        LMSCourse.is_published == True,
    ).order_by(LMSCourse.title).all()
    for course in courses:
        if course.category_id in by_cat:
            by_cat[course.category_id].append(course)
    return by_cat


def _skill_completed_map(user_ids=None):
    """user_id -> set(course_id) for completed enrollments."""
    q = db.session.query(LMSEnrollment.user_id, LMSEnrollment.course_id).filter(
        LMSEnrollment.status == 'completed'
    )
    if user_ids:
        q = q.filter(LMSEnrollment.user_id.in_(user_ids))
    completed = {}
    for uid, cid in q.all():
        completed.setdefault(uid, set()).add(cid)
    return completed


def _skill_pct_for_user(user_id, courses, completed_ids):
    total = len(courses)
    if total == 0:
        return 0, 0, total
    done = sum(1 for c in courses if c.id in completed_ids)
    return done, round(done / total * 100), total


def _skill_user_row(user, categories, courses_by_cat, completed_map):
    user_completed = completed_map.get(user.id, set())
    user_skills = {}
    cat_pcts = []
    for cat in categories:
        courses = courses_by_cat.get(cat.id, [])
        done, pct, total = _skill_pct_for_user(user.id, courses, user_completed)
        user_skills[cat.name] = {
            'pct': pct,
            'completed': done,
            'total': total,
            'color': cat.color,
            'icon': cat.icon,
        }
        if total > 0:
            cat_pcts.append(pct)
    avg = round(sum(cat_pcts) / max(len(cat_pcts), 1)) if cat_pcts else 0
    return {
        'id': user.id,
        'name': user.name,
        'employee_id': user.employee_id,
        'department': user.department or '-',
        'personal_class': user.job_title or '-',
        'avg_skill': avg,
        'skills': user_skills,
    }


def _skill_build_overview(department=None, pc=None):
    categories = _skill_active_categories()
    courses_by_cat = _skill_published_courses_by_category(categories)

    users_q = User.query.join(LMSEnrollment, User.id == LMSEnrollment.user_id).distinct()
    if department:
        users_q = users_q.filter(User.department == department)
    if pc:
        users_q = users_q.filter(User.job_title == pc)
    all_users = users_q.order_by(User.name).all()
    user_ids = [u.id for u in all_users]
    completed_map = _skill_completed_map(user_ids)

    if user_ids:
        total_enrollments = LMSEnrollment.query.filter(LMSEnrollment.user_id.in_(user_ids)).count()
        total_completed = LMSEnrollment.query.filter(
            LMSEnrollment.user_id.in_(user_ids),
            LMSEnrollment.status == 'completed',
        ).count()
    else:
        total_enrollments = 0
        total_completed = 0
    completion_rate = round(total_completed / max(total_enrollments, 1) * 100)

    cat_totals = {
        cat.name: {'sum': 0, 'count': 0, 'color': cat.color, 'icon': cat.icon, 'course_count': len(courses_by_cat.get(cat.id, []))}
        for cat in categories
    }
    user_rows = []
    for u in all_users:
        row = _skill_user_row(u, categories, courses_by_cat, completed_map)
        user_rows.append(row)
        for cat in categories:
            sk = row['skills'][cat.name]
            if sk['total'] > 0:
                cat_totals[cat.name]['sum'] += sk['pct']
                cat_totals[cat.name]['count'] += 1

    user_rows.sort(key=lambda x: x['avg_skill'], reverse=True)

    cat_summary = []
    for cat in categories:
        ct = cat_totals[cat.name]
        avg = round(ct['sum'] / max(ct['count'], 1))
        cat_summary.append({
            'id': cat.id,
            'name': cat.name,
            'avg_pct': avg,
            'color': ct['color'],
            'icon': ct['icon'],
            'course_count': ct['course_count'],
            'learners': ct['count'],
        })

    overall_avg = round(sum(c['avg_pct'] for c in cat_summary) / max(len(cat_summary), 1))
    at_risk_count = sum(1 for u in user_rows if u['avg_skill'] < 40)
    skill_gaps = [c for c in cat_summary if c['course_count'] > 0 and c['avg_pct'] < 50]
    skill_gaps.sort(key=lambda x: x['avg_pct'])

    pc_breakdown = {}
    for u in all_users:
        pc_name = u.job_title or 'ไม่ระบุ'
        pc_breakdown.setdefault(pc_name, {'users': 0, 'sum': 0})
        row = next(r for r in user_rows if r['id'] == u.id)
        pc_breakdown[pc_name]['users'] += 1
        pc_breakdown[pc_name]['sum'] += row['avg_skill']
    pc_rows = [{
        'name': name,
        'users': data['users'],
        'avg_skill': round(data['sum'] / max(data['users'], 1)),
    } for name, data in pc_breakdown.items()]
    pc_rows.sort(key=lambda x: x['avg_skill'], reverse=True)

    filter_users = User.query.join(LMSEnrollment, User.id == LMSEnrollment.user_id).distinct().order_by(User.name).all()
    departments = sorted({u.department for u in filter_users if u.department})
    personal_classes = sorted({u.job_title for u in filter_users if u.job_title})

    return {
        'total_users': len(all_users),
        'total_enrollments': total_enrollments,
        'total_completed': total_completed,
        'completion_rate': completion_rate,
        'overall_avg': overall_avg,
        'at_risk_count': at_risk_count,
        'categories': cat_summary,
        'skill_gaps': skill_gaps,
        'pc_breakdown': pc_rows,
        'top_users': user_rows[:20],
        'all_users': user_rows,
        'at_risk_users': [u for u in user_rows if u['avg_skill'] < 40][:15],
        'departments': departments,
        'personal_classes': personal_classes,
        'filters': {'department': department or '', 'pc': pc or ''},
    }


@lms_bp.route('/lms/admin/skills')
@login_required
@lms_admin_required
def admin_skill_radar():
    """หน้า Skill Radar Analytics"""
    enrolled_user_ids = db.session.query(LMSEnrollment.user_id).distinct().all()
    enrolled_user_ids = [uid[0] for uid in enrolled_user_ids]
    users = User.query.filter(User.id.in_(enrolled_user_ids)).order_by(User.name).all()
    categories = _skill_active_categories()
    return render_template('lms_admin_skills.html', users=users, categories=categories)


@lms_bp.route('/lms/admin/skills/api/overview')
@login_required
@lms_admin_api_required
def admin_skill_overview_api():
    """API: Overview dashboard data for all users"""
    department = request.args.get('department', '').strip() or None
    pc = request.args.get('pc', '').strip() or None
    return jsonify(_skill_build_overview(department=department, pc=pc))


@lms_bp.route('/lms/admin/skills/api/<int:user_id>')
@login_required
@lms_admin_api_required
def admin_skill_api(user_id):
    """API: Skill data for radar chart"""
    categories = _skill_active_categories()
    courses_by_cat = _skill_published_courses_by_category(categories)
    user = User.query.get_or_404(user_id)
    completed_map = _skill_completed_map([user_id])
    user_completed = completed_map.get(user_id, set())

    enrollments = LMSEnrollment.query.filter_by(user_id=user_id).all()
    total_enrolled = len(enrollments)
    total_done = sum(1 for e in enrollments if e.status == 'completed')
    in_progress = total_enrolled - total_done

    skills = []
    recommendations = []
    category_details = []

    for cat in categories:
        courses = courses_by_cat.get(cat.id, [])
        total = len(courses)
        done, pct, _ = _skill_pct_for_user(user_id, courses, user_completed)
        skills.append({
            'category': cat.name, 'icon': cat.icon, 'color': cat.color,
            'total': total, 'completed': done, 'pct': pct,
        })

        course_items = []
        incomplete_courses = []
        for c in courses:
            enrollment = next((e for e in enrollments if e.course_id == c.id), None)
            is_done = c.id in user_completed
            course_items.append({
                'id': c.id,
                'title': c.title,
                'difficulty': c.difficulty or '-',
                'status': 'completed' if is_done else ('in_progress' if enrollment else 'not_started'),
                'progress': enrollment.progress_percent if enrollment else 0,
            })
            if not is_done:
                incomplete_courses.append({
                    'id': c.id, 'title': c.title,
                    'difficulty': c.difficulty,
                    'enrolled': enrollment is not None,
                    'category': cat.name,
                    'category_color': cat.color,
                    'assign_url': url_for('lms_bp.admin_assign_page'),
                })

        category_details.append({
            'category': cat.name,
            'icon': cat.icon,
            'color': cat.color,
            'pct': pct,
            'completed': done,
            'total': total,
            'courses': course_items,
        })

        if pct < 50 and incomplete_courses:
            recommendations.extend(incomplete_courses[:2])

    team_data = []
    all_users = User.query.join(LMSEnrollment, User.id == LMSEnrollment.user_id).distinct().all()
    all_completed = _skill_completed_map([u.id for u in all_users])
    for u in all_users:
        row = _skill_user_row(u, categories, courses_by_cat, all_completed)
        team_data.append({
            'id': row['id'],
            'name': row['name'],
            'department': row['department'],
            'personal_class': row['personal_class'],
            'avg_skill': row['avg_skill'],
            'is_current': u.id == user_id,
        })
    team_data.sort(key=lambda x: x['avg_skill'], reverse=True)
    user_rank = next((i + 1 for i, t in enumerate(team_data) if t['id'] == user_id), None)

    return jsonify({
        'user': {
            'id': user.id,
            'name': user.name,
            'employee_id': user.employee_id,
            'department': user.department or '-',
            'personal_class': user.job_title or '-',
            'total_enrolled': total_enrolled,
            'total_completed': total_done,
            'in_progress': in_progress,
            'rank': user_rank,
            'team_size': len(team_data),
        },
        'skills': skills,
        'category_details': category_details,
        'recommendations': recommendations[:8],
        'team': team_data[:25],
    })


@lms_bp.route('/lms/admin/skills/export')
@login_required
@lms_admin_required
def admin_export_skills():
    """Export skill matrix as CSV"""
    department = request.args.get('department', '').strip() or None
    pc = request.args.get('pc', '').strip() or None
    data = _skill_build_overview(department=department, pc=pc)

    output = io.StringIO()
    writer = csv.writer(output)
    headers = ['รหัสพนักงาน', 'ชื่อ', 'แผนก', 'Personal Class', 'Skill เฉลี่ย (%)']
    headers.extend([c['name'] for c in data['categories']])
    writer.writerow(headers)

    for u in data['all_users']:
        row = [
            u['employee_id'],
            u['name'],
            u['department'],
            u['personal_class'],
            u['avg_skill'],
        ]
        for cat in data['categories']:
            sk = u['skills'].get(cat['name'], {})
            row.append(sk.get('pct', 0))
        writer.writerow(row)

    output.seek(0)
    filename = f"lms_skills_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    bom = '\ufeff'
    return Response(
        bom + output.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': f'attachment; filename={filename}'}
    )


# ============================================================
# User Routes — My Skills API (for Profile Radar)
# ============================================================

@lms_bp.route('/lms/api/my-skills')
@login_required
def my_skills_api():
    """API: Current user's skill data for profile page radar chart."""
    categories = LMSCategory.query.filter_by(is_active=True).order_by(LMSCategory.order_index).all()
    if not categories:
        return jsonify({'skills': [], 'has_data': False})

    skills = []
    total_pct = 0
    has_any = False

    for cat in categories:
        courses = LMSCourse.query.filter_by(category_id=cat.id, is_published=True).all()
        total = len(courses)
        if total == 0:
            skills.append({
                'category': cat.name, 'icon': cat.icon, 'color': cat.color,
                'total': 0, 'completed': 0, 'pct': 0
            })
            continue

        completed = 0
        for c in courses:
            enrollment = LMSEnrollment.query.filter_by(
                user_id=current_user.id, course_id=c.id
            ).first()
            if enrollment and enrollment.status == 'completed':
                completed += 1

        pct = round(completed / total * 100)
        skills.append({
            'category': cat.name, 'icon': cat.icon, 'color': cat.color,
            'total': total, 'completed': completed, 'pct': pct
        })
        total_pct += pct
        if completed > 0:
            has_any = True

    avg_pct = round(total_pct / max(len(skills), 1))
    best = max(skills, key=lambda s: s['pct']) if skills else {'pct': 0, 'category': '-'}
    worst_candidates = [s for s in skills if s['total'] > 0]
    worst = min(worst_candidates, key=lambda s: s['pct']) if worst_candidates else {'pct': 0, 'category': '-'}

    return jsonify({
        'skills': skills,
        'avg_pct': avg_pct,
        'best': {'pct': best['pct'], 'category': best['category']},
        'worst': {'pct': worst['pct'], 'category': worst['category']},
        'has_data': has_any
    })


# ============================================================
# User Routes — Quiz
# ============================================================

@lms_bp.route('/lms/course/<int:course_id>/quiz/<quiz_type>')
@login_required
def take_quiz(course_id, quiz_type):
    """Take a quiz (pre_test or post_test)"""
    if not _valid_quiz_type(quiz_type):
        abort(404)
    course = LMSCourse.query.get_or_404(course_id)
    quiz = LMSQuiz.query.filter_by(course_id=course_id, quiz_type=quiz_type, is_active=True).first_or_404()

    allowed, msg = _quiz_access_allowed(current_user.id, course, quiz, quiz_type)
    if not allowed:
        flash(msg, 'warning')
        return redirect(url_for('lms_bp.course_detail', course_id=course_id))

    allowed_attempts, attempt_msg = _quiz_attempts_allowed(quiz, current_user.id)
    if not allowed_attempts:
        flash(attempt_msg, 'warning')
        return redirect(url_for('lms_bp.course_detail', course_id=course_id))

    sess_key = _quiz_session_key(course_id, quiz_type)
    existing_sess = session.get(sess_key)
    if existing_sess and existing_sess.get('question_ids'):
        q_ids = existing_sess['question_ids']
        q_map = {q.id: q for q in quiz.questions if q.id in q_ids}
        questions = [q_map[qid] for qid in q_ids if qid in q_map]
        if len(questions) != len(q_ids):
            questions = _prepare_quiz_questions(quiz)
            session[sess_key] = {
                'started_at': datetime.now().isoformat(),
                'question_ids': [q.id for q in questions],
            }
    else:
        questions = _prepare_quiz_questions(quiz)
        session[sess_key] = {
            'started_at': datetime.now().isoformat(),
            'question_ids': [q.id for q in questions],
        }

    quiz_sess = session[sess_key]
    quiz_started_at = quiz_sess.get('started_at')
    quiz_seconds_left = None
    if quiz.time_limit_minutes > 0 and quiz_started_at:
        started_at = datetime.fromisoformat(quiz_started_at)
        limit_sec = quiz.time_limit_minutes * 60
        elapsed = (datetime.now() - started_at).total_seconds()
        quiz_seconds_left = max(0, int(limit_sec - elapsed))
        if quiz_seconds_left <= 0:
            flash('หมดเวลาทำแบบทดสอบ กรุณาเริ่มใหม่', 'warning')
            session.pop(sess_key, None)
            return redirect(url_for('lms_bp.course_detail', course_id=course_id))

    if not questions:
        session.pop(sess_key, None)
        flash('แบบทดสอบนี้ยังไม่มีคำถาม กรุณาติดต่อผู้ดูแล', 'warning')
        return redirect(url_for('lms_bp.course_detail', course_id=course_id))

    return render_template('lms_quiz.html', course=course, quiz=quiz, questions=questions,
                           quiz_started_at=quiz_started_at, quiz_seconds_left=quiz_seconds_left)


@lms_bp.route('/lms/course/<int:course_id>/quiz/<quiz_type>/submit', methods=['POST'])
@login_required
def submit_quiz(course_id, quiz_type):
    """Grade and save quiz attempt"""
    if not _valid_quiz_type(quiz_type):
        abort(404)
    course = LMSCourse.query.get_or_404(course_id)
    quiz = LMSQuiz.query.filter_by(course_id=course_id, quiz_type=quiz_type, is_active=True).first_or_404()

    allowed, msg = _quiz_access_allowed(current_user.id, course, quiz, quiz_type)
    if not allowed:
        flash(msg, 'warning')
        return redirect(url_for('lms_bp.course_detail', course_id=course_id))

    sess_key = _quiz_session_key(course_id, quiz_type)
    quiz_sess = session.get(sess_key)
    if not quiz_sess or not quiz_sess.get('question_ids'):
        session.pop(sess_key, None)
        flash('เซสชันแบบทดสอบหมดอายุ กรุณาเริ่มใหม่', 'warning')
        return redirect(url_for('lms_bp.take_quiz', course_id=course_id, quiz_type=quiz_type))

    timed_out = False
    if quiz.time_limit_minutes > 0 and quiz_sess.get('started_at'):
        started_at = datetime.fromisoformat(quiz_sess['started_at'])
        limit_sec = quiz.time_limit_minutes * 60
        elapsed = (datetime.now() - started_at).total_seconds()
        if elapsed > limit_sec + 30:
            timed_out = True

    question_ids = quiz_sess['question_ids']
    q_map = {q.id: q for q in quiz.questions if q.id in question_ids}
    if len(q_map) != len(question_ids):
        flash('ข้อมูลแบบทดสอบไม่ถูกต้อง กรุณาเริ่มใหม่', 'warning')
        return redirect(url_for('lms_bp.take_quiz', course_id=course_id, quiz_type=quiz_type))

    session.pop(sess_key, None)

    answers = {}
    correct = 0
    total = len(question_ids)
    unanswered = []

    for qid in question_ids:
        q = q_map.get(qid)
        if not q:
            continue
        selected = request.form.get(f'q_{q.id}', '').lower().strip()
        if not selected and q.question_type == 'mc_multi':
            selected = ','.join(request.form.getlist(f'q_{q.id}'))
        if not selected:
            unanswered.append(q.id)
        answers[str(q.id)] = selected
        from app.lms_extensions import grade_question
        if grade_question(q, selected):
            correct += 1

    if unanswered and not timed_out:
        session[sess_key] = quiz_sess
        flash('กรุณาตอบให้ครบทุกข้อก่อนส่ง', 'warning')
        return redirect(url_for('lms_bp.take_quiz', course_id=course_id, quiz_type=quiz_type))

    allowed_attempts, attempt_msg = _quiz_attempts_allowed(quiz, current_user.id)
    if not allowed_attempts:
        flash(attempt_msg, 'warning')
        return redirect(url_for('lms_bp.course_detail', course_id=course_id))

    score_pct = round((correct / total * 100)) if total > 0 else 0
    passed = score_pct >= quiz.passing_score

    attempt = LMSQuizAttempt(
        quiz_id=quiz.id,
        user_id=current_user.id,
        score=correct,
        total_questions=total,
        score_percent=score_pct,
        passed=passed,
        answers_json=json.dumps(answers),
        started_at=datetime.fromisoformat(quiz_sess['started_at']) if quiz_sess.get('started_at') else datetime.now(),
        completed_at=datetime.now()
    )
    db.session.add(attempt)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        flash('ไม่สามารถบันทึกผลได้ กรุณาลองใหม่', 'danger')
        return redirect(url_for('lms_bp.course_detail', course_id=course_id))

    if passed and quiz_type == 'post_test':
        check_and_issue_certificate(current_user.id, course_id)
        from app.lms_extensions import issue_path_certificate
        for pc in LMSPathCourse.query.filter_by(course_id=course_id).all():
            issue_path_certificate(current_user.id, pc.path_id)

    return redirect(url_for('lms_bp.quiz_result', course_id=course_id, quiz_type=quiz_type, attempt_id=attempt.id))


@lms_bp.route('/lms/course/<int:course_id>/quiz/<quiz_type>/result/<int:attempt_id>')
@login_required
def quiz_result(course_id, quiz_type, attempt_id):
    """Quiz result page"""
    course = LMSCourse.query.get_or_404(course_id)
    quiz = LMSQuiz.query.filter_by(course_id=course_id, quiz_type=quiz_type).first_or_404()
    attempt = LMSQuizAttempt.query.get_or_404(attempt_id)

    if attempt.user_id != current_user.id:
        flash_t('flash.access_denied', 'danger')
        return redirect(url_for('lms_bp.course_detail', course_id=course_id))

    # Parse answers for review
    user_answers = json.loads(attempt.answers_json) if attempt.answers_json else {}
    review_questions = [q for q in quiz.questions if str(q.id) in user_answers]
    from app.lms_extensions import grade_question
    review_items = []
    for q in review_questions:
        user_ans = user_answers.get(str(q.id), '')
        qtype = q.question_type or 'mc_single'
        correct_set = set()
        if qtype == 'mc_multi':
            try:
                correct_set = {x.lower() for x in json.loads(q.correct_answers_json or '[]')}
            except (json.JSONDecodeError, TypeError):
                correct_set = set((q.correct_answer or '').split(','))
        review_items.append({
            'question': q,
            'user_ans': user_ans,
            'is_correct': grade_question(q, user_ans),
            'correct_set': correct_set,
        })

    return render_template('lms_quiz_result.html',
                           course=course, quiz=quiz, attempt=attempt,
                           user_answers=user_answers, review_questions=review_questions,
                           review_items=review_items)


# ============================================================
# Admin Routes — Quiz Management
# ============================================================

@lms_bp.route('/lms/admin/course/<int:course_id>/quizzes')
@login_required
@lms_admin_required
def admin_quizzes(course_id):
    """Admin: manage quizzes for a course"""

    course = LMSCourse.query.get_or_404(course_id)
    quizzes = LMSQuiz.query.filter_by(course_id=course_id).all()

    from app.models import LMSQuestionBankItem, LMSQuestionTopic
    bank_items = LMSQuestionBankItem.query.filter(
        or_(
            LMSQuestionBankItem.course_id == course_id,
            LMSQuestionBankItem.course_id.is_(None),
        )
    ).order_by(LMSQuestionBankItem.topic_id, LMSQuestionBankItem.created_at.desc()).all()
    bank_topics = LMSQuestionTopic.query.filter(
        or_(
            LMSQuestionTopic.course_id == course_id,
            LMSQuestionTopic.course_id.is_(None),
        ),
        LMSQuestionTopic.is_active == True,
    ).order_by(LMSQuestionTopic.order_index).all()
    bank_by_topic = {t.id: [] for t in bank_topics}
    bank_untagged = []
    for bi in bank_items:
        if bi.topic_id and bi.topic_id in bank_by_topic:
            bank_by_topic[bi.topic_id].append(bi)
        else:
            bank_untagged.append(bi)

    quiz_bank_ids = {}
    legacy_counts = {}
    for qz in quizzes:
        quiz_bank_ids[qz.id] = [q.bank_item_id for q in qz.questions if q.bank_item_id]
        legacy_counts[qz.id] = sum(1 for q in qz.questions if not q.bank_item_id)

    return render_template(
        'lms_admin_quizzes.html',
        course=course, quizzes=quizzes,
        bank_topics=bank_topics, bank_by_topic=bank_by_topic,
        bank_untagged=bank_untagged, quiz_bank_ids=quiz_bank_ids,
        legacy_counts=legacy_counts,
    )

@lms_bp.route('/lms/admin/quiz-analytics')
@login_required
@lms_admin_required
def admin_quiz_analytics():
    """Admin: Quiz Analytics Dashboard — Pre/Post Test analysis per course."""
    courses_with_quizzes = []
    for course in LMSCourse.query.filter_by(is_archived=False).order_by(LMSCourse.title).all():
        quizzes = LMSQuiz.query.filter_by(course_id=course.id).all()
        if quizzes:
            courses_with_quizzes.append(course)
    return render_template('lms_admin_quiz_analytics.html', courses=courses_with_quizzes)


@lms_bp.route('/lms/admin/quiz-analytics/overall')
@login_required
@lms_admin_required
def quiz_analytics_overall_api():
    """API: Overall quiz analytics across ALL courses."""
    all_courses = LMSCourse.query.order_by(LMSCourse.title).all()

    course_summaries = []
    total_pre_scores = []
    total_post_scores = []
    total_attempts = 0
    total_passed = 0
    pre_user_scores = {}   # user_id -> list of pre scores
    post_user_scores = {}  # user_id -> list of post scores

    for course in all_courses:
        quizzes = LMSQuiz.query.filter_by(course_id=course.id).all()
        if not quizzes:
            continue

        c_pre_avg = 0
        c_post_avg = 0
        c_attempts = 0
        c_passed = 0
        c_pre_count = 0
        c_post_count = 0
        has_pre = False
        has_post = False

        for qz in quizzes:
            attempts = LMSQuizAttempt.query.filter_by(quiz_id=qz.id).all()
            c_attempts += len(attempts)
            total_attempts += len(attempts)

            for a in attempts:
                if a.passed:
                    c_passed += 1
                    total_passed += 1

                if qz.quiz_type == 'pre_test':
                    has_pre = True
                    total_pre_scores.append(a.score_percent)
                    c_pre_avg += a.score_percent
                    c_pre_count += 1
                    if a.user_id not in pre_user_scores:
                        pre_user_scores[a.user_id] = []
                    pre_user_scores[a.user_id].append(a.score_percent)
                elif qz.quiz_type == 'post_test':
                    has_post = True
                    total_post_scores.append(a.score_percent)
                    c_post_avg += a.score_percent
                    c_post_count += 1
                    if a.user_id not in post_user_scores:
                        post_user_scores[a.user_id] = []
                    post_user_scores[a.user_id].append(a.score_percent)

        if c_attempts > 0:
            pre_avg = round(c_pre_avg / max(c_pre_count, 1), 1) if c_pre_count else 0
            post_avg = round(c_post_avg / max(c_post_count, 1), 1) if c_post_count else 0
            course_summaries.append({
                'id': course.id,
                'title': course.title,
                'pre_avg': pre_avg,
                'post_avg': post_avg,
                'improvement': round(post_avg - pre_avg, 1) if has_pre and has_post else 0,
                'attempts': c_attempts,
                'pass_rate': round(c_passed / c_attempts * 100) if c_attempts else 0,
                'has_pre': has_pre,
                'has_post': has_post,
            })

    # Overall averages
    avg_pre = round(sum(total_pre_scores) / max(len(total_pre_scores), 1), 1) if total_pre_scores else 0
    avg_post = round(sum(total_post_scores) / max(len(total_post_scores), 1), 1) if total_post_scores else 0

    # Users who did both pre & post in any course
    common_users = set(pre_user_scores.keys()) & set(post_user_scores.keys())
    improvements = []
    for uid in common_users:
        best_pre = max(pre_user_scores[uid])
        best_post = max(post_user_scores[uid])
        improvements.append(best_post - best_pre)
    avg_improvement = round(sum(improvements) / max(len(improvements), 1), 1) if improvements else round(avg_post - avg_pre, 1)

    # Score distribution across all (same buckets as per-course API)
    dist_pre = [0, 0, 0, 0, 0]
    dist_post = [0, 0, 0, 0, 0]

    def _score_bucket(score):
        if score <= 20:
            return 0
        if score <= 40:
            return 1
        if score <= 60:
            return 2
        if score <= 80:
            return 3
        return 4

    for s in total_pre_scores:
        dist_pre[_score_bucket(s)] += 1
    for s in total_post_scores:
        dist_post[_score_bucket(s)] += 1

    return jsonify({
        'avg_pre': avg_pre,
        'avg_post': avg_post,
        'avg_improvement': avg_improvement,
        'total_attempts': total_attempts,
        'total_passed': total_passed,
        'pass_rate': round(total_passed / max(total_attempts, 1) * 100),
        'total_courses': len(course_summaries),
        'total_users': len(set(pre_user_scores.keys()) | set(post_user_scores.keys())),
        'dist_pre': dist_pre,
        'dist_post': dist_post,
        'courses': course_summaries,
    })


@lms_bp.route('/lms/admin/course/<int:course_id>/quiz-analytics')
@login_required
@lms_admin_required
def quiz_analytics_api(course_id):
    """API: Quiz analytics for admin dashboard."""
    quizzes = LMSQuiz.query.filter_by(course_id=course_id).all()

    quiz_stats = []
    pre_scores = {}   # user_id -> best score
    post_scores = {}

    for qz in quizzes:
        attempts = LMSQuizAttempt.query.filter_by(quiz_id=qz.id).all()
        if not attempts:
            quiz_stats.append({
                'id': qz.id, 'title': qz.title, 'type': qz.quiz_type,
                'total_attempts': 0, 'unique_users': 0,
                'avg_score': 0, 'pass_rate': 0,
                'highest': 0, 'lowest': 0,
                'distribution': [0, 0, 0, 0, 0],
                'questions': []
            })
            continue

        scores = [a.score_percent for a in attempts]
        passed = sum(1 for a in attempts if a.passed)
        user_ids = set(a.user_id for a in attempts)

        # Score distribution: 0-20, 21-40, 41-60, 61-80, 81-100
        dist = [0, 0, 0, 0, 0]
        for s in scores:
            if s <= 20: dist[0] += 1
            elif s <= 40: dist[1] += 1
            elif s <= 60: dist[2] += 1
            elif s <= 80: dist[3] += 1
            else: dist[4] += 1

        # Per-question correct rate
        q_stats = []
        for q in qz.questions:
            correct_count = 0
            total_answered = 0
            for a in attempts:
                if a.answers_json:
                    answers = json.loads(a.answers_json)
                    ans = answers.get(str(q.id), '')
                    if ans:
                        total_answered += 1
                        from app.lms_extensions import grade_question
                        if grade_question(q, ans):
                            correct_count += 1
            q_stats.append({
                'id': q.id,
                'text': q.question_text[:80],
                'correct_rate': round(correct_count / max(total_answered, 1) * 100),
                'total_answered': total_answered
            })

        # Track pre/post per user (best score)
        for a in attempts:
            if qz.quiz_type == 'pre_test':
                if a.user_id not in pre_scores or a.score_percent > pre_scores[a.user_id]:
                    pre_scores[a.user_id] = a.score_percent
            elif qz.quiz_type == 'post_test':
                if a.user_id not in post_scores or a.score_percent > post_scores[a.user_id]:
                    post_scores[a.user_id] = a.score_percent

        quiz_stats.append({
            'id': qz.id, 'title': qz.title, 'type': qz.quiz_type,
            'total_attempts': len(attempts),
            'unique_users': len(user_ids),
            'avg_score': round(sum(scores) / len(scores), 1),
            'pass_rate': round(passed / len(attempts) * 100),
            'highest': round(max(scores), 1),
            'lowest': round(min(scores), 1),
            'distribution': dist,
            'questions': q_stats
        })

    # Pre vs Post comparison
    common_users = set(pre_scores.keys()) & set(post_scores.keys())
    comparison = []
    for uid in common_users:
        u = User.query.get(uid)
        comparison.append({
            'user_name': u.name if u else f'User #{uid}',
            'pre_score': pre_scores[uid],
            'post_score': post_scores[uid],
            'improvement': round(post_scores[uid] - pre_scores[uid], 1)
        })
    comparison.sort(key=lambda x: x['improvement'], reverse=True)

    avg_pre = round(sum(pre_scores.values()) / max(len(pre_scores), 1), 1) if pre_scores else 0
    avg_post = round(sum(post_scores.values()) / max(len(post_scores), 1), 1) if post_scores else 0

    # All attempts list
    all_attempts = []
    for qz in quizzes:
        for a in LMSQuizAttempt.query.filter_by(quiz_id=qz.id).order_by(
            LMSQuizAttempt.completed_at.desc()
        ).all():
            u = User.query.get(a.user_id)
            all_attempts.append({
                'user_name': u.name if u else f'User #{a.user_id}',
                'quiz_type': qz.quiz_type,
                'quiz_title': qz.title,
                'score': a.score,
                'total': a.total_questions,
                'score_percent': a.score_percent,
                'passed': a.passed,
                'completed_at': a.completed_at.strftime('%d/%m/%Y %H:%M') if a.completed_at else ''
            })

    return jsonify({
        'quiz_stats': quiz_stats,
        'avg_pre': avg_pre,
        'avg_post': avg_post,
        'avg_improvement': round(avg_post - avg_pre, 1) if pre_scores and post_scores else 0,
        'comparison': comparison,
        'attempts': all_attempts
    })

@lms_bp.route('/lms/admin/course/<int:course_id>/quiz/create', methods=['POST'])
@login_required
@lms_admin_required
def admin_create_quiz(course_id):
    """Admin: create new quiz"""

    quiz_type = request.form.get('quiz_type', 'pre_test')
    if not _valid_quiz_type(quiz_type):
        flash('ประเภท Quiz ไม่ถูกต้อง', 'warning')
        return redirect(url_for('lms_bp.admin_quizzes', course_id=course_id))
    existing = LMSQuiz.query.filter_by(course_id=course_id, quiz_type=quiz_type).first()
    if existing:
        flash(f'มี Quiz ประเภท "{quiz_type}" ในหลักสูตรนี้อยู่แล้ว', 'warning')
        return redirect(url_for('lms_bp.admin_quizzes', course_id=course_id))

    settings = _clamp_quiz_settings({
        'passing_score': request.form.get('passing_score', 60),
        'time_limit_minutes': request.form.get('time_limit', 0),
        'max_attempts': request.form.get('max_attempts', 0),
    })

    quiz = LMSQuiz(
        course_id=course_id,
        quiz_type=quiz_type,
        title=request.form.get('title', f'{quiz_type.replace("_", " ").title()}'),
        description=request.form.get('description', ''),
        time_limit_minutes=settings['time_limit_minutes'],
        passing_score=settings['passing_score'],
        max_attempts=settings['max_attempts'],
        is_required='is_required' in request.form or request.form.get('is_required') == 'on',
        randomize_mode=request.form.get('randomize_mode', 'none'),
    )
    db.session.add(quiz)
    db.session.commit()
    flash('สร้าง Quiz สำเร็จ!', 'success')
    return redirect(url_for('lms_bp.admin_quizzes', course_id=course_id))


@lms_bp.route('/lms/admin/quiz/<int:quiz_id>/update-settings', methods=['POST'])
@login_required
@lms_admin_required
def admin_update_quiz_settings(quiz_id):
    """Admin: update quiz settings (is_required, randomize_mode, etc.)"""
    quiz = LMSQuiz.query.get_or_404(quiz_id)
    quiz.title = request.form.get('title', quiz.title).strip()
    settings = _clamp_quiz_settings({
        'passing_score': request.form.get('passing_score', quiz.passing_score),
        'time_limit_minutes': request.form.get('time_limit', quiz.time_limit_minutes),
        'max_attempts': request.form.get('max_attempts', quiz.max_attempts),
    })
    quiz.passing_score = settings['passing_score']
    quiz.time_limit_minutes = settings['time_limit_minutes']
    quiz.max_attempts = settings['max_attempts']
    quiz.is_required = request.form.get('is_required') == 'on'
    quiz.randomize_mode = request.form.get('randomize_mode', 'none')
    db.session.commit()
    flash('บันทึกการตั้งค่า Quiz สำเร็จ!', 'success')
    return redirect(url_for('lms_bp.admin_quizzes', course_id=quiz.course_id))

@lms_bp.route('/lms/admin/quiz/<int:quiz_id>/migrate-to-bank', methods=['POST'])
@login_required
@lms_admin_required
def admin_migrate_quiz_to_bank(quiz_id):
    """Move inline quiz questions into the question bank."""
    from app.lms_extensions import migrate_quiz_questions_to_bank

    quiz = LMSQuiz.query.get_or_404(quiz_id)
    moved = migrate_quiz_questions_to_bank(quiz, created_by=current_user.id)
    db.session.commit()
    if moved:
        flash(f'ย้าย {moved} คำถามเข้าคลังแล้ว — แก้ไขได้ที่คลังคำถาม', 'success')
    else:
        flash('ไม่มีคำถามที่ต้องย้าย (ทุกข้อเชื่อมกับคลังแล้ว)', 'info')
    return redirect(url_for('lms_bp.admin_quizzes', course_id=quiz.course_id))


@lms_bp.route('/lms/admin/course/<int:course_id>/migrate-questions-to-bank', methods=['POST'])
@login_required
@lms_admin_required
def admin_migrate_course_questions_to_bank(course_id):
    """Move all inline quiz questions for a course into the bank."""
    from app.lms_extensions import migrate_quiz_questions_to_bank

    course = LMSCourse.query.get_or_404(course_id)
    quizzes = LMSQuiz.query.filter_by(course_id=course_id).all()
    moved = 0
    for qz in quizzes:
        moved += migrate_quiz_questions_to_bank(qz, created_by=current_user.id)
    db.session.commit()
    if moved:
        flash(f'ย้าย {moved} คำถามจากทุก Quiz เข้าคลังแล้ว', 'success')
    else:
        flash('ไม่มีคำถามที่ต้องย้าย', 'info')
    return redirect(url_for('lms_bp.admin_quizzes', course_id=course_id))


@lms_bp.route('/lms/admin/quiz/<int:quiz_id>/import-bank', methods=['POST'])
@login_required
@lms_admin_required
def admin_import_bank_questions(quiz_id):
    """Import selected questions from bank into a quiz."""
    from app.lms_extensions import copy_bank_item_to_quiz
    from app.models import LMSQuestionBankItem

    quiz = LMSQuiz.query.get_or_404(quiz_id)
    ids = [int(x) for x in request.form.getlist('bank_item_ids') if x.isdigit()]
    if not ids:
        flash('กรุณาเลือกคำถามจากคลัง', 'warning')
        return redirect(url_for('lms_bp.admin_quizzes', course_id=quiz.course_id))

    existing = {q.bank_item_id for q in quiz.questions if q.bank_item_id}
    order = len(quiz.questions) + 1
    added = 0
    for bid in ids:
        if bid in existing:
            continue
        item = LMSQuestionBankItem.query.get(bid)
        if not item:
            continue
        copy_bank_item_to_quiz(item, quiz, order)
        existing.add(bid)
        order += 1
        added += 1
    db.session.commit()
    flash(f'นำเข้า {added} คำถามจากคลังแล้ว', 'success')
    return redirect(url_for('lms_bp.admin_quizzes', course_id=quiz.course_id))


@lms_bp.route('/lms/admin/quiz/<int:quiz_id>/add_question', methods=['POST'])
@login_required
@lms_admin_required
def admin_add_question(quiz_id):
    """Deprecated: questions are managed in the question bank."""
    quiz = LMSQuiz.query.get_or_404(quiz_id)
    flash('กรุณาเพิ่มคำถามที่คลังคำถาม แล้วนำเข้า Quiz', 'info')
    return redirect(url_for('lms_bp.admin_question_bank', course_id=quiz.course_id))


@lms_bp.route('/lms/admin/question/<int:question_id>/delete', methods=['POST'])
@login_required
@lms_admin_required
def admin_delete_question(question_id):
    """Remove question from quiz (bank copy remains)."""
    q = LMSQuizQuestion.query.get_or_404(question_id)
    course_id = q.quiz.course_id
    db.session.delete(q)
    db.session.commit()
    flash('นำคำถามออกจาก Quiz แล้ว (ยังอยู่ในคลัง)', 'info')
    return redirect(url_for('lms_bp.admin_quizzes', course_id=course_id))


@lms_bp.route('/lms/admin/question/<int:question_id>/edit', methods=['POST'])
@login_required
@lms_admin_required
def admin_edit_question(question_id):
    """Redirect edits to question bank."""
    q = LMSQuizQuestion.query.get_or_404(question_id)
    if q.bank_item_id:
        flash('แก้ไขคำถามได้ที่คลังคำถาม', 'info')
        item = LMSQuestionBankItem.query.get(q.bank_item_id)
        return redirect(url_for('lms_bp.admin_question_bank',
                                course_id=item.course_id if item else q.quiz.course_id,
                                topic_id=item.topic_id if item else None,
                                edit=item.id if item else None))
    flash('คำถามนี้ไม่ได้มาจากคลัง — ลบแล้วเพิ่มใหม่จากคลัง', 'warning')
    return redirect(url_for('lms_bp.admin_quizzes', course_id=q.quiz.course_id))


@lms_bp.route('/lms/admin/quiz/<int:quiz_id>/toggle', methods=['POST'])
@login_required
@lms_admin_required
def admin_toggle_quiz(quiz_id):
    """Admin: toggle quiz active/inactive"""

    quiz = LMSQuiz.query.get_or_404(quiz_id)
    quiz.is_active = not quiz.is_active
    db.session.commit()
    flash(f'Quiz {"activated" if quiz.is_active else "deactivated"}', 'success')
    return redirect(url_for('lms_bp.admin_quizzes', course_id=quiz.course_id))


from app.lms_extensions import register_lms_extensions
register_lms_extensions(lms_bp)

