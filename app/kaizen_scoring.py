"""Kaizen benefit criteria — user picks topics and follow-up details; admin scores later."""
import json

MAX_DETAIL_LEN = 300

KAIZEN_SCORE_CRITERIA = [
    {
        'key': 'time_saving',
        'label_th': 'การประหยัดเวลา',
        'label_en': 'Time Saving',
        'icon': 'fas fa-clock',
        'tone': 'sky',
        'user_pick': True,
        'fields': [
            {'name': 'amount', 'type': 'number', 'label': 'ประหยัดเวลา', 'placeholder': '0', 'required': True, 'suffix': ''},
            {
                'name': 'unit', 'type': 'select', 'label': 'หน่วย', 'required': True,
                'options': [
                    {'value': 'minutes', 'label': 'นาที'},
                    {'value': 'hours', 'label': 'ชั่วโมง'},
                ],
            },
            {
                'name': 'per', 'type': 'select', 'label': 'ช่วงเวลา', 'required': True,
                'options': [
                    {'value': 'once', 'label': 'ต่อครั้ง'},
                    {'value': 'day', 'label': 'ต่อวัน'},
                    {'value': 'month', 'label': 'ต่อเดือน'},
                ],
            },
        ],
    },
    {
        'key': 'cost_saving',
        'label_th': 'การประหยัดต้นทุน',
        'label_en': 'Cost Saving',
        'icon': 'fas fa-coins',
        'tone': 'amber',
        'user_pick': True,
        'fields': [
            {'name': 'amount', 'type': 'number', 'label': 'ประหยัดค่าใช้จ่ายประมาณ', 'placeholder': '0', 'required': True},
            {
                'name': 'per', 'type': 'select', 'label': 'ช่วงเวลา', 'required': True,
                'options': [
                    {'value': 'month', 'label': 'บาท ต่อเดือน'},
                    {'value': 'year', 'label': 'บาท ต่อปี'},
                ],
            },
        ],
    },
    {
        'key': 'people_impact',
        'label_th': 'จำนวนผู้ได้รับประโยชน์',
        'label_en': 'People Impact',
        'icon': 'fas fa-users',
        'tone': 'indigo',
        'user_pick': True,
        'fields': [
            {'name': 'amount', 'type': 'number', 'label': 'ผู้ได้รับประโยชน์ประมาณ', 'placeholder': '0', 'required': True, 'suffix': 'คน'},
            {'name': 'org', 'type': 'text', 'label': 'หน่วยงาน', 'placeholder': 'ระบุหน่วยงาน', 'required': True},
        ],
    },
    {
        'key': 'frequency',
        'label_th': 'ความถี่ในการใช้งาน',
        'label_en': 'Frequency of Use',
        'icon': 'fas fa-sync-alt',
        'tone': 'violet',
        'user_pick': True,
        'fields': [
            {'name': 'amount', 'type': 'number', 'label': 'ใช้งานประมาณ', 'placeholder': '0', 'required': True, 'suffix': 'ครั้ง'},
            {
                'name': 'per', 'type': 'select', 'label': 'ช่วงเวลา', 'required': True,
                'options': [
                    {'value': 'day', 'label': 'ต่อวัน'},
                    {'value': 'week', 'label': 'ต่อสัปดาห์'},
                    {'value': 'month', 'label': 'ต่อเดือน'},
                ],
            },
        ],
    },
    {
        'key': 'safety_quality',
        'label_th': 'ความปลอดภัย/คุณภาพ',
        'label_en': 'Safety & Quality Impact',
        'icon': 'fas fa-exclamation-triangle',
        'tone': 'rose',
        'user_pick': True,
        'fields': [
            {
                'name': 'note', 'type': 'textarea', 'label': 'ผลลัพธ์/สิ่งที่ดีขึ้น',
                'placeholder': 'อธิบายผลด้านความปลอดภัยหรือคุณภาพที่ดีขึ้น',
                'required': True,
            },
        ],
    },
    {
        'key': 'environment',
        'label_th': 'ผลกระทบด้านสิ่งแวดล้อม',
        'label_en': 'Environmental Impact',
        'icon': 'fas fa-globe-asia',
        'tone': 'emerald',
        'user_pick': True,
        'fields': [
            {'name': 'what', 'type': 'text', 'label': 'ลด/ประหยัด', 'placeholder': 'เช่น พลังงาน, น้ำ, ของเสีย', 'required': True},
            {'name': 'amount', 'type': 'number', 'label': 'ปริมาณ', 'placeholder': '0', 'required': True},
            {'name': 'unit', 'type': 'text', 'label': 'หน่วย', 'placeholder': 'เช่น kWh, ลิตร, กก.', 'required': True},
        ],
    },
    {
        'key': 'replicability',
        'label_th': 'การขยายผล',
        'label_en': 'Replicability',
        'icon': 'fas fa-share-nodes',
        'tone': 'blue',
        'user_pick': True,
        'fields': [
            {
                'name': 'note', 'type': 'textarea', 'label': 'สามารถขยายผลไปยัง',
                'placeholder': 'ระบุหน่วยงาน / กระบวนการ / พื้นที่ที่ขยายผลได้',
                'required': True,
            },
        ],
    },
    {
        'key': 'evidence',
        'label_th': 'ความครบถ้วนของข้อมูล',
        'label_en': 'Evidence & Documentation',
        'icon': 'fas fa-folder-open',
        'tone': 'slate',
        'user_pick': False,
        'fields': [],
    },
]

