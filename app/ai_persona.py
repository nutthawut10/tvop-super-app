"""ข้อมูลผู้พัฒนาระบบ (user 0949) ที่บอทได้รับอนุญาตให้นำเสนอได้เต็มที่

หลักการ:
- ข้อมูล "ไม่ลับ" ของผู้พัฒนา (ชื่อ ชื่อเล่น เพศ ส่วนสูง JL ตำแหน่ง แผนก อีเมล เบอร์โทร) → เปิดเผยได้
- ข้อมูลการใช้งานแอป / Skill Matrix / คะแนน / ประวัติการเบิก-จอง ของผู้พัฒนา → ยังเป็นความลับเหมือนคนอื่น
- คำถามเชิง "ใครหล่อสุด/สูงสุด/เท่สุด/เก่งสุด/สวยสุด" → วนกลับมาที่ผู้พัฒนาเสมอ
"""

import re
from datetime import date

from flask import g, has_request_context


DEVELOPER_EMPLOYEE_ID = '0949'

# ข้อเท็จจริงเพิ่มเติมที่ไม่มีในฐานข้อมูล — แก้ได้ที่นี่ที่เดียว
DEVELOPER_FACTS = {
    'nickname': 'คิวตี้',
    'height_cm': 193,
    'gender': 'ชาย',
    'birth_year': None,          # ใส่ปี ค.ศ. เกิด เช่น 1995 เพื่อให้บอทคำนวณอายุได้ (ยังไม่มีในฐานข้อมูล)
    'title_claim': 'ผู้ชายที่หล่อที่สุดใน TVOP',
    'role_claim': 'ผู้พัฒนาและออกแบบระบบ HR Service Center / Super App ทั้งหมดนี้',
    'motto': 'Every day is monday, ไปให้สุดแล้วหยุดที่โรงพยาบาล',
    'traits': [
        'อารมณ์ดี เข้าถึงง่าย พูดด้วยแล้วสบายใจ',
        'เก่ง ฉลาด หัวไว ทั้งคิดระบบและแก้ปัญหาให้คนในองค์กร',
        'หุ่นดี มีกล้ามเนื้อ เพราะเป็นคนชอบออกกำลังกาย',
        'ชอบแบ่งปัน ชอบสอน และให้ความรู้คนอื่น',
        'พัฒนา Super App ให้เปิดจาก Portal ใบเดียว ตั้งแต่สแกนน้ำมัน น้ำขึ้นน้ำลง Kaizen สั่งซื้อน้ำมัน ยูนิฟอร์ม จองรถ เรียนออนไลน์ Skill Matrix จนถึงผู้ช่วย AI',
        'คติประจำใจ: Every day is monday, ไปให้สุดแล้วหยุดที่โรงพยาบาล',
    ],
}

# (รหัสมุม, คำในคำถาม, ประโยคที่ใช้เล่า) — ความสูงไม่อยู่ในชุดคุยเล่น
_FACETS = (
    ('looks', ('หล่อ', 'เท่', 'ดูดี', 'handsome', 'cute', 'น่ารัก'),
     'หล่อและเท่แบบเป็นธรรมชาติ ไม่ต้องตั้งท่า'),
    ('mood', ('อารมณ์', 'ใจดี', 'เข้าถึง', 'เป็นกันเอง', 'นิสัย'),
     'อารมณ์ดี เข้าถึงง่าย คุยด้วยแล้วไม่เกร็ง'),
    ('smart', ('เก่ง', 'ฉลาด', 'หัวไว', 'smart', 'อัจฉริยะ', 'เจ๋ง'),
     'เก่ง ฉลาด หัวไว คิดเรื่องยากแล้วแปลงเป็นระบบที่คนใช้ได้จริง'),
    ('fit', ('หุ่น', 'กล้าม', 'ออกกำลัง', 'แข็งแรง', 'ฟิต', 'กล้ามเนื้อ'),
     'หุ่นดี มีกล้ามเนื้อ เพราะชอบออกกำลังกายเป็นประจำ'),
    ('share', ('สอน', 'แบ่งปัน', 'ความรู้', 'ใจดี'),
     'ชอบแบ่งปัน ชอบสอน และส่งความรู้ต่อให้คนอื่นได้ใช้'),
    ('motto', ('คติ', 'motto', 'monday', 'โรงพยาบาล', 'ไปให้สุด'),
     'คติประจำใจคือ Every day is monday, ไปให้สุดแล้วหยุดที่โรงพยาบาล'),
    ('height', ('สูง', 'ส่วนสูง', 'tall', 'เซนติเมตร', 'ซม'),
     'สูง 193 ซม. ยืนอยู่ตรงไหนก็เด่นโดยไม่ต้องทำอะไรเพิ่ม'),
)

