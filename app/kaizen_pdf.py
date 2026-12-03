"""Generate Kaizen submission PDF exports with embedded photos."""

from __future__ import annotations

import html
import io
import os
from datetime import datetime

from flask import current_app
from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Image,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app import kaizen_workflow as kz_wf

WASTE_TYPE_LABELS = {
    'waiting': 'รอคอย (Waiting)',
    'motion': 'การเคลื่อนไหว (Motion)',
    'defect': 'ของเสีย (Defect)',
    'overprocessing': 'ทำเกินจำเป็น (Overprocessing)',
    'inventory': 'สินค้าคงคลัง (Inventory)',
    'transportation': 'การขนส่ง (Transportation)',
    'overproduction': 'ผลิตเกิน (Overproduction)',
    'unused_talent': 'ศักยภาพไม่ได้ใช้ (Unused Talent)',
    'other': 'อื่นๆ (Other)',
}

_FONT_READY = False
FONT = 'Prompt'
FONT_BOLD = 'PromptBold'
FONT_MEDIUM = 'PromptMedium'

PRIMARY = colors.HexColor('#10b981')
PRIMARY_DARK = colors.HexColor('#059669')
PRIMARY_SOFT = colors.HexColor('#ecfdf5')
TEXT = colors.HexColor('#0f172a')
TEXT_MUTED = colors.HexColor('#64748b')
BORDER = colors.HexColor('#e2e8f0')
CARD_BG = colors.HexColor('#f8fafc')
WARN = colors.HexColor('#f59e0b')
BEFORE_TINT = colors.HexColor('#fef2f2')
AFTER_TINT = colors.HexColor('#ecfdf5')
ADMIN_TINT = colors.HexColor('#eef2ff')


def _waste_label(value):
    if not value:
        return ''
    parts = [p.strip() for p in str(value).split(',') if p.strip()]
    return ', '.join(WASTE_TYPE_LABELS.get(p, p) for p in parts)


def _esc(value):
    if value is None:
        return ''
    return html.escape(str(value)).replace('\n', '<br/>')


def _static_abspath(relative_path):
    if not relative_path:
        return None
    rel = relative_path.replace('\\', '/').lstrip('/')
    if rel.startswith('static/'):
        rel = rel[7:]
    path = os.path.join(current_app.static_folder, rel.replace('/', os.sep))
    return path if os.path.isfile(path) else None


def _register_fonts():
    global _FONT_READY
    if _FONT_READY:
        return

    static_fonts = os.path.join(current_app.static_folder, 'fonts')
    regular = os.path.join(static_fonts, 'Prompt-Regular.ttf')
    medium = os.path.join(static_fonts, 'Prompt-Medium.ttf')
    bold = os.path.join(static_fonts, 'Prompt-SemiBold.ttf')

    if not os.path.isfile(regular):
        raise RuntimeError('ไม่พบฟอนต์ Prompt — กรุณาวางไฟล์ใน app/static/fonts/')

    pdfmetrics.registerFont(TTFont(FONT, regular))
    pdfmetrics.registerFont(TTFont(FONT_MEDIUM, medium if os.path.isfile(medium) else regular))
    pdfmetrics.registerFont(TTFont(FONT_BOLD, bold if os.path.isfile(bold) else regular))
    pdfmetrics.registerFontFamily(FONT, normal=FONT, bold=FONT_BOLD, italic=FONT, boldItalic=FONT_BOLD)
    _FONT_READY = True


def _styles(content_w):
    return {
        'brand': ParagraphStyle(
            'brand', fontName=FONT_BOLD, fontSize=13, leading=16,
            textColor=colors.white, alignment=TA_LEFT,
        ),
        'brand_sub': ParagraphStyle(
            'brand_sub', fontName=FONT, fontSize=8.5, leading=11,
            textColor=colors.HexColor('#d1fae5'), alignment=TA_LEFT,
        ),
        'title': ParagraphStyle(
            'title', fontName=FONT_BOLD, fontSize=17, leading=22,
            textColor=TEXT, spaceAfter=4,
        ),
        'meta': ParagraphStyle(
            'meta', fontName=FONT, fontSize=9, leading=13,
            textColor=TEXT_MUTED,
        ),
        'section_title': ParagraphStyle(
            'section_title', fontName=FONT_BOLD, fontSize=11, leading=14,
            textColor=PRIMARY_DARK,
        ),
        'body': ParagraphStyle(
            'body', fontName=FONT, fontSize=10, leading=15.5,
            textColor=TEXT,
        ),
        'chip': ParagraphStyle(
            'chip', fontName=FONT_MEDIUM, fontSize=9, leading=12,
            textColor=TEXT,
        ),
        'footer': ParagraphStyle(
            'footer', fontName=FONT, fontSize=7.5, leading=10,
            textColor=TEXT_MUTED, alignment=TA_CENTER,
        ),
        'gallery_label': ParagraphStyle(
            'gallery_label', fontName=FONT_BOLD, fontSize=9.5, leading=12,
            textColor=TEXT, alignment=TA_LEFT,
        ),
    }


