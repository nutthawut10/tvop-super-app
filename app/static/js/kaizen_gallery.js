/**
 * Kaizen community gallery — search, filter, sort, pagination, view modes
 */
(function () {
    'use strict';

    var grid = document.getElementById('kzWorkGrid');
    if (!grid) return;

    var emptyEl = document.getElementById('kzGalleryEmpty');
    if (!emptyEl) {
        emptyEl = document.createElement('div');
        emptyEl.id = 'kzGalleryEmpty';
        emptyEl.className = 'kz-gallery-empty kz-hidden';
        emptyEl.innerHTML =
            '<i class="fas fa-search" aria-hidden="true"></i>' +
            '<h3>ไม่พบผลงาน</h3>' +
            '<p>ลองเปลี่ยนตัวกรองหรือคำค้นหา</p>' +
            '<button type="button" class="kz-btn kz-btn-outline kz-btn-sm" id="kzEmptyReset">ล้างตัวกรอง</button>';
        grid.parentNode.insertBefore(emptyEl, grid.nextSibling);
    }

    var searchInput = document.getElementById('kzGallerySearch');
    var searchClear = document.getElementById('kzSearchClear');
    var resultEl = document.getElementById('kzGalleryResult');
    var groupChips = document.getElementById('kzGroupChips');
    var statusChips = document.getElementById('kzStatusChips');
    var quickNav = document.getElementById('kzQuickNav');
    var filterDept = document.getElementById('kzFilterDept');
    var sortBy = document.getElementById('kzSortBy');
    var perPageSel = document.getElementById('kzPerPage');
    var paginationEl = document.getElementById('kzGalleryPagination');
    var activeFiltersEl = document.getElementById('kzActiveFilters');
    var activeTagsEl = document.getElementById('kzActiveTags');
    var clearAllBtn = document.getElementById('kzClearAllFilters');
    var viewBtns = document.querySelectorAll('.kz-view-btn');

    var cards = Array.from(grid.querySelectorAll('.kz-work-card'));
    var galleryTotal = parseInt(grid.getAttribute('data-gallery-total') || String(cards.length), 10);
    var galleryLoaded = parseInt(grid.getAttribute('data-gallery-loaded') || String(cards.length), 10);
    var galleryTruncated = grid.getAttribute('data-gallery-truncated') === '1';
    var collapsedSections = {};

    var state = {
        group: 'latest',
        status: 'all',
        query: '',
        category: '',
        department: '',
        sort: 'newest',
        view: 'grid',
        perPage: 24,
        page: 1
    };

    var STATUS_LABELS = {
        all: 'ทั้งหมด',
        approved: 'อนุมัติ',
        implemented: 'นำไปใช้'
    };

    function escHtml(s) {
        return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    }

    function escAttr(s) {
        return escHtml(s).replace(/"/g, '&quot;').replace(/'/g, '&#39;');
    }

    function cardMatchesFilters(card) {
        if (state.status !== 'all' && card.dataset.status !== state.status) return false;
        if (state.category && card.dataset.category !== state.category) return false;
        if (state.department && card.dataset.department !== state.department) return false;
        if (state.query && !(card.dataset.search || '').includes(state.query)) return false;
        return true;
    }

    function sortCards(list) {
        var sorted = list.slice();
        sorted.sort(function (a, b) {
            var pa = a.dataset.pinned === '1' ? 1 : 0;
            var pb = b.dataset.pinned === '1' ? 1 : 0;
            if (pa !== pb) return pb - pa;
            if (pa && pb) {
                return parseFloat(b.dataset.pinTs || 0) - parseFloat(a.dataset.pinTs || 0);
            }
            if (state.sort === 'newest') {
                return parseFloat(b.dataset.ts || 0) - parseFloat(a.dataset.ts || 0);
            }
            if (state.sort === 'oldest') {
                return parseFloat(a.dataset.ts || 0) - parseFloat(b.dataset.ts || 0);
            }
            if (state.sort === 'points') {
                return parseInt(b.dataset.points || 0, 10) - parseInt(a.dataset.points || 0, 10);
            }
            if (state.sort === 'title') {
                var ta = (a.querySelector('.kz-work-title') || {}).textContent || '';
                var tb = (b.querySelector('.kz-work-title') || {}).textContent || '';
                return ta.localeCompare(tb, 'th');
            }
            return 0;
        });
        return sorted;
    }

    function buildQuickNav() {
        if (!quickNav) return;
        var filteredCards = cards.filter(cardMatchesFilters);
        var counts = {};
        filteredCards.forEach(function (c) {
            var cat = c.dataset.category || 'ไม่ระบุ';
            counts[cat] = (counts[cat] || 0) + 1;
        });
        var items = Object.keys(counts).sort(function (a, b) {
            if (a === 'ไม่ระบุ') return 1;
            if (b === 'ไม่ระบุ') return -1;
            return a.localeCompare(b, 'th');
        });

        var html = '<button type="button" class="kz-quick-pill' + (!state.category ? ' active' : '') + '" data-cat="">ทั้งหมด <em>' + filteredCards.length + '</em></button>';
        items.forEach(function (cat) {
            var color = '';
            filteredCards.some(function (c) {
                if (c.dataset.category === cat) {
                    color = c.dataset.categoryColor || '';
                    return true;
                }
                return false;
            });
            var style = color ? ' style="--pill-color:' + color + '"' : '';
            html += '<button type="button" class="kz-quick-pill' + (state.category === cat ? ' active' : '') + '" data-cat="' + escAttr(cat) + '"' + style + '>' +
                escHtml(cat.split(' / ')[0]) + ' <em>' + counts[cat] + '</em></button>';
        });
        quickNav.innerHTML = html;
    }

    function removeHeaders() {
        grid.querySelectorAll('.kz-gallery-section-head, .kz-section-body').forEach(function (h) { h.remove(); });
    }

    function makeSectionHeader(label, count, color, sectionKey) {
        var collapsed = collapsedSections[sectionKey];
        var el = document.createElement('div');
        el.className = 'kz-gallery-section-head' + (collapsed ? ' is-collapsed' : '');
        if (color) el.style.setProperty('--section-color', color);
        el.dataset.section = sectionKey;
        el.innerHTML =
            '<button type="button" class="kz-section-toggle" aria-expanded="' + (!collapsed) + '">' +
            '<i class="fas fa-chevron-down kz-section-chevron"></i>' +
            '<h3><span class="kz-section-dot"></span>' + escHtml(label) + '</h3>' +
            '<span class="kz-section-count">' + count + ' งาน</span>' +
            '</button>';
        el.querySelector('.kz-section-toggle').addEventListener('click', function () {
            collapsedSections[sectionKey] = !collapsedSections[sectionKey];
            render();
        });
        return el;
    }

    function updateActiveFilters() {
        if (!activeFiltersEl || !activeTagsEl) return;
        var tags = [];
        if (state.query) tags.push({ key: 'query', label: 'ค้นหา: "' + state.query + '"' });
        if (state.category) tags.push({ key: 'category', label: 'หมวด: ' + state.category });
        if (state.department) tags.push({ key: 'department', label: 'แผนก: ' + state.department });
        if (state.status !== 'all') tags.push({ key: 'status', label: STATUS_LABELS[state.status] || state.status });

        if (!tags.length) {
            activeFiltersEl.classList.add('d-none');
            return;
        }
        activeFiltersEl.classList.remove('d-none');
        activeTagsEl.innerHTML = tags.map(function (t) {
            return '<button type="button" class="kz-active-tag" data-clear="' + t.key + '">' +
                escHtml(t.label) + ' <i class="fas fa-times"></i></button>';
        }).join('');
    }

    function clearFilterKey(key) {
        if (key === 'query') {
            state.query = '';
            if (searchInput) searchInput.value = '';
            if (searchClear) searchClear.classList.add('d-none');
        } else if (key === 'category') state.category = '';
        else if (key === 'department') {
            state.department = '';
            if (filterDept) filterDept.value = '';
        } else if (key === 'status') {
            state.status = 'all';
            if (statusChips) {
                statusChips.querySelectorAll('.kz-chip').forEach(function (c) {
                    c.classList.toggle('active', c.dataset.status === 'all');
                });
            }
        }
        state.page = 1;
        render();
    }

    function clearAllFilters() {
        state.query = '';
        state.category = '';
        state.department = '';
        state.status = 'all';
        state.page = 1;
        if (searchInput) searchInput.value = '';
        if (searchClear) searchClear.classList.add('d-none');
        if (filterDept) filterDept.value = '';
        if (statusChips) {
            statusChips.querySelectorAll('.kz-chip').forEach(function (c) {
                c.classList.toggle('active', c.dataset.status === 'all');
            });
        }
        render();
    }

    function renderPagination(totalVisible) {
        if (!paginationEl) return;
        paginationEl.innerHTML = '';
        if (state.group !== 'latest' || state.perPage === 'all' || totalVisible <= state.perPage) {
            return;
        }
        var pages = Math.ceil(totalVisible / state.perPage);
        if (pages <= 1) return;

        var frag = document.createDocumentFragment();
        var prev = document.createElement('button');
        prev.type = 'button';
        prev.className = 'kz-page-btn';
        prev.setAttribute('aria-label', 'หน้าก่อน');
        prev.innerHTML = '<i class="fas fa-chevron-left"></i>';
        prev.disabled = state.page <= 1;
        prev.addEventListener('click', function () {
            if (state.page > 1) { state.page--; render(); }
        });
        frag.appendChild(prev);

        var start = Math.max(1, state.page - 2);
        var end = Math.min(pages, state.page + 2);
        if (start > 1) {
            frag.appendChild(makePageBtn(1));
            if (start > 2) frag.appendChild(makeEllipsis());
        }
        for (var i = start; i <= end; i++) frag.appendChild(makePageBtn(i));
        if (end < pages) {
            if (end < pages - 1) frag.appendChild(makeEllipsis());
            frag.appendChild(makePageBtn(pages));
        }

        var next = document.createElement('button');
        next.type = 'button';
        next.className = 'kz-page-btn';
        next.setAttribute('aria-label', 'หน้าถัดไป');
        next.innerHTML = '<i class="fas fa-chevron-right"></i>';
        next.disabled = state.page >= pages;
        next.addEventListener('click', function () {
            if (state.page < pages) { state.page++; render(); }
        });
        frag.appendChild(next);

        var info = document.createElement('span');
        info.className = 'kz-page-info';
        info.textContent = 'หน้า ' + state.page + ' / ' + pages;
        frag.appendChild(info);

        paginationEl.appendChild(frag);
    }

    function makePageBtn(n) {
        var btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'kz-page-btn' + (n === state.page ? ' active' : '');
        btn.textContent = String(n);
        btn.addEventListener('click', function () {
            state.page = n;
            render();
            grid.scrollIntoView({ behavior: 'smooth', block: 'start' });
        });
        return btn;
    }

    function makeEllipsis() {
        var span = document.createElement('span');
        span.className = 'kz-page-ellipsis';
        span.textContent = '…';
        return span;
    }

    function syncViewButtons() {
        viewBtns.forEach(function (b) {
            var active = b.dataset.view === state.view;
            b.classList.toggle('active', active);
            b.setAttribute('aria-pressed', active ? 'true' : 'false');
        });
    }

    function syncChipPressed(container, attr) {
        if (!container) return;
        container.querySelectorAll('.kz-chip').forEach(function (c) {
            var val = c.dataset[attr];
            var active = (attr === 'status' && state.status === val) ||
                (attr === 'group' && state.group === val);
            c.classList.toggle('active', active);
            c.setAttribute('aria-pressed', active ? 'true' : 'false');
        });
    }

    function applyViewClass() {
        grid.classList.remove('view-grid', 'view-compact', 'view-list');
        grid.classList.add('view-' + state.view);
    }

    function render() {
        removeHeaders();
        applyViewClass();
        buildQuickNav();
        updateActiveFilters();

        var filtered = cards.filter(cardMatchesFilters);
        var sorted = sortCards(filtered);

        cards.forEach(function (c) { c.classList.add('kz-hidden'); });

        var displayList = sorted;
        var usePagination = state.group === 'latest' && state.perPage !== 'all' && sorted.length > state.perPage;
        if (usePagination) {
            var start = (state.page - 1) * state.perPage;
            displayList = sorted.slice(start, start + state.perPage);
        }

        if (state.group === 'latest') {
            displayList.forEach(function (c) {
                c.classList.remove('kz-hidden');
                grid.appendChild(c);
            });
        } else {
            var pinned = sorted.filter(function (c) { return c.dataset.pinned === '1'; });
            var rest = sorted.filter(function (c) { return c.dataset.pinned !== '1'; });
            if (pinned.length) {
                grid.appendChild(makeSectionHeader('ปักหมุด', pinned.length, '#10b981', 'pinned'));
                var pinBody = document.createElement('div');
                pinBody.className = 'kz-section-body' + (collapsedSections.pinned ? ' is-collapsed' : '');
                pinned.forEach(function (c) {
                    c.classList.remove('kz-hidden');
                    pinBody.appendChild(c);
                });
                grid.appendChild(pinBody);
            }
            var key = state.group === 'category' ? 'category' : 'department';
            var groups = {};
            var order = [];
            rest.forEach(function (c) {
                var g = c.dataset[key] || 'ไม่ระบุ';
                if (!groups[g]) { groups[g] = []; order.push(g); }
                groups[g].push(c);
            });
            order.sort(function (a, b) {
                if (a === 'ไม่ระบุ') return 1;
                if (b === 'ไม่ระบุ') return -1;
                return a.localeCompare(b, 'th');
            });
            order.forEach(function (label) {
                var items = groups[label];
                var sectionKey = key + ':' + label;
                var color = key === 'category' && items[0] ? items[0].dataset.categoryColor : '';
                grid.appendChild(makeSectionHeader(label, items.length, color, sectionKey));
                var body = document.createElement('div');
                body.className = 'kz-section-body' + (collapsedSections[sectionKey] ? ' is-collapsed' : '');
                items.forEach(function (c) {
                    c.classList.remove('kz-hidden');
                    body.appendChild(c);
                });
                grid.appendChild(body);
            });
        }

        if (resultEl) {
            var totalLabel = galleryTruncated ? galleryTotal : (galleryLoaded || cards.length);
            var loadedNote = galleryTruncated ? ' (โหลด ' + galleryLoaded + ' รายการล่าสุด)' : '';
            if (!filtered.length) {
                resultEl.textContent = 'ไม่พบผลงานที่ตรงกับตัวกรอง';
            } else if (usePagination) {
                var from = (state.page - 1) * state.perPage + 1;
                var to = Math.min(state.page * state.perPage, filtered.length);
                resultEl.textContent = 'แสดง ' + from + '–' + to + ' จาก ' + filtered.length + ' ผลงาน' + loadedNote;
            } else {
                resultEl.textContent = 'แสดง ' + filtered.length + ' จาก ' + totalLabel + ' ผลงาน' + loadedNote;
            }
        }

        if (emptyEl) {
            emptyEl.classList.toggle('kz-hidden', filtered.length > 0);
            grid.classList.toggle('kz-hidden', filtered.length === 0);
        }

        renderPagination(filtered.length);
    }

    if (quickNav) {
        quickNav.addEventListener('click', function (e) {
            var pill = e.target.closest('.kz-quick-pill');
            if (!pill) return;
            state.category = pill.dataset.cat || '';
            state.page = 1;
            render();
        });
    }

    if (groupChips) {
        groupChips.addEventListener('click', function (e) {
            var btn = e.target.closest('[data-group]');
            if (!btn) return;
            groupChips.querySelectorAll('.kz-chip').forEach(function (c) { c.classList.remove('active'); });
            btn.classList.add('active');
            state.group = btn.dataset.group;
            syncChipPressed(groupChips, 'group');
            state.page = 1;
            render();
        });
    }

    if (statusChips) {
        statusChips.addEventListener('click', function (e) {
            var btn = e.target.closest('[data-status]');
            if (!btn) return;
            statusChips.querySelectorAll('.kz-chip').forEach(function (c) { c.classList.remove('active'); });
            btn.classList.add('active');
            state.status = btn.dataset.status;
            syncChipPressed(statusChips, 'status');
            state.page = 1;
            render();
        });
    }

    if (searchInput) {
        var timer;
        searchInput.addEventListener('input', function () {
            clearTimeout(timer);
            timer = setTimeout(function () {
                state.query = searchInput.value.trim().toLowerCase();
                state.page = 1;
                if (searchClear) searchClear.classList.toggle('d-none', !state.query);
                render();
            }, 200);
        });
    }

    if (searchClear) {
        searchClear.addEventListener('click', function () {
            searchInput.value = '';
            state.query = '';
            searchClear.classList.add('d-none');
            state.page = 1;
            render();
            searchInput.focus();
        });
    }

    if (filterDept) {
        filterDept.addEventListener('change', function () {
            state.department = filterDept.value;
            state.page = 1;
            render();
        });
    }

    if (sortBy) {
        sortBy.addEventListener('change', function () {
            state.sort = sortBy.value;
            state.page = 1;
            render();
        });
    }

    if (perPageSel) {
        perPageSel.addEventListener('change', function () {
            var v = perPageSel.value;
            state.perPage = v === 'all' ? 'all' : parseInt(v, 10);
            state.page = 1;
            render();
        });
    }

    viewBtns.forEach(function (btn) {
        btn.addEventListener('click', function () {
            state.view = btn.dataset.view;
            syncViewButtons();
            render();
        });
    });

    if (activeTagsEl) {
        activeTagsEl.addEventListener('click', function (e) {
            var tag = e.target.closest('[data-clear]');
            if (tag) clearFilterKey(tag.dataset.clear);
        });
    }

    if (clearAllBtn) clearAllBtn.addEventListener('click', clearAllFilters);

    if (emptyEl) {
        emptyEl.addEventListener('click', function (e) {
            if (e.target.closest('#kzEmptyReset')) clearAllFilters();
        });
    }

    var filterToggle = document.getElementById('kzFilterToggle');
    var filterDrawer = document.getElementById('kzFilterDrawer');
    if (filterToggle && filterDrawer) {
        filterToggle.addEventListener('click', function () {
            var open = filterDrawer.classList.toggle('is-open');
            filterToggle.classList.toggle('active', open);
            filterToggle.setAttribute('aria-expanded', open ? 'true' : 'false');
        });
    }

    function applyMobileDefaults() {
        if (!window.matchMedia('(max-width: 768px)').matches) return;
        state.view = 'compact';
        state.perPage = 12;
        if (perPageSel) perPageSel.value = '12';
        syncViewButtons();
    }

    applyMobileDefaults();
    syncChipPressed(groupChips, 'group');
    syncChipPressed(statusChips, 'status');
    if (window.matchMedia) {
        var mobileMq = window.matchMedia('(max-width: 768px)');
        if (mobileMq.addEventListener) {
            mobileMq.addEventListener('change', applyMobileDefaults);
        }
    }

    var filterMq = window.matchMedia ? window.matchMedia('(max-width: 768px)') : null;
    if (filterMq && filterMq.addEventListener && filterDrawer) {
        filterMq.addEventListener('change', function (e) {
            if (e.matches && (state.query || state.category || state.department || state.status !== 'all')) {
                filterDrawer.classList.add('is-open');
                if (filterToggle) {
                    filterToggle.classList.add('active');
                    filterToggle.setAttribute('aria-expanded', 'true');
                }
            }
        });
    }

    function pinNote(text) {
        var el = document.getElementById('kzPinNote');
        if (!el) {
            el = document.createElement('div');
            el.id = 'kzPinNote';
            el.className = 'kz-pin-note';
            el.setAttribute('role', 'status');
            document.body.appendChild(el);
        }
        el.textContent = text;
        el.classList.add('is-on');
        clearTimeout(pinNote._t);
        pinNote._t = setTimeout(function () { el.classList.remove('is-on'); }, 2200);
    }

    function syncPin(card, pinned) {
        card.classList.toggle('is-pinned', pinned);
        card.dataset.pinned = pinned ? '1' : '0';
        if (pinned) card.dataset.pinTs = String(Date.now() / 1000);
        var btn = card.querySelector('[data-kz-pin]');
        if (btn) {
            btn.classList.toggle('is-on', pinned);
            btn.setAttribute('aria-pressed', pinned ? 'true' : 'false');
            btn.setAttribute('aria-label', pinned ? 'เลิกปักหมุด' : 'ปักหมุดงานนี้');
        }
        var flag = card.querySelector('.kz-pin-flag');
        if (pinned && !flag) {
            flag = document.createElement('span');
            flag.className = 'kz-pin-flag';
            flag.innerHTML = '<i class="fas fa-thumbtack" aria-hidden="true"></i> ปักหมุด';
            var thumb = card.querySelector('.kz-work-thumb');
            if (thumb) thumb.appendChild(flag);
        } else if (!pinned && flag) {
            flag.remove();
        }
    }

    grid.addEventListener('click', function (e) {
        var btn = e.target.closest('[data-kz-pin]');
        if (!btn || btn.disabled) return;
        e.preventDefault();
        e.stopPropagation();
        var card = btn.closest('.kz-work-card');
        var url = btn.getAttribute('data-kz-pin-url');
        if (!card || !url) return;
        var tokenMeta = document.querySelector('meta[name="csrf-token"]');
        btn.disabled = true;
        fetch(url, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': tokenMeta ? tokenMeta.getAttribute('content') : ''
            },
            body: '{}'
        }).then(function (res) { return res.json().then(function (data) { return { ok: res.ok, data: data }; }); })
            .then(function (result) {
                if (!result.ok || !result.data.success) {
                    pinNote((result.data && result.data.message) || 'ปักหมุดไม่สำเร็จ');
                    return;
                }
                syncPin(card, !!result.data.pinned);
                state.page = 1;
                render();
                pinNote(result.data.message || (result.data.pinned ? 'ปักหมุดแล้ว' : 'เลิกปักหมุดแล้ว'));
            })
            .catch(function () { pinNote('ปักหมุดไม่สำเร็จ'); })
            .then(function () { btn.disabled = false; });
    });

    render();
})();
