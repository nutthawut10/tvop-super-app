"""AI Resume Parser — สกัดข้อมูลจากไฟล์เรซูเม่ (.pdf, .docx, .jpg, .png) ด้วย LLM ที่ใช้อยู่ในระบบ (Groq / Gemini) พร้อมระบบ Regex Fallback"""
from __future__ import annotations

import json
import os
import re

from app.ai_llm import chat_complete, gemini_ocr_images, provider_status
from app.ai_rag import extract_text
from app.recruit_service import compute_jd_match

EMAIL_RE = re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}')
PHONE_RE = re.compile(r'(?:\+66|0)[\s\-]?\d{1,2}[\s\-]?\d{3,4}[\s\-]?\d{4}')
GPA_RE = re.compile(r'(?:GPAX?|เกรดเฉลี่ย)\s*[:=]?\s*([0-4]\.\d{1,2})', re.I)
SALARY_RE = re.compile(r'(?:expected\s*salary|เงินเดือนที่คาดหวัง|เงินเดือนที่ต้องการ)\s*[:=]?\s*฿?\s*([\d,]{4,9})', re.I)

COMMON_SKILLS = [
    'PLC', 'SCADA', 'AutoCAD', 'SolidWorks', 'Lean', 'Six Sigma', 'Kaizen', '5S',
    'OEE', 'ISO 9001', 'ISO 14001', 'ISO 45001', 'HACCP', 'GMP', 'GHPs', 'Safety',
    'จป.วิชาชีพ', 'SAP', 'ERP', 'Cost Accounting', 'Excel', 'Power BI', 'Python',
    'SQL', 'JavaScript', 'Maintenance', 'PM', 'Preventive Maintenance', 'Electrical',
    'Mechanical', 'Welding', 'QC', 'QA', 'Warehouse', 'WMS', 'Forklift', 'Logistics',
    'Recruitment', 'HRD', 'HRM', 'Employer Branding', 'Canva', 'Negotiation',
]


def extract_resume_raw_text(abs_path: str, ext: str) -> tuple[str, str]:
    """Read text from resume file. Returns (raw_text, ocr_provider_note)."""
    ext = (ext or '').lower().lstrip('.')
    if ext in ('png', 'jpg', 'jpeg'):
        try:
            with open(abs_path, 'rb') as f:
                raw_bytes = f.read()
            # Convert PNG/JPEG to JPEG bytes via PyMuPDF so Gemini inline_data mime_type='image/jpeg' is always valid
            try:
                import fitz
                pix = fitz.Pixmap(raw_bytes)
                if pix.alpha or pix.n > 3:
                    pix = fitz.Pixmap(fitz.csRGB, pix)
                raw_bytes = pix.tobytes('jpeg')
            except Exception:
                pass
            ocr_res = gemini_ocr_images(
                [raw_bytes],
                prompt=(
                    'ถอดข้อความทั้งหมดที่มองเห็นในภาพเรซูเม่ตามต้นฉบับ ทั้งภาษาไทยและอังกฤษ '
                    'คงชื่อ อีเมล เบอร์โทร วุฒิ การศึกษา ประสบการณ์ ทักษะ และตัวเลขให้ครบ '
                    'ห้ามแต่งประโยค ห้ามแปลเพิ่ม และห้ามเติมข้อมูลที่ไม่มีในภาพ'
                ),
            )
            txt = (ocr_res.get('text') or '').strip()
            if txt:
                return txt, f"Gemini Vision ({ocr_res.get('model') or 'OCR'})"
        except Exception:
            pass
        return '', 'อ่านภาพด้วย OCR ไม่สำเร็จ'

    try:
        txt = (extract_text(abs_path, ext) or '').strip()
        return txt, f'Text Extractor (.{ext})'
    except Exception:
        return '', f'อ่านไฟล์ .{ext} ไม่สำเร็จ'


_CLAIM_RE = re.compile(
    r'\d+(?:\.\d+)?\s*(?:%|เปอร์เซ็นต์|ปี|เดือน|บาท|years?|months?|yrs?)',
    re.I,
)
_GUESS_RE = re.compile(r'น่าจะ|คาดว่า|สันนิษฐาน|โดยประมาณ|อาจจะ|สมมติว่า')
_SUMMARY_LABEL_RE = re.compile(r'\s*(?=(?:การศึกษา|ประสบการณ์|ผลงาน|ทักษะ)\s*[:：])')
_STATED_YEARS_RE = re.compile(
    r'(?:ประสบการณ์(?:การทำงาน|ทำงาน)?(?:ทั้งหมด|รวม)?|total\s+experience|years?\s+of\s+experience)'
    r'\D{0,16}(\d{1,2})\s*(?:\+?\s*)?(?:ปี|years?|yrs?)'
    r'|(\d{1,2})\s*(?:\+?\s*)?(?:ปี|years?|yrs?)\s*(?:ของประสบการณ์|ประสบการณ์|of\s+experience)',
    re.I,
)


def _stated_years(text: str) -> int:
    match = _STATED_YEARS_RE.search(text or '')
    if not match:
        return 0
    raw = next((group for group in match.groups() if group), '0')
    try:
        return max(0, min(60, int(raw)))
    except ValueError:
        return 0


