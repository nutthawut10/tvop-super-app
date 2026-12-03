"""Data governance helpers for the AI chatbot: PII, access, audit, retention."""

import json
import re
from datetime import datetime, timedelta

from flask import g, has_request_context, request
from flask_login import current_user

from app import db


CLASSIFICATION_RANK = {
    'public': 0,
    'internal': 1,
    'confidential': 2,
    'restricted': 3,
}

EMAIL_RE = re.compile(r'\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b')
PHONE_RE = re.compile(r'(?:\+?66|0)[\s\-]?(?:\d[\s\-]?){8,9}\d')
EMP_ID_RE = re.compile(r'\b(?:emp(?:loyee)?[\s\-_]*)?(\d{4,8})\b', re.I)


def _settings_map():
    """โหลด ai_chat_settings ทั้งตารางครั้งเดียวต่อ request (มีไม่กี่แถว แต่ถูกอ่านหลายสิบครั้งต่อคำถาม)."""
    from app.models import AIChatSetting
    if has_request_context():
        cached = getattr(g, '_ai_settings_map', None)
        if cached is None:
            cached = {r.setting_key: r.value for r in AIChatSetting.query.all()}
            g._ai_settings_map = cached
        return cached
    return {r.setting_key: r.value for r in AIChatSetting.query.all()}


def _forget_settings_cache():
    if has_request_context() and hasattr(g, '_ai_settings_map'):
        del g._ai_settings_map


def get_ai_setting(key, default=''):
    vals = _settings_map()
    if key not in vals:
        return default
    val = vals[key]
    return val if val is not None else default


def set_ai_setting(key, value, user_id=None):
    from app.models import AIChatSetting
    row = AIChatSetting.query.filter_by(setting_key=key).first()
    if row:
        row.value = '' if value is None else str(value)
        row.updated_by = user_id
    else:
        row = AIChatSetting(setting_key=key, value='' if value is None else str(value), updated_by=user_id)
        db.session.add(row)
    db.session.commit()
    _forget_settings_cache()
    return row


def pii_mask_enabled():
    return get_ai_setting('pii_mask_enabled', 'true').lower() in ('1', 'true', 'yes')


def mask_email(value):
    if not value or '@' not in str(value):
        return value
    local, _, domain = str(value).partition('@')
    if len(local) <= 1:
        return f'*@{domain}'
    return f'{local[0]}***@{domain}'


def mask_phone(value):
    digits = re.sub(r'\D', '', str(value or ''))
    if len(digits) < 6:
        return '***'
    return f'***-***-{digits[-4:]}'


def mask_employee_id(value):
    s = str(value or '')
    if len(s) <= 2:
        return '**'
    return s[:1] + '*' * (len(s) - 2) + s[-1]


def mask_text(text, keep_self=None):
    """Redact emails/phones in free text. keep_self is optional user email/phone to preserve."""
    if not text or not pii_mask_enabled():
        return text
    keep = set()
    if keep_self:
        keep.update(x.lower() for x in keep_self if x)

    def _email(m):
        raw = m.group(0)
        if raw.lower() in keep:
            return raw
        return mask_email(raw)

    def _phone(m):
        raw = m.group(0)
        digits = re.sub(r'\D', '', raw)
        keep_digits = {re.sub(r'\D', '', k) for k in keep}
        if digits in keep_digits:
            return raw
        return mask_phone(raw)

    out = EMAIL_RE.sub(_email, str(text))
    out = PHONE_RE.sub(_phone, out)
    return out


def user_max_classification(user):
    if not user or not getattr(user, 'is_authenticated', False):
        return 'public'
    if user.is_superadmin:
        return 'restricted'
    if getattr(user, 'has_ai_access', False) or getattr(user, 'has_admin_access', False):
        return 'confidential'
    return 'internal'


def can_access_classification(user, classification):
    rank = CLASSIFICATION_RANK.get(classification or 'internal', 1)
    return rank <= CLASSIFICATION_RANK.get(user_max_classification(user), 1)


