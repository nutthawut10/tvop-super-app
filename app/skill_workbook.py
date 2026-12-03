"""Skill Matrix Excel template — export sample / cycle data, import header-based sheets."""
from __future__ import annotations

from io import BytesIO

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from sqlalchemy.orm import joinedload

from app import db
from app.models import (
    SkillAssessment, SkillCompetency, SkillEmployee, SkillIDP, SkillPromotion,
)
from app.skill_import import _comp, _live_action, _txt, upsert_employee_from_row
from app.skill_logic import (
    apply_assessment_math, calc_system_readiness, link_employees_to_users,
    parse_date, parse_float, parse_level,
)

ASSESSMENT_HEADERS = [
    ('employee_code', 'รหัสพนักงาน'),
    ('name', 'ชื่อ (เทียบเฉย ๆ)'),
    ('unit', 'หน่วย'),
    ('department', 'แผนก (เทียบเฉย ๆ)'),
    ('jl', 'JL (เทียบเฉย ๆ)'),
    ('track', 'Track'),
    ('jd_code', 'รหัส JD'),
    ('position', 'ตำแหน่ง'),
    ('category', 'กลุ่มสมรรถนะ'),
    ('competency', 'สมรรถนะ'),
    ('expected_behavior', 'พฤติกรรมที่คาดหวัง'),
    ('required_level', 'ระดับที่ต้องการ (1-5)'),
    ('actual_level', 'ระดับจริง (1-5)'),
    ('evidence_index', 'ดัชนีหลักฐาน'),
    ('evidence_level', 'ระดับหลักฐาน (1-5)'),
    ('evidence_note', 'หลักฐาน'),
    ('development_action', 'แผนพัฒนารายข้อ'),
    ('due_date', 'กำหนดเสร็จ (YYYY-MM-DD)'),
    ('assessor', 'ผู้ประเมิน'),
]
IDP_HEADERS = [
    ('employee_code', 'รหัสพนักงาน'),
    ('name', 'ชื่อ (เทียบเฉย ๆ)'),
    ('unit', 'หน่วย'),
    ('category', 'กลุ่มสมรรถนะ'),
    ('competency', 'สมรรถนะ'),
    ('required_level', 'ระดับที่ต้องการ'),
    ('actual_level', 'ระดับจริง'),
    ('gap', 'Gap'),
    ('priority', 'ความสำคัญ'),
    ('action_text', 'แผนพัฒนา IDP'),
    ('learning_method', 'วิธีการเรียนรู้'),
    ('owner_name', 'ผู้รับผิดชอบ'),
    ('due_date', 'กำหนดเสร็จ (YYYY-MM-DD)'),
    ('status', 'สถานะ'),
    ('follow_up', 'ติดตามผล'),
]
PROMOTION_HEADERS = [
    ('employee_code', 'รหัสพนักงาน'),
    ('name', 'ชื่อ (เทียบเฉย ๆ)'),
    ('unit', 'หน่วย'),
    ('department', 'แผนก (เทียบเฉย ๆ)'),
    ('jl', 'JL (เทียบเฉย ๆ)'),
    ('position', 'ตำแหน่ง'),
    ('jd_code', 'รหัส JD'),
    ('role_tenure_years', 'อายุงานในตำแหน่ง (ปี)'),
    ('weighted_rating', 'คะแนนสะสม'),
    ('rating_years', 'จำนวนปีที่มีคะแนน'),
    ('rating_confidence', 'ความมั่นใจคะแนน'),
    ('talent_indicator', 'Talent'),
    ('evidence_index', 'ดัชนีหลักฐาน'),
    ('evidence_level', 'ระดับหลักฐาน (1-5)'),
    ('assessment_complete', 'ประเมินครบ (1/0)'),
    ('critical_gaps', 'Critical Gap'),
    ('development_gaps', 'Development Gap'),
    ('system_readiness', 'ความพร้อมระบบ'),
    ('target_position', 'ตำแหน่งเป้าหมาย'),
    ('target_jl', 'JL เป้าหมาย'),
    ('manager_recommendation', 'ความเห็นหัวหน้า'),
    ('committee_decision', 'มติคณะกรรมการ'),
    ('effective_date', 'วันที่มีผล (YYYY-MM-DD)'),
    ('comments', 'หมายเหตุ'),
]
EMPLOYEE_HEADERS = [
    ('employee_code', 'รหัสพนักงาน'),
    ('name', 'ชื่อ (เทียบเฉย ๆ)'),
    ('position', 'ตำแหน่ง'),
    ('jl', 'JL (เทียบเฉย ๆ)'),
    ('unit', 'หน่วย'),
    ('department', 'แผนก (เทียบเฉย ๆ)'),
    ('track', 'Track'),
    ('jd_code', 'รหัส JD'),
]