def _claim_supported(claim: str, raw: str) -> bool:
    """ตัวเลขพร้อมหน่วยต้องไปโผล่ในข้อความเรซูเม่จริง ไม่งั้นถือว่าเดา"""
    found = re.search(r'\d+(?:\.\d+)?', claim or '')
    if not found:
        return True
    number = found.group(0)
    tail = (claim or '')[found.end():].strip().lower()
    source = raw or ''
    compact = re.sub(r'\s+', '', source.lower())
    if '%' in claim or 'เปอร์เซ็นต์' in claim:
        return f'{number}%' in compact
    if tail.startswith('ปี') or tail.startswith('year') or tail.startswith('yr'):
        return re.search(rf'(?<!\d){re.escape(number)}\s*(?:\+?\s*)?(?:ปี|years?|yrs?)', source, re.I) is not None
    if tail.startswith('เดือน') or tail.startswith('month'):
        return re.search(rf'(?<!\d){re.escape(number)}\s*(?:เดือน|months?)', source, re.I) is not None
    if 'บาท' in tail:
        return number in re.sub(r'[, ]', '', source)
    return number in source


def _text_supported(value: str, raw: str) -> bool:
    """อย่างน้อยครึ่งหนึ่งของคำสำคัญต้องอยู่ในเรซูเม่"""
    text = (value or '').strip()
    if not text:
        return False
    if not raw:
        return False
    if text.lower() in raw.lower():
        return True
    tokens = re.findall(r'[A-Za-z][A-Za-z0-9+./]{2,}|[ก-๙]{3,}|\d{4}', text)
    if not tokens:
        return False
    raw_l = raw.lower()
    hits = sum(1 for token in tokens if token.lower() in raw_l)
    return hits >= max(1, (len(tokens) + 1) // 2)


def _compose_education(fields: dict) -> str:
    parts = [fields.get('degree'), fields.get('major'), fields.get('university')]
    composed = ' '.join(str(part).strip() for part in parts if str(part or '').strip())
    year = str(fields.get('graduation_year') or '').strip()
    if year:
        composed = f'{composed} {year}'.strip()
    if composed:
        return composed[:160]
    return str(fields.get('education') or '').strip()[:160]


def _duties_only(summary: str) -> str:
    """ช่องสรุปเหลือเฉพาะหน้าที่ที่ทำ ไม่เอาข้อมูลที่แยกช่องไว้แล้ว"""
    kept = []
    for line in str(summary or '').split('\n'):
        if re.match(r'^(?:การศึกษา|ประสบการณ์|ผลงาน|ทักษะ)\s*[:：]', line.strip()):
            continue
        if line.strip():
            kept.append(line.strip())
    return '\n'.join(kept)[:2000]


def _skill_in_text(skill: str, raw: str) -> bool:
    token = (skill or '').strip()
    if len(token) < 2 or not raw:
        return False
    if len(token) <= 3:
        return re.search(rf'(?<![A-Za-z0-9ก-๙]){re.escape(token)}(?![A-Za-z0-9ก-๙])', raw, re.I) is not None
    folded = re.sub(r'[\s_\-]+', '', token.lower())
    return folded in re.sub(r'[\s_\-]+', '', raw.lower())


def _summary_text(value) -> str:
    if isinstance(value, list):
        parts = [str(item).strip() for item in value if str(item).strip()]
        return '\n'.join(parts)[:2000]
    return str(value or '').strip()[:2000]


def _tidy_summary(summary: str, raw_text: str) -> str:
    """จัดสรุปเป็นบรรทัด และตัดตัวเลขหรือคำเดาที่ไม่มีในเรซูเม่"""
    text = str(summary or '').replace('\r\n', '\n').replace('\\n', '\n').strip()
    if not text:
        return ''
    text = _SUMMARY_LABEL_RE.sub('\n', text)
    kept = []
    source = raw_text or ''
    for raw_line in text.split('\n'):
        line = re.sub(r'\s+', ' ', raw_line).strip(' ·-•\t')
        if not line:
            continue
        if _GUESS_RE.search(line) and not _GUESS_RE.search(source):
            continue
        claims = list(_CLAIM_RE.finditer(line))
        bad = [match for match in claims if not _claim_supported(match.group(0), source)]
        if claims and len(bad) == len(claims):
            continue
        for match in reversed(bad):
            line = f'{line[:match.start()]} {line[match.end():]}'
        line = re.sub(r'\s{2,}', ' ', line)
        line = re.sub(r'\s+([,.:])', r'\1', line).strip(' ,;·-')
        line = re.sub(r'[:：]\s*$', '', line).strip()
        if re.fullmatch(r'(?:การศึกษา|ประสบการณ์|ผลงาน(?:ที่ระบุในเรซูเม่)?|ทักษะ)', line):
            continue
        if len(re.sub(r'\W+', '', line, flags=re.U)) < 4:
            continue
        kept.append(line)
    return '\n'.join(kept)[:2000]


def _ground_fields(fields: dict, raw_text: str) -> dict:
    """ช่องที่เป็นตัวเลข ทักษะ และอีเมลต้องมีหลักฐานในข้อความที่อ่านได้"""
    cleaned = dict(fields or {})
    source = raw_text or ''
    if not source.strip():
        cleaned['summary'] = ''
        if (cleaned.get('location') or '') in ('Bangkok, Thailand', 'Bangkok'):
            cleaned['location'] = ''
        return cleaned

    email = str(cleaned.get('email') or '').strip()
    cleaned['email'] = email if email and email.lower() in source.lower() else ''

    phone = str(cleaned.get('phone') or '').strip()
    phone_digits = re.sub(r'\D', '', phone)
    source_digits = re.sub(r'\D', '', source)
    cleaned['phone'] = phone if len(phone_digits) >= 8 and phone_digits in source_digits else ''

    gpa = str(cleaned.get('gpa') or '').strip()
    cleaned['gpa'] = gpa if gpa and gpa in source else ''

    years = _safe_int(cleaned.get('experience_years'), 0)
    cleaned['experience_years'] = years if years and _claim_supported(f'{years} ปี', source) else 0

    for money_key in ('current_salary', 'expected_salary'):
        amount = _safe_int(cleaned.get(money_key), 0)
        digits = str(amount) if amount else ''
        compact = re.sub(r'[, ]', '', source)
        cleaned[money_key] = amount if digits and digits in compact else 0

    days = _safe_int(cleaned.get('available_days'), 0)
    cleaned['available_days'] = days if days and re.search(rf'(?<!\d){days}\s*(?:วัน|days?)', source, re.I) else 0

    location = str(cleaned.get('location') or '').strip()
    if location in ('Bangkok, Thailand', 'Bangkok') and not re.search(r'bangkok|กรุงเทพ', source, re.I):
        location = ''
    cleaned['location'] = location

    skill_raw = cleaned.get('skills') or ''
    if isinstance(skill_raw, list):
        skill_items = skill_raw
    else:
        skill_items = re.split(r'[,，]| / ', str(skill_raw))
    kept_skills = []
    for item in skill_items:
        token = str(item).strip()
        if token and _skill_in_text(token, source) and token.lower() not in {s.lower() for s in kept_skills}:
            kept_skills.append(token)
    cleaned['skills'] = ', '.join(kept_skills)[:1500]
    for key, limit in (
        ('degree', 80), ('major', 120), ('university', 160), ('graduation_year', 24),
        ('certificate', 240), ('employment_period', 80), ('previous_title', 120),
        ('previous_company', 120), ('previous_period', 80), ('current_title', 120),
        ('current_company', 120), ('education', 160),
    ):
        value = str(cleaned.get(key) or '').strip()[:limit]
        cleaned[key] = value if _text_supported(value, source) else ''
    cleaned['achievements'] = _tidy_summary(cleaned.get('achievements') or '', source)[:2000]
    cleaned['summary'] = _duties_only(_tidy_summary(cleaned.get('summary') or '', source))
    cleaned['education'] = _compose_education(cleaned)
    return cleaned


def _heuristic_extract(raw_text: str, filename: str = '') -> dict:
    """Fast local regex fallback so extraction always works even if external LLM quota is busy."""
    text = raw_text or ''
    lines = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith('[หน้า')]

    email_m = EMAIL_RE.search(text)
    phone_m = PHONE_RE.search(text)
    gpa_m = GPA_RE.search(text)
    sal_m = SALARY_RE.search(text)

    # Guess candidate full name from first clean line or filename
    full_name = ''
    for ln in lines[:6]:
        clean = re.sub(r'(?:resume|curriculum\s*vitae|cv|ประวัติส่วนตัว|เรซูเม่|ใบสมัครงาน)', '', ln, flags=re.I).strip(' :|-•\t')
        if 3 <= len(clean) <= 60 and not EMAIL_RE.search(clean) and not PHONE_RE.search(clean) and not any(ch.isdigit() for ch in clean):
            full_name = clean
            break
    if not full_name and filename:
        base = os.path.splitext(os.path.basename(filename))[0]
        full_name = re.sub(r'[_\-]+', ' ', base).strip()

    found_skills = []
    lower_text = text.lower()
    for sk in COMMON_SKILLS:
        if sk.lower() in lower_text:
            found_skills.append(sk)

    edu_line = ''
    for ln in lines:
        if any(k in ln.lower() for k in ('bachelor', 'master', 'engineering', 'university', 'ปริญญา', 'มหาวิทยาลัย', 'วศ.บ', 'บช.บ', 'วท.บ', 'บธ.บ', 'ปวส', 'เทคโนโลยี')):
            edu_line = ln[:160]
            break

    exp_years = _stated_years(text)
    expected_salary = int(sal_m.group(1).replace(',', '')) if sal_m else 0
    notice = re.search(r'(?:พร้อมเริ่มงานภายใน|notice\s*period)\D{0,8}(\d{1,3})\s*(?:วัน|days?)', text, re.I)

    return {
        'full_name': full_name[:120],
        'email': email_m.group(0) if email_m else '',
        'phone': phone_m.group(0) if phone_m else '',
        'location': '',
        'education': edu_line,
        'gpa': gpa_m.group(1) if gpa_m else '',
        'current_title': '',
        'current_company': '',
        'experience_years': exp_years,
        'current_salary': 0,
        'expected_salary': expected_salary,
        'available_days': int(notice.group(1)) if notice else 0,
        'skills': ', '.join(found_skills[:10]),
        'summary': '',
        'recommended_req_id': None,
    }


