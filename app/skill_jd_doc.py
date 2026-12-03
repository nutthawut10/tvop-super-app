"""JD Print document — shared payload, Excel and PDF 1:1 export."""
from __future__ import annotations

import html
import io
import os
import re
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.skill_logic import jd_matrix_payload

COMPANY = 'บริษัท ธนากรผลิตภัณฑ์น้ำมันพืช จำกัด'
NAVY = '1B365D'
CYAN = 'D0E2F3'
GREEN = 'D9EAD3'
LABEL = 'F3F6F8'
LINE = 'B0B7C3'


def split_lines(text):
    if not text:
        return []
    items = []
    for raw in str(text).replace('\r\n', '\n').split('\n'):
        s = raw.strip()
        if not s:
            continue
        s = re.sub(r'^\d+[\.\)\-]\s*', '', s)
        items.append(s)
    return items


def _txt(value):
    return (str(value).strip() if value not in (None, '') else '') or ''


def jd_document(jd, grouped=None):
    grouped = grouped if grouped is not None else jd_matrix_payload(jd)
    return {
        'jd': jd,
        'company': COMPANY,
        'code': jd.jd_code,
        'position': jd.position,
        'title_bar': f'{jd.jd_code} | {jd.position}',
        'info_rows': [
            ('ชื่อตำแหน่ง / Position Name', jd.position),
            ('สายงาน / Line of Work', jd.line_name),
            ('ฝ่าย/ฟังก์ชัน / Function', jd.function_name),
            ('หน่วยงาน / Unit', jd.department),
            ('ส่วน/แผนก / Section', jd.section),
            ('Job Level', jd.jl_uc),
            ('Career Track', jd.track),
            ('ขึ้นตรงต่อ / Reports to', jd.reports_to),
        ],
        'purpose': jd.role_purpose,
        'duties': split_lines(jd.key_duties),
        'duties_raw': jd.key_duties,
        'kra': jd.kra,
        'scope_rows': [
            ('ผู้ใต้บังคับบัญชา / People Scope', jd.people_scope),
            ('ขอบเขตการตัดสินใจ / Decision Scope', jd.decision_scope),
            ('ขอบเขตผลกระทบ / Impact Scope', jd.impact_scope),
            ('ความซับซ้อนของงาน / Job Complexity', jd.job_complexity),
        ],
        'work_rows': [
            ('สถานที่ปฏิบัติงาน / Work Location', jd.work_location),
            ('เวลาปฏิบัติงาน / Working Time', jd.working_time),
        ],
        'auth_rows': [
            ('อำนาจตัดสินใจ / Decision Authority', jd.decision_authority),
            ('อำนาจปฏิบัติงาน / Operational Authority', jd.operational_authority),
        ],
        'qual_rows': [
            ('การศึกษา / Education', jd.education),
            ('ประสบการณ์ / Experience', jd.experience),
            ('ใบรับรอง / Certificate', jd.certificate),
            ('ภาษา / Language', jd.language),
        ],
        'comp_text': [
            ('Core', jd.core_text),
            ('Leadership', jd.leadership_text),
            ('Functional', jd.functional_text),
        ],
        'coord_rows': [
            ('ภายใน / Internal', jd.internal_coord),
            ('ภายนอก / External', jd.external_coord),
        ],
        'challenge_rows': [
            ('ภายใน / Internal', jd.internal_challenges),
            ('ภายนอก / External', jd.external_challenges),
        ],
        'meta_rows': [
            ('สถานะเอกสาร / Status', jd.approval_status),
            ('Revision', jd.revision),
            ('Functional Profile', jd.functional_profile),
            ('ผู้อนุมัติ / Reviewer', jd.reviewer),
            ('วันที่อนุมัติ / Approval Date', jd.approval_date.strftime('%d/%m/%Y') if jd.approval_date else ''),
            ('ฐานการรายงาน / Reporting Basis', jd.reporting_basis),
        ],
        'grouped': grouped,
    }


# --- Excel -----------------------------------------------------------------

def _fill(hex_color):
    return PatternFill('solid', fgColor=hex_color)