HEADER_ALIASES = {
    'employee_code': ('employee_code', 'emp_code', 'รหัสพนักงาน', 'รหัส', 'employee code'),
    'name': ('name', 'full_name', 'ชื่อ', 'ชื่อ-นามสกุล', 'ชื่อ (เทียบเฉย ๆ)'),
    'unit': ('unit', 'unit_code', 'หน่วย'),
    'department': ('department', 'dept', 'แผนก', 'แผนก (เทียบเฉย ๆ)'),
    'jl': ('jl', 'jl_label', 'job_level', 'JL', 'JL (เทียบเฉย ๆ)'),
    'track': ('track', 'Track'),
    'jd_code': ('jd_code', 'jd', 'รหัส JD', 'รหัส jd'),
    'position': ('position', 'position_title', 'ตำแหน่ง'),
    'category': ('category', 'กลุ่มสมรรถนะ', 'กลุ่ม'),
    'competency': ('competency', 'สมรรถนะ', 'competency_name'),
    'expected_behavior': ('expected_behavior', 'พฤติกรรมที่คาดหวัง', 'behavior'),
    'required_level': ('required_level', 'ระดับที่ต้องการ (1-5)', 'ระดับที่ต้องการ', 'req'),
    'actual_level': ('actual_level', 'ระดับจริง (1-5)', 'ระดับจริง', 'actual'),
    'evidence_note': ('evidence_note', 'หลักฐาน'),
    'development_action': ('development_action', 'แผนพัฒนารายข้อ', 'แผนพัฒนา'),
    'due_date': ('due_date', 'กำหนดเสร็จ (YYYY-MM-DD)', 'กำหนดเสร็จ'),
    'assessor': ('assessor', 'assessor_name', 'ผู้ประเมิน'),
    'gap': ('gap', 'Gap'),
    'priority': ('priority', 'ความสำคัญ'),
    'action_text': ('action_text', 'แผนพัฒนา IDP', 'แผนพัฒนา'),
    'learning_method': ('learning_method', 'วิธีการเรียนรู้'),
    'owner_name': ('owner_name', 'ผู้รับผิดชอบ'),
    'status': ('status', 'สถานะ'),
    'follow_up': ('follow_up', 'ติดตามผล'),
    'role_tenure_years': ('role_tenure_years', 'อายุงานในตำแหน่ง (ปี)', 'tenure'),
    'weighted_rating': ('weighted_rating', 'คะแนนสะสม'),
    'rating_years': ('rating_years', 'จำนวนปีที่มีคะแนน'),
    'rating_confidence': ('rating_confidence', 'ความมั่นใจคะแนน'),
    'talent_indicator': ('talent_indicator', 'Talent'),
    'evidence_index': ('evidence_index', 'ดัชนีหลักฐาน', 'evidence index'),
    'evidence_level': ('evidence_level', 'ระดับหลักฐาน (1-5)', 'ระดับหลักฐาน'),
    'assessment_complete': ('assessment_complete', 'ประเมินครบ (1/0)', 'ประเมินครบ'),
    'critical_gaps': ('critical_gaps', 'Critical Gap'),
    'development_gaps': ('development_gaps', 'Development Gap'),
    'system_readiness': ('system_readiness', 'ความพร้อมระบบ'),
    'target_position': ('target_position', 'ตำแหน่งเป้าหมาย'),
    'target_jl': ('target_jl', 'JL เป้าหมาย'),
    'manager_recommendation': ('manager_recommendation', 'ความเห็นหัวหน้า'),
    'committee_decision': ('committee_decision', 'มติคณะกรรมการ'),
    'effective_date': ('effective_date', 'วันที่มีผล (YYYY-MM-DD)', 'วันที่มีผล'),
    'comments': ('comments', 'หมายเหตุ'),
}

SAMPLE_SKIP_PREFIXES = ('SAMPLE', 'ตัวอย่าง', 'DEMO')

HEADER_FILL = PatternFill('solid', fgColor='0F766E')
HEADER_FONT = Font(color='FFFFFF', bold=True, name='Calibri', size=10)
SAMPLE_FILL = PatternFill('solid', fgColor='FEF9C3')
THIN = Border(
    left=Side(style='thin', color='CCFBF1'),
    right=Side(style='thin', color='CCFBF1'),
    top=Side(style='thin', color='CCFBF1'),
    bottom=Side(style='thin', color='CCFBF1'),
)