def _parse_json_object(text: str) -> dict | None:
    if not text:
        return None
    cleaned = text.strip()
    fence = re.search(r'```(?:json)?\s*(\{[\s\S]*?\})\s*```', cleaned, re.I)
    if fence:
        cleaned = fence.group(1)
    else:
        brace = re.search(r'\{[\s\S]*\}', cleaned)
        if brace:
            cleaned = brace.group(0)
    try:
        obj = json.loads(cleaned)
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


_CONF_KEYS = (
    'full_name', 'email', 'phone', 'location', 'degree', 'major', 'university',
    'graduation_year', 'certificate', 'education', 'gpa', 'current_title',
    'current_company', 'employment_period', 'previous_title', 'previous_company',
    'previous_period', 'experience_years', 'current_salary', 'expected_salary',
    'available_days', 'skills', 'achievements', 'summary',
)


def _token_ratio(text: str, source: str) -> float:
    tokens = re.findall(r'[A-Za-z][A-Za-z0-9+./]{1,}|[ก-๙]{2,}|\d{2,}', text or '')
    if not tokens:
        return 1.0 if text and text.lower() in (source or '').lower() else 0.0
    raw = (source or '').lower()
    hits = sum(1 for token in tokens if token.lower() in raw)
    return hits / len(tokens)


