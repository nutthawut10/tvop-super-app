"""Document ingest + BM25-style retrieval for the AI knowledge base."""

import math
import os
import re
import shutil
import uuid
from collections import Counter

from flask import current_app
from werkzeug.utils import secure_filename

from app import db
from app.ai_governance import can_access_document


ALLOWED_KB_EXTENSIONS = {
    'pdf', 'doc', 'docx', 'xls', 'xlsx', 'csv', 'txt', 'md', 'ppt', 'pptx', 'json',
}
MAX_KB_BYTES = 20 * 1024 * 1024
CHUNK_SIZE = 900
CHUNK_OVERLAP = 120

TOKEN_RE = re.compile(r'[a-z0-9]+|[\u0e00-\u0e7f]{2,}', re.I)


def allowed_kb_file(filename):
    if not filename or '.' not in filename:
        return False
    return filename.rsplit('.', 1)[-1].lower() in ALLOWED_KB_EXTENSIONS


def kb_private_dir():
    """เก็บต้นฉบับนอก static/ — ไม่ให้เปิดผ่าน /static/uploads โดยตรง"""
    folder = os.path.join(current_app.instance_path, 'ai_kb')
    os.makedirs(folder, exist_ok=True)
    return folder


def kb_upload_dir():
    return kb_private_dir()


def _legacy_kb_dirs():
    return [
        os.path.join(current_app.static_folder, 'uploads', 'ai_kb'),
        os.path.join(current_app.root_path, 'static', 'uploads', 'ai_kb'),
        os.path.join(current_app.root_path, '..', 'uploads', 'ai_kb'),
    ]


KB_MIME = {
    'pdf': 'application/pdf',
    'txt': 'text/plain; charset=utf-8',
    'md': 'text/plain; charset=utf-8',
    'json': 'application/json; charset=utf-8',
    'csv': 'text/csv; charset=utf-8',
    'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    'pptx': 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
    'doc': 'application/msword',
    'xls': 'application/vnd.ms-excel',
    'ppt': 'application/vnd.ms-powerpoint',
}

# ชนิดที่เบราว์เซอร์แสดงใน iframe/object ได้โดยตรง
KB_EMBED_EXTS = frozenset({'pdf', 'txt', 'md', 'json', 'csv'})


def kb_mime(ext):
    return KB_MIME.get((ext or '').lower().lstrip('.'), 'application/octet-stream')


def _kb_safe_name(stored):
    name = os.path.basename((stored or '').replace('\\', '/')) if stored else ''
    if not name or '..' in name or '/' in name or '\\' in name:
        return ''
    return name


def _kb_isfile(path):
    """isfile บน SMB/Z: บางครั้งพลาด — ลอง exists + listdir ซ้ำ"""
    if not path:
        return False
    path = os.path.normpath(path)
    for _ in range(3):
        try:
            if os.path.isfile(path) or (os.path.exists(path) and not os.path.isdir(path)):
                return True
        except OSError:
            pass
        try:
            folder, name = os.path.split(path)
            if folder and name and os.path.isdir(folder):
                for fname in os.listdir(folder):
                    if fname.lower() == name.lower():
                        return True
        except OSError:
            pass
    return False


def kb_abs_path(doc):
    """คืน path จริงของไฟล์เอกสาร หรือ None ถ้าไม่มี/ไม่ปลอดภัย"""
    stored = getattr(doc, 'stored_path', None) or ''
    name = _kb_safe_name(stored)
    candidates = []
    if name:
        candidates.append(os.path.join(kb_private_dir(), name))
        for folder in _legacy_kb_dirs():
            candidates.append(os.path.join(os.path.normpath(folder), name))
    rel = stored.replace('\\', '/').lstrip('/')
    if rel and '..' not in rel.split('/'):
        candidates.append(os.path.join(current_app.instance_path, rel.replace('/', os.sep)))
        candidates.append(os.path.join(current_app.static_folder, rel.replace('/', os.sep)))
        candidates.append(os.path.normpath(os.path.join(current_app.root_path, '..', rel.replace('/', os.sep))))
        if rel.startswith('instance/'):
            candidates.append(os.path.normpath(os.path.join(current_app.root_path, '..', rel.replace('/', os.sep))))
    seen = set()
    for path in candidates:
        path = os.path.normpath(path)
        if path in seen:
            continue
        seen.add(path)
        if _kb_isfile(path):
            return path
    if name:
        try:
            folder = kb_private_dir()
            for fname in os.listdir(folder):
                if fname.lower() == name.lower():
                    return os.path.join(folder, fname)
        except OSError:
            pass
    return None


