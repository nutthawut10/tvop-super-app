"""Capture / generate Kaizen manual images (screenshots + diagrams)."""

from __future__ import annotations

import io
import os
import time
from pathlib import Path

from flask import current_app, url_for
from PIL import Image, ImageDraw, ImageFont

HELP_DIR_REL = 'help/kaizen'

# Kinds generated as clear diagrams (not blank CSS screenshots).
DIAGRAM_KINDS = ('roles', 'workflow', 'leaderboard')

FIGURE_SHOTS = {
    'roles': {
        'endpoint': None,  # diagram — caption is about roles, not home page
        'selector': None,
        'label': 'บทบาทในระบบ',
        'diagram': True,
        'min_h': 180,
    },
    'nav': {
        'endpoint': 'kaizen_bp.kaizen_home',
        'selector': '.kz-nav.app-module-nav--kaizen, .app-module-nav--kaizen, .kz-nav',
        'label': 'แถบเมนู Kaizen',
        'pad': 8,
        'min_h': 40,
        'max_h': 120,
    },
    'wizard': {
        'endpoint': 'kaizen_bp.kaizen_submit',
        'selector': None,
        'label': 'ฟอร์มส่งงาน',
        'min_h': 400,
    },
    'workflow': {
        'endpoint': None,  # diagram
        'selector': None,
        'label': 'แผนภาพ Workflow',
        'diagram': True,
        'min_h': 120,
    },
    'review': {
        'endpoint': 'kaizen_bp.kaizen_supervisor_dashboard',
        'selector': None,
        'label': 'คิวตรวจหัวหน้า',
        'min_h': 280,
        'diagram_fallback': True,  # if page empty, use diagram
    },
    'team': {
        'endpoint': 'kaizen_bp.kaizen_supervisor_team',
        'selector': None,
        'label': 'Dashboard ทีม',
        'min_h': 400,
    },
    'my': {
        'endpoint': 'kaizen_bp.kaizen_my',
        'selector': None,
        'label': 'งานของฉัน',
        'min_h': 300,
    },
    'leaderboard': {
        'endpoint': None,  # sample diagram (live page often empty)
        'selector': None,
        'label': 'อันดับ (ตัวอย่าง)',
        'diagram': True,
        'min_h': 200,
    },
    'admin': {
        'endpoint': 'kaizen_bp.kaizen_admin_dashboard',
        'selector': None,
        'label': 'Admin Dashboard',
        'min_h': 400,
    },
    'gallery': {
        'endpoint': 'kaizen_bp.kaizen_home',
        'selector': None,
        'label': 'แกลเลอรีผลงาน',
        'min_h': 400,
        'scroll_to': '.kz-gallery-panel, .kz-home-aside, #kzGalleryResult',
    },
}


def help_dir(create=True) -> Path:
    root = Path(current_app.static_folder) / 'help' / 'kaizen'
    if create:
        root.mkdir(parents=True, exist_ok=True)
    return root


def figure_path(kind: str) -> Path:
    return help_dir() / f'{kind}.png'


def _font_path(weight='regular'):
    fonts = Path(current_app.static_folder) / 'fonts'
    mapping = {
        'regular': fonts / 'Prompt-Regular.ttf',
        'medium': fonts / 'Prompt-Medium.ttf',
        'bold': fonts / 'Prompt-SemiBold.ttf',
    }
    path = mapping.get(weight) or mapping['regular']
    if path.is_file():
        return str(path)
    # Windows fallback
    for cand in (
        r'C:\Windows\Fonts\tahomabd.ttf',
        r'C:\Windows\Fonts\tahoma.ttf',
        r'C:\Windows\Fonts\cordia.ttc',
    ):
        if os.path.isfile(cand):
            return cand
    return None


def _load_font(size, weight='regular'):
    path = _font_path(weight)
    if path:
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            pass
    return ImageFont.load_default()


