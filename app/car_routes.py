import os
import re
import uuid
from flask import Blueprint, render_template, request, jsonify, flash, redirect, url_for, current_app
from werkzeug.utils import secure_filename
from flask_login import login_required, current_user
from flask_wtf.csrf import CSRFError
from datetime import datetime, timedelta
from urllib.parse import urlparse
from app import db
from sqlalchemy import func
from app.models import Car, CarBooking, User, log_action, get_setting
from app.notification_routes import create_notification


# ── Phone validation: ยอมรูปแบบ 0XXXXXXXXX, +66XXXXXXXX, หรือมีขีด/ช่องว่าง/วงเล็บ
PHONE_RE = re.compile(r'^[+\d][\d\s\-()]{7,19}$')

def _valid_phone(s):
    if not s:
        return False
    return bool(PHONE_RE.match(s.strip()))


def _check_booking_overlap(car_id, start_time, end_time, exclude_booking_id=None):
    """Re-check overlap inside the same transaction. Use row-level lock when supported
    (Postgres). On SQLite the lock hint is silently ignored — the engine already
    serializes writes globally so it's still safe."""
    if not car_id:
        return None
    q = CarBooking.query.filter(
        CarBooking.car_id == car_id,
        CarBooking.status.in_(['approved', 'pending', 'maintenance']),
        CarBooking.start_time < end_time,
        CarBooking.end_time > start_time,
        CarBooking.actual_end_time.is_(None),
    )
    if exclude_booking_id is not None:
        q = q.filter(CarBooking.id != exclude_booking_id)
    try:
        q = q.with_for_update(read=True, of=CarBooking)
    except Exception:
        # Some dialects (older SQLite) do not support FOR UPDATE — fall back silently
        pass
    return q.first()


def _check_driver_overlap(driver_name, start_time, end_time, exclude_booking_id=None):
    """Return an overlapping company-driver booking, if the same driver is already assigned."""
    driver_name = (driver_name or '').strip()
    if not driver_name:
        return None
    q = CarBooking.query.filter(
        CarBooking.driver_name == driver_name,
        CarBooking.need_driver == True,
        CarBooking.status.in_(['approved', 'pending']),
        CarBooking.start_time < end_time,
        CarBooking.end_time > start_time,
        CarBooking.actual_end_time.is_(None),
    )
    if exclude_booking_id is not None:
        q = q.filter(CarBooking.id != exclude_booking_id)
    return q.order_by(CarBooking.start_time).first()


def _booking_cancel_block_reason(booking):
    """Keep security/audit state intact once a vehicle has left the site."""
    if booking.actual_start_time:
        return 'รถถูกบันทึกออกจากบริษัทไปแล้ว ไม่สามารถยกเลิกการจองได้ — ติดต่อแอดมินถ้าต้องการเปลี่ยนแปลง'
    if booking.status not in ['pending', 'approved']:
        return 'สถานะการจองนี้ไม่สามารถยกเลิกได้แล้ว'
    return None


def _car_is_bookable(car_id):
    if not car_id:
        return True, None
    try:
        cid = int(car_id)
    except (TypeError, ValueError):
        return False, 'รหัสรถไม่ถูกต้อง'
    car = _active_cars_query().filter(Car.id == cid).first()
    if not car:
        return False, 'รถคันนี้ไม่พร้อมให้จอง (อาจถูกปิดใช้งาน)'
    return True, None


def _validate_booking_for_approval(
    booking,
    car_id_override=None,
    custom_car_detail_override=None,
    driver_name_override=None,
    start_time_override=None,
    end_time_override=None,
    allow_car_overlap=False,
    allow_past_start=False,
):
    """Server-side checks before setting status to approved."""
    effective_driver_name = (
        driver_name_override if driver_name_override is not None else booking.driver_name
    )
    effective_start = start_time_override or booking.start_time
    effective_end = end_time_override or booking.end_time
    effective_custom_car = (
        custom_car_detail_override if custom_car_detail_override is not None else booking.custom_car_detail
    )
    if not allow_past_start and effective_start and effective_start < datetime.now():
        return 'ไม่สามารถอนุมัติคำขอที่เวลาเริ่มต้นผ่านไปแล้ว — กรุณาแก้ไขช่วงเวลาก่อนอนุมัติ'
    if booking.need_driver and not (effective_driver_name or '').strip():
        return 'กรุณากรอกข้อมูลคนขับก่อนอนุมัติ'
    effective_car_id = car_id_override if car_id_override is not None else booking.car_id
    if not effective_car_id and not (effective_custom_car or '').strip():
        return 'กรุณาระบุรถก่อนอนุมัติ (เลือกรถในระบบหรือระบุรถนอกระบบ)'
    if effective_car_id:
        ok, msg = _car_is_bookable(effective_car_id)
        if not ok:
            return msg
        overlap = _check_booking_overlap(
            int(effective_car_id), effective_start, effective_end, exclude_booking_id=booking.id
        )
        if overlap and not allow_car_overlap:
            if overlap.status == 'maintenance':
                return 'รถคันนี้อยู่ในช่วงซ่อมบำรุง — ไม่สามารถอนุมัติทับช่วงเวลานี้ได้'
            return 'รถคันนี้มีการจองทับช่วงเวลานี้แล้ว — ตรวจสอบปฏิทินก่อนอนุมัติ'
        if overlap and overlap.status == 'maintenance':
            return 'รถคันนี้อยู่ในช่วงซ่อมบำรุง — ไม่สามารถอนุมัติทับช่วงเวลานี้ได้'
    if booking.need_driver and effective_driver_name:
        driver_overlap = _check_driver_overlap(
            effective_driver_name, effective_start, effective_end, exclude_booking_id=booking.id
        )
        if driver_overlap:
            return 'คนขับคนนี้มีงานทับช่วงเวลานี้แล้ว — กรุณาเลือกคนขับหรือช่วงเวลาอื่น'
    return None


def _security_access_required():
    """Security screens — same gate as admin nav link."""
    if not current_user.is_authenticated or not current_user.has_car_access:
        return False
    return True


def _security_today_bounds(now=None):
    now = now or datetime.now()
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    end = now.replace(hour=23, minute=59, second=59, microsecond=999999)
    return now, start, end


def _security_trip_status(booking):
    """Derive gate status from actual in/out times."""
    if booking.actual_start_time and not booking.actual_end_time:
        return 'out'
    if booking.actual_start_time and booking.actual_end_time:
        return 'completed'
    return 'waiting'


def _security_today_query(now=None):
    """Approved/maintenance trips overlapping today."""
    now, today_start, today_end = _security_today_bounds(now)
    return CarBooking.query.filter(
        CarBooking.status.in_(['approved', 'maintenance']),
        CarBooking.start_time <= today_end,
        CarBooking.end_time >= today_start,
    )


def _security_sort_bookings(bookings):
    priority = {'waiting': 0, 'out': 1, 'completed': 2}
    return sorted(
        bookings,
        key=lambda b: (priority.get(_security_trip_status(b), 9), b.start_time or datetime.min),
    )


def _security_stats(bookings, now=None):
    now = now or datetime.now()
    stats = {'total': 0, 'waiting': 0, 'out': 0, 'completed': 0, 'late': 0}
    for b in bookings:
        st = _security_trip_status(b)
        stats['total'] += 1
        if st in stats:
            stats[st] += 1
        if st == 'waiting' and b.start_time and now > b.start_time:
            stats['late'] += 1
    return stats


def _security_car_label(booking):
    if booking.car:
        return booking.car.registration
    if booking.custom_car_detail:
        return booking.custom_car_detail
    return 'ยังไม่ระบุทะเบียน'


def _security_booking_overlaps_today(booking, now=None):
    _, today_start, today_end = _security_today_bounds(now)
    return booking.start_time <= today_end and booking.end_time >= today_start


def _serialize_security_booking(booking, now=None):
    now = now or datetime.now()
    status = _security_trip_status(booking)
    is_late = status == 'waiting' and booking.start_time and now > booking.start_time
    return {
        'id': booking.id,
        'booking_id': booking.booking_id or f'CB-{booking.id:06d}',
        'status': status,
        'workflow_status': booking.status,
        'is_late': is_late,
        'car_label': _security_car_label(booking),
        'title': booking.title,
        'purpose': booking.purpose,
        'user_name': booking.user.name if booking.user else '—',
        'booker_phone': booking.booker_phone or '',
        'need_driver': bool(booking.need_driver),
        'driver_name': booking.driver_name or '',
        'driver_phone': booking.driver_phone or '',
        'scheduled_start': booking.start_time.strftime('%H:%M') if booking.start_time else '',
        'scheduled_end': booking.end_time.strftime('%H:%M') if booking.end_time else '',
        'actual_start': booking.actual_start_time.strftime('%H:%M') if booking.actual_start_time else None,
        'actual_end': booking.actual_end_time.strftime('%H:%M') if booking.actual_end_time else None,
        'can_record_start': not booking.actual_start_time,
        'can_record_end': bool(booking.actual_start_time and not booking.actual_end_time),
        'search': ' '.join(filter(None, [
            _security_car_label(booking),
            booking.user.name if booking.user else '',
            booking.title,
            booking.purpose,
            booking.driver_name or '',
            booking.booking_id or '',
        ])),
    }


def _active_maintenance_by_car(now=None):
    """Map car_id → active maintenance booking (currently in shop, not yet returned)."""
    now = now or datetime.now()
    rows = CarBooking.query.filter(
        CarBooking.status == 'maintenance',
        CarBooking.car_id.isnot(None),
        CarBooking.start_time <= now,
        CarBooking.end_time >= now,
        CarBooking.actual_end_time.is_(None),
    ).all()
    return {r.car_id: r for r in rows}


car_bp = Blueprint('car_bp', __name__, url_prefix='/car')


@car_bp.errorhandler(CSRFError)
def handle_car_csrf_error(e):
    return jsonify({'success': False, 'message': 'CSRF token หมดอายุ กรุณารีเฟรชหน้าแล้วลองใหม่'}), 400

@car_bp.before_request
def check_car_maintenance():
    """Block non-admin users when car app is in maintenance mode."""
    status = get_setting('car_status', 'normal')
    if status == 'maintenance':
        if current_user.is_authenticated and current_user.has_car_access:
            return None
        wants_json = (
            '/api/' in request.path
            or request.path.rstrip('/').endswith('/book')
            or request.is_json
            or 'application/json' in (request.headers.get('Accept') or '')
        )
        if wants_json:
            return jsonify({
                'success': False,
                'message': get_setting('car_maintenance_message', 'ระบบจองรถปิดปรับปรุงชั่วคราว'),
            }), 503
        return redirect(url_for('main.maintenance_page', app='car'))


def _looks_like_google_maps_url(url):
    """รับเฉพาะลิงก์ http(s) ที่ชี้ไปยังโดเมนที่เกี่ยวกับ Google Maps"""
    try:
        p = urlparse(url.strip())
        if p.scheme not in ('http', 'https'):
            return False
        host = (p.netloc or '').lower()
        return bool(host) and (
            'google.' in host
            or 'goo.gl' in host
            or 'maps.app' in host
        )
    except Exception:
        return False


def _validate_tvop_google_maps(google_maps_raw):
    """Validate Google Maps link when TVOP driver is requested. Returns (link, error)."""
    google_maps_raw = (google_maps_raw or '').strip()
    if not google_maps_raw:
        return None, 'กรุณาวางลิงก์ตำแหน่งปลายทางจาก Google Maps'
    google_maps_raw = google_maps_raw[:512]
    if not _looks_like_google_maps_url(google_maps_raw):
        return None, 'ลิงก์ไม่ถูกต้อง — ใช้ลิงก์จาก Google Maps (เช่น maps.google.com หรือ goo.gl/maps)'
    return google_maps_raw, None


def _parse_naive_datetime(val):
    """Parse datetime-local / ISO string as local naive time."""
    t = str(val).strip().replace('Z', '').replace('T', ' ')
    # FullCalendar may append a timezone offset; the app stores local naive datetimes.
    t = re.sub(r'[+-]\d{2}:\d{2}$', '', t)
    if len(t) == 16:
        t += ':00'
    return datetime.fromisoformat(t)


def _static_file_exists(relative_path):
    """Return True only for existing files under Flask's static folder."""
    rel = (relative_path or '').strip().lstrip('/\\')
    if not rel or not current_app.static_folder:
        return False
    try:
        static_root = os.path.abspath(current_app.static_folder)
        candidate = os.path.abspath(os.path.join(static_root, rel))
        if os.path.commonpath([static_root, candidate]) != static_root:
            return False
        return os.path.isfile(candidate)
    except (OSError, ValueError):
        return False


def _car_image_path_or_none(car):
    if not car or not car.image_path:
        return None
    image_path = car.image_path.strip()
    return image_path if _static_file_exists(image_path) else None

def _active_cars_query():
    """Cars available for booking (treat NULL is_active as active)."""
    return Car.query.filter((Car.is_active == True) | (Car.is_active.is_(None)))


CAR_CALENDAR_PALETTE = (
    '#64748b', '#78716c', '#57534e', '#0369a1', '#0f766e',
    '#92400e', '#4d7c0f', '#6b7280', '#71717a', '#52796f',
    '#9a3412', '#334155', '#475569', '#0284c7', '#a16207',
)


def _car_calendar_color(car_id=None, fallback_key=None):
    """Stable accent color per car for calendar blocks."""
    if car_id:
        return CAR_CALENDAR_PALETTE[int(car_id) % len(CAR_CALENDAR_PALETTE)]
    key = (fallback_key or '').strip()
    if key:
        return CAR_CALENDAR_PALETTE[abs(hash(key)) % len(CAR_CALENDAR_PALETTE)]
    return '#64748b'


def _booking_status_accent(status):
    """Calendar block colors — match status filter badges in car_calendar.html."""
    if status == 'pending':
        return '#78716c'
    if status == 'approved':
        return '#65a30d'
    if status == 'maintenance':
        return '#b45309'
    if status == 'rejected':
        return '#b91c1c'
    if status == 'cancelled':
        return '#64748b'
    return '#64748b'


def _default_booker_phone(user_id):
    user = User.query.get(user_id)
    if user and user.car_booker_phone:
        return user.car_booker_phone.strip()
    last = CarBooking.query.filter_by(user_id=user_id).order_by(CarBooking.created_at.desc()).first()
    return (last.booker_phone or '').strip() if last else ''


def _save_user_booker_phone(user, phone):
    phone = (phone or '').strip()
    if not phone or not _valid_phone(phone):
        return
    if user.car_booker_phone != phone:
        user.car_booker_phone = phone[:20]
        db.session.commit()


def _user_display_name(user):
    if not user:
        return ''
    return user.name or getattr(user, 'username', '') or user.employee_id or ''


