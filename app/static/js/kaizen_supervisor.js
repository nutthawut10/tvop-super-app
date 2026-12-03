/**
 * Lean365 Kaizen Supervisor Dashboard
 */
(function () {
    'use strict';

    var cfg = document.getElementById('kzSupervisorData');
    if (!cfg) return;

    var statsUrl = cfg.dataset.statsUrl;
    var listUrl = cfg.dataset.listUrl;
    var reviewTemplate = cfg.dataset.reviewTemplate;
    var workflowTemplate = cfg.dataset.workflowTemplate;
    var staticUrl = cfg.dataset.staticUrl || '/static/';
    var csrfToken = document.querySelector('meta[name="csrf-token"]') &&
        document.querySelector('meta[name="csrf-token"]').content;

    var submissionsMap = {};
    var currentPage = 1;
    var filterStatus = 'pending_supervisor';
    var filterQ = '';
    var saving = false;
    var listAbortController = null;
    var listRequestSeq = 0;

    var WASTE_LABELS = {
        waiting: 'Waiting', motion: 'Motion', defect: 'Defect',
        overprocessing: 'Overprocessing', inventory: 'Inventory',
        transportation: 'Transportation', overproduction: 'Overproduction',
        unused_talent: 'Unused Talent', other: 'Other'
    };

    function escHtml(s) {
        return String(s == null ? '' : s)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    }

    function escAttr(v) {
        return escHtml(v).replace(/"/g, '&quot;').replace(/'/g, '&#39;');
    }

    function fmtNum(n) {
        return Number(n || 0).toLocaleString('th-TH');
    }

    function itemUrl(tpl, id) {
        return tpl.replace('/0/', '/' + id + '/').replace('submission_id=0', 'submission_id=' + id);
    }

    function formatWasteTypes(raw) {
        if (!raw) return '';
        return String(raw).split(',').map(function (v) {
            v = v.trim();
            return WASTE_LABELS[v] || v;
        }).filter(Boolean).join(', ');
    }

    function statusBadge(status) {
        var labels = {
            pending_supervisor: 'รอตรวจ',
            pending_admin: 'ส่งต่อ Admin',
            pending: 'ส่งกลับแก้ไข',
            approved: 'อนุมัติ',
            rejected: 'ปฏิเสธ',
            implemented: 'นำไปใช้'
        };
        return '<span class="kz-badge kz-badge-sm kz-badge-' + escAttr(status || 'pending') + '">' +
            escHtml(labels[status] || status) + '</span>';
    }

    function previewThumb(photos) {
        if (!photos || !photos.length) {
            return '<div class="kz-queue-thumb kz-queue-thumb--empty" aria-hidden="true"><i class="fas fa-image"></i></div>';
        }
        var before = null;
        var after = null;
        photos.forEach(function (p) {
            if (p.type === 'before' && !before) before = p;
            if (p.type === 'after') after = p;
        });
        if (!before) before = photos[0];
        var html = '<div class="kz-queue-thumb">';
        html += '<img src="' + escAttr(staticUrl + before.path) + '" alt="Before" class="kz-queue-thumb-img">';
        if (after && after.path !== before.path) {
            html += '<img src="' + escAttr(staticUrl + after.path) + '" alt="After" class="kz-queue-thumb-img is-after">';
        }
        html += '</div>';
        return html;
    }

    function authorInline(item) {
        var name = escHtml(item.user_name || '—');
        var dept = escHtml(item.user_department || '');
        var initial = escHtml((item.user_name || '?').charAt(0).toUpperCase());
        var avatar = item.user_profile_picture
            ? '<img src="' + escAttr(staticUrl + item.user_profile_picture) + '" alt="" class="kz-queue-avatar" onerror="this.style.display=\'none\';this.nextElementSibling.style.display=\'flex\'">' +
              '<span class="kz-queue-avatar fallback" style="display:none">' + initial + '</span>'
            : '<span class="kz-queue-avatar fallback">' + initial + '</span>';
        return '<span class="kz-queue-author">' + avatar +
            '<span>' + name + (dept ? ' · ' + dept : '') + '</span></span>';
    }

    function categoryInline(item) {
        var cat = item.category || 'ไม่ระบุ';
        var parts = cat.split(' / ');
        var main = escHtml(parts[0] || cat);
        var raw = String(item.category_color || '#10b981');
        var color = /^#[0-9a-f]{3,8}$/i.test(raw) ? raw : '#10b981';
        return '<span class="kz-queue-cat" style="--cat-color:' + color + '"><i class="fas fa-circle"></i>' + main + '</span>';
    }

    function filesChip(item) {
        var photos = (item.photos || []).length;
        var docs = (item.attachments || []).length;
        var empty = !photos && !docs;
        return '<div class="kz-queue-files' + (empty ? ' is-empty' : '') + '">' +
            '<span class="kz-queue-files-val"><i class="fas fa-paperclip"></i> ' + (photos + docs || '—') + '</span>' +
            '<span class="kz-queue-files-label">' +
                (photos ? photos + ' รูป' : '') +
                (photos && docs ? ' · ' : '') +
                (docs ? docs + ' ไฟล์' : '') +
                (empty ? 'ไม่มีไฟล์' : '') +
            '</span></div>';
    }

    function renderRow(item) {
        submissionsMap[item.id] = item;
        var status = item.status || 'pending_supervisor';
        var location = item.location
            ? '<span class="kz-queue-loc"><i class="fas fa-map-marker-alt"></i> ' + escHtml(item.location) + '</span>'
            : '';
        var canReview = status === 'pending_supervisor';

        return '<article class="kz-queue-item kz-queue-item--supervisor kz-queue-item--' + escHtml(status) +
            '" data-id="' + item.id + '" role="listitem">' +
            previewThumb(item.photos) +
            '<div class="kz-queue-item-body">' +
                '<div class="kz-queue-item-top">' +
                    '<code class="kz-queue-code">' + escHtml(item.code) + '</code>' +
                    statusBadge(status) +
                    '<time class="kz-queue-time"><i class="far fa-clock"></i> ' + escHtml(item.created_at) + '</time>' +
                '</div>' +
                '<h3 class="kz-queue-title">' + escHtml(item.title) + '</h3>' +
                '<div class="kz-queue-meta">' +
                    authorInline(item) +
                    location +
                    categoryInline(item) +
                '</div>' +
            '</div>' +
            filesChip(item) +
            '<div class="kz-queue-actions">' +
                '<button type="button" class="kz-queue-btn kz-queue-btn--primary" onclick="openSupervisorReview(' + item.id + ')">' +
                    '<i class="fas fa-' + (canReview ? 'user-check' : 'eye') + '"></i>' +
                    '<span>' + (canReview ? 'ตรวจ' : 'ดู') + '</span></button>' +
            '</div></article>';
    }

    function fileIcon(name) {
        var ext = String(name || '').split('.').pop().toLowerCase();
        if (ext === 'pdf') return 'fa-file-pdf';
        if (ext === 'doc' || ext === 'docx') return 'fa-file-word';
        if (ext === 'xls' || ext === 'xlsx') return 'fa-file-excel';
        if (ext === 'ppt' || ext === 'pptx') return 'fa-file-powerpoint';
        if (['jpg', 'jpeg', 'png', 'gif', 'webp', 'bmp'].indexOf(ext) >= 0) return 'fa-file-image';
        return 'fa-file-alt';
    }

    function reviewPhotosHtml(item) {
        var photos = item.photos || [];
        var before = photos.filter(function (p) { return p.type === 'before'; });
        var after = photos.filter(function (p) { return p.type === 'after'; });
        if (!before.length && !after.length) return '';

        function photoGrid(list, label, cls) {
            if (!list.length) {
                return '<div class="kz-review-ba-col ' + cls + ' empty">' +
                    '<span class="kz-review-ba-label">' + label + '</span>' +
                    '<p class="kz-review-ba-empty">ไม่มีรูป</p></div>';
            }
            var imgs = list.map(function (p, i) {
                var src = staticUrl + p.path;
                var cap = label + ' ' + (i + 1);
                return '<a href="' + escAttr(src) + '" target="_blank" rel="noopener" class="kz-review-photo" title="เปิดดู ' + cap + '">' +
                    '<img src="' + escAttr(src) + '" alt="' + escAttr(cap) + '" loading="lazy">' +
                    '<span class="kz-review-photo-cap">' + escHtml(cap) + '</span>' +
                    '<span class="kz-review-photo-zoom"><i class="fas fa-search-plus"></i></span></a>';
            }).join('');
            return '<div class="kz-review-ba-col ' + cls + '">' +
                '<span class="kz-review-ba-label">' + label + '</span>' +
                '<div class="kz-review-ba-grid">' + imgs + '</div></div>';
        }

        return '<div class="kz-review-photos">' +
            '<div class="kz-review-ba-compare">' +
            photoGrid(before, 'Before', 'before') +
            photoGrid(after, 'After', 'after') +
            '</div></div>';
    }

    function reviewFilesHtml(item) {
        var files = item.attachments || [];
        if (!files.length) return '';
        var rows = files.map(function (f) {
            var name = f.name || 'ไฟล์แนบ';
            var src = staticUrl + (f.path || '');
            return '<a class="kz-review-file" href="' + escAttr(src) + '" target="_blank" rel="noopener">' +
                '<span class="kz-review-file-icon"><i class="fas ' + fileIcon(name) + '"></i></span>' +
                '<span class="kz-review-file-name">' + escHtml(name) + '</span>' +
                '<span class="kz-review-file-open"><i class="fas fa-arrow-up-right-from-square"></i></span></a>';
        }).join('');
        return '<div class="kz-review-files">' +
            '<span class="kz-review-files-label"><i class="fas fa-paperclip"></i> ไฟล์แนบ ' + files.length + '</span>' +
            '<div class="kz-review-files-list">' + rows + '</div></div>';
    }

    function buildDetail(item) {
        return '<div class="kz-review-detail">' +
            '<div class="kz-review-meta-chips kz-review-meta-chips--modal">' +
            '<span><i class="fas fa-map-marker-alt"></i> ' + escHtml(item.location || '—') + '</span>' +
            '<span><i class="fas fa-building"></i> ' + escHtml(item.user_department || '—') + '</span>' +
            (item.submitter_position ? '<span><i class="fas fa-id-badge"></i> ' + escHtml(item.submitter_position) + '</span>' : '') +
            (item.category ? '<span><i class="fas fa-tag"></i> ' + escHtml(item.category) + '</span>' : '') +
            (item.waste_type ? '<span><i class="fas fa-recycle"></i> ' + escHtml(formatWasteTypes(item.waste_type)) + '</span>' : '') +
            '</div>' +
            '<div class="kz-review-detail-block"><strong>ปัญหา</strong><p>' + escHtml(item.problem_statement || '—') + '</p></div>' +
            (item.root_cause ? '<div class="kz-review-detail-block"><strong>สาเหตุ</strong><p>' + escHtml(item.root_cause) + '</p></div>' : '') +
            (item.improvement_desc ? '<div class="kz-review-detail-block"><strong>แนวทางแก้ไข</strong><p>' + escHtml(item.improvement_desc) + '</p></div>' : '') +
            (item.expected_result ? '<div class="kz-review-detail-block"><strong>ผลที่คาดหวัง</strong><p>' + escHtml(item.expected_result) + '</p></div>' : '') +
            '</div>';
    }

    function setText(id, value) {
        var el = document.getElementById(id);
        if (el) el.textContent = value;
    }

    function updatePendingUi(pending) {
        pending = pending || 0;
        setText('supStatPending', fmtNum(pending));
        setText('supBannerPendingCount', fmtNum(pending));
        var banner = document.getElementById('supPendingBanner');
        if (banner) banner.hidden = pending <= 0;
    }

    function updateChipCounts(data) {
        var counts = {
            pending_supervisor: data.pending,
            pending_admin: data.approved_forward,
            pending: data.returned,
            rejected: data.rejected
        };
        document.querySelectorAll('#supStatusChips .kz-sf-chip').forEach(function (btn) {
            var st = btn.getAttribute('data-status') || '';
            var n = counts[st];
            if (n == null) return;
            var em = btn.querySelector('em');
            if (!em) {
                em = document.createElement('em');
                btn.appendChild(document.createTextNode(' '));
                btn.appendChild(em);
            }
            em.textContent = fmtNum(n);
        });
    }

    async function loadStats() {
        try {
            var res = await fetch(statsUrl);
            if (!res.ok) return;
            var data = await res.json();
            if (!data.success) return;
            updatePendingUi(data.pending || 0);
            setText('supStatForward', fmtNum(data.approved_forward || 0));
            setText('supStatReturn', fmtNum(data.returned || 0));
            setText('supStatReject', fmtNum(data.rejected || 0));
            updateChipCounts(data);
        } catch (e) { /* ignore */ }
    }

    function renderPagination(page, pages) {
        var el = document.getElementById('supPagination');
        if (!el) return;
        el.innerHTML = '';
        if (!pages || pages <= 1) return;

        function addBtn(label, p, active, disabled) {
            var btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'page-btn' + (active ? ' active' : '') + (disabled ? ' disabled' : '');
            btn.textContent = label;
            if (!disabled) btn.onclick = function () { loadList(p); };
            else btn.disabled = true;
            el.appendChild(btn);
        }

        var windowSize = 2;
        var start = Math.max(1, page - windowSize);
        var end = Math.min(pages, page + windowSize);
        if (start > 1) {
            addBtn('1', 1, page === 1, false);
            if (start > 2) addBtn('…', page, false, true);
        }
        for (var i = start; i <= end; i++) addBtn(String(i), i, i === page, false);
        if (end < pages) {
            if (end < pages - 1) addBtn('…', page, false, true);
            addBtn(String(pages), pages, page === pages, false);
        }
    }

    function toggleSearchClear() {
        var inp = document.getElementById('supFilterSearch');
        var btn = document.getElementById('supFilterSearchClear');
        if (inp && btn) btn.hidden = !inp.value;
    }

    async function loadList(page) {
        currentPage = page || 1;
        var reqId = ++listRequestSeq;
        if (listAbortController) listAbortController.abort();
        listAbortController = new AbortController();

        var url = listUrl + '?page=' + currentPage + '&status=' + encodeURIComponent(filterStatus);
        if (filterQ) url += '&q=' + encodeURIComponent(filterQ);
        var listEl = document.getElementById('supQueueList');
        if (!listEl) return;
        listEl.innerHTML = '<div class="kz-queue-loading"><i class="fas fa-spinner fa-spin"></i><span>กำลังโหลด...</span></div>';
        try {
            var res = await fetch(url, { signal: listAbortController.signal });
            if (reqId !== listRequestSeq) return;
            if (!res.ok) throw new Error('โหลดไม่สำเร็จ (' + res.status + ')');
            var data = await res.json();
            if (reqId !== listRequestSeq) return;
            if (!data.success) throw new Error(data.message);
            submissionsMap = {};
            if (!data.items.length) {
                listEl.innerHTML = '<div class="kz-queue-empty"><i class="fas fa-inbox"></i><span>ไม่พบรายการ</span></div>';
            } else {
                listEl.innerHTML = data.items.map(renderRow).join('');
            }
            var countEl = document.getElementById('supervisorListCount');
            if (countEl) {
                countEl.textContent = filterStatus === 'all' && !filterQ
                    ? (fmtNum(data.total) + ' รายการทั้งหมด')
                    : ('พบ ' + fmtNum(data.total || 0) + ' รายการ');
            }
            renderPagination(data.page || 1, data.pages || 1);
        } catch (err) {
            if (err.name === 'AbortError') return;
            if (reqId !== listRequestSeq) return;
            listEl.innerHTML = '<div class="kz-queue-empty"><i class="fas fa-triangle-exclamation"></i>' +
                '<span>' + escHtml(err.message || 'โหลดไม่สำเร็จ') + '</span></div>';
        }
    }

    function setDecisionMode(canDecide, item) {
        var grid = document.getElementById('supActionGrid');
        var comment = document.getElementById('supReviewComment');
        var saveBtn = document.getElementById('supBtnSaveReview');
        var note = document.getElementById('supDecisionNote');
        if (grid) grid.hidden = !canDecide;
        if (comment) {
            comment.disabled = !canDecide;
            comment.placeholder = canDecide
                ? 'ความคิดเห็นถึงผู้ส่ง (จำเป็นเมื่อปฏิเสธ / ส่งกลับ)'
                : 'ดูได้อย่างเดียว — งานนี้ตรวจแล้ว';
        }
        if (saveBtn) saveBtn.hidden = !canDecide;

        if (note) {
            if (canDecide) {
                note.hidden = true;
                note.textContent = '';
            } else {
                var who = item.supervisor_reviewer_name || item.supervisor_name || 'หัวหน้างาน';
                var when = item.supervisor_reviewed_at ? ' · ' + item.supervisor_reviewed_at : '';
                var commentText = item.supervisor_comment ? ' — "' + item.supervisor_comment + '"' : '';
                note.textContent = 'ตรวจแล้วโดย ' + who + when + commentText;
                note.hidden = false;
            }
        }
    }

    window.openSupervisorReview = function (id) {
        var item = submissionsMap[id];
        if (!item) return;
        document.getElementById('supReviewId').value = id;
        document.getElementById('supReviewSub').textContent = (item.code || '—') + ' · ' + (item.title || '—');

        var photosEl = document.getElementById('supReviewPhotos');
        var mediaHtml = reviewPhotosHtml(item) + reviewFilesHtml(item);
        if (photosEl) {
            photosEl.innerHTML = mediaHtml ||
                '<div class="kz-review-media-empty"><i class="far fa-images"></i><span>ไม่มีรูปหรือไฟล์แนบ</span></div>';
        }
        document.getElementById('supReviewDetail').innerHTML = buildDetail(item);
        document.getElementById('supReviewComment').value = item.supervisor_comment || '';

        var canDecide = item.status === 'pending_supervisor';
        setDecisionMode(canDecide, item);
        var approveRadio = document.querySelector('input[name="supReviewAction"][value="approve"]');
        if (approveRadio && canDecide) approveRadio.checked = true;
        else {
            document.querySelectorAll('input[name="supReviewAction"]').forEach(function (r) {
                r.checked = false;
            });
        }

        var wfEl = document.getElementById('supReviewWorkflow');
        if (wfEl && window.KaizenWorkflow && workflowTemplate) {
            KaizenWorkflow.mountWorkflow(wfEl, id, workflowTemplate);
        }
        bootstrap.Modal.getOrCreateInstance(document.getElementById('supervisorReviewModal')).show();
    };

    var ACTION_CONFIRM = {
        reject: {
            title: 'ปฏิเสธงานนี้?',
            text: 'งานจะถูกปฏิเสธและปิดทันที ผู้ส่งจะได้รับการแจ้งเตือน',
            confirmButtonText: 'ปฏิเสธ'
        },
        'return': {
            title: 'ส่งกลับแก้ไข?',
            text: 'งานจะถูกส่งกลับให้ผู้ส่งแก้ไขและส่งเข้ามาใหม่',
            confirmButtonText: 'ส่งกลับแก้ไข'
        }
    };

    function selectedAction() {
        var checked = document.querySelector('input[name="supReviewAction"]:checked');
        return checked ? checked.value : '';
    }

    function setSaveDisabled(disabled) {
        var btn = document.getElementById('supBtnSaveReview');
        if (btn) btn.disabled = disabled;
        document.querySelectorAll('input[name="supReviewAction"]').forEach(function (r) {
            r.disabled = disabled;
        });
    }

    async function submitReview() {
        if (saving) return;
        var idEl = document.getElementById('supReviewId');
        var commentEl = document.getElementById('supReviewComment');
        if (!idEl || !commentEl) return;
        var id = idEl.value;
        var action = selectedAction();
        var comment = commentEl.value.trim();
        if (!action) {
            if (window.KzDialog) window.KzDialog.warn('เลือกการตัดสิน', 'กรุณาเลือก อนุมัติ ส่งกลับ หรือปฏิเสธ');
            return;
        }
        if ((action === 'reject' || action === 'return') && !comment) {
            if (window.KzDialog) window.KzDialog.warn('กรุณาระบุความคิดเห็น', 'ความคิดเห็นจำเป็นเมื่อปฏิเสธหรือส่งกลับแก้ไข');
            return;
        }

        var confirmCfg = ACTION_CONFIRM[action];
        if (confirmCfg && window.KzDialog && window.KzDialog.confirm) {
            var result = await window.KzDialog.confirm(confirmCfg);
            if (!result || !result.isConfirmed) return;
        }

        saving = true;
        setSaveDisabled(true);
        var saveBtn = document.getElementById('supBtnSaveReview');
        var originalHtml = saveBtn ? saveBtn.innerHTML : '';
        if (saveBtn) saveBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> กำลังบันทึก...';
        try {
            var res = await fetch(itemUrl(reviewTemplate, id), {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
                body: JSON.stringify({ action: action, comment: comment })
            });
            if (!res.ok) throw new Error('save failed');
            var data = await res.json();
            if (data.success) {
                var modalEl = document.getElementById('supervisorReviewModal');
                var modal = modalEl ? bootstrap.Modal.getInstance(modalEl) : null;
                if (modal) modal.hide();
                loadStats();
                loadList(currentPage);
                if (window.KzDialog) window.KzDialog.toast('บันทึกเรียบร้อย');
            } else if (window.KzDialog) {
                window.KzDialog.error('บันทึกไม่สำเร็จ', data.message || '');
            }
        } catch (e) {
            if (window.KzDialog) window.KzDialog.error('เกิดข้อผิดพลาด', 'ไม่สามารถบันทึกได้ กรุณาลองใหม่');
        } finally {
            saving = false;
            setSaveDisabled(false);
            if (saveBtn) saveBtn.innerHTML = originalHtml;
        }
    }

    var saveBtn = document.getElementById('supBtnSaveReview');
    if (saveBtn) saveBtn.addEventListener('click', submitReview);

    document.querySelectorAll('#supStatusChips .kz-sf-chip').forEach(function (btn) {
        btn.addEventListener('click', function () {
            filterStatus = this.getAttribute('data-status') || 'pending_supervisor';
            document.querySelectorAll('#supStatusChips .kz-sf-chip').forEach(function (b) {
                b.classList.toggle('active', b === btn);
            });
            loadList(1);
        });
    });

    var searchTimer;
    var supSearchEl = document.getElementById('supFilterSearch');
    if (supSearchEl) {
        supSearchEl.addEventListener('input', function () {
            filterQ = this.value;
            toggleSearchClear();
            clearTimeout(searchTimer);
            searchTimer = setTimeout(function () { loadList(1); }, 400);
        });
    }
    var clearSearch = document.getElementById('supFilterSearchClear');
    if (clearSearch) {
        clearSearch.addEventListener('click', function () {
            filterQ = '';
            if (supSearchEl) supSearchEl.value = '';
            toggleSearchClear();
            loadList(1);
        });
    }

    var supRefreshEl = document.getElementById('supBtnRefresh');
    if (supRefreshEl) {
        supRefreshEl.addEventListener('click', function () {
            loadStats();
            loadList(currentPage);
        });
    }

    var goPending = document.getElementById('supBtnGoPending');
    if (goPending) {
        goPending.addEventListener('click', function () {
            filterStatus = 'pending_supervisor';
            document.querySelectorAll('#supStatusChips .kz-sf-chip').forEach(function (b) {
                b.classList.toggle('active', (b.getAttribute('data-status') || '') === 'pending_supervisor');
            });
            loadList(1);
            var sec = document.getElementById('supervisorQueue');
            if (sec) sec.scrollIntoView({ behavior: 'smooth', block: 'start' });
        });
    }

    var queue = document.getElementById('supQueueList');
    if (queue) {
        queue.addEventListener('click', function (e) {
            if (e.target.closest('button, a')) return;
            var row = e.target.closest('.kz-queue-item');
            if (row && row.dataset.id) openSupervisorReview(parseInt(row.dataset.id, 10));
        });
    }

    var params = new URLSearchParams(window.location.search);
    var reviewId = params.get('review');
    var notifyModal = document.getElementById('supervisorNotifyModal');
    var notifyOpenBtn = document.getElementById('supNotifyOpenBtn');

    function tryOpenReview(id) {
        id = parseInt(id, 10);
        if (!id) return;
        filterStatus = 'all';
        filterQ = '';
        if (supSearchEl) supSearchEl.value = '';
        toggleSearchClear();
        document.querySelectorAll('#supStatusChips .kz-sf-chip').forEach(function (b) {
            b.classList.toggle('active', (b.getAttribute('data-status') || '') === 'all');
        });
        loadList(1).then(function () {
            if (submissionsMap[id]) {
                openSupervisorReview(id);
            } else if (window.KzDialog) {
                window.KzDialog.warn(
                    'ไม่พบงานนี้ในคิวของคุณ',
                    'งานอาจถูกตรวจแล้ว ถูกมอบหมายให้คนอื่น หรือคุณไม่มีสิทธิ์ตรวจงานนี้'
                );
            }
        });
    }

    if (reviewId && notifyModal) {
        document.getElementById('supNotifyMessage').textContent =
            'งาน Kaizen รอการตรวจสอบจากคุณ — กดเปิดเพื่อดูรายละเอียดและตัดสิน';
        if (notifyOpenBtn) {
            notifyOpenBtn.addEventListener('click', function () {
                bootstrap.Modal.getInstance(notifyModal).hide();
                tryOpenReview(reviewId);
            });
        }
        bootstrap.Modal.getOrCreateInstance(notifyModal).show();
        history.replaceState({}, '', window.location.pathname);
    }

    loadStats();
    loadList(1);
})();