def _line_score(text: str, source: str) -> int:
    """คะแนนจากหลักฐานในเอกสาร ไม่ให้สูงเมื่อข้อความไม่อยู่ในต้นฉบับ"""
    text = (text or '').strip()
    source = source or ''
    if not text or not source.strip():
        return 0
    if text.lower() in source.lower():
        return 96
    ratio = _token_ratio(text, source)
    if ratio >= 0.85:
        return 88
    if ratio >= 0.5:
        return round(64 + ratio * 22)
    if ratio > 0:
        return round(40 + ratio * 30)
    return 35


def _evidence_score(key: str, value, source: str) -> int:
    if value is None or value == '' or value == 0:
        return 0
    source = source or ''
    if key == 'email':
        text = str(value).strip()
        return 97 if text and text.lower() in source.lower() else 0
    if key == 'phone':
        digits = re.sub(r'\D', '', str(value))
        return 96 if len(digits) >= 8 and digits in re.sub(r'\D', '', source) else 0
    if key == 'gpa':
        text = str(value).strip()
        return 94 if text and text in source else 0
    if key == 'experience_years':
        years = _safe_int(value, 0)
        return 92 if years and _claim_supported(f'{years} ปี', source) else 0
    if key in ('current_salary', 'expected_salary'):
        amount = _safe_int(value, 0)
        return 93 if amount and str(amount) in re.sub(r'[, ]', '', source) else 0
    if key == 'available_days':
        days = _safe_int(value, 0)
        return 90 if days and re.search(rf'(?<!\d){days}\s*(?:วัน|days?)', source, re.I) else 0
    if key == 'skills':
        parts = [part.strip() for part in re.split(r'[,，]| / ', str(value)) if part.strip()]
        if not parts:
            return 0
        hits = sum(1 for part in parts if _skill_in_text(part, source))
        if not hits:
            return 0
        return min(97, round(70 + (hits / len(parts)) * 27))
    if key in ('summary', 'achievements'):
        lines = [line.strip() for line in str(value).split('\n') if line.strip()]
        if not lines:
            return 0
        return round(sum(_line_score(line, source) for line in lines) / len(lines))
    return _line_score(str(value).strip(), source)


def _model_scores(llm_data: dict) -> dict:
    raw = llm_data.get('confidence') if isinstance(llm_data, dict) else None
    if not isinstance(raw, dict):
        return {}
    scores = {}
    for key, val in raw.items():
        number = _safe_int(val, -1)
        if number > 0:
            scores[str(key)] = min(100, number)
    return scores


def _blend_score(evidence: int, model: int | None) -> int:
    """หลักฐานในเอกสารเป็นเพดาน คะแนนของโมเดลดึงลงได้แต่ดันเกินหลักฐานไม่ได้"""
    if evidence <= 0:
        return 0
    ceiling = min(98, evidence)
    if model is None:
        return ceiling
    model = max(0, min(100, int(model)))
    pulled = round(ceiling * 0.72 + min(model, ceiling) * 0.28)
    return max(1, min(ceiling, pulled))


def _confidence_map(fields: dict, source: str, llm_data: dict) -> dict:
    model = _model_scores(llm_data)
    scores = {}
    for key in _CONF_KEYS:
        evidence = _evidence_score(key, (fields or {}).get(key), source)
        if evidence <= 0:
            continue
        scores[key] = _blend_score(evidence, model.get(key))
    return scores


def _safe_int(val, default=0) -> int:
    if val is None or val == '':
        return default
    if isinstance(val, (int, float)):
        return max(0, int(val))
    digits = re.sub(r'[^\d]', '', str(val))
    return int(digits) if digits.isdigit() else default