def _booking_visibility_props(b, viewer):
    """Scope calendar event fields by viewer (owner / car admin / other users)."""
    is_admin = viewer.is_authenticated and viewer.has_car_access
    is_mine = viewer.is_authenticated and b.user_id == viewer.id
    can_see_detail = is_admin or is_mine or b.status == 'maintenance'

    if can_see_detail:
        user_label = b.user.name if b.user else 'ไม่ระบุ'
    else:
        user_label = 'มีการจองแล้ว'

    props = {
        'is_mine': is_mine,
        'user': user_label,
        'car': (
            f"{b.car.brand} - {b.car.registration}" if b.car and b.car.brand
            else (b.car.registration if b.car else (b.custom_car_detail if b.custom_car_detail else 'ไม่ระบุรถ'))
        ),
        'plate': (b.car.registration if b.car else (b.custom_car_detail or ''))[:24] or '—',
        'car_id': b.car_id,
        'car_brand': b.car.brand if b.car else None,
        'car_color': _car_calendar_color(b.car_id, b.custom_car_detail or str(b.id)),
        'status_accent': _booking_status_accent(b.status),
        'custom_car_detail': b.custom_car_detail if can_see_detail else None,
        'car_image_path': _car_image_path_or_none(b.car),
        'purpose': b.purpose if can_see_detail else 'รายละเอียดการจอง (เฉพาะผู้จองและแอดมิน)',
        'booking_title': b.title if can_see_detail else 'จองแล้ว',
        'status': b.status,
        'booker_phone': b.booker_phone if can_see_detail else None,
        'need_driver': b.need_driver if can_see_detail else False,
        'external_hire_requested': bool(getattr(b, 'external_hire_requested', False)) if can_see_detail else False,
        'cancel_if_no_tvop_driver': bool(getattr(b, 'cancel_if_no_tvop_driver', False)) if can_see_detail else False,
        'tvop_driver_choice': (getattr(b, 'tvop_driver_choice', None) or '') if can_see_detail else '',
        'google_maps_link': (getattr(b, 'google_maps_link', None) or '') if can_see_detail else '',
        'driver_name': b.driver_name if can_see_detail else None,
        'driver_phone': b.driver_phone if can_see_detail else None,
        'booking_id': b.booking_id,
        'can_see_detail': can_see_detail,
    }
    if can_see_detail:
        props['user_id'] = b.user_id
    return props, can_see_detail


# --- User Routes ---

@car_bp.route('/calendar')
@login_required
def calendar():
    active_cars = _active_cars_query().all()
    default_phone = _default_booker_phone(current_user.id)
    car_colors = {c.id: _car_calendar_color(c.id) for c in active_cars}
    return render_template(
        'car_calendar.html',
        active_cars=active_cars,
        car_colors=car_colors,
        current_user_id=current_user.id,
        default_booker_phone=default_phone,
        default_driver_name=_user_display_name(current_user),
    )

@car_bp.route('/api/bookings')
@login_required
def api_bookings():
    start = request.args.get('start')
    end = request.args.get('end')
    car_id = request.args.get('car_id')
    
    if not start or not end:
        return jsonify({'error': 'กรุณาระบุช่วงวันที่ start และ end'}), 400

    query = CarBooking.query
    if start and end:
        try:
            start_date = _parse_naive_datetime(start)
            end_date = _parse_naive_datetime(end)
        except (ValueError, TypeError):
            return jsonify({'error': 'รูปแบบวันที่ start/end ไม่ถูกต้อง'}), 400
        if start_date >= end_date:
            return jsonify({'error': 'ช่วงวันที่ไม่ถูกต้อง'}), 400
        # Find any booking that overlaps with the requested range
        query = query.filter(CarBooking.start_time < end_date, CarBooking.end_time > start_date)
        
    if car_id:
        query = query.filter(CarBooking.car_id == car_id)
        
    bookings = query.all()
    
    events = []
    for b in bookings:
        # Skip cancelled and rejected bookings so they do not clutter the calendar
        if b.status in ('cancelled', 'rejected'):
            continue
            
        color = _booking_status_accent(b.status)
            
        car_display = f"{b.car.brand} - {b.car.registration}" if b.car and b.car.brand else (b.car.registration if b.car else (b.custom_car_detail if b.custom_car_detail else "ไม่ระบุรถ"))
        plate_short = (b.car.registration if b.car else (b.custom_car_detail or ''))[:24] or '—'

        # ── ถ้า รปภ. กดคืนรถแล้ว (actual_end_time) ให้ใช้เวลาคืนจริงเป็นเวลาสิ้นสุดในปฏิทิน
        # เพื่อให้สถานะรถกลับมาว่างทันทีหลังจากคืน — ถ้ายังไม่ได้กด ใช้เวลาที่จอง (end_time) ตามเดิม
        # หมายเหตุ: ปกป้องกรณี actual_end_time <= start_time (อย่าให้ event มีระยะเวลาเป็นลบ)
        returned_early = bool(b.actual_end_time and b.actual_end_time < b.end_time and b.actual_end_time > b.start_time)
        effective_end = b.actual_end_time if (b.actual_end_time and b.actual_end_time > b.start_time) else b.end_time

        is_all_day = b.start_time.date() != effective_end.date()
        end_iso = effective_end.isoformat()
        if is_all_day:
            # For all-day events, FullCalendar treats the end date as strictly exclusive (ignoring time).
            # We must add 1 day to the end date so it renders across the final day correctly.
            adjusted_end = effective_end + timedelta(days=1)
            # Use midnight to make it clean
            adjusted_end = adjusted_end.replace(hour=0, minute=0, second=0, microsecond=0)
            end_iso = adjusted_end.isoformat()

        # ปรับสีและคำนำหน้า title เมื่อรถถูกคืนเรียบร้อยแล้ว เพื่อสื่อให้รู้ทันทีว่ารถว่างแล้ว
        display_title = f"{car_display} - {b.title}"
        if b.actual_end_time:
            if b.status == 'maintenance' and returned_early:
                color = '#9ca3af'
                display_title = f"✅ {car_display} - กลับจากซ่อมก่อนกำหนด"
            elif b.status == 'maintenance':
                color = '#9ca3af'
                display_title = f"✅ {car_display} - {b.title} (เสร็จแล้ว)"
            else:
                color = '#9ca3af'  # neutral gray = สิ้นสุดแล้ว
                display_title = f"✅ {display_title}"

        ext_props, can_see_detail = _booking_visibility_props(b, current_user)
        if not can_see_detail and b.status != 'maintenance':
            display_title = f"{plate_short} · ไม่ว่าง"

        ext_props.update({
            'original_start': b.start_time.isoformat(),
            'original_end': b.end_time.isoformat(),
            'actual_start_time': b.actual_start_time.isoformat() if b.actual_start_time else None,
            'actual_end_time': b.actual_end_time.isoformat() if b.actual_end_time else None,
            'returned': bool(b.actual_end_time),
            'returned_early': returned_early,
        })

        events.append({
            'id': b.id,
            'title': display_title,
            'start': b.start_time.isoformat(),
            'end': end_iso,
            'allDay': is_all_day,
            'color': color,
            'extendedProps': ext_props,
        })
    return jsonify(events)

@car_bp.route('/api/current_car_status')
@login_required
def current_car_status():
    time_str = request.args.get('time')
    now = datetime.now()
    if time_str:
        try:
            now = _parse_naive_datetime(time_str)
        except (ValueError, TypeError):
            return jsonify({'success': False, 'message': 'รูปแบบวันที่/เวลาไม่ถูกต้อง'}), 400
        
    active_cars = Car.query.filter((Car.is_active == True) | (Car.is_active.is_(None))).all()
    
    # current active bookings — exclude cars already returned by security
    current_bookings = CarBooking.query.filter(
        CarBooking.status.in_(['approved', 'pending', 'maintenance']),
        CarBooking.start_time <= now,
        CarBooking.end_time >= now,
        CarBooking.actual_end_time.is_(None)  # car not yet returned
    ).all()
    
    busy_bookings_by_car = {}
    for b in current_bookings:
        if b.car_id:
            busy_bookings_by_car.setdefault(b.car_id, []).append(b)
    
    # Upcoming maintenance within next 7 days (not yet started)
    upcoming_maintenance = CarBooking.query.filter(
        CarBooking.status == 'maintenance',
        CarBooking.start_time > now,
        CarBooking.start_time <= now + timedelta(days=7)
    ).all()
    upcoming_maint_map = {m.car_id: m for m in upcoming_maintenance if m.car_id}
    
    status_data = []
    for car in active_cars:
        if car.id in busy_bookings_by_car:
            busy_rows = sorted(busy_bookings_by_car[car.id], key=lambda row: row.start_time)
            b = busy_rows[0]
            latest_end = max(row.end_time for row in busy_rows)
            until_str = latest_end.strftime('%H:%M')
            if latest_end.date() != now.date():
                until_str = latest_end.strftime('%d/%m %H:%M')
            
            # Distinguish maintenance vs regular busy
            car_status = 'maintenance' if any(row.status == 'maintenance' for row in busy_rows) else 'busy'
            details = car.details
            if len(busy_rows) > 1:
                details = f"{details or ''} (มีรายการทับซ้อน {len(busy_rows)} รายการ)".strip()
                
            status_data.append({
                'id': car.id,
                'registration': car.registration,
                'brand': car.brand,
                'details': details,
                'capacity': car.capacity,
                'status': car_status,
                'until': until_str,
                'image_path': _car_image_path_or_none(car)
            })
        elif car.id in upcoming_maint_map:
            # Car is available now but has upcoming maintenance scheduled
            m = upcoming_maint_map[car.id]
            maint_start = m.start_time.strftime('%d/%m %H:%M')
            status_data.append({
                'id': car.id,
                'registration': car.registration,
                'brand': car.brand,
                'details': car.details,
                'capacity': car.capacity,
                'status': 'maintenance_soon',
                'maintenance_start': maint_start,
                'image_path': _car_image_path_or_none(car)
            })
        else:
            status_data.append({
                'id': car.id,
                'registration': car.registration,
                'brand': car.brand,
                'details': car.details,
                'capacity': car.capacity,
                'status': 'available',
                'image_path': _car_image_path_or_none(car)
            })
            
    return jsonify(status_data)


def _company_driver_slots_free(start_dt, end_dt):
    """
    ประมาณการคิวพนักงานขับบริษัทที่เหลือ:
    จำนวนคนขับ active ใน master - จำนวนการจองที่ทับช่วงเวลาและเลือก 'ต้องการพนักงานขับ' (รออนุมัติ/อนุมัติแล้ว)
    """
    from app.models import CompanyDriver
    total = CompanyDriver.query.filter_by(is_active=True).count()
    overlapping_needs = CarBooking.query.filter(
        CarBooking.status.in_(['approved', 'pending']),
        CarBooking.need_driver == True,
        CarBooking.start_time < end_dt,
        CarBooking.end_time > start_dt,
        CarBooking.actual_end_time.is_(None),
    ).count()
    free = total - overlapping_needs
    if free < 0:
        free = 0
    needs_decision = total <= 0 or free <= 0
    return {
        'total_drivers': total,
        'overlapping_need_driver_bookings': overlapping_needs,
        'free_slots': free,
        'has_available_company_driver': total > 0 and free > 0,
        'needs_user_decision': needs_decision,
    }


@car_bp.route('/api/company-driver-availability')
@login_required
def api_company_driver_availability():
    """สำหรับฟอร์มจอง: ตรวจว่าช่วงเวลามีพนักงานขับบริษัทว่างหรือไม่"""
    start_raw = request.args.get('start_time', '')
    end_raw = request.args.get('end_time', '')
    if not start_raw or not end_raw:
        return jsonify({'success': False, 'message': 'กรุณาระบุช่วงเวลา'}), 400

    try:
        start_dt = _parse_naive_datetime(start_raw)
        end_dt = _parse_naive_datetime(end_raw)
    except (ValueError, TypeError):
        return jsonify({'success': False, 'message': 'รูปแบบวันที่ไม่ถูกต้อง'}), 400
    if start_dt >= end_dt:
        return jsonify({'success': False, 'message': 'เวลาไม่ถูกต้อง'}), 400
    info = _company_driver_slots_free(start_dt, end_dt)
    return jsonify({'success': True, **info})


@car_bp.route('/api/my/booker_phone', methods=['GET', 'POST'])
@login_required
def my_booker_phone():
    """Get/save the user's default contact phone for car bookings."""
    if request.method == 'GET':
        return jsonify({'success': True, 'phone': _default_booker_phone(current_user.id)})

    data = request.get_json(silent=True) or {}
    phone = (data.get('phone') or '').strip()
    if not phone:
        return jsonify({'success': False, 'message': 'กรุณาระบุเบอร์โทรศัพท์'}), 400
    if not _valid_phone(phone):
        return jsonify({'success': False, 'message': 'รูปแบบเบอร์โทรศัพท์ไม่ถูกต้อง'}), 400
    _save_user_booker_phone(current_user, phone)
    return jsonify({'success': True, 'phone': phone, 'message': 'บันทึกเบอร์โทรแล้ว'})


