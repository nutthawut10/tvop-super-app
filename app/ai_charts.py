"""Build safe chart specs for the chatbot from tools, LLM fences, or markdown tables."""

from __future__ import annotations

import json
import re


ALLOWED_TYPES = ('bar', 'line', 'doughnut', 'pie', 'radar')
MAX_LABELS = 16
MAX_DATASETS = 3
MAX_CHARTS = 2
MAX_ABS = 1_000_000_000

_VISUAL_KEYS = (
    'กราฟ', 'แผนภูมิ', 'chart', 'graph', 'pie', 'doughnut', 'bar chart',
    'radar', 'เรดาร์', 'visualization', 'visualize',
    'สร้างกราฟ', 'วาดกราฟ', 'โชว์กราฟ', 'ทำกราฟ', 'เป็นกราฟ',
    'ทำตาราง', 'เป็นตาราง', 'สร้างตาราง', 'ตารางให้', 'โชว์ตาราง',
    'อยากได้ตาราง', 'อยากได้กราฟ',
)


def wants_visual(question):
    ql = (question or '').lower()
    return any(k in ql for k in _VISUAL_KEYS)


def wants_table(question):
    ql = (question or '').lower()
    return any(k in ql for k in (
        'ตาราง', 'table', 'ทำตาราง', 'เป็นตาราง', 'สร้างตาราง', 'โชว์ตาราง',
    ))


def wants_chart(question):
    ql = (question or '').lower()
    return any(k in ql for k in (
        'กราฟ', 'แผนภูมิ', 'chart', 'graph', 'pie', 'doughnut', 'radar', 'เรดาร์',
        'วาดกราฟ', 'ทำกราฟ', 'เป็นกราฟ', 'โชว์กราฟ',
    ))


def _clip(s, n):
    s = re.sub(r'\s+', ' ', str(s or '')).strip()
    return s[:n]


def _to_num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v if abs(v) <= MAX_ABS else None
    if isinstance(v, float):
        if v != v or abs(v) == float('inf') or abs(v) > MAX_ABS:
            return None
        return int(v) if v == int(v) else round(v, 2)
    s = str(v or '').strip().replace(',', '').replace('%', '')
    if not s:
        return None
    try:
        n = float(s)
    except ValueError:
        return None
    if n != n or abs(n) == float('inf') or abs(n) > MAX_ABS:
        return None
    return int(n) if n == int(n) else round(n, 2)


def _point_count(spec):
    return len((spec or {}).get('labels') or [])


def normalize_chart(raw):
    """Accept a dict (or JSON string) and return a safe chart spec or None."""
    if isinstance(raw, str):
        raw = raw.strip()
        if not raw:
            return None
        try:
            raw = json.loads(raw)
        except ValueError:
            return None
    if not isinstance(raw, dict):
        return None

    ctype = str(raw.get('type') or 'bar').lower().strip()
    if ctype in ('donut', 'circle'):
        ctype = 'doughnut'
    if ctype in ('column', 'columns'):
        ctype = 'bar'
    if ctype not in ALLOWED_TYPES:
        ctype = 'bar'

    labels_in = raw.get('labels') or raw.get('categories') or []
    if not isinstance(labels_in, (list, tuple)):
        return None

    datasets_in = raw.get('datasets') or raw.get('series') or []
    if not datasets_in and raw.get('data') is not None:
        datasets_in = [{'label': raw.get('label') or raw.get('title') or 'ค่า', 'data': raw.get('data')}]
    if not isinstance(datasets_in, (list, tuple)) or not datasets_in:
        return None

    labels, keep_idx = [], []
    for i, lab in enumerate(labels_in[:MAX_LABELS]):
        name = _clip(lab, 48)
        if name:
            labels.append(name)
            keep_idx.append(i)
    if len(labels) < 2:
        return None

    datasets = []
    for ds in datasets_in[:MAX_DATASETS]:
        if not isinstance(ds, dict):
            continue
        values_in = ds.get('data') if ds.get('data') is not None else ds.get('values')
        if not isinstance(values_in, (list, tuple)):
            continue
        data = []
        ok = True
        for i in keep_idx:
            if i >= len(values_in):
                ok = False
                break
            n = _to_num(values_in[i])
            if n is None:
                ok = False
                break
            data.append(n)
        if not ok or len(data) != len(labels):
            continue
        if all(x == 0 for x in data):
            continue
        datasets.append({
            'label': _clip(ds.get('label') or ds.get('name') or 'ค่า', 40) or 'ค่า',
            'data': data,
        })
    if not datasets:
        return None

    title = _clip(raw.get('title') or raw.get('name') or '', 80)
    spec = {
        'type': ctype,
        'title': title or _default_title(ctype),
        'labels': labels,
        'datasets': datasets,
    }
    if raw.get('horizontal') or (ctype == 'bar' and (len(labels) > 6 or max(len(x) for x in labels) > 16)):
        spec['horizontal'] = True
    return spec