USER_BENEFIT_CRITERIA = [c for c in KAIZEN_SCORE_CRITERIA if c.get('user_pick')]
CRITERIA_KEYS = {c['key'] for c in KAIZEN_SCORE_CRITERIA}
USER_BENEFIT_KEYS = {c['key'] for c in USER_BENEFIT_CRITERIA}
MAX_SCORE_PER_CRITERION = 10
MAX_SELF_SCORE_TOTAL = len(KAIZEN_SCORE_CRITERIA) * MAX_SCORE_PER_CRITERION

OPTION_LABELS = {
    'minutes': 'นาที',
    'hours': 'ชั่วโมง',
    'once': 'ต่อครั้ง',
    'day': 'ต่อวัน',
    'week': 'ต่อสัปดาห์',
    'month': 'ต่อเดือน',
    'year': 'ต่อปี',
}


def criteria_by_key(key):
    for item in KAIZEN_SCORE_CRITERIA:
        if item['key'] == key:
            return item
    return None


def criteria_label(key):
    item = criteria_by_key(key)
    if not item:
        return key or ''
    return f"{item['label_th']} ({item['label_en']})"


def _empty_payload():
    return {'topics': [], 'details': {}}


def payload_from_storage(raw):
    """Read selected topics + follow-up details from stored JSON/text."""
    empty = _empty_payload()
    if not raw:
        return empty
    if isinstance(raw, dict):
        data = raw
    else:
        text = raw.strip() if isinstance(raw, str) else ''
        if text in CRITERIA_KEYS:
            return {'topics': [text] if text in USER_BENEFIT_KEYS else [], 'details': {}}
        try:
            data = json.loads(text) if isinstance(text, str) else text
        except (TypeError, ValueError, json.JSONDecodeError):
            return empty
    if not isinstance(data, dict):
        return empty

    topics = data.get('topics')
    if not isinstance(topics, list):
        one = (data.get('topic') or '').strip()
        topics = [one] if one else []

    seen = set()
    clean_topics = []
    for key in topics:
        if key in USER_BENEFIT_KEYS and key not in seen:
            seen.add(key)
            clean_topics.append(key)

    details_raw = data.get('details') if isinstance(data.get('details'), dict) else {}
    details = {}
    for key in clean_topics:
        item = details_raw.get(key)
        details[key] = item if isinstance(item, dict) else {}
    return {'topics': clean_topics, 'details': details}


def topic_from_storage(raw):
    """First selected topic — kept for older callers."""
    topics = payload_from_storage(raw).get('topics') or []
    return topics[0] if topics else None