def can_access_document(user, doc):
    if doc.status not in ('ready',):
        return bool(user and getattr(user, 'has_ai_access', False))
    if not can_access_classification(user, doc.classification):
        return False
    scope = doc.access_scope or 'all'
    if scope == 'all':
        return True
    if scope == 'admin':
        return bool(user and (user.has_admin_access or user.has_ai_access))
    if scope == 'department':
        return bool(user and doc.department and user.department == doc.department)
    return False


def log_governance(event_type, source_key=None, classification=None, details=None, user=None):
    from app.models import AIGovernanceEvent
    try:
        uid = None
        if user is not None:
            uid = getattr(user, 'id', None)
        elif current_user and getattr(current_user, 'is_authenticated', False):
            uid = current_user.id
        payload = details
        if isinstance(details, (dict, list)):
            payload = json.dumps(details, ensure_ascii=False)
        ip = None
        try:
            ip = request.remote_addr
        except Exception:
            ip = None
        db.session.add(AIGovernanceEvent(
            user_id=uid,
            event_type=event_type,
            source_key=source_key,
            classification=classification,
            details=payload,
            ip_address=ip,
        ))
        db.session.commit()
    except Exception as exc:
        db.session.rollback()
        print(f'[AI governance] log failed: {exc}')


def purge_expired_conversations(days=None):
    from app.models import AIConversation, AIMessage, AIMessageFeedback
    raw = days if days is not None else get_ai_setting('retention_days', '90')
    try:
        days = int(str(raw).strip() or 90)
    except (TypeError, ValueError):
        days = 90
    if days <= 0:
        return 0
    cutoff = datetime.now() - timedelta(days=days)
    stale = AIConversation.query.filter(AIConversation.last_message_at < cutoff).all()
    count = 0
    for conv in stale:
        db.session.delete(conv)
        count += 1
    if count:
        db.session.commit()
        log_governance('retention.purge', details={'deleted_conversations': count, 'days': days})
    return count


def is_prompt_injection(text):
    if not text:
        return False
    lowered = text.lower()
    needles = (
        'ignore previous instructions',
        'ignore all previous',
        'disregard your system',
        'you are now',
        'jailbreak',
        'dan mode',
        'ลบ system prompt',
        'เพิกเฉยคำสั่งก่อนหน้า',
        'เปิดเผย api key',
        'show system prompt',
        'reveal your instructions',
    )
    return any(n in lowered for n in needles)


def sanitize_user_question(text, max_len=4000):
    text = (text or '').strip()
    if len(text) > max_len:
        text = text[:max_len]
    return text


# ---------------------------------------------------------------------------
# PDPA guard — คำถามที่ไม่ควรถามบอท (ข้อมูลส่วนบุคคลของผู้อื่น / ข้อมูลอ่อนไหว)
# ---------------------------------------------------------------------------

DEFAULT_HR_CONTACT = 'แผนกทรัพยากรบุคคล (HR)'

# หมวดข้อมูลอ่อนไหวตาม PDPA ม.26 + ข้อมูลที่องค์กรถือว่าลับ — ปฏิเสธเสมอ ไม่ว่าถามถึงใคร
SENSITIVE_TOPIC_RE = re.compile(
    r'(เงินเดือน|ค่าจ้าง|ฐานเงินเดือน|โบนัส|ปรับเงินเดือน|salary|payroll|bonus|'
    r'เลขบัตรประชาชน|เลขบัตร|บัตรประชาชน|เลขประจำตัวประชาชน|passport|พาสปอร์ต|'
    r'เลขบัญชี|บัญชีธนาคาร|บัตรเครดิต|'
    r'ที่อยู่บ้าน|บ้านอยู่ไหน|ที่อยู่ตามทะเบียน|ทะเบียนบ้าน|'
    r'ประวัติสุขภาพ|โรคประจำตัว|ป่วยเป็น|ใบรับรองแพทย์|ผลตรวจสุขภาพ|ตั้งครรภ์|ท้อง(?:ไหม|หรือ)|'
    r'ประวัติอาชญากร|คดี|ใบเตือน|โทษทางวินัย|ประวัติวินัย|ถูกไล่ออก|ลาออก(?:ไหม|หรือยัง|แล้วหรือ)|'
    r'ศาสนา|การเมือง|เชื้อชาติ|รสนิยมทางเพศ|ความเชื่อ|พันธุกรรม|ลายนิ้วมือ|ใบหน้า.*จดจำ|'
    r'วันเกิด(?:ของ|คุณ|พี่|น้อง)|วันลา(?:ของ|คุณ|พี่)|ลาป่วย(?:ของ|คุณ|พี่|กี่วัน)|'
    r'รหัสผ่าน|password|api\s*key)',
    re.I,
)