def relocate_kb_file(doc):
    """ย้ายไฟล์จาก static/uploads เข้า instance/ai_kb แล้วอัปเดต stored_path"""
    src = kb_abs_path(doc)
    if not src:
        return None
    dest_dir = kb_private_dir()
    dest = os.path.join(dest_dir, os.path.basename(src))
    if os.path.normpath(src) != os.path.normpath(dest):
        try:
            shutil.copy2(src, dest)
            if os.path.isfile(dest) and os.path.getsize(dest) == os.path.getsize(src):
                try:
                    if os.path.normpath(current_app.static_folder) in os.path.normpath(src):
                        os.remove(src)
                except OSError:
                    pass
        except OSError:
            return src if os.path.isfile(src) else None
    new_rel = f'ai_kb/{os.path.basename(dest)}'
    if getattr(doc, 'stored_path', None) != new_rel:
        doc.stored_path = new_rel
        try:
            from app import db
            db.session.add(doc)
            db.session.commit()
        except Exception:
            pass
    return dest if _kb_isfile(dest) else src


def text_is_readable(text):
    """ข้อความที่ดึงจาก PDF ไทยมักเพี้ยนเมื่อฟอนต์ไม่มี ToUnicode"""
    s = text or ''
    if not s.strip():
        return False
    thai = len(re.findall(r'[\u0e00-\u0e7f]', s))
    ascii_letters = len(re.findall(r'[A-Za-z]', s))
    weird = len(re.findall(r'[\u0080-\u024f]', s))
    if weird > 40 and weird > (thai + ascii_letters) * 1.2:
        return False
    return True


def save_kb_file(file_storage):
    # ดึงนามสกุลจากชื่อไฟล์ต้นฉบับก่อน — secure_filename ตัดอักษรไทยทิ้ง
    # ทำให้ 'เอกสาร.pdf' กลายเป็น 'pdf' และนามสกุลหายไป
    original = file_storage.filename or 'file'
    ext = original.rsplit('.', 1)[-1].lower() if '.' in original else 'bin'
    if not re.fullmatch(r'[a-z0-9]{1,10}', ext):
        safe = secure_filename(original)
        ext = safe.rsplit('.', 1)[-1].lower() if '.' in safe else 'bin'
    unique = f'{uuid.uuid4().hex}.{ext}'
    dest = os.path.join(kb_upload_dir(), unique)
    size = 0
    try:
        with open(dest, 'wb') as out:
            stream = file_storage.stream
            while True:
                chunk = stream.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_KB_BYTES:
                    raise ValueError(f'ไฟล์ใหญ่เกิน {MAX_KB_BYTES // (1024 * 1024)} MB')
                out.write(chunk)
            out.flush()
            os.fsync(out.fileno())
    except Exception:
        try:
            if os.path.exists(dest):
                os.unlink(dest)
        except OSError:
            pass
        raise
    if not os.path.isfile(dest) or os.path.getsize(dest) <= 0:
        raise RuntimeError('บันทึกไฟล์ลงเซิร์ฟเวอร์ไม่สำเร็จ')
    rel = f'ai_kb/{unique}'
    return rel, dest, ext, size


def extract_text(path, ext):
    ext = (ext or '').lower().lstrip('.')
    try:
        if ext == 'pdf':
            return _extract_pdf(path)
        if ext in ('docx',):
            return _extract_docx(path)
        if ext in ('xlsx', 'xls'):
            return _extract_xlsx(path)
        if ext == 'csv':
            return _extract_csv(path)
        if ext in ('pptx',):
            return _extract_pptx(path)
        if ext in ('txt', 'md', 'json'):
            return _extract_plain(path)
        if ext == 'doc':
            return _extract_plain(path, encoding_fallback=True)
    except Exception as exc:
        raise RuntimeError(f'อ่านไฟล์ไม่สำเร็จ ({ext}): {exc}') from exc
    raise RuntimeError(f'ยังไม่รองรับนามสกุล .{ext}')


def _thai_count(text):
    return len(re.findall(r'[\u0e00-\u0e7f]', text or ''))