def topic_to_storage(topic):
    """Persist topics/details for later admin scoring in the same JSON blob."""
    if isinstance(topic, dict):
        payload = payload_from_storage(topic)
    elif isinstance(topic, (list, tuple)):
        payload = payload_from_storage({'topics': list(topic), 'details': {}})
    else:
        payload = payload_from_storage({'topics': [topic] if topic else [], 'details': {}})
    if not payload['topics']:
        return None
    return json.dumps({
        'topics': payload['topics'],
        'details': payload['details'],
        'topic': payload['topics'][0],
    }, ensure_ascii=False)


def _field_value(form, key, field_name):
    return (form.get(f'bt_{key}_{field_name}') or '').strip()


def _validate_number(raw):
    try:
        val = float(str(raw).replace(',', ''))
    except (TypeError, ValueError):
        return False
    return val >= 0


def parse_topic_from_form(form, require=False):
    """Parse multi-select benefit topics + follow-up fields from form."""
    keys = [k.strip() for k in form.getlist('benefit_topics') if (k or '').strip()]
    if not keys:
        one = (form.get('benefit_topic') or '').strip()
        if one:
            keys = [one]

    if any(k not in USER_BENEFIT_KEYS for k in keys):
        return None, 'หัวข้อเกณฑ์ไม่ถูกต้อง'

    seen = set()
    topics = []
    for key in keys:
        if key not in seen:
            seen.add(key)
            topics.append(key)

    if require and not topics:
        return None, 'กรุณาเลือกหัวข้อเกณฑ์ผลประโยชน์ Kaizen อย่างน้อย 1 ข้อ'

    details = {}
    for key in topics:
        spec = criteria_by_key(key) or {}
        item = {}
        for field in spec.get('fields') or []:
            raw = _field_value(form, key, field['name'])
            if len(raw) > MAX_DETAIL_LEN:
                return None, f'ข้อมูลต่อท้ายของ{spec.get("label_th") or key}ยาวเกินกำหนด'
            if require and field.get('required') and not raw:
                return None, f'กรุณากรอกข้อมูลต่อท้ายสำหรับ{spec.get("label_th") or key}'
            if raw and field.get('type') == 'number' and not _validate_number(raw):
                return None, f'ตัวเลขไม่ถูกต้องในหัวข้อ{spec.get("label_th") or key}'
            if raw and field.get('type') == 'select':
                allowed = {opt['value'] for opt in field.get('options') or []}
                if raw not in allowed:
                    return None, f'ค่าที่เลือกไม่ถูกต้องในหัวข้อ{spec.get("label_th") or key}'
            item[field['name']] = raw
        details[key] = item

    return {'topics': topics, 'details': details}, None


def format_detail_line(key, details):
    """One-line follow-up summary for a selected topic."""
    d = details or {}

    def opt(v):
        return OPTION_LABELS.get(v, v or '')
    if key == 'time_saving':
        parts = ['ประหยัดเวลา', d.get('amount') or '', opt(d.get('unit')), opt(d.get('per'))]
        return ' '.join(p for p in parts if p)
    if key == 'cost_saving':
        per = d.get('per')
        per_label = 'บาท ต่อเดือน' if per == 'month' else ('บาท ต่อปี' if per == 'year' else opt(per))
        return ' '.join(p for p in ['ประหยัดค่าใช้จ่ายประมาณ', d.get('amount') or '', per_label] if p)
    if key == 'people_impact':
        line = f"ผู้ได้รับประโยชน์ประมาณ {d.get('amount') or '—'} คน"
        if d.get('org'):
            line += f" / หน่วยงาน {d['org']}"
        return line
    if key == 'frequency':
        parts = ['ใช้งานประมาณ', d.get('amount') or '', 'ครั้ง', opt(d.get('per'))]
        return ' '.join(p for p in parts if p)
    if key == 'safety_quality':
        note = (d.get('note') or '').strip()
        return f"ผลลัพธ์/สิ่งที่ดีขึ้น: {note}" if note else 'ผลลัพธ์/สิ่งที่ดีขึ้น'
    if key == 'environment':
        parts = ['ลด/ประหยัด', d.get('what') or '', 'ปริมาณ', d.get('amount') or '', 'หน่วย', d.get('unit') or '']
        return ' '.join(p for p in parts if p)
    if key == 'replicability':
        note = (d.get('note') or '').strip()
        return f"สามารถขยายผลไปยัง {note}" if note else 'สามารถขยายผลไปยัง'
    return ''