def _filled(headers, **values):
    return [values.get(key, '') for key, _label in headers]


def _col_letter(headers, field):
    for i, (key, _label) in enumerate(headers, 1):
        if key == field:
            return get_column_letter(i)
    return None


def _list_dv(formula):
    return DataValidation(type='list', formula1=formula, allow_blank=True)


def _apply_template_validations(wb):
    if 'Assessment' in wb.sheetnames:
        ws = wb['Assessment']
        level = _list_dv('"1,2,3,4,5"')
        ws.add_data_validation(level)
        req = _col_letter(ASSESSMENT_HEADERS, 'required_level')
        act = _col_letter(ASSESSMENT_HEADERS, 'actual_level')
        evl = _col_letter(ASSESSMENT_HEADERS, 'evidence_level')
        if req and act:
            level.add(f'{req}2:{act}5000')
        if evl:
            level.add(f'{evl}2:{evl}5000')
    if 'IDP' in wb.sheetnames:
        ws = wb['IDP']
        priority = _list_dv('"Critical,Develop,Pending,Meets/Exceeds"')
        status = _list_dv('"Open,In Progress,Closed"')
        level = _list_dv('"1,2,3,4,5"')
        ws.add_data_validation(priority)
        ws.add_data_validation(status)
        ws.add_data_validation(level)
        pcol = _col_letter(IDP_HEADERS, 'priority')
        scol = _col_letter(IDP_HEADERS, 'status')
        rcol = _col_letter(IDP_HEADERS, 'required_level')
        acol = _col_letter(IDP_HEADERS, 'actual_level')
        if pcol:
            priority.add(f'{pcol}2:{pcol}5000')
        if scol:
            status.add(f'{scol}2:{scol}5000')
        if rcol and acol:
            level.add(f'{rcol}2:{acol}5000')
    if 'Promotion' in wb.sheetnames:
        ws = wb['Promotion']
        ready = _list_dv(
            '"Ready for Calibration,Nearly Ready,Development Required,Rating Data Review,Assessment Pending"'
        )
        yesno = _list_dv('"1,0"')
        level = _list_dv('"1,2,3,4,5"')
        ws.add_data_validation(ready)
        ws.add_data_validation(yesno)
        ws.add_data_validation(level)
        rcol = _col_letter(PROMOTION_HEADERS, 'system_readiness')
        ccol = _col_letter(PROMOTION_HEADERS, 'assessment_complete')
        ecol = _col_letter(PROMOTION_HEADERS, 'evidence_level')
        if rcol:
            ready.add(f'{rcol}2:{rcol}5000')
        if ccol:
            yesno.add(f'{ccol}2:{ccol}5000')
        if ecol:
            level.add(f'{ecol}2:{ecol}5000')


def _is_sample_code(code):
    key = str(code or '').strip().upper()
    return any(key.startswith(p.upper()) for p in SAMPLE_SKIP_PREFIXES)


def _norm_header(value):
    return ' '.join(str(value or '').strip().lower().split())


def _header_index(headers):
    mapped = {}
    for idx, raw in enumerate(headers):
        key = _norm_header(raw)
        if not key:
            continue
        for field, aliases in HEADER_ALIASES.items():
            if field in mapped:
                continue
            if key in {_norm_header(a) for a in aliases}:
                mapped[field] = idx
    if 'development_action' in mapped and 'action_text' not in mapped:
        mapped['action_text'] = mapped['development_action']
    if 'action_text' in mapped and 'development_action' not in mapped:
        mapped['development_action'] = mapped['action_text']
    return mapped


def _row_get(row, idx, field):
    i = idx.get(field)
    if i is None or i >= len(row):
        return ''
    return row[i]


def _write_sheet(wb, title, headers, rows, sample_count=0):
    ws = wb.create_sheet(title)
    for col, (_key, label) in enumerate(headers, 1):
        cell = ws.cell(1, col, label)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(wrap_text=True, vertical='center')
        cell.border = THIN
        ws.column_dimensions[get_column_letter(col)].width = min(max(len(label) + 4, 14), 36)
    ws.row_dimensions[1].height = 28
    ws.freeze_panes = 'A2'
    ws.auto_filter.ref = f'A1:{get_column_letter(len(headers))}1'
    for r_i, values in enumerate(rows, 2):
        for c_i, value in enumerate(values, 1):
            cell = ws.cell(r_i, c_i, value)
            cell.border = THIN
            cell.alignment = Alignment(vertical='center', wrap_text=False)
            if r_i < 2 + sample_count:
                cell.fill = SAMPLE_FILL
    return ws