def image_quality_ok(path: Path, min_h=80, min_bytes=4000, max_avg_bright=252.5) -> bool:
    """Reject blank / nearly-empty screenshots (diagrams may be mostly white)."""
    if not path or not Path(path).is_file():
        return False
    p = Path(path)
    if p.stat().st_size < min_bytes:
        return False
    try:
        im = Image.open(p).convert('RGB')
    except Exception:
        return False
    if im.height < min_h:
        return False
    sample = im.resize((48, 48))
    pixels = list(sample.convert('L').getdata())
    avg = sum(pixels) / max(len(pixels), 1)
    # Too uniformly white / empty
    if avg >= max_avg_bright:
        return False
    # Low contrast = blank-looking (diagrams with colored boxes still pass)
    variance = sum((x - avg) ** 2 for x in pixels) / max(len(pixels), 1)
    if variance < 25:
        return False
    return True


def quality_ok_for_kind(kind: str, path: Path | None = None) -> bool:
    """Single quality gate used by HTML, PDF, and capture skip logic."""
    meta = FIGURE_SHOTS.get(kind) or {}
    path = path or figure_path(kind)
    bright = 254.5 if meta.get('diagram') else 252.5
    min_b = 3000 if meta.get('diagram') else 4000
    return image_quality_ok(
        path,
        min_h=int(meta.get('min_h') or 80),
        min_bytes=min_b,
        max_avg_bright=bright,
    )


def figure_static_url(kind: str) -> str | None:
    path = figure_path(kind)
    if not quality_ok_for_kind(kind, path):
        return None
    # Cache-bust so refresh-images shows new PNGs immediately
    ver = int(path.stat().st_mtime)
    return url_for('static', filename=f'{HELP_DIR_REL}/{kind}.png', v=ver)


def list_available_figures() -> dict[str, str]:
    out = {}
    for kind in FIGURE_SHOTS:
        url = figure_static_url(kind)
        if url:
            out[kind] = url
    return out


def generate_roles_diagram(dest: Path | None = None) -> Path:
    """Four role cards matching the intro section caption."""
    dest = dest or figure_path('roles')
    w, h = 1100, 260
    im = Image.new('RGB', (w, h), '#f1f5f9')
    draw = ImageDraw.Draw(im)
    font = _load_font(16, 'bold')
    font_sm = _load_font(12, 'regular')
    font_title = _load_font(15, 'medium')

    draw.rounded_rectangle([16, 12, w - 16, h - 12], radius=12, fill='#ffffff', outline='#cbd5e1', width=1)
    draw.text((40, 26), 'บทบาทหลักในระบบ Kaizen', fill='#0f172a', font=font_title)

    cards = [
        ('พนักงาน', 'ส่ง · ติดตาม · แกลเลอรี', '#ecfdf5', '#059669'),
        ('หัวหน้า JL7+', 'Dashboard ทีม', '#eff6ff', '#2563eb'),
        ('หัวหน้าตรวจ', 'อนุมัติ / ส่งกลับ', '#eef2ff', '#4f46e5'),
        ('Admin', 'คะแนน · รายงาน', '#f8fafc', '#475569'),
    ]
    box_w, box_h = 230, 120
    gap = 24
    total = len(cards) * box_w + (len(cards) - 1) * gap
    x0 = (w - total) // 2
    y = 70
    for i, (title, sub, bg, bd) in enumerate(cards):
        x = x0 + i * (box_w + gap)
        draw.rounded_rectangle([x, y, x + box_w, y + box_h], radius=12, fill=bg, outline=bd, width=2)
        tw = draw.textlength(title, font=font)
        draw.text((x + (box_w - tw) / 2, y + 34), title, fill=bd, font=font)
        sw = draw.textlength(sub, font=font_sm)
        draw.text((x + (box_w - sw) / 2, y + 70), sub, fill='#475569', font=font_sm)
    im.save(dest, format='PNG', optimize=True)
    return dest