def _default_title(ctype):
    return {
        'doughnut': 'สัดส่วน',
        'pie': 'สัดส่วน',
        'line': 'แนวโน้ม',
        'radar': 'เปรียบเทียบ',
    }.get(ctype, 'เปรียบเทียบตัวเลข')


def _chart(ctype, title, labels, data, label='ค่า', extra=None):
    spec = {
        'type': ctype,
        'title': title,
        'labels': labels,
        'datasets': [{'label': label, 'data': data}],
    }
    if extra:
        spec.update(extra)
    return normalize_chart(spec)


def extract_chart_blocks(text):
    """Pull <<<CHART>>> / ```chart fences out of model text. Returns (charts, clean_text)."""
    text = text or ''
    charts = []

    def _take(pattern):
        nonlocal text
        found = []

        def repl(m):
            spec = normalize_chart(m.group(1).strip())
            if spec:
                found.append(spec)
            return ''

        text = pattern.sub(repl, text)
        return found

    charts.extend(_take(re.compile(r'<<<CHART>>>\s*([\s\S]*?)<<<END>>>', re.I)))
    charts.extend(_take(re.compile(r'```(?:chart|json-chart)\s*([\s\S]*?)```', re.I)))
    text = re.sub(r'<<<(?:CHART|END)>>>', '', text)
    text = re.sub(r'\n{3,}', '\n\n', text).strip()
    return charts, text


def charts_from_markdown_tables(text):
    """Turn numeric markdown tables into bar charts."""
    out = []
    lines = (text or '').splitlines()
    buf = []

    def flush():
        if len(buf) < 3:
            buf.clear()
            return
        rows = []
        for line in buf:
            cells = [c.strip() for c in line.strip().strip('|').split('|')]
            rows.append(cells)
        if len(rows) < 2:
            buf.clear()
            return
        if all(re.match(r'^:?-{2,}:?$', c or '') for c in rows[1]):
            header, body = rows[0], rows[2:]
        else:
            header, body = rows[0], rows[1:]
        if len(header) < 2 or not body:
            buf.clear()
            return
        numeric_cols = []
        for ci in range(1, len(header)):
            nums = [_to_num(r[ci]) if ci < len(r) else None for r in body]
            if nums and all(n is not None for n in nums):
                numeric_cols.append((ci, header[ci] or f'ค่า {ci}', nums))
        labels = [_clip(r[0], 48) for r in body if r]
        if len(labels) < 2 or not numeric_cols:
            buf.clear()
            return
        spec = normalize_chart({
            'type': 'bar',
            'title': _clip(header[0], 80) or 'ตารางตัวเลข',
            'labels': labels,
            'datasets': [{'label': name, 'data': vals} for _, name, vals in numeric_cols[:MAX_DATASETS]],
        })
        if spec:
            out.append(spec)
        buf.clear()

    for line in lines:
        if re.match(r'^\s*\|.+\|\s*$', line):
            buf.append(line)
        else:
            flush()
    flush()
    return out


