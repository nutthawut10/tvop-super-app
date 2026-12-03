"""ร่างคำสั่งในแชท — บันทึกจริงเมื่อผู้ใช้กดยืนยัน ด้วยกฎเดียวกับหน้าเว็บ"""

import json
import re
import secrets
from datetime import datetime, timedelta

from flask import url_for

from app import db
from app.models import AIActionDraft

OPEN_STATUSES = ('collecting', 'ready', 'info')
DRAFT_MINUTES = 45

_HOWTO = ('ยังไง', 'อย่างไร', 'วิธี', 'ขั้นตอน', 'ทำไง', 'ใช้ยังไง', 'คู่มือ', 'ทำอย่างไร', 'คืออะไร', 'ใช้อย่างไร')


def _now():
    return datetime.now()


def _howto(text):
    q = (text or '').lower()
    return any(w in q for w in _HOWTO)


def _loads(raw, fallback=None):
    try:
        data = json.loads(raw or '')
    except (TypeError, ValueError):
        return {} if fallback is None else fallback
    return data if isinstance(data, dict) else (fallback or {})


def _dump(data):
    return json.dumps(data or {}, ensure_ascii=False)


def _open_draft(conv_id, user_id):
    return (
        AIActionDraft.query.filter(
            AIActionDraft.conversation_id == conv_id,
            AIActionDraft.user_id == user_id,
            AIActionDraft.status.in_(OPEN_STATUSES),
        )
        .order_by(AIActionDraft.id.desc())
        .first()
    )


def _supersede(conv_id, user_id):
    rows = AIActionDraft.query.filter(
        AIActionDraft.conversation_id == conv_id,
        AIActionDraft.user_id == user_id,
        AIActionDraft.status.in_(OPEN_STATUSES),
    ).all()
    for row in rows:
        row.status = 'replaced'
        row.updated_at = _now()


def _fresh(draft):
    stamp = draft.updated_at or draft.created_at or _now()
    return _now() - stamp <= timedelta(minutes=DRAFT_MINUTES)


def classify_action(text):
    q = (text or '').strip().lower()
    if not q:
        return None
    if any(w in q for w in ('ทำข้อสอบให้', 'สอบแทน', 'ทำควิซให้', 'ทำแบบทดสอบให้', 'ช่วยสอบ')):
        return 'lms_block'
    if 'ยกเลิก' in q and 'รถ' in q:
        return 'car_cancel'
    if not _howto(q):
        if (('จองรถ' in q) or ('ขอรถ' in q) or ('ช่วยจอง' in q and 'รถ' in q)):
            return 'car_book'
        if any(w in q for w in ('สแกนน้ำมัน', 'เบิกน้ำมันพืช', 'ไปสแกนน้ำมัน')):
            return 'oil_scan'
        if any(w in q for w in ('สั่งน้ำมัน', 'ซื้อน้ำมัน', 'สั่งซื้อน้ำมัน')):
            return 'oil_order'
        if any(w in q for w in ('เบิกชุด', 'ขอเบิกชุด', 'เบิกยูนิฟอร์ม', 'ส่งคำขอชุด')):
            return 'uniform_submit'
        if any(w in q for w in ('ส่งไอเดีย', 'ช่วยส่งไคเซ็น', 'ช่วยส่ง kaizen', 'เปิดฟอร์ม kaizen', 'เปิดฟอร์มไคเซ็น')):
            return 'kaizen_prefill'
    return None


def _looks_like_fill(text):
    t = (text or '').strip()
    if not t or _howto(t):
        return False
    if any(w in t for w in ('โควตา', 'สถานะทั้งหมด', 'สรุปสถานะ', 'คอร์ส', 'น้ำขึ้น', 'skill')):
        return False
    if classify_action(t) and classify_action(t) != 'car_book':
        return False
    return bool(
        re.search(r'0\d[\d\-\s]{8,12}', t)
        or re.search(r'\d{1,2}\s*โมง|\d{1,2}:\d{2}|พรุ่งนี้|วันนี้|มะรืน|ขับเอง|คนขับ|ถึง|ไป', t)
        or len(t) <= 28
    )


def _apply_daypart(piece, hour):
    if hour >= 12:
        return hour
    if any(word in piece for word in ('ทุ่ม', 'บ่าย', 'เย็น')):
        return hour + 12
    return hour


def _clock_pair(text):
    m = re.search(
        r'(\d{1,2})(?:[:.](\d{2}))?(?:\s*โมง)?\s*(?:ถึง|-|–|to)\s*(\d{1,2})(?:[:.](\d{2}))?',
        text,
    )
    if not m:
        return None
    h1, m1, h2, m2 = int(m.group(1)), int(m.group(2) or 0), int(m.group(3)), int(m.group(4) or 0)
    span = text[m.start():m.end()]
    parts = re.split(r'\s*(?:ถึง|-|–|to)\s*', span, maxsplit=1)
    h1 = _apply_daypart(parts[0], h1)
    h2 = _apply_daypart(parts[1] if len(parts) > 1 else '', h2)
    if h1 > 23 or h2 > 23 or m1 > 59 or m2 > 59:
        return None
    return (h1, m1), (h2, m2)


def _day_base(text, now):
    if 'มะรืน' in text:
        return (now + timedelta(days=2)).date()
    if 'พรุ่งนี้' in text:
        return (now + timedelta(days=1)).date()
    if 'วันนี้' in text:
        return now.date()
    m = re.search(r'(\d{1,2})[/-](\d{1,2})', text)
    if m:
        day, month = int(m.group(1)), int(m.group(2))
        year = now.year
        try:
            found = datetime(year, month, day).date()
        except ValueError:
            return None
        if found < now.date():
            found = datetime(year + 1, month, day).date()
        return found
    return None


_PURPOSE_CUT = re.compile(
    r'(?:พรุ่งนี้|วันนี้|มะรืนนี้|มะรืน|ทั้งวัน|เต็มวัน|ช่วงเช้า|ช่วงบ่าย|ครึ่งวันเช้า|ครึ่งวันบ่าย|ตอนเช้า|ตอนบ่าย|\d{1,2}\s*โมง|\d{1,2}[:.]\d{2})'
)
_PURPOSE_FILLER = re.compile(
    r'(?:\s*(?:จองให้หน่อย|ของให้หน่อย|จองให้ที|ให้หน่อย|หน่อยนะ|หน่อย|ด้วยนะ|ด้วย|นะคะ|นะครับ|นะ))+$'
)


def _phrase_window(text, now):
    """ช่วงเวลาจากคำกว้าง เช่น ทั้งวัน หรือช่วงเช้า คืน (start, end, note) หรือ None"""
    day = _day_base(text, now)
    if not day:
        return None
    if 'ทั้งวัน' in text or 'เต็มวัน' in text:
        start_h, end_h, note = 8, 17, 'ทั้งวันอ่านเป็น 08:00–17:00'
    elif 'ช่วงเช้า' in text or 'ครึ่งวันเช้า' in text or 'ตอนเช้า' in text:
        start_h, end_h, note = 8, 12, 'ช่วงเช้าอ่านเป็น 08:00–12:00'
    elif 'ช่วงบ่าย' in text or 'ครึ่งวันบ่าย' in text or 'ตอนบ่าย' in text:
        start_h, end_h, note = 13, 17, 'ช่วงบ่ายอ่านเป็น 13:00–17:00'
    else:
        return None
    start = datetime(day.year, day.month, day.day, start_h, 0)
    end = datetime(day.year, day.month, day.day, end_h, 0)
    if start <= now:
        return None
    return start, end, note