@car_bp.route('/book', methods=['POST'])
@login_required
def book_car():
    car_id = request.form.get('car_id')
    title = request.form.get('title')
    purpose = request.form.get('purpose')
    start_time_str = request.form.get('start_time')
    end_time_str = request.form.get('end_time')
    
    # New fields
    booker_phone = request.form.get('booker_phone')
    need_driver = request.form.get('need_driver') == 'true'
    driver_name = request.form.get('driver_name')
    confirm_overlap = request.form.get('confirm_overlap') == 'true'
    tvop_choice_raw = (request.form.get('tvop_driver_choice') or '').strip()
    
    # car_id can be empty/None if user doesn't specify
    if not car_id:
        car_id = None
    else:
        try:
            car_id = int(car_id)
        except (TypeError, ValueError):
            return jsonify({'success': False, 'message': 'รหัสรถไม่ถูกต้อง'})
        
    # H5: strip + length validation
    title = (title or '').strip()[:150]
    purpose = (purpose or '').strip()
    booker_phone = (booker_phone or '').strip()
    driver_name = (driver_name or '').strip() or None

    if not all([title, purpose, start_time_str, end_time_str, booker_phone]):
        return jsonify({'success': False, 'message': 'กรุณากรอกข้อมูลให้ครบถ้วน (รวมถึงเบอร์โทรศัพท์)'})

    if not _valid_phone(booker_phone):
        return jsonify({'success': False, 'message': 'รูปแบบเบอร์โทรศัพท์ไม่ถูกต้อง — กรอกเช่น 0812345678'})

    try:
        start_time = _parse_naive_datetime(start_time_str)
        end_time = _parse_naive_datetime(end_time_str)
        
        # ── Past-date guard (server-side) ──
        if start_time < datetime.now():
            return jsonify({'success': False, 'message': 'ไม่สามารถจองย้อนหลังได้ กรุณาเลือกวันที่ปัจจุบันหรืออนาคต'})
        
        # ── Time range validation (server-side) ──
        if start_time >= end_time:
            return jsonify({'success': False, 'message': 'เวลาสิ้นสุดต้องมากกว่าเวลาเริ่มต้น'})

        # เมื่อต้องการคนขับ TVOP ต้องเลือกอย่างใดอย่างหนึ่งในเมนู และแนบลิงก์ Google Maps (บันทึกให้แอดมิน)
        TVOP_CHOICES = {'hire_if_no_tvop', 'cancel_if_no_tvop', 'hire_with_driver'}
        external_hire_flag = False
        cancel_tvop_flag = False
        tvop_choice_db = None
        if need_driver:
            if tvop_choice_raw not in TVOP_CHOICES:
                return jsonify({
                    'success': False,
                    'message': (
                        'กรุณาเลือกแนวทางจากเมนู TVOP: '
                        '「ต้องการจ้างรถพร้อมคนขับ — ถ้าไม่มีคนขับรถ TVOP」, '
                        '「ให้ยกเลิกการจองนี้ได้เลย — ถ้าไม่มีคนขับรถ TVOP」, '
                        'หรือ「ต้องการจ้างรถพร้อมคนขับ」'
                    ),
                })
            tvop_choice_db = tvop_choice_raw
            cancel_tvop_flag = tvop_choice_raw == 'cancel_if_no_tvop'
            external_hire_flag = tvop_choice_raw in ('hire_if_no_tvop', 'hire_with_driver')
        else:
            tvop_choice_raw = ''
            if not driver_name:
                return jsonify({'success': False, 'message': 'กรุณาระบุชื่อผู้ขับขี่เมื่อเลือกขับเอง'})

        google_maps_raw = (request.form.get('google_maps_link') or '').strip()
        maps_link_db = None
        if need_driver:
            maps_link_db, maps_err = _validate_tvop_google_maps(google_maps_raw)
            if maps_err:
                return jsonify({'success': False, 'message': maps_err})

        if car_id:
            ok, car_err = _car_is_bookable(car_id)
            if not ok:
                return jsonify({'success': False, 'message': car_err})

        # Overlap: maintenance always blocks; other overlaps need user confirm
        if car_id:
            overlap = _check_booking_overlap(int(car_id), start_time, end_time)
            if overlap:
                if overlap.status == 'maintenance':
                    return jsonify({
                        'success': False,
                        'message': 'รถคันนี้อยู่ในช่วงซ่อมบำรุง กรุณาเลือกรถอื่นหรือช่วงเวลาอื่น',
                    })
                if not confirm_overlap:
                    return jsonify({'success': False, 'needs_confirmation': True, 'message': 'รถคันนี้มีการจองในช่วงเวลาดังกล่าวแล้ว คุณต้องการยืนยันการจองซ้อนหรือไม่?'})

        from app.utils import generate_booking_id
        new_booking = CarBooking(
            user_id=current_user.id,
            booking_id=generate_booking_id(),
            car_id=car_id,
            title=title,
            purpose=purpose,
            booker_phone=booker_phone,
            need_driver=need_driver,
            driver_name=driver_name,
            external_hire_requested=bool(external_hire_flag),
            cancel_if_no_tvop_driver=bool(cancel_tvop_flag),
            tvop_driver_choice=tvop_choice_db,
            google_maps_link=maps_link_db,
            start_time=start_time,
            end_time=end_time,
            status='pending'
        )
        db.session.add(new_booking)
        db.session.flush()
        if car_id:
            overlap = _check_booking_overlap(int(car_id), start_time, end_time, exclude_booking_id=new_booking.id)
            if overlap and overlap.status == 'maintenance':
                db.session.rollback()
                return jsonify({
                    'success': False,
                    'message': 'รถคันนี้อยู่ในช่วงซ่อมบำรุง กรุณาเลือกรถอื่นหรือช่วงเวลาอื่น',
                })
            if overlap and not confirm_overlap:
                db.session.rollback()
                return jsonify({'success': False, 'needs_confirmation': True, 'message': 'รถคันนี้มีการจองในช่วงเวลาดังกล่าวแล้ว คุณต้องการยืนยันการจองซ้อนหรือไม่?'})
        db.session.commit()
        _save_user_booker_phone(current_user, booker_phone)
        
        # Notify admins
        car_display = ""
        if car_id:
            car = Car.query.get(car_id)
            if car:
                car_display = f" ({car.registration})"
            
        msg_extra = ""
        if cancel_tvop_flag:
            msg_extra = " [ผู้จองแจ้ง: ให้ยกเลิกการจองนี้ได้เลย — ถ้าไม่มีคนขับรถ TVOP]"
        elif tvop_choice_db == 'hire_with_driver':
            msg_extra = " [ผู้จองแจ้ง: ต้องการจ้างรถพร้อมคนขับ — โปรดประสาน/พิจารณา]"
        elif external_hire_flag:
            msg_extra = " [ผู้จองแจ้ง: ต้องการจ้างรถพร้อมคนขับ — ถ้าไม่มีคนขับรถ TVOP — โปรดประสาน/พิจารณา]"
        create_notification(
            user_id=None, # Broadcast to admins
            title="มีคำขอจองรถใหม่",
            message=f"คุณ {current_user.name} ได้ส่งคำขอจองรถ{car_display}{msg_extra} กรุณาตรวจสอบและดำเนินการ",
            link=url_for('car_bp.manage_approvals'),
            notif_type='info'
        )
        
        return jsonify({'success': True, 'message': 'ส่งคำขอจองรถเรียบร้อยแล้ว — แอดมินจะตรวจสอบและแจ้งผลผ่านการแจ้งเตือนในระบบ'})
    except Exception as e:
        db.session.rollback()
        current_app.logger.exception('book_car failed')
        return jsonify({'success': False, 'message': 'ไม่สามารถบันทึกคำขอจองได้ กรุณาลองใหม่อีกครั้ง'})

@car_bp.route('/api/booking/<int:booking_id>/cancel', methods=['POST'])
@login_required
def cancel_booking(booking_id):
    booking = CarBooking.query.get_or_404(booking_id)
    
    # Check if the user owns this booking or is an admin/superadmin
    if booking.user_id != current_user.id and not current_user.has_car_access:
        return jsonify({'success': False, 'message': 'คุณไม่มีสิทธิ์ยกเลิกการจองนี้'})

    cancel_err = _booking_cancel_block_reason(booking)
    if cancel_err:
        return jsonify({'success': False, 'message': cancel_err}), 400
        
    data = request.get_json(silent=True) or {}
    reason = (data.get('reason') or '').strip()
    
    if not reason:
        return jsonify({'success': False, 'message': 'กรุณาระบุเหตุผลการยกเลิก'})
        
    try:
        booking.status = 'cancelled'
        booking.reason = f"ยกเลิกโดยผู้จอง: {reason}"
        booking.updated_at = datetime.now()
        
        # Notify admins
        car_display = f" ({booking.car.registration})" if booking.car else ""
        create_notification(
            user_id=None, # Broadcast to admins
            title="ผู้ใช้ยกเลิกการจองรถ",
            message=f"คุณ {current_user.name} ได้ยกเลิกการจองรถ{car_display} เหตุผล: {reason}",
            link=url_for('car_bp.manage_approvals'),
            notif_type='warning'
        )
        
        db.session.commit()
        return jsonify({'success': True, 'message': 'ยกเลิกการจองเรียบร้อยแล้ว'})
    except Exception:
        db.session.rollback()
        current_app.logger.exception('cancel_booking failed')
        return jsonify({'success': False, 'message': 'ไม่สามารถยกเลิกการจองได้ กรุณาลองใหม่อีกครั้ง'}), 500


def _car_to_api_dict(car):
    return {
        'id': car.id,
        'registration': car.registration,
        'brand': car.brand,
        'capacity': car.capacity,
        'details': car.details,
        'image_path': _car_image_path_or_none(car),
    }


@car_bp.route('/api/available_cars')
@login_required
def api_available_cars():
    start_time_str = request.args.get('start_time')
    end_time_str = request.args.get('end_time')
    
    if not start_time_str or not end_time_str:
        cars = _active_cars_query().all()
        return jsonify([_car_to_api_dict(c) for c in cars])
        
    try:
        start_time = _parse_naive_datetime(start_time_str)
        end_time = _parse_naive_datetime(end_time_str)
        
        all_active_cars = _active_cars_query().all()
        
        # Find booked car ids in the time range (exclude returned cars and null car_ids)
        exclude_booking_id = request.args.get('exclude_booking_id', type=int)
        overlap_q = db.session.query(CarBooking.car_id).filter(
            CarBooking.car_id.isnot(None),
            CarBooking.status != 'rejected',
            CarBooking.status != 'cancelled',
            CarBooking.start_time < end_time,
            CarBooking.end_time > start_time,
            CarBooking.actual_end_time.is_(None),
        )
        if exclude_booking_id:
            overlap_q = overlap_q.filter(CarBooking.id != exclude_booking_id)
        booked_car_ids = [r[0] for r in overlap_q.all()]
        
        available_cars = [c for c in all_active_cars if c.id not in booked_car_ids]
        return jsonify([_car_to_api_dict(c) for c in available_cars])
    except Exception:
        return jsonify({'error': 'ไม่สามารถโหลดรายการรถได้'}), 400

def _is_active_trip(booking, now):
    """คำขอจองที่ยังไม่จบ (มุมมองผู้จอง) — ไม่รวมที่ถูกยกเลิก/ปฏิเสธ."""
    if booking.status in ('cancelled', 'rejected'):
        return False
    return booking.end_time >= now and booking.status in ('pending', 'approved', 'maintenance')


def _is_past_trip(booking, now):
    return not _is_active_trip(booking, now)


