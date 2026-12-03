/**
 * Lean365 Kaizen Admin Dashboard
 */
(function () {
    'use strict';

    var csrfToken = document.querySelector('meta[name="csrf-token"]')?.content || '';
    var dataEl = document.getElementById('kzAdminData');
    if (!dataEl) return;

    var statsUrl = dataEl.dataset.statsUrl;
    var analyticsUrl = dataEl.dataset.analyticsUrl;
    var listUrl = dataEl.dataset.listUrl;
    var staticUrl = dataEl.dataset.staticUrl;
    var reviewTemplate = dataEl.dataset.reviewTemplate;
    var editTemplate = dataEl.dataset.editTemplate || '';
    var deleteTemplate = dataEl.dataset.deleteTemplate;
    var workflowTemplate = dataEl.dataset.workflowTemplate;
    var assignTemplate = dataEl.dataset.assignTemplate;
    var supervisorsUrl = dataEl.dataset.supervisorsUrl || dataEl.dataset.usersUrl;
    var usersUrl = dataEl.dataset.usersUrl || supervisorsUrl;
    var supervisorOptions = [];
    var supervisorPicker = null;

    var currentPage = 1;
    var submissionsMap = {};

    var SCORE_CRITERIA = [
        { key: 'lean', label: 'Lean Principles', max: 20 },
        { key: 'efficiency', label: 'Efficiency', max: 20 },
        { key: 'creativity', label: 'Creativity', max: 20 },
        { key: 'impact', label: 'Impact', max: 25 },
        { key: 'feasibility', label: 'Feasibility', max: 15 }
    ];

    var WASTE_LABELS = {
        waiting: 'Waiting', motion: 'Motion', defect: 'Defect',
        overprocessing: 'Overprocessing', inventory: 'Inventory',
        transportation: 'Transportation', overproduction: 'Overproduction',
        unused_talent: 'Unused Talent', other: 'Other'
    };

    function formatWasteTypes(raw) {
        if (!raw) return '';
        return String(raw).split(',').map(function (v) {
            v = v.trim();
            return WASTE_LABELS[v] || v;
        }).filter(Boolean).join(', ');
    }

    function adminItemUrl(template, id) {
        return template.replace('/admin/0/', '/admin/' + id + '/');
    }

    function canAdminEditContent(status) {
        return status === 'approved' || status === 'implemented' || status === 'rejected';
    }

    function fetchJson(url, options) {
        return fetch(url, options).then(function (r) {
            if (!r.ok) throw new Error('HTTP ' + r.status);
            return r.json();
        });
    }

    function showError(msg) {
        if (window.KzDialog) {
            window.KzDialog.error('เกิดข้อผิดพลาด', msg || 'ไม่สามารถโหลดข้อมูลได้');
        }
    }

    function escHtml(v) {
        return String(v == null ? '' : v)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    }

    function escAttr(v) {
        return escHtml(v).replace(/"/g, '&quot;').replace(/'/g, '&#39;');
    }

    function fmtNum(n) {
        return Number(n || 0).toLocaleString('th-TH');
    }

    function statusBadge(status, compact) {
        var labels = {
            pending: 'ส่งกลับ',
            pending_supervisor: 'รอหัวหน้า',
            pending_admin: 'รอ Admin',
            approved: 'อนุมัติ',
            rejected: 'ปฏิเสธ',
            implemented: 'นำไปใช้',
            cancelled: 'ถอนแล้ว'
        };
        var cls = 'kz-badge kz-badge-' + escAttr(status || 'pending');
        if (compact) cls += ' kz-badge-sm';
        return '<span class="' + cls + '">' + escHtml(labels[status] || status) + '</span>';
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

    function engageInline(item) {
        var likes = item.like_count || 0;
        var dislikes = item.dislike_count || 0;
        var comments = item.comment_count || 0;
        return '<div class="kz-queue-engage">' +
            '<span title="ชอบ"><i class="fas fa-thumbs-up"></i>' + likes + '</span>' +
            '<span title="ไม่ชอบ"><i class="fas fa-thumbs-down"></i>' + dislikes + '</span>' +
            '<span title="ความคิดเห็น"><i class="far fa-comment"></i>' + comments + '</span>' +
            '</div>';
    }

    function renderSubmissionRow(item) {
        var status = item.status || 'pending';
        var location = item.location
            ? '<span class="kz-queue-loc"><i class="fas fa-map-marker-alt"></i> ' + escHtml(item.location) + '</span>'
            : '';

        return '<article class="kz-queue-item kz-queue-item--' + escHtml(status) + '" data-id="' + item.id + '" role="listitem">' +
            previewThumb(item.photos) +
            '<div class="kz-queue-item-body">' +
                '<div class="kz-queue-item-top">' +
                    '<code class="kz-queue-code">' + escHtml(item.code) + '</code>' +
                    statusBadge(status, true) +
                    '<time class="kz-queue-time"><i class="far fa-clock"></i> ' + escHtml(item.created_at) + '</time>' +
                '</div>' +
                '<h3 class="kz-queue-title">' + escHtml(item.title) + '</h3>' +
                '<div class="kz-queue-meta">' +
                    authorInline(item) +
                    location +
                    categoryInline(item) +
                '</div>' +
            '</div>' +
            '<div class="kz-queue-stats">' +
                '<div class="kz-queue-score' + (item.points ? '' : ' is-empty') + '">' +
                    '<span class="kz-queue-score-val">' + (item.points || '—') + '</span>' +
                    '<span class="kz-queue-score-label">คะแนน</span>' +
                '</div>' +
                engageInline(item) +
            '</div>' +
            '<div class="kz-queue-actions">' +
                '<button type="button" class="kz-queue-btn kz-queue-btn--primary" onclick="openKaizenReview(' + item.id + ')">' +
                    '<i class="fas fa-gavel"></i><span>ตรวจ</span>' +
                '</button>' +
                (canAdminEditContent(status) && editTemplate
                    ? '<a class="kz-queue-btn kz-queue-btn--edit" href="' + escAttr(adminItemUrl(editTemplate, item.id)) + '" onclick="event.stopPropagation()">' +
                        '<i class="fas fa-pen"></i><span>แก้ไข</span></a>'
                    : '') +
                '<button type="button" class="kz-queue-btn kz-queue-btn--ghost" onclick="event.stopPropagation(); openKaizenDelete(' + item.id + ')" aria-label="ลบ">' +
                    '<i class="fas fa-trash-alt"></i>' +
                '</button>' +
            '</div>' +
        '</article>';
    }

    function buildScoreTable() {
        var html = '<table class="kz-score-table"><thead><tr><th>เกณฑ์</th><th>เต็ม</th><th>คะแนน</th></tr></thead><tbody>';
        SCORE_CRITERIA.forEach(function (c) {
            html += '<tr><td>' + c.label + '</td><td>' + c.max + '</td>' +
                '<td><input type="number" class="score-input" data-key="' + c.key + '" data-max="' + c.max + '" min="0" max="' + c.max + '" value="0"></td></tr>';
        });
        html += '</tbody></table>';
        html += '<div class="kz-score-total"><span>คะแนนรวม</span><span class="num" id="scoreTotalDisplay">0 / 100</span></div>';
        return html;
    }

    function updateScoreTotal() {
        var total = 0;
        document.querySelectorAll('.score-input').forEach(function (inp) {
            var max = parseInt(inp.getAttribute('data-max'), 10) || 0;
            var val = parseInt(inp.value, 10) || 0;
            if (val > max) { val = max; inp.value = val; }
            if (val < 0) { val = 0; inp.value = 0; }
            total += val;
        });
        var el = document.getElementById('scoreTotalDisplay');
        if (el) el.textContent = total + ' / 100';
        var pts = document.getElementById('reviewPoints');
        if (pts) pts.value = total;
    }

    function collectScoreBreakdown() {
        var scores = {};
        document.querySelectorAll('.score-input').forEach(function (inp) {
            var key = inp.getAttribute('data-key');
            if (!key) return;
            scores[key] = parseInt(inp.value, 10) || 0;
        });
        return scores;
    }

    function applyScoreBreakdown(scores, fallbackTotal) {
        if (scores && typeof scores === 'object') {
            var applied = false;
            SCORE_CRITERIA.forEach(function (c) {
                if (scores[c.key] == null) return;
                var inp = document.querySelector('.score-input[data-key="' + c.key + '"]');
                if (!inp) return;
                var val = parseInt(scores[c.key], 10) || 0;
                if (val > c.max) val = c.max;
                if (val < 0) val = 0;
                inp.value = val;
                applied = true;
            });
            if (applied) {
                updateScoreTotal();
                return;
            }
        }
        distributeScore(fallbackTotal || 0);
    }

    function distributeScore(total) {
        total = Math.min(100, Math.max(0, parseInt(total, 10) || 0));
        var portions = SCORE_CRITERIA.map(function (c) {
            return { key: c.key, max: c.max, exact: total * (c.max / 100) };
        });
        var assigned = portions.map(function (p) {
            return {
                key: p.key,
                max: p.max,
                val: Math.floor(p.exact),
                rem: p.exact - Math.floor(p.exact)
            };
        });
        var sum = assigned.reduce(function (a, x) { return a + x.val; }, 0);
        var leftover = total - sum;
        assigned.sort(function (a, b) { return b.rem - a.rem; });
        for (var i = 0; i < leftover; i++) {
            var slot = assigned[i % assigned.length];
            if (slot.val < slot.max) slot.val += 1;
        }
        assigned.forEach(function (slot) {
            var inp = document.querySelector('.score-input[data-key="' + slot.key + '"]');
            if (inp) inp.value = slot.val;
        });
        updateScoreTotal();
    }

    function setElText(id, text) {
        var el = document.getElementById(id);
        if (el) el.textContent = text;
    }

    function updatePendingUi(pending) {
        pending = pending || 0;
        setElText('pillPending', fmtNum(pending));
        setElText('chipPending', fmtNum(pending));
        setElText('bannerPendingCount', fmtNum(pending));
        var banner = document.getElementById('adminPendingBanner');
        if (banner) banner.hidden = pending <= 0;
    }

    function scrollToQueue(filterPending) {
        if (filterPending) {
            setAdminStatus('pending_admin');
        }
        var sec = document.getElementById('submissionsSection');
        if (sec) sec.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }

    var adminFilterMeta = { departments: [], categories: [] };
    var adminFilterState = {
        status: '',
        q: '',
        department: '',
        category_id: '',
        scored: '',
        sort: 'newest'
    };

    var STATUS_LABELS = {
        pending: 'ส่งกลับแก้ไข',
        pending_supervisor: 'รอหัวหน้า',
        pending_admin: 'รอ Admin',
        approved: 'อนุมัติ',
        rejected: 'ปฏิเสธ',
        implemented: 'ใช้แล้ว'
    };

    var SCORED_LABELS = { has_points: 'มีคะแนนแล้ว', no_points: 'ยังไม่มีคะแนน' };

    var SORT_LABELS = {
        newest: 'ใหม่สุด',
        oldest: 'เก่าสุด',
        points_desc: 'คะแนนสูง',
        points_asc: 'คะแนนต่ำ',
        title: 'ชื่อ A–Z'
    };

    function buildAdminFilterOptions(data) {
        adminFilterMeta.departments = data.departments || [];
        adminFilterMeta.categories = data.categories || [];

        var deptSel = document.getElementById('filterDept');
        if (deptSel) {
            var curDept = deptSel.value;
            deptSel.innerHTML = '<option value="">ทุกแผนก</option>' +
                adminFilterMeta.departments.map(function (d) {
                    return '<option value="' + escHtml(d.name) + '">' + escHtml(d.name) + ' (' + d.count + ')</option>';
                }).join('');
            deptSel.value = curDept;
        }

        var catSel = document.getElementById('filterCategory');
        if (catSel) {
            var curCat = catSel.value;
            catSel.innerHTML = '<option value="">ทุกหมวด</option>' +
                adminFilterMeta.categories.map(function (c) {
                    return '<option value="' + c.id + '">' + escHtml(c.name) + ' (' + c.count + ')</option>';
                }).join('');
            catSel.value = curCat;
        }

        updateStatusChipCounts(data);
    }

    function updateStatusChipCounts(data) {
        var counts = {
            '': data.total,
            pending_admin: data.pending_admin,
            pending_supervisor: data.pending_supervisor,
            pending: data.pending_return,
            approved: data.approved,
            rejected: data.rejected,
            implemented: data.implemented
        };
        document.querySelectorAll('#adminStatusChips .kz-sf-chip').forEach(function (btn) {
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

    function syncStatusChips() {
        document.querySelectorAll('#adminStatusChips .kz-sf-chip').forEach(function (btn) {
            var st = btn.getAttribute('data-status') || '';
            btn.classList.toggle('active', st === adminFilterState.status);
        });
        var hidden = document.getElementById('filterStatus');
        if (hidden) hidden.value = adminFilterState.status;
    }

    function setAdminStatus(status) {
        adminFilterState.status = status || '';
        syncStatusChips();
        renderActiveAdminFilters();
        loadSubmissions(1);
    }

    function countExtraFilters() {
        var n = 0;
        if (adminFilterState.department) n++;
        if (adminFilterState.category_id) n++;
        if (adminFilterState.scored) n++;
        if (adminFilterState.sort && adminFilterState.sort !== 'newest') n++;
        return n;
    }

    function renderActiveAdminFilters() {
        var wrap = document.getElementById('adminActiveFilters');
        var badge = document.getElementById('adminFilterBadge');
        if (!wrap) return;

        var pills = [];
        if (adminFilterState.q) {
            pills.push({ key: 'q', label: 'ค้นหา: ' + adminFilterState.q });
        }
        if (adminFilterState.department) {
            pills.push({ key: 'department', label: 'แผนก: ' + adminFilterState.department });
        }
        if (adminFilterState.category_id) {
            var catName = adminFilterState.category_id;
            adminFilterMeta.categories.forEach(function (c) {
                if (String(c.id) === String(adminFilterState.category_id)) catName = c.name;
            });
            pills.push({ key: 'category_id', label: 'หมวด: ' + catName });
        }
        if (adminFilterState.scored) {
            pills.push({ key: 'scored', label: SCORED_LABELS[adminFilterState.scored] || adminFilterState.scored });
        }
        if (adminFilterState.sort && adminFilterState.sort !== 'newest') {
            pills.push({ key: 'sort', label: 'เรียง: ' + (SORT_LABELS[adminFilterState.sort] || adminFilterState.sort) });
        }

        var extra = countExtraFilters();
        if (badge) {
            badge.textContent = String(extra);
            badge.hidden = extra <= 0;
        }

        if (!pills.length && !adminFilterState.status) {
            wrap.hidden = true;
            wrap.innerHTML = '';
            return;
        }

        var html = '';
        if (adminFilterState.status) {
            html += '<span class="kz-sf-active-pill">' + escHtml(STATUS_LABELS[adminFilterState.status] || adminFilterState.status) +
                '<button type="button" data-clear="status" aria-label="ลบตัวกรอง"><i class="fas fa-times"></i></button></span>';
        }
        pills.forEach(function (p) {
            html += '<span class="kz-sf-active-pill">' + escHtml(p.label) +
                '<button type="button" data-clear="' + p.key + '" aria-label="ลบตัวกรอง"><i class="fas fa-times"></i></button></span>';
        });
        html += '<button type="button" class="kz-sf-clear-all" id="adminFilterClearAll">ล้างทั้งหมด</button>';
        wrap.innerHTML = html;
        wrap.hidden = false;

        var clearAll = document.getElementById('adminFilterClearAll');
        if (clearAll) clearAll.addEventListener('click', clearAllAdminFilters);
        wrap.querySelectorAll('[data-clear]').forEach(function (btn) {
            btn.addEventListener('click', function () {
                clearAdminFilter(btn.getAttribute('data-clear'));
            });
        });
    }

    function clearAdminFilter(key) {
        if (key === 'status') adminFilterState.status = '';
        else if (key === 'q') {
            adminFilterState.q = '';
            var inp = document.getElementById('filterSearch');
            if (inp) inp.value = '';
            toggleSearchClear();
        } else if (key === 'department') {
            adminFilterState.department = '';
            var d = document.getElementById('filterDept');
            if (d) d.value = '';
        } else if (key === 'category_id') {
            adminFilterState.category_id = '';
            var c = document.getElementById('filterCategory');
            if (c) c.value = '';
        } else if (key === 'scored') {
            adminFilterState.scored = '';
            var s = document.getElementById('filterScored');
            if (s) s.value = '';
        } else if (key === 'sort') {
            adminFilterState.sort = 'newest';
            var sortEl = document.getElementById('filterSort');
            if (sortEl) sortEl.value = 'newest';
        }
        syncStatusChips();
        renderActiveAdminFilters();
        loadSubmissions(1);
    }

    function clearAllAdminFilters() {
        adminFilterState.status = '';
        adminFilterState.q = '';
        adminFilterState.department = '';
        adminFilterState.category_id = '';
        adminFilterState.scored = '';
        adminFilterState.sort = 'newest';
        var search = document.getElementById('filterSearch');
        if (search) search.value = '';
        var dept = document.getElementById('filterDept');
        if (dept) dept.value = '';
        var cat = document.getElementById('filterCategory');
        if (cat) cat.value = '';
        var scored = document.getElementById('filterScored');
        if (scored) scored.value = '';
        var sortEl = document.getElementById('filterSort');
        if (sortEl) sortEl.value = 'newest';
        syncStatusChips();
        toggleSearchClear();
        renderActiveAdminFilters();
        loadSubmissions(1);
    }

    function toggleSearchClear() {
        var inp = document.getElementById('filterSearch');
        var btn = document.getElementById('filterSearchClear');
        if (inp && btn) btn.hidden = !inp.value;
    }

    function buildSubmissionsUrl(page) {
        var url = listUrl + '?page=' + page;
        if (adminFilterState.status) url += '&status=' + encodeURIComponent(adminFilterState.status);
        if (adminFilterState.q) url += '&q=' + encodeURIComponent(adminFilterState.q);
        if (adminFilterState.department) url += '&department=' + encodeURIComponent(adminFilterState.department);
        if (adminFilterState.category_id) url += '&category_id=' + encodeURIComponent(adminFilterState.category_id);
        if (adminFilterState.scored) url += '&scored=' + encodeURIComponent(adminFilterState.scored);
        if (adminFilterState.sort && adminFilterState.sort !== 'newest') {
            url += '&sort=' + encodeURIComponent(adminFilterState.sort);
        }
        return url;
    }

    function initAdminSmartFilter() {
        var statusChips = document.getElementById('adminStatusChips');
        if (statusChips) {
            statusChips.addEventListener('click', function (e) {
                var chip = e.target.closest('.kz-sf-chip');
                if (!chip) return;
                setAdminStatus(chip.getAttribute('data-status') || '');
            });
        }

        var toggle = document.getElementById('adminFilterToggle');
        var drawer = document.getElementById('adminFilterDrawer');
        if (toggle && drawer) {
            toggle.addEventListener('click', function () {
                var open = drawer.hidden;
                drawer.hidden = !open;
                toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
                toggle.classList.toggle('active', open);
            });
        }

        ['filterDept', 'filterCategory', 'filterScored', 'filterSort'].forEach(function (id) {
            var el = document.getElementById(id);
            if (!el) return;
            el.addEventListener('change', function () {
                if (id === 'filterDept') adminFilterState.department = el.value;
                else if (id === 'filterCategory') adminFilterState.category_id = el.value;
                else if (id === 'filterScored') adminFilterState.scored = el.value;
                else if (id === 'filterSort') adminFilterState.sort = el.value || 'newest';
                renderActiveAdminFilters();
                loadSubmissions(1);
            });
        });

        var clearSearch = document.getElementById('filterSearchClear');
        if (clearSearch) {
            clearSearch.addEventListener('click', function () {
                adminFilterState.q = '';
                var searchInput = document.getElementById('filterSearch');
                if (searchInput) searchInput.value = '';
                toggleSearchClear();
                renderActiveAdminFilters();
                loadSubmissions(1);
            });
        }
    }

    async function loadStats() {
        if (window.KaizenAnalytics && analyticsUrl) {
            return KaizenAnalytics.init({
                analyticsUrl: analyticsUrl,
                mode: 'admin',
                onSummaryUpdate: function (data) {
                    updatePendingUi(data.pending_admin || 0);
                    buildAdminFilterOptions(data);
                }
            });
        }
        if (!window.KaizenDashboard) return;
        return KaizenDashboard.loadStats({
            statsUrl: statsUrl,
            pendingKpiField: 'pending_admin',
            chipPendingField: 'pending_admin',
            onLoaded: function (data) {
                updatePendingUi(data.pending_admin || 0);
                buildAdminFilterOptions(data);
            }
        });
    }

    function updateListCount(total) {
        var el = document.getElementById('adminListCount');
        if (!el) return;
        var hasFilter = adminFilterState.status || adminFilterState.q || adminFilterState.department ||
            adminFilterState.category_id || adminFilterState.scored;
        if (hasFilter) {
            el.textContent = 'พบ ' + fmtNum(total) + ' รายการจากตัวกรอง';
        } else {
            el.textContent = total ? (fmtNum(total) + ' รายการทั้งหมด') : 'ไม่พบรายการ';
        }
    }

    var listAbortController = null;
    var listRequestSeq = 0;
    var savingReview = false;

    async function loadSubmissions(page) {
        page = page || 1;
        currentPage = page;
        var reqId = ++listRequestSeq;
        if (listAbortController) listAbortController.abort();
        listAbortController = new AbortController();
        var url = buildSubmissionsUrl(page);

        var loadingEl = document.getElementById('subTableBody');
        if (loadingEl) {
            loadingEl.innerHTML =
                '<div class="kz-queue-loading"><i class="fas fa-spinner fa-spin"></i><span>กำลังโหลด...</span></div>';
        }

        try {
            var res = await fetch(url, { signal: listAbortController.signal });
            if (reqId !== listRequestSeq) return;
            if (!res.ok) throw new Error('load failed (' + res.status + ')');
            var data = await res.json();
            if (reqId !== listRequestSeq) return;
            if (!data.success) {
                showError(data.message || 'โหลดรายการไม่สำเร็จ');
                return;
            }

            var listEl = document.getElementById('subTableBody');
            if (!listEl) return;
            listEl.innerHTML = '';
            submissionsMap = {};

            if (!data.items.length) {
                listEl.innerHTML = '<div class="kz-queue-empty"><i class="fas fa-inbox"></i><span>ไม่พบรายการ</span></div>';
            } else {
                data.items.forEach(function (item) {
                    submissionsMap[item.id] = item;
                    listEl.insertAdjacentHTML('beforeend', renderSubmissionRow(item));
                });
            }
            updateListCount(data.total);
            renderActiveAdminFilters();
            renderPagination(data.page, data.pages);
        } catch (err) {
            if (err.name === 'AbortError') return;
            if (reqId !== listRequestSeq) return;
            var failEl = document.getElementById('subTableBody');
            if (failEl) {
                failEl.innerHTML =
                    '<div class="kz-queue-empty"><i class="fas fa-triangle-exclamation"></i>' +
                    '<span>โหลดรายการไม่สำเร็จ</span></div>';
            }
            showError('โหลดรายการไม่สำเร็จ');
        }
    }

    function renderPagination(page, pages) {
        var el = document.getElementById('pagination');
        if (!el) return;
        el.innerHTML = '';
        if (pages <= 1) return;

        function addBtn(label, p, active, disabled) {
            var btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'page-btn' + (active ? ' active' : '') + (disabled ? ' disabled' : '');
            btn.textContent = label;
            if (!disabled) {
                btn.onclick = function () { loadSubmissions(p); };
            } else {
                btn.disabled = true;
            }
            el.appendChild(btn);
        }

        var windowSize = 2;
        var start = Math.max(1, page - windowSize);
        var end = Math.min(pages, page + windowSize);

        if (start > 1) {
            addBtn('1', 1, page === 1, false);
            if (start > 2) addBtn('…', page, false, true);
        }
        for (var i = start; i <= end; i++) {
            addBtn(String(i), i, i === page, false);
        }
        if (end < pages) {
            if (end < pages - 1) addBtn('…', page, false, true);
            addBtn(String(pages), pages, page === pages, false);
        }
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
                return '<a href="' + src + '" target="_blank" rel="noopener" class="kz-review-photo" title="เปิดดู ' + cap + '">' +
                    '<img src="' + src + '" alt="' + cap + '" loading="lazy">' +
                    '<span class="kz-review-photo-cap">' + cap + '</span>' +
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

    function fileIcon(name) {
        var ext = String(name || '').split('.').pop().toLowerCase();
        if (ext === 'pdf') return 'fa-file-pdf';
        if (ext === 'doc' || ext === 'docx') return 'fa-file-word';
        if (ext === 'xls' || ext === 'xlsx') return 'fa-file-excel';
        if (ext === 'ppt' || ext === 'pptx') return 'fa-file-powerpoint';
        if (['jpg', 'jpeg', 'png', 'gif', 'webp', 'bmp'].indexOf(ext) >= 0) return 'fa-file-image';
        return 'fa-file-alt';
    }

    function reviewFilesHtml(item) {
        var files = item.attachments || [];
        if (!files.length) return '';
        var rows = files.map(function (f) {
            var name = f.name || 'ไฟล์แนบ';
            var src = staticUrl + (f.path || '');
            return '<a class="kz-review-file" href="' + escAttr(src) + '" target="_blank" rel="noopener" download>' +
                '<span class="kz-review-file-icon"><i class="fas ' + fileIcon(name) + '"></i></span>' +
                '<span class="kz-review-file-name">' + escHtml(name) + '</span>' +
                '<span class="kz-review-file-open"><i class="fas fa-arrow-up-right-from-square"></i></span></a>';
        }).join('');
        return '<div class="kz-review-files">' +
            '<span class="kz-review-files-label"><i class="fas fa-paperclip"></i> ไฟล์แนบ ' + files.length + '</span>' +
            '<div class="kz-review-files-list">' + rows + '</div></div>';
    }

    function buildReviewDetailHtml(item) {
        return '<div class="kz-review-detail">' +
            '<div class="kz-review-meta-chips kz-review-meta-chips--modal">' +
            '<span><i class="fas fa-map-marker-alt"></i> ' + escHtml(item.location || '—') + '</span>' +
            '<span><i class="fas fa-building"></i> ' + escHtml(item.user_department || '—') + '</span>' +
            (item.category ? '<span><i class="fas fa-tag"></i> ' + escHtml(item.category) + '</span>' : '') +
            (item.waste_type ? '<span><i class="fas fa-recycle"></i> ' + escHtml(formatWasteTypes(item.waste_type)) + '</span>' : '') +
            '</div>' +
            '<div class="kz-review-detail-block"><strong>ปัญหา</strong><p>' + escHtml(item.problem_statement || '—') + '</p></div>' +
            (item.root_cause ? '<div class="kz-review-detail-block"><strong>สาเหตุ</strong><p>' + escHtml(item.root_cause) + '</p></div>' : '') +
            (item.improvement_desc ? '<div class="kz-review-detail-block"><strong>แนวทางแก้ไข</strong><p>' + escHtml(item.improvement_desc) + '</p></div>' : '') +
            (item.expected_result ? '<div class="kz-review-detail-block"><strong>ผลที่คาดหวัง</strong><p>' + escHtml(item.expected_result) + '</p></div>' : '') +
            '</div>';
    }

    window.openKaizenReview = function (id) {
        var item = submissionsMap[id];
        if (!item) return;

        document.getElementById('reviewId').value = id;
        var subEl = document.getElementById('reviewModalSub');
        if (subEl) {
            subEl.textContent = (item.code || '—') + ' · ' + (item.title || '—');
        }
        var photosEl = document.getElementById('reviewPhotos');
        var photosHtml = reviewPhotosHtml(item);
        var filesHtml = reviewFilesHtml(item);
        if (photosEl) {
            photosEl.innerHTML = photosHtml + filesHtml;
            photosEl.hidden = !photosHtml && !filesHtml;
        }
        document.getElementById('reviewDetail').innerHTML = buildReviewDetailHtml(item);

        var wfEl = document.getElementById('reviewWorkflow');
        if (wfEl && window.KaizenWorkflow && workflowTemplate) {
            KaizenWorkflow.mountWorkflow(wfEl, id, workflowTemplate);
        }

        var hintEl = document.getElementById('reviewSupervisorHint');
        if (supervisorPicker) {
            var ids = item.assigned_supervisor_ids ||
                (item.assigned_supervisor_id ? [item.assigned_supervisor_id] : []);
            if (ids.length) supervisorPicker.setValues(ids);
            else supervisorPicker.clear();
        }
        if (hintEl) {
            var names = (item.assigned_supervisors || []).map(function (u) { return u.name; }).join(', ');
            if (!names && item.supervisor_name) names = item.supervisor_name;
            hintEl.innerHTML = names
                ? '<i class="fas fa-user-check"></i> หัวหน้าที่มอบหมาย: <strong>' + escHtml(names) + '</strong>' +
                    (item.supervisor_comment ? ' · <em>"' + escHtml(item.supervisor_comment) + '"</em>' : '')
                : '<i class="fas fa-info-circle"></i> ยังไม่มอบหมายหัวหน้า — ผู้ส่งไม่ได้เลือก / ส่งตรง Admin';
        }

        var actionByStatus = {
            pending_admin: 'approve',
            pending: 'return',
            approved: 'approve',
            rejected: 'reject',
            implemented: 'implement',
            pending_supervisor: 'return'
        };
        var action = actionByStatus[item.status] || 'approve';
        var radio = document.querySelector('input[name="reviewAction"][value="' + action + '"]');
        if (radio) radio.checked = true;
        document.getElementById('reviewStatus').value = item.status === 'pending_admin' ? 'approved' : (item.status || 'pending_admin');
        document.getElementById('reviewComment').value = item.admin_comment || '';
        document.getElementById('reviewPoints').value = item.points || 0;
        applyScoreBreakdown(item.score_breakdown, item.points || 0);

        var btnEditFromReview = document.getElementById('btnEditFromReview');
        if (btnEditFromReview) {
            if (canAdminEditContent(item.status) && editTemplate) {
                btnEditFromReview.hidden = false;
                btnEditFromReview.href = adminItemUrl(editTemplate, id);
            } else {
                btnEditFromReview.hidden = true;
                btnEditFromReview.removeAttribute('href');
            }
        }

        bootstrap.Modal.getOrCreateInstance(document.getElementById('reviewModal')).show();
    };

    var deleteModalEl = document.getElementById('deleteModal');
    var deleteConfirmInput = document.getElementById('deleteConfirmInput');
    var btnConfirmDelete = document.getElementById('btnConfirmDelete');
    var deleteTargetCode = document.getElementById('deleteTargetCode');
    var pendingDeleteCode = '';

    function updateDeleteConfirmState() {
        if (!btnConfirmDelete || !deleteConfirmInput) return;
        var match = deleteConfirmInput.value.trim() === pendingDeleteCode;
        btnConfirmDelete.disabled = !match;
        var hint = document.getElementById('deleteConfirmHint');
        if (hint) {
            hint.textContent = match
                ? 'รหัสถูกต้อง — กดลบถาวรเพื่อดำเนินการ'
                : 'รหัสต้องตรงกันทุกตัวอักษร';
            hint.classList.toggle('is-valid', match);
            hint.classList.toggle('is-invalid', deleteConfirmInput.value.length > 0 && !match);
        }
    }

    window.openKaizenDelete = function (id) {
        var item = submissionsMap[id];
        if (!item) return;

        pendingDeleteCode = item.code || '';
        document.getElementById('deleteId').value = id;
        document.getElementById('deleteTargetTitle').textContent = item.title || '—';
        if (deleteTargetCode) deleteTargetCode.textContent = pendingDeleteCode;
        if (deleteConfirmInput) {
            deleteConfirmInput.value = '';
            deleteConfirmInput.classList.remove('is-valid', 'is-invalid');
        }
        updateDeleteConfirmState();

        var reviewModal = bootstrap.Modal.getInstance(document.getElementById('reviewModal'));
        if (reviewModal) reviewModal.hide();

        bootstrap.Modal.getOrCreateInstance(deleteModalEl).show();
        setTimeout(function () {
            if (deleteConfirmInput) deleteConfirmInput.focus();
        }, 280);
    };

    if (deleteConfirmInput) {
        deleteConfirmInput.addEventListener('input', updateDeleteConfirmState);
        deleteConfirmInput.addEventListener('keydown', function (e) {
            if (e.key === 'Enter' && !btnConfirmDelete.disabled) {
                e.preventDefault();
                btnConfirmDelete.click();
            }
        });
    }

    if (deleteModalEl) {
        deleteModalEl.addEventListener('hidden.bs.modal', function () {
            pendingDeleteCode = '';
            if (deleteConfirmInput) deleteConfirmInput.value = '';
            updateDeleteConfirmState();
        });
    }

    if (btnConfirmDelete) {
        btnConfirmDelete.addEventListener('click', async function () {
            var id = document.getElementById('deleteId').value;
            var code = deleteConfirmInput ? deleteConfirmInput.value.trim() : '';
            if (!id || code !== pendingDeleteCode) return;

            btnConfirmDelete.disabled = true;
            var originalHtml = btnConfirmDelete.innerHTML;
            btnConfirmDelete.innerHTML = '<i class="fas fa-spinner fa-spin"></i> กำลังลบ...';

            try {
                var res = await fetch(adminItemUrl(deleteTemplate, id), {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
                    body: JSON.stringify({ confirm_code: code })
                });
                var data = await res.json();
                if (data.success) {
                    bootstrap.Modal.getInstance(deleteModalEl).hide();
                    loadStats();
                    loadSubmissions(currentPage);
                    if (window.KzDialog) {
                        window.KzDialog.toast('ลบเรียบร้อย');
                    }
                } else {
                    showError(data.message || 'ไม่สามารถลบรายการได้');
                    updateDeleteConfirmState();
                }
            } catch (err) {
                showError('ไม่สามารถลบรายการได้ กรุณาลองใหม่');
                updateDeleteConfirmState();
            } finally {
                btnConfirmDelete.innerHTML = originalHtml;
            }
        });
    }

    var btnDeleteFromReview = document.getElementById('btnDeleteFromReview');
    if (btnDeleteFromReview) {
        btnDeleteFromReview.addEventListener('click', function () {
            var id = document.getElementById('reviewId').value;
            if (id) openKaizenDelete(parseInt(id, 10));
        });
    }

    var scoreTableWrap = document.getElementById('scoreTableWrap');
    if (scoreTableWrap) scoreTableWrap.innerHTML = buildScoreTable();
    document.querySelectorAll('.score-input').forEach(function (inp) {
        inp.addEventListener('input', updateScoreTotal);
    });

    document.querySelectorAll('input[name="reviewAction"]').forEach(function (radio) {
        radio.addEventListener('change', function () {
            var statusEl = document.getElementById('reviewStatus');
            if (!statusEl) return;
            if (this.value === 'approve') statusEl.value = 'approved';
            else if (this.value === 'reject') statusEl.value = 'rejected';
            else if (this.value === 'return') statusEl.value = 'pending';
            else if (this.value === 'implement') statusEl.value = 'implemented';
        });
    });

    var btnSaveReview = document.getElementById('btnSaveReview');
    if (btnSaveReview) {
        btnSaveReview.addEventListener('click', async function () {
            if (savingReview) return;
            var btn = this;
            savingReview = true;
            btn.disabled = true;
            var id = document.getElementById('reviewId').value;
            var status = document.getElementById('reviewStatus').value;
            var points = parseInt(document.getElementById('reviewPoints').value || 0, 10);
            var comment = document.getElementById('reviewComment').value;
            var scores = collectScoreBreakdown();
            try {
                var res = await fetch(adminItemUrl(reviewTemplate, id), {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
                    body: JSON.stringify({
                        status: status, points: points, admin_comment: comment, scores: scores
                    })
                });
                if (!res.ok) throw new Error('save failed (' + res.status + ')');
                var data = await res.json();
                if (data.success) {
                    var reviewModalEl = document.getElementById('reviewModal');
                    var reviewModal = reviewModalEl ? bootstrap.Modal.getInstance(reviewModalEl) : null;
                    if (reviewModal) reviewModal.hide();
                    loadStats();
                    loadSubmissions(currentPage);
                    if (window.KzDialog) window.KzDialog.toast('บันทึกเรียบร้อย');
                } else {
                    showError(data.message || 'ไม่สามารถบันทึกได้');
                }
            } catch (err) {
                showError('ไม่สามารถบันทึกการตรวจสอบได้');
            } finally {
                savingReview = false;
                btn.disabled = false;
            }
        });
    }

    var btnRefresh = document.getElementById('btnRefresh');
    if (btnRefresh) {
        btnRefresh.addEventListener('click', function () {
            loadStats();
            loadSubmissions(1);
        });
    }

    var kpiPending = document.getElementById('kpiPending');
    if (kpiPending) {
        kpiPending.addEventListener('click', function () { scrollToQueue(true); });
    }
    var btnGoPending = document.getElementById('btnGoPending');
    if (btnGoPending) {
        btnGoPending.addEventListener('click', function () { scrollToQueue(true); });
    }

    var searchTimer;
    var adminSearchEl = document.getElementById('filterSearch');
    if (adminSearchEl) {
        adminSearchEl.addEventListener('input', function () {
            adminFilterState.q = this.value;
            toggleSearchClear();
            clearTimeout(searchTimer);
            searchTimer = setTimeout(function () {
                renderActiveAdminFilters();
                loadSubmissions(1);
            }, 400);
        });
    }

    initAdminSmartFilter();

    var subList = document.getElementById('subTableBody');
    if (subList) {
        subList.addEventListener('click', function (e) {
            if (e.target.closest('button, a')) return;
            var item = e.target.closest('.kz-queue-item');
            if (item && item.dataset.id) {
                openKaizenReview(parseInt(item.dataset.id, 10));
            }
        });
    }

    async function loadSupervisors() {
        if (!usersUrl) return;
        try {
            var data = await fetchJson(usersUrl);
            if (data.success) {
                supervisorOptions = data.data || [];
                if (supervisorPicker) supervisorPicker.setUsers(supervisorOptions);
            }
        } catch (e) { /* ignore */ }
    }

    function initSupervisorPicker() {
        if (!window.KaizenUserPicker) return;
        supervisorPicker = KaizenUserPicker.create({
            rootId: 'reviewSupervisorPicker',
            hiddenId: 'reviewAssignSupervisorId',
            triggerId: 'reviewSupervisorTrigger',
            panelId: 'reviewSupervisorPanel',
            searchId: 'reviewSupervisorSearch',
            listId: 'reviewSupervisorList',
            emptyId: 'reviewSupervisorEmpty',
            chipsId: 'reviewSupervisorChips',
            staticUrl: staticUrl,
            multi: true
        });
        if (supervisorPicker && supervisorOptions.length) {
            supervisorPicker.setUsers(supervisorOptions);
        }
    }

    var btnAssign = document.getElementById('btnAssignSupervisor');
    if (btnAssign) {
        btnAssign.addEventListener('click', async function () {
            var id = document.getElementById('reviewId').value;
            var supIds = supervisorPicker ? supervisorPicker.getValues() : [];
            if (!id || !assignTemplate) return;
            if (!supIds.length) {
                showError('กรุณาเลือกหัวหน้างานอย่างน้อย 1 คน');
                if (supervisorPicker) supervisorPicker.open();
                return;
            }
            btnAssign.disabled = true;
            try {
                var res = await fetch(adminItemUrl(assignTemplate, id), {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
                    body: JSON.stringify({ supervisor_ids: supIds })
                });
                var data = await res.json();
                if (data.success) {
                    loadStats();
                    loadSubmissions(currentPage);
                    var wfEl = document.getElementById('reviewWorkflow');
                    if (wfEl && window.KaizenWorkflow) {
                        KaizenWorkflow.mountWorkflow(wfEl, parseInt(id, 10), workflowTemplate);
                    }
                    var hintEl = document.getElementById('reviewSupervisorHint');
                    if (hintEl) {
                        hintEl.innerHTML = '<i class="fas fa-check-circle"></i> มอบหมายเรียบร้อยแล้ว';
                    }
                } else {
                    showError(data.message || 'มอบหมายไม่สำเร็จ');
                }
            } catch (err) {
                showError('มอบหมายไม่สำเร็จ');
            } finally {
                btnAssign.disabled = false;
            }
        });
    }

    var btnClearSup = document.getElementById('btnClearSupervisor');
    if (btnClearSup) {
        btnClearSup.addEventListener('click', function () {
            if (supervisorPicker) supervisorPicker.clear();
        });
    }

    initSupervisorPicker();
    loadSupervisors();

    window.addEventListener('kz-analytics-filter', function (e) {
        var detail = e.detail || {};
        adminFilterState.department = detail.department || '';
        adminFilterState.status = detail.status || '';
        adminFilterState.category_id = detail.category_id ? String(detail.category_id) : '';
        adminFilterState.q = detail.user_q || '';
        var searchEl = document.getElementById('filterSearch');
        if (searchEl) searchEl.value = adminFilterState.q;
        toggleSearchClear();
        var deptSel = document.getElementById('filterDept');
        var catSel = document.getElementById('filterCategory');
        var statusSel = document.getElementById('filterStatus');
        if (deptSel) deptSel.value = adminFilterState.department;
        if (catSel) catSel.value = adminFilterState.category_id;
        if (statusSel) statusSel.value = adminFilterState.status;
        document.querySelectorAll('#adminStatusChips .kz-sf-chip').forEach(function (btn) {
            btn.classList.toggle('active', (btn.getAttribute('data-status') || '') === adminFilterState.status);
        });
        renderActiveAdminFilters();
        loadSubmissions(1);
    });

    loadStats();
    loadSubmissions(1);
})();
