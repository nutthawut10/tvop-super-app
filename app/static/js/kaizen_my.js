/**
 * Kaizen My page — search, filter, sort, collapsible cards
 */
(function (global) {
    'use strict';

    var list = document.getElementById('kzMyList');
    if (!list) return;

    var cards = Array.from(list.querySelectorAll('.kz-my-card-v2'));
    var searchInput = document.getElementById('kzMySearch');
    var searchClear = document.getElementById('kzMySearchClear');
    var sortSel = document.getElementById('kzMySort');
    var statusChips = document.getElementById('kzMyStatusChips');
    var resultEl = document.getElementById('kzMyResult');
    var emptyFilter = document.getElementById('kzMyEmptyFilter');
    var resetBtn = document.getElementById('kzMyResetFilters');
    var expandAllBtn = document.getElementById('kzMyExpandAll');
    var viewToggle = document.getElementById('kzMyViewToggle');
    var jumpWrap = document.getElementById('kzMyJump');

    var state = { status: 'all', query: '', sort: 'newest', view: 'grid' };
    var allExpanded = false;
    var PENDING_QUEUE = ['pending', 'pending_supervisor', 'pending_admin'];
    var DONE_STATUSES = ['approved', 'implemented'];
    var CLOSED_STATUSES = ['rejected', 'cancelled'];
    var GROUP_ORDER = ['active', 'draft', 'done', 'closed'];
    var GROUP_META = {
        active: { label: 'กำลังดำเนินการ', hint: 'รอตรวจ · ส่งกลับแก้ไข', icon: 'fa-clock', tone: 'active' },
        draft: { label: 'ร่าง', hint: 'ยังไม่ส่งเข้า workflow', icon: 'fa-save', tone: 'draft' },
        done: { label: 'สำเร็จ', hint: 'อนุมัติ · นำไปใช้แล้ว', icon: 'fa-check-circle', tone: 'done' },
        closed: { label: 'ปิด / ยกเลิก', hint: 'ปฏิเสธ · ถอนการส่ง', icon: 'fa-archive', tone: 'closed' }
    };

    function cardGroup(card) {
        return card.getAttribute('data-group') || 'other';
    }

    function shouldGroupSections() {
        return !state.query;
    }

    function applyViewMode() {
        list.classList.toggle('is-view-grid', state.view === 'grid');
        list.classList.toggle('is-view-list', state.view === 'list');
        if (expandAllBtn) {
            expandAllBtn.classList.toggle('kz-hidden', state.view === 'grid');
        }
    }

    function resetListLayout() {
        list.querySelectorAll('.kz-my-section').forEach(function (section) {
            section.remove();
        });
        cards.forEach(function (card) {
            if (card.parentElement !== list) {
                list.appendChild(card);
            }
        });
    }

    function buildSectionHead(groupId, count) {
        var meta = GROUP_META[groupId] || { label: groupId, hint: '', icon: 'fa-folder', tone: 'other' };
        var head = document.createElement('div');
        head.className = 'kz-my-section-head';
        head.innerHTML =
            '<span class="kz-my-section-icon"><i class="fas ' + meta.icon + '"></i></span>' +
            '<div class="kz-my-section-copy">' +
            '<strong>' + meta.label + '</strong>' +
            '<span>' + meta.hint + '</span>' +
            '</div>' +
            '<span class="kz-my-section-count">' + count + '</span>';
        return head;
    }

    function renderGroupedList(sorted) {
        GROUP_ORDER.forEach(function (groupId) {
            var groupCards = sorted.filter(function (card) {
                return cardGroup(card) === groupId;
            });
            if (!groupCards.length) return;

            var section = document.createElement('section');
            section.className = 'kz-my-section kz-my-section--' + groupId;
            section.setAttribute('data-group-section', groupId);

            var body = document.createElement('div');
            body.className = 'kz-my-section-list';

            section.appendChild(buildSectionHead(groupId, groupCards.length));
            groupCards.forEach(function (card) {
                card.classList.remove('kz-hidden');
                body.appendChild(card);
            });
            section.appendChild(body);
            list.appendChild(section);
        });
    }

    function renderFlatList(sorted) {
        sorted.forEach(function (card) {
            card.classList.remove('kz-hidden');
            list.appendChild(card);
        });
    }

    function cardMatches(card) {
        var st = card.dataset.status;
        if (state.status === 'pending_queue') {
            if (PENDING_QUEUE.indexOf(st) === -1) return false;
        } else if (state.status === 'done') {
            if (DONE_STATUSES.indexOf(st) === -1) return false;
        } else if (state.status === 'closed') {
            if (CLOSED_STATUSES.indexOf(st) === -1) return false;
        } else if (state.status !== 'all' && st !== state.status) {
            return false;
        }
        if (state.query && !(card.dataset.search || '').includes(state.query)) return false;
        return true;
    }

    function sortCards(items) {
        var sorted = items.slice();
        sorted.sort(function (a, b) {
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
                var ta = (a.querySelector('.kz-my-title') || {}).textContent || '';
                var tb = (b.querySelector('.kz-my-title') || {}).textContent || '';
                return ta.localeCompare(tb, 'th');
            }
            return 0;
        });
        return sorted;
    }

    function setExpanded(card, open) {
        var toggle = card.querySelector('.kz-my-card-v2-toggle');
        var body = card.querySelector('.kz-my-card-v2-body');
        if (!toggle || !body) return;

        if (open && state.view === 'grid') {
            cards.forEach(function (c) {
                if (c === card || !c.classList.contains('is-open')) return;
                var otherToggle = c.querySelector('.kz-my-card-v2-toggle');
                var otherBody = c.querySelector('.kz-my-card-v2-body');
                if (!otherToggle || !otherBody) return;
                otherBody.hidden = true;
                otherToggle.setAttribute('aria-expanded', 'false');
                c.classList.remove('is-open');
            });
        }

        body.hidden = !open;
        toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
        card.classList.toggle('is-open', open);
        if (open && window.KaizenWorkflow && window.KaizenWorkflow.startLiveTimer) {
            window.KaizenWorkflow.startLiveTimer(card);
        }
        if (open && state.view === 'grid') {
            setTimeout(function () {
                card.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
            }, 80);
        }
    }

    function render() {
        var filtered = cards.filter(cardMatches);
        var sorted = sortCards(filtered);

        resetListLayout();
        cards.forEach(function (c) { c.classList.add('kz-hidden'); });

        if (shouldGroupSections()) {
            renderGroupedList(sorted);
        } else {
            renderFlatList(sorted);
        }

        var visible = sorted.length;
        if (resultEl) {
            resultEl.textContent = visible === cards.length
                ? 'แสดง ' + visible + ' งาน'
                : 'แสดง ' + visible + ' จาก ' + cards.length + ' งาน';
        }
        if (emptyFilter) emptyFilter.classList.toggle('kz-hidden', visible > 0);
        list.classList.toggle('kz-hidden', visible === 0);
        list.classList.toggle('is-grouped', shouldGroupSections());
        list.classList.toggle('is-flat', !shouldGroupSections());
        applyViewMode();
    }

    function resetFilters() {
        state.status = 'all';
        state.query = '';
        state.sort = 'newest';
        if (searchInput) searchInput.value = '';
        if (searchClear) searchClear.classList.add('d-none');
        if (sortSel) sortSel.value = 'newest';
        if (statusChips) {
            statusChips.querySelectorAll('.kz-chip').forEach(function (c) {
                var active = c.dataset.status === 'all';
                c.classList.toggle('active', active);
                c.setAttribute('aria-pressed', active ? 'true' : 'false');
            });
        }
        render();
    }

    list.addEventListener('click', function (e) {
        if (e.target.closest('.kz-my-action, .kz-btn-withdraw, .kz-btn-delete-draft, .kz-my-wf-toggle')) return;
        var toggle = e.target.closest('.kz-my-card-v2-toggle');
        if (!toggle) return;
        if (e.target.closest('a')) return;
        var card = toggle.closest('.kz-my-card-v2');
        if (!card) return;
        var body = card.querySelector('.kz-my-card-v2-body');
        var open = body && body.hidden;
        setExpanded(card, open);
    });

    if (statusChips) {
        statusChips.addEventListener('click', function (e) {
            var chip = e.target.closest('[data-status]');
            if (!chip) return;
            statusChips.querySelectorAll('.kz-chip').forEach(function (c) {
                c.classList.remove('active');
                c.setAttribute('aria-pressed', 'false');
            });
            chip.classList.add('active');
            chip.setAttribute('aria-pressed', 'true');
            state.status = chip.dataset.status;
            render();
        });
    }

    if (searchInput) {
        var timer;
        searchInput.addEventListener('input', function () {
            clearTimeout(timer);
            timer = setTimeout(function () {
                state.query = searchInput.value.trim().toLowerCase();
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
            render();
            searchInput.focus();
        });
    }

    if (sortSel) {
        sortSel.addEventListener('change', function () {
            state.sort = sortSel.value;
            render();
        });
    }

    if (resetBtn) resetBtn.addEventListener('click', resetFilters);

    if (viewToggle) {
        viewToggle.addEventListener('click', function (e) {
            var btn = e.target.closest('[data-view]');
            if (!btn || btn.dataset.view === state.view) return;
            state.view = btn.dataset.view;
            viewToggle.querySelectorAll('.kz-my-view-btn').forEach(function (b) {
                var active = b.dataset.view === state.view;
                b.classList.toggle('active', active);
                b.setAttribute('aria-pressed', active ? 'true' : 'false');
            });
            if (state.view === 'grid') {
                allExpanded = false;
                cards.forEach(function (c) { setExpanded(c, false); });
                if (expandAllBtn) {
                    expandAllBtn.setAttribute('aria-expanded', 'false');
                    expandAllBtn.innerHTML = '<i class="fas fa-expand-alt"></i> ขยายทั้งหมด';
                }
            }
            applyViewMode();
        });
    }

    if (expandAllBtn) {
        expandAllBtn.addEventListener('click', function () {
            allExpanded = !allExpanded;
            cards.forEach(function (c) {
                if (!c.classList.contains('kz-hidden')) setExpanded(c, allExpanded);
            });
            expandAllBtn.setAttribute('aria-expanded', allExpanded ? 'true' : 'false');
            expandAllBtn.innerHTML = allExpanded
                ? '<i class="fas fa-compress-alt"></i> ย่อทั้งหมด'
                : '<i class="fas fa-expand-alt"></i> ขยายทั้งหมด';
        });
    }

    if (jumpWrap) {
        jumpWrap.addEventListener('click', function (e) {
            var pill = e.target.closest('.kz-my-jump-pill');
            if (!pill) return;
            var target = document.getElementById(pill.dataset.target);
            if (!target) return;
            setExpanded(target, true);
            target.scrollIntoView({ behavior: 'smooth', block: 'start' });
            target.classList.add('is-highlight');
            setTimeout(function () { target.classList.remove('is-highlight'); }, 1600);
        });
    }

    function openFromHash() {
        var hash = window.location.hash;
        if (!hash || hash.indexOf('#kz-') !== 0) return;
        var target = document.querySelector(hash);
        if (!target || !target.classList.contains('kz-my-card-v2')) return;
        setExpanded(target, true);
        setTimeout(function () {
            target.scrollIntoView({ behavior: 'smooth', block: 'start' });
            target.classList.add('is-highlight');
            setTimeout(function () { target.classList.remove('is-highlight'); }, 1600);
        }, 100);
    }

    openFromHash();
    window.addEventListener('hashchange', openFromHash);
    render();

    list.addEventListener('click', function (e) {
        var wfToggle = e.target.closest('.kz-my-wf-toggle');
        if (!wfToggle) return;
        e.preventDefault();
        e.stopPropagation();
        var target = document.getElementById(wfToggle.getAttribute('data-target'));
        if (!target) return;
        var open = target.hidden;
        target.hidden = !open;
        wfToggle.setAttribute('aria-expanded', open ? 'true' : 'false');
        wfToggle.classList.toggle('is-open', open);
    });

    function startHeroTimers() {
        document.querySelectorAll('.kz-my-wf-hero-wrap, .kz-my-status-line').forEach(function (wrap) {
            if (window.KaizenWorkflow && window.KaizenWorkflow.startLiveTimer) {
                window.KaizenWorkflow.startLiveTimer(wrap);
            }
        });
    }

    function loadMyWorkflows() {
        var apiUrl = document.querySelector('meta[name="kz-api-my-workflows"]')?.content;
        if (!apiUrl || !window.KaizenWorkflow) return;
        fetch(apiUrl, { credentials: 'same-origin' })
            .then(function (r) { return r.json(); })
            .then(function (data) {
                if (!data.success || !data.workflows) return;
                cards.forEach(function (card) {
                    var id = card.getAttribute('data-submission-id');
                    if (!id || !data.workflows[id]) return;
                    window.KaizenWorkflow.applyMyCardWorkflow(card, data.workflows[id]);
                });
            })
            .catch(function () { /* keep server-rendered fallback */ })
            .finally(startHeroTimers);
    }

    loadMyWorkflows();
    if (!document.querySelector('meta[name="kz-api-my-workflows"]')) {
        startHeroTimers();
    }

    var withdrawTemplate = document.querySelector('meta[name="kz-api-withdraw"]')?.content || '';
    var draftDeleteTemplate = document.querySelector('meta[name="kz-api-draft-delete"]')?.content || '';
    var csrfToken = document.querySelector('meta[name="csrf-token"]')?.content || '';

    function escHtml(str) {
        return String(str || '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');
    }

    function draftDeleteUrl(id) {
        return draftDeleteTemplate.replace('/draft/0', '/draft/' + id);
    }

    function withdrawUrl(id) {
        return withdrawTemplate.replace('/submissions/0/', '/submissions/' + id + '/')
            .replace('submission_id=0', 'submission_id=' + id);
    }

    list.addEventListener('click', function (e) {
        var btn = e.target.closest('.kz-btn-withdraw');
        if (!btn) return;
        e.preventDefault();
        e.stopPropagation();

        var id = btn.getAttribute('data-id');
        var code = btn.getAttribute('data-code') || '';
        var title = btn.getAttribute('data-title') || '';

        var doWithdraw = function (reason) {
            btn.disabled = true;
            fetch(withdrawUrl(id), {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'X-CSRFToken': csrfToken
                },
                body: JSON.stringify({ comment: reason || '' })
            }).then(function (r) { return r.json(); })
                .then(function (data) {
                    if (!data.success) {
                        throw new Error(data.message || 'ถอนไม่สำเร็จ');
                    }
                    global.KzDialog.success('ถอนการส่งแล้ว', data.message || '').then(function () {
                        window.location.reload();
                    });
                })
                .catch(function (err) {
                    btn.disabled = false;
                    global.KzDialog.error('ไม่สำเร็จ', err.message || 'ถอนไม่สำเร็จ');
                });
        };

        global.KzDialog.confirm({
            title: 'ถอนการส่ง Kaizen?',
            html: '<p class="mb-2"><strong>' + escHtml(code) + '</strong><br>' + escHtml(title) + '</p>' +
                '<p class="text-muted small mb-0">งานจะออกจากคิวตรวจทันที และไม่สามารถกู้คืน workflow ได้</p>',
            input: 'textarea',
            inputPlaceholder: 'เหตุผล (ไม่บังคับ)',
            inputAttributes: { maxlength: 500, rows: 3 },
            confirmButtonText: 'ถอนการส่ง',
            confirmButtonColor: '#dc2626'
        }).then(function (result) {
            if (result.isConfirmed) doWithdraw(result.value || '');
        });
    });

    list.addEventListener('click', function (e) {
        var btn = e.target.closest('.kz-btn-delete-draft');
        if (!btn) return;
        e.preventDefault();
        e.stopPropagation();

        var id = btn.getAttribute('data-id');
        var code = btn.getAttribute('data-code') || '';
        var title = btn.getAttribute('data-title') || '';

        var doDelete = function () {
            btn.disabled = true;
            fetch(draftDeleteUrl(id), {
                method: 'DELETE',
                headers: { 'X-CSRFToken': csrfToken }
            }).then(function (r) { return r.json(); })
                .then(function (data) {
                    if (!data.success) throw new Error(data.message || 'ลบไม่สำเร็จ');
                    var card = btn.closest('.kz-my-card-v2');
                    if (card) card.remove();
                    cards = Array.from(list.querySelectorAll('.kz-my-card-v2'));
                    render();
                    global.KzDialog.success('ลบร่างแล้ว', data.message || '');
                })
                .catch(function (err) {
                    btn.disabled = false;
                    global.KzDialog.error('ไม่สำเร็จ', err.message || 'ลบไม่สำเร็จ');
                });
        };

        global.KzDialog.confirm({
            title: 'ลบร่าง Kaizen?',
            html: '<p class="mb-2"><strong>' + escHtml(code) + '</strong><br>' + escHtml(title) + '</p>' +
                '<p class="text-muted small mb-0">ข้อมูลและรูปในร่างจะถูกลบถาวร</p>',
            confirmButtonText: 'ลบร่าง',
            confirmButtonColor: '#dc2626'
        }).then(function (result) {
            if (result.isConfirmed) doDelete();
        });
    });
})(window);
