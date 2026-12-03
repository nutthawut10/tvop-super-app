"""Kaizen user manual PDF — clean corporate handbook style (Thai + screenshots)."""

from __future__ import annotations

import html
import io
from datetime import datetime
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    CondPageBreak,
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

from app.kaizen_manual_content import (
    MANUAL_SUBTITLE,
    MANUAL_TITLE,
    MANUAL_VERSION,
    get_manual_quick_tips,
    get_manual_sections,
)
from app.kaizen_pdf import FONT, FONT_BOLD, FONT_MEDIUM, _register_fonts

# Restrained corporate palette
INK = colors.HexColor('#1a1a1a')
BODY = colors.HexColor('#222222')
MUTED = colors.HexColor('#555555')
RULE = colors.HexColor('#cccccc')
RULE_DARK = colors.HexColor('#333333')
GREEN = colors.HexColor('#1b6b4a')
GREEN_PALE = colors.HexColor('#f3f7f5')
HEAD_BG = colors.HexColor('#f0f0f0')
ROW_ALT = colors.HexColor('#fafafa')
NOTE_BG = colors.HexColor('#f7f7f2')
WARN_BG = colors.HexColor('#fff8f0')
WHITE = colors.white

PAGE_W, PAGE_H = A4
ML, MR, MT, MB = 20 * mm, 18 * mm, 18 * mm, 18 * mm
CW = PAGE_W - ML - MR

FIGURE_CAPTIONS = {
    'roles': 'รูปที่ 1  หน้าหลักของระบบ',
    'nav': 'รูปที่ 2  แถบเมนูด้านล่าง',
    'wizard': 'รูปที่ 3  หน้าจอส่งงาน',
    'workflow': 'รูปที่ 4  เส้นทางการอนุมัติงาน',
    'review': 'รูปที่ 5  หน้าตรวจงานของหัวหน้า',
    'team': 'รูปที่ 6  หน้า Dashboard ทีม',
    'my': 'รูปที่ 7  หน้างานของฉัน',
    'leaderboard': 'รูปที่ 8  หน้าอันดับคะแนน',
    'admin': 'รูปที่ 9  หน้าจัดการระบบ (Admin)',
    'gallery': 'รูปที่ 10  แกลเลอรีผลงาน',
}


def _esc(value):
    return html.escape(str(value or '')).replace('\n', '<br/>')


def _styles():
    return {
        'doc_title': ParagraphStyle(
            'doc_title', fontName=FONT_BOLD, fontSize=18, leading=24,
            textColor=INK, alignment=TA_CENTER, spaceAfter=6,
        ),
        'doc_sub': ParagraphStyle(
            'doc_sub', fontName=FONT, fontSize=10, leading=14,
            textColor=MUTED, alignment=TA_CENTER, spaceAfter=4,
        ),
        'doc_meta': ParagraphStyle(
            'doc_meta', fontName=FONT, fontSize=9, leading=12,
            textColor=MUTED, alignment=TA_CENTER, spaceAfter=10,
        ),
        'h1': ParagraphStyle(
            'h1', fontName=FONT_BOLD, fontSize=13, leading=17,
            textColor=INK, spaceBefore=8, spaceAfter=6,
        ),
        'h2': ParagraphStyle(
            'h2', fontName=FONT_BOLD, fontSize=10.5, leading=14,
            textColor=INK, spaceBefore=7, spaceAfter=3,
        ),
        'body': ParagraphStyle(
            'body', fontName=FONT, fontSize=10, leading=15.5,
            textColor=BODY, alignment=TA_JUSTIFY, spaceAfter=5,
        ),
        'body_left': ParagraphStyle(
            'body_left', fontName=FONT, fontSize=10, leading=15,
            textColor=BODY, alignment=TA_LEFT, spaceAfter=4,
        ),
        'li': ParagraphStyle(
            'li', fontName=FONT, fontSize=10, leading=14.5,
            textColor=BODY,
        ),
        'caption': ParagraphStyle(
            'caption', fontName=FONT, fontSize=8.5, leading=11,
            textColor=MUTED, alignment=TA_CENTER, spaceBefore=3, spaceAfter=10,
        ),
        'toc_line': ParagraphStyle(
            'toc_line', fontName=FONT, fontSize=10, leading=16,
            textColor=BODY,
        ),
        'note': ParagraphStyle(
            'note', fontName=FONT, fontSize=9.5, leading=14,
            textColor=BODY,
        ),
        'note_label': ParagraphStyle(
            'note_label', fontName=FONT_BOLD, fontSize=9.5, leading=13,
            textColor=INK, spaceAfter=2,
        ),
        'th': ParagraphStyle(
            'th', fontName=FONT_BOLD, fontSize=9, leading=12,
            textColor=INK,
        ),
        'td': ParagraphStyle(
            'td', fontName=FONT, fontSize=9, leading=12.5,
            textColor=BODY,
        ),
        'small': ParagraphStyle(
            'small', fontName=FONT, fontSize=8.5, leading=11,
            textColor=MUTED, alignment=TA_CENTER,
        ),
        'audience': ParagraphStyle(
            'audience', fontName=FONT, fontSize=9, leading=12,
            textColor=MUTED, alignment=TA_RIGHT,
        ),
    }