def export_jd_excel(jd, grouped=None):
    doc = jd_document(jd, grouped)
    wb = Workbook()
    ws = wb.active
    ws.title = 'JD Print'
    ws.page_setup.orientation = 'portrait'
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.leftMargin = 0.4
    ws.page_setup.rightMargin = 0.4
    ws.page_setup.topMargin = 0.4
    ws.page_setup.bottomMargin = 0.4
    for col, width in enumerate((22, 22, 18, 18, 18, 18), 1):
        ws.column_dimensions[get_column_letter(col)].width = width

    thin = Border(
        left=Side(style='thin', color=LINE),
        right=Side(style='thin', color=LINE),
        top=Side(style='thin', color=LINE),
        bottom=Side(style='thin', color=LINE),
    )
    center = Alignment(horizontal='center', vertical='center', wrap_text=True)
    left = Alignment(horizontal='left', vertical='center', wrap_text=True)
    white = Font(name='Tahoma', bold=True, color='FFFFFF', size=12)
    dark = Font(name='Tahoma', bold=True, color='1B365D', size=11)
    body = Font(name='Tahoma', size=10, color='1A1A1A')
    label_font = Font(name='Tahoma', bold=True, size=10, color='1B365D')

    def merge_row(r, text, fill, font, height=22, align=center):
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=6)
        cell = ws.cell(r, 1, text)
        cell.fill = fill
        cell.font = font
        cell.alignment = align
        cell.border = thin
        for c in range(2, 7):
            ws.cell(r, c).fill = fill
            ws.cell(r, c).border = thin
        ws.row_dimensions[r].height = height
        return r + 1

    def kv_row(r, label, value, min_height=20):
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=2)
        ws.merge_cells(start_row=r, start_column=3, end_row=r, end_column=6)
        a = ws.cell(r, 1, label or '')
        a.fill = _fill(LABEL)
        a.font = label_font
        a.alignment = left
        a.border = thin
        ws.cell(r, 2).fill = _fill(LABEL)
        ws.cell(r, 2).border = thin
        b = ws.cell(r, 3, value or '')
        b.font = body
        b.alignment = left
        b.border = thin
        for c in range(4, 7):
            ws.cell(r, c).border = thin
        text = str(value or '')
        ws.row_dimensions[r].height = max(min_height, 16 + 12 * (text.count('\n') + len(text) // 70))
        return r + 1

    def text_row(r, value, min_height=36):
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=6)
        cell = ws.cell(r, 1, value or '')
        cell.font = body
        cell.alignment = Alignment(horizontal='left', vertical='top', wrap_text=True)
        cell.border = thin
        for c in range(2, 7):
            ws.cell(r, c).border = thin
        text = str(value or '')
        ws.row_dimensions[r].height = max(min_height, 18 + 13 * (text.count('\n') + max(len(text) // 80, 1)))
        return r + 1

    r = 1
    r = merge_row(r, 'ใบกำหนดหน้าที่งาน / JOB DESCRIPTION (JD)', _fill(NAVY), white, 28)
    r = merge_row(r, COMPANY, _fill(CYAN), dark, 22)
    r = merge_row(r, doc['title_bar'], _fill(GREEN), Font(name='Tahoma', bold=True, color='1B4332', size=11), 22)
    r = merge_row(r, '1. ข้อมูลตำแหน่งงาน / Position Information', _fill(NAVY), white)
    for label, value in doc['info_rows']:
        r = kv_row(r, label, value)
    r = merge_row(r, '2. วัตถุประสงค์ของตำแหน่ง / Job Purpose', _fill(NAVY), white)
    r = text_row(r, doc['purpose'])
    r = merge_row(r, '3. หน้าที่และความรับผิดชอบหลัก / Key Duties & KRA', _fill(NAVY), white)
    r = merge_row(r, 'หน้าที่หลัก / Key Duties', _fill(CYAN), dark, 18)
    duties = '\n'.join(f'{i}. {line}' for i, line in enumerate(doc['duties'], 1)) or (doc['duties_raw'] or '')
    r = text_row(r, duties, 64)
    r = merge_row(r, 'ตัวชี้วัดผลงานหลัก / KRA', _fill(CYAN), dark, 18)
    r = text_row(r, doc['kra'])
    r = merge_row(r, '4. ขอบเขตความรับผิดชอบ / Responsibility Scope', _fill(NAVY), white)
    for label, value in doc['scope_rows']:
        r = kv_row(r, label, value, 28)
    r = merge_row(r, '5. สภาพการปฏิบัติงาน / Working Conditions', _fill(NAVY), white)
    for label, value in doc['work_rows']:
        r = kv_row(r, label, value)
    r = merge_row(r, '6. อำนาจหน้าที่ / Authority', _fill(NAVY), white)
    for label, value in doc['auth_rows']:
        r = kv_row(r, label, value, 28)
    r = merge_row(r, '7. คุณสมบัติ / Qualifications', _fill(NAVY), white)
    for label, value in doc['qual_rows']:
        r = kv_row(r, label, value, 28)
    r = merge_row(r, '8. สมรรถนะที่ต้องการ / Required Competencies', _fill(NAVY), white)
    for title, text in doc['comp_text']:
        r = merge_row(r, title, _fill(CYAN), dark, 18)
        r = text_row(r, text, 48)
    if doc['grouped']:
        r = merge_row(r, 'Skill Matrix ตามตำแหน่ง', _fill(CYAN), dark, 18)
        for cat, rows in doc['grouped'].items():
            lines = [f'{x.competency.name} — ระดับ {x.required_level}' for x in rows]
            r = kv_row(r, cat, '\n'.join(lines), 28)
    r = merge_row(r, '9. การประสานงาน / Coordination', _fill(NAVY), white)
    for label, value in doc['coord_rows']:
        r = kv_row(r, label, value, 28)
    r = merge_row(r, '10. ความท้าทาย / Challenges', _fill(NAVY), white)
    for label, value in doc['challenge_rows']:
        r = kv_row(r, label, value, 28)
    r = merge_row(r, '11. สถานะเอกสาร / Document Status', _fill(NAVY), white)
    for label, value in doc['meta_rows']:
        r = kv_row(r, label, value)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


# --- PDF -------------------------------------------------------------------

_FONT_READY = False
FONT = 'Prompt'
FONT_BOLD = 'PromptBold'


def _register_fonts():
    global _FONT_READY
    if _FONT_READY:
        return
    from flask import current_app
    folder = os.path.join(current_app.static_folder, 'fonts')
    regular = os.path.join(folder, 'Prompt-Regular.ttf')
    bold = os.path.join(folder, 'Prompt-SemiBold.ttf')
    if not os.path.isfile(regular):
        raise RuntimeError('ไม่พบฟอนต์ Prompt ใน app/static/fonts/')
    pdfmetrics.registerFont(TTFont(FONT, regular))
    pdfmetrics.registerFont(TTFont(FONT_BOLD, bold if os.path.isfile(bold) else regular))
    _FONT_READY = True


def _p(text, style):
    return Paragraph(html.escape(str(text or '')).replace('\n', '<br/>') or '&nbsp;', style)


def export_jd_pdf(jd, grouped=None):
    _register_fonts()
    doc = jd_document(jd, grouped)
    buf = io.BytesIO()
    story = []
    navy = colors.HexColor(f'#{NAVY}')
    cyan = colors.HexColor(f'#{CYAN}')
    green = colors.HexColor(f'#{GREEN}')
    label_bg = colors.HexColor(f'#{LABEL}')
    line = colors.HexColor(f'#{LINE}')
    ink = colors.HexColor('#1A1A1A')

    title = ParagraphStyle('jdTitle', fontName=FONT_BOLD, fontSize=13, textColor=colors.white, alignment=TA_CENTER, leading=17)
    bar = ParagraphStyle('jdBar', fontName=FONT_BOLD, fontSize=10, textColor=navy, alignment=TA_CENTER, leading=14)
    head = ParagraphStyle('jdHead', fontName=FONT_BOLD, fontSize=10, textColor=colors.white, alignment=TA_CENTER, leading=13)
    sub = ParagraphStyle('jdSub', fontName=FONT_BOLD, fontSize=9, textColor=navy, alignment=TA_LEFT, leading=12)
    label = ParagraphStyle('jdLabel', fontName=FONT_BOLD, fontSize=8, textColor=navy, alignment=TA_LEFT, leading=11)
    value = ParagraphStyle('jdVal', fontName=FONT, fontSize=8.5, textColor=ink, alignment=TA_LEFT, leading=12)
    body = ParagraphStyle('jdBody', fontName=FONT, fontSize=8.5, textColor=ink, alignment=TA_LEFT, leading=12)

    width = 190 * mm

    def banner(text, bg, style, h=10 * mm):
        t = Table([[_p(text, style)]], colWidths=[width], rowHeights=[h])
        t.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), bg),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
            ('RIGHTPADDING', (0, 0), (-1, -1), 6),
            ('BOX', (0, 0), (-1, -1), 0.4, line),
        ]))
        return t

    def kv_table(rows):
        data = [[_p(a, label), _p(b, value)] for a, b in rows]
        t = Table(data, colWidths=[62 * mm, 128 * mm])
        t.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (0, -1), label_bg),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('GRID', (0, 0), (-1, -1), 0.35, line),
            ('LEFTPADDING', (0, 0), (-1, -1), 5),
            ('RIGHTPADDING', (0, 0), (-1, -1), 5),
            ('TOPPADDING', (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ]))
        return t

    def block(text):
        t = Table([[_p(text, body)]], colWidths=[width])
        t.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('BOX', (0, 0), (-1, -1), 0.35, line),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
            ('RIGHTPADDING', (0, 0), (-1, -1), 6),
            ('TOPPADDING', (0, 0), (-1, -1), 6),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ]))
        return t

    story += [
        banner('ใบกำหนดหน้าที่งาน / JOB DESCRIPTION (JD)', navy, title, 12 * mm),
        banner(COMPANY, cyan, bar, 8 * mm),
        banner(doc['title_bar'], green, ParagraphStyle('jdGreen', parent=bar, textColor=colors.HexColor('#1B4332')), 8 * mm),
        banner('1. ข้อมูลตำแหน่งงาน / Position Information', navy, head),
        kv_table(doc['info_rows']),
        banner('2. วัตถุประสงค์ของตำแหน่ง / Job Purpose', navy, head),
        block(doc['purpose']),
        banner('3. หน้าที่และความรับผิดชอบหลัก / Key Duties & KRA', navy, head),
        banner('หน้าที่หลัก / Key Duties', cyan, sub, 7 * mm),
        block('\n'.join(f'{i}. {line}' for i, line in enumerate(doc['duties'], 1)) or doc['duties_raw']),
        banner('ตัวชี้วัดผลงานหลัก / KRA', cyan, sub, 7 * mm),
        block(doc['kra']),
        banner('4. ขอบเขตความรับผิดชอบ / Responsibility Scope', navy, head),
        kv_table(doc['scope_rows']),
        banner('5. สภาพการปฏิบัติงาน / Working Conditions', navy, head),
        kv_table(doc['work_rows']),
        banner('6. อำนาจหน้าที่ / Authority', navy, head),
        kv_table(doc['auth_rows']),
        banner('7. คุณสมบัติ / Qualifications', navy, head),
        kv_table(doc['qual_rows']),
        banner('8. สมรรถนะที่ต้องการ / Required Competencies', navy, head),
    ]
    for heading, text in doc['comp_text']:
        story.append(banner(heading, cyan, sub, 7 * mm))
        story.append(block(text))
    if doc['grouped']:
        story.append(banner('Skill Matrix ตามตำแหน่ง', cyan, sub, 7 * mm))
        matrix = []
        for cat, rows in doc['grouped'].items():
            matrix.append((cat, '\n'.join(f'{x.competency.name} — ระดับ {x.required_level}' for x in rows)))
        story.append(kv_table(matrix))
    story += [
        banner('9. การประสานงาน / Coordination', navy, head),
        kv_table(doc['coord_rows']),
        banner('10. ความท้าทาย / Challenges', navy, head),
        kv_table(doc['challenge_rows']),
        banner('11. สถานะเอกสาร / Document Status', navy, head),
        kv_table(doc['meta_rows']),
        Spacer(1, 6 * mm),
    ]
    def _footer(canvas, _doc):
        canvas.saveState()
        canvas.setFillColor(colors.HexColor('#64748b'))
        canvas.setFont(FONT, 7)
        canvas.drawString(16 * mm, 10 * mm, f'{doc["code"]}  {datetime.now().strftime("%d/%m/%Y")}')
        canvas.drawRightString(194 * mm, 10 * mm, f'หน้า {_doc.page}')
        canvas.restoreState()

    pdf = SimpleDocTemplate(
        buf, pagesize=A4, leftMargin=10 * mm, rightMargin=10 * mm,
        topMargin=10 * mm, bottomMargin=14 * mm, title=doc['title_bar'],
    )
    pdf.build(story, onFirstPage=_footer, onLaterPages=_footer)
    buf.seek(0)
    return buf.getvalue()