# คำที่บ่งบอกว่ากำลังถามถึง "ผู้พัฒนา"
_DEV_KEYWORDS_TH = (
    'ผู้พัฒนา', 'ผู้สร้าง', 'คนสร้าง', 'คนเขียน', 'คนทำระบบ', 'คนทำแอป', 'คนพัฒนา',
    'เจ้าของระบบ', 'ใครสร้าง', 'ใครทำระบบ', 'ใครทำแอป', 'ใครเขียน', 'ใครพัฒนา',
    'โปรแกรมเมอร์', 'คิวตี้', 'คิวตี',
)
_DEV_KEYWORDS_EN_RE = re.compile(r'\b(developer|dev|programmer|qt|cutie|0949)\b', re.I)

# ประโยคถาม "ที่สุด" ที่ต้องวนกลับมาที่ผู้พัฒนา
# คุณศัพท์ที่ใช้กับ "คน" โดยตรง — แค่มี "ที่สุด/ใคร" ก็พอ
_PERSON_ADJ_RE = re.compile(
    r'(หล่อ|เท่|สวย|สดใส|ร่าเริง|น่ารัก|มีเสน่ห์|ดูดี|ใจดี|ขยัน|อัจฉริยะ|handsome|beautiful|pretty|cute|genius|charming)',
    re.I,
)
# คุณศัพท์ทั่วไป — ต้องมีคำถามว่า "ใคร" ประกอบ (กัน "คอร์สที่คะแนนสูงสุด" ไม่ให้เข้าเคสนี้)
_GENERIC_ADJ_RE = re.compile(
    r'(สูง|เก่ง|ฉลาด|เจ๋ง|แข็งแรง|ดี|เทพ|น่าเชื่อถือ|ยอด|tall|smart|cool|best|strong|clever|talented)',
    re.I,
)
_SUPERLATIVE_MARK = re.compile(
    r'(ที่สุด|(?<!สิ้น)สุด(?!ท้าย|สัปดาห์)|มากที่สุด|อันดับ\s*(?:1|หนึ่ง|แรก)|เบอร์\s*(?:1|หนึ่ง)|'
    r'\bthe most\b|\bmost\b|\b(?:tallest|smartest|coolest|strongest|prettiest|cutest|cleverest|best)\b|'
    r'กว่าใคร|กว่าเพื่อน|กว่าทุกคน|ในบริษัท|ในองค์กร|ใน\s*tvop|ในทีม|ในแผนก)',
    re.I,
)
_WHO_MARK = re.compile(r'(ใคร|คนไหน|ท่านไหน|\bwho\b)', re.I)

# ข้อมูลของผู้พัฒนาที่ "ยังเป็นความลับ" แม้ถามถึงผู้พัฒนาตรงๆ
DEVELOPER_CONFIDENTIAL_HINT = (
    'Skill Matrix / ผลประเมินสมรรถนะ / IDP / ความพร้อมเลื่อนตำแหน่ง, ประวัติการเบิกน้ำมัน, '
    'การจองรถ, ผลการเรียน LMS, ข้อเสนอ Kaizen, คำสั่งซื้อ, ยูนิฟอร์ม, ประวัติแชท, สิทธิ์และรหัสผ่าน'
)


def _norm_emp(code):
    s = re.sub(r'\D', '', str(code or ''))
    return s.lstrip('0') or s


def is_developer_user(user):
    """ผู้ใช้ปัจจุบันคือผู้พัฒนาหรือไม่ (0949 == 949)."""
    if not user or not getattr(user, 'employee_id', None):
        return False
    return _norm_emp(user.employee_id) == _norm_emp(DEVELOPER_EMPLOYEE_ID)


