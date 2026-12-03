"""แฟ้ม PDF ผู้สมัคร: ข้อมูลในระบบ และเอกสารที่อัปโหลด"""
from __future__ import annotations

import html
import io
import os
from datetime import date, datetime

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.recruit_service import STAGE_LABEL

FONT = 'RecruitPrompt'
FONT_BOLD = 'RecruitPromptBold'
_FONT_READY = False

GREEN = colors.HexColor('#146c54')
INK = colors.HexColor('#17211c')
MUTED = colors.HexColor('#5c6b64')
LINE = colors.HexColor('#d7e3dc')
BAND = colors.HexColor('#f3faf6')
PAGE_W, PAGE_H = A4
MAX_ATTACHMENT_PAGES = 25

_REC = {'hire': 'รับ', 'compare': 'เปรียบเทียบต่อ', 'pass': 'ไม่ผ่าน'}
_OFFER = {
    'draft': 'ร่าง', 'pending_owner': 'รอเจ้าของระบบ', 'approved': 'อนุมัติแล้ว',
    'expired': 'หมดอายุ', 'declined': 'ผู้สมัครไม่รับ',
}


def _register_fonts():
    global _FONT_READY
    if _FONT_READY:
        return
    from flask import current_app
    folder = os.path.join(current_app.static_folder, 'fonts')
    regular = os.path.join(folder, 'Prompt-Regular.ttf')
    bold = os.path.join(folder, 'Prompt-SemiBold.ttf')
    if not os.path.isfile(regular):
        raise RuntimeError('ไม่พบฟอนต์สำหรับเอกสารผู้สมัคร')
    pdfmetrics.registerFont(TTFont(FONT, regular))
    pdfmetrics.registerFont(TTFont(FONT_BOLD, bold if os.path.isfile(bold) else regular))
    pdfmetrics.registerFontFamily(FONT, normal=FONT, bold=FONT_BOLD, italic=FONT, boldItalic=FONT_BOLD)
    _FONT_READY = True


def _styles():
    base = dict(fontName=FONT, textColor=INK, alignment=TA_LEFT)
    return {
        'name': ParagraphStyle('rc_name', fontSize=16, leading=21, fontName=FONT_BOLD, textColor=INK),
        'meta': ParagraphStyle('rc_meta', fontSize=9, leading=13, textColor=MUTED, **{k: v for k, v in base.items() if k != 'textColor'}),
        'section': ParagraphStyle('rc_section', fontSize=11, leading=14, fontName=FONT_BOLD, textColor=colors.white),
        'label': ParagraphStyle('rc_label', fontSize=8.5, leading=11, textColor=MUTED, fontName=FONT),
        'value': ParagraphStyle('rc_value', fontSize=9.5, leading=13, fontName=FONT, textColor=INK),
        'body': ParagraphStyle('rc_body', fontSize=9.5, leading=14, fontName=FONT, textColor=INK),
        'note': ParagraphStyle('rc_note', fontSize=8.5, leading=12, fontName=FONT, textColor=MUTED),
    }


def _esc(value):
    if value is None or value == '':
        return '—'
    return html.escape(str(value)).replace('\n', '<br/>')


def _date(value):
    if isinstance(value, datetime):
        return value.strftime('%d/%m/%Y %H:%M')
    if isinstance(value, date):
        return value.strftime('%d/%m/%Y')
    return ''


def _money(value):
    try:
        number = int(value or 0)
    except (TypeError, ValueError):
        return ''
    if number <= 0:
        return ''
    return f'{number:,} บาท'


def _text(value):
    return str(value).strip() if value not in (None, '') else ''


def _paint(canvas, doc):
    canvas.saveState()
    canvas.setFillColor(GREEN)
    canvas.rect(0, PAGE_H - 12 * mm, PAGE_W, 12 * mm, fill=1, stroke=0)
    canvas.setFillColor(colors.white)
    canvas.setFont(FONT, 9)
    canvas.drawString(14 * mm, PAGE_H - 8 * mm, 'TVOP Smart Recruit  ·  แฟ้มผู้สมัคร')
    canvas.setFillColor(MUTED)
    canvas.setFont(FONT, 8)
    canvas.drawString(14 * mm, 8 * mm, 'เอกสารภายใน ใช้เพื่อการสรรหาเท่านั้น')
    canvas.drawRightString(PAGE_W - 14 * mm, 8 * mm, str(canvas.getPageNumber()))
    canvas.restoreState()