def _purpose_phrase(text):
    match = re.search(r'(?:ไปที่|ไป)\s*([^\n]{2,120})', text or '')
    if not match:
        return None, False
    raw = match.group(1).strip()
    cut = _PURPOSE_CUT.split(raw, maxsplit=1)[0]
    cleaned = re.sub(r'\s+', ' ', cut).strip(' .,')
    purpose = _PURPOSE_FILLER.sub('', cleaned)
    purpose = re.sub(r'\s+', ' ', purpose).strip(' .,')
    if len(purpose) < 2:
        return None, False
    return purpose[:180], purpose != cleaned


def read_car_command(text, user):
    """อ่านคำสั่งจองรถทั้งประโยค คืนช่องที่เติมได้ และข้อที่เดาไว้ให้ผู้ใช้ยืนยัน"""
    now = _now()
    raw = text or ''
    slots = {}
    assumptions = []
    explicit_day = _day_base(raw, now)
    clocks = _clock_pair(raw)
    if clocks:
        day = explicit_day or now.date()
        start = datetime(day.year, day.month, day.day, clocks[0][0], clocks[0][1])
        end = datetime(day.year, day.month, day.day, clocks[1][0], clocks[1][1])
        if end <= start:
            end += timedelta(days=1)
        if end <= now and not explicit_day:
            day = (now + timedelta(days=1)).date()
            start = datetime(day.year, day.month, day.day, clocks[0][0], clocks[0][1])
            end = datetime(day.year, day.month, day.day, clocks[1][0], clocks[1][1])
            if end <= start:
                end += timedelta(days=1)
        if start > now:
            slots['start'] = start.strftime('%Y-%m-%d %H:%M')
            slots['end'] = end.strftime('%Y-%m-%d %H:%M')
    else:
        phrase = _phrase_window(raw, now)
        if phrase:
            start, end, note = phrase
            slots['start'] = start.strftime('%Y-%m-%d %H:%M')
            slots['end'] = end.strftime('%Y-%m-%d %H:%M')
            assumptions.append(note)
    phone = re.search(r'(0\d[\d\-\s]{8,12})', raw)
    if phone:
        digits = re.sub(r'\D', '', phone.group(1))
        if len(digits) == 10:
            slots['phone'] = digits
    elif getattr(user, 'car_booker_phone', None):
        saved = re.sub(r'\D', '', user.car_booker_phone or '')
        if len(saved) >= 9:
            slots['phone'] = user.car_booker_phone.strip()
    purpose, trimmed = _purpose_phrase(raw)
    if purpose:
        slots['purpose'] = purpose
        if trimmed:
            assumptions.append('จุดหมายอ่านจากประโยคเป็น «' + purpose + '»')
    if 'ขับเอง' in raw:
        slots['need_driver'] = False
        slots['driver_name'] = (getattr(user, 'thai_name', None) or user.name or '')[:100]
        slots['ask_driver'] = False
        slots['driver_ok'] = True
    elif 'คนขับ' in raw:
        slots['need_driver'] = True
        slots['ask_driver'] = False
        slots['driver_ok'] = True
    else:
        slots['ask_driver'] = True
        assumptions.append('ยังไม่บอกว่าขับเองหรือขอคนขับ')
    return slots, assumptions


def parse_car_slots(text, user):
    slots, _assumptions = read_car_command(text, user)
    return slots


def _fmt_range(start_s, end_s):
    try:
        start = datetime.strptime(start_s, '%Y-%m-%d %H:%M')
        end = datetime.strptime(end_s, '%Y-%m-%d %H:%M')
    except (TypeError, ValueError):
        return ''
    if end.date() != start.date():
        label = f"{start.strftime('%d/%m %H:%M')} – {end.strftime('%d/%m %H:%M')}"
    else:
        label = f"{start.strftime('%d/%m/%Y %H:%M')} – {end.strftime('%H:%M')}"
    hours = (end - start).total_seconds() / 3600
    if hours >= 1 and hours == int(hours):
        label += f" ({int(hours)} ชม.)"
    elif hours > 0:
        label += f" ({hours:.1f} ชม.)"
    return label


_SAMPLE_BY_BRAND = (
    ('revo', 'uploads/cars/toyota_revo.png'),
    ('commuter', 'uploads/cars/toyota_commuter.png'),
    ('altis', 'uploads/cars/toyota_altis.png'),
    ('cross', 'uploads/cars/toyota_cross.png'),
    ('mu-x', 'uploads/cars/isuzu_mux.png'),
    ('mux', 'uploads/cars/isuzu_mux.png'),
    ('mg4', 'uploads/cars/mg4_ev.png'),
    ('ev-mg', 'uploads/cars/mg4_ev.png'),
    ('majesty', 'uploads/cars/toyota_majesty.png'),
    ('byd', 'uploads/cars/byd_atto3.png'),
    ('atto', 'uploads/cars/byd_atto3.png'),
)


def _choice_image(car):
    from app.car_routes import _car_image_path_or_none, _static_file_exists
    path = _car_image_path_or_none(car)
    if not path:
        brand = (getattr(car, 'brand', None) or '').lower()
        for key, rel in _SAMPLE_BY_BRAND:
            if key in brand and _static_file_exists(rel):
                path = rel
                break
    if not path:
        return None
    return url_for('static', filename=path)


def _car_choices(start_s, end_s):
    from app.car_routes import _active_cars_query, _parse_naive_datetime
    from app.models import CarBooking
    cars = _active_cars_query().all()
    booked = set()
    if start_s and end_s:
        try:
            start = _parse_naive_datetime(start_s)
            end = _parse_naive_datetime(end_s)
        except (TypeError, ValueError):
            start = end = None
        if start and end:
            rows = db.session.query(CarBooking.car_id).filter(
                CarBooking.car_id.isnot(None),
                CarBooking.status.in_(['approved', 'pending', 'maintenance']),
                CarBooking.start_time < end,
                CarBooking.end_time > start,
                CarBooking.actual_end_time.is_(None),
            ).all()
            booked = {row[0] for row in rows}
    choices = [{'field': 'car_id', 'value': 'none', 'label': 'ให้แอดมินจัดรถ', 'hint': 'ไม่ระบุคัน'}]
    for car in cars:
        if car.id in booked:
            continue
        label = ' '.join(p for p in (car.registration, car.brand) if p)
        item = {'field': 'car_id', 'value': str(car.id), 'label': label or f'รถ #{car.id}', 'hint': 'ว่าง'}
        image = _choice_image(car)
        if image:
            item['image'] = image
        choices.append(item)
        if len(choices) >= 13:
            break
    return choices


_WHEN_SPECS = (
    ('today-am', 0, 8, 0, 12, 0, 'วันนี้ 08:00–12:00'),
    ('today-pm', 0, 13, 0, 17, 0, 'วันนี้ 13:00–17:00'),
    ('today-eve', 0, 17, 0, 20, 0, 'วันนี้ 17:00–20:00'),
    ('tmw-am', 1, 8, 0, 12, 0, 'พรุ่งนี้ 08:00–12:00'),
    ('tmw-mid', 1, 10, 0, 15, 0, 'พรุ่งนี้ 10:00–15:00'),
    ('tmw-pm', 1, 13, 0, 17, 0, 'พรุ่งนี้ 13:00–17:00'),
    ('tmw-day', 1, 8, 0, 17, 0, 'พรุ่งนี้ทั้งวัน'),
    ('dat-day', 2, 8, 0, 17, 0, 'มะรืนทั้งวัน'),
)