def generate_workflow_diagram(dest: Path | None = None) -> Path:
    """Clear flowchart: ส่งงาน → หัวหน้า → Admin → เสร็จสิ้น."""
    dest = dest or figure_path('workflow')
    w, h = 1100, 320
    im = Image.new('RGB', (w, h), '#f1f5f9')
    draw = ImageDraw.Draw(im)
    font = _load_font(18, 'bold')
    font_sm = _load_font(13, 'regular')
    font_title = _load_font(16, 'medium')

    draw.rounded_rectangle([16, 12, w - 16, h - 12], radius=12, fill='#ffffff', outline='#cbd5e1', width=1)
    draw.text((40, 28), 'เส้นทางการอนุมัติงาน (Workflow)', fill='#0f172a', font=font_title)

    nodes = [
        ('ส่งงาน', '#ecfdf5', '#059669'),
        ('หัวหน้าตรวจ', '#eef2ff', '#4f46e5'),
        ('Admin', '#fff7ed', '#c2410c'),
        ('เสร็จสิ้น', '#ecfdf5', '#047857'),
    ]
    box_w, box_h = 180, 78
    gap = 48
    total = len(nodes) * box_w + (len(nodes) - 1) * gap
    x0 = (w - total) // 2
    y = 100

    for i, (label, bg, bd) in enumerate(nodes):
        x = x0 + i * (box_w + gap)
        draw.rounded_rectangle([x, y, x + box_w, y + box_h], radius=10, fill=bg, outline=bd, width=2)
        tw = draw.textlength(label, font=font)
        draw.text((x + (box_w - tw) / 2, y + 28), label, fill=bd, font=font)
        if i < len(nodes) - 1:
            ax1 = x + box_w + 6
            ax2 = x + box_w + gap - 6
            mid = y + box_h // 2
            draw.line([(ax1, mid), (ax2, mid)], fill='#64748b', width=2)
            draw.polygon([(ax2, mid), (ax2 - 8, mid - 5), (ax2 - 8, mid + 5)], fill='#64748b')

    note = 'หากไม่เลือกหัวหน้าตอนส่งงาน ระบบจะข้ามขั้นหัวหน้า และส่งตรงไป Admin'
    draw.text((40, h - 48), note, fill='#475569', font=font_sm)
    im.save(dest, format='PNG', optimize=True)
    return dest


def generate_review_diagram(dest: Path | None = None) -> Path:
    """Three supervisor actions — readable even with empty queue."""
    dest = dest or figure_path('review')
    w, h = 1100, 300
    im = Image.new('RGB', (w, h), '#f1f5f9')
    draw = ImageDraw.Draw(im)
    font = _load_font(18, 'bold')
    font_sm = _load_font(13, 'regular')
    font_title = _load_font(16, 'medium')

    draw.rounded_rectangle([16, 12, w - 16, h - 12], radius=12, fill='#ffffff', outline='#cbd5e1', width=1)
    draw.text((40, 28), 'การตัดสินใจของหัวหน้างาน', fill='#0f172a', font=font_title)

    cards = [
        ('อนุมัติ', 'ส่งต่อให้ Admin ตรวจต่อ', '#ecfdf5', '#059669'),
        ('ส่งกลับ', 'ให้ผู้ส่งแก้ไขแล้วส่งใหม่', '#eff6ff', '#1d4ed8'),
        ('ปฏิเสธ', 'จบ workflow (ต้องระบุเหตุผล)', '#fef2f2', '#b91c1c'),
    ]
    box_w, box_h = 300, 110
    gap = 30
    total = len(cards) * box_w + (len(cards) - 1) * gap
    x0 = (w - total) // 2
    y = 80
    for i, (title, sub, bg, bd) in enumerate(cards):
        x = x0 + i * (box_w + gap)
        draw.rounded_rectangle([x, y, x + box_w, y + box_h], radius=12, fill=bg, outline=bd, width=2)
        tw = draw.textlength(title, font=font)
        draw.text((x + (box_w - tw) / 2, y + 28), title, fill=bd, font=font)
        sw = draw.textlength(sub, font=font_sm)
        draw.text((x + (box_w - sw) / 2, y + 62), sub, fill='#555555', font=font_sm)
    im.save(dest, format='PNG', optimize=True)
    return dest