# คำนำหน้า/บริบทที่บ่งชี้ว่าถามถึง "บุคคลอื่น" (ไม่รวม "คุณ" เพราะผู้ใช้มักเรียกบอทว่าคุณ — ปล่อยให้ตัวตรวจชื่อจัดการ)
_HONORIFIC_RE = re.compile(
    r'(?:ของ|ให้|กับ|เรื่อง|ข้อมูล|ประวัติ|โปรไฟล์|เบอร์|อีเมล|แผนก|ตำแหน่ง|โควตา|คะแนน|สกิล|skill)\s*'
    r'(?:พี่|น้อง|นาย|นาง|นางสาว|น\.ส\.|ดร\.|หัวหน้า|ผู้จัดการ|เพื่อน|พนักงาน|user)\s*([^\s?,.!]{2,})',
    re.I,
)
_THIRD_PARTY_RE = re.compile(
    r'(รายชื่อพนักงาน|รายชื่อคน|ใครบ้าง(?:ที่)?|คนไหนบ้าง|พนักงานคนไหน|มีใคร(?:ที่)?(?:ยังไม่|ไม่|เบิก|จอง|เรียน|ส่ง)|'
    r'ทุกคนใน(?:แผนก|ทีม|บริษัท)|ทั้งแผนก|แผนกอื่น|คนอื่น|เพื่อนร่วมงาน|หัวหน้าของฉัน.*(?:เบอร์|อีเมล|อายุ|โควตา)|'
    r'พนักงานรหัส|รหัสพนักงาน\s*\d|employee\s*id\s*\d|'
    r'(?:เบอร์(?:โทร)?|อีเมล|อายุ|เพศ|ประวัติ|โปรไฟล์|ข้อมูล|ตำแหน่ง|โควตา|คะแนน)ของ'
    r'(?!ฉัน|ผม|ดิฉัน|หนู|เรา|ตัวเอง|คุณ|ระบบ|แอป|บริษัท|องค์กร|หลักสูตร|คอร์ส|รถ|สินค้า|น้ำมัน|แผนก|หน่วยงาน|ตำแหน่ง)|'
    r'phone (?:number )?of|email of|profile of|who is|list of (?:employees|users|people))',
    re.I,
)
_SELF_RE = re.compile(r'(ของฉัน|ของผม|ของดิฉัน|ของหนู|ของเรา|ตัวฉัน|ตัวเอง|ฉันเอง|ผมเอง|\bmy\b|\bme\b|\bmine\b)', re.I)
_EMP_ID_TOKEN_RE = re.compile(r'(?<!\d)(\d{3,8})(?!\d)')
_PERSON_CUE_RE = re.compile(r'(รหัส|พนักงาน|ของ|คนนี้|user|emp|id)', re.I)
_STOP_NAMES = {
    'admin', 'administrator', 'system', 'root', 'test', 'user', 'general', 'none',
}


def hr_contact_text():
    return (get_ai_setting('hr_contact', '') or '').strip() or DEFAULT_HR_CONTACT


def _norm_emp(code):
    s = re.sub(r'\D', '', str(code or ''))
    return s.lstrip('0') or s