def parse_resume_with_ai(abs_path: str, orig_filename: str, reqs: list, selected_req=None) -> dict:
    """
    Extract resume text and use the configured AI LLM (Groq / Gemini) to return structured fields
    ready to auto-fill `/recruit/candidates/new`.
    """
    ext = orig_filename.rsplit('.', 1)[-1].lower() if '.' in orig_filename else ''
    raw_text, extractor_note = extract_resume_raw_text(abs_path, ext)
    base_guess = _heuristic_extract(raw_text, orig_filename)

    req_catalog = [
        {
            'id': r.id,
            'req_no': r.req_no,
            'title': r.title,
            'department': r.department,
            'description': (r.description or '')[:160],
        }
        for r in (reqs or [])
    ]

    llm_used = 'Heuristic Parser'
    llm_model = 'local'
    llm_data = {}

    st = provider_status()
    if raw_text and (st.get('groq_ready') or st.get('gemini_ready')):
        system_prompt = (
            'คุณคือระบบสกัดเรซูเม่ของ TVOP ตอบเป็น JSON object เท่านั้น ห้ามมีคำอธิบายนอก JSON\n'
            'ใช้เฉพาะข้อความที่อยู่ในเรซูเม่ ห้ามเดา ห้ามแต่งผลงาน ห้ามรวมหลายเรื่องเป็นความสำเร็จใหม่ '
            'และห้ามใส่ค่ากลาง ๆ เมื่อเอกสารไม่ได้เขียนไว้\n'
            'ถ้าไม่มีข้อมูลของคีย์นั้น ให้ใช้ "" สำหรับข้อความ และ 0 สำหรับตัวเลข ห้ามใส่ Bangkok หรือ 30 วันเอง\n'
            'ตัวเลขทุกตัว (ปี เดือน เปอร์เซ็นต์ เงินเดือน เกรด) ต้องคัดลอกตามที่เขียน ห้ามคำนวณ ห้ามปัด ห้ามเปลี่ยนหน่วย\n'
            'ห้ามใส่ อายุ ศาสนา สถานภาพสมรส เชื้อชาติ หรือคำบรรยายรูปถ่าย\n'
            'โครงสร้าง:\n'
            '{\n'
            '  "full_name": "ชื่อ-นามสกุลตามเรซูเม่",\n'
            '  "email": "",\n'
            '  "phone": "",\n'
            '  "location": "",\n'
            '  "degree": "วุฒิ เช่น ปริญญาตรี",\n'
            '  "major": "สาขา",\n'
            '  "university": "สถาบันของวุฒิสูงสุด",\n'
            '  "graduation_year": "ปีที่จบตามที่เขียน",\n'
            '  "certificate": "ประกาศนียบัตรหรือหลักสูตรเพิ่ม ชื่อและสถาบัน",\n'
            '  "gpa": "",\n'
            '  "current_title": "ตำแหน่งล่าสุด",\n'
            '  "current_company": "บริษัทล่าสุด",\n'
            '  "employment_period": "ช่วงเวลาของตำแหน่งล่าสุด",\n'
            '  "previous_title": "ตำแหน่งก่อนหน้า ถ้ามีเพียงตำแหน่งเดียวให้เว้นว่าง",\n'
            '  "previous_company": "",\n'
            '  "previous_period": "",\n'
            '  "experience_years": 0,\n'
            '  "current_salary": 0,\n'
            '  "expected_salary": 0,\n'
            '  "available_days": 0,\n'
            '  "skills": "ชื่อทักษะจากเอกสาร คั่นด้วยจุลภาค",\n'
            '  "achievements": "ผลงานคนละบรรทัด ใส่ตัวเลขได้เฉพาะที่เขียนไว้",\n'
            '  "summary": "เฉพาะหน้าที่ที่ทำ เป็นบรรทัดสั้น ๆ",\n'
            '  "recommended_req_id": null,\n'
            '  "confidence": {"full_name": 0, "email": 0, "phone": 0, "location": 0, "degree": 0, "major": 0, "university": 0, "graduation_year": 0, "certificate": 0, "gpa": 0, "current_title": 0, "current_company": 0, "employment_period": 0, "previous_title": 0, "previous_company": 0, "previous_period": 0, "experience_years": 0, "current_salary": 0, "expected_salary": 0, "available_days": 0, "skills": 0, "achievements": 0, "summary": 0}\n'
            '}\n'
            'confidence เป็นคะแนน 0-100 ของแต่ละคีย์ ให้ 95-100 เฉพาะค่าที่คัดลอกจากเรซูเม่ตรงตัว '
            'ให้ 70-89 เมื่อประกอบจากบรรทัดใกล้กันและคำสำคัญอยู่ในเอกสาร '
            'ถ้าไม่มั่นใจให้ต่ำกว่า 60 และเว้นค่าของคีย์นั้นเป็นว่าง ห้ามให้คะแนนสูงทั้งที่เดา\n'
            'แยกข้อมูลลงคีย์ให้ครบ ห้ามยัดวุฒิ บริษัท ทักษะ หรือตัวเลขผลงานซ้ำลง summary\n'
            'summary ใส่เฉพาะหน้าที่ความรับผิดชอบที่ไม่มีช่องของตัวเอง ถ้ามีงานเก่ากว่า 2 ที่ ให้ใส่ที่เหลือไว้ใน summary คนละบรรทัด\n'
            'achievements ใส่เฉพาะความสำเร็จที่มีข้อความรองรับ หนึ่งผลงานต่อหนึ่งบรรทัด\n'
            'ห้ามใช้คำว่า น่าจะ คาดว่า หรือ โดยประมาณ\n'
            'ตัวอย่างที่ห้าม: เอกสารมีแค่ชื่อทักษะ Facebook Ads แต่ใส่ผลงานว่าเพิ่มยอดขาย 35% ทั้งที่ไม่มีประโยคนี้'
        )
        user_prompt = (
            f'ชื่อไฟล์: {orig_filename}\n'
            f'รายการตำแหน่งที่เปิดรับ (เลือก id ที่ตรงกับประสบการณ์ที่เขียนไว้จริงเท่านั้น ถ้าไม่ชัดให้ null): '
            f'{json.dumps(req_catalog, ensure_ascii=False)}\n\n'
            f'--- เนื้อหาเรซูเม่ ---\n{raw_text[:12000]}'
        )
        res = chat_complete(
            [{'role': 'user', 'content': user_prompt}],
            system_prompt=system_prompt,
            temperature_override=0,
        )
        parsed = _parse_json_object(res.get('text') or '')
        if parsed:
            llm_data = parsed
            llm_used = (res.get('provider') or 'llm').upper()
            llm_model = res.get('model') or ''

    merged = {
        'full_name': (str(llm_data.get('full_name') or base_guess['full_name'] or '')).strip()[:120],
        'email': (str(llm_data.get('email') or base_guess['email'] or '')).strip()[:160],
        'phone': (str(llm_data.get('phone') or base_guess['phone'] or '')).strip()[:40],
        'location': (str(llm_data.get('location') or base_guess['location'] or '')).strip()[:80],
        'degree': str(llm_data.get('degree') or '').strip()[:80],
        'major': str(llm_data.get('major') or '').strip()[:120],
        'university': str(llm_data.get('university') or '').strip()[:160],
        'graduation_year': str(llm_data.get('graduation_year') or '').strip()[:24],
        'certificate': str(llm_data.get('certificate') or '').strip()[:240],
        'education': (str(llm_data.get('education') or base_guess['education'] or '')).strip()[:160],
        'gpa': (str(llm_data.get('gpa') or base_guess['gpa'] or '')).strip()[:12],
        'current_title': (str(llm_data.get('current_title') or base_guess['current_title'] or '')).strip()[:120],
        'current_company': (str(llm_data.get('current_company') or base_guess['current_company'] or '')).strip()[:120],
        'employment_period': str(llm_data.get('employment_period') or '').strip()[:80],
        'previous_title': str(llm_data.get('previous_title') or '').strip()[:120],
        'previous_company': str(llm_data.get('previous_company') or '').strip()[:120],
        'previous_period': str(llm_data.get('previous_period') or '').strip()[:80],
        'experience_years': _safe_int(llm_data.get('experience_years'), base_guess['experience_years']),
        'current_salary': _safe_int(llm_data.get('current_salary'), base_guess['current_salary']),
        'expected_salary': _safe_int(llm_data.get('expected_salary'), base_guess['expected_salary']),
        'available_days': _safe_int(llm_data.get('available_days'), base_guess['available_days']),
        'skills': (
            ', '.join(str(x).strip() for x in llm_data.get('skills') if str(x).strip())
            if isinstance(llm_data.get('skills'), list)
            else str(llm_data.get('skills') or base_guess['skills'] or '').strip()
        )[:1500],
        'achievements': _summary_text(llm_data.get('achievements') or ''),
        'summary': _summary_text(llm_data.get('summary') or base_guess['summary'] or ''),
    }

    merged = _ground_fields(merged, raw_text)

    rec_req_id = _safe_int(llm_data.get('recommended_req_id'), 0) or None
    req_for_match = selected_req
    if rec_req_id and not req_for_match:
        req_for_match = next((r for r in (reqs or []) if r.id == rec_req_id), None)
    if not req_for_match and reqs:
        # Match by title similarity if LLM didn't pick one
        best_req = max(
            reqs,
            key=lambda r: compute_jd_match(
                r, merged['skills'], merged['summary'], merged['current_title'], merged['experience_years'],
                extra=f"{merged.get('achievements') or ''} {merged.get('major') or ''} {merged.get('certificate') or ''}",
            ),
        )
        req_for_match = best_req
        rec_req_id = best_req.id

    computed_match = compute_jd_match(
        req_for_match,
        merged['skills'],
        merged['summary'],
        merged['current_title'],
        merged['experience_years'],
        extra=f"{merged.get('achievements') or ''} {merged.get('major') or ''} {merged.get('certificate') or ''}",
    )
    merged['jd_match'] = computed_match
    merged['recommended_req_id'] = rec_req_id or (req_for_match.id if req_for_match else None)
    merged['recommended_req_title'] = req_for_match.title if req_for_match else ''
    cleaned, hidden = redact_sensitive(merged)
    cleaned['sensitive_hidden'] = hidden
    confidence = _confidence_map(cleaned, raw_text, llm_data)
    if cleaned.get('recommended_req_id') and req_for_match:
        confidence['recommended_req_id'] = _req_pick_score(req_for_match, cleaned, raw_text)
    filled_scores = [confidence[key] for key in _CONF_KEYS if key in confidence]

    return {
        'fields': cleaned,
        'confidence': confidence,
        'confidence_avg': round(sum(filled_scores) / len(filled_scores)) if filled_scores else 0,
        'provider': llm_used,
        'model': llm_model,
        'extractor': extractor_note,
        'text_preview': (raw_text or '')[:500],
        'has_raw_text': bool((raw_text or '').strip()),
        'sensitive_hidden': hidden,
    }