def generate_leaderboard_diagram(dest: Path | None = None) -> Path:
    """Sample ranking table for the manual (live leaderboard is often empty)."""
    dest = dest or figure_path('leaderboard')
    w, h = 1100, 360
    im = Image.new('RGB', (w, h), '#f1f5f9')
    draw = ImageDraw.Draw(im)
    font = _load_font(16, 'bold')
    font_sm = _load_font(13, 'regular')
    font_title = _load_font(16, 'medium')
    font_xs = _load_font(11, 'regular')

    draw.rounded_rectangle([16, 12, w - 16, h - 12], radius=12, fill='#ffffff', outline='#cbd5e1', width=1)
    draw.text((40, 28), 'อันดับ Kaizen (ตัวอย่าง)', fill='#0f172a', font=font_title)
    draw.text((40, 52), 'เรียงตามคะแนนสะสมจากการส่งงานที่ได้รับอนุมัติ', fill='#64748b', font=font_xs)

    headers = ['อันดับ', 'ชื่อผู้ส่ง', 'แผนก', 'จำนวนงาน', 'คะแนน']
    rows = [
        ('1', 'สมชาย ใจดี', 'ผลิต', '12', '480'),
        ('2', 'สมหญิง รักงาน', 'คุณภาพ', '9', '360'),
        ('3', 'วิชัย พัฒนา', 'ซ่อมบำรุง', '7', '280'),
        ('4', 'นภา สร้างสรรค์', 'คลัง', '5', '200'),
        ('5', 'กิตติ ปรับปรุง', 'ผลิต', '4', '160'),
    ]
    col_x = [48, 160, 420, 640, 860]
    y0 = 90
    # header bar
    draw.rounded_rectangle([32, y0, w - 32, y0 + 36], radius=6, fill='#f8fafc', outline='#e2e8f0')
    for i, hd in enumerate(headers):
        draw.text((col_x[i], y0 + 10), hd, fill='#334155', font=font_sm)

    medals = {'1': '#f59e0b', '2': '#94a3b8', '3': '#b45309'}
    for r_i, row in enumerate(rows):
        y = y0 + 44 + r_i * 40
        if r_i % 2 == 0:
            draw.rectangle([32, y - 4, w - 32, y + 32], fill='#fafafa')
        rank = row[0]
        if rank in medals:
            draw.ellipse([col_x[0], y + 2, col_x[0] + 22, y + 24], fill=medals[rank])
            draw.text((col_x[0] + 6, y + 4), rank, fill='#ffffff', font=font_sm)
        else:
            draw.text((col_x[0] + 4, y + 4), rank, fill='#475569', font=font)
        for c_i, cell in enumerate(row[1:], start=1):
            draw.text((col_x[c_i], y + 4), cell, fill='#1e293b', font=font_sm)

    draw.text((40, h - 36), 'หมายเหตุ: ตารางนี้เป็นตัวอย่างเพื่ออธิบายหน้าจอ — ข้อมูลจริงขึ้นกับระบบ', fill='#64748b', font=font_xs)
    im.save(dest, format='PNG', optimize=True)
    return dest


def ensure_diagrams(force=False) -> dict:
    """Produce reliable diagram PNGs (roles, workflow, leaderboard; review if bad)."""
    out = {}

    for kind, gen in (
        ('roles', generate_roles_diagram),
        ('workflow', generate_workflow_diagram),
        ('leaderboard', generate_leaderboard_diagram),
    ):
        path = figure_path(kind)
        # Diagrams are short cards; a tall PNG is almost always a mistaken full-page shot
        stale_tall = False
        if path.is_file() and kind in ('roles', 'workflow', 'leaderboard'):
            try:
                with Image.open(path) as im:
                    stale_tall = im.height > 420
            except Exception:
                stale_tall = True
        if force or stale_tall or not quality_ok_for_kind(kind, path):
            gen(path)
        if quality_ok_for_kind(kind, path):
            out[kind] = str(path)

    # Review: keep live screenshot when good; only write diagram when missing/bad
    rv = figure_path('review')
    if not quality_ok_for_kind('review', rv):
        generate_review_diagram(rv)
    if quality_ok_for_kind('review', rv):
        out['review'] = str(rv)
    return out


