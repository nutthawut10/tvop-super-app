"""Generate phone-frame UI illustrations for help manuals (HTML page + PDF)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from app.portal_branding import PORTAL_APP_REGISTRY, get_portal_app_branding

FIGURE_DIR = Path(__file__).resolve().parent / 'static' / 'help'

# app_id -> kinds used by help_content figures
FIGURE_KINDS = {
    'oil': ('home', 'scan', 'history'),
    'tide': ('home', 'chart'),
    'kaizen': ('home', 'submit', 'my'),
    'oil_sales': ('shop', 'orders'),
    'uniform': ('shop', 'size', 'my'),
    'car': ('calendar', 'form', 'my'),
    'lms': ('catalog', 'player', 'mine'),
    'skill': ('home', 'idp', 'jd'),
    'ai': ('chat', 'widget'),
}

_W, _H = 720, 1280
_RADIUS = 48


def figure_path(app_id, kind):
    return FIGURE_DIR / app_id / f'{kind}.png'


def figures_ready(app_id):
    kinds = FIGURE_KINDS.get(app_id) or ()
    return bool(kinds) and all(figure_path(app_id, kind).exists() for kind in kinds)


def list_available_figures(app_id):
    out = {}
    folder = FIGURE_DIR / app_id
    if not folder.is_dir():
        return out
    for p in folder.glob('*.png'):
        out[p.stem] = f'help/{app_id}/{p.name}'
    return out


def _hex(color):
    c = (color or '#4361ee').lstrip('#')
    if len(c) == 3:
        c = ''.join(ch * 2 for ch in c)
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def _font(size, bold=False):
    candidates = [
        'C:/Windows/Fonts/leelawad.ttf',
        'C:/Windows/Fonts/Tahoma.ttf',
        'C:/Windows/Fonts/segoeui.ttf',
        '/usr/share/fonts/truetype/noto/NotoSansThai-Regular.ttf',
    ]
    if bold:
        candidates = [
            'C:/Windows/Fonts/leelawdb.ttf',
            'C:/Windows/Fonts/tahomabd.ttf',
            'C:/Windows/Fonts/segoeuib.ttf',
        ] + candidates
    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _rounded(draw, box, fill, radius=18):
    draw.rounded_rectangle(box, radius=radius, fill=fill)


def _text(draw, xy, text, font, fill, anchor='lt'):
    draw.text(xy, text, font=font, fill=fill, anchor=anchor)


def _phone(draw, accent):
    draw.rounded_rectangle((16, 16, _W - 16, _H - 16), radius=_RADIUS, fill=(15, 23, 42))
    draw.rounded_rectangle((28, 36, _W - 28, _H - 28), radius=36, fill=(248, 250, 252))
    draw.rounded_rectangle((250, 48, 470, 68), radius=10, fill=(15, 23, 42))
    draw.rectangle((28, 88, _W - 28, 168), fill=accent)


def _header(draw, title, accent):
    title_f = _font(34, True)
    _text(draw, (56, 118), title, title_f, (255, 255, 255), 'lm')


def _card(draw, y, h, title, lines, accent):
    _rounded(draw, (56, y, _W - 56, y + h), (255, 255, 255), 22)
    draw.rounded_rectangle((56, y, 64, y + h), radius=6, fill=accent)
    title_f, body_f = _font(26, True), _font(22)
    _text(draw, (86, y + 22), title, title_f, (15, 23, 42))
    for i, line in enumerate(lines[:4]):
        _text(draw, (86, y + 62 + i * 32), line, body_f, (71, 85, 105))
    return y + h + 18


def _chip_row(draw, y, labels, accent):
    x = 56
    font = _font(20, True)
    for lab in labels:
        try:
            tw = int(font.getlength(lab))
        except Exception:
            tw = len(lab) * 12
        w = 28 + tw
        _rounded(draw, (x, y, x + w, y + 44), accent, 22)
        _text(draw, (x + w / 2, y + 22), lab, font, (255, 255, 255), 'mm')
        x += w + 12
    return y + 62


def _nav(draw, labels, active, accent):
    y0 = _H - 150
    draw.rectangle((28, y0, _W - 28, _H - 28), fill=(255, 255, 255))
    n = max(len(labels), 1)
    slot = (_W - 56) / n
    font = _font(18, True)
    for i, lab in enumerate(labels):
        cx = 28 + slot * i + slot / 2
        color = accent if i == active else (148, 163, 184)
        draw.ellipse((cx - 8, y0 + 22, cx + 8, y0 + 38), fill=color)
        _text(draw, (cx, y0 + 72), lab, font, color, 'mm')


def _paint(app_id, kind, title, accent, painter):
    img = Image.new('RGB', (_W, _H), (226, 232, 240))
    draw = ImageDraw.Draw(img)
    _phone(draw, accent)
    _header(draw, title, accent)
    painter(draw, accent)
    dest = figure_path(app_id, kind)
    dest.parent.mkdir(parents=True, exist_ok=True)
    img.save(dest, 'PNG', optimize=True)
    return dest


def _scene(app_id, kind, name, accent):
    scenes = {
        ('oil', 'home'): ('สถานะสิทธิ์รอบนี้', lambda d, a: (
            _card(d, 196, 170, 'รอบเปิดรับ', ['เหลือ 1 ครั้ง · 3 ขวด', 'ช่วงรับ: ดูวันที่ในแอป'], a),
            _chip_row(d, 390, ['สแกน QR', 'ประวัติ'], a),
            _nav(d, ['เบิก', 'ประวัติ', 'Portal'], 0, a),
        )),
        ('oil', 'scan'): ('สแกน QR จุดรับ', lambda d, a: (
            _rounded(d, (140, 220, _W - 140, 720), (15, 23, 42), 28),
            _rounded(d, (190, 270, _W - 190, 670), (248, 250, 252), 18),
            _text(d, (_W / 2, 760), 'เล็งกรอบไปที่คิวอาร์', _font(24, True), (15, 23, 42), 'mm'),
            _nav(d, ['เบิก', 'ประวัติ', 'Portal'], 0, a),
        )),
        ('oil', 'history'): ('ประวัติการเบิกของฉัน', lambda d, a: (
            _card(d, 196, 140, 'ใช้สิทธิ์แล้ว', ['3 ขวด · จุดรับที่เปิด', 'สถานะ: เบิกสำเร็จ'], a),
            _card(d, 354, 140, 'รายการก่อนหน้า', ['ดูวันเวลาในแอป'], (148, 163, 184)),
            _nav(d, ['เบิก', 'ประวัติ', 'Portal'], 1, a),
        )),
        ('tide', 'home'): (name, lambda d, a: (
            _card(d, 196, 150, 'สถานีเริ่มต้น', ['เลือกสถานีอ่าวไทย / อันดามัน'], a),
            _rounded(d, (56, 366, _W - 56, 820), (255, 255, 255), 22),
            _text(d, (86, 396), 'กราฟระดับน้ำ', _font(24, True), (15, 23, 42)),
            _nav(d, ['สถานี', 'กราฟ', 'Portal'], 0, a),
        )),
        ('tide', 'chart'): ('กราฟคาดการณ์', lambda d, a: (
            _rounded(d, (56, 196, _W - 56, 900), (255, 255, 255), 22),
            _text(d, (86, 226), 'น้ำขึ้น · น้ำลง ตามเวลา', _font(24, True), (15, 23, 42)),
            _nav(d, ['สถานี', 'กราฟ', 'Portal'], 1, a),
        )),
        ('kaizen', 'home'): (name, lambda d, a: (
            _chip_row(d, 196, ['ส่งงาน', 'งานของฉัน', 'อันดับ'], a),
            _card(d, 270, 160, 'แกลเลอรีผลงาน', ['ไอเดียที่เผยแพร่แล้ว'], a),
            _nav(d, ['หลัก', 'ส่งงาน', 'ของฉัน'], 0, a),
        )),
        ('kaizen', 'submit'): ('ส่งไอเดีย 5 ขั้น', lambda d, a: (
            _chip_row(d, 196, ['1 ทั่วไป', '2 ปัญหา', '3 แก้'], a),
            _card(d, 270, 220, 'ขั้นที่กำลังกรอก', ['หัวข้อ · แผนก · หัวหน้า', 'บันทึกร่างได้ทุกเมื่อ'], a),
            _nav(d, ['หลัก', 'ส่งงาน', 'ของฉัน'], 1, a),
        )),
        ('kaizen', 'my'): ('งานของฉัน', lambda d, a: (
            _card(d, 196, 150, 'ร่าง / รอตรวจ', ['ติดตามสถานะและคะแนน'], a),
            _card(d, 364, 150, 'ส่งกลับให้แก้', ['อ่านหมายเหตุหัวหน้า'], (245, 158, 11)),
            _nav(d, ['หลัก', 'ส่งงาน', 'ของฉัน'], 2, a),
        )),
        ('oil_sales', 'shop'): ('เลือกร้านน้ำมัน', lambda d, a: (
            _card(d, 196, 160, 'แพ็กแนะนำ', ['ราคาพนักงาน · จำนวนขวด'], a),
            _card(d, 376, 160, 'แพ็กเพิ่มเติม', ['เลือกแล้วไปชำระเงิน'], a),
            _nav(d, ['ร้าน', 'ออเดอร์', 'Portal'], 0, a),
        )),
        ('oil_sales', 'orders'): ('คำสั่งซื้อของฉัน', lambda d, a: (
            _card(d, 196, 160, 'รอตรวจสลิป', ['อัปโหลดหลักฐานโอน'], (245, 158, 11)),
            _card(d, 376, 160, 'พร้อมรับของ', ['ดูรอบรับในแอป'], a),
            _nav(d, ['ร้าน', 'ออเดอร์', 'Portal'], 1, a),
        )),
        ('uniform', 'shop'): ('ร้านชุดยูนิฟอร์ม', lambda d, a: (
            _card(d, 196, 140, 'โควตารอบนี้', ['เสื้อ / กางเกง ตามเพดาน'], a),
            _chip_row(d, 356, ['เสื้อ', 'กางเกง', 'ไซซ์'], a),
            _nav(d, ['ร้าน', 'ตะกร้า', 'ของฉัน'], 0, a),
        )),
        ('uniform', 'size'): ('ตารางไซซ์', lambda d, a: (
            _card(d, 196, 200, 'เทียบรอบอก / เอว', ['S · M · L · XL', 'ดูรายละเอียดในหน้าตารางไซซ์'], a),
            _nav(d, ['ร้าน', 'ไซซ์', 'ของฉัน'], 1, a),
        )),
        ('uniform', 'my'): ('คำขอของฉัน', lambda d, a: (
            _card(d, 196, 160, 'ส่งคำขอแล้ว', ['รอจัดชุดตามรอบ'], a),
            _nav(d, ['ร้าน', 'ตะกร้า', 'ของฉัน'], 2, a),
        )),
        ('car', 'calendar'): ('ปฏิทินจองรถ', lambda d, a: (
            _rounded(d, (56, 196, _W - 56, 780), (255, 255, 255), 22),
            _text(d, (86, 226), 'เลือกวันในปฏิทิน', _font(26, True), (15, 23, 42)),
            _nav(d, ['ปฏิทิน', 'ของฉัน', 'Portal'], 0, a),
        )),
        ('car', 'form'): ('ฟอร์มจองรถ', lambda d, a: (
            _card(d, 196, 180, 'วันเวลาและวัตถุประสงค์', ['ระบุคนขับถ้าต้องการ'], a),
            _card(d, 396, 140, 'ส่งคำขอ', ['รอแอดมินอนุมัติ'], a),
            _nav(d, ['ปฏิทิน', 'ของฉัน', 'Portal'], 0, a),
        )),
        ('car', 'my'): ('การจองของฉัน', lambda d, a: (
            _card(d, 196, 150, 'รออนุมัติ', ['ยกเลิกได้จากหน้ารายการ'], (245, 158, 11)),
            _card(d, 364, 150, 'อนุมัติแล้ว', ['ดูรถ / คนขับ'], a),
            _nav(d, ['ปฏิทิน', 'ของฉัน', 'Portal'], 1, a),
        )),
        ('lms', 'catalog'): ('แคตตาล็อกหลักสูตร', lambda d, a: (
            _card(d, 196, 160, 'ค้นหาคอร์ส', ['กรองหมวดแล้วลงทะเบียน'], a),
            _card(d, 376, 160, 'เส้นทางเรียน', ['เรียนหลายคอร์สตามลำดับ'], a),
            _nav(d, ['คอร์ส', 'ของฉัน', 'Portal'], 0, a),
        )),
        ('lms', 'player'): ('เครื่องเล่นบทเรียน', lambda d, a: (
            _rounded(d, (56, 196, _W - 56, 560), (15, 23, 42), 22),
            _card(d, 584, 160, 'ควิซ / เงื่อนไขบท', ['ดูคลิปให้ครบแล้วทำแบบทดสอบ'], a),
            _nav(d, ['คอร์ส', 'เรียน', 'ของฉัน'], 1, a),
        )),
        ('lms', 'mine'): ('คอร์สของฉัน', lambda d, a: (
            _card(d, 196, 150, 'กำลังเรียน', ['เปิดต่อจากบทล่าสุด'], a),
            _card(d, 364, 150, 'ใบประกาศ', ['ผ่านเกณฑ์แล้วดาวน์โหลดได้'], a),
            _nav(d, ['คอร์ส', 'ของฉัน', 'Portal'], 1, a),
        )),
        ('skill', 'home'): ('ผล Skill ของฉัน', lambda d, a: (
            _card(d, 196, 170, 'อัตราบรรลุ', ['ผ่าน / ต้องพัฒนา / วิกฤต'], a),
            _rounded(d, (180, 390, _W - 180, 820), (255, 255, 255), 180),
            _text(d, (_W / 2, 605), 'เรดาร์', _font(26, True), a, 'mm'),
            _nav(d, ['ผลฉัน', 'IDP', 'JD'], 0, a),
        )),
        ('skill', 'idp'): ('แผนพัฒนา (IDP)', lambda d, a: (
            _card(d, 196, 160, 'ช่องว่างที่ต้องพัฒนา', ['เรียงจากวิกฤตก่อน'], a),
            _card(d, 376, 160, 'ประวัติข้ามรอบ', ['เทียบ Achievement'], a),
            _nav(d, ['ผลฉัน', 'IDP', 'JD'], 1, a),
        )),
        ('skill', 'jd'): ('คลัง Job Description', lambda d, a: (
            _card(d, 196, 160, 'จัดกลุ่มตามหน่วยงาน', ['เปิดหน้าที่ / KRA ของตำแหน่ง'], a),
            _nav(d, ['ผลฉัน', 'IDP', 'JD'], 2, a),
        )),
        ('ai', 'chat'): (name, lambda d, a: (
            _rounded(d, (56, 196, 420, 290), (226, 232, 240), 20),
            _rounded(d, (200, 316, _W - 56, 430), a, 20),
            _text(d, (228, 356), 'ตอบจากข้อมูลของคุณ', _font(22, True), (255, 255, 255)),
            _chip_row(d, 470, ['กราฟ Skill', 'โควตาน้ำมัน'], a),
            _nav(d, ['แชท', 'ประวัติ', 'Portal'], 0, a),
        )),
        ('ai', 'widget'): ('ปุ่มผู้ช่วยลอย', lambda d, a: (
            _card(d, 196, 180, 'ใช้ได้ทุกหน้า', ['แตะปุ่มมุมจอเพื่อถามเร็ว'], a),
            _rounded(d, (_W - 200, _H - 340, _W - 72, _H - 212), a, 36),
            _text(d, (_W - 136, _H - 276), 'AI', _font(28, True), (255, 255, 255), 'mm'),
        )),
    }
    key = (app_id, kind)
    fallback_title = name

    def _fallback(d, a):
        _card(d, 196, 180, fallback_title, ['หน้าจอแอป'], a)

    title, painter = scenes.get(key, (fallback_title, _fallback))
    return _paint(app_id, kind, title, accent, painter)


def _brand(app_id):
    try:
        return get_portal_app_branding(app_id)
    except Exception:
        cfg = PORTAL_APP_REGISTRY.get(app_id) or {}
        return {
            'name': cfg.get('default_name') or app_id,
            'color': cfg.get('color') or '#4361ee',
        }


def ensure_app_figures(app_id, force=False):
    brand = _brand(app_id)
    accent = _hex(brand.get('color'))
    name = brand.get('name') or app_id
    paths = {}
    for kind in FIGURE_KINDS.get(app_id, ()):
        dest = figure_path(app_id, kind)
        if force or not dest.exists():
            dest = _scene(app_id, kind, name, accent)
        paths[kind] = dest
    return paths


def ensure_all_figures(force=False):
    out = {}
    for app_id in FIGURE_KINDS:
        try:
            out[app_id] = ensure_app_figures(app_id, force=force)
        except Exception:
            out[app_id] = {}
    return out