def _req_pick_score(req, fields: dict, source: str) -> int:
    title = getattr(req, 'title', '') or ''
    tokens = re.findall(r'[A-Za-z]{3,}|[ก-๙]{3,}', title)
    if not tokens:
        return 60
    blob = ' '.join([
        str(fields.get('current_title') or ''),
        str(fields.get('skills') or ''),
        str(fields.get('summary') or ''),
        source or '',
    ]).lower()
    hits = sum(1 for token in tokens if token.lower() in blob)
    return min(96, round(55 + (hits / len(tokens)) * 41))


_SENSITIVE = [
    (re.compile(r'อายุ\s*\d{1,2}\s*ปี?'), 'อายุ'),
    (re.compile(r'\bage\s*[:：]?\s*\d{1,2}\b', re.I), 'age'),
    (re.compile(r'ศาสนา\s*[:：]?\s*[^\s,·]+'), 'ศาสนา'),
    (re.compile(r'(?:สถานภาพ|สถานะสมรส)\s*[:：]?\s*(?:โสด|สมรส|หย่า|หม้าย)'), 'สถานภาพ'),
    (re.compile(r'เชื้อชาติ\s*[:：]?\s*[^\s,·]+'), 'เชื้อชาติ'),
    (re.compile(r'(?:รูปถ่าย|photo)\s*[:：][^\n]{0,40}', re.I), 'รูปถ่าย'),
]