def _section(styles, title):
    table = Table([[Paragraph(_esc(title), styles['section'])]], colWidths=[182 * mm])
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), GREEN),
        ('LEFTPADDING', (0, 0), (-1, -1), 8),
        ('RIGHTPADDING', (0, 0), (-1, -1), 8),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
    ]))
    return table


def _facts(styles, pairs):
    rows = []
    for label, value in pairs:
        shown = _text(value) or '—'
        rows.append([
            Paragraph(_esc(label), styles['label']),
            Paragraph(_esc(shown), styles['value']),
        ])
    table = Table(rows, colWidths=[42 * mm, 140 * mm])
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.white),
        ('ROWBACKGROUNDS', (0, 0), (-1, -1), [colors.white, BAND]),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('LINEBELOW', (0, 0), (-1, -1), 0.3, LINE),
    ]))
    return table


def _block(styles, text):
    return Paragraph(_esc(_text(text) or '—'), styles['body'])


def _resume_file(cand):
    path = (cand.resume_path or '').replace('\\', '/').strip()
    if not path.startswith('uploads/recruit/') or '..' in path:
        return None, None
    from flask import current_app
    abs_path = os.path.join(current_app.static_folder, path.replace('/', os.sep))
    if not os.path.isfile(abs_path):
        return None, None
    ext = path.rsplit('.', 1)[-1].lower()
    return abs_path, ext


def _image_source(abs_path, ext):
    if ext in ('png', 'jpg', 'jpeg'):
        return abs_path
    from PIL import Image as PILImage
    image = PILImage.open(abs_path)
    if image.mode not in ('RGB', 'L'):
        image = image.convert('RGB')
    buf = io.BytesIO()
    image.save(buf, format='PNG')
    buf.seek(0)
    return buf


def _fit_image(source):
    img = Image(source)
    max_w, max_h = 170 * mm, 230 * mm
    scale = min(max_w / float(img.imageWidth), max_h / float(img.imageHeight), 1)
    img.drawWidth = img.imageWidth * scale
    img.drawHeight = img.imageHeight * scale
    return img


def _docx_parts(abs_path):
    from docx import Document
    doc = Document(abs_path)
    lines = [p.text.strip() for p in doc.paragraphs if p.text and p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells if cell.text and cell.text.strip()]
            if cells:
                lines.append(' | '.join(cells))
    images = []
    for rel in doc.part.rels.values():
        if 'image' in rel.reltype:
            images.append(rel.target_part.blob)
    return lines, images