def _sample_rows():
    assessments = [
        _filled(ASSESSMENT_HEADERS, employee_code='SAMPLE01', name='สมชาย ใจดี', unit='BIN',
                department='DSBI', jl='JL7', track='Professional', jd_code='JD-BIN-DSBI-001',
                position='วิศวกร', category='Core', competency='Analytical Thinking (การคิดวิเคราะห์)',
                expected_behavior='วิเคราะห์ข้อมูลเพื่อตัดสินใจ', required_level=3, actual_level=2,
                evidence_note='รายงานประจำเดือน', development_action='ฝึกวิเคราะห์เคสจริงกับหัวหน้า',
                due_date='2026-12-31', assessor='หัวหน้างาน'),
        _filled(ASSESSMENT_HEADERS, employee_code='SAMPLE01', name='สมชาย ใจดี', unit='BIN',
                department='DSBI', jl='JL7', track='Professional', jd_code='JD-BIN-DSBI-001',
                position='วิศวกร', category='Functional', competency='Digital Literacy',
                expected_behavior='ใช้ระบบงานดิจิทัลได้คล่อง', required_level=4, actual_level=4,
                evidence_note='ผ่านอบรมระบบภายใน', assessor='หัวหน้างาน'),
        _filled(ASSESSMENT_HEADERS, employee_code='SAMPLE02', name='สมหญิง ตั้งใจ', unit='IT',
                department='IT', jl='JL6', track='Professional', jd_code='JD-IT-APP-001',
                position='นักวิเคราะห์ระบบ', category='Core',
                competency='High-quality Focus (การมุ่งเน้นคุณภาพสูง)',
                expected_behavior='ตรวจงานก่อนส่งมอบ', required_level=3, actual_level=1,
                development_action='ทำ checklist คุณภาพก่อนปิดงาน', due_date='2026-11-15',
                assessor='หัวหน้างาน'),
    ]
    idps = [
        _filled(IDP_HEADERS, employee_code='SAMPLE01', name='สมชาย ใจดี', unit='BIN',
                category='Core', competency='Analytical Thinking (การคิดวิเคราะห์)',
                required_level=3, actual_level=2, gap=1, priority='Develop',
                action_text='ฝึกวิเคราะห์เคสจริงกับหัวหน้า', learning_method='On-the-job',
                owner_name='หัวหน้างาน', due_date='2026-12-31', status='Open'),
        _filled(IDP_HEADERS, employee_code='SAMPLE02', name='สมหญิง ตั้งใจ', unit='IT',
                category='Core', competency='High-quality Focus (การมุ่งเน้นคุณภาพสูง)',
                required_level=3, actual_level=1, gap=2, priority='Critical',
                action_text='ทำ checklist คุณภาพก่อนปิดงาน', learning_method='70% On-the-Job',
                owner_name='หัวหน้างาน', due_date='2026-11-15', status='Open',
                follow_up='นัดติดตามรายเดือน'),
    ]
    promotions = [
        _filled(PROMOTION_HEADERS, employee_code='SAMPLE01', name='สมชาย ใจดี', unit='BIN',
                department='DSBI', jl='JL7', position='วิศวกร', jd_code='JD-BIN-DSBI-001',
                role_tenure_years=2.5, weighted_rating=3.4, rating_years=2,
                rating_confidence='Medium', talent_indicator='High Potential',
                assessment_complete=1, critical_gaps=0, development_gaps=1,
                system_readiness='Nearly Ready', target_position='Senior Engineer',
                target_jl='JL8', manager_recommendation='Pending',
                committee_decision='Pending', comments='แถวตัวอย่าง — ระบบข้ามรหัส SAMPLE'),
    ]
    employees = [
        _filled(EMPLOYEE_HEADERS, employee_code='SAMPLE01', name='สมชาย ใจดี',
                position='วิศวกร', jl='JL7', unit='BIN', department='DSBI',
                track='Professional', jd_code='JD-BIN-DSBI-001'),
        _filled(EMPLOYEE_HEADERS, employee_code='SAMPLE02', name='สมหญิง ตั้งใจ',
                position='นักวิเคราะห์ระบบ', jl='JL6', unit='IT', department='IT',
                track='Professional', jd_code='JD-IT-APP-001'),
    ]
    return assessments, idps, promotions, employees