def _extract_pdf(path):
    """ดึงข้อความ PDF: PyMuPDF/pypdf ก่อน ถ้าไทยเพี้ยนใช้ Gemini Vision (ไม่ใช้ Tesseract)"""
    candidates = []
    pymu = _extract_pdf_pymupdf(path)
    if pymu:
        candidates.append(pymu)
    pyp = _extract_pdf_pypdf(path)
    if pyp:
        candidates.append(pyp)
    best = max(candidates, key=lambda t: (_thai_count(t), len(t))) if candidates else ''
    if best and text_is_readable(best) and (_thai_count(best) >= 40 or not _looks_thai_pdf_garbled(best)):
        return best
    vision = _extract_pdf_gemini_vision(path)
    if vision and (_thai_count(vision) > _thai_count(best) or (text_is_readable(vision) and not best)):
        return vision
    return best or vision or ''


def _looks_thai_pdf_garbled(text):
    s = text or ''
    if not s.strip():
        return True
    return not text_is_readable(s)


def _extract_pdf_pypdf(path):
    try:
        from pypdf import PdfReader
    except ImportError:
        return ''
    try:
        reader = PdfReader(path)
        pages = []
        for i, page in enumerate(reader.pages, start=1):
            text = (page.extract_text() or '').strip()
            if text:
                pages.append(f'[หน้า {i}]\n{text}')
        return '\n\n'.join(pages)
    except Exception:
        return ''


def _extract_pdf_pymupdf(path):
    try:
        import fitz
    except ImportError:
        return ''
    try:
        doc = fitz.open(path)
        pages = []
        for i, page in enumerate(doc, start=1):
            text = (page.get_text('text') or '').strip()
            if text:
                pages.append(f'[หน้า {i}]\n{text}')
        doc.close()
        return '\n\n'.join(pages)
    except Exception:
        return ''


def _extract_pdf_gemini_vision(path):
    """เรนเดอร์หน้า PDF เป็นภาพ แล้วให้ Gemini อ่านภาษาไทย — ไม่ต้องติดตั้ง OCR ในเครื่อง"""
    try:
        import fitz
        from app.ai_llm import gemini_ocr_images
    except ImportError:
        return ''
    try:
        doc = fitz.open(path)
    except Exception:
        return ''
    images = []
    try:
        matrix = fitz.Matrix(1.6, 1.6)
        for page in doc:
            pix = page.get_pixmap(matrix=matrix, alpha=False)
            images.append(pix.tobytes('jpeg'))
    finally:
        doc.close()
    if not images:
        return ''
    texts = []
    batch = 3
    for start in range(0, len(images), batch):
        chunk = images[start:start + batch]
        page_from = start + 1
        page_to = start + len(chunk)
        prompt = (
            f'ถอดข้อความจากเอกสารหน้า {page_from}'
            + (f' ถึง {page_to}' if page_to > page_from else '')
            + ' เป็นภาษาไทยและอังกฤษตามต้นฉบับ '
            'ขึ้นต้นแต่ละหน้าด้วยบรรทัด [หน้า N] '
            'คงหัวข้อ หมายเลขข้อ และย่อหน้า อย่าสรุปหรือแปล'
        )
        result = gemini_ocr_images(chunk, prompt=prompt)
        piece = (result.get('text') or '').strip()
        if result.get('error') and not piece:
            current_app.logger.warning(
                'Gemini PDF OCR pages %s-%s: %s', page_from, page_to, result.get('error')
            )
            continue
        texts.append(piece)
    return '\n\n'.join(t for t in texts if t)