def _to_float(raw):
    try:
        return float(str(raw).replace(',', '').strip() or 0)
    except (TypeError, ValueError):
        return 0.0


def impact_from_payload(payload):
    """Numeric impact totals from submit-form follow-up fields (self-reported)."""
    data = payload_from_storage(payload)
    time_hours_month = 0.0
    cost_baht_year = 0.0
    people = 0.0
    for key in data.get('topics') or []:
        d = (data.get('details') or {}).get(key) or {}
        if key == 'time_saving':
            amount = _to_float(d.get('amount'))
            hours = amount / 60.0 if d.get('unit') == 'minutes' else amount
            per = d.get('per')
            if per == 'day':
                time_hours_month += hours * 22
            elif per == 'month':
                time_hours_month += hours
            else:
                time_hours_month += hours
        elif key == 'cost_saving':
            amount = _to_float(d.get('amount'))
            if d.get('per') == 'month':
                cost_baht_year += amount * 12
            else:
                cost_baht_year += amount
        elif key == 'people_impact':
            people += _to_float(d.get('amount'))
    return {
        'time_hours_month': round(time_hours_month, 1),
        'cost_baht_year': round(cost_baht_year, 0),
        'people': int(round(people)),
        'topics': list(data.get('topics') or []),
    }


def format_topic_display(topic):
    """Single line for view/PDF (legacy single topic)."""
    if isinstance(topic, dict):
        return format_payload_display(topic)
    if not topic:
        return None
    return criteria_label(topic)


def payload_view_rows(payload):
    """Rows for view/PDF: label + follow-up line."""
    data = payload_from_storage(payload)
    rows = []
    for key in data.get('topics') or []:
        spec = criteria_by_key(key)
        rows.append({
            'key': key,
            'label_th': spec['label_th'] if spec else key,
            'label_en': spec['label_en'] if spec else '',
            'icon': spec.get('icon') if spec else 'fas fa-star',
            'detail': format_detail_line(key, (data.get('details') or {}).get(key) or {}),
        })
    return rows


def format_payload_display(payload):
    """Multi-line text for PDF / plain display."""
    rows = payload_view_rows(payload)
    if not rows:
        return None
    blocks = []
    for row in rows:
        line = f"{row['label_th']} ({row['label_en']})" if row.get('label_en') else row['label_th']
        if row.get('detail'):
            line = f"{line}\n{row['detail']}"
        blocks.append(line)
    return '\n\n'.join(blocks)


ADMIN_REVIEW_SCORE_CRITERIA = [
    {'key': 'lean', 'label': 'Lean Principles', 'max': 20},
    {'key': 'efficiency', 'label': 'Efficiency', 'max': 20},
    {'key': 'creativity', 'label': 'Creativity', 'max': 20},
    {'key': 'impact', 'label': 'Impact', 'max': 25},
    {'key': 'feasibility', 'label': 'Feasibility', 'max': 15},
]


def parse_admin_review_scores(raw):
    """Validate admin criterion scores; return dict or None if missing/invalid."""
    if raw is None:
        return None
    if isinstance(raw, str):
        raw = raw.strip()
        if not raw:
            return None
        try:
            raw = json.loads(raw)
        except (TypeError, ValueError):
            return None
    if not isinstance(raw, dict):
        return None
    out = {}
    total = 0
    for item in ADMIN_REVIEW_SCORE_CRITERIA:
        key, max_v = item['key'], item['max']
        try:
            val = int(raw.get(key, 0) or 0)
        except (TypeError, ValueError):
            return None
        if val < 0 or val > max_v:
            return None
        out[key] = val
        total += val
    if total < 0 or total > 100:
        return None
    return out


def admin_review_scores_to_storage(scores):
    if not scores:
        return None
    return json.dumps(scores, ensure_ascii=False)


def admin_review_scores_from_storage(raw):
    return parse_admin_review_scores(raw)


def admin_review_scores_total(scores):
    if not scores:
        return 0
    return sum(int(scores.get(c['key'], 0) or 0) for c in ADMIN_REVIEW_SCORE_CRITERIA)