def _hrule(weight=0.6, color=RULE, space_before=2, space_after=6):
    return HRFlowable(
        width='100%', thickness=weight, color=color,
        spaceBefore=space_before, spaceAfter=space_after,
    )


def _image_flowable(path: Path, max_width=CW - 4 * mm, max_height=88 * mm):
    if not path or not Path(path).is_file():
        return None
    img = Image(str(path))
    img.hAlign = 'CENTER'
    iw, ih = float(img.imageWidth), float(img.imageHeight)
    if iw <= 0 or ih <= 0:
        return None
    scale = min(max_width / iw, max_height / ih, 1.0)
    img.drawWidth = iw * scale
    img.drawHeight = ih * scale
    return img


def _figure(kind, caption, styles, image_map):
    path = (image_map or {}).get(kind)
    cap = caption or FIGURE_CAPTIONS.get(kind, '')
    img = _image_flowable(Path(path)) if path else None
    parts = []
    if img:
        frame = Table([[img]], colWidths=[CW])
        frame.setStyle(TableStyle([
            ('BOX', (0, 0), (-1, -1), 0.6, RULE),
            ('TOPPADDING', (0, 0), (-1, -1), 3),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
            ('LEFTPADDING', (0, 0), (-1, -1), 3),
            ('RIGHTPADDING', (0, 0), (-1, -1), 3),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('BACKGROUND', (0, 0), (-1, -1), WHITE),
        ]))
        parts.append(frame)
        if cap:
            parts.append(Paragraph(_esc(cap), styles['caption']))
        return KeepTogether(parts)

    # No image — skip decorative placeholder; short note only
    if cap:
        return Paragraph(f'<i>({_esc(cap)} — ยังไม่มีภาพประกอบ)</i>', styles['caption'])
    return Spacer(1, 1)


def _note_box(block, styles):
    tone = block.get('tone') or 'info'
    if tone == 'warn':
        label, bg = 'ข้อควรระวัง', WARN_BG
    elif tone == 'tip':
        label, bg = 'หมายเหตุ', NOTE_BG
    else:
        label, bg = 'หมายเหตุ', NOTE_BG
    inner = [
        [Paragraph(f'{_esc(label)}: {_esc(block.get("title"))}', styles['note_label'])],
        [Paragraph(_esc(block.get('text')), styles['note'])],
    ]
    t = Table(inner, colWidths=[CW - 6 * mm])
    t.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), bg),
        ('BOX', (0, 0), (-1, -1), 0.5, RULE),
        ('LEFTPADDING', (0, 0), (-1, -1), 8),
        ('RIGHTPADDING', (0, 0), (-1, -1), 8),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
    ]))
    return t


def _table_block(block, styles):
    headers = block.get('headers') or []
    rows = block.get('rows') or []
    data = [[Paragraph(_esc(h), styles['th']) for h in headers]]
    for row in rows:
        data.append([Paragraph(_esc(c), styles['td']) for c in row])
    col_w = CW / max(len(headers), 1)
    t = Table(data, colWidths=[col_w] * len(headers), repeatRows=1)
    cmds = [
        ('BACKGROUND', (0, 0), (-1, 0), HEAD_BG),
        ('GRID', (0, 0), (-1, -1), 0.4, RULE),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 5),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
    ]
    for i in range(1, len(data)):
        if i % 2 == 0:
            cmds.append(('BACKGROUND', (0, i), (-1, i), ROW_ALT))
    t.setStyle(TableStyle(cmds))
    return t


