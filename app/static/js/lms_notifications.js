/** LMS user notifications — bell dropdown */
(function () {
    'use strict';

    const wrap = document.getElementById('lmsNotifWrap');
    if (!wrap) return;

    const btn = wrap.querySelector('.lms-notif-btn');
    const panel = wrap.querySelector('.lms-notif-panel');
    const listEl = wrap.querySelector('.lms-notif-list');
    const emptyEl = wrap.querySelector('.lms-notif-empty');
    const badgeEl = wrap.querySelector('.lms-notif-badge');
    const markAllBtn = wrap.querySelector('.lms-notif-mark-all');

    const apiUrl = wrap.dataset.apiUrl;
    const readUrl = wrap.dataset.readUrl;
    const csrf = (document.querySelector('meta[name="csrf-token"]') || {}).content || '';

    let open = false;
    let loaded = false;

    function setBadge(count) {
        if (!badgeEl) return;
        if (count > 0) {
            badgeEl.textContent = count > 99 ? '99+' : String(count);
            badgeEl.hidden = false;
        } else {
            badgeEl.hidden = true;
        }
    }

    function esc(s) {
        const d = document.createElement('div');
        d.textContent = s || '';
        return d.innerHTML;
    }

    function renderItem(n) {
        const unread = !n.is_read;
        const href = n.action_url ? esc(n.action_url) : '#';
        const clickAttr = n.action_url ? '' : ' data-no-link="1"';
        return (
            '<a class="lms-notif-item' + (unread ? ' is-unread' : '') + '" href="' + href + '" data-id="' + n.id + '"' + clickAttr + '>' +
            '<span class="lms-notif-icon" style="color:' + esc(n.color || '#6366f1') + '"><i class="' + esc(n.icon || 'fas fa-bell') + '"></i></span>' +
            '<span class="lms-notif-body">' +
            '<strong class="lms-notif-title">' + esc(n.title) + '</strong>' +
            '<span class="lms-notif-msg">' + esc(n.message) + '</span>' +
            '<small class="lms-notif-time">' + esc(n.created_at) + '</small>' +
            '</span></a>'
        );
    }

    async function markRead(id) {
        await fetch(readUrl, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
            body: JSON.stringify({ notification_id: id })
        }).catch(function () {});
    }

    async function markAllRead() {
        await fetch(readUrl, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
            body: JSON.stringify({ notification_id: 'all' })
        }).catch(function () {});
        loadNotifications();
    }

    async function loadNotifications() {
        try {
            const res = await fetch(apiUrl, { headers: { 'Accept': 'application/json' } });
            if (!res.ok) throw new Error('fetch failed');
            const data = await res.json();
            setBadge(data.unread || 0);
            const items = data.notifications || [];
            if (!items.length) {
                listEl.innerHTML = '';
                emptyEl.hidden = false;
            } else {
                emptyEl.hidden = true;
                listEl.innerHTML = items.map(renderItem).join('');
            }
            loaded = true;
        } catch (e) {
            emptyEl.hidden = false;
            emptyEl.textContent = 'โหลดแจ้งเตือนไม่สำเร็จ';
        }
    }

    function togglePanel(show) {
        open = show;
        panel.hidden = !open;
        btn.setAttribute('aria-expanded', open ? 'true' : 'false');
        if (open) loadNotifications();
    }

    btn.addEventListener('click', function (e) {
        e.stopPropagation();
        togglePanel(!open);
    });

    if (markAllBtn) {
        markAllBtn.addEventListener('click', function (e) {
            e.preventDefault();
            markAllRead();
        });
    }

    listEl.addEventListener('click', function (e) {
        const item = e.target.closest('.lms-notif-item');
        if (!item) return;
        const id = item.dataset.id;
        if (id) markRead(id);
        if (item.dataset.noLink) e.preventDefault();
    });

    document.addEventListener('click', function (e) {
        if (open && !wrap.contains(e.target)) togglePanel(false);
    });

    document.addEventListener('keydown', function (e) {
        if (e.key === 'Escape' && open) togglePanel(false);
    });

    if (wrap.dataset.initialUnread) {
        setBadge(parseInt(wrap.dataset.initialUnread, 10) || 0);
    }
})();