@car_bp.route('/my_bookings')
@login_required
def my_bookings():
    """รายการจองรถของผู้ใช้ที่ล็อกอินเท่านั้น — ไม่ใช่หน้าอนุมัติแอดมิน."""
    from sqlalchemy.orm import joinedload

    now = datetime.now()
    sort_order = request.args.get('sort', 'desc')
    filter_key = request.args.get('filter', 'all')
    if filter_key not in ('all', 'waiting', 'ready', 'closed'):
        filter_key = 'all'

    base_query = CarBooking.query.options(
        joinedload(CarBooking.car),
        joinedload(CarBooking.approver),
    ).filter(CarBooking.user_id == current_user.id)

    all_user_bookings = base_query.order_by(CarBooking.start_time.desc()).all()

    def _matches_filter(b):
        if filter_key == 'all':
            return True
        if filter_key == 'waiting':
            return b.status == 'pending' and b.end_time >= now
        if filter_key == 'ready':
            return b.status == 'approved' and b.end_time >= now
        if filter_key == 'closed':
            return _is_past_trip(b, now)
        return True

    filtered = [b for b in all_user_bookings if _matches_filter(b)]

    upcoming_bookings = []
    past_bookings = []
    for b in filtered:
        if _is_active_trip(b, now):
            upcoming_bookings.append(b)
        else:
            past_bookings.append(b)

    reverse = sort_order != 'asc'
    upcoming_bookings.sort(key=lambda x: x.start_time, reverse=reverse)
    past_bookings.sort(key=lambda x: x.start_time, reverse=reverse)

    stat_total = len(all_user_bookings)
    stat_waiting = sum(1 for b in all_user_bookings if b.status == 'pending' and b.end_time >= now)
    stat_ready = sum(1 for b in all_user_bookings if b.status == 'approved' and b.end_time >= now)
    stat_active = sum(1 for b in all_user_bookings if _is_active_trip(b, now))
    stat_history = sum(1 for b in all_user_bookings if _is_past_trip(b, now))

    next_trip = None
    for b in sorted(
        [x for x in all_user_bookings if x.status in ('pending', 'approved') and x.end_time >= now],
        key=lambda x: x.start_time,
    ):
        next_trip = b
        break

    history_page = request.args.get('history_page', 1, type=int)
    history_per_page = min(max(request.args.get('history_per_page', 12, type=int) or 12, 5), 50)
    past_total = len(past_bookings)
    history_total_pages = max((past_total + history_per_page - 1) // history_per_page, 1)
    history_page = min(max(history_page or 1, 1), history_total_pages)
    past_offset = (history_page - 1) * history_per_page
    past_bookings_page = past_bookings[past_offset:past_offset + history_per_page]

    active_view = request.args.get('view', 'upcoming')
    if active_view not in ('upcoming', 'history'):
        active_view = 'upcoming'
    if active_view == 'upcoming' and not upcoming_bookings and past_bookings:
        active_view = 'history'

    history_pagination = {
        'page': history_page,
        'per_page': history_per_page,
        'total': past_total,
        'total_pages': history_total_pages,
        'has_prev': history_page > 1,
        'has_next': history_page < history_total_pages,
        'prev_page': history_page - 1,
        'next_page': history_page + 1,
    }

    edit_booking_id = request.args.get('edit', type=int)

    return render_template(
        'car_my_bookings.html',
        upcoming_bookings=upcoming_bookings,
        past_bookings=past_bookings_page,
        past_total=past_total,
        current_filter=filter_key,
        current_sort=sort_order,
        active_view=active_view,
        stat_total=stat_total,
        stat_waiting=stat_waiting,
        stat_ready=stat_ready,
        stat_active=stat_active,
        stat_history=stat_history,
        next_trip=next_trip,
        history_pagination=history_pagination,
        now=now,
        booker_name=_user_display_name(current_user),
        edit_booking_id=edit_booking_id,
        default_booker_phone=_default_booker_phone(current_user.id),
    )

@car_bp.route('/booking/<int:booking_id>/receipt')
@login_required
def booking_receipt(booking_id):
    """View receipt for an approved booking."""
    booking = CarBooking.query.get_or_404(booking_id)
    
    # Check access (must be owner or car admin)
    if booking.user_id != current_user.id and not current_user.has_car_access:
        flash('คุณไม่มีสิทธิ์เข้าถึงใบเสร็จการจองนี้', 'danger')
        return redirect(url_for('car_bp.my_bookings'))
        
    owner = booking.user_id == current_user.id or current_user.has_car_access
    if booking.status == 'approved':
        pass
    elif booking.status == 'pending' and owner:
        pass
    else:
        flash('ใบคำขอนี้ดูได้เฉพาะรายการที่รออนุมัติหรืออนุมัติแล้ว', 'warning')
        return redirect(url_for('car_bp.my_bookings'))
        
    # Auto-generate booking_id if missing (for legacy bookings)
    if not booking.booking_id:
        from app.utils import generate_booking_id
        booking.booking_id = generate_booking_id()
        db.session.commit()
        
    return render_template('car_receipt.html', booking=booking)

@car_bp.route('/api/booking/<int:booking_id>/edit', methods=['POST'])
@login_required
def edit_booking(booking_id):
    booking = CarBooking.query.get_or_404(booking_id)
    
    # Check if the user owns this booking
    if booking.user_id != current_user.id:
        return jsonify({'success': False, 'message': 'คุณไม่มีสิทธิ์แก้ไขการจองนี้'})
        
    # Check if it can be edited
    if booking.status != 'pending':
        return jsonify({'success': False, 'message': 'สามารถแก้ไขได้เฉพาะรายการที่รออนุมัติเท่านั้น'})
        
    data = request.json or {}
    title = (data.get('title') or '').strip()[:150]
    purpose = (data.get('purpose') or '').strip()
    start_time_str = data.get('start_time')
    end_time_str = data.get('end_time')
    booker_phone = (data.get('booker_phone') or '').strip()
    need_driver = _truthy(data.get('need_driver'))
    driver_name = (data.get('driver_name') or '').strip() or None
    driver_phone = (data.get('driver_phone') or '').strip() or None
    car_id = data.get('car_id')
    custom_car_detail_raw = (data.get('custom_car_detail') or '').strip() or None
    tvop_choice_raw = (data.get('tvop_driver_choice') or '').strip()
    google_maps_raw = (data.get('google_maps_link') or '').strip()
    confirm_overlap = _truthy(data.get('confirm_overlap'))

    if not all([title, purpose, start_time_str, end_time_str, booker_phone]):
        return jsonify({'success': False, 'message': 'กรุณากรอกข้อมูลให้ครบถ้วน'})

    if not _valid_phone(booker_phone):
        return jsonify({'success': False, 'message': 'รูปแบบเบอร์โทรศัพท์ไม่ถูกต้อง'})

    try:
        new_start = _parse_naive_datetime(start_time_str)
        new_end = _parse_naive_datetime(end_time_str)

        # ── Time range validation ──
        if new_start >= new_end:
            return jsonify({'success': False, 'message': 'เวลาสิ้นสุดต้องมากกว่าเวลาเริ่มต้น'})

        # ── Past-date guard (ทั้งเริ่มและสิ้นสุด) ──
        now = datetime.now()
        if new_start < now:
            return jsonify({'success': False, 'message': 'ไม่สามารถจองย้อนหลังได้'})
        if new_end < now:
            return jsonify({'success': False, 'message': 'เวลาสิ้นสุดต้องเป็นอนาคต'})

        # ── TVOP / Maps fields ──
        TVOP_CHOICES = {'hire_if_no_tvop', 'cancel_if_no_tvop', 'hire_with_driver'}
        external_hire_flag = False
        cancel_tvop_flag = False
        tvop_choice_db = None
        maps_link_db = None
        if need_driver:
            if not tvop_choice_raw:
                return jsonify({'success': False, 'message': 'กรุณาเลือกทางเลือก TVOP สำหรับการจองที่ต้องการคนขับ'})
            if tvop_choice_raw not in TVOP_CHOICES:
                return jsonify({'success': False, 'message': 'ทางเลือก TVOP ไม่ถูกต้อง'})
            tvop_choice_db = tvop_choice_raw
            cancel_tvop_flag = tvop_choice_raw == 'cancel_if_no_tvop'
            external_hire_flag = tvop_choice_raw in ('hire_if_no_tvop', 'hire_with_driver')
            maps_link_db, maps_err = _validate_tvop_google_maps(google_maps_raw)
            if maps_err:
                return jsonify({'success': False, 'message': maps_err})
        elif not driver_name:
            return jsonify({'success': False, 'message': 'กรุณาระบุชื่อผู้ขับขี่เมื่อเลือกขับเอง'})

        # ── Overlap check for the new car/time ──
        effective_car_id = None
        custom_car_detail_db = None
        if car_id == 'other':
            if not custom_car_detail_raw:
                return jsonify({'success': False, 'message': 'เมื่อเลือกรถนอกระบบ กรุณาระบุรายละเอียดรถ'})
            custom_car_detail_db = custom_car_detail_raw[:150]
        elif car_id not in (None, '', 'null'):
            effective_car_id = int(car_id)
            custom_car_detail_db = None
        else:
            effective_car_id = None
            custom_car_detail_db = None

        if effective_car_id:
            ok, car_err = _car_is_bookable(effective_car_id)
            if not ok:
                return jsonify({'success': False, 'message': car_err})
            overlap = _check_booking_overlap(effective_car_id, new_start, new_end, exclude_booking_id=booking.id)
            if overlap:
                if overlap.status == 'maintenance':
                    return jsonify({
                        'success': False,
                        'message': 'รถคันนี้อยู่ในช่วงซ่อมบำรุง กรุณาเลือกรถอื่นหรือช่วงเวลาอื่น',
                    })
                if not confirm_overlap:
                    overlap_car = Car.query.get(effective_car_id)
                    car_label = overlap_car.registration if overlap_car else 'รถคันนี้'
                    return jsonify({
                        'success': False,
                        'needs_confirmation': True,
                        'message': f'{car_label} มีการจองในช่วงเวลาดังกล่าวแล้ว คุณต้องการยืนยันการจองซ้อนหรือไม่?',
                    })

        booking.title = title
        booking.purpose = purpose
        booking.start_time = new_start
        booking.end_time = new_end
        booking.booker_phone = booker_phone
        booking.need_driver = need_driver
        booking.driver_name = driver_name
        booking.driver_phone = driver_phone
        booking.car_id = effective_car_id
        booking.custom_car_detail = custom_car_detail_db
        # H1: clear TVOP fields when not needing driver, otherwise update
        if need_driver:
            booking.external_hire_requested = bool(external_hire_flag)
            booking.cancel_if_no_tvop_driver = bool(cancel_tvop_flag)
            booking.tvop_driver_choice = tvop_choice_db
            booking.google_maps_link = maps_link_db
        else:
            booking.external_hire_requested = False
            booking.cancel_if_no_tvop_driver = False
            booking.tvop_driver_choice = None
            booking.google_maps_link = None

        booking.updated_at = datetime.now()
        db.session.commit()
        _save_user_booker_phone(current_user, booker_phone)

        return jsonify({'success': True, 'message': 'บันทึกการแก้ไขเรียบร้อยแล้ว'})
    except ValueError as e:
        return jsonify({'success': False, 'message': f'รูปแบบวันที่/เวลาไม่ถูกต้อง: {e}'})
    except Exception:
        db.session.rollback()
        current_app.logger.exception('edit_booking failed')
        return jsonify({'success': False, 'message': 'ไม่สามารถบันทึกการแก้ไขได้ กรุณาลองใหม่อีกครั้ง'}), 500


def _truthy(val):
    if val is True:
        return True
    if isinstance(val, str):
        return val.lower() in ('true', '1', 'yes', 'on')
    return False


def _parse_cal_datetime(val):
    """Parse ISO / datetime-local string (naive local)."""
    return _parse_naive_datetime(val)


@car_bp.route('/admin/api/booking/<int:booking_id>/calendar-update', methods=['POST'])
@login_required
def admin_booking_calendar_update(booking_id):
    """Admin-only: edit booking fields from calendar modal with overlap safeguards."""
    if not current_user.has_car_access:
        return jsonify({'success': False, 'message': 'คุณไม่มีสิทธิ์แก้ไขการจอง'}), 403

    booking = CarBooking.query.get_or_404(booking_id)
    data = request.get_json(silent=True) or {}

    raw_title = (data.get('title') or '').strip()
    purpose = (data.get('purpose') or '').strip()
    booker_phone = (data.get('booker_phone') or '').strip() or None
    start_time_str = data.get('start_time')
    end_time_str = data.get('end_time')
    need_driver = _truthy(data.get('need_driver'))
    driver_name = (data.get('driver_name') or '').strip() or None
    tvop_choice_raw = (data.get('tvop_driver_choice') or '').strip()
    google_maps_raw = (data.get('google_maps_link') or '').strip()
    status_new = (data.get('status') or booking.status or '').strip()
    car_raw = data.get('car_id')
    custom_car_detail_raw = (data.get('custom_car_detail') or '').strip() or None
    confirm_overlap = _truthy(data.get('confirm_overlap'))

    allowed_statuses = ('pending', 'approved', 'rejected', 'cancelled', 'maintenance')
    if status_new not in allowed_statuses:
        return jsonify({'success': False, 'message': 'สถานะที่ส่งไม่ถูกต้อง'})

    if not raw_title or not purpose:
        return jsonify({'success': False, 'message': 'กรุณาระบุหัวข้อและวัตถุประสงค์ให้ครบถ้วน'})
    if not start_time_str or not end_time_str:
        return jsonify({'success': False, 'message': 'กรุณาระบุช่วงเวลาที่ครบถ้วน'})
    if not booker_phone:
        return jsonify({'success': False, 'message': 'กรุณาระบุเบอร์โทรศัพท์ติดต่อ'})
    if not _valid_phone(booker_phone):
        return jsonify({'success': False, 'message': 'รูปแบบเบอร์โทรศัพท์ไม่ถูกต้อง'})

    try:
        new_start = _parse_cal_datetime(start_time_str)
        new_end = _parse_cal_datetime(end_time_str)
    except (ValueError, TypeError):
        return jsonify({'success': False, 'message': 'รูปแบบวันที่/เวลาไม่ถูกต้อง'})

    if new_start >= new_end:
        return jsonify({'success': False, 'message': 'เวลาสิ้นสุดต้องอยู่หลังเวลาเริ่มต้น'})

    new_car_id = None
    new_custom_detail = None
    effective_car_id_for_overlap = None

    try:
        if car_raw not in (None, '', 'null'):
            if str(car_raw) == 'other':
                if not custom_car_detail_raw:
                    return jsonify({'success': False, 'message': 'เมื่อเลือกรถนอกระบบ กรุณาระบุรายละเอียดรถ'})
                new_car_id = None
                new_custom_detail = custom_car_detail_raw[:150]
            else:
                new_car_id = int(car_raw)
                ok, car_err = _car_is_bookable(new_car_id)
                if not ok:
                    return jsonify({'success': False, 'message': car_err})
                new_custom_detail = None
                effective_car_id_for_overlap = new_car_id
        else:
            new_car_id = None
            new_custom_detail = (custom_car_detail_raw[:150] if custom_car_detail_raw else None)

        if effective_car_id_for_overlap is not None and not confirm_overlap:
            overlap_rows = CarBooking.query.filter(
                CarBooking.car_id == effective_car_id_for_overlap,
                CarBooking.id != booking.id,
                CarBooking.status.in_(['approved', 'pending', 'maintenance']),
                CarBooking.start_time < new_end,
                CarBooking.end_time > new_start,
                CarBooking.actual_end_time.is_(None),
            ).order_by(CarBooking.start_time).all()

            if overlap_rows:
                conflicts = []
                for ov in overlap_rows:
                    u = ov.user.name if ov.user else 'ไม่ระบุ'
                    st = ov.start_time.strftime('%d/%m/%Y %H:%M')
                    en = ov.end_time.strftime('%d/%m/%Y %H:%M')
                    conflicts.append({
                        'id': ov.id,
                        'user': u,
                        'time': f'{st} – {en}',
                        'status': ov.status,
                    })
                c = Car.query.get(effective_car_id_for_overlap)
                reg = c.registration if c else ''
                msg = (
                    f'รถ {reg or effective_car_id_for_overlap} มีการจองที่ทับซ้อนช่วงเวลานี้แล้ว '
                    f'({len(conflicts)} รายการ) ต้องการบันทึกแบบยอมให้มีการซ้อนกันใช่หรือไม่'
                )
                return jsonify({
                    'success': False,
                    'needs_overlap_confirm': True,
                    'message': msg,
                    'conflicts': conflicts,
                })

        TVOP_CHOICES = {'hire_if_no_tvop', 'cancel_if_no_tvop', 'hire_with_driver'}
        external_hire_flag = False
        cancel_tvop_flag = False
        tvop_choice_db = None
        maps_link_db = None
        if need_driver:
            if tvop_choice_raw:
                if tvop_choice_raw not in TVOP_CHOICES:
                    return jsonify({'success': False, 'message': 'ทางเลือก TVOP ไม่ถูกต้อง'})
                tvop_choice_db = tvop_choice_raw
                cancel_tvop_flag = tvop_choice_raw == 'cancel_if_no_tvop'
                external_hire_flag = tvop_choice_raw in ('hire_if_no_tvop', 'hire_with_driver')
                maps_link_db, maps_err = _validate_tvop_google_maps(google_maps_raw)
                if maps_err:
                    return jsonify({'success': False, 'message': maps_err})

        effective_driver_name = (driver_name or booking.driver_name) if need_driver else driver_name
        if status_new == 'cancelled':
            cancel_err = _booking_cancel_block_reason(booking)
            if cancel_err:
                return jsonify({'success': False, 'message': cancel_err}), 400

        booking.title = raw_title[:150]
        booking.purpose = purpose
        booking.booker_phone = booker_phone
        booking.need_driver = need_driver
        if need_driver:
            booking.external_hire_requested = bool(external_hire_flag)
            booking.cancel_if_no_tvop_driver = bool(cancel_tvop_flag)
            booking.tvop_driver_choice = tvop_choice_db
            booking.google_maps_link = maps_link_db
            booking.driver_name = effective_driver_name
        else:
            booking.external_hire_requested = False
            booking.cancel_if_no_tvop_driver = False
            booking.tvop_driver_choice = None
            booking.google_maps_link = None
            booking.driver_name = driver_name or None
        booking.start_time = new_start
        booking.end_time = new_end
        booking.status = status_new
        booking.car_id = new_car_id
        booking.custom_car_detail = new_custom_detail
        booking.updated_at = datetime.now()

        if status_new == 'approved':
            approve_err = _validate_booking_for_approval(
                booking,
                allow_car_overlap=confirm_overlap,
            )
            if approve_err:
                db.session.rollback()
                return jsonify({'success': False, 'message': approve_err}), 400

        db.session.commit()

        log_action(
            'booking.calendar_admin_edit',
            'CarBooking',
            booking.id,
            {
                'by': current_user.name,
                'car_id': booking.car_id,
                'status': status_new,
            }
        )
        return jsonify({'success': True, 'message': 'บันทึกการแก้ไขเรียบร้อยแล้ว'})
    except Exception:
        db.session.rollback()
        current_app.logger.exception('admin_booking_calendar_update failed')
        return jsonify({'success': False, 'message': 'ไม่สามารถบันทึกการแก้ไขได้ กรุณาลองใหม่อีกครั้ง'}), 500


# --- Admin Routes ---

THAI_MONTHS_SHORT = ['', 'ม.ค.', 'ก.พ.', 'มี.ค.', 'เม.ย.', 'พ.ค.', 'มิ.ย.',
                     'ก.ค.', 'ส.ค.', 'ก.ย.', 'ต.ค.', 'พ.ย.', 'ธ.ค.']
THAI_WEEKDAYS = ['จ.', 'อ.', 'พ.', 'พฤ.', 'ศ.', 'ส.', 'อา.']
STATUS_LABELS = {
    'pending': 'รอตรวจสอบ',
    'approved': 'อนุมัติ',
    'rejected': 'ปฏิเสธ',
    'cancelled': 'ยกเลิก',
    'maintenance': 'ซ่อมบำรุง',
}
STATUS_COLORS = {
    'pending': '#94a3b8',
    'approved': '#10b981',
    'rejected': '#ef4444',
    'cancelled': '#cbd5e1',
    'maintenance': '#f59e0b',
}


def _dashboard_period_bounds(period, now):
    from dateutil.relativedelta import relativedelta
    period = (period or '6m').lower()
    if period == '30d':
        return now - timedelta(days=30), now, period
    if period == '90d':
        return now - timedelta(days=90), now, period
    if period == 'ytd':
        start = now.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
        return start, now, period
    if period == 'all':
        return None, None, period
    start = now - relativedelta(months=6)
    return start, now, '6m'


def _dashboard_apply_filters(q, filters, now):
    from dateutil.relativedelta import relativedelta
    start, end, _ = _dashboard_period_bounds(filters.get('period'), now)
    month = filters.get('month')
    if month:
        try:
            y, m = map(int, str(month).split('-'))
            start = datetime(y, m, 1)
            end = start + relativedelta(months=1) - timedelta(microseconds=1)
        except (TypeError, ValueError):
            month = None
    if start:
        q = q.filter(CarBooking.start_time >= start)
    if end:
        q = q.filter(CarBooking.start_time <= end)
    status = filters.get('status')
    if status:
        q = q.filter(CarBooking.status == status)
    car_id = filters.get('car_id')
    if car_id:
        try:
            q = q.filter(CarBooking.car_id == int(car_id))
        except (TypeError, ValueError):
            pass
    user_id = filters.get('user_id')
    if user_id:
        try:
            q = q.filter(CarBooking.user_id == int(user_id))
        except (TypeError, ValueError):
            pass
    department = filters.get('department')
    if department is not None and department != '':
        if department == '__none__':
            q = q.filter(CarBooking.user_id.in_(
                db.session.query(User.id).filter(db.or_(User.department.is_(None), User.department == ''))
            ))
        else:
            q = q.filter(CarBooking.user_id.in_(
                db.session.query(User.id).filter(User.department == department)
            ))
    weekday = filters.get('weekday')
    if weekday is not None and weekday != '':
        try:
            target_wd = int(weekday)
            ids = [b.id for b in q.with_entities(CarBooking.id, CarBooking.start_time).all()
                   if b.start_time and b.start_time.weekday() == target_wd]
            q = q.filter(CarBooking.id.in_(ids) if ids else CarBooking.id == -1)
        except (TypeError, ValueError):
            pass
    return q


def _thai_month_label(dt):
    return f"{THAI_MONTHS_SHORT[dt.month]} {dt.year + 543}"


def _dashboard_apply_detail_search(q, search):
    raw = (search or '').strip()
    if not raw:
        return q
    term = f'%{raw}%'
    user_ids = db.session.query(User.id).filter(
        db.or_(User.name.ilike(term), User.department.ilike(term))
    )
    car_ids = db.session.query(Car.id).filter(Car.registration.ilike(term))
    status_keys = [
        k for k, v in STATUS_LABELS.items()
        if raw.lower() in v.lower() or v.lower() in raw.lower()
    ]
    conditions = [
        CarBooking.booking_id.ilike(term),
        CarBooking.title.ilike(term),
        CarBooking.custom_car_detail.ilike(term),
        CarBooking.user_id.in_(user_ids),
        CarBooking.car_id.in_(car_ids),
    ]
    if status_keys:
        conditions.append(CarBooking.status.in_(status_keys))
    return q.filter(db.or_(*conditions))


def _serialize_booking_row(b):
    car_label = b.car.registration if b.car else (b.custom_car_detail or '—')
    duration_hrs = round((b.end_time - b.start_time).total_seconds() / 3600, 1) if b.end_time and b.start_time else 0
    return {
        'id': b.id,
        'booking_id': b.booking_id or f'CB-{b.id:06d}',
        'title': b.title,
        'user_name': b.user.name if b.user else '—',
        'department': (b.user.department if b.user and b.user.department else 'ไม่ระบุ'),
        'car': car_label,
        'car_id': b.car_id,
        'user_id': b.user_id,
        'status': b.status,
        'status_label': STATUS_LABELS.get(b.status, b.status),
        'start_time': b.start_time.strftime('%d/%m/%Y %H:%M') if b.start_time else '',
        'end_time': b.end_time.strftime('%H:%M') if b.end_time else '',
        'duration_hrs': duration_hrs,
        'need_driver': bool(b.need_driver),
        'driver_name': b.driver_name or '',
    }


def build_dashboard_analytics(filters=None):
    from dateutil.relativedelta import relativedelta
    import calendar as cal_module

    filters = dict(filters or {})
    now = datetime.now()
    period = filters.get('period') or '6m'
    period_start, period_end, period_key = _dashboard_period_bounds(period, now)

    base_q = _dashboard_apply_filters(CarBooking.query, filters, now)

    # ── KPI status counts ──
    status_rows = base_q.with_entities(CarBooking.status, func.count(CarBooking.id)).group_by(CarBooking.status).all()
    stats = {'pending': 0, 'approved': 0, 'rejected': 0, 'cancelled': 0, 'maintenance': 0}
    for status, count in status_rows:
        if status in stats:
            stats[status] = count
    total = sum(stats.values())
    decided = stats['approved'] + stats['rejected']
    approval_rate = round((stats['approved'] / decided * 100), 1) if decided else 0

    avg_rows = base_q.filter(CarBooking.status == 'approved').with_entities(
        CarBooking.start_time, CarBooking.end_time
    ).all()
    if avg_rows:
        avg_duration_hrs = round(
            sum((row.end_time - row.start_time).total_seconds() for row in avg_rows if row.end_time and row.start_time)
            / len(avg_rows) / 3600,
            1,
        )
    else:
        avg_duration_hrs = 0

    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    today_end = now.replace(hour=23, minute=59, second=59, microsecond=999999)
    today_trips = CarBooking.query.filter(
        CarBooking.status.in_(['approved', 'maintenance']),
        CarBooking.start_time <= today_end,
        CarBooking.end_time >= today_start,
    ).count()
    cars_in_use = CarBooking.query.filter(
        CarBooking.status.in_(['approved', 'maintenance']),
        CarBooking.start_time <= now,
        CarBooking.end_time >= now,
        CarBooking.actual_end_time.is_(None),
    ).count()
    active_cars = Car.query.filter((Car.is_active == True) | (Car.is_active.is_(None))).all()
    total_cars = len(active_cars)

    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    month_end = month_start + relativedelta(months=1)
    total_hours_in_month = (month_end - month_start).total_seconds() / 3600
    fleet_booked_hours = 0
    for car in active_cars:
        booked = CarBooking.query.filter(
            CarBooking.car_id == car.id,
            CarBooking.status.in_(['approved', 'maintenance']),
            CarBooking.start_time < month_end,
            CarBooking.end_time > month_start,
        ).all()
        for b in booked:
            effective_start = max(b.start_time, month_start)
            effective_end = min(b.end_time, month_end)
            fleet_booked_hours += (effective_end - effective_start).total_seconds() / 3600
    fleet_capacity = total_hours_in_month * max(total_cars, 1)
    fleet_util_pct = round((fleet_booked_hours / fleet_capacity) * 100, 1) if fleet_capacity else 0

    driver_q = base_q.filter(CarBooking.status == 'approved')
    with_driver = driver_q.filter(CarBooking.need_driver == True).count()
    self_drive = driver_q.filter(CarBooking.need_driver == False).count()
    external_hire = driver_q.filter(CarBooking.external_hire_requested == True).count()

    # ── Monthly trend (within period, not extra month filter) ──
    trend_filters = dict(filters)
    trend_filters.pop('month', None)
    trend_q = _dashboard_apply_filters(CarBooking.query, trend_filters, now)
    trend_months = []
    if period_key == 'all':
        first_booking = trend_q.order_by(CarBooking.start_time.asc()).first()
        if first_booking:
            cursor = first_booking.start_time.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        else:
            cursor = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        while cursor <= now:
            trend_months.append(cursor)
            cursor = cursor + relativedelta(months=1)
        trend_months = trend_months[-12:]
    else:
        months_back = {'30d': 2, '90d': 4, '6m': 6, 'ytd': max(now.month, 1)}.get(period_key, 6)
        if period_key == 'ytd':
            for m in range(1, now.month + 1):
                trend_months.append(now.replace(month=m, day=1, hour=0, minute=0, second=0, microsecond=0))
        else:
            for i in range(months_back - 1, -1, -1):
                trend_months.append((now - relativedelta(months=i)).replace(day=1, hour=0, minute=0, second=0, microsecond=0))

    trend_labels, trend_keys = [], []
    series = {k: [] for k in ('approved', 'pending', 'rejected', 'cancelled', 'maintenance')}
    for m_start in trend_months:
        m_end = m_start + relativedelta(months=1)
        trend_labels.append(_thai_month_label(m_start))
        trend_keys.append(m_start.strftime('%Y-%m'))
        month_counts = trend_q.filter(
            CarBooking.start_time >= m_start,
            CarBooking.start_time < m_end,
        ).with_entities(CarBooking.status, func.count(CarBooking.id)).group_by(CarBooking.status).all()
        bucket = {s: 0 for s in series}
        for s, c in month_counts:
            if s in bucket:
                bucket[s] = c
        for k in series:
            series[k].append(bucket[k])

    # ── By department ──
    dept_rows = base_q.join(User, CarBooking.user_id == User.id).with_entities(
        User.department, func.count(CarBooking.id)
    ).group_by(User.department).order_by(func.count(CarBooking.id).desc()).limit(12).all()
    by_department = [{
        'key': d[0] if d[0] else '__none__',
        'label': d[0] if d[0] else 'ไม่ระบุ',
        'value': d[1],
    } for d in dept_rows]

    # ── By car utilization (current month, global) ──
    by_car = []
    for car in active_cars:
        booked = CarBooking.query.filter(
            CarBooking.car_id == car.id,
            CarBooking.status.in_(['approved', 'maintenance']),
            CarBooking.start_time < month_end,
            CarBooking.end_time > month_start,
        ).all()
        hours = 0
        for b in booked:
            effective_start = max(b.start_time, month_start)
            effective_end = min(b.end_time, month_end)
            hours += (effective_end - effective_start).total_seconds() / 3600
        util_pct = round((hours / total_hours_in_month) * 100, 1) if total_hours_in_month else 0
        trip_count = base_q.filter(CarBooking.car_id == car.id, CarBooking.status == 'approved').count()
        by_car.append({
            'id': car.id,
            'label': car.registration,
            'brand': car.brand or '',
            'value': trip_count,
            'util_pct': util_pct,
            'hours': round(hours, 1),
        })
    by_car.sort(key=lambda x: x['util_pct'], reverse=True)

    # ── By status (for donut) ──
    by_status = [{
        'status': s,
        'label': STATUS_LABELS[s],
        'value': stats[s],
        'color': STATUS_COLORS[s],
    } for s in ('approved', 'pending', 'rejected', 'cancelled', 'maintenance') if stats[s] > 0]

    # ── By weekday ──
    weekday_map = {str(i): 0 for i in range(7)}
    for row in base_q.with_entities(CarBooking.start_time).all():
        if row.start_time:
            weekday_map[str(row.start_time.weekday())] += 1
    by_weekday = [{'key': str(i), 'label': THAI_WEEKDAYS[i], 'value': weekday_map[str(i)]} for i in range(7)]

    # ── Top requesters ──
    req_rows = base_q.filter(CarBooking.status == 'approved').with_entities(
        CarBooking.user_id, func.count(CarBooking.id).label('cnt')
    ).group_by(CarBooking.user_id).order_by(func.count(CarBooking.id).desc()).limit(8).all()
    top_requesters = []
    for uid, cnt in req_rows:
        u = User.query.get(uid)
        if u:
            top_requesters.append({
                'user_id': u.id,
                'name': u.name,
                'department': u.department or 'ไม่ระบุ',
                'value': cnt,
            })

    # ── Detail rows (drill-through) ──
    detail_page = max(int(filters.get('detail_page') or 1), 1)
    detail_per_page = min(max(int(filters.get('detail_per_page') or 15), 5), 50)
    detail_search = (filters.get('detail_search') or '').strip()
    detail_q = _dashboard_apply_detail_search(base_q, detail_search)
    detail_total = detail_q.count()
    detail_total_pages = max((detail_total + detail_per_page - 1) // detail_per_page, 1)
    if detail_page > detail_total_pages:
        detail_page = detail_total_pages
    detail_rows = (
        detail_q.order_by(CarBooking.start_time.desc())
        .offset((detail_page - 1) * detail_per_page)
        .limit(detail_per_page)
        .all()
    )
    details = [_serialize_booking_row(b) for b in detail_rows]
    details_pagination = {
        'page': detail_page,
        'per_page': detail_per_page,
        'total': detail_total,
        'total_pages': detail_total_pages,
        'has_prev': detail_page > 1,
        'has_next': detail_page < detail_total_pages,
        'prev_page': max(detail_page - 1, 1),
        'next_page': min(detail_page + 1, detail_total_pages),
    }

    # ── Breadcrumb trail ──
    breadcrumb = [{'label': 'ทั้งหมด', 'filters': {}}]
    if filters.get('month'):
        try:
            y, m = map(int, str(filters['month']).split('-'))
            breadcrumb.append({'label': _thai_month_label(datetime(y, m, 1)), 'filters': {'month': filters['month']}})
        except (TypeError, ValueError):
            pass
    if filters.get('department'):
        lbl = 'ไม่ระบุ' if filters['department'] == '__none__' else filters['department']
        bc = dict(filters)
        bc.pop('department', None)
        breadcrumb.append({'label': f'แผนก {lbl}', 'filters': bc})
    if filters.get('status'):
        bc = dict(filters)
        bc.pop('status', None)
        breadcrumb.append({'label': STATUS_LABELS.get(filters['status'], filters['status']), 'filters': bc})
    if filters.get('car_id'):
        car = Car.query.get(int(filters['car_id']))
        bc = dict(filters)
        bc.pop('car_id', None)
        breadcrumb.append({'label': car.registration if car else f'รถ #{filters["car_id"]}', 'filters': bc})
    if filters.get('user_id'):
        u = User.query.get(int(filters['user_id']))
        bc = dict(filters)
        bc.pop('user_id', None)
        breadcrumb.append({'label': u.name if u else f'ผู้ใช้ #{filters["user_id"]}', 'filters': bc})
    if filters.get('weekday') is not None and filters.get('weekday') != '':
        try:
            wd = int(filters['weekday'])
            bc = dict(filters)
            bc.pop('weekday', None)
            breadcrumb.append({'label': f'วัน{THAI_WEEKDAYS[wd]}', 'filters': bc})
        except (TypeError, ValueError):
            pass

    active_filters = {k: v for k, v in filters.items() if v not in (None, '', [])}

    return {
        'success': True,
        'generated_at': now.strftime('%d/%m/%Y %H:%M'),
        'filters': active_filters,
        'period': period_key,
        'kpis': {
            'total': total,
            **stats,
            'approval_rate': approval_rate,
            'avg_duration_hrs': avg_duration_hrs,
            'today_trips': today_trips,
            'cars_in_use': cars_in_use,
            'total_cars': total_cars,
            'fleet_util_pct': fleet_util_pct,
            'with_driver': with_driver,
            'self_drive': self_drive,
            'external_hire': external_hire,
        },
        'trend': {'labels': trend_labels, 'keys': trend_keys, 'series': series},
        'by_department': by_department,
        'by_car': by_car[:10],
        'by_status': by_status,
        'by_weekday': by_weekday,
        'top_requesters': top_requesters,
        'details': details,
        'details_pagination': details_pagination,
        'breadcrumb': breadcrumb,
    }


def _dashboard_filters_from_request():
    return {
        'period': request.args.get('period', '6m'),
        'status': request.args.get('status') or None,
        'department': request.args.get('department') if request.args.get('department') is not None else None,
        'car_id': request.args.get('car_id') or None,
        'user_id': request.args.get('user_id') or None,
        'month': request.args.get('month') or None,
        'weekday': request.args.get('weekday') if request.args.get('weekday') is not None else None,
        'detail_page': request.args.get('detail_page', 1, type=int),
        'detail_per_page': request.args.get('detail_per_page', 15, type=int),
        'detail_search': request.args.get('detail_search') or None,
    }


def admin_required(f):
    from functools import wraps
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.has_car_access:
            flash('คุณไม่มีสิทธิ์เข้าถึงหน้านี้', 'danger')
            return redirect(url_for('main.entry_point'))
        return f(*args, **kwargs)
    return decorated_function


@car_bp.route('/admin/api/dashboard-analytics')
@login_required
@admin_required
def api_dashboard_analytics():
    try:
        data = build_dashboard_analytics(_dashboard_filters_from_request())
        return jsonify(data)
    except Exception as e:
        current_app.logger.exception('dashboard analytics failed')
        return jsonify({'success': False, 'message': str(e)}), 500


@car_bp.route('/admin/dashboard')
@login_required
@admin_required
def dashboard():
    initial = build_dashboard_analytics({'period': '6m'})
    return render_template(
        'admin_car_dashboard.html',
        analytics_api_url=url_for('car_bp.api_dashboard_analytics'),
        initial_analytics=initial,
    )

ALLOWED_IMAGE_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}
ALLOWED_IMAGE_MIME_PREFIX = 'image/'
MAX_CAR_IMAGE_BYTES = 2 * 1024 * 1024
IMAGE_MAGIC_BYTES = {
    'png': (b'\x89PNG\r\n\x1a\n',),
    'jpg': (b'\xff\xd8\xff',),
    'jpeg': (b'\xff\xd8\xff',),
    'gif': (b'GIF87a', b'GIF89a'),
    'webp': (b'RIFF',),
}

def _save_car_image(image_file):
    """Save uploaded car image and return relative path (from static folder)."""
    filename_raw = secure_filename(image_file.filename or '')
    ext = filename_raw.rsplit('.', 1)[-1].lower() if '.' in filename_raw else ''
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValueError('รองรับเฉพาะไฟล์ PNG, JPG, GIF หรือ WEBP')
    content_type = (image_file.mimetype or '').lower()
    if content_type and not content_type.startswith(ALLOWED_IMAGE_MIME_PREFIX):
        raise ValueError('ไฟล์ที่อัปโหลดไม่ใช่รูปภาพ')
    pos = image_file.stream.tell()
    header = image_file.stream.read(16)
    image_file.stream.seek(0, os.SEEK_END)
    size = image_file.stream.tell()
    image_file.stream.seek(pos)
    if size > MAX_CAR_IMAGE_BYTES:
        raise ValueError('ขนาดรูปรถต้องไม่เกิน 2MB')
    signatures = IMAGE_MAGIC_BYTES.get(ext, ())
    if signatures and not any(header.startswith(sig) for sig in signatures):
        raise ValueError('ชนิดไฟล์รูปภาพไม่ตรงกับนามสกุล')
    if ext == 'webp' and (len(header) < 12 or header[8:12] != b'WEBP'):
        raise ValueError('ไฟล์ WEBP ไม่ถูกต้อง')
    filename = f"{uuid.uuid4().hex}.{ext}"
    upload_dir = os.path.join(current_app.static_folder, 'uploads', 'cars')
    os.makedirs(upload_dir, exist_ok=True)
    filepath = os.path.join(upload_dir, filename)
    image_file.save(filepath)
    return f"uploads/cars/{filename}"

@car_bp.route('/admin/cars', methods=['GET', 'POST'])
@login_required
@admin_required
def manage_cars():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'add':
            registration = request.form.get('registration')
            brand = request.form.get('brand')
            capacity = request.form.get('capacity', type=int)
            details = request.form.get('details')
            registration = (registration or '').strip()
            if not registration:
                flash('กรุณาระบุทะเบียนรถ', 'danger')
                return redirect(url_for('car_bp.manage_cars'))
            
            if Car.query.filter_by(registration=registration).first():
                flash('ทะเบียนรถนี้มีในระบบแล้ว', 'danger')
            else:
                image_path = None
                image_file = request.files.get('car_image')
                if image_file and image_file.filename:
                    try:
                        image_path = _save_car_image(image_file)
                    except ValueError as ve:
                        flash(str(ve), 'danger')
                        return redirect(url_for('car_bp.manage_cars'))
                
                new_car = Car(registration=registration, brand=brand, capacity=capacity, details=details, is_active=True, image_path=image_path)
                db.session.add(new_car)
                db.session.commit()
                log_action('car.create', target_type='Car', details={'registration': registration})
                flash('เพิ่มรถสำเร็จ', 'success')
                
        elif action == 'edit':
            car_id = request.form.get('car_id')
            car = Car.query.get(car_id)
            if car:
                registration = (request.form.get('registration') or '').strip()
                if not registration:
                    flash('กรุณาระบุทะเบียนรถ', 'danger')
                    return redirect(url_for('car_bp.manage_cars'))
                duplicate = Car.query.filter(Car.registration == registration, Car.id != car.id).first()
                if duplicate:
                    flash('ทะเบียนรถนี้มีในระบบแล้ว', 'danger')
                    return redirect(url_for('car_bp.manage_cars'))

                car.registration = registration
                car.brand = request.form.get('brand')
                car.capacity = request.form.get('capacity', type=int)
                car.details = request.form.get('details')
                car.is_active = request.form.get('is_active') == 'true'
                
                # Handle image upload
                image_file = request.files.get('car_image')
                if image_file and image_file.filename:
                    # Delete old image if exists
                    try:
                        new_image_path = _save_car_image(image_file)
                    except ValueError as ve:
                        flash(str(ve), 'danger')
                        return redirect(url_for('car_bp.manage_cars'))
                    if car.image_path:
                        old_path = os.path.join(current_app.static_folder, car.image_path)
                        if os.path.exists(old_path):
                            os.remove(old_path)
                    car.image_path = new_image_path
                
                # Handle image removal
                if request.form.get('remove_image') == 'true' and car.image_path:
                    old_path = os.path.join(current_app.static_folder, car.image_path)
                    if os.path.exists(old_path):
                        os.remove(old_path)
                    car.image_path = None
                
                db.session.commit()
                log_action('car.edit', target_type='Car', target_id=car.id, details={'registration': car.registration})
                flash('อัปเดตข้อมูลรถสำเร็จ', 'success')
                
        elif action == 'delete':
            car_id = request.form.get('car_id')
            car = Car.query.get(car_id)
            if car:
                # ⚠️ Soft-delete: ไม่ลบรถจริง เพราะมีประวัติการจองผูกอยู่ ถ้าลบจะทำลายระบบ (FK ผูก)
                # ถ้าไม่มีการจองอ้างถึงรถเลย จึงจะลบจริงได้
                related_count = CarBooking.query.filter(CarBooking.car_id == car.id).count()
                if related_count == 0:
                    if car.image_path:
                        old_path = os.path.join(current_app.static_folder, car.image_path)
                        if os.path.exists(old_path):
                            os.remove(old_path)
                    db.session.delete(car)
                    db.session.commit()
                    log_action('car.delete', target_type='Car', target_id=car_id, details={'registration': car.registration})
                    flash('ลบรถสำเร็จ', 'success')
                else:
                    car.is_active = False
                    db.session.commit()
                    log_action('car.deactivate', target_type='Car', target_id=car.id,
                               details={'registration': car.registration, 'related_bookings': related_count})
                    flash(f'รถคันนี้มีประวัติการจอง {related_count} รายการ ไม่สามารถลบได้ — ปิดการใช้งาน (ซ่อนจากปฏิทิน) แทนแล้ว', 'warning')
                
        elif action == 'maintenance':
            car_id = request.form.get('car_id')
            start_time_str = request.form.get('start_time')
            end_time_str = request.form.get('end_time')
            reason = request.form.get('reason')
            maintenance_type = request.form.get('maintenance_type', 'scheduled')
            
            # Map maintenance type to Thai label
            maint_labels = {
                'scheduled': 'ซ่อมบำรุงตามกำหนด',
                'repair': 'ซ่อมแซมเร่งด่วน',
                'inspection': 'ตรวจสภาพ / ต่อ พ.ร.บ.',
                'tire': 'เปลี่ยนยาง / ระบบเบรก',
                'body': 'ซ่อมตัวถัง / ทำสี',
                'other': 'อื่นๆ'
            }
            maint_label = maint_labels.get(maintenance_type, 'ซ่อมบำรุง')
            
            if not all([car_id, start_time_str, end_time_str, reason]):
                flash('กรุณากรอกข้อมูลให้ครบถ้วน', 'danger')
            else:
                try:
                    start_time = _parse_naive_datetime(start_time_str)
                    end_time = _parse_naive_datetime(end_time_str)

                    # H3: validate time range
                    if start_time >= end_time:
                        flash('เวลาสิ้นสุดต้องมากกว่าเวลาเริ่มต้น', 'danger')
                        return redirect(url_for('car_bp.manage_cars'))

                    # H3: ตรวจ overlap กับการจองอื่น — ป้องกัน maintenance ทับ booking
                    overlap = _check_booking_overlap(int(car_id), start_time, end_time)
                    if overlap:
                        u = overlap.user.name if overlap.user else 'ไม่ระบุ'
                        st = overlap.start_time.strftime('%d/%m/%Y %H:%M')
                        en = overlap.end_time.strftime('%d/%m/%Y %H:%M')
                        flash(
                            f'ไม่สามารถบันทึกซ่อมบำรุง — รถคันนี้มีการจองทับช่วงเวลาดังกล่าว '
                            f'(ผู้จอง: {u}, เวลา: {st} – {en}, สถานะ: {overlap.status}). '
                            f'กรุณาเลือกช่วงเวลาอื่น หรือยกเลิก/เลื่อนการจองดังกล่าวก่อน',
                            'danger'
                        )
                        return redirect(url_for('car_bp.manage_cars'))

                    from app.utils import generate_booking_id
                    new_booking = CarBooking(
                        user_id=current_user.id,
                        booking_id=generate_booking_id(),
                        car_id=int(car_id),
                        title=f'🔧 {maint_label}',
                        purpose=reason.strip(),
                        start_time=start_time,
                        end_time=end_time,
                        status='maintenance'
                    )
                    db.session.add(new_booking)
                    db.session.commit()
                    log_action('car.maintenance', target_type='Car', target_id=car_id, 
                              details={'reason': reason, 'type': maintenance_type, 'label': maint_label})
                    flash(f'บันทึกข้อมูล{maint_label}สำเร็จ — รถจะแสดงเป็น "ไม่พร้อมใช้งาน" บนปฏิทิน', 'success')
                except ValueError as ve:
                    flash(f'รูปแบบวันที่/เวลาไม่ถูกต้อง: {ve}', 'danger')
                except Exception as e:
                    db.session.rollback()
                    flash(f'เกิดข้อผิดพลาด: {str(e)}', 'danger')

        elif action == 'maintenance_return_early':
            car_id = request.form.get('car_id', type=int)
            booking_id = request.form.get('booking_id', type=int)
            return_time_str = (request.form.get('return_time') or '').strip()

            booking = CarBooking.query.get(booking_id) if booking_id else None
            if not booking or booking.car_id != car_id or booking.status != 'maintenance':
                flash('ไม่พบข้อมูลการซ่อมบำรุงที่กำลังดำเนินอยู่', 'danger')
            elif booking.actual_end_time:
                flash('รถคันนี้กลับจากซ่อมบำรุงแล้ว', 'warning')
            else:
                try:
                    return_time = _parse_naive_datetime(return_time_str) if return_time_str else datetime.now()
                    if return_time < booking.start_time:
                        flash('เวลากลับต้องไม่ก่อนเวลาเริ่มซ่อม', 'danger')
                        return redirect(url_for('car_bp.manage_cars'))
                    if return_time > booking.end_time:
                        flash('เวลากลับต้องไม่เกินเวลาสิ้นสุดการซ่อมที่กำหนดไว้', 'danger')
                        return redirect(url_for('car_bp.manage_cars'))

                    booking.actual_end_time = return_time
                    db.session.commit()
                    car = Car.query.get(car_id)
                    reg = car.registration if car else str(car_id)
                    log_action(
                        'car.maintenance_return_early',
                        target_type='CarBooking',
                        target_id=booking.id,
                        details={
                            'car_id': car_id,
                            'registration': reg,
                            'planned_end': booking.end_time.isoformat(),
                            'actual_return': return_time.isoformat(),
                        },
                    )
                    if return_time < booking.end_time:
                        flash(
                            f'บันทึกกลับจากซ่อมบำรุงก่อนกำหนดแล้ว ({reg}) — รถพร้อมใช้งานตั้งแต่ '
                            f'{return_time.strftime("%d/%m/%Y %H:%M")} และปฏิทินจะปรับช่วงซ่อมให้สั้นลง',
                            'success',
                        )
                    else:
                        flash(f'บันทึกกลับจากซ่อมบำรุงตามกำหนดแล้ว ({reg})', 'success')
                except ValueError as ve:
                    flash(f'รูปแบบวันที่/เวลาไม่ถูกต้อง: {ve}', 'danger')
                except Exception as e:
                    db.session.rollback()
                    flash(f'เกิดข้อผิดพลาด: {str(e)}', 'danger')
                    
        return redirect(url_for('car_bp.manage_cars'))
        
    cars = Car.query.all()
    maintenance_by_car = _active_maintenance_by_car()
    return render_template('admin_cars.html', cars=cars, maintenance_by_car=maintenance_by_car)


@car_bp.route('/admin/drivers', methods=['GET', 'POST'])
@login_required
@admin_required
def manage_drivers():
    from app.models import CompanyDriver
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'add':
            name = request.form.get('name', '').strip()
            phone = request.form.get('phone', '').strip()
            if name:
                driver = CompanyDriver(name=name, phone=phone, is_active=True)
                db.session.add(driver)
                db.session.commit()
                log_action('driver.create', target_type='CompanyDriver', details={'name': name})
                flash('เพิ่มคนขับสำเร็จ', 'success')
            else:
                flash('กรุณาระบุชื่อคนขับ', 'danger')
        elif action == 'edit':
            driver_id = request.form.get('driver_id')
            driver = CompanyDriver.query.get(driver_id)
            if driver:
                driver.name = request.form.get('name', '').strip()
                driver.phone = request.form.get('phone', '').strip()
                driver.is_active = request.form.get('is_active') == 'true'
                db.session.commit()
                log_action('driver.edit', target_type='CompanyDriver', target_id=driver.id, details={'name': driver.name})
                flash('แก้ไขข้อมูลคนขับสำเร็จ', 'success')
        elif action == 'delete':
            driver_id = request.form.get('driver_id')
            driver = CompanyDriver.query.get(driver_id)
            if driver:
                db.session.delete(driver)
                db.session.commit()
                log_action('driver.delete', target_type='CompanyDriver', target_id=int(driver_id))
                flash('ลบคนขับสำเร็จ', 'success')
        return redirect(url_for('car_bp.manage_drivers'))

    drivers = CompanyDriver.query.order_by(CompanyDriver.name).all()
    return render_template('admin_car_drivers.html', drivers=drivers)


@car_bp.route('/api/drivers')
@login_required
def api_drivers():
    from app.models import CompanyDriver
    drivers = CompanyDriver.query.filter_by(is_active=True).order_by(CompanyDriver.name).all()
    return jsonify([{'id': d.id, 'name': d.name, 'phone': d.phone or ''} for d in drivers])

@car_bp.route('/admin/approvals', methods=['GET', 'POST'])
@login_required
@admin_required
def manage_approvals():
    if request.method == 'POST':
        booking_id = request.form.get('booking_id')
        action = request.form.get('action')
        reason = request.form.get('reason')
        
        booking = CarBooking.query.get(booking_id)
        if booking:
            try:
                car_info = f"ทะเบียน {booking.car.registration}" if booking.car else "ที่ท่านส่งคำขอ"
                
                if action == 'approve':
                    approve_err = _validate_booking_for_approval(booking)
                    if approve_err:
                        db.session.rollback()
                        flash(approve_err, 'warning')
                        return redirect(url_for('car_bp.manage_approvals'))

                    booking.status = 'approved'
                    booking.approver_id = current_user.id
                    db.session.commit()
                    
                    # สร้างข้อความแจ้งเตือนพร้อมข้อมูลคนขับ (ถ้ามี)
                    notif_msg = f"คำขอจองรถ {car_info} สำหรับวันที่ {booking.start_time.strftime('%d/%m/%Y')} ได้รับการอนุมัติแล้ว"
                    if booking.need_driver and booking.driver_name:
                        driver_detail = f"คนขับ: {booking.driver_name}"
                        if booking.driver_phone:
                            driver_detail += f" โทร: {booking.driver_phone}"
                        notif_msg += f" — {driver_detail}"
                    
                    create_notification(
                        user_id=booking.user_id,
                        title="คำขอจองรถได้รับการอนุมัติ",
                        message=notif_msg,
                        link=url_for('car_bp.my_bookings'),
                        notif_type='success'
                    )
                    
                    flash('อนุมัติการจองแล้ว', 'success')
                elif action == 'reject':
                    booking.status = 'rejected'
                    booking.approver_id = current_user.id
                    if reason:
                        booking.reason = reason
                    db.session.commit()
                    
                    reason_text = f" เนื่องจาก: {reason}" if reason else ""
                    create_notification(
                        user_id=booking.user_id,
                        title="คำขอจองรถถูกปฏิเสธ",
                        message=f"คำขอจองรถ {car_info} สำหรับวันที่ {booking.start_time.strftime('%d/%m/%Y')} ถูกปฏิเสธ{reason_text}",
                        link=url_for('car_bp.my_bookings'),
                        notif_type='error'
                    )
                    
                    flash('ปฏิเสธการจองแล้ว', 'success')
                elif action == 'assign_car':
                    car_id = request.form.get('car_id')
                    custom_car_detail = request.form.get('custom_car_detail', '').strip()
                    custom_car_plate = request.form.get('custom_car_plate', '').strip()
                    if custom_car_plate:
                        custom_car_detail = f"{custom_car_detail} {custom_car_plate}".strip()
                    
                    if car_id == 'other':
                        car_id = None
                    
                    if not car_id and not custom_car_detail:
                        flash('กรุณาเลือกรถ หรือระบุรายละเอียดรถ', 'danger')
                    else:
                        if car_id:
                            ok, car_err = _car_is_bookable(car_id)
                            if not ok:
                                flash(car_err, 'danger')
                                return redirect(url_for('car_bp.manage_approvals'))
                            overlap = _check_booking_overlap(
                                int(car_id), booking.start_time, booking.end_time, exclude_booking_id=booking.id
                            )
                            if overlap:
                                flash('รถคันนี้มีการจองทับช่วงเวลานี้แล้ว — เลือกรถอื่นหรือช่วงเวลาอื่น', 'danger')
                                return redirect(url_for('car_bp.manage_approvals'))
                            booking.car_id = int(car_id)
                            booking.custom_car_detail = None
                        else:
                            booking.car_id = None
                            booking.custom_car_detail = custom_car_detail
                        db.session.commit()
                        
                        car_info = ""
                        if booking.car_id:
                            car_obj = Car.query.get(booking.car_id)
                            car_info = f"ทะเบียน {car_obj.registration}" if car_obj else "รถ"
                        else:
                            car_info = booking.custom_car_detail
                        
                        # สร้างข้อความแจ้งเตือนให้ผู้ใช้งานทราบว่าแอดมินจัดรถให้แล้ว
                        create_notification(
                            user_id=booking.user_id,
                            title="แอดมินจัดรถให้แล้ว",
                            message=f"คำขอจองรถของคุณในวันที่ {booking.start_time.strftime('%d/%m/%Y')} แอดมินได้จัดเตรียมรถ {car_info} ไว้ให้เรียบร้อยแล้ว (อยู่ระหว่างรอสรุปผลอนุมัติ)",
                            link=url_for('car_bp.my_bookings'),
                            notif_type='info'
                        )
                        
                        flash(f'จัดรถ {car_info} ให้สำเร็จ', 'success')
                elif action == 'cancel':
                    cancel_err = _booking_cancel_block_reason(booking)
                    if cancel_err:
                        flash(cancel_err, 'warning')
                        return redirect(url_for('car_bp.manage_approvals'))

                    booking.status = 'cancelled'
                    booking.approver_id = current_user.id
                    if reason:
                        booking.reason = reason
                    db.session.commit()
                    
                    reason_text = f" เนื่องจาก: {reason}" if reason else ""
                    create_notification(
                        user_id=booking.user_id,
                        title="คำขอจองรถถูกยกเลิก",
                        message=f"คำขอจองรถ {car_info} สำหรับวันที่ {booking.start_time.strftime('%d/%m/%Y')} ถูกยกเลิกโดยแอดมิน{reason_text}",
                        link=url_for('car_bp.my_bookings'),
                        notif_type='warning'
                    )
                    
                    flash('ยกเลิกการจองแล้ว', 'success')
                elif action == 'edit':
                    car_id = request.form.get('car_id')
                    title = request.form.get('title')
                    purpose = request.form.get('purpose')
                    start_time_str = request.form.get('start_time')
                    end_time_str = request.form.get('end_time')
                    
                    # New fields for edit
                    booker_phone = request.form.get('booker_phone')
                    need_driver = request.form.get('need_driver') == 'true'
                    driver_name = request.form.get('driver_name')
                    driver_phone = request.form.get('driver_phone')
                    custom_car_detail = request.form.get('custom_car_detail', '').strip()
                    custom_car_plate = request.form.get('custom_car_plate', '').strip()
                    if custom_car_plate:
                        custom_car_detail = f"{custom_car_detail} {custom_car_plate}".strip()
                    
                    if car_id == 'other':
                        car_id = None
                    
                    # H2: ใช้ _parse_naive_datetime — รองรับ HH:MM (ไม่มีวินาที)
                    new_start = _parse_naive_datetime(start_time_str) if start_time_str else booking.start_time
                    new_end = _parse_naive_datetime(end_time_str) if end_time_str else booking.end_time
                    
                    if new_start >= new_end:
                        flash('เวลาสิ้นสุดต้องมากกว่าเวลาเริ่มต้น', 'danger')
                        return redirect(url_for('car_bp.manage_approvals'))
                    if booker_phone and not _valid_phone(booker_phone):
                        flash('รูปแบบเบอร์โทรศัพท์ไม่ถูกต้อง', 'danger')
                        return redirect(url_for('car_bp.manage_approvals'))

                    effective_car_id = int(car_id) if car_id else None
                    if effective_car_id:
                        ok, car_err = _car_is_bookable(effective_car_id)
                        if not ok:
                            flash(car_err, 'danger')
                            return redirect(url_for('car_bp.manage_approvals'))
                        overlap = _check_booking_overlap(
                            effective_car_id, new_start, new_end, exclude_booking_id=booking.id
                        )
                        if overlap:
                            flash('รถคันนี้มีการจองทับช่วงเวลานี้แล้ว — ตรวจสอบปฏิทินก่อนอนุมัติ', 'danger')
                            return redirect(url_for('car_bp.manage_approvals'))
                    
                    booking.start_time = new_start
                    booking.end_time = new_end
                    
                    if car_id:
                        booking.car_id = int(car_id)
                        booking.custom_car_detail = None
                    elif car_id == '' or car_id is None:
                        booking.car_id = None
                        booking.custom_car_detail = custom_car_detail if custom_car_detail else None
                        
                    if title:
                        booking.title = title
                    if purpose:
                        booking.purpose = purpose
                    if booker_phone:
                        booking.booker_phone = booker_phone
                    
                    booking.need_driver = need_driver
                    if driver_name is not None:
                        booking.driver_name = driver_name
                    if driver_phone is not None:
                        booking.driver_phone = driver_phone
                    
                    was_pending = booking.status == 'pending'
                    booking.approver_id = current_user.id
                    
                    edit_reason_text = reason if reason else 'ไม่ระบุเหตุผล'
                    reason_prefix = 'อนุมัติแล้ว' if was_pending else 'แก้ไขข้อมูล'
                    booking.reason = f"{reason_prefix} (แก้ไขโดย {current_user.name}): {edit_reason_text}"

                    if was_pending or booking.status == 'approved':
                        approve_err = _validate_booking_for_approval(
                            booking,
                            allow_past_start=not was_pending,
                        )
                        if approve_err:
                            db.session.rollback()
                            flash(approve_err, 'warning')
                            return redirect(url_for('car_bp.manage_approvals'))

                    if was_pending:
                        booking.status = 'approved'
                    
                    db.session.commit()
                    
                    # Audit log
                    log_action('booking.admin_edit', 'CarBooking', booking.id, {
                        'edited_by': current_user.name,
                        'edit_reason': edit_reason_text
                    })
                    
                    # Notify user
                    car_info_edit = f"ทะเบียน {booking.car.registration}" if booking.car else "ที่ท่านส่งคำขอ"
                    if was_pending:
                        notif_title = "คำขอจองรถอนุมัติแล้ว (มีการแก้ไข)"
                        notif_message = f"คำขอจองรถ {car_info_edit} ได้รับการอนุมัติพร้อมแก้ไขโดย {current_user.name} เหตุผล: {edit_reason_text}"
                        notif_type = 'success'
                    else:
                        notif_title = "ข้อมูลการจองรถมีการแก้ไข"
                        notif_message = f"ข้อมูลคำขอจองรถ {car_info_edit} ถูกแก้ไขโดย {current_user.name} เหตุผล: {edit_reason_text}"
                        notif_type = 'info'
                    create_notification(
                        user_id=booking.user_id,
                        title=notif_title,
                        message=notif_message,
                        link=url_for('car_bp.my_bookings'),
                        notif_type=notif_type
                    )
                    
                    flash('อนุมัติและบันทึกการแก้ไขแล้ว' if was_pending else 'บันทึกการแก้ไขแล้ว', 'success')
                elif action == 'assign_driver':
                    driver_name = request.form.get('driver_name', '').strip()
                    driver_phone = request.form.get('driver_phone', '').strip()
                    
                    if not driver_name:
                        flash('กรุณาระบุชื่อคนขับ', 'danger')
                        return redirect(url_for('car_bp.manage_approvals'))
                    driver_overlap = _check_driver_overlap(
                        driver_name, booking.start_time, booking.end_time, exclude_booking_id=booking.id
                    )
                    if driver_overlap:
                        flash('คนขับคนนี้มีงานทับช่วงเวลานี้แล้ว — กรุณาเลือกคนขับหรือช่วงเวลาอื่น', 'danger')
                        return redirect(url_for('car_bp.manage_approvals'))
                    
                    booking.driver_name = driver_name
                    booking.driver_phone = driver_phone
                    booking.need_driver = True
                    db.session.commit()
                    
                    # Audit log (ไม่แจ้งเตือน user — จะแจ้งตอนอนุมัติแทน)
                    log_action('booking.assign_driver', 'CarBooking', booking.id, {
                        'driver_name': driver_name,
                        'driver_phone': driver_phone,
                        'assigned_by': current_user.name
                    })
                    
                    flash('บันทึกข้อมูลคนขับเรียบร้อยแล้ว ท่านสามารถกดอนุมัติได้เลย', 'success')
            except Exception:
                db.session.rollback()
                current_app.logger.exception('manage_approvals action failed')
                flash('เกิดข้อผิดพลาดในการทำรายการ กรุณาลองใหม่อีกครั้ง', 'danger')
                
        return redirect(url_for('car_bp.manage_approvals'))
        
    pending_bookings = CarBooking.query.filter_by(status='pending').order_by(CarBooking.start_time).all()

    active_tab = request.args.get('tab', 'history' if request.args.get('history_page') else 'pending')
    if active_tab not in ('pending', 'history'):
        active_tab = 'pending'

    history_page = request.args.get('history_page', 1, type=int)
    history_per_page = request.args.get('history_per_page', 25, type=int)
    history_per_page = min(max(history_per_page or 25, 10), 100)

    recent_query = CarBooking.query.filter(CarBooking.status != 'pending').order_by(CarBooking.updated_at.desc())
    recent_total = recent_query.count()
    history_total_pages = max((recent_total + history_per_page - 1) // history_per_page, 1)
    history_page = min(max(history_page or 1, 1), history_total_pages)
    recent_bookings = recent_query.offset((history_page - 1) * history_per_page).limit(history_per_page).all()
    history_pagination = {
        'page': history_page,
        'per_page': history_per_page,
        'total': recent_total,
        'total_pages': history_total_pages,
        'has_prev': history_page > 1,
        'has_next': history_page < history_total_pages,
        'prev_page': history_page - 1,
        'next_page': history_page + 1,
    }

    active_cars = Car.query.filter((Car.is_active == True) | (Car.is_active.is_(None))).all()
    from app.models import CompanyDriver
    company_drivers = CompanyDriver.query.filter_by(is_active=True).order_by(CompanyDriver.name).all()
    return render_template(
        'admin_car_bookings.html',
        pending_bookings=pending_bookings,
        recent_bookings=recent_bookings,
        active_cars=active_cars,
        company_drivers=company_drivers,
        history_pagination=history_pagination,
        active_tab=active_tab,
        now=datetime.now(),
        pending_count=len(pending_bookings),
        history_total=recent_total,
    )

@car_bp.route('/admin/api/check_conflicts', methods=['POST'])
@login_required
@admin_required
def check_conflicts():
    """Pre-flight conflict check API for admin actions.
    Returns warnings/conflicts for a given booking action so the admin
    can review them in a confirmation modal before proceeding.
    """
    data = request.get_json(silent=True) or {}
    action = data.get('action', '')
    booking_id = data.get('booking_id')
    car_id = data.get('car_id')
    start_time_str = data.get('start_time')
    end_time_str = data.get('end_time')
    driver_name = data.get('driver_name')

    warnings = []
    info = []
    blocking = []

    booking = CarBooking.query.get(booking_id) if booking_id else None
    if not booking and action not in ['general']:
        return jsonify({'success': False, 'message': 'ไม่พบข้อมูลการจอง'}), 404

    # Parse time range from either the booking or the provided override
    try:
        if start_time_str and end_time_str:
            start_time = _parse_naive_datetime(start_time_str)
            end_time = _parse_naive_datetime(end_time_str)
        elif booking:
            start_time = booking.start_time
            end_time = booking.end_time
        else:
            start_time = None
            end_time = None
    except (ValueError, TypeError):
        start_time = booking.start_time if booking else None
        end_time = booking.end_time if booking else None

    # Determine the car to check
    check_car_id = car_id if car_id and car_id not in ('', 'other') else (booking.car_id if booking else None)

    # --- 1. Car overlap check ---
    if check_car_id and start_time and end_time:
        try:
            check_car_id_int = int(check_car_id)
        except (ValueError, TypeError):
            check_car_id_int = None

        if check_car_id_int:
            overlaps = CarBooking.query.filter(
                CarBooking.car_id == check_car_id_int,
                CarBooking.id != (booking.id if booking else 0),
                CarBooking.status.in_(['approved', 'pending', 'maintenance']),
                CarBooking.start_time < end_time,
                CarBooking.end_time > start_time,
                CarBooking.actual_end_time.is_(None),
            ).all()

            if overlaps:
                car_obj = Car.query.get(check_car_id_int)
                car_label = car_obj.registration if car_obj else f'Car #{check_car_id_int}'
                for ov in overlaps:
                    ov_user = ov.user.name if ov.user else 'ไม่ระบุ'
                    ov_time = f"{ov.start_time.strftime('%d/%m/%Y %H:%M')} - {ov.end_time.strftime('%d/%m/%Y %H:%M')}"
                    status_labels = {'approved': 'อนุมัติแล้ว', 'pending': 'รออนุมัติ', 'maintenance': 'ซ่อมบำรุง'}
                    ov_status = status_labels.get(ov.status, ov.status)
                    conflict_payload = {
                        'type': 'car_overlap',
                        'icon': 'fas fa-car-crash',
                        'title': f'รถ {car_label} ถูกจองซ้อน!',
                        'detail': f'ผู้จอง: {ov_user} | เวลา: {ov_time} | สถานะ: {ov_status}',
                        'severity': 'danger'
                    }
                    if action in ('approve', 'edit', 'assign_car'):
                        blocking.append(conflict_payload)
                    else:
                        warnings.append(conflict_payload)

    # --- 2. Driver schedule conflict check ---
    if driver_name and start_time and end_time:
        driver_conflicts = CarBooking.query.filter(
            CarBooking.driver_name == driver_name,
            CarBooking.id != (booking.id if booking else 0),
            CarBooking.status.in_(['approved', 'pending']),
            CarBooking.start_time < end_time,
            CarBooking.end_time > start_time,
            CarBooking.actual_end_time.is_(None),
        ).all()

        if driver_conflicts:
            for dc in driver_conflicts:
                dc_time = f"{dc.start_time.strftime('%d/%m/%Y %H:%M')} - {dc.end_time.strftime('%d/%m/%Y %H:%M')}"
                dc_car = dc.car.registration if dc.car else (dc.custom_car_detail or 'ไม่ระบุ')
                blocking.append({
                    'type': 'driver_conflict',
                    'icon': 'fas fa-user-clock',
                    'title': f'คนขับ "{driver_name}" มีงานซ้อน!',
                    'detail': f'รถ: {dc_car} | เวลา: {dc_time}',
                    'severity': 'danger'
                })

    # --- 3. Action-specific checks ---
    if action == 'approve':
        if booking:
            # No car assigned
            if not booking.car_id and not booking.custom_car_detail:
                blocking.append({
                    'type': 'no_car',
                    'icon': 'fas fa-car-side',
                    'title': 'ยังไม่ได้จัดรถ',
                    'detail': 'กรุณาจัดรถให้ผู้จองก่อนอนุมัติ',
                    'severity': 'danger'
                })
            # No driver when required
            if booking.need_driver and not booking.driver_name:
                blocking.append({
                    'type': 'no_driver',
                    'icon': 'fas fa-user-slash',
                    'title': 'ยังไม่ได้จัดคนขับ',
                    'detail': 'การจองนี้ระบุว่าต้องการคนขับ กรุณากรอกข้อมูลคนขับก่อน',
                    'severity': 'danger'
                })
            # Past booking
            if booking.start_time < datetime.now():
                blocking.append({
                    'type': 'past_booking',
                    'icon': 'fas fa-history',
                    'title': 'การจองย้อนหลัง',
                    'detail': f'วันที่จองเริ่มตั้งแต่ {booking.start_time.strftime("%d/%m/%Y %H:%M")} ซึ่งผ่านมาแล้ว กรุณาแก้ไขช่วงเวลาก่อนอนุมัติ',
                    'severity': 'danger'
                })

    elif action == 'assign_car':
        if not check_car_id and not data.get('custom_car_detail'):
            blocking.append({
                'type': 'no_car_selected',
                'icon': 'fas fa-car-side',
                'title': 'กรุณาเลือกรถ',
                'detail': 'ต้องเลือกรถจากรายการ หรือระบุรถภายนอก',
                'severity': 'danger'
            })

    elif action == 'edit':
        # Check new time overlap with new car
        pass  # Overlap already checked above via car_id + times

    elif action == 'cancel':
        if booking and booking.status == 'approved':
            info.append({
                'type': 'cancel_approved',
                'icon': 'fas fa-exclamation-triangle',
                'title': 'ยกเลิกรายการที่อนุมัติแล้ว',
                'detail': 'การจองนี้ได้รับการอนุมัติแล้ว ผู้จองจะได้รับการแจ้งเตือน',
                'severity': 'warning'
            })

    # Build booking summary for display in modal
    summary = {}
    if booking:
        summary = {
            'booking_id': booking.booking_id or f'CB-{booking.id:06d}',
            'user_name': booking.user.name if booking.user else 'ไม่ระบุ',
            'department': booking.user.department if booking.user else '',
            'car': booking.car.registration if booking.car else (booking.custom_car_detail or 'ไม่ระบุ'),
            'title': booking.title,
            'start_time': booking.start_time.strftime('%d/%m/%Y %H:%M'),
            'end_time': booking.end_time.strftime('%d/%m/%Y %H:%M'),
            'status': booking.status,
            'need_driver': booking.need_driver,
            'driver_name': booking.driver_name or '',
            'driver_phone': booking.driver_phone or ''
        }

    return jsonify({
        'success': True,
        'has_blocking': len(blocking) > 0,
        'has_warnings': len(warnings) > 0,
        'blocking': blocking,
        'warnings': warnings,
        'info': info,
        'summary': summary
    })


@car_bp.route('/admin/driver_report')
@login_required
@admin_required
def driver_report():
    return render_template('admin_driver_report.html')


# ── Driver Calendar APIs ──

DRIVER_COLORS = [
    '#64748b', '#78716c', '#57534e', '#0369a1', '#b45309',
    '#92400e', '#4d7c0f', '#0f766e', '#6b7280', '#71717a',
    '#52796f', '#9a3412', '#334155', '#475569', '#0284c7',
]

def _driver_color(name):
    """Consistent color for a driver name via simple hash."""
    h = sum(ord(c) for c in (name or ''))
    return DRIVER_COLORS[h % len(DRIVER_COLORS)]


@car_bp.route('/admin/api/driver-events')
@login_required
@admin_required
def driver_events():
    """Return FullCalendar events for driver schedule."""
    start = request.args.get('start', '')
    end = request.args.get('end', '')
    driver_filter = request.args.get('driver', '')

    query = CarBooking.query.filter(
        CarBooking.status == 'approved',
        CarBooking.need_driver == True
    )
    if start and end:
        try:
            start_dt = _parse_naive_datetime(start)
            end_dt = _parse_naive_datetime(end)
        except (ValueError, TypeError):
            return jsonify({'success': False, 'message': 'รูปแบบวันที่ไม่ถูกต้อง'}), 400
        if start_dt >= end_dt:
            return jsonify({'success': False, 'message': 'ช่วงวันที่ไม่ถูกต้อง'}), 400
        query = query.filter(CarBooking.start_time < end_dt, CarBooking.end_time > start_dt)
    if driver_filter:
        query = query.filter(CarBooking.driver_name == driver_filter)

    bookings = query.order_by(CarBooking.start_time).all()
    events = []
    for b in bookings:
        driver = b.driver_name or 'ยังไม่มอบหมาย'
        car_display = ''
        if b.car:
            car_display = f"{b.car.registration}" + (f" ({b.car.brand})" if b.car.brand else '')
        elif b.custom_car_detail:
            car_display = b.custom_car_detail

        is_all_day = b.start_time.date() != b.end_time.date()
        end_iso = b.end_time.isoformat()
        if is_all_day:
            adjusted_end = b.end_time + timedelta(days=1)
            adjusted_end = adjusted_end.replace(hour=0, minute=0, second=0, microsecond=0)
            end_iso = adjusted_end.isoformat()

        events.append({
            'id': b.id,
            'title': f"{driver} — {b.title}",
            'start': b.start_time.isoformat(),
            'end': end_iso,
            'allDay': is_all_day,
            'color': _driver_color(driver),
            'extendedProps': {
                'booking_id': b.id,
                'driver_name': driver,
                'driver_phone': b.driver_phone or '',
                'car': car_display,
                'user_name': b.user.name if b.user else '',
                'department': b.user.department if b.user else '',
                'purpose': b.purpose or '',
                'booker_phone': b.booker_phone or '',
                'start_fmt': b.start_time.strftime('%H:%M'),
                'end_fmt': b.end_time.strftime('%H:%M'),
                'start_date_fmt': b.start_time.strftime('%d/%m/%Y'),
                'end_date_fmt': b.end_time.strftime('%d/%m/%Y'),
            }
        })
    return jsonify(events)


@car_bp.route('/admin/api/drivers-list')
@login_required
@admin_required
def drivers_list():
    """Return distinct driver names from approved bookings."""
    from sqlalchemy import distinct
    names = db.session.query(distinct(CarBooking.driver_name)).filter(
        CarBooking.status == 'approved',
        CarBooking.need_driver == True,
        CarBooking.driver_name.isnot(None),
        CarBooking.driver_name != ''
    ).all()
    drivers = []
    for (name,) in names:
        drivers.append({'name': name, 'color': _driver_color(name)})
    drivers.sort(key=lambda d: d['name'])
    return jsonify({'success': True, 'drivers': drivers})


# --- Security Routes ---
@car_bp.route('/security/tracking')
@login_required
def security_tracking():
    if not _security_access_required():
        flash('คุณไม่มีสิทธิ์เข้าถึงหน้านี้', 'danger')
        return redirect(url_for('main.entry_point'))

    now = datetime.now()
    bookings = _security_sort_bookings(_security_today_query(now).all())
    stats = _security_stats(bookings, now)

    return render_template(
        'car_security_tracking.html',
        bookings=bookings,
        stats=stats,
        now=now,
        trip_status=_security_trip_status,
        car_label=_security_car_label,
    )


@car_bp.route('/api/security/bookings')
@login_required
def api_security_bookings():
    if not _security_access_required():
        return jsonify({'success': False, 'message': 'คุณไม่มีสิทธิ์ดำเนินการนี้'}), 403

    now = datetime.now()
    bookings = _security_sort_bookings(_security_today_query(now).all())
    return jsonify({
        'success': True,
        'generated_at': now.strftime('%H:%M:%S'),
        'stats': _security_stats(bookings, now),
        'bookings': [_serialize_security_booking(b, now) for b in bookings],
    })


@car_bp.route('/api/security/update_time', methods=['POST'])
@login_required
def api_update_actual_time():
    if not _security_access_required():
        return jsonify({'success': False, 'message': 'คุณไม่มีสิทธิ์ดำเนินการนี้'}), 403

    booking_id = request.form.get('booking_id')
    time_type = request.form.get('type')  # 'start' or 'end'

    if not booking_id or time_type not in ('start', 'end'):
        return jsonify({'success': False, 'message': 'ข้อมูลไม่ครบถ้วน'}), 400

    try:
        booking_id = int(booking_id)
    except (TypeError, ValueError):
        return jsonify({'success': False, 'message': 'รหัสการจองไม่ถูกต้อง'}), 400

    booking = CarBooking.query.get(booking_id)
    if not booking:
        return jsonify({'success': False, 'message': 'ไม่พบข้อมูลการจอง'}), 404

    if booking.status not in ('approved', 'maintenance'):
        return jsonify({'success': False, 'message': 'รายการนี้ยังไม่พร้อมบันทึกเวลา — ต้องได้รับการอนุมัติก่อน'}), 400

    now = datetime.now()
    if not _security_booking_overlaps_today(booking, now):
        return jsonify({'success': False, 'message': 'รายการนี้ไม่อยู่ในช่วงวันนี้ — ไม่สามารถบันทึกได้'}), 400

    if time_type == 'start':
        if booking.actual_start_time:
            return jsonify({'success': False, 'message': 'บันทึกเวลารถออกไปแล้ว ไม่สามารถบันทึกซ้ำได้'}), 409
        booking.actual_start_time = now
    else:
        if not booking.actual_start_time:
            return jsonify({'success': False, 'message': 'ต้องบันทึกเวลารถออกก่อน'}), 400
        if booking.actual_end_time:
            return jsonify({'success': False, 'message': 'บันทึกเวลารถเข้าไปแล้ว ไม่สามารถบันทึกซ้ำได้'}), 409
        if now < booking.actual_start_time:
            return jsonify({'success': False, 'message': 'เวลารถเข้าต้องหลังเวลารถออก'}), 400
        booking.actual_end_time = now

    db.session.commit()

    log_action('booking.security_update_time', 'CarBooking', booking.id, {
        'type': time_type,
        'time': now.isoformat(),
        'by': current_user.name if current_user.is_authenticated else 'unknown',
    })

    payload = _serialize_security_booking(booking, now)
    return jsonify({
        'success': True,
        'message': 'บันทึกเวลาสำเร็จ',
        'actual_time': now.strftime('%H:%M'),
        'type': time_type,
        'booking': payload,
        'stats': _security_stats(_security_sort_bookings(_security_today_query(now).all()), now),
    })
