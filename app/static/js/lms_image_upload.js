/**
 * LMS Admin — image upload widgets (.lms-img-upload)
 */
(function () {
    'use strict';

    const CSRF = () => (document.querySelector('meta[name="csrf-token"]') || {}).content || '';

    function staticUrl(path) {
        if (!path) return '';
        if (path.startsWith('http://') || path.startsWith('https://')) return path;
        const base = (window.LMS_STATIC_BASE || '/static/').replace(/\/?$/, '/');
        const rel = path.replace(/^\/static\//, '').replace(/^\//, '');
        return base + rel;
    }

    function setStatus(widget, message, isError) {
        const el = document.getElementById(widget.id + 'Status');
        if (!el) return;
        if (!message) {
            el.classList.add('d-none');
            el.textContent = '';
            return;
        }
        el.textContent = message;
        el.classList.remove('d-none');
        el.classList.toggle('is-error', !!isError);
    }

    function showPreview(widget, path) {
        const preview = document.getElementById(widget.id + 'Preview');
        const img = document.getElementById(widget.id + 'Img');
        const zone = document.getElementById(widget.id + 'Zone');
        const input = document.getElementById(widget.id + 'Input');
        const remove = document.getElementById(widget.id + 'Remove');
        if (!preview || !img || !zone || !input) return;

        if (path) {
            input.value = path.replace(/^\/static\//, '').replace(/^\//, '');
            img.src = staticUrl(path);
            preview.classList.remove('d-none');
            zone.classList.add('d-none');
            if (remove) remove.value = '0';
        } else {
            input.value = '';
            img.removeAttribute('src');
            preview.classList.add('d-none');
            zone.classList.remove('d-none');
        }
        setStatus(widget, '');
    }

    function clearWidget(widget) {
        const file = document.getElementById(widget.id + 'File');
        const remove = document.getElementById(widget.id + 'Remove');
        if (file) file.value = '';
        if (remove) remove.value = '1';
        showPreview(widget, null);
    }

    async function uploadFile(widget, file) {
        const url = widget.dataset.uploadUrl;
        const folder = widget.dataset.folder || 'general';
        if (!url || !file) return;

        setStatus(widget, 'กำลังอัปโหลด...', false);
        const zone = document.getElementById(widget.id + 'Zone');
        if (zone) zone.classList.add('is-uploading');

        const fd = new FormData();
        fd.append('file', file);
        fd.append('folder', folder);

        try {
            const res = await fetch(url, {
                method: 'POST',
                headers: { 'X-CSRFToken': CSRF() },
                body: fd,
            });
            const data = await res.json().catch(() => ({}));
            if (!res.ok) {
                throw new Error(data.message || 'อัปโหลดไม่สำเร็จ');
            }
            showPreview(widget, data.path);
            const fileInput = document.getElementById(widget.id + 'File');
            if (fileInput) {
                fileInput.value = '';
                fileInput.removeAttribute('name');
            }
            setStatus(widget, 'อัปโหลดสำเร็จ', false);
            setTimeout(() => setStatus(widget, ''), 2000);
        } catch (e) {
            setStatus(widget, e.message || 'อัปโหลดไม่สำเร็จ', true);
            const fileInput = document.getElementById(widget.id + 'File');
            if (fileInput) fileInput.value = '';
        } finally {
            if (zone) zone.classList.remove('is-uploading');
        }
    }

    function handleFiles(widget, files) {
        const file = files && files[0];
        if (!file) return;
        if (!file.type.startsWith('image/')) {
            setStatus(widget, 'กรุณาเลือกไฟล์รูปภาพ', true);
            return;
        }
        uploadFile(widget, file);
    }

    function bindWidget(widget) {
        if (widget.dataset.bound === '1') return;
        widget.dataset.bound = '1';

        const fileInput = document.getElementById(widget.id + 'File');
        const zone = document.getElementById(widget.id + 'Zone');

        fileInput?.addEventListener('change', () => handleFiles(widget, fileInput.files));

        zone?.addEventListener('dragover', (e) => {
            e.preventDefault();
            zone.classList.add('is-dragover');
        });
        zone?.addEventListener('dragleave', () => zone.classList.remove('is-dragover'));
        zone?.addEventListener('drop', (e) => {
            e.preventDefault();
            zone.classList.remove('is-dragover');
            handleFiles(widget, e.dataTransfer?.files);
        });
    }

    function initAll() {
        document.querySelectorAll('.lms-img-upload').forEach(bindWidget);
        document.querySelectorAll('.lms-img-upload-clear').forEach((btn) => {
            btn.addEventListener('click', () => {
                const id = btn.dataset.widget;
                const widget = id && document.getElementById(id);
                if (widget) clearWidget(widget);
            });
        });
    }

    window.LmsImageUpload = {
        set(widgetId, path) {
            const widget = document.getElementById(widgetId);
            if (widget) showPreview(widget, path || null);
        },
        clear(widgetId) {
            const widget = document.getElementById(widgetId);
            if (widget) clearWidget(widget);
        },
        init: initAll,
    };

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initAll);
    } else {
        initAll();
    }
})();