def build_template_workbook(include_sample=True):
    wb = openpyxl.Workbook()
    info = wb.active
    info.title = 'คำแนะนำ'
    lines = [
        ('เทมเพลตนำเข้าผล Skill Matrix', True),
        ('1) กรอกชีต Assessment / IDP / Promotion / Employees — ห้ามย้ายหรือเปลี่ยนชื่อหัวคอลัมน์แถวแรก', False),
        ('2) รหัสพนักงานเป็นคีย์จับคู่ Super App ชื่อ แผนก JL ในไฟล์ใช้เทียบเฉย ๆ ไม่ทับข้อมูลผู้ใช้', False),
        ('3) ระดับคะแนนใช้ตัวเลข 1–5 เว้นว่างได้ถ้ายังไม่มีผล', False),
        ('4) แถวสีเหลืองเป็นตัวอย่าง ระบบข้ามรหัสที่ขึ้นต้นด้วย SAMPLE / ตัวอย่าง / DEMO', False),
        ('5) วันที่ใช้ YYYY-MM-DD เช่น 2026-12-31', False),
        ('6) ไฟล์คลังตำแหน่ง (JD) ใช้ไฟล์องค์กรแยก ชีต JD Database / Employee Active / Matrix', False),
        ('7) ไฟล์ผลรอบประเมินแบบองค์กรใช้ชีต Individual Assessment / IDP Plan / Promotion Readiness ก็ได้นำเข้า', False),
        ('IDP: Open / In Progress / Closed · ความสำคัญ Critical / Develop / Pending / Meets/Exceeds', False),
        ('ดูชื่อสมรรถนะทั้งหมดได้ที่ชีต สมรรถนะ', False),
    ]
    info.column_dimensions['A'].width = 124
    for i, (text, bold) in enumerate(lines, 1):
        cell = info.cell(i, 1, text)
        cell.font = Font(bold=bold, color='FFFFFF' if i == 1 else '134E4A', size=14 if i == 1 else 11)
        if i == 1:
            cell.fill = HEADER_FILL
        info.row_dimensions[i].height = 22

    sample_a, sample_i, sample_p, sample_e = _sample_rows() if include_sample else ([], [], [], [])
    _write_sheet(wb, 'Assessment', ASSESSMENT_HEADERS, sample_a, len(sample_a))
    _write_sheet(wb, 'IDP', IDP_HEADERS, sample_i, len(sample_i))
    _write_sheet(wb, 'Promotion', PROMOTION_HEADERS, sample_p, len(sample_p))
    _write_sheet(wb, 'Employees', EMPLOYEE_HEADERS, sample_e, len(sample_e))
    comps = SkillCompetency.query.order_by(SkillCompetency.category, SkillCompetency.name).all()
    _write_sheet(wb, 'สมรรถนะ', (
        ('category', 'กลุ่ม'),
        ('name', 'สมรรถนะ'),
        ('comp_type', 'ประเภท'),
    ), [[c.category, c.name, c.comp_type] for c in comps])
    _apply_template_validations(wb)
    return wb


def workbook_bytes(wb):
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


def _cycle_people(cycle_id):
    ids = set()
    for model in (SkillAssessment, SkillIDP, SkillPromotion):
        ids.update(
            row[0] for row in db.session.query(model.employee_id).filter_by(cycle_id=cycle_id).distinct()
        )
    if not ids:
        return []
    return (
        SkillEmployee.query.options(joinedload(SkillEmployee.user))
        .filter(SkillEmployee.id.in_(ids))
        .order_by(SkillEmployee.full_name)
        .all()
    )