def _pick_capture_user():
    from app.models import User
    # Prefer users who can open supervisor + admin pages during capture
    return (
        User.query.filter_by(is_active=True, role='superadmin').order_by(User.id).first()
        or User.query.filter(
            User.is_active.is_(True),
            User.can_manage_kaizen.is_(True),
            User.can_review_kaizen.is_(True),
        ).order_by(User.id).first()
        or User.query.filter_by(is_active=True, can_manage_kaizen=True).order_by(User.id).first()
        or User.query.filter_by(is_active=True, can_review_kaizen=True).order_by(User.id).first()
        or User.query.filter_by(is_active=True).order_by(User.id).first()
    )


def _capture_auth_token(app, user_id: int) -> str:
    from itsdangerous import URLSafeTimedSerializer
    ser = URLSafeTimedSerializer(app.config['SECRET_KEY'], salt='kz-manual-capture')
    return ser.dumps({'uid': int(user_id)})


def _absolute_url(endpoint: str, base: str) -> str:
    path = url_for(endpoint)
    if path.startswith('http'):
        return path
    base = (base or '').rstrip('/')
    if base.endswith('/scan'):
        base = base[:-5]
    if not path.startswith('/scan'):
        path = '/scan' + (path if path.startswith('/') else '/' + path)
    return base + path


def _element_png(driver, css_list, pad=8):
    from selenium.webdriver.common.by import By

    for css in [c.strip() for c in (css_list or '').split(',') if c.strip()]:
        try:
            els = driver.find_elements(By.CSS_SELECTOR, css)
        except Exception:
            continue
        for el in els:
            try:
                if not el.is_displayed():
                    continue
                driver.execute_script(
                    'arguments[0].scrollIntoView({block:"center"});', el
                )
                time.sleep(0.3)
                png = el.screenshot_as_png
                if png and len(png) > 2000:
                    return png
            except Exception:
                continue
    return None