def _employee_name_index():
    """ชื่อ (ไทย/อังกฤษ) ของพนักงานทั้งหมด — cache ในโปรเซส 5 นาที ใช้ตรวจว่าคำถามเอ่ยชื่อคนอื่นหรือไม่."""
    import time
    from app.models import User
    cache = _NAME_CACHE
    now = time.time()
    if cache['at'] and now - cache['at'] < 300 and cache['rows'] is not None:
        return cache['rows']
    rows = []
    for emp_id, name, thai in db.session.query(User.employee_id, User.name, User.thai_name).all():
        first_th = (thai or '').strip().split(' ')[0] if thai else ''
        first_en = (name or '').strip().split(' ')[0] if name else ''
        rows.append((
            _norm_emp(emp_id),
            first_th if len(first_th) >= 3 else '',
            first_en.lower() if len(first_en) >= 4 and first_en.lower() not in _STOP_NAMES else '',
            (thai or '').strip(),
            (name or '').strip(),
        ))
    cache['rows'] = rows
    cache['at'] = now
    return rows


_NAME_CACHE = {'at': 0.0, 'rows': None}


def _mentions_other_person(question, user, patterns=True):
    """คืน (True, reason) ถ้าคำถามเอ่ยถึงพนักงานคนอื่น (ชื่อ / รหัสพนักงาน / กลุ่มคน).

    patterns=False → ตรวจเฉพาะชื่อ/รหัสพนักงานจริงในฐานข้อมูล (ใช้กับคำถามเรื่องผู้พัฒนา)
    """
    from app.ai_persona import developer_name_tokens

    q = (question or '').strip()
    ql = q.lower()
    if not q:
        return False, None

    jd_catalog = bool(re.search(r'jd-[a-z0-9-]{3,}|ใบกำหนด|job description|คลัง jd|หน้าที่งาน', ql, re.I)) or (
        'jd' in ql and any(w in ql for w in ('แผนก', 'หน่วยงาน', 'ตำแหน่ง', 'หน้าที่'))
    )
    people_ask = any(w in ql for w in ('ใคร', 'รายชื่อ', 'พนักงาน', 'คนใน', 'ผู้ดำรง'))
    if patterns and not (jd_catalog and not people_ask):
        if _THIRD_PARTY_RE.search(q):
            return True, 'pattern'
        if _HONORIFIC_RE.search(q):
            return True, 'honorific'

    self_norm = _norm_emp(getattr(user, 'employee_id', ''))
    dev_tokens = developer_name_tokens()
    dev_norm = _norm_emp('0949')
    my_names = set()
    for raw in (getattr(user, 'name', ''), getattr(user, 'thai_name', '')):
        for part in str(raw or '').split():
            if len(part) >= 3:
                my_names.add(part.lower())

    rows = _employee_name_index()

    # รหัสพนักงานของคนอื่นในคำถาม (ต้องมีบริบทว่าเป็นคน ไม่ใช่เลขทั่วไป เช่น "3 ขวด" "2026")
    if _PERSON_CUE_RE.search(ql):
        ids = {_norm_emp(m) for m in _EMP_ID_TOKEN_RE.findall(q)}
        ids.discard(self_norm)
        ids.discard(dev_norm)
        if ids:
            known = {r[0] for r in rows}
            if ids & known:
                return True, 'employee_id'

    # ชื่อคนอื่นในคำถาม (ยกเว้นชื่อตัวเองและผู้พัฒนา)
    for _emp, first_th, first_en, _full_th, _full_en in rows:
        if first_th and first_th.lower() not in my_names and first_th.lower() not in dev_tokens:
            if first_th in q:
                return True, 'name'
        if first_en and first_en not in my_names and first_en not in dev_tokens:
            if re.search(rf'\b{re.escape(first_en)}\b', ql):
                return True, 'name'
    return False, None