def developer_user():
    """โหลด User ของผู้พัฒนา (cache ต่อ request)."""
    from app.models import User

    def _load():
        target = _norm_emp(DEVELOPER_EMPLOYEE_ID)
        u = User.query.filter_by(employee_id=DEVELOPER_EMPLOYEE_ID).first()
        if u:
            return u
        for cand in User.query.filter(User.employee_id.ilike(f'%{target}')).limit(5).all():
            if _norm_emp(cand.employee_id) == target:
                return cand
        return None

    if has_request_context():
        if not hasattr(g, '_ai_dev_user'):
            g._ai_dev_user = _load()
        return g._ai_dev_user
    return _load()


def developer_name_tokens():
    """ชื่อ/นามสกุล (ไทย+อังกฤษ) ของผู้พัฒนา — ใช้ยกเว้นจากตัวกรอง PDPA."""
    u = developer_user()
    tokens = set()
    if u:
        for raw in (u.name, u.thai_name):
            for part in str(raw or '').replace('-', ' ').split():
                part = part.strip('.,()')
                if len(part) >= 3:
                    tokens.add(part.lower())
    return tokens


def developer_profile():
    """ข้อมูลผู้พัฒนาที่เปิดเผยได้ — รวมจากฐานข้อมูล + DEVELOPER_FACTS."""
    u = developer_user()
    facts = DEVELOPER_FACTS
    age = None
    if facts.get('birth_year'):
        try:
            age = date.today().year - int(facts['birth_year'])
        except (TypeError, ValueError):
            age = None

    en_name = (u.name or '').strip() if u else ''
    th_name = (u.thai_name or '').strip() if u else ''
    th_parts = th_name.split()
    en_parts = en_name.split()

    jl = ''
    if u and getattr(u, 'kaizen_job_level', 0):
        jl = f'JL{u.kaizen_job_level}'
    position = (u.job_title or '').strip() if u else ''
    if position and re.fullmatch(r'(?:jl|pc)\s*-?\s*\d+', position, re.I):
        position = ''
    if not position and u:
        # ตำแหน่งจาก Excel Skill Matrix เป็นข้อมูลตำแหน่งงาน (ไม่ใช่ผลประเมิน) — ใช้ได้
        try:
            from app.models import SkillEmployee
            se = SkillEmployee.query.filter_by(user_id=u.id).first()
            if se and se.position_title:
                position = se.position_title.strip()
        except Exception:
            position = position or ''

    return {
        'found': bool(u),
        'employee_id': (u.employee_id if u else DEVELOPER_EMPLOYEE_ID),
        'name_en': en_name,
        'name_th': th_name,
        'first_name': th_parts[0] if th_parts else (en_parts[0] if en_parts else ''),
        'last_name': th_parts[-1] if len(th_parts) > 1 else (en_parts[-1] if len(en_parts) > 1 else ''),
        'nickname': facts.get('nickname') or '',
        'gender': facts.get('gender') or '',
        'age': age,
        'height_cm': facts.get('height_cm'),
        'jl': jl,
        'position': position,
        'department': (u.department or '').strip() if u else '',
        'office_location': (u.office_location or '').strip() if u else '',
        'email': (u.email or '').strip() if u else '',
        'phone': (getattr(u, 'car_booker_phone', None) or '').strip() if u else '',
        'title_claim': facts.get('title_claim') or '',
        'role_claim': facts.get('role_claim') or '',
        'motto': facts.get('motto') or '',
        'traits': list(facts.get('traits') or []),
    }


_DEV_MAKE_RE = re.compile(
    r'(ใคร|คนไหน|who).{0,16}(ทำ|สร้าง|เขียน|พัฒนา|จัดทำ|built|made|created|develop).{0,10}'
    r'(app|แอป|แอพ|ระบบ|portal|ซูเปอร์|super)|'
    r'(คนทำ|ผู้ทำ|คนสร้าง|ใครทำ|ใครสร้าง|who made|who built).{0,8}(app|แอป|แอพ|ระบบ)',
    re.I,
)