def _candidate_story(cand, styles, referrer):
    req = cand.requisition
    story = [
        Paragraph(_esc(cand.full_name), styles['name']),
        Paragraph(_esc(' · '.join(filter(None, [
            cand.code,
            STAGE_LABEL.get(cand.stage, cand.stage),
            req.title if req else '',
            req.req_no if req else '',
        ]))), styles['meta']),
        Spacer(1, 4 * mm),
        _section(styles, 'ข้อมูลผู้สมัคร'),
        _facts(styles, [
            ('รหัส', cand.code),
            ('อีเมล', cand.email),
            ('โทรศัพท์', cand.phone),
            ('ที่อยู่', cand.location),
            ('แหล่งที่มา', cand.source),
            ('ขั้น', STAGE_LABEL.get(cand.stage, cand.stage)),
            ('PDPA', 'ยินยอมแล้ว' if cand.pdpa == 'valid' else 'รอเอกสาร'),
            ('ข้อมูลซ้ำ', 'อาจซ้ำกับผู้สมัครอื่น' if cand.is_duplicate else ''),
            ('ผู้แนะนำ', referrer),
            ('สมัครเมื่อ', _date(cand.created_at)),
            ('กิจกรรมล่าสุด', _date(cand.last_activity_at)),
            ('รับเข้าเมื่อ', _date(cand.hired_at)),
        ]),
        Spacer(1, 3 * mm),
        _section(styles, 'ตำแหน่งที่สมัคร'),
        _facts(styles, [
            ('ตำแหน่ง', req.title if req else ''),
            ('เลขที่', req.req_no if req else ''),
            ('แผนก', req.department if req else ''),
            ('บริษัท', req.company if req else ''),
            ('ระดับ', req.jl if req else ''),
        ]),
        Spacer(1, 3 * mm),
        _section(styles, 'การศึกษา'),
        _facts(styles, [
            ('วุฒิ', cand.degree or cand.education),
            ('สาขา', cand.major),
            ('สถาบัน', cand.university),
            ('ปีที่จบ', cand.graduation_year),
            ('GPA', cand.gpa),
            ('ประกาศนียบัตร', cand.certificate),
            ('ข้อความการศึกษา', cand.education),
        ]),
        Spacer(1, 3 * mm),
        _section(styles, 'การทำงาน'),
        _facts(styles, [
            ('ตำแหน่งปัจจุบัน', cand.current_title),
            ('บริษัทปัจจุบัน', cand.current_company),
            ('ช่วงเวลา', cand.employment_period),
            ('ตำแหน่งก่อนหน้า', cand.previous_title),
            ('บริษัทก่อนหน้า', cand.previous_company),
            ('ช่วงเวลาก่อนหน้า', cand.previous_period),
            ('ประสบการณ์', f'{cand.experience_years} ปี' if cand.experience_years else ''),
            ('พร้อมเริ่มงาน', f'{cand.available_days} วัน' if cand.available_days else ''),
        ]),
        Spacer(1, 3 * mm),
        _section(styles, 'เงินเดือนและข้อเสนอ'),
        _facts(styles, [
            ('เงินเดือนปัจจุบัน', _money(cand.current_salary)),
            ('เงินเดือนที่คาดหวัง', _money(cand.expected_salary)),
            ('เงินเดือนที่เสนอ', _money(cand.offer_salary)),
            ('สถานะข้อเสนอ', _OFFER.get(cand.offer_status, cand.offer_status)),
            ('เลขที่ข้อเสนอ', cand.offer_ref),
            ('เหตุผลข้อเสนอ', cand.offer_reason),
            ('หมดเขตข้อเสนอ', _date(cand.offer_expires)),
            ('อนุมัติข้อเสนอ', _date(cand.offer_approved_on)),
            ('วันเริ่มงาน', _date(cand.start_date)),
        ]),
        Spacer(1, 3 * mm),
        _section(styles, 'คะแนน'),
        _facts(styles, [
            ('ความตรงตำแหน่ง', f'{cand.jd_match or 0}%'),
            ('HR Interview', f'{cand.score_hr or 0}%'),
            ('SIIQ Fit', f'{cand.score_siiq or 0}%'),
        ]),
        Spacer(1, 3 * mm),
        _section(styles, 'ทักษะ'),
        _block(styles, cand.skills),
        Spacer(1, 2 * mm),
        _section(styles, 'ผลงาน'),
        _block(styles, cand.achievements),
        Spacer(1, 2 * mm),
        _section(styles, 'สรุปหน้าที่'),
        _block(styles, cand.summary),
        Spacer(1, 3 * mm),
        _section(styles, 'Talent Pool และการส่งต่องาน'),
        _facts(styles, [
            ('แท็ก', cand.pool_tags),
            ('ติดต่อได้อีกครั้ง', _date(cand.pool_ready_on)),
            ('เหตุผลที่ยังไม่รับ', cand.pool_reason),
            ('ไซส์ยูนิฟอร์ม', cand.uniform_size),
            ('พี่เลี้ยง', cand.buddy_name),
            ('บันทึกอบรม', cand.training_note),
        ]),
    ]

    story.extend([Spacer(1, 3 * mm), _section(styles, 'ลำดับการสรรหา')])
    activities = list(reversed(list(cand.activities or [])))
    if activities:
        for act in activities:
            line = f"{_date(act.happened_at)}  {act.title}"
            if act.detail:
                line += f" — {act.detail}"
            story.append(Paragraph(_esc(line), styles['body']))
    else:
        story.append(_block(styles, ''))

    story.extend([Spacer(1, 3 * mm), _section(styles, 'สัมภาษณ์และใบบันทึกคะแนน')])
    if cand.interviews:
        for interview in cand.interviews:
            bits = [
                interview.title,
                _date(interview.starts_at),
                interview.interviewer,
                interview.place or '',
                interview.status or '',
            ]
            story.append(Paragraph(_esc(' · '.join(b for b in bits if b)), styles['body']))
            if interview.note:
                story.append(Paragraph(_esc(interview.note), styles['note']))
            for card in interview.cards or []:
                story.append(Paragraph(_esc(
                    f"{card.reviewer_name}: ฝีมือ {card.skill} · ปลอดภัย {card.safety} · "
                    f"แก้ปัญหา {card.problem} · สื่อสาร {card.communication} · นำทีม {card.leadership} · "
                    f"{_REC.get(card.recommendation, card.recommendation)}"
                    + (f" — {card.evidence}" if card.evidence else '')
                ), styles['note']))
    else:
        story.append(_block(styles, ''))
    return story