def export_cycle_workbook(cycle):
    wb = build_template_workbook(include_sample=False)
    people = {e.id: e for e in _cycle_people(cycle.id)}
    assessments = (
        SkillAssessment.query.options(joinedload(SkillAssessment.competency))
        .filter_by(cycle_id=cycle.id)
        .order_by(SkillAssessment.employee_id, SkillAssessment.id)
        .all()
    )
    a_rows = []
    for r in assessments:
        e = people.get(r.employee_id)
        if not e:
            continue
        a_rows.append(_filled(
            ASSESSMENT_HEADERS,
            employee_code=e.employee_code, name=e.live_name, unit=e.unit_code,
            department=e.live_department, jl=e.live_jl, track=e.track,
            jd_code=r.jd_code or e.jd_code, position=e.live_position,
            category=r.competency.category if r.competency else '',
            competency=r.competency.name if r.competency else '',
            expected_behavior=r.expected_behavior, required_level=r.required_level,
            actual_level=r.actual_level, evidence_index=r.evidence_index,
            evidence_level=r.evidence_level, evidence_note=r.evidence_note,
            development_action=r.development_action,
            due_date=r.due_date.isoformat() if r.due_date else '',
            assessor=r.assessor_name,
        ))
    idps = (
        SkillIDP.query.options(joinedload(SkillIDP.competency))
        .filter_by(cycle_id=cycle.id)
        .order_by(SkillIDP.employee_id, SkillIDP.id)
        .all()
    )
    i_rows = []
    for r in idps:
        e = people.get(r.employee_id)
        if not e:
            continue
        i_rows.append(_filled(
            IDP_HEADERS,
            employee_code=e.employee_code, name=e.live_name, unit=e.unit_code,
            category=r.competency.category if r.competency else '',
            competency=r.competency.name if r.competency else '',
            required_level=r.required_level, actual_level=r.actual_level, gap=r.gap,
            priority=r.priority, action_text=r.action_text, learning_method=r.learning_method,
            owner_name=r.owner_name,
            due_date=r.due_date.isoformat() if r.due_date else '',
            status=r.status, follow_up=r.follow_up,
        ))
    promos = SkillPromotion.query.filter_by(cycle_id=cycle.id).order_by(SkillPromotion.employee_id).all()
    p_rows = []
    for r in promos:
        e = people.get(r.employee_id)
        if not e:
            continue
        p_rows.append(_filled(
            PROMOTION_HEADERS,
            employee_code=e.employee_code, name=e.live_name, unit=e.unit_code,
            department=e.live_department, jl=e.live_jl, position=e.live_position,
            jd_code=e.jd_code, role_tenure_years=r.role_tenure_years,
            weighted_rating=r.weighted_rating, rating_years=r.rating_years,
            rating_confidence=r.rating_confidence, talent_indicator=r.talent_indicator,
            evidence_index=r.evidence_index, evidence_level=r.evidence_level,
            assessment_complete=1 if r.assessment_complete else 0,
            critical_gaps=r.critical_gaps, development_gaps=r.development_gaps,
            system_readiness=r.system_readiness, target_position=r.target_position,
            target_jl=r.target_jl, manager_recommendation=r.manager_recommendation,
            committee_decision=r.committee_decision,
            effective_date=r.effective_date.isoformat() if r.effective_date else '',
            comments=r.comments,
        ))
    e_rows = [
        _filled(
            EMPLOYEE_HEADERS,
            employee_code=e.employee_code, name=e.live_name, position=e.live_position,
            jl=e.live_jl, unit=e.unit_code, department=e.live_department,
            track=e.track, jd_code=e.jd_code,
        )
        for e in people.values()
    ]
    for title in ('Assessment', 'IDP', 'Promotion', 'Employees'):
        if title in wb.sheetnames:
            del wb[title]
    _write_sheet(wb, 'Assessment', ASSESSMENT_HEADERS, a_rows)
    _write_sheet(wb, 'IDP', IDP_HEADERS, i_rows)
    _write_sheet(wb, 'Promotion', PROMOTION_HEADERS, p_rows)
    _write_sheet(wb, 'Employees', EMPLOYEE_HEADERS, e_rows)
    if 'คำแนะนำ' in wb.sheetnames:
        wb['คำแนะนำ']['A2'] = f'ส่งออกจากรอบ {cycle.code} — {cycle.name}'
    _apply_template_validations(wb)
    return wb


def _iter_mapped_rows(ws):
    rows = list(ws.iter_rows(min_row=1, values_only=True))
    if not rows:
        return [], {}
    idx = _header_index(rows[0])
    if 'employee_code' not in idx:
        for probe in rows[:3]:
            idx = _header_index(probe)
            if 'employee_code' in idx:
                break
        start = 1
        for i, probe in enumerate(rows[:3]):
            if _header_index(probe).get('employee_code') is not None:
                start = i + 1
                idx = _header_index(probe)
                break
        data = rows[start:]
    else:
        data = rows[1:]
    return data, idx


def _pick_sheet(wb, *aliases):
    names = {n.lower(): n for n in wb.sheetnames}
    for alias in aliases:
        if alias in wb.sheetnames:
            return wb[alias]
        found = names.get(alias.lower())
        if found:
            return wb[found]
    return None