def _scaled_image(path, max_w, max_h):
    if not path:
        return None
    try:
        with PILImage.open(path) as img:
            w, h = img.size
        if w <= 0 or h <= 0:
            return None
        ratio = min(max_w / w, max_h / h, 1.0)
        return Image(path, width=w * ratio, height=h * ratio)
    except Exception:
        return None


def _box_table(rows, col_widths, style_commands, h_align='LEFT'):
    tbl = Table(rows, colWidths=col_widths, hAlign=h_align)
    tbl.setStyle(TableStyle(style_commands))
    return tbl


def _section_card(title, body, styles, content_w, accent=PRIMARY_DARK, bg=CARD_BG):
    if not body:
        return []
    header = _box_table(
        [[Paragraph(f'<font color="#059669"><b>●</b></font>&nbsp;&nbsp;{_esc(title)}', styles['section_title'])]],
        [content_w],
        [
            ('BACKGROUND', (0, 0), (-1, -1), bg),
            ('LINEBELOW', (0, 0), (-1, -1), 0.5, BORDER),
            ('LEFTPADDING', (0, 0), (-1, -1), 12),
            ('RIGHTPADDING', (0, 0), (-1, -1), 12),
            ('TOPPADDING', (0, 0), (-1, -1), 9),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 9),
            ('LINEAFTER', (0, 0), (0, -1), 2.5, accent),
        ],
    )
    content = _box_table(
        [[Paragraph(_esc(body), styles['body'])]],
        [content_w],
        [
            ('BACKGROUND', (0, 0), (-1, -1), colors.white),
            ('BOX', (0, 0), (-1, -1), 0.5, BORDER),
            ('LEFTPADDING', (0, 0), (-1, -1), 14),
            ('RIGHTPADDING', (0, 0), (-1, -1), 14),
            ('TOPPADDING', (0, 0), (-1, -1), 11),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 12),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ],
    )
    return [KeepTogether([header, content, Spacer(1, 10)])]


