"""Export user manuals as PDF (Thai + rendered HTML screen figures)."""

from __future__ import annotations

import html
import io
from datetime import datetime
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    HRFlowable,
    Image,
    KeepTogether,
    ListFlowable,
    ListItem,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.help_content import MANUAL_VERSION, get_all_help_manuals, get_help_manual
from app.help_figures import ensure_app_figures, figure_path, figures_ready
from app.i18n import get_locale
from app.kaizen_pdf import FONT, FONT_BOLD, FONT_MEDIUM, _register_fonts

INK = colors.HexColor('#0f172a')
BODY = colors.HexColor('#1e293b')
MUTED = colors.HexColor('#64748b')
RULE = colors.HexColor('#e2e8f0')
SOFT = colors.HexColor('#f8fafc')
TIP = colors.HexColor('#ecfdf5')
WARN = colors.HexColor('#fff7ed')
INFO = colors.HexColor('#eff6ff')
WHITE = colors.white

PAGE_W, PAGE_H = A4
ML, MR, MT, MB = 16 * mm, 16 * mm, 16 * mm, 16 * mm
CW = PAGE_W - ML - MR


def _esc(value):
    return html.escape(str(value or '')).replace('\n', '<br/>')


def _styles():
    return {
        'cover': ParagraphStyle('h_cover', fontName=FONT_BOLD, fontSize=22, leading=28, textColor=INK, alignment=TA_CENTER),
        'h1': ParagraphStyle('h_h1', fontName=FONT_BOLD, fontSize=16, leading=22, textColor=INK, spaceBefore=10, spaceAfter=6),
        'h2': ParagraphStyle('h_h2', fontName=FONT_BOLD, fontSize=13, leading=18, textColor=INK, spaceBefore=8, spaceAfter=4),
        'body': ParagraphStyle('h_body', fontName=FONT, fontSize=10, leading=15, textColor=BODY, spaceAfter=4),
        'muted': ParagraphStyle('h_muted', fontName=FONT, fontSize=9, leading=13, textColor=MUTED, alignment=TA_CENTER),
        'caption': ParagraphStyle('h_cap', fontName=FONT_MEDIUM, fontSize=9, leading=12, textColor=MUTED, alignment=TA_CENTER, spaceBefore=3, spaceAfter=8),
        'call': ParagraphStyle('h_call', fontName=FONT, fontSize=9.5, leading=14, textColor=BODY),
        'th': ParagraphStyle('h_th', fontName=FONT_BOLD, fontSize=9, leading=12, textColor=INK),
        'td': ParagraphStyle('h_td', fontName=FONT, fontSize=9, leading=12, textColor=BODY),
        'li': ParagraphStyle('h_li', fontName=FONT, fontSize=10, leading=14, textColor=BODY),
    }


def _header_footer(canvas, doc, accent_hex, title):
    canvas.saveState()
    accent = colors.HexColor(accent_hex)
    canvas.setFillColor(accent)
    canvas.rect(0, PAGE_H - 8 * mm, PAGE_W, 8 * mm, fill=1, stroke=0)
    canvas.setFillColor(INK)
    canvas.setFont(FONT_MEDIUM, 8)
    canvas.drawString(ML, PAGE_H - 6 * mm, title)
    canvas.setFillColor(MUTED)
    canvas.drawRightString(PAGE_W - MR, 10 * mm, f'คู่มือผู้ใช้ · v{MANUAL_VERSION} · {doc.page}')
    canvas.setStrokeColor(RULE)
    canvas.line(ML, 14 * mm, PAGE_W - MR, 14 * mm)
    canvas.restoreState()


def _figure_flow(app_id, kind, caption, styles):
    path = figure_path(app_id, kind)
    if not path.exists():
        return []
    width = 165 * mm
    height = 92 * mm
    try:
        from PIL import Image as PILImage
        with PILImage.open(path) as im:
            pw, ph = im.size
        if pw and ph:
            height = width * (ph / pw)
            if height > 200 * mm:
                height = 200 * mm
                width = height * (pw / ph)
    except Exception:
        pass
    img = Image(str(path), width=width, height=height)
    img.hAlign = 'CENTER'
    bits = [Spacer(1, 4), img]
    if caption:
        bits.append(Paragraph(_esc(caption), styles['caption']))
    return [KeepTogether(bits)]


