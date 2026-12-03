"""ตัวเลขและกฎของระบบรับสมัคร คำนวณจากข้อมูลจริงในฐานข้อมูล"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from app.models import get_setting
from app.recruit_models import RecruitActivity

STAGES = [
    ('new', 'ใหม่'),
    ('screening', 'คัดกรอง'),
    ('shortlisted', 'คัดเลือก'),
    ('interview', 'สัมภาษณ์'),
    ('offer', 'เสนอจ้าง'),
    ('hired', 'รับเข้าทำงาน'),
]
STAGE_KEYS = [key for key, _label in STAGES]
STAGE_LABEL = dict(STAGES)
STAGE_LABEL.update({'talent_pool': 'Talent Pool', 'rejected': 'ไม่ผ่าน'})
STAGE_ORDER = {
    'new': 0,
    'screening': 1,
    'shortlisted': 2,
    'interview': 3,
    'offer': 4,
    'hired': 5,
    'talent_pool': 1,
    'rejected': 1,
}
POST_HEADS = ('ภาพรวม', 'หน้าที่', 'คุณสมบัติ', 'สวัสดิการ')
SOURCES = ['JobThai', 'JobsDB', 'Referral', 'Website']
SOURCE_COLORS = {
    'JobThai': '#0f3d32',
    'JobsDB': '#1f7a4d',
    'Referral': '#2b9348',
    'Website': '#c49a3a',
}


def posting_parts(text):
    """แยกประกาศเป็น 4 ส่วน ข้อความเดิมที่ไม่มีหัวข้อจะอยู่ที่ภาพรวมทั้งก้อน"""
    raw = (text or '').replace('\r\n', '\n').strip()
    buckets = {head: [] for head in POST_HEADS}
    current = None
    found = False
    for line in raw.split('\n'):
        head = line.strip()
        if head in POST_HEADS:
            current = head
            found = True
            continue
        if current:
            buckets[current].append(line)
    if not found:
        return {
            'structured': False,
            'ภาพรวม': raw, 'หน้าที่': '', 'คุณสมบัติ': '', 'สวัสดิการ': '',
            'sections': [('ภาพรวม', raw)] if raw else [],
        }
    result = {'structured': True}
    sections = []
    for head in POST_HEADS:
        body = '\n'.join(buckets[head]).strip()
        result[head] = body
        if body:
            sections.append((head, body))
    result['sections'] = sections
    return result


def posting_blurb(text, limit=140):
    """สกัดข้อความสรุปสั้น 1-2 บรรทัดสำหรับแสดงบน Card รายการตำแหน่ง โดยตัดส่วน KRA และ Bullet ออก"""
    parts = posting_parts(text)
    source = (parts.get('ภาพรวม') or text or '').strip()
    lines = []
    for line in source.split('\n'):
        s = line.strip()
        if not s:
            continue
        if any(k in s for k in ('KRA', 'ผลลัพธ์หลัก', 'Key Result Areas')) or s.startswith('•') or s.startswith('-') or s.startswith('*'):
            break
        lines.append(s)
    blurb = ' '.join(lines).strip()
    if len(blurb) > limit:
        cut = blurb[:limit].rsplit(' ', 1)[0]
        return (cut or blurb[:limit]) + '...'
    return blurb


def compose_posting(overview, duties, requirements, benefits):
    chunks = []
    for head, body in (
        ('ภาพรวม', overview), ('หน้าที่', duties), ('คุณสมบัติ', requirements), ('สวัสดิการ', benefits),
    ):
        body = (body or '').strip()
        if body:
            chunks.append(f'{head}\n{body}')
    return '\n\n'.join(chunks)


def parse_posting_sections(text):
    """แปลงประกาศรับสมัครงานเป็นโครงสร้างข้อมูลสำหรับหน้าแสดงประกาศสาธารณะ (Careers / Public Apply)"""
    parts = posting_parts(text)
    if not parts.get('structured'):
        return None

    parsed = []
    section_meta = {
        'ภาพรวม': ('overview', 'ภาพรวมและบทบาทหน้าที่ (Role Purpose & KRA)', 'fa-bullseye', '#10b981'),
        'หน้าที่': ('duties', 'หน้าที่และความรับผิดชอบหลัก (Key Responsibilities)', 'fa-list-check', '#0ea5e9'),
        'คุณสมบัติ': ('requirements', 'คุณสมบัติและสมรรถนะที่ต้องการ (Qualifications & Skills)', 'fa-user-graduate', '#8b5cf6'),
        'สวัสดิการ': ('benefits', 'สวัสดิการ & สิทธิประโยชน์ (Benefits & Perks)', 'fa-gift', '#f59e0b'),
    }

    for label, body in parts.get('sections', []):
        if not body or not body.strip():
            continue
        key, title, icon, color = section_meta.get(label, ('misc', label, 'fa-circle-info', '#64748b'))
        raw_lines = [ln.strip() for ln in body.split('\n')]

        if label == 'ภาพรวม':
            purpose_lines = []
            kra_items = []
            is_kra = False
            for ln in raw_lines:
                if not ln:
                    continue
                if any(k in ln for k in ('KRA', 'ผลลัพธ์หลัก', 'Key Result Areas')):
                    is_kra = True
                    continue
                clean = re.sub(r'^[\•\-\*\d+\.]\s*', '', ln).strip()
                if not clean:
                    continue
                if is_kra:
                    kra_items.append(clean)
                else:
                    purpose_lines.append(clean)
            parsed.append({
                'key': key,
                'title': title,
                'icon': icon,
                'color': color,
                'purpose': ' '.join(purpose_lines),
                'kra_items': kra_items,
            })

        elif label == 'หน้าที่':
            duties = []
            for ln in raw_lines:
                clean = re.sub(r'^[\•\-\*\d+\.]\s*', '', ln).strip()
                if not clean:
                    continue
                if ':' in clean:
                    parts_c = clean.split(':', 1)
                    d_title = parts_c[0].strip()
                    d_desc = parts_c[1].strip()
                else:
                    d_title = ''
                    d_desc = clean
                duties.append({'title': d_title, 'desc': d_desc})
            parsed.append({
                'key': key,
                'title': title,
                'icon': icon,
                'color': color,
                'rows': duties,
            })

        elif label == 'คุณสมบัติ':
            reqs = []
            for ln in raw_lines:
                clean = re.sub(r'^[\•\-\*\d+\.]\s*', '', ln).strip()
                if not clean:
                    continue
                lbl = ''
                val = clean
                if ':' in clean:
                    parts_c = clean.split(':', 1)
                    lbl = parts_c[0].strip()
                    val = parts_c[1].strip()

                r_icon = 'fa-check'
                tags = []
                is_tags = False
                if 'วุฒิ' in lbl:
                    r_icon = 'fa-graduation-cap'
                elif 'ประสบการณ์' in lbl:
                    r_icon = 'fa-briefcase'
                elif 'ประกาศนียบัตร' in lbl or 'ใบอนุญาต' in lbl:
                    r_icon = 'fa-certificate'
                elif 'ภาษา' in lbl:
                    r_icon = 'fa-language'
                elif 'สมรรถนะ' in lbl or 'Skill Matrix' in lbl:
                    r_icon = 'fa-layer-group'
                    is_tags = True
                    tags = [t.strip() for t in re.split(r'[,،;]', val) if t.strip()]
                elif 'ผู้นำ' in lbl or 'Leadership' in lbl or 'คุณลักษณะ' in lbl:
                    r_icon = 'fa-award'
                    is_tags = True
                    tags = [t.strip() for t in re.split(r'[,،;]', val) if t.strip()]

                reqs.append({
                    'label': lbl,
                    'value': val,
                    'icon': r_icon,
                    'is_tags': is_tags,
                    'tags': tags,
                })
            parsed.append({
                'key': key,
                'title': title,
                'icon': icon,
                'color': color,
                'rows': reqs,
            })

        elif label == 'สวัสดิการ':
            benefits = []
            for ln in raw_lines:
                clean = re.sub(r'^[\•\-\*\d+\.]\s*', '', ln).strip()
                if not clean:
                    continue
                b_icon = 'fa-circle-check'
                if any(w in clean for w in ('กองทุน', 'เงิน', 'ค่าตอบแทน')):
                    b_icon = 'fa-piggy-bank'
                elif any(w in clean for w in ('รักษา', 'ประกัน', 'สุขภาพ')):
                    b_icon = 'fa-shield-heart'
                elif 'โบนัส' in clean:
                    b_icon = 'fa-chart-line'
                elif any(w in clean for w in ('ฟอร์ม', 'PPE', 'ความปลอดภัย', 'อุปกรณ์')):
                    b_icon = 'fa-shield-halved'
                elif any(w in clean for w in ('อบรม', 'LMS', 'IDP', 'พัฒนา')):
                    b_icon = 'fa-graduation-cap'
                benefits.append({'text': clean, 'icon': b_icon})
            parsed.append({
                'key': key,
                'title': title,
                'icon': icon,
                'color': color,
                'rows': benefits,
            })

    return parsed


def question_slots(text):
    rows = []
    for line in (text or '').replace('\r\n', '\n').split('\n'):
        line = re.sub(r'^\d+[\.\)\-]\s*', '', line.strip())
        if line:
            rows.append(line)
    rows = rows[:6]
    return rows + [''] * (6 - len(rows))


def compose_questions(values):
    return '\n'.join(line.strip() for line in values if line and line.strip())


def sla_days():
    try:
        return max(1, int(get_setting('recruit_sla_days', '7') or 7))
    except (TypeError, ValueError):
        return 7


def offer_valid_days():
    try:
        return max(3, min(60, int(get_setting('recruit_offer_days', '14') or 14)))
    except (TypeError, ValueError):
        return 14


def company_name():
    return (get_setting('recruit_company_name', 'TVOP') or 'TVOP').strip() or 'TVOP'


def greeting_text(now=None):
    now = now or datetime.now()
    hour = now.hour
    if hour < 12:
        return 'สวัสดีตอนเช้า'
    if hour < 17:
        return 'สวัสดีตอนบ่าย'
    return 'สวัสดีตอนเย็น'


def initials(name):
    parts = [p for p in (name or '').replace('.', ' ').split() if p]
    if not parts:
        return '•'
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()


def money(value):
    return f'฿{int(value or 0):,}'


def hired_count(req, candidates=None):
    rows = candidates if candidates is not None else (req.candidates or [])
    return sum(1 for c in rows if c.stage == 'hired' and c.requisition_id == req.id)


def profile_extra_text(obj):
    """ข้อความจากช่องที่แยกเก็บ ใช้จับคู่ตำแหน่งและค้นหา"""
    names = (
        'achievements', 'major', 'degree', 'university', 'certificate',
        'previous_title', 'previous_company', 'employment_period',
    )

    def pick(name):
        if isinstance(obj, dict):
            return obj.get(name) or ''
        return getattr(obj, name, None) or ''

    return ' '.join(str(pick(name)).strip() for name in names if str(pick(name) or '').strip())


_WORD_RE = re.compile(r'[a-z0-9ก-๙]{2,}', re.I)
_STOP_WORDS = {
    'และ', 'หรือ', 'ที่', 'ของ', 'ใน', 'การ', 'เป็น', 'ได้', 'นี้', 'นั้น', 'กับ', 'เพื่อ', 'จาก',
    'งาน', 'ด้าน', 'ตาม', 'รวม', 'ถึง', 'โดย', 'อย่าง', 'ด้วย', 'ทาง',
    'the', 'and', 'for', 'with', 'from', 'this', 'that', 'job', 'work',
}

DEFAULT_REQ_JD_MAP = {
    'REQ-2026-001': 'JD-FAC-PROD-022',
    'REQ-2026-002': 'JD-FIN-ACF-016',
    'REQ-2026-003': 'JD-DIR-HR-006',
    'REQ-2026-004': 'JD-FAC-UOT-010',
    'REQ-2026-005': 'JD-DIR-HR-010',
    'REQ-2026-006': 'JD-SCM-SCM-014',
    'REQ-2026-007': 'JD-BIN-RDQA-008',
    'REQ-2026-008': 'JD-FAC-ENG-036',
}

_TITLE_JD_FALLBACK = {
    'production engineer': 'JD-FAC-PROD-022',
    'cost accountant': 'JD-FIN-ACF-016',
    'safety manager': 'JD-DIR-HR-006',
    'electrical technician': 'JD-FAC-UOT-010',
    'employer branding officer': 'JD-DIR-HR-010',
    'warehouse supervisor': 'JD-SCM-SCM-014',
    'qc inspector': 'JD-BIN-RDQA-008',
    'maintenance technician': 'JD-FAC-ENG-036',
}

_DOMAIN_SYNONYMS = {
    'production': 'การผลิต ไลน์ผลิต กลั่น บรรจุ สกัด oee lean plc process manufacturing วิศวกร',
    'engineer': 'วิศวกร วิศวกรรม engineering เทคนิคการผลิต process industrial mechanical',
    'cost': 'ต้นทุน บัญชีต้นทุน costing management accounting ปิดงบ งบการเงิน',
    'accountant': 'บัญชี การเงิน accounting finance erp excel vat บช.บ',
    'safety': 'ความปลอดภัย จป จป.วิชาชีพ อาชีวอนามัย she iso 45001 incident loto',
    'electrical': 'ไฟฟ้า ช่างไฟฟ้า ตู้คอนโทรล plc motor panel high voltage',
    'technician': 'ช่าง ช่างเทคนิค ซ่อมบำรุง ปวส เครื่องกล ไฟฟ้า pm maintenance',
    'maintenance': 'ซ่อมบำรุง บำรุงรักษา เครื่องกล เชื่อม กลึง bearing welding pm',
    'employer': 'พนักงานสัมพันธ์ ประชาสัมพันธ์ สื่อสารองค์กร hr branding content social',
    'branding': 'ประชาสัมพันธ์ สื่อสาร การตลาด คอนเทนต์ แคมเปญ नศ.บ tiktok design copy linkedin',
    'warehouse': 'คลัง คลังสินค้า คลังวัตถุดิบ ซัพพลายเชน โลจิสติกส์ wms forklift 5s dispatch storage',
    'qc': 'ควบคุมคุณภาพ ประกันคุณภาพ วิเคราะห์ ห้องปฏิบัติการ สุ่มตรวจ iso 9001 sampling lab เคมี วิทยาศาสตร์',
}


def _words(text):
    return {word.lower() for word in _WORD_RE.findall(text or '') if len(word) >= 2} - _STOP_WORDS


def _expand_domain_words(text):
    base = _words(text)
    lower = (text or '').lower()
    extra = set()
    for key, syns in _DOMAIN_SYNONYMS.items():
        if key in lower or any(w in base for w in _words(syns)):
            extra |= _words(syns)
    return base | extra


def _clip_pct(value):
    return max(0, min(100, int(round(value))))


def resolve_req_jd(req):
    """ค้นหา SkillJD ที่ผูกกับใบขออัตรา (RecruitRequisition) จาก jd_code หรือชื่อตำแหน่ง"""
    if not req:
        return None
    if hasattr(req, '_skill_jd_cache'):
        return req._skill_jd_cache
    try:
        from app.models import SkillJD
        code = (getattr(req, 'jd_code', None) or '').strip()
        if not code:
            req_no = (getattr(req, 'req_no', None) or '').strip()
            title_lower = (getattr(req, 'title', None) or '').strip().lower()
            code = DEFAULT_REQ_JD_MAP.get(req_no) or _TITLE_JD_FALLBACK.get(title_lower) or ''
        jd = SkillJD.query.filter_by(jd_code=code).first() if code else None
        if not jd and getattr(req, 'title', None):
            title = req.title.strip()
            jd = SkillJD.query.filter(
                (SkillJD.position.ilike(f'%{title}%')) | (SkillJD.source_titles.ilike(f'%{title}%'))
            ).first()
        req._skill_jd_cache = jd
        return jd
    except Exception:
        return None


def _jd_corpus(req, jd=None):
    """รวมข้อความและคำสำคัญจากทั้ง RecruitRequisition และ SkillJD + SkillJDRequirement"""
    if not req and not jd:
        return set(), ''
    if jd is None and req is not None:
        jd = resolve_req_jd(req)
    parts = []
    if req:
        parts.extend([
            getattr(req, 'title', '') or '',
            getattr(req, 'description', '') or '',
            getattr(req, 'department', '') or '',
        ])
    if jd:
        parts.extend([
            jd.jd_code or '',
            jd.position or '',
            jd.source_titles or '',
            jd.department or '',
            jd.function_name or '',
            jd.role_purpose or '',
            jd.key_duties or '',
            jd.kra or '',
            jd.education or '',
            jd.certificate or '',
            jd.experience or '',
            jd.core_text or '',
            jd.leadership_text or '',
            jd.functional_text or '',
        ])
        for req_row in (jd.requirements or []):
            if req_row.competency:
                parts.append(req_row.competency.name or '')
            if req_row.expected_behavior:
                parts.append(req_row.expected_behavior)
    blob = ' '.join(p for p in parts if p).lower()
    words = _expand_domain_words(blob)
    return words, blob


def jd_posting_from_skill_jd(jd):
    """แปลงข้อมูลจาก SkillJD และ SkillJDRequirement เป็นโครงร่างประกาศรับสมัครและคำถามสัมภาษณ์ 6 ข้อเชิงลึกตามสมรรถนะ"""
    if not jd:
        return None

    def _clean_lines(raw, limit=8):
        lines = []
        for ln in (raw or '').replace('\r\n', '\n').split('\n'):
            ln = re.sub(r'^[\d\.\)\-\•\*\s]+', '', ln.strip()).strip()
            if ln:
                lines.append(ln)
        return lines[:limit]

    def _extract_topic(task_text):
        if not task_text:
            return ''
        m = re.search(r'ด้าน\s+([^:]+?)(?::|$)', task_text)
        if m:
            return m.group(1).strip()
        if ':' in task_text:
            return task_text.split(':')[0].strip()
        if 'พร้อม' in task_text:
            return task_text.split('พร้อม')[0].strip()[:50]
        return task_text[:45].strip()

    overview_parts = []
    if jd.role_purpose:
        overview_parts.append(jd.role_purpose.strip())
    else:
        overview_parts.append(f'บริหารจัดการและปฏิบัติงานในตำแหน่ง {jd.position} สังกัด {jd.department or jd.function_name or "TVOP"} ({jd.jl_uc or ""})')

    if jd.kra:
        clean_kra = _clean_lines(jd.kra, 6)
        if clean_kra:
            kra_bullets = '\n'.join(f'• {k}' for k in clean_kra)
            overview_parts.append(f'เป้าหมายและผลลัพธ์หลัก (Key Result Areas - KRA):\n{kra_bullets}')
    overview = '\n\n'.join(overview_parts)

    duty_raw_lines = _clean_lines(jd.key_duties, 8)
    duty_formatted = []
    for line in duty_raw_lines:
        line_clean = re.sub(r'\s+', ' ', line).strip()
        if line_clean:
            duty_formatted.append(f'• {line_clean}')
    duties = '\n\n'.join(duty_formatted) if duty_formatted else (jd.key_duties or '').strip()

    req_lines = []
    if jd.education:
        req_lines.append(f'• วุฒิการศึกษา: {jd.education.strip()}')
    if jd.experience:
        req_lines.append(f'• ประสบการณ์ทำงาน: {jd.experience.strip()}')
    if jd.certificate and jd.certificate.strip() not in ('-', '—'):
        req_lines.append(f'• ประกาศนียบัตร / ใบอนุญาต: {jd.certificate.strip()}')
    if jd.language and jd.language.strip() not in ('-', '—'):
        req_lines.append(f'• ภาษา: {jd.language.strip()}')
    func_comps = [
        f'{r.competency.name} (L{r.required_level})'
        for r in (jd.requirements or [])
        if r.competency and r.competency.category == 'Functional'
    ]
    if func_comps:
        req_lines.append('• สมรรถนะเฉพาะสายงาน (Skill Matrix Functional):\n  ' + ', '.join(func_comps[:5]))
    core_comps = [
        f'{r.competency.name.split("(")[0].strip()}'
        for r in (jd.requirements or [])
        if r.competency and r.competency.category in ('Core', 'Leadership', 'Professional/Specialist')
    ]
    if core_comps:
        req_lines.append('• สมรรถนะความเป็นผู้นำและคุณลักษณะ (Leadership / Core):\n  ' + ', '.join(core_comps[:4]))
    requirements = '\n\n'.join(req_lines)

    benefits = '\n'.join([
        '• กองทุนสำรองเลี้ยงชีพ และประกันสังคม',
        '• ค่ารักษาพยาบาล ประกันอุบัติเหตุกลุ่ม และตรวจสุขภาพประจำปี',
        '• โบนัสตามผลประกอบการและผลการประเมินสมรรถนะ (Skill Matrix)',
        '• ชุดยูนิฟอร์มประจำปี และอุปกรณ์ความปลอดภัยตามมาตรฐาน PPE',
        '• สิทธิการเข้าอบรมพัฒนาทักษะ (TVOP LMS) และแผนพัฒนาตนเองรายบุคคล (IDP)',
    ])

    func_reqs = [r for r in (jd.requirements or []) if r.competency and r.competency.category == 'Functional']
    lead_reqs = [r for r in (jd.requirements or []) if r.competency and r.competency.category in ('Leadership', 'Professional/Specialist')]
    core_reqs = [r for r in (jd.requirements or []) if r.competency and r.competency.category == 'Core']

    questions = []

    # Q1: ประสบการณ์งานหลักและความสำเร็จ
    if duty_raw_lines:
        topic1 = _extract_topic(duty_raw_lines[0])
        questions.append(f'[งานหลัก · {topic1}] เล่าประสบการณ์จริงในการบริหาร/ปฏิบัติงานด้านนี้ และผลลัพธ์เชิงรูปธรรมหรือตัวเลขที่คุณเคยสร้างได้')
    else:
        questions.append(f'[งานหลัก · {jd.position}] เล่าประสบการณ์ทำงานล่าสุดที่ตรงกับความรับผิดชอบของตำแหน่งนี้มากที่สุด')

    # Q2: สมรรถนะเฉพาะทางด้านเทคนิค (Functional Competency 1)
    if func_reqs:
        f1 = func_reqs[0]
        cname = f1.competency.name.split('(')[0].strip()
        questions.append(f'[{cname} · เกณฑ์ L{f1.required_level}] ยกตัวอย่างสถานการณ์จริงที่ต้องใช้ทักษะนี้แก้ไขปัญหาที่ซับซ้อนหน้างาน และวิธีที่คุณจัดการจนสำเร็จ')
    elif len(duty_raw_lines) > 1:
        topic2 = _extract_topic(duty_raw_lines[1])
        questions.append(f'[{topic2}] เล่าขั้นตอนการทำงาน เครื่องมือ หรือเทคนิคสำคัญที่คุณใช้ในการปฏิบัติงานด้านนี้')
    else:
        questions.append(f'[ทักษะเทคนิค] เล่าโครงการหรือผลงานทางเทคนิคที่คุณภูมิใจที่สุดในสายงานนี้')

    # Q3: สมรรถนะเฉพาะทางด้านเทคนิค (Functional Competency 2) หรือ การลงมือทำใน 30-60 วันแรก
    if len(func_reqs) > 1:
        f2 = func_reqs[1]
        cname2 = f2.competency.name.split('(')[0].strip()
        questions.append(f'[{cname2} · เกณฑ์ L{f2.required_level}] หากต้องนำสมรรถนะนี้มาประยุกต์ใช้ในการขับเคลื่อนงานที่ TVOP ในช่วง 30-60 วันแรก คุณจะวางแผนลงมือทำอย่างไร?')
    elif len(duty_raw_lines) > 2:
        topic3 = _extract_topic(duty_raw_lines[2])
        questions.append(f'[{topic3}] เมื่อเผชิญข้อจำกัดด้านเวลาหรือทรัพยากร คุณมีแนวทางจัดลำดับความสำคัญและส่งมอบงานด้านนี้อย่างไร?')
    else:
        questions.append(f'[แผนการเริ่มงาน] หากเข้ามาเริ่มงานใน 30 วันแรก คุณจะเริ่มเรียนรู้งานและวางแผนสร้าง Quick Win อย่างไร?')

    # Q4: ความเป็นผู้นำ การตัดสินใจ หรือการประสานงาน (Leadership / Core)
    if lead_reqs:
        l1 = lead_reqs[0]
        lname = l1.competency.name.split('(')[0].strip()
        questions.append(f'[{lname} · ภาวะผู้นำ] ยกตัวอย่างเหตุการณ์ที่คุณต้องนำทีม ประสานงานข้ามฝ่าย หรือตัดสินใจภายใต้สภาวะกดดัน')
    elif core_reqs:
        c1 = core_reqs[0]
        cname = c1.competency.name.split('(')[0].strip()
        questions.append(f'[{cname} · คุณลักษณะการทำงาน] เล่าสถานการณ์ที่คุณสะท้อนสมรรถนะนี้ในการปรับปรุงกระบวนการหรือแก้ปัญหาในองค์กรเดิม')
    else:
        questions.append(f'[การทำงานร่วมกัน] ยกตัวอย่างการทำงานข้ามแผนกที่มีมุมมองขัดแย้งกัน คุณสื่อสารและสร้างข้อตกลงร่วมอย่างไร?')

    # Q5: การควบคุมคุณภาพ ความเสี่ยง และตัวชี้วัดความสำเร็จ (KRA / Quality)
    clean_kra = _clean_lines(jd.kra, 4) if jd.kra else []
    if clean_kra:
        kra_sample = clean_kra[0].split('·')[0].strip()
        questions.append(f'[การควบคุมผลงาน & KRA] สำหรับเป้าหมาย "{kra_sample}" คุณมีแนวทางติดตามผล ป้องกันความเสี่ยง และยกระดับมาตรฐานอย่างไร?')
    elif len(duty_raw_lines) > 1:
        topic_last = _extract_topic(duty_raw_lines[-1])
        questions.append(f'[การควบคุมคุณภาพ & ความปลอดภัย] ในงานด้าน "{topic_last}" คุณมีมาตรการตรวจสอบความถูกต้องและความปลอดภัยก่อนส่งมอบอย่างไร?')
    else:
        questions.append(f'[ตัวชี้วัดผลงาน] อะไรคือ KPI/KRA สำคัญที่คุณเคยรับผิดชอบ และคุณมีวิธีบริหารจัดการอย่างไรให้บรรลุผลลัพธ์?')

    # Q6: การเติบโต แผนพัฒนาตนเอง (IDP) และความมุ่งมั่น
    questions.append(f'[การพัฒนาตนเอง & IDP] คุณมองเป้าหมายความสำเร็จในตำแหน่ง {jd.position} ไว้อย่างไร และมีทักษะใดที่วางแผนพัฒนาเพิ่มเติมเพื่อให้เติบโตใน TVOP?')

    jl_num = jl_number(jd.jl_uc or '')
    low, high = JL_BANDS.get(jl_num, (25000, 45000))
    return {
        'jd_id': jd.id,
        'jd_code': jd.jd_code,
        'position': jd.position,
        'department': jd.department or jd.function_name or '',
        'jl': f'JL{jl_num}' if jl_num else (jd.jl_uc or ''),
        'salary_min': low,
        'salary_max': high,
        'overview': overview,
        'duties': duties,
        'requirements': requirements,
        'benefits': benefits,
        'description': compose_posting(overview, duties, requirements, benefits),
        'questions': questions[:6],
        'competency_count': len(jd.requirements or []),
    }


def _infer_edu_parts(cand):
    """แยกวุฒิ สาขา และสถาบันจากช่อง education กรณีข้อมูลนำเข้าหรือ seed รวมไว้ในช่องเดียว"""
    degree = (getattr(cand, 'degree', None) or '').strip()
    major = (getattr(cand, 'major', None) or '').strip()
    university = (getattr(cand, 'university', None) or '').strip()
    education = (getattr(cand, 'education', None) or '').strip()
    if not education:
        return degree, major, university, education

    if not degree:
        deg_m = re.search(
            r'(วศ\.ม\.|วศ\.บ\.|วท\.ม\.|วท\.บ\.|บช\.บ\.|บธ\.บ\.|นศ\.บ\.|ศศ\.บ\.|ปวส\.|ปวช\.|B\.Eng\.|M\.Eng\.|B\.Sc\.|M\.Sc\.|BBA|MBA|ปริญญาโท|ปริญญาตรี)',
            education, re.I,
        )
        if deg_m:
            degree = deg_m.group(1)
    if not university:
        uni_m = re.search(
            r'(จุฬาลงกรณ์มหาวิทยาลัย|มหาวิทยาลัย[^\s,]+|สถาบัน[^\s,]+|KMUTL|KMUTT|KMUTNB|KMITL|KU|TU|MU|CMU|KKU|PSU)',
            education, re.I,
        )
        if uni_m:
            university = uni_m.group(1)
    if not major:
        rem = education
        if degree:
            rem = rem.replace(degree, ' ')
        if university:
            rem = rem.replace(university, ' ')
        rem = re.sub(r'\s+', ' ', rem).strip(' ·,-')
        if rem:
            major = rem
        elif degree:
            major = degree
    return degree, major, university, education


def evaluate_jd_competencies(cand, req=None, jd=None):
    """เทียบทักษะและประสบการณ์ของผู้สมัครกับสมรรถนะ SkillJDRequirement ใน Skill Matrix"""
    if req is None:
        req = getattr(cand, 'requisition', None)
    if jd is None and req is not None:
        jd = resolve_req_jd(req)
    if not jd or not (jd.requirements or []):
        return []

    degree, major, _uni, education = _infer_edu_parts(cand)
    cand_blob = ' '.join(filter(None, [
        getattr(cand, 'skills', '') or '',
        getattr(cand, 'summary', '') or '',
        getattr(cand, 'achievements', '') or '',
        getattr(cand, 'current_title', '') or '',
        getattr(cand, 'previous_title', '') or '',
        getattr(cand, 'certificate', '') or '',
        degree, major, education,
    ])).lower()
    cand_words = _expand_domain_words(cand_blob)
    years = int(getattr(cand, 'experience_years', 0) or 0)

    results = []
    for r in jd.requirements:
        comp = r.competency
        if not comp:
            continue
        comp_text = f'{comp.name or ""} {r.expected_behavior or ""}'
        comp_words = _expand_domain_words(comp_text)
        overlap = sorted(cand_words & comp_words)
        cat = comp.category or 'Functional'
        matched = bool(overlap)
        if not matched and cat in ('Core', 'Professional/Specialist') and years >= 2 and cand_words:
            matched = True
            overlap = [f'ประสบการณ์ {years} ปี']
        elif not matched and cat == 'Leadership' and years >= 5:
            matched = True
            overlap = [f'ประสบการณ์ระดับหัวหน้า/อาวุโส {years} ปี']
        results.append({
            'competency_id': comp.id,
            'name': comp.name,
            'category': cat,
            'required_level': r.required_level,
            'matched': matched,
            'evidence': ', '.join(overlap[:3]) if overlap else 'ประเมินเพิ่มในห้องสัมภาษณ์',
        })
    return results


def compute_jd_match(req, skills='', summary='', current_title='', experience_years=0, extra=''):
    """สัดส่วนคำในเรซูเม่ที่ตรงกับตำแหน่งและ Skill Matrix JD ไม่ใส่ฐานคะแนนเมื่อยังไม่มีข้อมูล"""
    if not req:
        return 0
    jd = resolve_req_jd(req)
    req_words, req_blob = _jd_corpus(req, jd)
    raw_pool = f'{skills or ""} {summary or ""} {current_title or ""} {extra or ""}'
    pool = _expand_domain_words(raw_pool)
    if not req_words or not pool:
        return 0
    hits = pool & req_words
    title_words = _expand_domain_words(f'{getattr(req, "title", "")} {getattr(jd, "position", "") if jd else ""}')
    title_hits = len(hits & title_words)
    coverage = len(hits) / max(1, min(len(req_words), 18))
    skill_tokens = [part.strip() for part in (skills or '').split(',') if len(part.strip()) >= 2]
    skill_hits = 0
    for skill in skill_tokens:
        skill_words = _expand_domain_words(skill)
        if skill.lower() in req_blob or (skill_words and skill_words & req_words):
            skill_hits += 1
    skill_ratio = skill_hits / len(skill_tokens) if skill_tokens else 0
    years = max(0, int(experience_years or 0))
    score = coverage * 46 + skill_ratio * 32 + min(14, title_hits * 7) + min(12, years * 2)
    return _clip_pct(score)


def _gpa_bonus(raw):
    try:
        gpa = float(str(raw or '').replace(',', '.'))
    except (TypeError, ValueError):
        return 0
    if gpa <= 0 or gpa > 4:
        return 0
    if gpa >= 3.5:
        return 16
    if gpa >= 3.0:
        return 10
    if gpa >= 2.5:
        return 4
    return 2


def _step(text, points):
    return {'text': text, 'points': int(points)}


def candidate_insight(cand):
    """คะแนนสี่ด้านจากช่องใบสมัครเทียบกับตำแหน่งที่สมัครและ Skill Matrix JD พร้อมขั้นตอนที่เอามาคิด"""
    req = getattr(cand, 'requisition', None)
    jd = resolve_req_jd(req) if req else None
    req_title = (getattr(req, 'title', None) or '').strip()
    req_words, req_blob = _jd_corpus(req, jd)
    job_name = f'{req_title} ({jd.jd_code})' if (req_title and jd) else (req_title or 'ตำแหน่งนี้')

    degree, major, university, education = _infer_edu_parts(cand)
    graduated = (getattr(cand, 'graduation_year', None) or '').strip()
    certificate = (getattr(cand, 'certificate', None) or '').strip()
    edu_lines = []
    edu_score = 0
    if degree:
        edu_score += 22
        edu_lines.append(_step(f'วุฒิ “{degree}”', 22))
    elif education:
        edu_score += 22
        edu_lines.append(_step(f'วุฒิจากช่องการศึกษา “{education}”', 22))
    else:
        edu_lines.append(_step('ไม่ได้กรอกวุฒิ', 0))
    if major:
        edu_score += 20
        edu_lines.append(_step(f'สาขา “{major}”', 20))
    else:
        edu_lines.append(_step('ไม่ได้กรอกสาขา', 0))
    if university:
        edu_score += 14
        edu_lines.append(_step(f'สถาบัน “{university}”', 14))
    else:
        edu_lines.append(_step('ไม่ได้กรอกสถาบัน', 0))
    if graduated:
        edu_score += 8
        edu_lines.append(_step(f'ปีที่จบ {graduated}', 8))
    if certificate:
        edu_score += 10
        edu_lines.append(_step(f'ประกาศนียบัตร “{certificate}”', 10))
    gpa_raw = (getattr(cand, 'gpa', None) or '').strip()
    gpa_points = _gpa_bonus(gpa_raw)
    edu_score += gpa_points
    edu_lines.append(_step(f'GPA {gpa_raw}' if gpa_raw else 'ไม่ได้กรอก GPA', gpa_points))
    edu_words = _expand_domain_words(' '.join((degree, major, certificate, education)))
    edu_hit = edu_words & req_words
    if edu_words and req_words:
        edu_bonus = min(22, round(22 * len(edu_hit) / max(1, min(len(edu_words), 6))))
        edu_score += edu_bonus
        if edu_hit:
            sample_hits = sorted(w for w in edu_hit if len(w) >= 3)[:4]
            edu_lines.append(_step(f'วุฒิสอดคล้องกับเกณฑ์ JD {job_name}: {", ".join(sample_hits)}', edu_bonus))
        else:
            edu_lines.append(_step(f'ไม่มีคำในวุฒิที่ตรง {job_name}', 0))
    edu_score = _clip_pct(edu_score)

    years = int(getattr(cand, 'experience_years', 0) or 0)
    current_title = (getattr(cand, 'current_title', None) or '').strip()
    previous_title = (getattr(cand, 'previous_title', None) or '').strip()
    summary_text = (getattr(cand, 'summary', None) or '').strip()
    exp_lines = []
    year_points = min(48, years * 10) if years else 0
    exp_score = year_points
    exp_lines.append(_step(
        f'ประสบการณ์ {years} ปี × 10 = {year_points} (เพดาน 48)' if years else 'ไม่ได้กรอกจำนวนปี',
        year_points,
    ))
    title_words = _expand_domain_words(f'{current_title} {summary_text}')
    title_hit = title_words & req_words
    if title_words and req_words:
        gained = min(38, round(38 * len(title_hit) / max(1, min(len(title_words), 6))))
        exp_score += gained
        if title_hit:
            sample_hits = sorted(w for w in title_hit if len(w) >= 3)[:4]
            exp_lines.append(_step(f'ประสบการณ์/ตำแหน่งปัจจุบัน “{current_title or "ตามสรุปงาน"}” ตรงเกณฑ์ JD ({", ".join(sample_hits)})', gained))
        else:
            exp_lines.append(_step(f'ตำแหน่งปัจจุบัน “{current_title}” ไม่ตรงคำของ {job_name}', 0))
    elif current_title and req_blob and current_title.lower() in req_blob:
        exp_score += 28
        exp_lines.append(_step(f'ตำแหน่งปัจจุบัน “{current_title}” อยู่ในรายละเอียดตำแหน่ง', 28))
    else:
        exp_lines.append(_step('ไม่ได้กรอกตำแหน่งปัจจุบัน' if not current_title else f'ตำแหน่งปัจจุบัน “{current_title}” เทียบกับตำแหน่งไม่ได้', 0))
    prev_words = _expand_domain_words(previous_title)
    prev_hit = prev_words & req_words
    if prev_words and req_words:
        gained = min(12, round(12 * len(prev_hit) / max(1, min(len(prev_words), 4))))
        exp_score += gained
        exp_lines.append(_step(
            f'ตำแหน่งก่อนหน้า “{previous_title}” ตรงเกณฑ์ JD' if prev_hit else f'ตำแหน่งก่อนหน้า “{previous_title}” ไม่ตรงคำของ {job_name}',
            gained,
        ))
    notice = int(getattr(cand, 'available_days', 0) or 0)
    if notice and notice <= 45 and (years or current_title):
        exp_score += 6
        exp_lines.append(_step(f'พร้อมเริ่มงานใน {notice} วัน (ไม่เกิน 45 วัน)', 6))
    elif notice >= 90:
        exp_score -= 8
        exp_lines.append(_step(f'พร้อมเริ่มงานใน {notice} วัน (ตั้งแต่ 90 วันขึ้นไป)', -8))
    exp_score = _clip_pct(exp_score)

    skill_list = [part.strip() for part in (getattr(cand, 'skills', None) or '').split(',') if part.strip()]
    skill_lines = []
    jd_comps = evaluate_jd_competencies(cand, req=req, jd=jd)
    comp_matched = sum(1 for c in jd_comps if c['matched'])
    comp_total = len(jd_comps)
    comp_pct = _clip_pct(100 * comp_matched / comp_total) if comp_total else 0

    if not skill_list:
        skill_score = 0
        skill_lines.append(_step('ไม่ได้กรอกทักษะ', 0))
    elif not req_words:
        skill_score = 0
        skill_lines.append(_step('ยังไม่มีตำแหน่งให้เทียบ', 0))
    else:
        hits = []
        for skill in skill_list:
            skill_words = _expand_domain_words(skill)
            matched = skill.lower() in req_blob or bool(skill_words and skill_words & req_words)
            hits.append(matched)
            skill_lines.append(_step(f'“{skill}” {"ตรงเกณฑ์ JD" if matched else "ไม่ตรงโดยตรง"} {job_name}', 0))
        hit_count = sum(1 for matched in hits if matched)
        raw_skill_pct = _clip_pct(100 * hit_count / len(skill_list))
        if comp_total:
            skill_score = _clip_pct(raw_skill_pct * 0.65 + comp_pct * 0.35)
            skill_lines.append(_step(f'ทักษะตรง {hit_count}/{len(skill_list)} ({raw_skill_pct}%) + สมรรถนะ Skill Matrix {comp_matched}/{comp_total} ({comp_pct}%) = {skill_score}%', skill_score))
        else:
            skill_score = raw_skill_pct
            skill_lines.append(_step(f'ตรง {hit_count} จาก {len(skill_list)} ทักษะ = {skill_score}%', skill_score))

    expected = int(getattr(cand, 'expected_salary', 0) or 0)
    current = int(getattr(cand, 'current_salary', 0) or 0)
    low, high = salary_band(req)
    sal_lines = []
    if not expected:
        sal_score = 0
        sal_lines.append(_step('ไม่ได้กรอกเงินเดือนที่คาดหวัง', 0))
    elif low and high:
        if low <= expected <= high:
            sal_score = 94
            sal_lines.append(_step(f'{expected:,} บาท อยู่ในกรอบ {low:,}–{high:,}', 94))
        elif expected < low:
            gap = round((low - expected) / low * 100)
            sal_score = max(35, 90 - gap)
            sal_lines.append(_step(f'{expected:,} บาท ต่ำกว่ากรอบ {low:,}–{high:,} อยู่ {gap}% · 90 − {gap} = {sal_score}', sal_score))
        else:
            gap = round((expected - high) / high * 80)
            sal_score = max(25, 90 - gap)
            sal_lines.append(_step(f'{expected:,} บาท สูงกว่ากรอบ {low:,}–{high:,} · 90 − {gap} = {sal_score}', sal_score))
        if current and expected > current * 1.5:
            sal_score = max(0, sal_score - 10)
            sal_lines.append(_step(f'คาดหวังสูงกว่าเงินเดือนปัจจุบัน {current:,} บาท เกิน 1.5 เท่า', -10))
    elif current:
        ratio = expected / max(1, current)
        sal_score = 90 if ratio <= 1.15 else (75 if ratio <= 1.35 else 55)
        sal_lines.append(_step(f'ตำแหน่งนี้ยังไม่มีกรอบเงิน เทียบ {expected:,} กับปัจจุบัน {current:,} บาท ได้ {ratio:.2f} เท่า', sal_score))
    else:
        sal_score = 40
        sal_lines.append(_step(f'มีเงินเดือนที่คาดหวัง {expected:,} บาท แต่ตำแหน่งยังไม่มีกรอบเงินและไม่มีเงินเดือนปัจจุบัน', 40))
    sal_score = _clip_pct(sal_score)

    weights = (
        ('วุฒิ', edu_score, 0.22),
        ('ประสบการณ์', exp_score, 0.28),
        ('ทักษะ', skill_score, 0.32),
        ('เงินเดือน', sal_score, 0.18),
    )
    match = _clip_pct(sum(score * weight for _label, score, weight in weights))
    math = [f'{score} × {int(weight * 100)}% = {score * weight:.1f}' for _label, score, weight in weights]
    math.append(f'รวมปัดเป็น {match}%')
    note = 'คำนวณถ่วงน้ำหนัก 4 ด้าน เทียบกับใบขออัตรา'
    if jd:
        note += f' และ JD มาตรฐาน {jd.jd_code} ({jd.position}) ใน Skill Matrix'
    if low and high:
        note += f' · กรอบเงินตำแหน่ง {low:,}–{high:,} บาท'
    return {
        'match': match,
        'note': note,
        'math': math,
        'jd': jd,
        'jd_competencies': jd_comps,
        'jd_comp_matched': comp_matched,
        'jd_comp_total': comp_total,
        'jd_comp_pct': comp_pct,
        'bars': [
            {'label': 'วุฒิการศึกษา (Education)', 'pct': edu_score, 'lines': edu_lines},
            {'label': 'ประสบการณ์ (Experience)', 'pct': exp_score, 'lines': exp_lines},
            {'label': 'ทักษะ & สมรรถนะ JD (Skills)', 'pct': skill_score, 'lines': skill_lines},
            {'label': 'โครงสร้างเงินเดือน (Salary Fit)', 'pct': sal_score, 'lines': sal_lines},
        ],
    }


def sync_candidate_jd_matches(reqs=None, candidates=None, commit=True):
    """ซิงก์ jd_code ของตำแหน่งและคำนวณ jd_match ของผู้สมัครทุกคนจากสูตรจริงให้ตรงกันทุกหน้า"""
    from app import db
    from app.recruit_models import RecruitCandidate, RecruitRequisition

    if reqs is None:
        reqs = RecruitRequisition.query.all()
    if candidates is None:
        candidates = RecruitCandidate.query.all()

    changed = False
    for r in reqs:
        if not getattr(r, 'jd_code', None):
            jd = resolve_req_jd(r)
            if jd:
                r.jd_code = jd.jd_code
                changed = True

    for c in candidates:
        deg, maj, uni, _edu = _infer_edu_parts(c)
        if deg and not c.degree:
            c.degree = deg[:80]
            changed = True
        if maj and not c.major:
            c.major = maj[:120]
            changed = True
        if uni and not c.university:
            c.university = uni[:160]
            changed = True
        real_match = candidate_insight(c)['match']
        if c.jd_match != real_match:
            c.jd_match = real_match
            changed = True

    if changed and commit:
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
    return changed


APPROVAL_LABEL = {
    'draft': 'ร่าง',
    'pending_manager': 'รอหัวหน้าแผนก',
    'pending_owner': 'รอเจ้าของระบบ',
    'approved': 'อนุมัติแล้ว',
    'rejected': 'ตีกลับ',
}

JL_BANDS = {
    2: (18000, 28000),
    3: (25000, 40000),
    4: (35000, 55000),
    5: (50000, 80000),
    6: (70000, 120000),
}


def jl_number(jl):
    match = re.search(r'(\d+)', jl or '')
    return int(match.group(1)) if match else 0


def salary_band(req):
    """กรอบเงินของใบขอ ถ้าไม่ได้ใส่ไว้ใช้กรอบตาม JL"""
    low = int(getattr(req, 'salary_min', 0) or 0) if req else 0
    high = int(getattr(req, 'salary_max', 0) or 0) if req else 0
    if low and high and high >= low:
        return low, high
    level = jl_number(getattr(req, 'jl', '') if req else '')
    return JL_BANDS.get(level, (0, 0))


def public_referral_status(stage):
    """สถานะที่คนแนะนำเห็นได้ โดยไม่เปิดขั้นภายใน"""
    if stage == 'hired':
        return 'รับเข้าแล้ว'
    if stage == 'rejected':
        return 'พิจารณาแล้ว'
    if stage in ('new', '', None):
        return 'ได้รับแล้ว'
    return 'กำลังพิจารณา'


def jl_weights(jl):
    level = jl_number(jl)
    if level <= 3:
        return {'skill': 0.35, 'safety': 0.35, 'problem': 0.10, 'communication': 0.15, 'leadership': 0.05}
    if level == 4:
        return {'skill': 0.20, 'safety': 0.15, 'problem': 0.30, 'communication': 0.25, 'leadership': 0.10}
    return {'skill': 0.10, 'safety': 0.10, 'problem': 0.20, 'communication': 0.20, 'leadership': 0.40}


def weighted_score(card, jl):
    weights = jl_weights(jl)
    total = 0
    for key, weight in weights.items():
        total += int(getattr(card, key, 0) or 0) * weight
    return round(total, 2)


def pool_matches(reqs, candidates, per_person=8, people_limit=200):
    """จับคู่คนใน Talent Pool กับตำแหน่งเปิด จัดเป็นหนึ่งคนต่อแถว เรียงจากคะแนนสูงสุด"""
    pool = [c for c in candidates if c.stage == 'talent_pool']
    open_reqs = [
        r for r in reqs
        if (getattr(r, 'approval_status', None) or 'approved') == 'approved' and r.status == 'open'
    ]
    found = []
    for cand in pool:
        skills = ', '.join(filter(None, [cand.skills or '', cand.pool_tags or '', getattr(cand, 'major', None) or '']))
        for req in open_reqs:
            if cand.requisition_id == req.id:
                continue
            score = compute_jd_match(
                req, skills, cand.summary or '', cand.current_title or '', cand.experience_years or 0,
                extra=profile_extra_text(cand),
            )
            if score >= 45:
                found.append({'candidate': cand, 'req': req, 'score': score})
    found.sort(key=lambda row: row['score'], reverse=True)
    groups = group_pool_matches(found)
    for bucket in groups:
        matches = sorted(bucket['matches'], key=lambda row: row['score'], reverse=True)
        cand = bucket['candidate']
        bucket['total'] = len(matches)
        bucket['matches'] = matches[:per_person]
        bucket['best'] = matches[0]['score'] if matches else 0
        words = [
            cand.full_name, cand.current_title, cand.pool_tags, cand.skills,
            *(hit['req'].title for hit in matches),
            *(hit['req'].department for hit in matches),
        ]
        bucket['search'] = ' '.join(part for part in words if part).lower()
    groups.sort(key=lambda bucket: (-bucket['best'], bucket['candidate'].full_name or ''))
    return groups[:people_limit]


def group_pool_matches(hits):
    """รวมคู่ที่ตรงกันให้เหลือหนึ่งใบต่อผู้สมัคร"""
    groups = []
    index = {}
    for hit in hits:
        cand = hit['candidate']
        bucket = index.get(cand.id)
        if bucket is None:
            bucket = {'candidate': cand, 'matches': []}
            index[cand.id] = bucket
            groups.append(bucket)
        bucket['matches'].append(hit)
    return groups


def req_state(req, today=None, hired=None):
    today = today or date.today()
    hired = hired_count(req) if hired is None else hired
    approval = getattr(req, 'approval_status', None) or 'approved'
    start = getattr(req, 'approved_on', None) or req.opened_on
    aging = (today - start).days if start and approval == 'approved' else 0
    days_left = (req.target_date - today).days if req.target_date else None
    if approval != 'approved':
        label, tone = APPROVAL_LABEL.get(approval, approval), ('warn' if approval.startswith('pending') else 'muted')
    elif req.status == 'closed':
        label, tone = 'ปิด', 'muted'
    elif hired >= (req.vacancy or 1):
        label, tone = 'รับครบ', 'ok'
    elif req.target_date and req.target_date < today:
        label, tone = 'เกินกำหนด', 'bad'
    elif req.target_date and (req.target_date - today).days <= sla_days():
        label, tone = 'เสี่ยง', 'warn'
    else:
        label, tone = 'เปิดรับ', 'ok'
    vacancy = max(1, int(req.vacancy or 1))
    open_slots = 0 if label in ('ปิด', 'รับครบ') else max(0, vacancy - hired)
    fill_pct = min(100, round(100 * hired / vacancy))
    return {
        'hired': hired,
        'aging': max(0, aging),
        'days_left': days_left,
        'label': label,
        'tone': tone,
        'open_slots': open_slots,
        'fill_pct': fill_pct,
    }


def activity_ago(when, now=None):
    if not when:
        return '—'
    now = now or datetime.now()
    delta = now - when
    days = delta.days
    if days <= 0:
        hours = max(0, delta.seconds) // 3600
        if hours <= 0:
            mins = max(1, delta.seconds // 60) if delta.seconds >= 60 else 0
            return f'{mins} นาทีที่แล้ว' if mins else 'เมื่อสักครู่'
        return f'{hours} ชม.ที่แล้ว'
    if days == 1:
        return 'เมื่อวาน'
    return f'{days} วันที่แล้ว'


def month_key(value):
    if not value:
        return ''
    return value.strftime('%Y-%m')


def shift_month(year, month, delta):
    total = (year * 12 + (month - 1)) + delta
    return total // 12, (total % 12) + 1


def last_months(n=9, today=None):
    today = today or date.today()
    months = []
    year, month = today.year, today.month
    for _ in range(n):
        months.append((year, month))
        month -= 1
        if month == 0:
            month = 12
            year -= 1
    months.reverse()
    return months


def _month_start(raw):
    text = (raw or '').strip()
    match = re.match(r'^(\d{4})-(\d{2})$', text)
    if not match:
        return None
    year, month = int(match.group(1)), int(match.group(2))
    if not 1 <= month <= 12 or year < 2000 or year > 2100:
        return None
    return date(year, month, 1)


def parse_recruit_period(args, today=None):
    """ช่วงเวลาของกราฟ: เดือนนี้ 3/6/12 เดือน ปีนี้ หรือกำหนดเอง"""
    today = today or date.today()
    key = (args.get('range') or '6m').strip()
    if key not in ('this', '3m', '6m', 'ytd', '12m', 'custom'):
        key = '6m'
    if key == 'this':
        start = date(today.year, today.month, 1)
    elif key == '3m':
        year, month = shift_month(today.year, today.month, -2)
        start = date(year, month, 1)
    elif key == 'ytd':
        start = date(today.year, 1, 1)
    elif key == '12m':
        year, month = shift_month(today.year, today.month, -11)
        start = date(year, month, 1)
    elif key == 'custom':
        start = _month_start(args.get('from')) or date(today.year, today.month, 1)
    else:
        year, month = shift_month(today.year, today.month, -5)
        start = date(year, month, 1)
    if key == 'custom':
        end_month = _month_start(args.get('to')) or date(today.year, today.month, 1)
        next_year, next_month = shift_month(end_month.year, end_month.month, 1)
        end = date(next_year, next_month, 1) - timedelta(days=1)
    else:
        end = today
    if start > end:
        start = date(end.year, end.month, 1)
    months = []
    cursor = (start.year, start.month)
    end_ym = (end.year, end.month)
    guard = 0
    while cursor <= end_ym and guard < 18:
        months.append(cursor)
        cursor = shift_month(cursor[0], cursor[1], 1)
        guard += 1
    if not months:
        months = [(today.year, today.month)]
    label = f"{TH_MONTHS[start.month - 1]} {start.year} – {end.day} {TH_MONTHS[end.month - 1]} {end.year}"
    return {
        'key': key,
        'start': start,
        'end': end,
        'months': months,
        'label': label,
        'from_ym': f'{months[0][0]:04d}-{months[0][1]:02d}',
        'to_ym': f'{months[-1][0]:04d}-{months[-1][1]:02d}',
    }


PERIOD_CHOICES = (
    ('this', 'เดือนนี้'),
    ('3m', '3 เดือน'),
    ('6m', '6 เดือน'),
    ('ytd', 'ปีนี้'),
    ('12m', '12 เดือน'),
)


def dashboard_month_window(reqs, candidates, today=None):
    """Build a contiguous month window covering recent months and upcoming target dates."""
    today = today or date.today()
    start_ym = shift_month(today.year, today.month, -4)
    end_ym = shift_month(today.year, today.month, 2)

    for r in reqs:
        if r.target_date:
            ym = (r.target_date.year, r.target_date.month)
            if ym > end_ym:
                end_ym = ym
            if ym < start_ym and ym >= shift_month(today.year, today.month, -9):
                start_ym = ym
        if r.opened_on:
            ym = (r.opened_on.year, r.opened_on.month)
            if ym < start_ym and ym >= shift_month(today.year, today.month, -9):
                start_ym = ym
    for c in candidates:
        if c.hired_at:
            ym = (c.hired_at.year, c.hired_at.month)
            if ym < start_ym and ym >= shift_month(today.year, today.month, -9):
                start_ym = ym
            if ym > end_ym:
                end_ym = ym

    months = []
    cur = start_ym
    guard = 0
    while cur <= end_ym and guard < 14:
        months.append(cur)
        cur = shift_month(cur[0], cur[1], 1)
        guard += 1
    return months


TH_MONTHS = ['ม.ค.', 'ก.พ.', 'มี.ค.', 'เม.ย.', 'พ.ค.', 'มิ.ย.', 'ก.ค.', 'ส.ค.', 'ก.ย.', 'ต.ค.', 'พ.ย.', 'ธ.ค.']
EN_MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']


def build_dashboard(reqs, candidates, interviews, today=None, now=None, months_window=None):
    today = today or date.today()
    now = now or datetime.now()
    cand_by_req = {}
    for c in candidates:
        if c.requisition_id:
            cand_by_req.setdefault(c.requisition_id, []).append(c)

    states = {r.id: req_state(r, today, hired=hired_count(r, cand_by_req.get(r.id, []))) for r in reqs}
    active = [r for r in reqs if r.status != 'closed']
    open_reqs = [r for r in active if states[r.id]['label'] in ('เปิดรับ', 'เสี่ยง', 'เกินกำหนด')]
    filled_reqs = [r for r in active if states[r.id]['label'] == 'รับครบ']
    vacancies = sum(states[r.id]['open_slots'] for r in open_reqs)
    total_target_headcount = sum(max(1, r.vacancy or 1) for r in active)
    hired = [c for c in candidates if c.stage == 'hired']
    in_process = [c for c in candidates if c.stage in ('screening', 'shortlisted', 'interview', 'offer')]
    new_cands = [c for c in candidates if c.stage == 'new']
    pool_cands = [c for c in candidates if c.stage == 'talent_pool']
    rejected_cands = [c for c in candidates if c.stage == 'rejected']

    fill_days = []
    for c in hired:
        req = c.requisition
        if c.hired_at and req and req.opened_on:
            fill_days.append(max(0, (c.hired_at.date() - req.opened_on).days))
    hire_days = []
    for c in hired:
        if c.hired_at and c.created_at:
            hire_days.append(max(0, (c.hired_at.date() - c.created_at.date()).days))

    offers = [c for c in candidates if c.stage in ('offer', 'hired') or (c.offer_salary or 0) > 0]
    accepted = [c for c in offers if c.stage == 'hired']
    on_track = sum(1 for r in open_reqs if states[r.id]['tone'] == 'ok')
    at_risk = sum(1 for r in open_reqs if states[r.id]['label'] == 'เสี่ยง')
    overdue = sum(1 for r in open_reqs if states[r.id]['label'] == 'เกินกำหนด')
    sla = round(100 * on_track / len(open_reqs)) if open_reqs else 100

    total_cands = len(candidates) or 1
    funnel = []
    funnel_colors = {
        'new': '#0f3d32',
        'screening': '#165342',
        'shortlisted': '#1f7a4d',
        'interview': '#2d9360',
        'offer': '#52b788',
        'hired': '#15803d',
    }
    for idx, (key, label) in enumerate(STAGES):
        stage_cnt = sum(1 for c in candidates if c.stage == key)
        reached_cnt = sum(
            1 for c in candidates
            if STAGE_ORDER.get(c.stage, -1) >= idx and c.stage not in ('talent_pool', 'rejected')
        )
        pct = round(100 * stage_cnt / total_cands) if candidates else 0
        reach_pct = round(100 * reached_cnt / total_cands) if candidates else 0
        funnel.append({
            'key': key,
            'label': label,
            'count': stage_cnt,
            'reached': reached_cnt,
            'pct': pct,
            'reach_pct': reach_pct,
            'color': funnel_colors.get(key, '#1f7a4d'),
        })
    funnel_max = max([1] + [row['count'] for row in funnel])
    for row in funnel:
        row['bar_pct'] = max(18, round(100 * row['count'] / funnel_max)) if row['count'] > 0 else 6

    sources = []
    for name in SOURCES:
        src_cands = [c for c in candidates if c.source == name]
        count = len(src_cands)
        src_hired = sum(1 for c in src_cands if c.stage == 'hired')
        src_active = sum(1 for c in src_cands if c.stage in ('new', 'screening', 'shortlisted', 'interview', 'offer'))
        avg_match = round(sum(c.jd_match or 0 for c in src_cands) / count) if count else 0
        sources.append({
            'name': name,
            'count': count,
            'hired': src_hired,
            'active': src_active,
            'avg_match': avg_match,
            'conversion': round(100 * src_hired / count) if count else 0,
            'color': SOURCE_COLORS.get(name, '#1f7a4d'),
        })
    total_src = sum(s['count'] for s in sources) or 1
    for row in sources:
        row['pct'] = round(100 * row['count'] / total_src) if candidates else 0

    months = []
    window = months_window or dashboard_month_window(reqs, candidates, today)
    show_year = len({year for year, _month in window}) > 1
    for year, month in window:
        plan = sum(
            r.vacancy or 0 for r in active
            if r.target_date and r.target_date.year == year and r.target_date.month == month
        )
        opened = sum(
            r.vacancy or 0 for r in active
            if r.opened_on and r.opened_on.year == year and r.opened_on.month == month
        )
        actual = sum(
            1 for c in hired
            if c.hired_at and c.hired_at.year == year and c.hired_at.month == month
        )
        applied = sum(
            1 for c in candidates
            if c.created_at and c.created_at.year == year and c.created_at.month == month
        )
        months.append({
            'ym': f'{year:04d}-{month:02d}',
            'label': f"{TH_MONTHS[month - 1]} {str(year)[2:]}",
            'short_label': f"{TH_MONTHS[month - 1]} {str(year)[2:]}" if show_year else TH_MONTHS[month - 1],
            'plan': plan,
            'opened': opened,
            'actual': actual,
            'applied': applied,
            'is_current': (year == today.year and month == today.month),
        })
    peak = max([1] + [max(m['plan'], m['actual'], m['applied']) for m in months])
    plan_actual_peak = max([1] + [max(m['plan'], m['actual']) for m in months])

    # Department breakdown for overview analysis
    dept_map = {}
    for r in active:
        st = states[r.id]
        rcands = cand_by_req.get(r.id, [])
        dname = (r.department or 'ไม่ระบุแผนก').strip()
        bucket = dept_map.setdefault(dname, {
            'name': dname,
            'positions': 0,
            'open_positions': 0,
            'vacancy': 0,
            'hired': 0,
            'open_slots': 0,
            'candidates': 0,
            'interview_offer': 0,
            'overdue': 0,
            'at_risk': 0,
        })
        bucket['positions'] += 1
        if st['label'] in ('เปิดรับ', 'เสี่ยง', 'เกินกำหนด'):
            bucket['open_positions'] += 1
        bucket['vacancy'] += max(1, r.vacancy or 1)
        bucket['hired'] += st['hired']
        bucket['open_slots'] += st['open_slots']
        bucket['candidates'] += len(rcands)
        bucket['interview_offer'] += sum(1 for c in rcands if c.stage in ('interview', 'offer'))
        if st['label'] == 'เกินกำหนด':
            bucket['overdue'] += 1
        elif st['label'] == 'เสี่ยง':
            bucket['at_risk'] += 1

    departments = []
    for d in dept_map.values():
        d['fill_pct'] = min(100, round(100 * d['hired'] / (d['vacancy'] or 1)))
        if d['overdue'] > 0:
            d['tone'] = 'bad'
            d['status_label'] = f"เกินกำหนด {d['overdue']}"
        elif d['at_risk'] > 0:
            d['tone'] = 'warn'
            d['status_label'] = f"เสี่ยง {d['at_risk']}"
        elif d['open_slots'] == 0:
            d['tone'] = 'ok'
            d['status_label'] = 'รับครบ'
        else:
            d['tone'] = 'ok'
            d['status_label'] = f"ว่าง {d['open_slots']} อัตรา"
        departments.append(d)
    departments.sort(key=lambda x: (-x['open_slots'], -x['vacancy'], x['name']))

    aging = []
    tone_priority = {'bad': 0, 'warn': 1, 'ok': 2, 'muted': 3}
    sorted_open_reqs = sorted(
        open_reqs,
        key=lambda r: (tone_priority.get(states[r.id]['tone'], 9), -states[r.id]['aging']),
    )
    for req in sorted_open_reqs:
        state = states[req.id]
        rcands = cand_by_req.get(req.id, [])
        aging.append({
            'req': req,
            'state': state,
            'cand_count': len(rcands),
            'active_cands': sum(1 for c in rcands if c.stage in ('new', 'screening', 'shortlisted', 'interview', 'offer')),
            'interview_count': sum(1 for c in rcands if c.stage in ('interview', 'offer')),
        })

    today_start = datetime.combine(today, datetime.min.time())
    tomorrow = today_start + timedelta(days=1)
    new_today = sum(1 for c in candidates if c.created_at and c.created_at >= today_start)
    interviews_today = [
        i for i in interviews
        if i.starts_at and today_start <= i.starts_at < tomorrow and i.status != 'cancelled'
    ]
    upcoming_interviews = [
        i for i in interviews
        if i.starts_at and i.starts_at >= now - timedelta(hours=2) and i.status == 'scheduled'
    ][:5]
    pending_eval = [
        i for i in interviews
        if i.starts_at and i.starts_at < now and i.status == 'scheduled' and i.score is None
    ]
    active_offers = [c for c in candidates if c.stage == 'offer']
    pdpa_pending = sum(1 for c in candidates if c.pdpa != 'valid' and c.stage not in ('rejected',))
    dup_count = sum(1 for c in candidates if c.is_duplicate)

    tasks = [
        {
            'icon': 'fa-user-clock',
            'count': len(new_cands),
            'sub': f'วันนี้ +{new_today}' if new_today else 'รอตรวจประวัติ',
            'label': 'ผู้สมัครใหม่รอคัดกรอง',
            'endpoint': 'recruit_bp.candidates',
            'params': {'stage': 'new'},
            'tone': 'warn' if len(new_cands) > 0 else 'ok',
        },
        {
            'icon': 'fa-calendar-check',
            'count': len(upcoming_interviews),
            'sub': f'วันนี้ {len(interviews_today)} นัด',
            'label': 'นัดสัมภาษณ์ที่กำลังจะถึง',
            'endpoint': 'recruit_bp.interviews',
            'params': {},
            'tone': 'ok',
        },
        {
            'icon': 'fa-clipboard-check',
            'count': len(pending_eval),
            'sub': 'สัมภาษณ์แล้วรอให้คะแนน',
            'label': 'รอประเมินผลสัมภาษณ์',
            'endpoint': 'recruit_bp.interviews',
            'params': {},
            'tone': 'bad' if len(pending_eval) > 0 else 'ok',
        },
        {
            'icon': 'fa-file-signature',
            'count': len(active_offers),
            'sub': 'ติดตามการตอบรับข้อเสนอ',
            'label': 'ข้อเสนอจ้างรอคำตอบ',
            'endpoint': 'recruit_bp.candidates',
            'params': {'stage': 'offer'},
            'tone': 'warn' if len(active_offers) > 0 else 'ok',
        },
        {
            'icon': 'fa-triangle-exclamation',
            'count': overdue + at_risk,
            'sub': f'เกินกำหนด {overdue} · เสี่ยง {at_risk}',
            'label': 'ตำแหน่งเสี่ยง / เกิน SLA',
            'endpoint': 'recruit_bp.requisitions',
            'params': {'status': 'เกินกำหนด' if overdue else ('เสี่ยง' if at_risk else '')},
            'tone': 'bad' if overdue > 0 else ('warn' if at_risk > 0 else 'ok'),
        },
        {
            'icon': 'fa-shield-halved',
            'count': pdpa_pending + dup_count,
            'sub': f'รอ PDPA {pdpa_pending} · อาจซ้ำ {dup_count}',
            'label': 'ตรวจ PDPA / ข้อมูลซ้ำ',
            'endpoint': 'recruit_bp.candidates',
            'params': {'flag': 'attention'},
            'tone': 'warn' if (pdpa_pending + dup_count) > 0 else 'ok',
        },
    ]

    top_candidates = sorted(
        [c for c in candidates if c.stage not in ('hired', 'rejected')],
        key=lambda c: (STAGE_ORDER.get(c.stage, 0), c.jd_match or 0, c.score_hr or 0),
        reverse=True,
    )[:6]

    cand_ids = {c.id for c in candidates}
    if cand_ids:
        recent_activities = (
            RecruitActivity.query
            .filter(RecruitActivity.candidate_id.in_(cand_ids))
            .order_by(RecruitActivity.happened_at.desc())
            .limit(6)
            .all()
        )
    else:
        recent_activities = []

    return {
        'greeting': greeting_text(now),
        'open_positions': len(open_reqs),
        'filled_positions': len(filled_reqs),
        'total_positions': len(active),
        'vacancies': vacancies,
        'total_target_headcount': total_target_headcount,
        'candidates': len(candidates),
        'new_candidates': len(new_cands),
        'hired': len(hired),
        'in_process': len(in_process),
        'talent_pool': len(pool_cands),
        'rejected': len(rejected_cands),
        'pdpa_pending': pdpa_pending,
        'duplicates': dup_count,
        'avg_fill': round(sum(fill_days) / len(fill_days)) if fill_days else 0,
        'avg_hire': round(sum(hire_days) / len(hire_days)) if hire_days else 0,
        'sla': sla,
        'offer_rate': round(100 * len(accepted) / len(offers)) if offers else 0,
        'active_offers_count': len(active_offers),
        'funnel': funnel,
        'funnel_max': funnel_max,
        'sources': sources,
        'months': months,
        'peak': peak,
        'plan_actual_peak': plan_actual_peak,
        'plan_total': sum(m['plan'] for m in months),
        'actual_total': sum(m['actual'] for m in months),
        'applied_total': sum(m['applied'] for m in months),
        'departments': departments,
        'aging': aging,
        'tasks': tasks,
        'upcoming_interviews': upcoming_interviews,
        'pending_eval': pending_eval,
        'active_offers': active_offers,
        'top_candidates': top_candidates,
        'recent_activities': recent_activities,
        'states': states,
        'overdue': overdue,
        'at_risk': at_risk,
        'on_track': on_track,
    }