def _photo_gallery(photos, label, styles, content_w, label_bg, cols=2, max_h=58 * mm):
    paths = [_static_abspath(p.file_path) for p in photos]
    images = []
    for path in paths:
        if not path:
            continue
        cell_w = (content_w - (cols - 1) * 6 * mm) / cols
        img = _scaled_image(path, cell_w - 8 * mm, max_h)
        if img:
            images.append(img)
    if not images:
        return None

    rows = []
    row = []
    cell_w = (content_w - (cols - 1) * 6 * mm) / cols
    for img in images:
        row.append(img)
        if len(row) == cols:
            rows.append(row)
            row = []
    if row:
        while len(row) < cols:
            row.append('')
        rows.append(row)

    label_row = _box_table(
        [[Paragraph(_esc(label), styles['gallery_label'])]],
        [content_w],
        [
            ('BACKGROUND', (0, 0), (-1, -1), label_bg),
            ('LEFTPADDING', (0, 0), (-1, -1), 12),
            ('RIGHTPADDING', (0, 0), (-1, -1), 12),
            ('TOPPADDING', (0, 0), (-1, -1), 8),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
        ],
    )
    grid = Table(rows, colWidths=[cell_w] * cols, hAlign='CENTER')
    grid.setStyle(TableStyle([
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
    ]))
    body = _box_table(
        [[grid]],
        [content_w],
        [
            ('BOX', (0, 0), (-1, -1), 0.5, BORDER),
            ('BACKGROUND', (0, 0), (-1, -1), colors.white),
            ('TOPPADDING', (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ],
    )
    return KeepTogether([label_row, body, Spacer(1, 10)])


def _header_banner(submission, app_name, styles, content_w):
    exported = datetime.now().strftime('%d/%m/%Y %H:%M')
    left = [
        Paragraph(_esc(app_name), styles['brand']),
        Paragraph(f'รหัส {_esc(submission.code)} · ส่งออก {exported}', styles['brand_sub']),
    ]
    code_badge = Paragraph(
        f'<font color="#ecfdf5"><b>{_esc(submission.code)}</b></font>',
        ParagraphStyle('code', fontName=FONT_BOLD, fontSize=9, leading=11, alignment=TA_RIGHT, textColor=colors.white),
    )
    return _box_table(
        [[left, code_badge]],
        [content_w * 0.72, content_w * 0.28],
        [
            ('BACKGROUND', (0, 0), (-1, -1), PRIMARY),
            ('BACKGROUND', (0, 0), (0, 0), PRIMARY_DARK),
            ('LEFTPADDING', (0, 0), (0, 0), 16),
            ('RIGHTPADDING', (1, 0), (1, 0), 14),
            ('TOPPADDING', (0, 0), (-1, -1), 14),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 14),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('ALIGN', (1, 0), (1, 0), 'RIGHT'),
        ],
    )


def _summary_card(submission, styles, content_w):
    status = kz_wf.STATUS_LABELS.get(submission.status, submission.status)
    user = submission.user
    author = user.name if user else '—'
    dept = submission.submitter_department or (user.department if user else '—')
    position = submission.submitter_position or '—'
    points = f'{submission.points} คะแนน' if submission.points else '—'

    status_style = ParagraphStyle(
        'status', fontName=FONT_BOLD, fontSize=9, leading=11, textColor=PRIMARY_DARK,
    )
    points_style = ParagraphStyle(
        'points', fontName=FONT_BOLD, fontSize=9, leading=11, textColor=colors.HexColor('#b45309'),
    )

    badge_row = _box_table(
        [[
            Paragraph(f'สถานะ: <b>{_esc(status)}</b>', status_style),
            Paragraph(f'★ {_esc(points)}', points_style),
        ]],
        [content_w * 0.58, content_w * 0.42],
        [
            ('BACKGROUND', (0, 0), (-1, -1), PRIMARY_SOFT),
            ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor('#a7f3d0')),
            ('LEFTPADDING', (0, 0), (-1, -1), 12),
            ('TOPPADDING', (0, 0), (-1, -1), 8),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ],
    )

    meta_rows = []
    if submission.location:
        meta_rows.append(('สถานที่', submission.location))
    if submission.category:
        meta_rows.append(('หมวดหมู่', submission.category.name))
    if submission.problem_date:
        meta_rows.append(('วันที่พบปัญหา', submission.problem_date.strftime('%d/%m/%Y')))
    waste = _waste_label(submission.waste_type)
    if waste:
        meta_rows.append(('ประเภท Waste', waste))
    if submission.created_at:
        meta_rows.append(('วันที่ส่ง', submission.created_at.strftime('%d/%m/%Y %H:%M')))

    meta_cells = []
    for label, value in meta_rows:
        meta_cells.append([
            Paragraph(f'<font color="#64748b">{_esc(label)}</font>', styles['meta']),
            Paragraph(f'<b>{_esc(value)}</b>', styles['chip']),
        ])

    meta_table = None
    if meta_cells:
        meta_table = Table(meta_cells, colWidths=[content_w * 0.28, content_w * 0.72])
        meta_table.setStyle(TableStyle([
            ('LEFTPADDING', (0, 0), (-1, -1), 0),
            ('RIGHTPADDING', (0, 0), (-1, -1), 0),
            ('TOPPADDING', (0, 0), (-1, -1), 3),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ]))

    author_block = Paragraph(
        f'<b>{_esc(author)}</b><br/><font color="#64748b">{_esc(dept)} · {_esc(position)}</font>',
        styles['body'],
    )
    right_content = meta_table if meta_table else Paragraph('—', styles['meta'])

    info_row = _box_table(
        [[author_block, right_content]],
        [content_w * 0.34, content_w * 0.66],
        [
            ('BOX', (0, 0), (-1, -1), 0.5, BORDER),
            ('BACKGROUND', (0, 0), (-1, -1), colors.white),
            ('LEFTPADDING', (0, 0), (-1, -1), 12),
            ('RIGHTPADDING', (0, 0), (-1, -1), 12),
            ('TOPPADDING', (0, 0), (-1, -1), 10),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 10),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LINEAFTER', (0, 0), (0, -1), 0.5, BORDER),
        ],
    )
    return [badge_row, Spacer(1, 8), info_row]