def import_template_workbook(path, cycle, stats=None):
    stats = stats if stats is not None else {}
    wb = openpyxl.load_workbook(path, data_only=True)
    comp_cache = {c.name: c for c in SkillCompetency.query.all()}

    emp_sheet = _pick_sheet(wb, 'Employees', 'Employee', 'พนักงาน')
    if emp_sheet is not None:
        n = 0
        data, idx = _iter_mapped_rows(emp_sheet)
        if idx.get('employee_code') is not None:
            for row in data:
                code = _row_get(row, idx, 'employee_code')
                if _is_sample_code(code) or not _txt(code):
                    continue
                if upsert_employee_from_row(
                    code,
                    name=_txt(_row_get(row, idx, 'name')),
                    unit=_txt(_row_get(row, idx, 'unit')),
                    dept=_txt(_row_get(row, idx, 'department')),
                    jl=_txt(_row_get(row, idx, 'jl')),
                    track=_txt(_row_get(row, idx, 'track')),
                    jd_code=_txt(_row_get(row, idx, 'jd_code')),
                    position=_txt(_row_get(row, idx, 'position')),
                ):
                    n += 1
            db.session.flush()
            stats['employees'] = n

    assess_sheet = _pick_sheet(wb, 'Assessment', 'ประเมิน')
    if assess_sheet is not None:
        data, idx = _iter_mapped_rows(assess_sheet)
        if idx.get('employee_code') is not None and idx.get('competency') is not None:
            cache = {
                (a.employee_id, a.competency_id): a
                for a in SkillAssessment.query.filter_by(cycle_id=cycle.id).all()
            }
            n = 0
            for row in data:
                code = _row_get(row, idx, 'employee_code')
                if _is_sample_code(code) or not _txt(code):
                    continue
                cname = _txt(_row_get(row, idx, 'competency'))
                if not cname:
                    continue
                emp = upsert_employee_from_row(
                    code,
                    name=_txt(_row_get(row, idx, 'name')),
                    unit=_txt(_row_get(row, idx, 'unit')),
                    dept=_txt(_row_get(row, idx, 'department')),
                    jl=_txt(_row_get(row, idx, 'jl')),
                    track=_txt(_row_get(row, idx, 'track')),
                    jd_code=_txt(_row_get(row, idx, 'jd_code')),
                    position=_txt(_row_get(row, idx, 'position')),
                )
                if emp is None:
                    continue
                cat = _txt(_row_get(row, idx, 'category')) or 'Functional'
                comp = _comp(cname, cat, cat, comp_cache)
                rec = cache.get((emp.id, comp.id))
                if rec is None:
                    rec = SkillAssessment(cycle_id=cycle.id, employee_id=emp.id, competency_id=comp.id)
                    db.session.add(rec)
                    cache[(emp.id, comp.id)] = rec
                rec.jd_code = _txt(_row_get(row, idx, 'jd_code')) or emp.jd_code
                rec.expected_behavior = _txt(_row_get(row, idx, 'expected_behavior')) or None
                rec.required_level = parse_level(_row_get(row, idx, 'required_level'))
                rec.actual_level = parse_level(_row_get(row, idx, 'actual_level'))
                rec.evidence_index = parse_float(_row_get(row, idx, 'evidence_index'))
                rec.evidence_level = parse_level(_row_get(row, idx, 'evidence_level'))
                apply_assessment_math(rec)
                rec.evidence_note = _txt(_row_get(row, idx, 'evidence_note')) or None
                rec.development_action = _live_action(_row_get(row, idx, 'development_action'))
                rec.due_date = parse_date(_row_get(row, idx, 'due_date'))
                rec.assessor_name = _txt(_row_get(row, idx, 'assessor')) or None
                rec.review_status = 'Imported'
                n += 1
                if n % 400 == 0:
                    db.session.flush()
            db.session.flush()
            stats['assessments'] = n

    idp_sheet = _pick_sheet(wb, 'IDP', 'แผนพัฒนา')
    if idp_sheet is not None:
        data, idx = _iter_mapped_rows(idp_sheet)
        if idx.get('employee_code') is not None and idx.get('competency') is not None:
            cache = {
                (i.employee_id, i.competency_id): i
                for i in SkillIDP.query.filter_by(cycle_id=cycle.id).all()
            }
            n = 0
            for row in data:
                code = _row_get(row, idx, 'employee_code')
                if _is_sample_code(code) or not _txt(code):
                    continue
                cname = _txt(_row_get(row, idx, 'competency'))
                if not cname:
                    continue
                emp = upsert_employee_from_row(
                    code,
                    name=_txt(_row_get(row, idx, 'name')),
                    unit=_txt(_row_get(row, idx, 'unit')),
                )
                if emp is None:
                    continue
                cat = _txt(_row_get(row, idx, 'category')) or 'Functional'
                comp = _comp(cname, cat, cat, comp_cache)
                rec = cache.get((emp.id, comp.id))
                if rec is None:
                    rec = SkillIDP(cycle_id=cycle.id, employee_id=emp.id, competency_id=comp.id)
                    db.session.add(rec)
                    cache[(emp.id, comp.id)] = rec
                rec.required_level = parse_level(_row_get(row, idx, 'required_level'))
                rec.actual_level = parse_level(_row_get(row, idx, 'actual_level'))
                rec.gap = parse_level(_row_get(row, idx, 'gap'))
                if rec.gap is None and rec.required_level is not None and rec.actual_level is not None:
                    rec.gap = rec.required_level - rec.actual_level
                rec.priority = _txt(_row_get(row, idx, 'priority')) or None
                rec.action_text = _live_action(
                    _row_get(row, idx, 'action_text') or _row_get(row, idx, 'development_action')
                )
                rec.learning_method = _txt(_row_get(row, idx, 'learning_method')) or None
                rec.owner_name = _txt(_row_get(row, idx, 'owner_name')) or None
                rec.due_date = parse_date(_row_get(row, idx, 'due_date'))
                rec.status = _txt(_row_get(row, idx, 'status')) or 'Open'
                rec.follow_up = _txt(_row_get(row, idx, 'follow_up')) or None
                n += 1
            db.session.flush()
            stats['idps'] = n

    promo_sheet = _pick_sheet(wb, 'Promotion', 'เลื่อนตำแหน่ง')
    if promo_sheet is not None:
        data, idx = _iter_mapped_rows(promo_sheet)
        if idx.get('employee_code') is not None:
            cache = {p.employee_id: p for p in SkillPromotion.query.filter_by(cycle_id=cycle.id).all()}
            n = 0
            for row in data:
                code = _row_get(row, idx, 'employee_code')
                if _is_sample_code(code) or not _txt(code):
                    continue
                emp = upsert_employee_from_row(
                    code,
                    name=_txt(_row_get(row, idx, 'name')),
                    unit=_txt(_row_get(row, idx, 'unit')),
                    dept=_txt(_row_get(row, idx, 'department')),
                    jl=_txt(_row_get(row, idx, 'jl')),
                    jd_code=_txt(_row_get(row, idx, 'jd_code')),
                    position=_txt(_row_get(row, idx, 'position')),
                )
                if emp is None:
                    continue
                rec = cache.get(emp.id)
                if rec is None:
                    rec = SkillPromotion(cycle_id=cycle.id, employee_id=emp.id)
                    db.session.add(rec)
                    cache[emp.id] = rec
                rec.role_tenure_years = parse_float(_row_get(row, idx, 'role_tenure_years'))
                rec.weighted_rating = parse_float(_row_get(row, idx, 'weighted_rating'))
                rec.rating_years = int(parse_float(_row_get(row, idx, 'rating_years')) or 0)
                rec.rating_confidence = _txt(_row_get(row, idx, 'rating_confidence')) or None
                rec.talent_indicator = _txt(_row_get(row, idx, 'talent_indicator')) or None
                rec.evidence_index = parse_float(_row_get(row, idx, 'evidence_index'))
                rec.evidence_level = parse_level(_row_get(row, idx, 'evidence_level'))
                complete = _txt(_row_get(row, idx, 'assessment_complete')).lower()
                rec.assessment_complete = complete in ('1', '1.0', 'true', 'yes', 'y')
                rec.critical_gaps = int(parse_float(_row_get(row, idx, 'critical_gaps')) or 0)
                rec.development_gaps = int(parse_float(_row_get(row, idx, 'development_gaps')) or 0)
                rec.system_readiness = _txt(_row_get(row, idx, 'system_readiness')) or calc_system_readiness(
                    rec.assessment_complete, rec.rating_confidence, rec.critical_gaps, rec.development_gaps
                )
                rec.target_position = _txt(_row_get(row, idx, 'target_position')) or None
                rec.target_jl = _txt(_row_get(row, idx, 'target_jl')) or None
                rec.manager_recommendation = _txt(_row_get(row, idx, 'manager_recommendation')) or 'Pending'
                rec.committee_decision = _txt(_row_get(row, idx, 'committee_decision')) or 'Pending'
                rec.effective_date = parse_date(_row_get(row, idx, 'effective_date'))
                rec.comments = _txt(_row_get(row, idx, 'comments')) or None
                n += 1
            db.session.flush()
            stats['promotions'] = n

    wb.close()
    return stats


def looks_like_template(path):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    names = set(wb.sheetnames)
    wb.close()
    template_names = {'Assessment', 'IDP', 'Promotion', 'Employees', 'ประเมิน', 'แผนพัฒนา'}
    return bool(names & template_names)


def import_assessment_any(path, cycle, stats=None):
    from app.skill_import import extract_skill_workbook
    return extract_skill_workbook(path, cycle=cycle, stats=stats)