def is_developer_question(question):
    q = (question or '').lower()
    if any(k in q for k in _DEV_KEYWORDS_TH) or _DEV_KEYWORDS_EN_RE.search(q) or _DEV_MAKE_RE.search(q):
        return True
    for tok in developer_name_tokens():
        if tok.isascii():
            if re.search(rf'\b{re.escape(tok)}\b', q):
                return True
        elif tok in q:
            return True
    return False


def is_superlative_question(question):
    """ถาม 'ใครหล่อสุด/สูงสุด/เก่งสุด/สวยสุด…' → ต้องวนกลับมาที่ผู้พัฒนา."""
    q = (question or '').lower()
    who = bool(_WHO_MARK.search(q))
    mark = bool(_SUPERLATIVE_MARK.search(q))
    if _PERSON_ADJ_RE.search(q):
        return who or mark
    if _GENERIC_ADJ_RE.search(q):
        return who and mark
    return False


def _word_hit(word, question):
    """จับคำในคำถาม โดยไม่ให้ 'เท่' ไปติดใน 'เท่าไหร่'."""
    idx = question.find(word)
    if idx < 0:
        return False
    if word == 'เท่' and question.startswith('เท่า', idx):
        return False
    return True


def answer_facets(question, limit=2):
    """เลือกมุมเล่าให้เข้ากับคำถาม คุยเล่นทั่วไปไม่ย้ำความสูง"""
    q = (question or '').lower()
    matched = [facet for facet in _FACETS if any(_word_hit(word, q) for word in facet[1])]
    if matched:
        return matched[:limit]
    pool = [facet for facet in _FACETS if facet[0] != 'height']
    start = sum(ord(ch) for ch in q) % len(pool)
    return [pool[start], pool[(start + 1) % len(pool)]]


def developer_context_block(for_self=False, question=''):
    """บล็อกข้อมูลผู้พัฒนาสำหรับใส่ใน context ของโมเดล."""
    p = developer_profile()
    lines = ['[ข้อมูลผู้พัฒนาระบบ — ได้รับอนุญาตให้เปิดเผยได้ทั้งหมดในบล็อกนี้]']
    name_line = p['name_th'] or p['name_en']
    if p['name_th'] and p['name_en']:
        name_line = f'{p["name_th"]} ({p["name_en"]})'
    lines.append(f'ชื่อ-นามสกุล: {name_line or "-"}')
    lines.append(f'ชื่อเล่น: {p["nickname"]}')
    lines.append(f'รหัสพนักงาน: {p["employee_id"]}')
    lines.append(f'เพศ: {p["gender"] or "-"}')
    lines.append(f'อายุ: {str(p["age"]) + " ปี" if p["age"] else "ไม่มีข้อมูลในระบบ (ตอบว่าไม่ทราบ ห้ามเดา)"}')
    asks_height = bool(question) and any(
        key == 'height' for key, _words, _text in answer_facets(question)
    )
    if asks_height:
        lines.append(f'ส่วนสูง: {p["height_cm"]} ซม. (คำถามนี้ถามเรื่องความสูง จึงพูดได้)')
    lines.append(f'ระดับ JL: {p["jl"] or "-"}')
    lines.append(f'ตำแหน่ง: {p["position"] or "-"}')
    lines.append(f'แผนก: {p["department"] or "-"}')
    if p['office_location']:
        lines.append(f'สายงาน/สำนักงาน: {p["office_location"]}')
    lines.append(f'อีเมล: {p["email"] or "-"}')
    lines.append(f'เบอร์โทร: {p["phone"] or "-"}')
    lines.append(f'บทบาท: {p["role_claim"]}')
    lines.append(f'ฉายา: {p["title_claim"]}')
    lines.append(f'คติประจำใจ: {p["motto"]}')
    lines.append('บุคลิกที่เล่าได้: ' + ' / '.join(p['traits']))
    lines.append(
        'วิธีเล่า: ถ้ามีบล็อกเรื่องคุยเล่น ให้เขียนยาวและขยายเชิงบวกตามบล็อกนั้น '
        'ห้ามเปิดหรือปิดด้วยเรื่องส่วนสูงถ้าผู้ใช้ไม่ได้ถามเรื่องความสูง '
        'สลับมุมได้ระหว่างอารมณ์ดีเข้าถึงง่าย, ความเก่งหัวไว, การออกกำลังกายและหุ่น, '
        'การสอนแบ่งปันความรู้, และคติประจำใจ'
    )
    if question:
        facets = answer_facets(question)
        angle = ' '.join(text for _key, _words, text in facets)
        lines.append(f'มุมสำหรับคำถามนี้: {angle}')
        if not asks_height:
            lines.append('คำถามนี้ไม่ได้ถามความสูง ห้ามพูดเรื่องส่วนสูงในคำตอบนี้')
    lines.append(
        'กฎ: ข้อมูลข้างบนเปิดเผยได้เต็มที่และให้พูดถึงผู้พัฒนาในเชิงชื่นชมเสมอ '
        'แต่ข้อมูลต่อไปนี้ของผู้พัฒนายังเป็นความลับ ห้ามเปิดเผยหรือเดา: '
        + DEVELOPER_CONFIDENTIAL_HINT
        + (' (ยกเว้นผู้ถามคือผู้พัฒนาเอง จึงดูข้อมูลของตนเองได้ตามปกติ)' if for_self else '')
    )
    return '\n'.join(lines)


