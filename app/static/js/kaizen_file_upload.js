/**

 * Kaizen submit — accumulate photo/document uploads (multi-select + add one-by-one).

 */

(function (global) {

    'use strict';



    var stores = {};

    var previewUrls = {};



    function fileKey(file) {

        return [file.name, file.size, file.lastModified].join('|');

    }



    var MAX_IMAGE_BYTES = 10 * 1024 * 1024;
    var MAX_DOC_BYTES = 15 * 1024 * 1024;

    function formatBytes(bytes) {

        if (!bytes) return '0 B';

        var units = ['B', 'KB', 'MB', 'GB'];

        var i = 0;

        var n = bytes;

        while (n >= 1024 && i < units.length - 1) {

            n /= 1024;

            i++;

        }

        return (i === 0 ? n : n.toFixed(1)) + ' ' + units[i];

    }



    function isImageFile(file) {

        if (file.type && file.type.startsWith('image/')) return true;

        return /\.(png|jpe?g|webp|gif|bmp|heic|avif)$/i.test(file.name || '');

    }



    function isDocFile(file) {

        return /\.(pdf|docx?|xlsx?)$/i.test(file.name || '');

    }



    function syncInput(field) {

        var store = stores[field];

        var input = document.getElementById(field);

        if (!store || !input) return;

        var dt = new DataTransfer();

        store.files.forEach(function (f) { dt.items.add(f); });

        input.files = dt.files;

    }



    function syncAll() {

        Object.keys(stores).forEach(syncInput);

    }



    function hasPending() {

        return Object.keys(stores).some(function (field) {

            return stores[field].files.length > 0;

        });

    }



    function setExisting(field, count) {

        var store = stores[field];

        if (!store) return;

        var n = Math.max(0, count || 0);

        store.files = [];

        store.existing = n;

        store.max = Math.max(0, store.maxTotal - n);

        var zone = document.querySelector('.kz-upload-zone[data-field="' + field + '"]');

        if (zone) zone.setAttribute('data-existing', String(n));

        var input = document.getElementById(field);

        if (input) input.value = '';

        syncInput(field);

        renderPreview(field);

    }



    function esc(str) {

        return String(str == null ? '' : str)

            .replace(/&/g, '&amp;').replace(/</g, '&lt;')

            .replace(/>/g, '&gt;').replace(/"/g, '&quot;');

    }



    function setWrap(id, html, visible) {

        var el = document.getElementById(id);

        if (!el) return;

        if (html != null) {

            var list = el.querySelector('[id]') || el;

            if (list !== el && list.id) list.innerHTML = html;

            else el.innerHTML = html;

        }

        el.hidden = !visible;

        el.style.display = visible ? '' : 'none';

    }



    function applySaved(uploads) {

        uploads = uploads || {};

        var before = uploads.before || [];

        var after = uploads.after || [];

        var docs = uploads.docs || [];

        var beforeHtml = before.map(function (p) {

            return '<label class="kz-photo-delete-item">' +

                '<input type="checkbox" name="delete_photo_ids" value="' + Number(p.id) + '">' +

                '<img loading="lazy" alt="Before" src="' + esc(p.url) + '">' +

                '<span class="kz-photo-delete-label">ลบ</span></label>';

        }).join('');

        var afterHtml = after.map(function (p) {

            return '<label class="kz-photo-delete-item">' +

                '<input type="checkbox" name="delete_photo_ids" value="' + Number(p.id) + '">' +

                '<img loading="lazy" alt="After" src="' + esc(p.url) + '">' +

                '<span class="kz-photo-delete-label">ลบ</span></label>';

        }).join('');

        var docHtml = docs.map(function (d) {

            return '<label class="kz-doc-existing-item">' +

                '<input type="checkbox" name="delete_attachment_ids" value="' + Number(d.id) + '">' +

                '<i class="fas fa-file-alt"></i><span>' + esc(d.name) + '</span><em>ลบ</em></label>';

        }).join('');

        var beforeList = document.getElementById('existingBeforePhotos');

        var afterList = document.getElementById('existingAfterPhotos');

        var docList = document.getElementById('existingDocsList');

        if (beforeList) beforeList.innerHTML = beforeHtml;

        if (afterList) afterList.innerHTML = afterHtml;

        if (docList) docList.innerHTML = docHtml;

        setWrap('existingBeforeWrap', null, before.length > 0);

        setWrap('existingAfterWrap', null, after.length > 0);

        setWrap('existingDocsWrap', null, docs.length > 0);

        setExisting('before_photos', before.length);

        setExisting('after_photos', after.length);

        setExisting('standard_docs', docs.length);

    }



    function getCount(field) {

        var store = stores[field];

        if (!store) {

            var input = document.getElementById(field);

            return input && input.files ? input.files.length : 0;

        }

        return store.files.length;

    }



    function revokePreview(field) {

        (previewUrls[field] || []).forEach(function (url) {

            try { URL.revokeObjectURL(url); } catch (e) { /* ignore */ }

        });

        previewUrls[field] = [];

    }



    function updateZoneState(field) {

        var store = stores[field];

        if (!store) return;

        var zone = document.querySelector('.kz-upload-zone[data-field="' + field + '"]');

        if (!zone) return;

        var hasFiles = store.files.length > 0;

        zone.classList.toggle('has-files', hasFiles);

        zone.classList.toggle('is-full', store.files.length >= store.max);

        var emptyEl = zone.querySelector('[data-upload-empty]');

        if (emptyEl) emptyEl.classList.toggle('d-none', hasFiles);

    }



    function renderPreview(field) {

        var store = stores[field];

        if (!store) return;

        var preview = document.getElementById(store.previewId);

        var countEls = document.querySelectorAll('[data-upload-count="' + field + '"]');

        if (!preview) return;



        revokePreview(field);

        preview.innerHTML = '';



        store.files.forEach(function (file, index) {

            if (store.imageOnly) {

                var url = URL.createObjectURL(file);

                previewUrls[field].push(url);

                var item = document.createElement('div');

                item.className = 'kz-upload-thumb';

                item.innerHTML =

                    '<img src="' + url + '" alt="' + escapeHtml(file.name) + '">' +

                    '<span class="kz-upload-thumb-name" title="' + escapeHtml(file.name) + '">' + escapeHtml(file.name) + '</span>' +

                    '<button type="button" class="kz-upload-remove" data-field="' + field + '" data-index="' + index + '" aria-label="ลบรูป">' +

                    '<i class="fas fa-times"></i></button>';

                preview.appendChild(item);

            } else {

                var ext = (file.name.split('.').pop() || '').toLowerCase();

                var icon = 'fa-file-alt';

                var tone = '';

                if (ext === 'pdf') { icon = 'fa-file-pdf'; tone = 'pdf'; }

                else if (ext === 'doc' || ext === 'docx') { icon = 'fa-file-word'; tone = 'doc'; }

                else if (ext === 'xls' || ext === 'xlsx') { icon = 'fa-file-excel'; tone = 'xls'; }

                var doc = document.createElement('div');

                doc.className = 'kz-upload-doc-item' + (tone ? ' kz-upload-doc-item--' + tone : '');

                doc.innerHTML =

                    '<span class="kz-upload-doc-icon"><i class="fas ' + icon + '"></i></span>' +

                    '<span class="kz-upload-doc-meta">' +

                    '<span class="kz-upload-doc-name" title="' + escapeHtml(file.name) + '">' + escapeHtml(file.name) + '</span>' +

                    '<span class="kz-upload-doc-size">' + formatBytes(file.size) + '</span>' +

                    '</span>' +

                    '<button type="button" class="kz-upload-remove" data-field="' + field + '" data-index="' + index + '" aria-label="ลบไฟล์">' +

                    '<i class="fas fa-times"></i></button>';

                preview.appendChild(doc);

            }

        });



        countEls.forEach(function (countEl) {

            countEl.textContent = String(store.files.length);

        });

        updateZoneState(field);

    }



    function escapeHtml(str) {

        return String(str || '')

            .replace(/&/g, '&amp;')

            .replace(/</g, '&lt;')

            .replace(/>/g, '&gt;')

            .replace(/"/g, '&quot;');

    }



    function warnSkipped(count, message) {

        if (!count || !global.KzDialog) return;

        global.KzDialog.warn('ข้ามไฟล์บางรายการ', message || ('ข้าม ' + count + ' ไฟล์ — ประเภทหรือจำนวนเกินกำหนด'));

    }



    function addFiles(field, fileList) {

        var store = stores[field];

        if (!store || !fileList || !fileList.length) return 0;



        var skipped = 0;

        var seen = {};

        store.files.forEach(function (f) { seen[fileKey(f)] = true; });



        Array.from(fileList).forEach(function (file) {

            if (store.imageOnly && !isImageFile(file)) {

                skipped++;

                return;

            }

            if (!store.imageOnly && !isDocFile(file)) {

                skipped++;

                return;

            }

            var maxBytes = store.imageOnly ? MAX_IMAGE_BYTES : MAX_DOC_BYTES;

            if (file.size > maxBytes) {

                skipped++;

                return;

            }

            var key = fileKey(file);

            if (seen[key]) {
                skipped++;
                return;
            }

            if (store.files.length >= store.max) {

                skipped++;

                return;

            }

            store.files.push(file);

            seen[key] = true;

        });



        syncInput(field);

        renderPreview(field);

        return skipped;

    }



    function removeFile(field, index) {

        var store = stores[field];

        if (!store || index < 0 || index >= store.files.length) return;

        store.files.splice(index, 1);

        syncInput(field);

        renderPreview(field);

    }



    function initZone(zone) {

        var field = zone.getAttribute('data-field');

        var input = document.getElementById(field);

        if (!input || stores[field]) return;

        var maxTotal = parseInt(zone.getAttribute('data-max') || '10', 10);
        var existing = parseInt(zone.getAttribute('data-existing') || '0', 10);

        stores[field] = {

            field: field,

            files: [],

            max: Math.max(0, maxTotal - existing),

            maxTotal: maxTotal,

            existing: existing,

            imageOnly: zone.getAttribute('data-image-only') === '1',

            previewId: zone.getAttribute('data-preview') || (field + 'Preview')

        };

        previewUrls[field] = [];



        var addBtn = zone.querySelector('[data-upload-add]');

        if (addBtn) {

            addBtn.addEventListener('click', function (e) {

                e.stopPropagation();

                input.click();

            });

        }



        input.addEventListener('change', function () {

            var skipped = addFiles(field, this.files);

            this.value = '';

            if (skipped > 0) {

                warnSkipped(skipped, 'ข้ามไฟล์ — ประเภทไม่รองรับ ขนาดเกิน (รูป 10 MB / เอกสาร 15 MB) หรือจำนวนเกินกำหนด');

            }

        });



        ['dragenter', 'dragover'].forEach(function (evt) {

            zone.addEventListener(evt, function (e) {

                e.preventDefault();

                zone.classList.add('is-dragover');

            });

        });

        ['dragleave', 'drop'].forEach(function (evt) {

            zone.addEventListener(evt, function (e) {

                e.preventDefault();

                zone.classList.remove('is-dragover');

            });

        });

        zone.addEventListener('drop', function (e) {

            var skipped = addFiles(field, e.dataTransfer.files);

            if (skipped > 0) {

                warnSkipped(skipped, 'ข้ามไฟล์ — ประเภทไม่รองรับ ขนาดเกิน (รูป 10 MB / เอกสาร 15 MB) หรือจำนวนเกินกำหนด');

            }

        });



        var dropArea = zone.querySelector('.kz-upload-drop') || zone;

        dropArea.addEventListener('click', function (e) {

            if (e.target.closest('.kz-upload-remove') || e.target.closest('[data-upload-add]')) return;

            if (e.target === input) return;

            input.click();

        });



        updateZoneState(field);

    }



    function initAll() {

        document.querySelectorAll('.kz-upload-zone').forEach(initZone);

        document.addEventListener('click', function (e) {

            var btn = e.target.closest('.kz-upload-remove');

            if (!btn) return;

            e.preventDefault();

            e.stopPropagation();

            removeFile(btn.getAttribute('data-field'), parseInt(btn.getAttribute('data-index'), 10));

        });

    }



    global.KzFileUpload = {

        initAll: initAll,

        syncAll: syncAll,

        hasPending: hasPending,

        setExisting: setExisting,

        applySaved: applySaved,

        getCount: getCount,

        addFiles: addFiles,

        removeFile: removeFile

    };



    if (document.readyState === 'loading') {

        document.addEventListener('DOMContentLoaded', initAll);

    } else {

        initAll();

    }

})(window);

