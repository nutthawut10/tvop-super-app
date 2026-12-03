"""LMS image upload helpers — save files under static/uploads/lms/."""

import os
import uuid
import ipaddress
import socket
from urllib.parse import urlparse

from flask import current_app
from werkzeug.utils import secure_filename
from flask import request

ALLOWED_IMAGE_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}
ALLOWED_DOCUMENT_EXTENSIONS = {'pdf', 'doc', 'docx', 'ppt', 'pptx', 'xls', 'xlsx', 'txt'}
MAX_IMAGE_BYTES = None  # None = unlimited
MAX_DOCUMENT_BYTES = 25 * 1024 * 1024
ALLOWED_FOLDERS = frozenset({'courses', 'lessons', 'paths', 'badges', 'general', 'documents'})


def allowed_lms_image(filename):
    if not filename or '.' not in filename:
        return False
    return filename.rsplit('.', 1)[1].lower() in ALLOWED_IMAGE_EXTENSIONS


def normalize_lms_image_path(path):
    """Return path relative to static/ (e.g. uploads/lms/courses/abc.jpg)."""
    if not path:
        return None
    p = str(path).strip()
    if p.startswith('http://') or p.startswith('https://'):
        return p
    if p.startswith('/static/'):
        p = p[len('/static/'):]
    elif p.startswith('static/'):
        p = p[len('static/'):]
    p = p.lstrip('/')
    return p or None


def _normalize_upload_rel_path(path):
    """Normalize to forward-slash relative path (Windows-safe)."""
    norm = str(path or '').strip().replace('\\', '/')
    while '//' in norm:
        norm = norm.replace('//', '/')
    if norm.startswith('./'):
        norm = norm[2:]
    return norm.lstrip('/')


def save_lms_image(file, folder='courses'):
    """Save uploaded image; return relative static path or None."""
    if not file or not getattr(file, 'filename', None):
        return None
    if folder not in ALLOWED_FOLDERS:
        folder = 'general'
    if not allowed_lms_image(file.filename):
        return None

    file.stream.seek(0, os.SEEK_END)
    size = file.stream.tell()
    file.stream.seek(0)
    if MAX_IMAGE_BYTES is not None and size > MAX_IMAGE_BYTES:
        return None

    ext = file.filename.rsplit('.', 1)[-1].lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        return None
    unique_name = f"{uuid.uuid4().hex}.{ext}"
    upload_dir = os.path.join(current_app.static_folder, 'uploads', 'lms', folder)
    os.makedirs(upload_dir, exist_ok=True)
    filepath = os.path.join(upload_dir, unique_name)
    file.save(filepath)
    return f"uploads/lms/{folder}/{unique_name}"


def lms_image_from_request(file_key='thumbnail_file', url_key='thumbnail_url',
                           remove_key='remove_thumbnail', existing=None, folder='courses'):
    """
    Resolve image path from multipart request:
    - remove flag
    - hidden url field (already uploaded via API)
    - new file upload on submit
    - keep existing on edit
    """
    if remove_key and request.form.get(remove_key) == '1':
        return None

    url_val = normalize_lms_image_path(request.form.get(url_key, '').strip() if url_key else '')
    if url_val and is_safe_lms_image_path(url_val):
        return url_val
    if url_val:
        return '__invalid__'

    uploaded = request.files.get(file_key) if file_key else None
    if uploaded and uploaded.filename:
        saved = save_lms_image(uploaded, folder)
        if saved:
            return saved
        return '__invalid__'

    return existing


def allowed_lms_document(filename):
    if not filename or '.' not in filename:
        return False
    return filename.rsplit('.', 1)[1].lower() in ALLOWED_DOCUMENT_EXTENSIONS


def save_lms_document(file, folder='documents'):
    """Save uploaded document; return relative static path or None."""
    if not file or not getattr(file, 'filename', None):
        return None
    if folder not in ALLOWED_FOLDERS:
        folder = 'documents'
    if not allowed_lms_document(file.filename):
        return None

    file.stream.seek(0, os.SEEK_END)
    size = file.stream.tell()
    file.stream.seek(0)
    if size > MAX_DOCUMENT_BYTES:
        return None

    ext = secure_filename(file.filename).rsplit('.', 1)[1].lower()
    unique_name = f"{uuid.uuid4().hex}.{ext}"
    upload_dir = os.path.join(current_app.static_folder, 'uploads', 'lms', folder)
    os.makedirs(upload_dir, exist_ok=True)
    filepath = os.path.join(upload_dir, unique_name)
    file.save(filepath)
    return f"uploads/lms/{folder}/{unique_name}"


def lms_document_from_request(file_key='document_file', existing_key='document_path', existing=None):
    """Resolve document path from upload or hidden field on edit."""
    uploaded = request.files.get(file_key) if file_key else None
    if uploaded and uploaded.filename:
        saved = save_lms_document(uploaded)
        if saved:
            return saved
        return '__invalid__'

    path_val = normalize_lms_image_path(request.form.get(existing_key, '').strip() if existing_key else '')
    if path_val and not is_safe_lms_document_path(path_val):
        return '__invalid__'
    if path_val:
        return path_val
    return existing


def is_safe_lms_document_path(path):
    if not path:
        return False
    if str(path).startswith(('http://', 'https://')):
        return False
    norm = _normalize_upload_rel_path(path)
    if norm.startswith('..') or '/..' in f'/{norm}':
        return False
    if not norm.startswith('uploads/lms/'):
        return False
    parts = norm.split('/')
    if len(parts) < 4:
        return False
    return parts[2] in ALLOWED_FOLDERS


def is_safe_lms_image_path(path):
    """Reject path traversal and paths outside uploads/lms/."""
    if not path:
        return False
    if str(path).startswith(('http://', 'https://')):
        return False
    norm = _normalize_upload_rel_path(path)
    if norm.startswith('..') or '/..' in f'/{norm}':
        return False
    if norm.startswith('uploads/lms/'):
        parts = norm.split('/')
        if len(parts) >= 4:
            return parts[2] in ALLOWED_FOLDERS
    # Legacy seeded thumbnails under static/lms/thumbnails/
    if norm.startswith('lms/thumbnails/'):
        parts = norm.split('/')
        return len(parts) >= 3 and '..' not in parts
    return False