def _bullets(entries, styles):
    items = [
        ListItem(Paragraph(_esc(x), styles['li']), leftIndent=8, bulletColor=INK)
        for x in (entries or [])
    ]
    fl = ListFlowable(
        items, bulletType='bullet', start='•',
        bulletFontName=FONT, bulletFontSize=9,
        leftIndent=14,
    )
    # Keep short/medium lists on one page (avoid orphan bullets)
    if len(items) <= 8:
        return KeepTogether([fl, Spacer(1, 2 * mm)])
    return fl


def _steps(entries, styles):
    """Each step keeps title + body on the same page."""
    flow = []
    for idx, step in enumerate(entries or [], 1):
        flow.append(KeepTogether([
            Paragraph(
                f'<b>{idx}. {_esc(step.get("title"))}</b>',
                styles['h2'],
            ),
            Paragraph(_esc(step.get('text')), styles['body_left']),
        ]))
    return flow


def _block_flowables(block, styles, image_map, next_fig_caption):
    """Convert one content block into a list of flowables."""
    btype = block.get('type')
    if btype == 'p':
        return [Paragraph(_esc(block.get('text')), styles['body'])]
    if btype == 'ul':
        bullets = _bullets(block.get('entries') or block.get('items'), styles)
        # _bullets already adds spacer when KeepTogether; avoid double spacer
        if isinstance(bullets, KeepTogether):
            return [bullets]
        return [bullets, Spacer(1, 2 * mm)]
    if btype == 'steps':
        return list(_steps(block.get('entries') or block.get('items'), styles))
    if btype == 'callout':
        return [_note_box(block, styles), Spacer(1, 3 * mm)]
    if btype == 'figure':
        kind = block.get('kind')
        cap = next_fig_caption(kind, block.get('caption') or '')
        return [_figure(kind, cap, styles, image_map)]
    if btype == 'table':
        return [_table_block(block, styles), Spacer(1, 3 * mm)]
    return []


def _cover(app_name, styles, image_map):
    story = []
    story.append(Spacer(1, 12 * mm))
    story.append(_hrule(1.2, RULE_DARK, 0, 8))
    story.append(Paragraph(_esc(app_name), styles['doc_meta']))
    story.append(Paragraph('คู่มือการใช้งานระบบ', styles['doc_title']))
    story.append(Paragraph(_esc(MANUAL_SUBTITLE), styles['doc_sub']))
    story.append(_hrule(0.6, RULE, 4, 8))
    story.append(Paragraph(
        f'เอกสารเลขที่ KZ-MANUAL-{MANUAL_VERSION.replace(".", "")} &nbsp;&nbsp;|&nbsp;&nbsp; '
        f'แก้ไขครั้งที่ {MANUAL_VERSION} &nbsp;&nbsp;|&nbsp;&nbsp; '
        f'วันที่ {datetime.now().strftime("%d/%m/%Y")}',
        styles['doc_meta'],
    ))
    story.append(Spacer(1, 4 * mm))

    if image_map.get('roles'):
        img = _image_flowable(Path(image_map['roles']), max_height=70 * mm)
        if img:
            frame = Table([[img]], colWidths=[CW])
            frame.setStyle(TableStyle([
                ('BOX', (0, 0), (-1, -1), 0.6, RULE),
                ('TOPPADDING', (0, 0), (-1, -1), 2),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
                ('LEFTPADDING', (0, 0), (-1, -1), 2),
                ('RIGHTPADDING', (0, 0), (-1, -1), 2),
                ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ]))
            story.append(frame)
            story.append(Paragraph('ภาพหน้าจอระบบ (ตัวอย่าง)', styles['caption']))

    story.append(Spacer(1, 3 * mm))
    story.append(Paragraph('<b>สำหรับผู้ใช้งาน</b>', styles['h1']))
    story.append(Paragraph(
        'เอกสารฉบับนี้อธิบายวิธีการใช้งานระบบบันทึกและติดตามไอเดียปรับปรุงงาน (Kaizen) '
        'ครอบคลุมการส่งงาน การติดตามสถานะ การตรวจโดยหัวหน้างาน และการอนุมัติโดยผู้ดูแลระบบ '
        'โปรดอ่านตามลำดับหัวข้อ หรือเลือกเฉพาะส่วนที่เกี่ยวข้องกับหน้าที่ของท่าน',
        styles['body'],
    ))

    # Quick reference — plain numbered list, not colorful cards
    tips = get_manual_quick_tips()
    story.append(Paragraph('<b>ข้อควรจำเบื้องต้น</b>', styles['h2']))
    for i, tip in enumerate(tips, 1):
        story.append(Paragraph(
            f'{i}. <b>{_esc(tip["title"])}</b> — {_esc(tip["text"])}',
            styles['body_left'],
        ))

    story.append(Spacer(1, 6 * mm))
    story.append(Paragraph(
        'จัดทำโดยทีมพัฒนาระบบ &nbsp;|&nbsp; ใช้ภายในองค์กรเท่านั้น',
        styles['small'],
    ))
    story.append(PageBreak())
    return story