def _extract_docx(path):
    try:
        from docx import Document
    except ImportError:
        raise RuntimeError('ยังไม่ได้ติดตั้ง python-docx')
    doc = Document(path)
    parts = [p.text for p in doc.paragraphs if p.text and p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                parts.append(' | '.join(cells))
    return '\n'.join(parts)


def _extract_xlsx(path):
    import openpyxl
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    blocks = []
    for sheet in wb.worksheets:
        rows = []
        for i, row in enumerate(sheet.iter_rows(values_only=True)):
            vals = [str(c).strip() for c in row if c is not None and str(c).strip()]
            if vals:
                rows.append(' | '.join(vals))
            if i > 4000:
                rows.append('… (ตัดตารางที่ยาวเกินไป)')
                break
        if rows:
            blocks.append(f'[ชีต {sheet.title}]\n' + '\n'.join(rows))
    wb.close()
    return '\n\n'.join(blocks)


def _extract_csv(path):
    import csv
    lines = []
    with open(path, 'r', encoding='utf-8-sig', errors='replace') as fh:
        reader = csv.reader(fh)
        for i, row in enumerate(reader):
            vals = [c.strip() for c in row if c and c.strip()]
            if vals:
                lines.append(' | '.join(vals))
            if i > 4000:
                lines.append('… (ตัดไฟล์ที่ยาวเกินไป)')
                break
    return '\n'.join(lines)


def _extract_pptx(path):
    try:
        from pptx import Presentation
    except ImportError:
        raise RuntimeError('ยังไม่ได้ติดตั้ง python-pptx')
    prs = Presentation(path)
    slides = []
    for i, slide in enumerate(prs.slides, start=1):
        texts = []
        for shape in slide.shapes:
            if hasattr(shape, 'text') and shape.text:
                texts.append(shape.text.strip())
        if texts:
            slides.append(f'[สไลด์ {i}]\n' + '\n'.join(texts))
    return '\n\n'.join(slides)


def _extract_plain(path, encoding_fallback=False):
    encodings = ['utf-8-sig', 'utf-8', 'cp874', 'tis-620', 'latin-1']
    last_err = None
    for enc in encodings:
        try:
            with open(path, 'r', encoding=enc, errors='strict' if not encoding_fallback else 'replace') as fh:
                return fh.read()
        except Exception as exc:
            last_err = exc
            continue
    raise RuntimeError(last_err or 'อ่านไฟล์ข้อความไม่สำเร็จ')


def chunk_text(text, size=CHUNK_SIZE, overlap=CHUNK_OVERLAP):
    text = re.sub(r'\r\n?', '\n', text or '')
    text = re.sub(r'\n{3,}', '\n\n', text).strip()
    if not text:
        return []
    chunks = []
    start = 0
    n = len(text)
    while start < n:
        end = min(n, start + size)
        if end < n:
            window = text[start:end]
            split_at = max(window.rfind('\n\n'), window.rfind('\n'), window.rfind(' '))
            if split_at > size * 0.4:
                end = start + split_at
        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= n:
            break
        start = max(end - overlap, start + 1)
    return chunks


def ingest_document(doc, abs_path=None):
    from app.models import AIKnowledgeChunk
    abs_path = abs_path or kb_abs_path(doc)
    if not abs_path or not os.path.isfile(abs_path):
        raise RuntimeError('ไม่พบไฟล์ต้นฉบับบนเซิร์ฟเวอร์')
    text = extract_text(abs_path, doc.file_ext)
    if not (text or '').strip():
        raise RuntimeError('ไม่พบข้อความในไฟล์ (อาจเป็นสแกนภาพ)')

    AIKnowledgeChunk.query.filter_by(doc_id=doc.id).delete(synchronize_session=False)
    chunks = chunk_text(text)
    for i, content in enumerate(chunks):
        db.session.add(AIKnowledgeChunk(
            doc_id=doc.id,
            chunk_index=i,
            content=content,
            token_count=len(content),
            page_hint=_page_hint(content),
        ))
    doc.chunk_count = len(chunks)
    doc.status = 'ready'
    doc.error_message = None
    from datetime import datetime
    doc.published_at = datetime.now()
    db.session.commit()
    return len(chunks)


def _page_hint(content):
    m = re.search(r'\[(หน้า|ชีต|สไลด์)[^\]]+\]', content)
    return m.group(0) if m else None


_QUERY_STOP = frozenset({
    'และ', 'ที่', 'ของ', 'ใน', 'เป็น', 'ได้', 'ไม่', 'มี', 'การ', 'แล้ว',
    'หรือ', 'กับ', 'จาก', 'นี้', 'นั้น', 'ครับ', 'ค่ะ', 'คะ', 'ไหม', 'มั้ย',
    'อย่างไร', 'ยังไง', 'วิธี', 'อะไร', 'บ้าง', 'ให้', 'ว่า', 'คือ', 'จะ',
    'ถึง', 'โดย', 'เพื่อ', 'แบบ', 'อย่าง', 'ใคร', 'คนไหน', 'ช่วย', 'บอก',
    'อยาก', 'รู้', 'หน่อย', 'ด้วย', 'ตอนนี้', 'ยัง', 'the', 'and', 'for',
    'with', 'how', 'what', 'who', 'this', 'that',
})

# คำที่โผล่แทบทุกเอกสาร — ใช้เป็นเงื่อนไขค้นไม่ได้ เช่น "app" ในข้อบังคับ
_GENERIC_QUERY = frozenset({
    'app', 'apps', 'แอป', 'แอพ', 'application', 'ระบบ', 'คน', 'ทำ',
    'super', 'tvop', 'portal', 'hr', 'องค์กร', 'บริษัท', 'เอกสาร',
    'ข้อมูล', 'งาน', 'ผู้ใช้', 'พนักงาน', 'service', 'center',
})


def tokenize(text):
    raw = TOKEN_RE.findall((text or '').lower())
    extra = []
    for tok in raw:
        # ภาษาไทยไม่มีช่องว่างคั่นคำ — แตกเป็น trigram แบบเลื่อนทีละ 1 ตัวอักษร
        # (ถ้าเลื่อนทีละ 2 trigram ของคำถามกับเอกสารจะเหลื่อมกันแล้วไม่ตรงกันเลย)
        if re.match(r'^[\u0e00-\u0e7f]{4,}$', tok):
            extra.extend(tok[i:i + 3] for i in range(len(tok) - 2))
    return raw + extra


def content_anchors(query):
    """คำที่ต้องไปโผล่ในเอกสารจริงๆ — ตัดคำช่วยและคำกว้างที่ติดได้ทุกไฟล์"""
    anchors = []
    for tok in TOKEN_RE.findall((query or '').lower()):
        if tok in _QUERY_STOP or tok in _GENERIC_QUERY or len(tok) < 2:
            continue
        if re.match(r'^[a-z0-9]{1,3}$', tok):
            continue
        if tok not in anchors:
            anchors.append(tok)
    return anchors


_CITE_FLUFF = frozenset({
    'การใช้งาน', 'คู่มือการ', 'ผู้ใช้งาน', 'ขั้นตอน', 'รายละเอียด', 'พนักงาน',
    'องค์กร', 'ข้อมูล', 'ของระบบ', 'ระบบงาน', 'เข้าสู่ระบบ', 'หน้าหลัก',
    'สามารถ', 'สำหรับ', 'เกี่ยวกับ',
})


def answer_uses_source(answer, title, excerpt=''):
    """แหล่งอ้างอิงโผล่ในคำตอบจริงหรือไม่ — ชื่อแหล่งทั้งก้อน หรือข้อความจำเพาะจากเนื้อหา"""
    ans = re.sub(r'\s+', '', (answer or '').lower())
    if not ans:
        return False
    title_n = re.sub(r'\s+', '', re.sub(r'\([^)]*\)', '', title or '').lower())
    if len(title_n) >= 8 and title_n in ans:
        return True
    hits = []
    for tok in re.findall(r'[a-z0-9]{4,}|[\u0e00-\u0e7f]{6,}', (excerpt or '').lower()):
        if len(tok) < 6 or tok in _CITE_FLUFF or tok in _GENERIC_QUERY or tok in hits:
            continue
        if tok in ans:
            hits.append(tok)
            if len(hits) >= 2:
                return True
    return False


def chunk_has_anchor(blob, anchors):
    """ชิ้นเอกสารต้องมีคำถามทั้งคำ หรือช่วง 5 ตัวที่จำเพาะ ไม่ใช่แค่ trigram บังเอิญ"""
    if not anchors or not blob:
        return False
    for tok in anchors:
        if tok in blob:
            return True
        if re.match(r'^[\u0e00-\u0e7f]{6,}$', tok):
            for i in range(len(tok) - 4):
                if tok[i:i + 5] in blob:
                    return True
    return False


def query_tokens(text):
    """คำสำคัญของคำถาม ไม่เอาคำช่วย และเติม trigram ของคำไทยยาวเพื่อให้ชนกับข้อความที่ติดกัน"""
    raw = [
        tok for tok in TOKEN_RE.findall((text or '').lower())
        if tok not in _QUERY_STOP and len(tok) >= 2
    ]
    extra = []
    for tok in raw:
        if re.match(r'^[\u0e00-\u0e7f]{4,}$', tok):
            extra.extend(tok[i:i + 3] for i in range(len(tok) - 2))
    seen = []
    for tok in raw + extra:
        if tok not in seen:
            seen.append(tok)
    return seen or tokenize(text)


# --- In-process index cache -------------------------------------------------
# เดิม: ทุกคำถามโหลด chunk ทั้ง KB + tokenize ใหม่หมด (และ compose_context เรียกได้ 2 ครั้ง)
# ตอนนี้: tokenize ครั้งเดียวต่อ "ลายเซ็นเอกสาร" (id/published_at/chunk_count) แล้ว reuse
_INDEX_CACHE = {'sig': None, 'data': ([], [], Counter(), 1.0)}


def _corpus_signature(docs):
    return tuple(sorted((d.id, str(d.published_at or ''), d.chunk_count or 0) for d in docs))


def _build_index(docs):
    from app.models import AIKnowledgeChunk
    doc_ids = [d.id for d in docs]
    entries, tfs = [], []
    df = Counter()
    if doc_ids:
        rows = (
            db.session.query(
                AIKnowledgeChunk.id, AIKnowledgeChunk.doc_id, AIKnowledgeChunk.content,
                AIKnowledgeChunk.page_hint, AIKnowledgeChunk.chunk_index,
            ).filter(AIKnowledgeChunk.doc_id.in_(doc_ids)).all()
        )
        for cid, did, content, hint, cidx in rows:
            toks = tokenize(content)
            if not toks:
                continue
            tf = Counter(toks)
            entries.append({
                'id': cid, 'doc_id': did, 'content': content, 'page_hint': hint,
                'chunk_index': cidx, 'dl': len(toks),
            })
            tfs.append(tf)
            df.update(tf.keys())
    avgdl = (sum(e['dl'] for e in entries) / len(entries)) if entries else 1.0
    return entries, tfs, df, avgdl


def _get_index(docs):
    """คืน (entries, tfs, df, avgdl) — เก็บเป็น tuple เดียวเพื่อให้ thread อื่นอ่านได้ชุดที่สอดคล้องกัน"""
    sig = _corpus_signature(docs)
    if _INDEX_CACHE['sig'] != sig:
        data = _build_index(docs)
        _INDEX_CACHE['data'] = data
        _INDEX_CACHE['sig'] = sig
        return data
    return _INDEX_CACHE['data']


def retrieve_chunks(query, user, top_k=6):
    from app.models import AIKnowledgeDoc
    docs = AIKnowledgeDoc.query.filter_by(status='ready').all()
    doc_by_id = {d.id: d for d in docs}
    allowed_ids = {d.id for d in docs if can_access_document(user, d)}
    if not allowed_ids:
        return []
    q_tokens = query_tokens(query)
    anchors = content_anchors(query)
    if not q_tokens or not anchors:
        return []

    entries, tfs, df, avgdl = _get_index(docs)
    n = len(entries)
    if not n:
        return []

    k1, b = 1.5, 0.75
    q_set = set(q_tokens)
    # idf คำนวณครั้งเดียวต่อ term ไม่ใช่ต่อ chunk
    idf = {
        term: math.log((n - df[term] + 0.5) / (df[term] + 0.5) + 1)
        for term in q_set if term in df
    }
    q_lower = (query or '').lower()
    raw_sig = [
        tok for tok in TOKEN_RE.findall(q_lower)
        if tok not in _QUERY_STOP and len(tok) >= 2
    ][:8]
    phrases = []
    for i in range(len(raw_sig) - 1):
        phrases.append(raw_sig[i] + raw_sig[i + 1])
        phrases.append(raw_sig[i] + ' ' + raw_sig[i + 1])

    scored = []
    for entry, tf in zip(entries, tfs):
        if entry['doc_id'] not in allowed_ids:
            continue
        dl = entry['dl']
        content_l = entry['content'].lower()
        doc = doc_by_id.get(entry['doc_id'])
        title = ((doc.title if doc else '') or '').lower()
        if not chunk_has_anchor(title + '\n' + content_l, anchors):
            continue
        score = 0.0
        if idf:
            for term, w in idf.items():
                freq = tf.get(term)
                if not freq:
                    continue
                score += w * (freq * (k1 + 1)) / (freq + k1 * (1 - b + b * dl / avgdl))
        covered = 0
        for tok in raw_sig:
            if tf.get(tok) or tok in content_l:
                covered += 1
                if tok not in tf:
                    score += 0.85
        if raw_sig and covered:
            score += 1.25 * (covered / len(raw_sig))
            if covered == len(raw_sig) and len(raw_sig) >= 2:
                score += 1.1
        for phrase in phrases:
            if phrase in content_l:
                score += 0.95
        if score <= 0:
            continue
        # Boost chunks whose document title/category overlaps the query
        cat = ((doc.category if doc else '') or '').lower()
        boost = 0.0
        for tok in raw_sig or q_set:
            if tok in title:
                boost += 0.45
            if tok in cat:
                boost += 0.15
        if title and title in q_lower:
            boost += 0.8
        scored.append((score + boost, entry))

    scored.sort(key=lambda x: x[0], reverse=True)
    if scored:
        best = scored[0][0]
        floor = max(1.15, best * 0.42)
        scored = [(s, e) for s, e in scored if s >= floor]
    results = []
    for score, entry in scored[:top_k]:
        doc = doc_by_id.get(entry['doc_id'])
        results.append({
            'chunk_id': entry['id'],
            'doc_id': entry['doc_id'],
            'title': doc.title if doc else 'เอกสาร',
            'file_ext': doc.file_ext if doc else 'pdf',
            'classification': doc.classification if doc else 'internal',
            'page_hint': entry['page_hint'],
            'chunk_index': entry.get('chunk_index'),
            'content': entry['content'],
            'score': round(score, 4),
        })
    return results


def _hit_from_entry(entry, doc, score):
    return {
        'chunk_id': entry['id'],
        'doc_id': entry['doc_id'],
        'title': doc.title if doc else 'เอกสาร',
        'file_ext': doc.file_ext if doc else 'pdf',
        'classification': doc.classification if doc else 'internal',
        'page_hint': entry.get('page_hint'),
        'chunk_index': entry.get('chunk_index'),
        'content': entry['content'],
        'score': round(score, 4),
    }


def _with_neighbors(hits, user, limit):
    """ดึงชิ้นก่อน-หลังในเอกสารเดียวกัน เพื่อไม่ให้คำตอบขาดช่วงที่อยู่คนละชิ้น"""
    from app.models import AIKnowledgeDoc
    docs = AIKnowledgeDoc.query.filter_by(status='ready').all()
    allowed_ids = {d.id for d in docs if can_access_document(user, d)}
    entries, _tfs, _df, _avg = _get_index(docs)
    by_pos = {}
    by_id = {}
    doc_by_id = {d.id: d for d in docs}
    for entry in entries:
        if entry['doc_id'] not in allowed_ids:
            continue
        by_id[entry['id']] = entry
        if entry.get('chunk_index') is not None:
            by_pos[(entry['doc_id'], entry['chunk_index'])] = entry

    out = []
    seen = set()
    core_limit = min(len(hits), max(4, limit - 2))
    for hit in hits[:core_limit]:
        if hit['chunk_id'] in seen:
            continue
        out.append(hit)
        seen.add(hit['chunk_id'])
    for hit in list(out):
        parent = by_id.get(hit['chunk_id'])
        if not parent or parent.get('chunk_index') is None:
            continue
        for delta in (1, -1):
            if len(out) >= limit:
                break
            nb = by_pos.get((parent['doc_id'], parent['chunk_index'] + delta))
            if not nb or nb['id'] in seen:
                continue
            doc = doc_by_id.get(nb['doc_id'])
            out.append(_hit_from_entry(nb, doc, (hit.get('score') or 0) * 0.2))
            seen.add(nb['id'])
    return out[:limit]


def retrieve_for_answer(question, expanded_query, user, top_k=8):
    """ค้นจากคำถามจริงก่อน แล้วค่อยเติมจากคำขยายเฉพาะชิ้นที่ยังเกี่ยวกับคำถาม"""
    primary = retrieve_chunks(question, user, top_k=top_k)
    merged = list(primary)
    seen = {h['chunk_id'] for h in merged}
    expanded = (expanded_query or '').strip()
    if expanded and expanded != (question or '').strip():
        extra = retrieve_chunks(expanded, user, top_k=5)
        anchors = content_anchors(question)
        best = primary[0]['score'] if primary else 0
        for hit in extra:
            if hit['chunk_id'] in seen:
                continue
            blob = ((hit.get('title') or '') + '\n' + (hit.get('content') or '')).lower()
            if not chunk_has_anchor(blob, anchors):
                continue
            if best and hit['score'] < best * 0.45 and len(merged) >= 3:
                continue
            merged.append(hit)
            seen.add(hit['chunk_id'])
    merged.sort(key=lambda h: h.get('score') or 0, reverse=True)
    return _with_neighbors(merged[:top_k], user, limit=top_k)