def _blocks_to_flow(app_id, blocks, styles, accent):
    out = []
    for block in blocks or []:
        btype = block.get('type')
        if btype == 'p':
            out.append(Paragraph(_esc(block.get('text')), styles['body']))
        elif btype == 'ul':
            items = [
                ListItem(Paragraph(_esc(e), styles['li']), leftIndent=8)
                for e in (block.get('entries') or [])
            ]
            if items:
                out.append(ListFlowable(items, bulletType='bullet', leftIndent=14, spaceAfter=6))
        elif btype == 'steps':
            for i, step in enumerate(block.get('entries') or [], 1):
                title = step.get('title') if isinstance(step, dict) else str(step)
                text = step.get('text', '') if isinstance(step, dict) else ''
                out.append(Paragraph(f'<b>{i}. {_esc(title)}</b> — {_esc(text)}', styles['body']))
        elif btype == 'table':
            headers = [Paragraph(_esc(h), styles['th']) for h in (block.get('headers') or [])]
            rows = [headers]
            for row in block.get('rows') or []:
                rows.append([Paragraph(_esc(c), styles['td']) for c in row])
            if len(rows) > 1:
                tbl = Table(rows, colWidths=[CW / max(len(headers), 1)] * max(len(headers), 1))
                tbl.setStyle(TableStyle([
                    ('BACKGROUND', (0, 0), (-1, 0), SOFT),
                    ('GRID', (0, 0), (-1, -1), 0.4, RULE),
                    ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                    ('LEFTPADDING', (0, 0), (-1, -1), 6),
                    ('RIGHTPADDING', (0, 0), (-1, -1), 6),
                    ('TOPPADDING', (0, 0), (-1, -1), 5),
                    ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
                ]))
                out.append(tbl)
                out.append(Spacer(1, 6))
        elif btype == 'callout':
            bg = {'warn': WARN, 'info': INFO}.get(block.get('tone'), TIP)
            inner = Paragraph(
                f"<b>{_esc(block.get('title'))}</b><br/>{_esc(block.get('text'))}",
                styles['call'],
            )
            box = Table([[inner]], colWidths=[CW])
            box.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, -1), bg),
                ('BOX', (0, 0), (-1, -1), 0.4, RULE),
                ('LEFTPADDING', (0, 0), (-1, -1), 8),
                ('RIGHTPADDING', (0, 0), (-1, -1), 8),
                ('TOPPADDING', (0, 0), (-1, -1), 7),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 7),
            ]))
            out.append(box)
            out.append(Spacer(1, 6))
        elif btype == 'faq':
            for item in block.get('entries') or []:
                out.append(Paragraph(f"<b>Q. {_esc(item.get('q'))}</b>", styles['body']))
                out.append(Paragraph(_esc(item.get('a')), styles['body']))
        elif btype == 'figure':
            out.extend(_figure_flow(app_id, block.get('kind'), block.get('caption'), styles))
    return out


def _manual_story(manual, styles, include_cover=True):
    story = []
    accent = manual.get('color') or '#4361ee'
    if include_cover:
        story.append(Spacer(1, 28 * mm))
        story.append(Paragraph('คู่มือการใช้งาน (มุมผู้ใช้)', styles['muted']))
        story.append(Spacer(1, 4))
        story.append(Paragraph(_esc(manual['name']), styles['cover']))
        story.append(Spacer(1, 4))
        story.append(Paragraph(_esc(manual.get('tagline') or manual.get('desc')), styles['muted']))
        story.append(Spacer(1, 8))
        story.append(Paragraph(
            f"เวอร์ชัน {MANUAL_VERSION} · อัปเดต {datetime.now():%d/%m/%Y} · อ่านประมาณ {manual.get('minutes', 3)} นาที",
            styles['muted'],
        ))
        story.append(PageBreak())

    story.append(Paragraph(_esc(manual['name']), styles['h1']))
    story.append(Paragraph(_esc(manual.get('tagline') or ''), styles['body']))
    story.append(HRFlowable(width='100%', thickness=1, color=colors.HexColor(accent), spaceAfter=8))

    for sec in manual.get('sections') or []:
        story.append(Paragraph(_esc(sec.get('title')), styles['h2']))
        if sec.get('summary'):
            story.append(Paragraph(_esc(sec['summary']), styles['body']))
        story.extend(_blocks_to_flow(manual['id'], sec.get('blocks'), styles, accent))
    return story