def _toc(sections, styles):
    story = []
    story.append(Paragraph('สารบัญ', styles['h1']))
    story.append(_hrule(0.8, RULE_DARK, 0, 8))
    for i, sec in enumerate(sections, 1):
        aud = sec.get('audience') or ''
        line = (
            f'{i}.&nbsp;&nbsp;<b>{_esc(sec["title"])}</b>'
            f'&nbsp;&nbsp;<font color="#777777">({_esc(aud)})</font><br/>'
            f'<font size="9" color="#666666">&nbsp;&nbsp;&nbsp;&nbsp;{_esc(sec.get("summary", ""))}</font>'
        )
        story.append(Paragraph(line, styles['toc_line']))
    story.append(PageBreak())
    return story


def build_manual_pdf(app_name='TVOP SPARK Idea', capture_images=True, base_url=None):
    """Build a sober, human-looking corporate manual PDF."""
    _register_fonts()
    styles = _styles()
    sections = get_manual_sections(app_name)

    image_map = {}
    try:
        from app.kaizen_manual_images import (
            FIGURE_SHOTS,
            ensure_diagrams,
            ensure_manual_images,
            figure_path,
            quality_ok_for_kind,
        )
        # Always load good on-disk figures first so capture failures never wipe the map
        try:
            image_map.update(ensure_diagrams(force=False) or {})
        except Exception:
            pass
        for kind in FIGURE_SHOTS:
            path = figure_path(kind)
            if quality_ok_for_kind(kind, path):
                image_map[kind] = str(path)
        if capture_images:
            try:
                captured = ensure_manual_images(force=False, base_url=base_url) or {}
                image_map.update(captured)
            except Exception:
                pass
            for kind in FIGURE_SHOTS:
                path = figure_path(kind)
                if quality_ok_for_kind(kind, path):
                    image_map[kind] = str(path)
                else:
                    image_map.pop(kind, None)
    except Exception:
        pass

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=ML, rightMargin=MR,
        topMargin=MT, bottomMargin=MB,
        title=f'{app_name} — {MANUAL_TITLE}',
        author=app_name,
    )

    story = []
    story.extend(_cover(app_name, styles, image_map))
    story.extend(_toc(sections, styles))

    fig_counter = {'n': 0}

    def next_fig_caption(kind, fallback=''):
        fig_counter['n'] += 1
        base = FIGURE_CAPTIONS.get(kind) or fallback or kind
        # Keep "รูปที่ N" consistent with order in this export
        if base.startswith('รูปที่'):
            # replace leading number
            rest = base.split(' ', 2)
            label = rest[-1] if len(rest) >= 3 else base
            return f'รูปที่ {fig_counter["n"]}  {label}'
        return f'รูปที่ {fig_counter["n"]}  {base}'

    for i, sec in enumerate(sections, 1):
        # If less than ~62mm remains, start a new page so headings are not orphaned
        story.append(CondPageBreak(62 * mm))

        # Section heading — classic numbered chapter style
        head = Table([[
            Paragraph(f'{i}. {_esc(sec["title"])}', styles['h1']),
            Paragraph(f'กลุ่มเป้าหมาย: {_esc(sec.get("audience", ""))}', styles['audience']),
        ]], colWidths=[CW * 0.68, CW * 0.32])
        head.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'BOTTOM'),
            ('TOPPADDING', (0, 0), (-1, -1), 0),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
            ('LEFTPADDING', (0, 0), (-1, -1), 0),
            ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ]))

        # Keep heading + rule + summary + first content block together
        opener = [
            head,
            _hrule(0.9, GREEN, 1, 6),
        ]
        if sec.get('summary'):
            opener.append(Paragraph(_esc(sec['summary']), styles['body_left']))

        blocks = list(sec.get('blocks') or [])
        lead_flow = []
        rest_blocks = blocks
        if blocks:
            first = blocks[0]
            # Tall figures stay on their own after the opener (avoid huge KeepTogether)
            if first.get('type') == 'figure':
                story.append(KeepTogether(opener))
                story.append(CondPageBreak(70 * mm))
                story.extend(_block_flowables(first, styles, image_map, next_fig_caption))
                rest_blocks = blocks[1:]
            else:
                lead_flow = _block_flowables(first, styles, image_map, next_fig_caption)
                # Also pull a short following callout into the opener when present
                if (
                    len(blocks) > 1
                    and blocks[1].get('type') == 'callout'
                    and first.get('type') in ('p', 'ul', 'table')
                ):
                    lead_flow.extend(
                        _block_flowables(blocks[1], styles, image_map, next_fig_caption)
                    )
                    rest_blocks = blocks[2:]
                else:
                    rest_blocks = blocks[1:]
                story.append(KeepTogether(opener + lead_flow))
        else:
            story.append(KeepTogether(opener))

        bi = 0
        while bi < len(rest_blocks):
            block = rest_blocks[bi]
            btype = block.get('type')
            # Keep callout + following short bullet list on the same page
            if (
                btype == 'callout'
                and bi + 1 < len(rest_blocks)
                and rest_blocks[bi + 1].get('type') == 'ul'
                and len(rest_blocks[bi + 1].get('entries') or rest_blocks[bi + 1].get('items') or []) <= 6
            ):
                story.append(CondPageBreak(45 * mm))
                story.append(KeepTogether(
                    _block_flowables(block, styles, image_map, next_fig_caption)
                    + _block_flowables(rest_blocks[bi + 1], styles, image_map, next_fig_caption)
                ))
                bi += 2
                continue

            if btype == 'figure':
                story.append(CondPageBreak(70 * mm))
            elif btype == 'table':
                story.append(CondPageBreak(40 * mm))
            elif btype == 'callout':
                story.append(CondPageBreak(28 * mm))
            elif btype == 'ul':
                story.append(CondPageBreak(32 * mm))
            story.extend(_block_flowables(block, styles, image_map, next_fig_caption))
            bi += 1

        extra_kind = {
            'my': 'my',
            'leaderboard': 'leaderboard',
            'admin': 'admin',
            'gallery': 'gallery',
        }.get(sec.get('id'))
        if extra_kind and image_map.get(extra_kind):
            has_fig = any(
                b.get('type') == 'figure' and b.get('kind') == extra_kind
                for b in (sec.get('blocks') or [])
            )
            if not has_fig:
                story.append(CondPageBreak(70 * mm))
                story.append(_figure(
                    extra_kind,
                    next_fig_caption(extra_kind),
                    styles,
                    image_map,
                ))

        story.append(Spacer(1, 4 * mm))

    # Closing
    story.append(_hrule(0.8, RULE_DARK, 4, 6))
    story.append(Paragraph(
        f'สิ้นสุดเอกสาร &nbsp;|&nbsp; {_esc(app_name)} &nbsp;|&nbsp; '
        f'คู่มือการใช้งาน เวอร์ชัน {MANUAL_VERSION} &nbsp;|&nbsp; '
        f'พิมพ์จากระบบวันที่ {datetime.now().strftime("%d/%m/%Y %H:%M")}',
        styles['small'],
    ))

    def _footer(canvas, _doc):
        canvas.saveState()
        canvas.setStrokeColor(RULE)
        canvas.setLineWidth(0.5)
        y = 12 * mm
        canvas.line(ML, y + 4 * mm, PAGE_W - MR, y + 4 * mm)
        canvas.setFillColor(MUTED)
        canvas.setFont(FONT, 8)
        canvas.drawString(ML, y, f'{app_name} — คู่มือการใช้งาน')
        canvas.drawRightString(PAGE_W - MR, y, f'หน้า {_doc.page}')
        canvas.restoreState()

    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    buf.seek(0)
    return buf