def _next_slot(now):
    base = now.replace(second=0, microsecond=0)
    minutes = ((base.minute // 30) + 1) * 30
    return base.replace(minute=0) + timedelta(minutes=minutes)


def _window_for(spec, now):
    day = (now + timedelta(days=spec[1])).date()
    start = datetime(day.year, day.month, day.day, spec[2], spec[3])
    end = datetime(day.year, day.month, day.day, spec[4], spec[5])
    if end <= now:
        return None
    label = spec[6]
    if start < now:
        start = _next_slot(now)
        if start >= end:
            return None
        label = f"วันนี้ถึง {end.strftime('%H:%M')}"
    return start, end, label


def _preset_choices(now):
    choices = []
    for spec in _WHEN_SPECS:
        window = _window_for(spec, now)
        if not window:
            continue
        start, end, label = window
        hours = (end - start).total_seconds() / 3600
        hint = f"{int(hours)} ชม." if hours == int(hours) else f"{hours:.1f} ชม."
        choices.append({'field': 'when', 'value': spec[0], 'label': label, 'hint': hint})
    return choices


def _remember_window(payload, start, end):
    payload.pop('time_error', None)
    payload.pop('car_id', None)
    payload.pop('car_label', None)
    payload.pop('await_overlap', None)
    payload.pop('confirm_overlap', None)
    payload['start'] = start.strftime('%Y-%m-%d %H:%M')
    payload['end'] = end.strftime('%Y-%m-%d %H:%M')
    return payload


def _apply_custom_time(payload, raw):
    parts = (raw or '').split('|')
    if len(parts) != 3 or not all(parts):
        payload['time_error'] = 'ระบุวันที่ เวลาเริ่ม และเวลาสิ้นสุด'
        return payload
    try:
        day = datetime.strptime(parts[0], '%Y-%m-%d').date()
        sh, sm = [int(part) for part in parts[1].split(':')[:2]]
        eh, em = [int(part) for part in parts[2].split(':')[:2]]
        start = datetime(day.year, day.month, day.day, sh, sm)
        end = datetime(day.year, day.month, day.day, eh, em)
    except (TypeError, ValueError):
        payload['time_error'] = 'วันเวลาไม่ถูกต้อง'
        return payload
    if end <= start:
        end += timedelta(days=1)
    if start < _now():
        payload['time_error'] = 'เวลานี้ผ่านไปแล้ว เลือกเวลาข้างหน้า'
        return payload
    if end - start > timedelta(hours=18):
        payload['time_error'] = 'ช่วงเวลาหนึ่งครั้งยาวเกิน 18 ชั่วโมง แบ่งเป็นรอบสั้นลง'
        return payload
    return _remember_window(payload, start, end)


def _apply_preset(payload, value, user):
    now = _now()
    if value == 'clear':
        payload.pop('time_error', None)
        payload.pop('start', None)
        payload.pop('end', None)
        payload.pop('car_id', None)
        payload.pop('car_label', None)
        payload.pop('await_overlap', None)
        payload.pop('confirm_overlap', None)
        return payload
    if (value or '').startswith('custom:'):
        return _apply_custom_time(payload, value.split(':', 1)[1])
    spec = next((row for row in _WHEN_SPECS if row[0] == value), None)
    window = _window_for(spec, now) if spec else None
    if not window:
        payload['time_error'] = 'ช่วงเวลานี้ใช้ไม่ได้แล้ว เลือกช่วงใหม่'
        return payload
    return _remember_window(payload, window[0], window[1])


def _car_rows(payload):
    rows = []
    if payload.get('start') and payload.get('end'):
        rows.append({'label': 'วันเวลา', 'value': _fmt_range(payload['start'], payload['end'])})
    if payload.get('purpose'):
        rows.append({'label': 'จุดหมายปลายทาง', 'value': payload['purpose']})
    if payload.get('phone'):
        rows.append({'label': 'เบอร์ติดต่อ', 'value': payload['phone']})
    if payload.get('car_label'):
        rows.append({'label': 'รถ', 'value': payload['car_label']})
    if payload.get('need_driver'):
        rows.append({'label': 'คนขับ', 'value': 'ต้องการพนักงานขับ TVOP'})
    elif payload.get('driver_name'):
        rows.append({'label': 'ผู้ขับ', 'value': payload['driver_name'] + ' (ขับเอง)'})
    if payload.get('await_overlap'):
        rows.append({'label': 'ทับช่วงเวลา', 'value': 'รถคันนี้มีจองซ้อน — กดยืนยันอีกครั้งถ้าต้องการจองต่อ'})
    return rows


def _missing_car(payload):
    missing = []
    if not payload.get('start') or not payload.get('end'):
        missing.append('วันและเวลา')
    if not payload.get('purpose'):
        missing.append('จุดหมายปลายทาง')
    if not payload.get('phone'):
        missing.append('เบอร์โทร')
    if not payload.get('car_id'):
        missing.append('รถ')
    return missing


def build_car_book(user, text, payload=None):
    payload = dict(payload or {})
    if text:
        slots, assumptions = read_car_command(text, user)
        for key, value in slots.items():
            if value or key == 'need_driver':
                payload[key] = value
        if assumptions:
            payload['needs_review'] = True
            payload['review_note'] = ' · '.join(assumptions)
            payload.pop('review_ok', None)
        elif _clock_pair(text):
            payload.pop('needs_review', None)
            payload.pop('review_note', None)
        if slots.get('ask_driver'):
            payload['ask_driver'] = True
            payload.pop('need_driver', None)
            payload.pop('driver_name', None)
            payload.pop('driver_ok', None)
        elif slots.get('driver_ok'):
            payload['ask_driver'] = False
            payload['driver_ok'] = True
    missing = _missing_car(payload)
    needs_review = bool(payload.get('needs_review') and not payload.get('review_ok'))
    ask_driver = bool(payload.get('ask_driver') and not payload.get('driver_ok'))
    time_error = payload.pop('time_error', None)
    choices = []
    time_picker = False
    time_defaults = {}
    if 'วันและเวลา' in missing:
        time_picker = True
        today = _now().strftime('%Y-%m-%d')
        time_defaults = {'min': today, 'date': today, 'start': '', 'end': ''}
        choices = _preset_choices(_now())
    elif payload.get('start'):
        choices = [{'field': 'when', 'value': 'clear', 'label': 'เปลี่ยนเวลา', 'hint': _fmt_range(payload.get('start'), payload.get('end'))}]
        if ask_driver:
            choices.append({'field': 'driver', 'value': 'self', 'label': 'ขับเอง', 'hint': 'ใช้ชื่อของคุณ'})
            choices.append({'field': 'driver', 'value': 'tvop', 'label': 'ขอคนขับ', 'hint': 'พนักงานขับ TVOP'})
        elif needs_review:
            choices.append({'field': 'review', 'value': 'ok', 'label': 'ใช้ตามนี้', 'hint': 'จุดหมายและเวลาตรงแล้ว'})
        elif 'รถ' in missing:
            choices += _car_choices(payload.get('start'), payload.get('end'))
    status = 'collecting' if (missing or needs_review or ask_driver) else 'ready'
    purpose_picker = 'จุดหมายปลายทาง' in missing
    phone_picker = 'เบอร์โทร' in missing
    lead = 'ข้อมูลครบแล้ว กดยืนยันส่งคำขอ ระบบจะส่งให้แอดมินตรวจ'
    if time_error:
        lead = time_error
    elif missing:
        steps = {
            'วันและเวลา': 'เลือกวันและเวลา',
            'จุดหมายปลายทาง': 'กรอกจุดหมายปลายทาง',
            'เบอร์โทร': 'กรอกเบอร์ติดต่อ',
            'รถ': 'เลือกรถ หรือให้แอดมินจัดรถ',
        }
        lead = 'ยังขาด ' + ' · '.join(missing) + ' — ' + ' · '.join(steps[name] for name in missing)
    ready_to_check = not any(name in missing for name in ('วันและเวลา', 'จุดหมายปลายทาง', 'เบอร์โทร'))
    if ask_driver and ready_to_check:
        lead = 'ยังไม่บอกว่าขับเองหรือขอคนขับ — เลือกก่อน รายการด้านบนกดแก้ได้'
    elif needs_review and ready_to_check:
        lead = (payload.get('review_note') or 'อ่านคำสั่งแล้ว') + ' — ถ้าตรง กดใช้ตามนี้ ถ้าไม่ตรงกดแก้ที่รายการ'
    if payload.get('need_driver') and not payload.get('maps'):
        status = 'info'
        lead = 'การขอคนขับ TVOP ต้องแนบลิงก์ Google Maps ในหน้าจองรถ'
    return {
        'status': status,
        'title': 'จองรถบริษัท',
        'icon': 'fa-car-side',
        'lead': lead,
        'rows': _car_rows(payload),
        'choices': choices,
        'confirm_label': 'ยืนยันจองซ้อน' if payload.get('await_overlap') else 'ยืนยันส่งคำขอ',
        'href': url_for('car_bp.my_bookings') if status == 'info' else '',
        'href_label': 'เปิดหน้าจองรถ',
        'time_picker': time_picker,
        'time_defaults': time_defaults,
        'purpose_picker': purpose_picker,
        'phone_picker': phone_picker,
        'needs_review': needs_review,
        'ask_driver': ask_driver,
        'payload': payload,
    }


def build_car_cancel(user, text, payload=None):
    from app.car_routes import _booking_cancel_block_reason
    from app.models import CarBooking
    payload = dict(payload or {})
    reason = (payload.get('reason') or '').strip()
    if not reason:
        m = re.search(r'เพราะ(.+)$', text or '')
        if m:
            reason = m.group(1).strip()[:180]
            payload['reason'] = reason
    bookings = (
        CarBooking.query.filter_by(user_id=user.id)
        .order_by(CarBooking.start_time.desc())
        .limit(12).all()
    )
    open_rows = [b for b in bookings if not _booking_cancel_block_reason(b)]
    if payload.get('booking_pk'):
        chosen = next((b for b in open_rows if str(b.id) == str(payload['booking_pk'])), None)
    elif len(open_rows) == 1:
        chosen = open_rows[0]
        payload['booking_pk'] = str(chosen.id)
    else:
        chosen = None
    rows = []
    choices = []
    if chosen:
        car = chosen.car.registration if chosen.car else 'ยังไม่ระบุคัน'
        rows.append({'label': 'รายการ', 'value': f"{chosen.booking_id or chosen.id} · {car}"})
        rows.append({'label': 'เวลา', 'value': chosen.start_time.strftime('%d/%m/%Y %H:%M') if chosen.start_time else ''})
        payload['booking_label'] = rows[0]['value']
    else:
        for b in open_rows[:6]:
            car = b.car.registration if b.car else 'ไม่ระบุคัน'
            when = b.start_time.strftime('%d/%m %H:%M') if b.start_time else ''
            choices.append({
                'field': 'booking_pk',
                'value': str(b.id),
                'label': f"{b.booking_id or b.id} · {car}",
                'hint': when,
            })
    if not reason:
        choices = choices + [
            {'field': 'reason', 'value': 'แผนเปลี่ยน', 'label': 'แผนเปลี่ยน'},
            {'field': 'reason', 'value': 'ไม่ได้เดินทาง', 'label': 'ไม่ได้เดินทาง'},
            {'field': 'reason', 'value': 'เลื่อนไปวันอื่น', 'label': 'เลื่อนไปวันอื่น'},
        ]
    else:
        rows.append({'label': 'เหตุผล', 'value': reason})
    if not open_rows:
        return {
            'status': 'info',
            'title': 'ยกเลิกการจองรถ',
            'icon': 'fa-calendar-xmark',
            'lead': 'ไม่มีการจองที่คุณยกเลิกเองได้ในตอนนี้',
            'rows': [],
            'choices': [],
            'href': url_for('car_bp.my_bookings'),
            'href_label': 'ดูรายการจองของฉัน',
            'payload': payload,
        }
    ready = bool(chosen and reason)
    return {
        'status': 'ready' if ready else 'collecting',
        'title': 'ยกเลิกการจองรถ',
        'icon': 'fa-calendar-xmark',
        'lead': 'ตรวจรายการแล้วกดยืนยัน การยกเลิกจะแจ้งแอดมิน',
        'rows': rows,
        'choices': [] if ready else choices,
        'confirm_label': 'ยืนยันยกเลิก',
        'payload': payload,
    }


_OIL_STATUS_TH = {
    'pending': 'รอชำระ / รออัปโหลดสลิป',
    'reviewing': 'อัปโหลดสลิปแล้ว รอแอดมินตรวจ',
    'paid': 'ชำระแล้ว รอรับของ',
    'received': 'รับของแล้ว',
    'cancelled': 'ยกเลิก',
}
_OIL_NEXT_TH = {
    'pending': 'ชำระเงินแล้วอัปโหลดสลิปในคำสั่งนี้',
    'reviewing': 'รอแอดมินตรวจสลิป',
    'paid': 'ไปรับของตามรอบที่จองไว้',
    'received': 'รายการนี้รับของแล้ว',
}


def _month_oil_order(user):
    from app.models import OilSalesOrder
    now = _now()
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return OilSalesOrder.query.filter(
        OilSalesOrder.user_id == user.id,
        OilSalesOrder.status.in_(['pending', 'paid', 'received']),
        OilSalesOrder.created_at >= month_start,
        OilSalesOrder.package_id.isnot(None),
    ).first()


def _closed_oil_notice(user, payload):
    """รอบขายปิด — แจ้งอย่างเดียว ไม่เปิดให้ยืนยันคำสั่งซื้อ"""
    from app.models import OilSalesPeriod
    now = _now()
    existing = _month_oil_order(user)
    upcoming = OilSalesPeriod.query.filter(
        OilSalesPeriod.is_active.is_(True),
        OilSalesPeriod.start_date > now,
    ).order_by(OilSalesPeriod.start_date.asc()).first()
    rows = []
    if existing:
        rows.append({'label': 'คำสั่งที่มีอยู่', 'value': existing.order_no})
        rows.append({'label': 'สถานะ', 'value': _OIL_STATUS_TH.get(existing.status, existing.status)})
        if _OIL_NEXT_TH.get(existing.status):
            rows.append({'label': 'ขั้นถัดไป', 'value': _OIL_NEXT_TH[existing.status]})
    if upcoming and upcoming.start_date:
        rows.append({
            'label': 'รอบถัดไป',
            'value': f"{upcoming.title} เริ่ม {upcoming.start_date:%d/%m/%Y}",
        })
    return {
        'status': 'notice',
        'title': 'ยังไม่เปิดรับสั่งซื้อน้ำมัน',
        'icon': 'fa-store-slash',
        'lead': 'ตอนนี้ยังไม่เปิดรอบขาย จึงส่งคำสั่งซื้อใหม่ไม่ได้',
        'rows': rows,
        'choices': [],
        'href': url_for('oil_sales_bp.shop'),
        'href_label': 'ดูคำสั่งซื้อของฉัน' if existing else 'ดูหน้าร้าน',
        'payload': payload,
    }


def build_oil_order(user, text, payload=None):
    from app.models import OilPackage
    from app.oil_sales_routes import get_active_sales_period
    payload = dict(payload or {})
    if not get_active_sales_period():
        return _closed_oil_notice(user, payload)
    existing = _month_oil_order(user)
    if existing:
        return {
            'status': 'info',
            'title': 'สั่งซื้อน้ำมันพนักงาน',
            'icon': 'fa-bottle-water',
            'lead': f"เดือนนี้มีคำสั่ง {existing.order_no} อยู่แล้ว",
            'rows': [{'label': 'สถานะ', 'value': _OIL_STATUS_TH.get(existing.status, existing.status)}],
            'choices': [],
            'href': url_for('oil_sales_bp.shop'),
            'href_label': 'เปิดร้านน้ำมัน',
            'payload': payload,
        }
    packages = OilPackage.query.filter_by(is_active=True).order_by(OilPackage.order_index, OilPackage.id).all()
    if not packages:
        return {
            'status': 'info',
            'title': 'สั่งซื้อน้ำมันพนักงาน',
            'icon': 'fa-bottle-water',
            'lead': 'ยังไม่มีแพ็กเกจที่เปิดขาย',
            'rows': [],
            'choices': [],
            'href': url_for('oil_sales_bp.shop'),
            'href_label': 'เปิดร้านน้ำมัน',
            'payload': payload,
        }
    chosen = None
    if payload.get('package_id'):
        chosen = next((p for p in packages if str(p.id) == str(payload['package_id'])), None)
    if not chosen:
        q = (text or '').lower()
        for pkg in packages:
            if pkg.name and pkg.name.lower() in q:
                chosen = pkg
                payload['package_id'] = str(pkg.id)
                break
    if chosen:
        payload['package_label'] = chosen.name
        payload['package_price'] = chosen.price
        return {
            'status': 'ready',
            'title': 'สั่งซื้อน้ำมันพนักงาน',
            'icon': 'fa-bottle-water',
            'lead': 'กดยืนยันแล้วระบบจะสร้างคำสั่งซื้อในชื่อของคุณ',
            'rows': [
                {'label': 'แพ็กเกจ', 'value': chosen.name},
                {'label': 'ราคา', 'value': f"{chosen.price:,.0f} บาท"},
            ],
            'choices': [],
            'confirm_label': 'ยืนยันสั่งซื้อ',
            'payload': payload,
        }
    return {
        'status': 'collecting',
        'title': 'สั่งซื้อน้ำมันพนักงาน',
        'icon': 'fa-bottle-water',
        'lead': 'เลือกแพ็กเกจหนึ่งรายการ เดือนนี้สั่งแพ็กเกจได้ 1 ครั้ง',
        'rows': [],
        'choices': [
            {'field': 'package_id', 'value': str(p.id), 'label': p.name, 'hint': f"{p.price:,.0f} บาท"}
            for p in packages[:8]
        ],
        'payload': payload,
    }


def build_uniform(user, text, payload=None):
    from app.uniform_routes import (
        active_order, cart_totals, get_active_campaign, line_missing_size, user_cart,
    )
    payload = dict(payload or {})
    campaign = get_active_campaign()
    if not campaign or not campaign.is_open:
        return {
            'status': 'info',
            'title': 'เบิกยูนิฟอร์ม',
            'icon': 'fa-shirt',
            'lead': 'รอบเลือกชุดยังไม่เปิด',
            'rows': [],
            'choices': [],
            'href': url_for('uniform_bp.shop'),
            'href_label': 'เปิดร้านชุด',
            'payload': payload,
        }
    existing = active_order(user.id, campaign.id)
    if existing:
        return {
            'status': 'info',
            'title': 'เบิกยูนิฟอร์ม',
            'icon': 'fa-shirt',
            'lead': f"รอบนี้ส่งคำขอ {existing.order_no} ไปแล้ว",
            'rows': [{'label': 'สถานะ', 'value': existing.status}],
            'choices': [],
            'href': url_for('uniform_bp.order_view', order_id=existing.id),
            'href_label': 'เปิดคำขอของฉัน',
            'payload': payload,
        }
    items = user_cart(user.id, campaign.id)
    if not items:
        return {
            'status': 'info',
            'title': 'เบิกยูนิฟอร์ม',
            'icon': 'fa-shirt',
            'lead': f"ตะกร้าว่าง โควตาเสื้อ {campaign.shirt_quota} กางเกง {campaign.pants_quota}",
            'rows': [],
            'choices': [],
            'href': url_for('uniform_bp.shop'),
            'href_label': 'ไปเลือกชุด',
            'payload': payload,
        }
    if any(line_missing_size(it) for it in items):
        return {
            'status': 'info',
            'title': 'เบิกยูนิฟอร์ม',
            'icon': 'fa-shirt',
            'lead': 'ตะกร้ามีชิ้นที่ยังไม่เลือกไซซ์',
            'rows': [{'label': 'ในตะกร้า', 'value': f'{len(items)} รายการ'}],
            'choices': [],
            'href': url_for('uniform_bp.cart'),
            'href_label': 'เปิดตะกร้า',
            'payload': payload,
        }
    totals = cart_totals(items, campaign)
    payload['ready_cart'] = True
    return {
        'status': 'ready',
        'title': 'ส่งคำขอเบิกชุด',
        'icon': 'fa-shirt',
        'lead': 'ใช้ของในตะกร้าตอนนี้ กดยืนยันแล้วระบบส่งคำขอให้',
        'rows': [
            {'label': 'เสื้อ', 'value': str(totals['shirts'])},
            {'label': 'กางเกง', 'value': str(totals['pants'])},
            {'label': 'รายการ', 'value': str(len(items))},
        ],
        'choices': [],
        'confirm_label': 'ยืนยันส่งคำขอชุด',
        'payload': payload,
    }


def build_kaizen(user, text, payload=None):
    payload = dict(payload or {})
    raw = (text or '').strip()
    title = payload.get('title') or ''
    m = re.search(r'(?:เรื่อง|หัวข้อ)\s+(.{4,80})', raw)
    if m and not title:
        title = m.group(1).strip()
    if not title:
        title = re.sub(r'^(ช่วย|ส่งไอเดีย|kaizen|ไคเซ็น)\s*', '', raw, flags=re.I).strip()[:80]
    payload['title'] = title[:200]
    payload['problem'] = (payload.get('problem') or raw)[:1500]
    href = url_for(
        'kaizen_bp.kaizen_submit',
        title=payload['title'][:180],
        problem=payload['problem'][:700],
        location=(getattr(user, 'office_location', None) or '')[:80],
    )
    return {
        'status': 'info',
        'title': 'เปิดฟอร์ม Kaizen',
        'icon': 'fa-lightbulb',
        'lead': 'ข้อความถูกใส่ในแบบฟอร์มให้แล้ว รูปและ PDF แนบในหน้านั้น',
        'rows': [
            {'label': 'หัวข้อ', 'value': payload['title'] or 'จากข้อความของคุณ'},
        ],
        'choices': [],
        'href': href,
        'href_label': 'เปิดฟอร์มที่เติมให้',
        'payload': payload,
    }


def build_oil_scan(user):
    from app.ai_tools import _oil_claim_state
    state = _oil_claim_state(user)
    if state.get('maintenance'):
        lead = 'ระบบสแกนปิดปรับปรุงชั่วคราว'
    elif state.get('claimed'):
        lead = 'รอบนี้เบิกไปแล้ว'
    elif state.get('can_scan'):
        lead = f"รอบนี้ยังเบิกได้ {state.get('bottles') or 3} ขวด กดเปิดหน้าสแกนได้เลย"
    else:
        lead = 'ตอนนี้ยังไม่มีรอบเบิกที่เปิดอยู่'
    return {
        'status': 'info',
        'title': 'เบิกน้ำมันพืช',
        'icon': 'fa-qrcode',
        'lead': lead,
        'rows': [{'label': 'สิทธิ์', 'value': '1 ครั้ง = ทั้งโควตารอบ'}],
        'choices': [],
        'href': url_for('main.index'),
        'href_label': 'เปิดหน้าสแกน',
        'payload': {},
    }


def build_lms_block():
    return {
        'status': 'info',
        'title': 'แบบทดสอบต้องทำเอง',
        'icon': 'fa-graduation-cap',
        'lead': 'ผู้ช่วยเปิดหน้าเรียนให้ได้ แต่ไม่เข้าสอบหรือส่งควิซแทน',
        'rows': [],
        'choices': [],
        'href': url_for('lms_bp.catalog'),
        'href_label': 'เปิดหน้าเรียน',
        'payload': {},
    }


BUILDERS = {
    'car_book': lambda user, text, payload: build_car_book(user, text, payload),
    'car_cancel': lambda user, text, payload: build_car_cancel(user, text, payload),
    'oil_order': lambda user, text, payload: build_oil_order(user, text, payload),
    'uniform_submit': lambda user, text, payload: build_uniform(user, text, payload),
    'kaizen_prefill': lambda user, text, payload: build_kaizen(user, text, payload),
    'oil_scan': lambda user, text, payload: build_oil_scan(user),
    'lms_block': lambda user, text, payload: build_lms_block(),
}


def _store_draft(user, conv, action_key, built, text):
    _supersede(conv.id, user.id)
    draft = AIActionDraft(
        user_id=user.id,
        conversation_id=conv.id,
        action_key=action_key,
        status=built['status'],
        token=secrets.token_urlsafe(18),
        payload_json=_dump(built.get('payload') or {}),
        created_at=_now(),
        updated_at=_now(),
    )
    db.session.add(draft)
    db.session.flush()
    return draft


def _merge_fill(user, draft, text):
    payload = _loads(draft.payload_json)
    if draft.action_key == 'car_book':
        parsed, assumptions = read_car_command(text, user)
        for key, value in parsed.items():
            if value or key == 'need_driver':
                payload[key] = value
        if assumptions:
            payload['needs_review'] = True
            payload['review_note'] = ' · '.join(assumptions)
            payload.pop('review_ok', None)
        if parsed.get('ask_driver'):
            payload['ask_driver'] = True
            payload.pop('need_driver', None)
            payload.pop('driver_name', None)
            payload.pop('driver_ok', None)
        elif parsed.get('driver_ok'):
            payload['ask_driver'] = False
            payload['driver_ok'] = True
        if not payload.get('purpose') and not _clock_pair(text) and 'ไป' not in text and len(text.strip()) >= 2:
            payload['purpose'] = text.strip()[:180]
        built = build_car_book(user, '', payload)
    elif draft.action_key == 'car_cancel' and not payload.get('reason'):
        payload['reason'] = text.strip()[:180]
        built = build_car_cancel(user, text, payload)
    else:
        built = BUILDERS[draft.action_key](user, text, payload)
    draft.payload_json = _dump(built.get('payload') or payload)
    draft.status = built['status']
    draft.updated_at = _now()
    db.session.flush()
    return draft, built


def public_card(draft):
    payload = _loads(draft.payload_json)
    result = _loads(draft.result_json)
    if draft.status in ('confirmed', 'cancelled', 'failed', 'replaced'):
        frozen = result.get('card') or {}
        frozen['id'] = draft.id
        frozen['token'] = draft.token
        frozen['status'] = draft.status
        frozen['result'] = {k: result.get(k) for k in ('ok', 'message', 'href', 'code') if result.get(k) or k == 'ok'}
        if draft.status == 'replaced':
            frozen['lead'] = 'มีร่างใหม่กว่านี้ในการสนทนา'
        return frozen
    from app.models import User
    owner = User.query.get(draft.user_id)
    built = BUILDERS[draft.action_key](owner, '', payload)
    live = built['status'] if draft.status in OPEN_STATUSES and _fresh(draft) else draft.status
    if not _fresh(draft) and draft.status in OPEN_STATUSES:
        live = 'failed'
    card = {
        'id': draft.id,
        'token': draft.token,
        'status': live,
        'kind': draft.action_key,
        'icon': built.get('icon') or 'fa-bolt',
        'title': built.get('title') or 'คำสั่ง',
        'lead': built.get('lead') or '',
        'rows': built.get('rows') or [],
        'choices': built.get('choices') or [],
        'confirm_label': built.get('confirm_label') or 'ยืนยัน',
        'href': built.get('href') or '',
        'href_label': built.get('href_label') or '',
        'time_picker': bool(built.get('time_picker')) and live != 'failed',
        'time_defaults': built.get('time_defaults') or {},
        'purpose_picker': bool(built.get('purpose_picker')) and live == 'collecting',
        'phone_picker': bool(built.get('phone_picker')) and live == 'collecting',
        'needs_review': bool(built.get('needs_review')) and live == 'collecting',
        'ask_driver': bool(built.get('ask_driver')) and live == 'collecting',
    }
    if live == 'failed' and draft.status in OPEN_STATUSES:
        card['lead'] = 'ร่างนี้หมดเวลาแล้ว พิมพ์คำสั่งใหม่อีกครั้ง'
        card['choices'] = []
    return card


def card_for_message(action_id, user_id):
    draft = AIActionDraft.query.filter_by(id=action_id, user_id=user_id).first()
    if not draft:
        return None
    return public_card(draft)


def banner_for(user, conv):
    if not conv:
        return None
    draft = _open_draft(conv.id, user.id)
    if not draft or not _fresh(draft):
        return None
    card = public_card(draft)
    if card.get('status') not in ('collecting', 'ready'):
        return None
    return {'id': draft.id, 'title': card.get('title') or '', 'status': card.get('status') or draft.status}


def try_agent(user, conv, text):
    """คืน dict รูปแบบคำตอบแชทเมื่อข้อความนี้เป็นคำสั่ง หรือ None ให้ไปคุยปกติ"""
    draft = _open_draft(conv.id, user.id)
    action_key = classify_action(text)
    built = None
    if draft and _fresh(draft) and not action_key and _looks_like_fill(text):
        draft, built = _merge_fill(user, draft, text)
    elif action_key:
        built = BUILDERS[action_key](user, text, {})
        draft = _store_draft(user, conv, action_key, built, text)
    else:
        if draft and not _fresh(draft):
            draft.status = 'failed'
            draft.updated_at = _now()
        return None
    card = public_card(draft)
    answer = card['lead']
    if card.get('rows'):
        answer += '\n\n' + '\n'.join(f"- {row['label']}: {row['value']}" for row in card['rows'])
    return {
        'text': answer,
        'followups': [],
        'insights': [],
        'charts': [],
        'plan': {'intents': ['agent'], 'depth': 'action'},
        'db_cites': [],
        'kb_hits': [],
        'tool_trace': [{'tool': 'agent', 'ok': True}],
        'provider': 'agent',
        'model': draft.action_key,
        'prompt_tokens': 0,
        'completion_tokens': 0,
        'latency_ms': 0,
        'action': card,
        'action_id': draft.id,
        'draft': draft,
    }


def _own_draft(draft_id, user):
    draft = AIActionDraft.query.filter_by(id=draft_id, user_id=user.id).first()
    return draft


def choose_draft(user, draft_id, token, field, value):
    draft = _own_draft(draft_id, user)
    if not draft or draft.token != token:
        return None, 'ไม่พบร่างคำสั่ง'
    if draft.status not in OPEN_STATUSES or not _fresh(draft):
        return public_card(draft), 'ร่างนี้ปิดไปแล้ว'
    payload = _loads(draft.payload_json)
    field = (field or '').strip()
    value = (value or '').strip()[:180]
    if field == 'when':
        payload = _apply_preset(payload, value, user)
    elif field == 'car_id':
        payload['car_id'] = value
        payload.pop('await_overlap', None)
        payload.pop('confirm_overlap', None)
        if value == 'none':
            payload['car_label'] = 'ให้แอดมินจัดรถ'
        else:
            from app.models import Car
            car = Car.query.get(int(value)) if value.isdigit() else None
            payload['car_label'] = ' '.join(p for p in ((car.registration if car else ''), (car.brand if car else '')) if p) or value
    elif field == 'purpose':
        text = re.sub(r'\s+', ' ', value).strip()
        if len(text) < 2:
            return public_card(draft), 'กรอกจุดหมายปลายทางอย่างน้อย 2 ตัวอักษร'
        if re.fullmatch(r'[\d\s:.\-/]+', text):
            return public_card(draft), 'จุดหมายต้องเป็นชื่อสถานที่ ไม่ใช่เวลาหรือตัวเลข'
        payload['purpose'] = text[:180]
    elif field == 'review' and value == 'ok':
        if payload.get('ask_driver') and not payload.get('driver_ok'):
            return public_card(draft), 'เลือกก่อนว่าขับเองหรือขอคนขับ'
        payload['review_ok'] = True
    elif field == 'driver' and value in ('self', 'tvop'):
        if value == 'tvop':
            payload['need_driver'] = True
            payload.pop('driver_name', None)
        else:
            payload['need_driver'] = False
            payload['driver_name'] = (getattr(user, 'thai_name', None) or user.name or '')[:100]
        payload['ask_driver'] = False
        payload['driver_ok'] = True
    elif field == 'edit' and value == 'purpose':
        payload.pop('purpose', None)
        payload.pop('review_ok', None)
        payload.pop('car_id', None)
        payload.pop('car_label', None)
    elif field == 'edit' and value == 'phone':
        payload.pop('phone', None)
        payload.pop('review_ok', None)
    elif field == 'edit' and value == 'driver':
        payload.pop('need_driver', None)
        payload.pop('driver_name', None)
        payload['ask_driver'] = True
        payload.pop('driver_ok', None)
        payload.pop('review_ok', None)
    elif field == 'phone':
        from app.car_routes import _valid_phone
        phone = re.sub(r'\s+', '', value)
        if not _valid_phone(phone):
            return public_card(draft), 'เบอร์โทรไม่ถูกต้อง'
        payload['phone'] = phone
    elif field in ('package_id', 'booking_pk', 'reason'):
        payload[field] = value
        payload.pop('await_overlap', None)
    else:
        return public_card(draft), 'ปรับรายการนี้ไม่ได้'
    built = BUILDERS[draft.action_key](user, '', payload)
    draft.payload_json = _dump(built.get('payload') or payload)
    draft.status = built['status']
    draft.updated_at = _now()
    db.session.commit()
    return public_card(draft), ''


def cancel_draft(user, draft_id, token):
    draft = _own_draft(draft_id, user)
    if not draft or draft.token != token:
        return None, 'ไม่พบร่างคำสั่ง'
    if draft.status in ('confirmed', 'cancelled'):
        return public_card(draft), ''
    card = public_card(draft)
    draft.status = 'cancelled'
    draft.result_json = _dump({'ok': False, 'message': 'ยกเลิกร่างแล้ว', 'card': card})
    draft.updated_at = _now()
    db.session.commit()
    return public_card(draft), ''


def confirm_draft(user, draft_id, token):
    draft = _own_draft(draft_id, user)
    if not draft or draft.token != token:
        return None, 'ไม่พบร่างคำสั่ง'
    if draft.status == 'confirmed':
        return public_card(draft), ''
    if draft.status != 'ready' or not _fresh(draft):
        return public_card(draft), 'รายการนี้ยังยืนยันไม่ได้'
    preview = public_card(draft)
    draft.status = 'running'
    draft.updated_at = _now()
    db.session.commit()
    try:
        result = EXECUTORS[draft.action_key](user, _loads(draft.payload_json))
    except Exception:
        db.session.rollback()
        draft = _own_draft(draft_id, user)
        draft.status = 'ready'
        draft.updated_at = _now()
        db.session.commit()
        card = public_card(draft)
        card['lead'] = 'บันทึกไม่สำเร็จ กรุณากดยืนยันอีกครั้ง'
        return card, card['lead']
    draft = _own_draft(draft_id, user)
    if result.get('needs_overlap'):
        payload = _loads(draft.payload_json)
        payload['await_overlap'] = True
        payload['confirm_overlap'] = True
        draft.payload_json = _dump(payload)
        draft.status = 'ready'
        draft.updated_at = _now()
        db.session.commit()
        card = public_card(draft)
        card['lead'] = result.get('message') or card['lead']
        return card, ''
    if not result.get('ok'):
        draft.status = 'ready'
        draft.updated_at = _now()
        db.session.commit()
        card = public_card(draft)
        card['lead'] = result.get('message') or 'ยังบันทึกไม่ได้'
        return card, card['lead']
    card = dict(preview)
    card['status'] = 'confirmed'
    card['choices'] = []
    card['time_picker'] = False
    card['purpose_picker'] = False
    card['phone_picker'] = False
    card['lead'] = result.get('message') or 'บันทึกแล้ว'
    card['href'] = result.get('href') or card.get('href') or ''
    card['href_label'] = 'เปิดรายการ'
    if result.get('download'):
        card['download'] = result['download']
        card['download_label'] = result.get('download_label') or 'ดาวน์โหลด'
    if result.get('code'):
        rows = [row for row in (card.get('rows') or []) if row.get('label') != 'รหัสคำขอ']
        rows.insert(0, {'label': 'รหัสคำขอ', 'value': result['code']})
        card['rows'] = rows
    draft.status = 'confirmed'
    draft.result_json = _dump({
        'ok': True,
        'message': result.get('message'),
        'href': result.get('href'),
        'code': result.get('code'),
        'card': card,
    })
    draft.updated_at = _now()
    db.session.commit()
    from app.ai_governance import log_governance
    log_governance('chat.action', details={
        'action': draft.action_key,
        'draft_id': draft.id,
        'code': result.get('code') or '',
    })
    return public_card(draft), ''


def execute_car_book(user, payload):
    from app.car_routes import (
        _car_is_bookable, _check_booking_overlap,
        _parse_naive_datetime, _save_user_booker_phone, _valid_phone,
    )
    from app.models import Car, CarBooking
    from app.notification_routes import create_notification
    from app.utils import generate_booking_id
    if payload.get('need_driver'):
        return {'ok': False, 'message': 'การขอคนขับ TVOP ทำในหน้าจองรถ เพื่อแนบลิงก์แผนที่'}
    phone = (payload.get('phone') or '').strip()
    purpose = (payload.get('purpose') or '').strip()
    if not _valid_phone(phone):
        return {'ok': False, 'message': 'เบอร์โทรไม่ถูกต้อง'}
    if len(purpose) < 2:
        return {'ok': False, 'message': 'ยังไม่มีจุดหมายปลายทาง'}
    try:
        start = _parse_naive_datetime(payload.get('start'))
        end = _parse_naive_datetime(payload.get('end'))
    except (TypeError, ValueError):
        return {'ok': False, 'message': 'วันเวลาไม่ถูกต้อง'}
    if start < _now():
        return {'ok': False, 'message': 'จองย้อนหลังไม่ได้'}
    if end <= start:
        return {'ok': False, 'message': 'เวลาสิ้นสุดต้องหลังเวลาเริ่ม'}
    car_id = None
    if payload.get('car_id') and payload.get('car_id') != 'none':
        car_id = int(payload['car_id'])
        ok, err = _car_is_bookable(car_id)
        if not ok:
            return {'ok': False, 'message': err}
        overlap = _check_booking_overlap(car_id, start, end)
        if overlap and overlap.status == 'maintenance':
            return {'ok': False, 'message': 'รถคันนี้อยู่ระหว่างซ่อม'}
        if overlap and not payload.get('confirm_overlap'):
            return {'ok': False, 'needs_overlap': True, 'message': 'ช่วงเวลานี้รถคันนี้มีจองอยู่แล้ว'}
    booking = CarBooking(
        user_id=user.id,
        booking_id=generate_booking_id(),
        car_id=car_id,
        title=purpose[:150],
        purpose=purpose,
        booker_phone=phone,
        need_driver=False,
        driver_name=(payload.get('driver_name') or user.name or '')[:100],
        external_hire_requested=False,
        cancel_if_no_tvop_driver=False,
        start_time=start,
        end_time=end,
        status='pending',
    )
    db.session.add(booking)
    db.session.flush()
    if car_id:
        overlap = _check_booking_overlap(car_id, start, end, exclude_booking_id=booking.id)
        if overlap and overlap.status == 'maintenance':
            db.session.rollback()
            return {'ok': False, 'message': 'รถคันนี้อยู่ระหว่างซ่อม'}
        if overlap and not payload.get('confirm_overlap'):
            db.session.rollback()
            return {'ok': False, 'needs_overlap': True, 'message': 'ช่วงเวลานี้รถคันนี้มีจองอยู่แล้ว'}
    db.session.commit()
    _save_user_booker_phone(user, phone)
    car = Car.query.get(car_id) if car_id else None
    car_display = f" ({car.registration})" if car else ''
    create_notification(
        user_id=None,
        title='มีคำขอจองรถใหม่',
        message=f"คุณ {user.name} ได้ส่งคำขอจองรถ{car_display} จากผู้ช่วย AI กรุณาตรวจสอบ",
        link=url_for('car_bp.manage_approvals'),
        notif_type='info',
    )
    return {
        'ok': True,
        'message': f"ส่งคำขอ {booking.booking_id} สำเร็จ รอแอดมินอนุมัติ ดาวน์โหลดใบคำขอได้จากปุ่มด้านล่าง",
        'code': booking.booking_id,
        'href': url_for('car_bp.my_bookings'),
        'download': url_for('car_bp.booking_receipt', booking_id=booking.id),
        'download_label': 'ดาวน์โหลดใบคำขอ',
    }


def execute_car_cancel(user, payload):
    from app.car_routes import _booking_cancel_block_reason
    from app.models import CarBooking
    from app.notification_routes import create_notification
    booking = CarBooking.query.get(int(payload.get('booking_pk') or 0))
    if not booking or booking.user_id != user.id:
        return {'ok': False, 'message': 'ไม่พบการจองของคุณ'}
    err = _booking_cancel_block_reason(booking)
    if err:
        return {'ok': False, 'message': err}
    reason = (payload.get('reason') or '').strip()
    if not reason:
        return {'ok': False, 'message': 'ยังไม่มีเหตุผล'}
    booking.status = 'cancelled'
    booking.reason = f"ยกเลิกโดยผู้จอง: {reason}"
    booking.updated_at = _now()
    db.session.commit()
    car_display = f" ({booking.car.registration})" if booking.car else ''
    create_notification(
        user_id=None,
        title='ผู้ใช้ยกเลิกการจองรถ',
        message=f"คุณ {user.name} ได้ยกเลิกการจองรถ{car_display} เหตุผล: {reason}",
        link=url_for('car_bp.manage_approvals'),
        notif_type='warning',
    )
    return {
        'ok': True,
        'message': f"ยกเลิก {booking.booking_id or booking.id} แล้ว",
        'code': booking.booking_id or str(booking.id),
        'href': url_for('car_bp.my_bookings'),
    }


def execute_oil_order(user, payload):
    from app.models import OilPackage, OilProduct, OilSalesOrder, OilSalesOrderItem, log_action
    from app.oil_sales_routes import generate_order_no, get_active_sales_period
    period = get_active_sales_period()
    if not period:
        return {'ok': False, 'message': 'ยังไม่เปิดรับสั่งซื้อน้ำมัน จึงส่งคำสั่งซื้อไม่ได้'}
    pkg = OilPackage.query.get(int(payload.get('package_id') or 0))
    if not pkg or not pkg.is_active:
        return {'ok': False, 'message': 'แพ็กเกจนี้ปิดแล้ว'}
    now = _now()
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    existing = OilSalesOrder.query.filter(
        OilSalesOrder.user_id == user.id,
        OilSalesOrder.status.in_(['pending', 'paid', 'received']),
        OilSalesOrder.created_at >= month_start,
        OilSalesOrder.package_id.isnot(None),
    ).first()
    if existing:
        return {'ok': False, 'message': f"เดือนนี้มีคำสั่ง {existing.order_no} แล้ว"}
    order = OilSalesOrder(
        order_no=generate_order_no(),
        user_id=user.id,
        period_id=period.id,
        package_id=pkg.id,
        status='pending',
        total_amount=pkg.price,
    )
    db.session.add(order)
    db.session.flush()
    pkg_items = json.loads(pkg.items_json or '[]')
    total_qty = sum(p.get('qty', 0) for p in pkg_items) or 1
    for pi in pkg_items:
        oil_type = pi.get('oil_type', '')
        qty = pi.get('qty', 0)
        product = OilProduct.query.filter(OilProduct.name.like(f'%{oil_type}%')).first()
        unit_price = pkg.price / total_qty if total_qty else 0
        db.session.add(OilSalesOrderItem(
            order_id=order.id,
            product_id=product.id if product else None,
            size_label=oil_type,
            quantity_bottles=qty,
            quantity_boxes=0,
            unit_price=unit_price,
            subtotal=unit_price * qty,
        ))
    db.session.commit()
    log_action('oil_sales.order_placed', 'OilSalesOrder', order.id, {
        'order_no': order.order_no, 'order_type': 'package', 'via': 'ai',
    })
    return {
        'ok': True,
        'message': f"สั่งซื้อแล้ว เลขที่ {order.order_no}",
        'code': order.order_no,
        'href': url_for('oil_sales_bp.shop'),
    }


def execute_uniform(user, payload):
    from sqlalchemy.exc import IntegrityError
    from app.models import UniformOrder, UniformOrderItem, User, log_action
    from app.uniform_catalog import job_group_for_user, job_profile_for_user, record_order_history
    from app.uniform_routes import (
        active_order, cart_totals, generate_order_no, get_active_campaign,
        line_missing_size, product_allowed_for_group, user_cart,
    )
    campaign = get_active_campaign()
    if not campaign or not campaign.is_open:
        return {'ok': False, 'message': 'รอบเลือกชุดยังไม่เปิด'}
    User.query.filter_by(id=user.id).with_for_update().first()
    if active_order(user.id, campaign.id):
        return {'ok': False, 'message': 'คุณส่งคำขอในรอบนี้แล้ว'}
    items = user_cart(user.id, campaign.id)
    if not items or any(line_missing_size(it) for it in items):
        return {'ok': False, 'message': 'ตะกร้ายังไม่พร้อมส่ง'}
    group = job_group_for_user(user)
    if any(it.product and not product_allowed_for_group(it.product, group) for it in items):
        return {'ok': False, 'message': 'มีสินค้าที่ไม่ตรงชุดของหน่วยงาน'}
    totals = cart_totals(items, campaign)
    if totals['shirts'] > campaign.shirt_quota or totals['pants'] > campaign.pants_quota:
        return {'ok': False, 'message': 'จำนวนเกินโควต้า'}
    order = UniformOrder(
        order_no=generate_order_no(),
        user_id=user.id,
        campaign_id=campaign.id,
        status='submitted',
        note='ส่งจากผู้ช่วย AI',
        shirt_total=totals['shirts'],
        pants_total=totals['pants'],
        hemming_qty=totals['hemming_qty'],
        hemming_amount=totals['hemming_amount'],
        submitted_at=_now(),
        org_unit_l3=(job_profile_for_user(user).get('org_unit_l3') or None),
        uniform_group=group if group in ('office_jl5', 'factory_jl1_4') else None,
    )
    db.session.add(order)
    db.session.flush()
    for it in items:
        size = it.variant.size_label if it.variant else '—'
        if it.extra_size:
            size = f"{size} · กางเกงเอว {it.extra_size}"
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
    record_order_history(user, order, items)
    for it in items:
        db.session.delete(it)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return {'ok': False, 'message': 'บันทึกคำขอชุดไม่สำเร็จ'}
    log_action('uniform.order.submit', 'UniformOrder', order.id, {'order_no': order.order_no, 'via': 'ai'})
    return {
        'ok': True,
        'message': f"ส่งคำขอชุด {order.order_no} แล้ว",
        'code': order.order_no,
        'href': url_for('uniform_bp.order_view', order_id=order.id),
    }


EXECUTORS = {
    'car_book': execute_car_book,
    'car_cancel': execute_car_cancel,
    'oil_order': execute_oil_order,
    'uniform_submit': execute_uniform,
}