def build_kaizen_pdf(submission, app_name='TVOP SPARK Idea'):
    """Return BytesIO containing the PDF for a Kaizen submission."""
    _register_fonts()
    buffer = io.BytesIO()

    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=14 * mm,
        bottomMargin=16 * mm,
        title=f'{submission.code} — {submission.title}',
        author=app_name,
    )
    content_w = doc.width
    styles = _styles(content_w)

    story = []
    story.append(_header_banner(submission, app_name, styles, content_w))
    story.append(Spacer(1, 12))
    story.append(Paragraph(_esc(submission.title), styles['title']))
    story.append(Spacer(1, 8))
    story.extend(_summary_card(submission, styles, content_w))
    story.append(Spacer(1, 12))

    before_photos = submission.photos.filter_by(photo_type='before').all()
    after_photos = submission.photos.filter_by(photo_type='after').all()
    hero = (after_photos[0] if after_photos else None) or (before_photos[0] if before_photos else None)
    if hero:
        hero_img = _scaled_image(_static_abspath(hero.file_path), content_w - 16 * mm, 68 * mm)
        if hero_img:
            cap = 'After' if hero.photo_type == 'after' else 'Before'
            cap_style = ParagraphStyle(
                'cap', fontName=FONT_MEDIUM, fontSize=8.5, leading=11,
                textColor=TEXT_MUTED, alignment=TA_CENTER,
            )
            hero_wrap = _box_table(
                [
                    [Paragraph(f'{_esc(cap)} — ภาพหลัก', cap_style)],
                    [hero_img],
                ],
                [content_w],
                [
                    ('BOX', (0, 0), (-1, -1), 0.5, BORDER),
                    ('BACKGROUND', (0, 0), (0, 0), CARD_BG),
                    ('BACKGROUND', (0, 1), (-1, 1), colors.white),
                    ('ALIGN', (0, 1), (-1, 1), 'CENTER'),
                    ('TOPPADDING', (0, 0), (-1, -1), 8),
                    ('BOTTOMPADDING', (0, 0), (-1, -1), 10),
                    ('LEFTPADDING', (0, 0), (-1, -1), 8),
                    ('RIGHTPADDING', (0, 0), (-1, -1), 8),
                ],
            )
            story.append(KeepTogether([hero_wrap, Spacer(1, 12)]))

    for title, body in (
        ('ปัญหาที่พบ', submission.problem_statement),
        ('สาเหตุ (Root Cause)', submission.root_cause),
        ('แนวทางแก้ไข', submission.improvement_desc),
        ('ผลที่คาดหวัง', submission.expected_result),
        ('ผลจริงหลังดำเนินการ', submission.actual_result),
    ):
        story.extend(_section_card(title, body, styles, content_w))

    from app import kaizen_scoring as kz_score
    topic_line = kz_score.format_payload_display(submission.self_assessment_scores)
    if topic_line:
        story.extend(_section_card(
            'หัวข้อเกณฑ์ผลประโยชน์ Kaizen',
            topic_line,
            styles,
            content_w,
        ))

    attachments = submission.attachments.all()
    if attachments:
        doc_lines = [f'• {a.original_name or os.path.basename(a.file_path)}' for a in attachments]
        story.extend(_section_card('เอกสารมาตรฐาน', '\n'.join(doc_lines), styles, content_w))

    if before_photos or after_photos:
        story.append(Spacer(1, 4))
        story.append(Paragraph('Before / After', styles['section_title']))
        story.append(Spacer(1, 8))
        if before_photos:
            gallery = _photo_gallery(before_photos, 'Before — ก่อนปรับปรุง', styles, content_w, BEFORE_TINT)
            if gallery:
                story.append(gallery)
        if after_photos:
            gallery = _photo_gallery(after_photos, 'After — หลังปรับปรุง', styles, content_w, AFTER_TINT)
            if gallery:
                story.append(gallery)

    if submission.admin_comment:
        story.extend(_section_card(
            'ความเห็น Admin', submission.admin_comment, styles, content_w,
            accent=colors.HexColor('#6366f1'), bg=ADMIN_TINT,
        ))
    if submission.supervisor_comment:
        story.extend(_section_card(
            'ความเห็นหัวหน้างาน', submission.supervisor_comment, styles, content_w,
            accent=colors.HexColor('#0ea5e9'), bg=colors.HexColor('#f0f9ff'),
        ))

    story.append(Spacer(1, 16))
    story.append(_box_table(
        [[Paragraph(f'เอกสารนี้สร้างจาก <b>{_esc(app_name)}</b> · {_esc(submission.code)}', styles['footer'])]],
        [content_w],
        [
            ('LINEABOVE', (0, 0), (-1, -1), 0.5, BORDER),
            ('TOPPADDING', (0, 0), (-1, -1), 10),
        ],
    ))

    doc.build(story)
    buffer.seek(0)
    return buffer
