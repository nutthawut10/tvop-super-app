(function () {
    'use strict';

    var cfg = window.SECURITY_TRACKING_CONFIG || {};
    var activeFilter = 'all';
    var refreshTimer = null;

    function qs(sel) { return document.querySelector(sel); }
    function qsa(sel) { return Array.prototype.slice.call(document.querySelectorAll(sel)); }

    function updateClock() {
        var now = new Date();
        var timeEl = qs('#live-time');
        var dateEl = qs('#live-date');
        if (timeEl) timeEl.textContent = now.toLocaleTimeString('th-TH');
        if (dateEl) {
            dateEl.textContent = now.toLocaleDateString('th-TH', {
                weekday: 'long', year: 'numeric', month: 'long', day: 'numeric',
            });
        }
    }

    function updateStats(stats) {
        if (!stats) return;
        var map = {
            statTotal: stats.total,
            statWaiting: stats.waiting,
            statOut: stats.out,
            statCompleted: stats.completed,
            statLate: stats.late,
        };
        Object.keys(map).forEach(function (id) {
            var el = document.getElementById(id);
            if (el) el.textContent = map[id];
        });
        var banner = qs('#lateBanner');
        if (banner) banner.classList.toggle('d-none', !stats.late);
    }

    function applyFilters() {
        var query = (qs('#securitySearch') && qs('#securitySearch').value || '').toLowerCase().trim();
        var cards = qsa('.st-card[data-booking-id]');
        var visible = 0;

        cards.forEach(function (card) {
            var hay = (card.getAttribute('data-search') || '').toLowerCase();
            var st = card.getAttribute('data-status') || '';
            var matchSearch = !query || hay.indexOf(query) !== -1;
            var matchStatus = activeFilter === 'all' || st === activeFilter;
            var show = matchSearch && matchStatus;
            card.classList.toggle('st-hidden', !show);
            if (show) visible++;
        });

        var countEl = qs('#securityResultCount');
        if (countEl) countEl.textContent = visible + ' รายการ';

        var empty = qs('#emptyState');
        var filterEmpty = qs('#filterEmptyState');
        if (empty) empty.classList.add('d-none');
        if (filterEmpty) {
            filterEmpty.classList.toggle('d-none', visible > 0 || cards.length === 0);
        }
        if (cards.length === 0 && empty) empty.classList.remove('d-none');
    }

    function statusBadgeHtml(status, isLate, workflowStatus) {
        var html = '';
        if (workflowStatus === 'maintenance') {
            html += '<span class="st-badge st-badge-maint">ซ่อมบำรุง</span>';
        }
        if (isLate) {
            html += '<span class="st-badge st-badge-late"><i class="fas fa-clock"></i> เลยเวลา</span>';
        }
        if (status === 'waiting') {
            html += '<span class="st-badge st-badge-wait">รอออก</span>';
        } else if (status === 'out') {
            html += '<span class="st-badge st-badge-out"><i class="fas fa-circle st-pulse-dot"></i> ใช้งาน</span>';
        } else {
            html += '<span class="st-badge st-badge-done"><i class="fas fa-check"></i> กลับแล้ว</span>';
        }
        return html;
    }

    function timeRecordedHtml(time, type) {
        var cls = type === 'start' ? 'is-out' : 'is-in';
        return '<div class="st-time-recorded ' + cls + '">' +
            '<span class="st-time-val">' + time + '</span>' +
            '<i class="fas fa-check-circle"></i></div>';
    }

    function updateCardFromPayload(b) {
        var card = qs('.st-card[data-booking-id="' + b.id + '"]');
        if (!card) return;

        card.setAttribute('data-status', b.status);
        card.setAttribute('data-search', b.search);
        card.classList.remove('status-waiting', 'status-out', 'status-completed', 'is-late', 'is-active-trip');
        card.classList.add('status-' + b.status);
        if (b.is_late) card.classList.add('is-late');
        if (b.status === 'out') card.classList.add('is-active-trip');

        var badges = card.querySelector('.st-badges');
        if (badges) badges.innerHTML = statusBadgeHtml(b.status, b.is_late, b.workflow_status);

        var startBody = card.querySelector('[data-action="start"]');
        if (startBody) {
            if (b.actual_start) {
                startBody.innerHTML = timeRecordedHtml(b.actual_start, 'start');
            }
        }

        var endBody = card.querySelector('[data-action="end"]');
        if (endBody) {
            if (b.actual_end) {
                endBody.innerHTML = timeRecordedHtml(b.actual_end, 'end');
            } else if (b.can_record_end) {
                endBody.innerHTML = '<button type="button" class="st-btn st-btn-in" data-type="end">' +
                    '<i class="fas fa-arrow-right-to-bracket"></i> บันทึกเข้า</button>';
                bindActionButtons(endBody);
            }
        }

        applyFilters();
    }

    function recordTime(bookingId, type, btn) {
        Swal.fire({
            title: type === 'start' ? 'ยืนยันบันทึกรถออก?' : 'ยืนยันบันทึกรถเข้า?',
            text: 'ระบบจะบันทึกเวลาปัจจุบัน',
            icon: 'question',
            showCancelButton: true,
            confirmButtonColor: type === 'start' ? '#475569' : '#059669',
            cancelButtonText: 'ยกเลิก',
            confirmButtonText: 'ยืนยัน',
        }).then(function (result) {
            if (!result.isConfirmed) return;

            var original = btn.innerHTML;
            btn.disabled = true;
            btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i>';

            var fd = new FormData();
            fd.append('booking_id', bookingId);
            fd.append('type', type);
            fd.append('csrf_token', cfg.csrfToken || '');

            fetch(cfg.updateUrl, { method: 'POST', body: fd, credentials: 'same-origin' })
                .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, data: d }; }); })
                .then(function (res) {
                    if (res.ok && res.data.success) {
                        updateCardFromPayload(res.data.booking);
                        updateStats(res.data.stats);
                        var label = qs('#lastRefreshLabel');
                        if (label) label.textContent = 'อัปเดต ' + new Date().toLocaleTimeString('th-TH');
                        Swal.fire({
                            icon: 'success',
                            title: 'บันทึกแล้ว',
                            text: res.data.message,
                            timer: 1200,
                            showConfirmButton: false,
                        });
                    } else {
                        btn.disabled = false;
                        btn.innerHTML = original;
                        if (res.status === 409) {
                            softRefresh();
                        }
                        Swal.fire('ไม่สำเร็จ', (res.data && res.data.message) || 'เกิดข้อผิดพลาด', 'error');
                    }
                })
                .catch(function () {
                    btn.disabled = false;
                    btn.innerHTML = original;
                    Swal.fire('ข้อผิดพลาด', 'เชื่อมต่อเซิร์ฟเวอร์ไม่ได้', 'error');
                });
        });
    }

    function bindActionButtons(root) {
        (root || document).querySelectorAll('.st-btn[data-type]').forEach(function (btn) {
            if (btn._stBound) return;
            btn._stBound = true;
            btn.addEventListener('click', function () {
                var card = btn.closest('.st-card');
                if (!card) return;
                recordTime(card.getAttribute('data-booking-id'), btn.getAttribute('data-type'), btn);
            });
        });
    }

    function bindFilters() {
        qsa('.st-stat[data-filter]').forEach(function (btn) {
            btn.addEventListener('click', function () {
                activeFilter = btn.getAttribute('data-filter') || 'all';
                qsa('.st-stat[data-filter]').forEach(function (b) {
                    b.classList.toggle('active', b === btn);
                });
                applyFilters();
            });
        });

        var search = qs('#securitySearch');
        if (search) search.addEventListener('input', applyFilters);
    }

    function softRefresh() {
        if (!cfg.listUrl) return;
        fetch(cfg.listUrl, { credentials: 'same-origin', headers: { Accept: 'application/json' } })
            .then(function (r) { return r.json(); })
            .then(function (data) {
                if (!data.success) return;
                var domIds = qsa('.st-card[data-booking-id]').map(function (card) {
                    return String(card.getAttribute('data-booking-id'));
                }).sort();
                var apiIds = (data.bookings || []).map(function (booking) {
                    return String(booking.id);
                }).sort();
                if (apiIds.length !== domIds.length || apiIds.join('|') !== domIds.join('|')) {
                    window.location.reload();
                    return;
                }
                updateStats(data.stats);
                data.bookings.forEach(updateCardFromPayload);
                var label = qs('#lastRefreshLabel');
                if (label) label.textContent = 'อัปเดต ' + (data.generated_at || new Date().toLocaleTimeString('th-TH'));
            })
            .catch(function () { /* silent */ });
    }

    document.addEventListener('DOMContentLoaded', function () {
        updateClock();
        setInterval(updateClock, 1000);
        bindFilters();
        bindActionButtons();
        applyFilters();

        var refreshBtn = qs('#manualRefreshBtn');
        if (refreshBtn) {
            refreshBtn.addEventListener('click', function () {
                refreshBtn.classList.add('is-spinning');
                window.location.reload();
            });
        }

        refreshTimer = setInterval(softRefresh, 60000);
    });

    window.addEventListener('beforeunload', function () {
        if (refreshTimer) clearInterval(refreshTimer);
    });
})();