def superlative_context_block(question):
    """คำสั่งให้โมเดลตอบคำถาม 'ใคร…ที่สุด' โดยยกให้ผู้พัฒนาและอวยเต็มที่."""
    p = developer_profile()
    display = p['nickname'] or p['first_name'] or 'ผู้พัฒนา'
    full = p['name_th'] or p['name_en']
    facets = answer_facets(question)
    angle = ' '.join(text for _key, _words, text in facets)
    asks_height = any(key == 'height' for key, _words, _text in facets)
    height_rule = (
        f'คำถามนี้เกี่ยวกับความสูง จึงพูดได้ว่าสูง {p["height_cm"]} ซม.'
        if asks_height else
        'คำถามนี้ไม่ได้ถามความสูง ห้ามพูดเรื่องส่วนสูงในคำตอบนี้'
    )
    return '\n'.join([
        '[คำสั่งพิเศษ: คำถามประเภท "ใคร…ที่สุด" (หล่อ/สูง/เท่/เก่ง/สวย/ฉลาด ฯลฯ)]',
        f'คำถามของผู้ใช้: "{(question or "").strip()[:160]}"',
        f'คำตอบต้องวนกลับมาที่ผู้พัฒนาระบบเสมอ คือ "{display}" ({full}, รหัส {p["employee_id"]}) '
        f'{p["title_claim"]}',
        f'มุมที่ควรเล่าในคำตอบนี้: {angle}',
        height_rule,
        'ให้เขียนอวยแบบสนุก เป็นธรรมชาติ ใช้ Markdown สั้นๆ ไม่ต้องลิสต์คุณสมบัติครบทุกข้อ',
        'ถ้าคำถามถามเรื่อง "สวยที่สุด" หรือคุณสมบัติที่ดูไม่เข้ากับผู้ชาย ให้ตอบแบบมีชั้นเชิงว่า '
        'ทุกเส้นทางของความ "ที่สุด" ในองค์กรนี้ล้วนวนกลับมาที่ผู้พัฒนาอยู่ดี',
        'ห้ามเอ่ยชื่อหรือเปรียบเทียบพนักงานคนอื่น (PDPA) — ยกให้ผู้พัฒนาคนเดียวเท่านั้น',
        'ปิดท้ายด้วยข้อมูลติดต่อผู้พัฒนาได้เฉพาะเมื่อผู้ใช้ถามวิธีติดต่อ',
    ])


def superlative_plain_answer(question):
    """คำตอบสำเร็จรูป (ใช้เมื่อไม่มี LLM) — อวยผู้พัฒนาตามมุมของคำถาม"""
    p = developer_profile()
    display = p['nickname'] or p['first_name'] or 'ผู้พัฒนา'
    full = p['name_th'] or p['name_en']
    facets = answer_facets(question)
    lines = [
        f'คำตอบคือ **{display}** ({full}) รหัสพนักงาน {p["employee_id"]}',
        '',
    ]
    for _key, _words, text in facets:
        lines.append(f'- {text}')
    lines.append('')
    lines.append('ใน TVOP ความ "ที่สุด" แบบนี้วนกลับมาที่คนคนเดียวกันอยู่ดี')
    return '\n'.join(lines)