def _from_skill(text):
    charts = []
    m = re.search(
        r'ผ่านมาตรฐาน\s+(\d+).*?ต้องพัฒนา\s+(\d+).*?วิกฤต\s+(\d+)',
        text, re.S,
    )
    if m:
        pending = re.search(r'รอผล\s+(\d+)', text)
        labels = ['ผ่านมาตรฐาน', 'ต้องพัฒนา', 'วิกฤต']
        data = [int(m.group(1)), int(m.group(2)), int(m.group(3))]
        if pending and int(pending.group(1)) > 0:
            labels.append('รอผล')
            data.append(int(pending.group(1)))
        charts.append(_chart('doughnut', 'สถานะสมรรถนะของฉัน', labels, data, 'ข้อ'))

    cats = re.search(r'แยกตามหมวด:\s*(.+)', text)
    if cats:
        labels, data = [], []
        for part in cats.group(1).split('·'):
            cm = re.search(r'(.+?)\s+(\d+)/(\d+)\s+\((\d+(?:\.\d+)?)%\)', part.strip())
            if cm:
                labels.append(cm.group(1).strip())
                data.append(_to_num(cm.group(4)))
        if len(labels) >= 2:
            charts.append(_chart('bar', 'อัตราบรรลุตามหมวดสมรรถนะ', labels, data, '%'))

    trend = re.search(r'แนวโน้มข้ามรอบ:\s*(.+)', text)
    if trend:
        labels, data = [], []
        for tm in re.finditer(r'(\S+)\s+(\d+(?:\.\d+)?)%', trend.group(1)):
            labels.append(tm.group(1))
            data.append(_to_num(tm.group(2)))
        if len(labels) >= 2:
            charts.append(_chart('line', 'แนวโน้ม Achievement ข้ามรอบ', labels, data, '%'))

    gap_labels, req, act = [], [], []
    for gm in re.finditer(
        r'-\s+(.+?)\s+\[[^\]]+\]\s+ต้องการ\s+(\d+(?:\.\d+)?)\s*/\s*ได้\s+(\d+(?:\.\d+)?)',
        text,
    ):
        gap_labels.append(gm.group(1).strip())
        req.append(_to_num(gm.group(2)))
        act.append(_to_num(gm.group(3)))
        if len(gap_labels) >= 8:
            break
    if len(gap_labels) >= 2:
        spec = normalize_chart({
            'type': 'bar',
            'title': 'ช่องว่างสมรรถนะ (ต้องการ vs ได้)',
            'labels': gap_labels,
            'datasets': [
                {'label': 'ต้องการ', 'data': req},
                {'label': 'ได้', 'data': act},
            ],
            'horizontal': True,
        })
        if spec:
            charts.append(spec)
    return [c for c in charts if c]


def _from_jd(text):
    labels, data = [], []
    for m in re.finditer(r'^[-•]\s+(.+?)\s+·\s+(\d+)\s+ตำแหน่ง\s*$', text, re.M):
        labels.append(m.group(1).strip())
        data.append(int(m.group(2)))
    if len(labels) < 2:
        labels, data = [], []
        for m in re.finditer(r'^(.+?)\s+\((\d+)\s+ตำแหน่ง\):\s*$', text, re.M):
            labels.append(m.group(1).strip())
            data.append(int(m.group(2)))
    if len(labels) >= 2:
        return [_chart('bar', 'จำนวนตำแหน่งตามหน่วยงาน', labels[:MAX_LABELS], data[:MAX_LABELS], 'ตำแหน่ง')]
    return []


def _from_lms(text):
    learning = done = None
    m = re.search(r'LMS:\s*กำลังเรียน\s+(\d+)\s*·\s*จบแล้ว\s+(\d+)', text)
    if m:
        learning, done = int(m.group(1)), int(m.group(2))
    else:
        a = re.search(r'กำลังเรียน\s+\((\d+)\)', text)
        b = re.search(r'เรียนจบแล้ว\s+\((\d+)', text)
        if a and b:
            learning, done = int(a.group(1)), int(b.group(1))
    if learning is None or done is None or (learning == 0 and done == 0):
        return []
    return [_chart(
        'doughnut', 'สถานะการเรียน LMS ของฉัน',
        ['กำลังเรียน', 'เรียนจบแล้ว'],
        [learning, done],
        'คอร์ส',
    )]


def _from_overview(text):
    charts = []
    sm = re.search(
        r'Skill Matrix[^:\n]*:\s*บรรลุ\s+(\d+(?:\.\d+)?)%\s*·\s*ผ่าน\s+(\d+)/(\d+)\s*·\s*ต้องพัฒนา\s+(\d+)\s*·\s*วิกฤต\s+(\d+)',
        text,
    )
    if sm:
        charts.append(_chart(
            'doughnut', 'สถานะ Skill Matrix ของฉัน',
            ['ผ่าน', 'ต้องพัฒนา', 'วิกฤต'],
            [int(sm.group(2)), int(sm.group(4)), int(sm.group(5))],
            'ข้อ',
        ))
    car = re.search(r'จองรถ:\s*รออนุมัติ\s+(\d+)\s*·\s*อนุมัติแล้วที่จะถึง\s+(\d+)', text)
    if car and (int(car.group(1)) or int(car.group(2))):
        charts.append(_chart(
            'bar', 'การจองรถของฉัน',
            ['รออนุมัติ', 'อนุมัติแล้ว (ที่จะถึง)'],
            [int(car.group(1)), int(car.group(2))],
            'รายการ',
        ))
    return [c for c in charts if c]