def _save_screenshot_png(png_bytes, dest: Path, meta: dict) -> bool:
    """Crop/normalize and save only if quality passes."""
    try:
        im = Image.open(io.BytesIO(png_bytes)).convert('RGB')
    except Exception:
        return False

    max_h = int(meta.get('max_h') or 900)
    if im.height > max_h:
        im = im.crop((0, 0, im.width, max_h))

    # Trim large empty bottom whitespace for full-page shots
    if not meta.get('selector'):
        gray = im.convert('L')
        # find last non-white row
        bottom = im.height - 1
        for y in range(im.height - 1, max(200, im.height // 3), -1):
            row = list(gray.crop((0, y, im.width, y + 1)).getdata())
            if sum(row) / len(row) < 250:
                bottom = min(im.height, y + 40)
                break
        if bottom < im.height - 20:
            im = im.crop((0, 0, im.width, bottom))

    dest.parent.mkdir(parents=True, exist_ok=True)
    im.save(dest, format='PNG', optimize=True)
    return image_quality_ok(
        dest,
        min_h=int(meta.get('min_h') or 80),
        min_bytes=6000,
        max_avg_bright=249,
    )


def capture_manual_screenshots(base_url=None, kinds=None, force=False) -> dict:
    """Capture live UI screenshots; skip diagram-only kinds."""
    from selenium import webdriver
    from selenium.webdriver.chrome.options import Options

    app = current_app._get_current_object()
    user = _pick_capture_user()
    if not user:
        raise RuntimeError('ไม่พบผู้ใช้สำหรับแคปภาพคู่มือ')

    base = (base_url or os.environ.get('KAIZEN_MANUAL_CAPTURE_BASE')
            or 'http://127.0.0.1:2000').rstrip('/')
    out_dir = help_dir(create=True)
    selected = [
        k for k in (kinds or list(FIGURE_SHOTS.keys()))
        if not FIGURE_SHOTS.get(k, {}).get('diagram')
    ]
    results = {}

    options = Options()
    options.add_argument('--headless=new')
    options.add_argument('--window-size=1440,1100')
    options.add_argument('--disable-gpu')
    options.add_argument('--hide-scrollbars')
    options.add_argument('--force-device-scale-factor=1')
    options.add_argument('--lang=th-TH')

    auth_token = _capture_auth_token(app, user.id)
    driver = webdriver.Chrome(options=options)
    try:
        with app.test_request_context('/'):
            home_path = url_for('kaizen_bp.kaizen_home')
            if not home_path.startswith('/scan'):
                home_path = '/scan' + home_path
            auth_base = base[:-5] if base.endswith('/scan') else base
            auth_url = (
                f"{auth_base}/scan/kaizen/manual/_capture-auth"
                f"?token={auth_token}&next={home_path}"
            )
            driver.get(auth_url)
            time.sleep(1.0)
            if 'login' in (driver.current_url or '').lower() and 'capture-auth' not in (driver.current_url or ''):
                raise RuntimeError('ไม่สามารถล็อกอินเพื่อแคปภาพได้')

            for kind in selected:
                meta = FIGURE_SHOTS.get(kind) or {}
                dest = out_dir / f'{kind}.png'
                if dest.is_file() and not force and quality_ok_for_kind(kind, dest):
                    results[kind] = str(dest)
                    continue

                ep = meta.get('endpoint')
                if not ep:
                    continue
                try:
                    url = _absolute_url(ep, base).replace('/scan/scan/', '/scan/')
                    driver.get(url)
                    time.sleep(1.4)
                    if 'login' in (driver.current_url or '').lower():
                        current_app.logger.warning('manual shot login wall: %s', kind)
                        continue

                    scroll_to = meta.get('scroll_to')
                    if scroll_to:
                        driver.execute_script(
                            """
                            const sel = arguments[0].split(',');
                            for (const s of sel) {
                              const el = document.querySelector(s.trim());
                              if (el) { el.scrollIntoView({block:'start'}); break; }
                            }
                            """,
                            scroll_to,
                        )
                        time.sleep(0.4)

                    png = None
                    if meta.get('selector'):
                        png = _element_png(driver, meta['selector'], pad=meta.get('pad', 8))
                    if not png:
                        png = driver.get_screenshot_as_png()

                    if png and _save_screenshot_png(png, dest, meta):
                        results[kind] = str(dest)
                    else:
                        current_app.logger.warning('manual shot rejected (quality): %s', kind)
                        if dest.is_file():
                            try:
                                dest.unlink()
                            except Exception:
                                pass
                        # diagram fallback for review
                        if meta.get('diagram_fallback'):
                            generate_review_diagram(dest)
                            if quality_ok_for_kind(kind, dest):
                                results[kind] = str(dest)
                except Exception:
                    current_app.logger.exception('manual shot failed %s', kind)
    finally:
        driver.quit()

    return results


def _run_temp_capture_server(app, host='127.0.0.1', port=2011):
    import threading
    from werkzeug.serving import make_server

    server = make_server(host, port, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    time.sleep(0.6)
    return server


def ensure_manual_images(force=False, base_url=None) -> dict:
    """Ensure usable images exist (diagrams + screenshots)."""
    existing = ensure_diagrams(force=force)

    missing = []
    for kind, meta in FIGURE_SHOTS.items():
        if meta.get('diagram'):
            continue
        path = figure_path(kind)
        if force or not quality_ok_for_kind(kind, path):
            missing.append(kind)
        elif path.is_file():
            existing[kind] = str(path)

    if not missing and not force:
        return existing

    app = current_app._get_current_object()
    attempts = []
    if base_url:
        attempts.append(base_url.rstrip('/'))
    attempts.append('http://127.0.0.1:2011')

    server = None
    try:
        try:
            server = _run_temp_capture_server(app, port=2011)
        except OSError:
            server = None
            attempts.insert(0, 'http://127.0.0.1:2000')

        for base in attempts:
            try:
                captured = capture_manual_screenshots(
                    base_url=base,
                    kinds=missing if not force else [
                        k for k, m in FIGURE_SHOTS.items() if not m.get('diagram')
                    ],
                    force=True,
                )
                existing.update(captured)
                # stop if we got most shots
                if len(captured) >= max(1, len(missing) // 2):
                    break
            except Exception as exc:
                current_app.logger.warning('manual capture via %s failed: %s', base, exc)
    finally:
        if server is not None:
            try:
                server.shutdown()
            except Exception:
                pass

    # Final pass: diagrams for anything still missing/bad
    existing.update(ensure_diagrams(force=False))
    return existing