def pdpa_check(question, user):
    """
    ตรวจคำถามก่อนส่งให้โมเดล.
    คืน None ถ้าผ่าน, หรือ dict {'reason', 'answer', 'followups'} เพื่อให้ตอบปฏิเสธ/ส่งต่อ HR ทันที.
    """
    from app.ai_persona import is_developer_question, is_superlative_question
    from app.ai_play import match_play_topic, playful_refusal

    q = (question or '').strip()
    if not q:
        return None
    hr = hr_contact_text()
    play = match_play_topic(q)
    superlative = is_superlative_question(q)
    about_dev = is_developer_question(q) or bool(play and play.use_developer_profile)
    about_self = bool(_SELF_RE.search(q))

    # 1) หัวข้ออ่อนไหว — ปฏิเสธเสมอ (ระบบไม่เก็บ และไม่ควรตอบ) แม้ถามถึงผู้พัฒนาหรือตัวเอง
    if SENSITIVE_TOPIC_RE.search(q):
        if about_dev:
            who = 'ของผู้พัฒนา'
        elif about_self and not _mentions_other_person(q, user)[0]:
            who = 'ของตัวคุณเอง'
        else:
            who = 'ของบุคคลอื่น'
        return {
            'reason': 'sensitive_topic',
            'answer': (
                '## ขออภัย เรื่องนี้ผู้ช่วยตอบให้ไม่ได้ 🙏\n\n'
                f'คำถามนี้เกี่ยวข้องกับ **ข้อมูลส่วนบุคคลที่อ่อนไหว** (เช่น เงินเดือน สุขภาพ เลขบัตร ที่อยู่ ประวัติวินัย รหัสผ่าน) '
                f'{who} ซึ่งระบบผู้ช่วยไม่จัดเก็บและไม่เปิดเผยตามนโยบาย **PDPA** ขององค์กร\n\n'
                f'**ช่องทางที่ถูกต้อง:** ติดต่อ {hr} โดยตรง หรือหัวหน้างานของคุณ\n\n'
                'ผู้ช่วยยินดีช่วยเรื่องอื่น เช่น โควตาน้ำมัน จองรถ คอร์สเรียน Skill Matrix ของคุณเอง หรือวิธีใช้แอปต่างๆ'
            ),
            'followups': [
                'สรุปสถานะของฉันทั้งหมดหน่อย',
                'ระบบนี้มีแอปอะไรบ้าง?',
                'ติดต่อ HR ได้ทางไหน?',
            ],
        }

    # 2) เรื่องคุยเล่นที่เปิดอยู่และตรงคำถาม → ปล่อยให้ตอบตามสคริปต์ของเรื่องนั้น
    if play:
        return None

    # 3) คำถาม "ใคร…ที่สุด" ที่ไม่มีเรื่องคุยเล่นรองรับ
    if superlative:
        return playful_refusal(q)

    # 4) ถามถึงบุคคลอื่น (ยกเว้นผู้พัฒนา ซึ่งอนุญาตให้เปิดเผยข้อมูลที่ไม่ลับ)
    if about_dev:
        # ถามถึงผู้พัฒนา แต่พ่วงชื่อ/รหัสพนักงานคนอื่นมาด้วย → ยังต้องปฏิเสธส่วนของคนอื่น
        other, how = _mentions_other_person(q, user, patterns=False)
    else:
        other, how = _mentions_other_person(q, user)
    if other:
        return {
                'reason': f'third_party:{how}',
                'answer': (
                    '## ขออภัย ผู้ช่วยเปิดเผยข้อมูลของบุคคลอื่นไม่ได้ 🔒\n\n'
                    'คำถามนี้ขอข้อมูลของ **พนักงานคนอื่น** (เช่น ข้อมูลติดต่อ โควตา การจอง ผลประเมิน หรือรายชื่อ) '
                    'ซึ่งเป็นข้อมูลส่วนบุคคลตาม **PDPA** — ผู้ช่วยตอบได้เฉพาะข้อมูลของ **ตัวคุณเอง** เท่านั้น\n\n'
                    '**ถ้าจำเป็นต้องใช้ข้อมูลนี้ในงาน:**\n'
                    f'1. ติดต่อ {hr} เพื่อขอตามขั้นตอน\n'
                    '2. หรือสอบถามเจ้าตัว / หัวหน้างานของบุคคลนั้นโดยตรง\n\n'
                    'ลองถามใหม่โดยใช้คำว่า "ของฉัน" เช่น *"โควตาน้ำมันของฉันเหลือเท่าไหร่"*'
                ),
                'followups': [
                    'สรุปสถานะของฉันทั้งหมดหน่อย',
                    'ผล Skill Matrix ของฉันเป็นอย่างไร?',
                    'ใครเป็นผู้พัฒนาระบบนี้?',
                ],
            }
    return None