def _from_oil(text, want=False):
    if not want:
        return []
    used = re.search(r'(?:ได้|ใช้สิทธิ์แล้ว\s*\()\s*(\d+)\s*ขวด', text)
    left = re.search(r'เหลือ\s+1\s+ครั้ง\s+\((\d+)\s+ขวด\)', text)
    if 'เหลือ 0' in text and used:
        return [_chart(
            'doughnut', 'โควตาน้ำมันพืชรอบนี้',
            ['ใช้แล้ว', 'เหลือ'],
            [int(used.group(1)), 0],
            'ขวด',
        )]
    if left:
        bottles = int(left.group(1))
        return [_chart(
            'doughnut', 'โควตาน้ำมันพืชรอบนี้',
            ['ใช้แล้ว', 'เหลือ'],
            [0, bottles],
            'ขวด',
        )]
    return []


def _from_kaizen(text, want=False):
    if not want:
        return []
    m = re.search(r'จำนวนข้อเสนอ:\s+(\d+)\s*·\s*คะแนนรวมจากรายการเหล่านี้:\s+(\d+)', text)
    if m and (int(m.group(1)) or int(m.group(2))):
        return [_chart(
            'bar', 'ข้อเสนอ SPARK ของฉัน',
            ['จำนวนข้อเสนอ', 'คะแนนรวม'],
            [int(m.group(1)), int(m.group(2))],
            'ค่า',
        )]
    return []


def charts_from_tool_blocks(blocks, want=False):
    text = '\n\n'.join(b for b in (blocks or []) if b)
    if not text:
        return []
    found = []
    found.extend(_from_skill(text))
    found.extend(_from_jd(text))
    found.extend(_from_lms(text))
    found.extend(_from_overview(text))
    found.extend(_from_oil(text, want=want))
    found.extend(_from_kaizen(text, want=want))
    return found


def _chart_key(spec):
    ds0 = (spec.get('datasets') or [{}])[0]
    return (
        spec.get('type'),
        tuple(spec.get('labels') or []),
        tuple(ds0.get('data') or []),
    )


def build_charts(question, tool_blocks, answer_text, llm_charts=None, want=None):
    """Merge LLM / tool / table charts. Auto-attach when there are 3+ numeric points."""
    if want is None:
        want = wants_visual(question)
    out, seen = [], set()

    def add(spec):
        if not spec or len(out) >= MAX_CHARTS:
            return
        spec = normalize_chart(spec)
        if not spec:
            return
        key = _chart_key(spec)
        if key in seen:
            return
        seen.add(key)
        out.append(spec)

    for spec in llm_charts or []:
        add(spec)
    if len(out) < MAX_CHARTS:
        for spec in charts_from_tool_blocks(tool_blocks, want=want):
            add(spec)
    if len(out) < MAX_CHARTS:
        for spec in charts_from_markdown_tables(answer_text or ''):
            add(spec)

    if want:
        return out[:MAX_CHARTS]

    auto = [c for c in out if _point_count(c) >= 3]
    return auto[:1]


def visual_hint(question, has_tools):
    """Extra system context so the model emits tables/CHART from real numbers only."""
    if not has_tools and not wants_visual(question):
        return ''
    if wants_visual(question):
        return (
            '[คำสั่งแสดงผล] ผู้ใช้ขอตารางหรือกราฟ — '
            'ใส่ตาราง Markdown จากตัวเลขในเครื่องมือ และใส่บล็อก <<<CHART>>> ตามสเปก '
            'ห้ามแต่งตัวเลขที่ไม่มีในเครื่องมือ ถ้าไม่มีตัวเลขพอ ให้บอกตรงๆ'
        )
    return (
        '[คำสั่งแสดงผล] ถ้ามีตัวเลขเปรียบเทียบตั้งแต่ 3 รายการขึ้นไป '
        'ให้ใส่ตาราง Markdown สั้นๆ และบล็อก <<<CHART>>> จากตัวเลขจริงเท่านั้น'
    )