def redact_sensitive(fields: dict) -> tuple[dict, int]:
    """เอาอายุ ศาสนา สถานภาพ เชื้อชาติ และคำบรรยายรูปออกจากช่องที่กรอก"""
    cleaned = dict(fields or {})
    hits = []
    for key in ('summary', 'education', 'current_title', 'location'):
        text = str(cleaned.get(key) or '')
        for pattern, label in _SENSITIVE:
            found = pattern.findall(text)
            if found:
                hits.extend([label] * len(found))
                text = pattern.sub('', text)
        if key == 'summary':
            lines = [re.sub(r'[ \t]{2,}', ' ', line).strip(' ·,;') for line in text.split('\n')]
            cleaned[key] = '\n'.join(line for line in lines if line).strip()
        else:
            cleaned[key] = re.sub(r'\s{2,}', ' ', text).strip(' ·,;')
    return cleaned, len(hits)


_CJK_RE = re.compile(r'[\u3400-\u9fff]')
_DRAFT_SYSTEM = (
    'เขียน JSON เท่านั้น สำหรับประกาศรับสมัครโรงงาน '
    'description และ questions ต้องเป็นภาษาไทยทุกประโยค ห้ามใช้ภาษาจีนและห้ามใช้ตัวอักษรจีน '
    'ชื่อตำแหน่งภาษาอังกฤษให้คงไว้ได้ แต่คำอธิบายและคำถามต้องเป็นไทย '
    'description ยาว 4-6 ประโยค questions เป็นอาร์เรย์ 6 ข้อที่ผูกกับงานจริง '
    'ห้ามถามอายุ ศาสนา สถานภาพ หรือเชื้อชาติ '
    'เพิ่ม confidence เป็นคะแนน 0-100 ของ description และ question_confidence เป็นอาร์เรย์ 6 ตัว '
    'ให้สูงเมื่อผูกกับตำแหน่ง แผนก และระดับที่ให้มา ห้ามเกิน 90 เพราะเป็นข้อความที่เขียนขึ้น'
)


def _has_cjk(text: str) -> bool:
    return _CJK_RE.search(text or '') is not None


def _thai_draft(parsed: dict, fallback: dict) -> dict | None:
    if not parsed or not parsed.get('description'):
        return None
    questions = parsed.get('questions') or []
    if isinstance(questions, str):
        questions = [line.strip() for line in questions.splitlines() if line.strip()]
    questions = [str(item).strip() for item in questions if str(item).strip()][:6]
    description = str(parsed['description']).strip()[:1200]
    if not questions:
        questions = list(fallback['questions'])
    blob = description + '\n' + '\n'.join(questions)
    if _has_cjk(blob):
        return None
    return {
        'description': description,
        'questions': questions,
        'provider': 'llm',
        'confidence': _draft_confidence(parsed, len(questions), generated=True),
    }