def _attachment_story(cand, styles, holders):
    abs_path, ext = _resume_file(cand)
    story = [Spacer(1, 3 * mm), _section(styles, 'เอกสารแนบ')]
    if not abs_path:
        story.append(Paragraph('ยังไม่มีไฟล์แนบ', styles['body']))
        return story, None
    story.append(Paragraph(_esc(f"ไฟล์: {cand.resume_name or os.path.basename(abs_path)}"), styles['body']))
    if ext in ('png', 'jpg', 'jpeg', 'gif', 'webp'):
        try:
            story.append(Spacer(1, 2 * mm))
            story.append(_fit_image(_image_source(abs_path, ext)))
        except Exception:
            story.append(Paragraph('เปิดไฟล์รูปนี้ใส่ในเอกสารไม่ได้', styles['note']))
        return story, None
    if ext == 'docx':
        try:
            lines, images = _docx_parts(abs_path)
        except Exception:
            story.append(Paragraph('อ่านไฟล์ Word ไม่ได้', styles['note']))
            return story, None
        story.append(Spacer(1, 2 * mm))
        story.append(_block(styles, '\n'.join(lines) if lines else 'ไฟล์ Word ไม่มีข้อความ'))
        for blob in images[:8]:
            buf = io.BytesIO(blob)
            holders.append(buf)
            try:
                story.append(Spacer(1, 2 * mm))
                story.append(_fit_image(buf))
            except Exception:
                continue
        return story, None
    if ext == 'pdf':
        story.append(Paragraph('หน้าถัดไปคือไฟล์ PDF ที่ผู้สมัครอัปโหลด', styles['note']))
        return story, abs_path
    story.append(Paragraph('ไฟล์ชนิดนี้เปิดในแฟ้ม PDF ไม่ได้ ให้ดาวน์โหลดจากหน้าผู้สมัคร', styles['note']))
    return story, None


def _render(story):
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=14 * mm, rightMargin=14 * mm,
        topMargin=18 * mm, bottomMargin=16 * mm,
        title='แฟ้มผู้สมัคร TVOP Smart Recruit',
    )
    doc.build(story, onFirstPage=_paint, onLaterPages=_paint)
    return buf.getvalue()


def _append_pdf(writer, payload):
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(payload) if isinstance(payload, (bytes, bytearray)) else payload)
    if getattr(reader, 'is_encrypted', False):
        reader.decrypt('')
    pages = list(reader.pages)
    extra = pages[MAX_ATTACHMENT_PAGES:]
    for page in pages[:MAX_ATTACHMENT_PAGES]:
        writer.add_page(page)
    return len(extra)


def build_candidates_pdf(candidates, referrers=None):
    """สร้าง PDF รวมผู้สมัครที่ส่งเข้ามา ตามลำดับรายการ"""
    _register_fonts()
    from pypdf import PdfWriter
    styles = _styles()
    referrers = referrers or {}
    writer = PdfWriter()
    holders = []
    for cand in candidates:
        story = _candidate_story(cand, styles, referrers.get(cand.referred_by_id, ''))
        extra, pdf_path = _attachment_story(cand, styles, holders)
        story.extend(extra)
        _append_pdf(writer, _render(story))
        if pdf_path:
            try:
                with open(pdf_path, 'rb') as handle:
                    skipped = _append_pdf(writer, handle.read())
            except Exception:
                note = _render([
                    _section(styles, 'เอกสารแนบ'),
                    Paragraph(_esc(f"เปิดไฟล์ {cand.resume_name or 'PDF'} ไม่ได้"), styles['body']),
                ])
                _append_pdf(writer, note)
                skipped = 0
            if skipped:
                note = _render([Paragraph(
                    _esc(f'ไฟล์แนบมีอีก {skipped} หน้าที่ไม่ได้ใส่ในแฟ้มนี้'), styles['note']
                )])
                _append_pdf(writer, note)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()