def _cache_dir():
    from flask import current_app
    folder = Path(current_app.instance_path) / 'help_pdf'
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _cached_pdf(cache_name):
    path = _cache_dir() / cache_name
    if path.exists() and path.stat().st_size > 200:
        return path
    return None


def _store_pdf(cache_name, buf):
    path = _cache_dir() / cache_name
    path.write_bytes(buf.getvalue())
    return path


def _ensure_manual_figures(manuals):
    for manual in manuals:
        app_id = manual['id']
        if not figures_ready(app_id):
            ensure_app_figures(app_id, force=False)


def build_app_pdf(app_id):
    manual = get_help_manual(app_id)
    if not manual:
        raise ValueError(f'unknown help app: {app_id}')
    locale = get_locale()
    download = f"manual_{app_id}_{locale}_{datetime.now():%Y%m%d}.pdf"
    cache_name = f'manual_{app_id}_{locale}_v{MANUAL_VERSION}.pdf'
    cached = _cached_pdf(cache_name)
    if cached:
        return cached, download
    if not figures_ready(app_id):
        ensure_app_figures(app_id, force=False)
    _register_fonts()
    styles = _styles()
    buf = io.BytesIO()
    title = f"คู่มือ {manual['name']}"
    accent = manual.get('color') or '#4361ee'
    doc = SimpleDocTemplate(
        buf, pagesize=A4, leftMargin=ML, rightMargin=MR, topMargin=MT, bottomMargin=MB,
        title=title, author='HR Service Center',
    )
    doc.build(
        _manual_story(manual, styles),
        onFirstPage=lambda c, d: _header_footer(c, d, accent, title),
        onLaterPages=lambda c, d: _header_footer(c, d, accent, title),
    )
    buf.seek(0)
    _store_pdf(cache_name, buf)
    buf.seek(0)
    return buf, download


def build_all_pdf():
    manuals = get_all_help_manuals()
    locale = get_locale()
    download = f"superapp_manual_{locale}_{datetime.now():%Y%m%d}.pdf"
    cache_name = f'superapp_{locale}_v{MANUAL_VERSION}.pdf'
    cached = _cached_pdf(cache_name)
    if cached:
        return cached, download
    _ensure_manual_figures(manuals)
    _register_fonts()
    styles = _styles()
    buf = io.BytesIO()
    title = 'คู่มือ Super App (มุมผู้ใช้)'
    doc = SimpleDocTemplate(
        buf, pagesize=A4, leftMargin=ML, rightMargin=MR, topMargin=MT, bottomMargin=MB,
        title=title, author='HR Service Center',
    )
    story = [
        Spacer(1, 24 * mm),
        Paragraph('คู่มือการใช้งานเว็บ', styles['cover']),
        Spacer(1, 4),
        Paragraph('ทุกแอปใน Portal · มุมพนักงานเท่านั้น', styles['muted']),
        Spacer(1, 8),
        Paragraph(f'เวอร์ชัน {MANUAL_VERSION} · {datetime.now():%d/%m/%Y}', styles['muted']),
        PageBreak(),
    ]
    for i, manual in enumerate(manuals):
        if i:
            story.append(PageBreak())
        story.extend(_manual_story(manual, styles, include_cover=False))
    doc.build(
        story,
        onFirstPage=lambda c, d: _header_footer(c, d, '#4361ee', title),
        onLaterPages=lambda c, d: _header_footer(c, d, '#4361ee', title),
    )
    buf.seek(0)
    _store_pdf(cache_name, buf)
    buf.seek(0)
    return buf, download