def draft_job_pack(title: str, department: str, jl: str, jd_code: str = '') -> dict:
    """ร่างคำบรรยายงานและคำถามสัมภาษณ์ 6 ข้อ เป็นภาษาไทย ถ้าผูก Skill Matrix JD จะดึงข้อมูลจาก JD มาใช้"""
    from types import SimpleNamespace
    from app.models import SkillJD
    from app.recruit_service import jd_posting_from_skill_jd, resolve_req_jd

    title = (title or 'ตำแหน่งงาน').strip()
    department = (department or 'แผนก').strip()
    jl = (jl or 'JL').strip()
    jd_code = (jd_code or '').strip()

    jd = SkillJD.query.filter_by(jd_code=jd_code).first() if jd_code else None
    if not jd:
        jd = resolve_req_jd(SimpleNamespace(jd_code=jd_code, req_no='', title=title))
    if jd:
        jd_pack = jd_posting_from_skill_jd(jd)
        if jd_pack:
            conf = _draft_confidence({'confidence': 94, 'question_confidence': [92] * len(jd_pack['questions'])}, len(jd_pack['questions']), generated=True)
            return {
                'description': jd_pack['overview'],
                'duties': jd_pack['duties'],
                'requirements': jd_pack['requirements'],
                'benefits': jd_pack['benefits'],
                'questions': jd_pack['questions'],
                'jd_code': jd.jd_code,
                'jd_position': jd.position,
                'provider': f'Skill Matrix ({jd.jd_code})',
                'confidence': conf,
            }

    pack = _template_pack(title, department, jl)
    try:
        st = provider_status()
        if not (st.get('groq_ready') or st.get('gemini_ready')):
            return pack
        res = chat_complete(
            [{'role': 'user', 'content': f'ตำแหน่ง {title} แผนก {department} ระดับ {jl} เขียนเป็นภาษาไทยเท่านั้น'}],
            system_prompt=_DRAFT_SYSTEM,
            temperature_override=0.2,
        )
        parsed = _parse_json_object(res.get('text') or '')
        drafted = _thai_draft(parsed, pack)
        if drafted is None and parsed and _has_cjk(res.get('text') or ''):
            rewrite = chat_complete(
                [{'role': 'user', 'content': (
                    'จงเขียนใหม่เป็นภาษาไทยเท่านั้น ห้ามเหลือตัวอักษรจีน\n'
                    f'ตำแหน่ง {title} แผนก {department} ระดับ {jl}\n'
                    + (res.get('text') or '')[:2000]
                )}],
                system_prompt=_DRAFT_SYSTEM,
                temperature_override=0,
            )
            drafted = _thai_draft(_parse_json_object(rewrite.get('text') or ''), pack)
            if drafted:
                drafted['provider'] = rewrite.get('provider') or 'llm'
        if drafted:
            drafted['provider'] = drafted.get('provider') or res.get('provider') or 'llm'
            return drafted
    except Exception:
        pass
    return pack


def _template_pack(title, department, jl):
    blob = f'{title} {department}'.lower()
    if any(word in blob for word in ('electric', 'ไฟฟ้า')):
        focus = 'ตู้คอนโทรล ระบบไฟฟ้า และความปลอดภัยก่อนปลดล็อกพลังงาน'
    elif any(word in blob for word in ('production', 'ผลิต', 'oee')):
        focus = 'ไลน์ผลิต OEE และการทำงานร่วมกับทีมซ่อมบำรุง'
    elif any(word in blob for word in ('qc', 'quality', 'คุณภาพ')):
        focus = 'แผนสุ่มตรวจ บันทึกผล และมาตรฐาน GMP หรือ GHPs'
    elif any(word in blob for word in ('warehouse', 'คลัง', 'logistic')):
        focus = 'รับจ่ายวัตถุดิบ ความถูกต้องของสต็อก และความปลอดภัยรถยก'
    elif any(word in blob for word in ('cost', 'account', 'finance', 'การเงิน')):
        focus = 'ต้นทุนการผลิต การปิดงบรายเดือน และความถูกต้องของตัวเลข'
    elif any(word in blob for word in ('safety', 'she', 'ความปลอดภัย')):
        focus = 'ความปลอดภัยในพื้นที่ผลิต การชี้บ่งอันตราย และการสื่อสารกับหน้างาน'
    else:
        focus = f'งานหลักของ {title} ในแผนก {department}'
    description = (
        f'{title} สังกัด {department} ระดับ {jl} รับผิดชอบ{focus} '
        f'ทำงานร่วมกับหัวหน้าแผนกและทีมสรรหาของ TVOP '
        f'ผู้สมัครควรเล่าประสบการณ์จริง ตัวอย่างงานที่ทำให้ตัวเลขหรือความปลอดภัยดีขึ้น '
        f'และวันเริ่มงานที่ทำได้ ตำแหน่งนี้ประกาศภายในระหว่างทดสอบระบบ'
    )
    questions = [
        f'เล่างานล่าสุดที่เกี่ยวกับ{focus}',
        'ครั้งที่เจอปัญหาหน้างาน คุณตัดสินใจอย่างไรและผลเป็นอย่างไร',
        'คุณตรวจความปลอดภัยก่อนเริ่มงานนี้อย่างไร',
        f'ถ้าได้เข้า {department} ใน 30 วันแรกจะเริ่มจากอะไร',
        'ตัวอย่างที่คุณทำงานข้ามแผนกแล้วงานเดินต่อได้',
        f'อะไรคือสัญญาณว่าคนระดับ {jl} ทำตำแหน่ง {title} ได้ดี',
    ]
    return {
        'description': description,
        'questions': questions,
        'provider': 'template',
        'confidence': _draft_confidence({}, len(questions), generated=False),
    }


def _draft_confidence(parsed: dict, count: int, generated: bool) -> dict:
    """คะแนนของร่างประกาศ ข้อความที่โมเดลเขียนเองมีเพดานต่ำกว่าค่าที่คัดลอกจากเอกสาร"""
    ceiling = 90 if generated else 62
    floor = 62 if generated else 55
    raw = _safe_int((parsed or {}).get('confidence'), 0)
    description = min(ceiling, raw) if raw else floor
    listed = (parsed or {}).get('question_confidence') or []
    if not isinstance(listed, list):
        listed = []
    questions = []
    for index in range(count):
        score = _safe_int(listed[index], 0) if index < len(listed) else 0
        questions.append(min(ceiling, score) if score else floor)
    scores = [description] + questions
    return {
        'description': description,
        'questions': questions,
        'avg': round(sum(scores) / len(scores)) if scores else 0,
    }
