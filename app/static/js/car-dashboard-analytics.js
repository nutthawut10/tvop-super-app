(function () {
    'use strict';

    var cfg = window.CAR_DASHBOARD_CONFIG || {};
    var apiUrl = cfg.apiUrl || '';
    var state = Object.assign({ period: '6m', detail_page: 1, detail_per_page: 15 }, cfg.initialFilters || {});
    var charts = {};
    var loading = false;
    var lastData = null;
    var detailSearchTimer = null;
    var suppressSearchFetch = false;

    function isDarkMode() {
        return document.body.classList.contains('dark-mode');
    }

    function chartTheme() {
        var dark = isDarkMode();
        return {
            tick: dark ? '#94a3b8' : '#64748b',
            grid: dark ? 'rgba(148, 163, 184, 0.1)' : 'rgba(241, 245, 249, 0.8)',
            legend: dark ? '#cbd5e1' : '#475569',
            doughnutBorder: dark ? '#1e1e3a' : '#fff',
        };
    }

    function statusColors() {
        var dark = isDarkMode();
        return {
            approved: dark ? '#34d399' : '#10b981',
            pending: dark ? '#fbbf24' : '#94a3b8',
            rejected: dark ? '#f87171' : '#ef4444',
            cancelled: dark ? '#64748b' : '#cbd5e1',
            maintenance: dark ? '#fbbf24' : '#f59e0b',
        };
    }

    function legendFont() {
        return { boxWidth: 10, font: { size: 11 }, color: chartTheme().legend };
    }

    function scaleDefaults() {
        var t = chartTheme();
        return {
            tick: { color: t.tick, font: { size: 10 } },
            grid: { color: t.grid },
        };
    }

    function qs(sel) { return document.querySelector(sel); }
    function qsa(sel) { return Array.prototype.slice.call(document.querySelectorAll(sel)); }

    function mergeFilters(patch) {
        Object.keys(patch).forEach(function (k) {
            if (patch[k] === null || patch[k] === undefined || patch[k] === '') {
                delete state[k];
            } else {
                state[k] = patch[k];
            }
        });
    }

    function buildQuery() {
        var p = new URLSearchParams();
        Object.keys(state).forEach(function (k) {
            if (state[k] !== undefined && state[k] !== null && state[k] !== '') {
                p.set(k, state[k]);
            }
        });
        return p.toString();
    }

    function setLoading(on) {
        loading = on;
        var root = qs('#carAnalyticsRoot');
        if (root) root.classList.toggle('is-loading', on);
    }

    function resetDetailPage() {
        state.detail_page = 1;
    }

    function fetchData(options) {
        options = options || {};
        if (options.resetDetailPage) resetDetailPage();
        setLoading(true);
        return fetch(apiUrl + '?' + buildQuery(), {
            headers: { 'Accept': 'application/json' },
            credentials: 'same-origin',
        })
            .then(function (r) { return r.json(); })
            .then(function (data) {
                if (!data.success) throw new Error(data.message || 'โหลดข้อมูลไม่สำเร็จ');
                renderAll(data);
                return data;
            })
            .catch(function (err) {
                console.error(err);
                var hint = qs('#analyticsError');
                if (hint) {
                    hint.textContent = err.message || 'ไม่สามารถโหลดข้อมูลได้';
                    hint.classList.remove('d-none');
                }
            })
            .finally(function () { setLoading(false); });
    }

    function fmt(n) {
        return (n || 0).toLocaleString('th-TH');
    }

    function updateKpis(k) {
        var map = {
            kpiTotal: k.total,
            kpiPending: k.pending,
            kpiApproved: k.approved,
            kpiApprovalRate: k.approval_rate,
            kpiTodayTrips: k.today_trips,
            kpiCarsInUse: k.cars_in_use + ' / ' + k.total_cars,
            kpiFleetUtil: k.fleet_util_pct,
            kpiAvgDuration: k.avg_duration_hrs,
            kpiWithDriver: k.with_driver,
            kpiSelfDrive: k.self_drive,
            kpiExternalHire: k.external_hire,
        };
        Object.keys(map).forEach(function (id) {
            var el = document.getElementById(id);
            if (el) el.textContent = map[id];
        });
        var ts = qs('#analyticsTimestamp');
        if (ts && window.__lastGeneratedAt) ts.textContent = 'อัปเดต ' + window.__lastGeneratedAt;
    }

    function renderBreadcrumb(items) {
        var el = qs('#analyticsBreadcrumb');
        if (!el) return;
        el.innerHTML = '';
        (items || []).forEach(function (item, idx) {
            if (idx > 0) {
                var sep = document.createElement('span');
                sep.className = 'ca-bc-sep';
                sep.innerHTML = '<i class="fas fa-chevron-right"></i>';
                el.appendChild(sep);
            }
            var btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'ca-bc-item' + (idx === items.length - 1 ? ' is-active' : '');
            btn.textContent = item.label;
            btn.addEventListener('click', function () {
                var preserved = {
                    period: state.period || '6m',
                    detail_page: 1,
                    detail_per_page: state.detail_per_page || 15,
                };
                if (state.detail_search) preserved.detail_search = state.detail_search;
                if (!item.filters || Object.keys(item.filters).length === 0) {
                    state = preserved;
                } else {
                    state = Object.assign(preserved, item.filters);
                }
                syncSlicers();
                fetchData();
            });
            el.appendChild(btn);
        });
    }

    function syncSlicers() {
        qsa('[data-period]').forEach(function (btn) {
            btn.classList.toggle('active', btn.getAttribute('data-period') === (state.period || '6m'));
        });
    }

    function destroyChart(key) {
        if (charts[key]) {
            charts[key].destroy();
            delete charts[key];
        }
    }

    function chartClickHandler(patch) {
        return function (_evt, elements) {
            if (!elements.length) return;
            mergeFilters(patch);
            syncSlicers();
            fetchData({ resetDetailPage: true });
        };
    }

    function renderTrendChart(data) {
        var canvas = qs('#chartTrend');
        if (!canvas || typeof Chart === 'undefined') return;
        destroyChart('trend');
        var t = data.trend || {};
        var colors = statusColors();
        var sc = scaleDefaults();
        charts.trend = new Chart(canvas, {
            type: 'bar',
            data: {
                labels: t.labels || [],
                datasets: [
                    { label: 'อนุมัติ', data: (t.series || {}).approved || [], backgroundColor: colors.approved, stack: 's', borderRadius: 4 },
                    { label: 'รอตรวจ', data: (t.series || {}).pending || [], backgroundColor: colors.pending, stack: 's', borderRadius: 4 },
                    { label: 'ปฏิเสธ', data: (t.series || {}).rejected || [], backgroundColor: colors.rejected, stack: 's', borderRadius: 4 },
                    { label: 'ยกเลิก', data: (t.series || {}).cancelled || [], backgroundColor: colors.cancelled, stack: 's', borderRadius: 4 },
                ],
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                interaction: { mode: 'index', intersect: false },
                plugins: {
                    legend: { position: 'bottom', labels: legendFont() },
                    tooltip: { callbacks: { footer: function () { return 'คลิกเพื่อ drill-down รายเดือน'; } } },
                },
                scales: {
                    x: { stacked: true, grid: { display: false }, ticks: sc.tick },
                    y: { stacked: true, beginAtZero: true, grid: sc.grid, ticks: Object.assign({}, sc.tick, { stepSize: 1 }) },
                },
                onClick: function (evt, elements) {
                    if (!elements.length) return;
                    var idx = elements[0].index;
                    var key = (t.keys || [])[idx];
                    if (key) {
                        mergeFilters({ month: key });
                        fetchData({ resetDetailPage: true });
                    }
                },
            },
        });
    }

    function renderStatusChart(data) {
        var canvas = qs('#chartStatus');
        if (!canvas || typeof Chart === 'undefined') return;
        destroyChart('status');
        var items = data.by_status || [];
        var theme = chartTheme();
        var colors = statusColors();
        charts.status = new Chart(canvas, {
            type: 'doughnut',
            data: {
                labels: items.map(function (x) { return x.label; }),
                datasets: [{
                    data: items.map(function (x) { return x.value; }),
                    backgroundColor: items.map(function (x) { return colors[x.status] || x.color; }),
                    borderWidth: 2,
                    borderColor: theme.doughnutBorder,
                }],
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                cutout: '62%',
                plugins: {
                    legend: { position: 'bottom', labels: legendFont() },
                    tooltip: { callbacks: { footer: function () { return 'คลิกเพื่อกรองสถานะ'; } } },
                },
                onClick: function (evt, elements) {
                    if (!elements.length) return;
                    var item = items[elements[0].index];
                    if (item) {
                        mergeFilters({ status: item.status });
                        fetchData({ resetDetailPage: true });
                    }
                },
            },
        });
        var center = qs('#statusChartTotal');
        if (center) center.textContent = fmt((data.kpis || {}).total);
    }

    function renderDeptChart(data) {
        var canvas = qs('#chartDept');
        if (!canvas || typeof Chart === 'undefined') return;
        destroyChart('dept');
        var items = data.by_department || [];
        var sc = scaleDefaults();
        var barColor = isDarkMode() ? '#64748b' : '#64748b';
        charts.dept = new Chart(canvas, {
            type: 'bar',
            data: {
                labels: items.map(function (x) { return x.label; }),
                datasets: [{ data: items.map(function (x) { return x.value; }), backgroundColor: barColor, borderRadius: 6, barThickness: 18 }],
            },
            options: {
                indexAxis: 'y',
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: { display: false },
                    tooltip: { callbacks: { footer: function () { return 'คลิกเพื่อ drill-down แผนก'; } } },
                },
                scales: {
                    x: { beginAtZero: true, grid: sc.grid, ticks: Object.assign({}, sc.tick, { stepSize: 1 }) },
                    y: { grid: { display: false }, ticks: sc.tick },
                },
                onClick: function (evt, elements) {
                    if (!elements.length) return;
                    var item = items[elements[0].index];
                    if (item) {
                        mergeFilters({ department: item.key });
                        fetchData({ resetDetailPage: true });
                    }
                },
            },
        });
    }

    function renderWeekdayChart(data) {
        var canvas = qs('#chartWeekday');
        if (!canvas || typeof Chart === 'undefined') return;
        destroyChart('weekday');
        var items = data.by_weekday || [];
        var sc = scaleDefaults();
        var barColor = isDarkMode() ? '#94a3b8' : '#94a3b8';
        charts.weekday = new Chart(canvas, {
            type: 'bar',
            data: {
                labels: items.map(function (x) { return x.label; }),
                datasets: [{ data: items.map(function (x) { return x.value; }), backgroundColor: barColor, borderRadius: 6 }],
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { display: false } },
                scales: {
                    x: { grid: { display: false }, ticks: sc.tick },
                    y: { beginAtZero: true, grid: sc.grid, ticks: Object.assign({}, sc.tick, { stepSize: 1 }) },
                },
                onClick: function (evt, elements) {
                    if (!elements.length) return;
                    var item = items[elements[0].index];
                    if (item) {
                        mergeFilters({ weekday: item.key });
                        fetchData({ resetDetailPage: true });
                    }
                },
            },
        });
    }

    function renderDriverChart(data) {
        var canvas = qs('#chartDriver');
        if (!canvas || typeof Chart === 'undefined') return;
        destroyChart('driver');
        var k = data.kpis || {};
        var theme = chartTheme();
        charts.driver = new Chart(canvas, {
            type: 'doughnut',
            data: {
                labels: ['มีคนขับ', 'ขับเอง'],
                datasets: [{
                    data: [k.with_driver || 0, k.self_drive || 0],
                    backgroundColor: [isDarkMode() ? '#64748b' : '#475569', isDarkMode() ? '#475569' : '#cbd5e1'],
                    borderWidth: 2,
                    borderColor: theme.doughnutBorder,
                }],
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                cutout: '55%',
                plugins: { legend: { position: 'bottom', labels: legendFont() } },
            },
        });
    }

    function renderCarUtil(data) {
        var el = qs('#carUtilList');
        if (!el) return;
        el.innerHTML = '';
        (data.by_car || []).forEach(function (c) {
            var row = document.createElement('button');
            row.type = 'button';
            row.className = 'ca-util-row';
            row.innerHTML =
                '<span class="ca-util-label"><strong>' + c.label + '</strong><em>' + (c.brand || '') + '</em></span>' +
                '<span class="ca-util-track"><span class="ca-util-fill" style="width:' + Math.min(c.util_pct, 100) + '%"></span></span>' +
                '<span class="ca-util-meta"><strong>' + c.util_pct + '%</strong><em>' + c.hours + ' ชม.</em></span>';
            row.addEventListener('click', function () {
                mergeFilters({ car_id: String(c.id) });
                fetchData({ resetDetailPage: true });
            });
            el.appendChild(row);
        });
        if (!data.by_car || !data.by_car.length) {
            el.innerHTML = '<p class="ca-empty">ยังไม่มีข้อมูล</p>';
        }
    }

    function renderRequesters(data) {
        var el = qs('#topRequestersList');
        if (!el) return;
        el.innerHTML = '';
        (data.top_requesters || []).forEach(function (r, i) {
            var row = document.createElement('button');
            row.type = 'button';
            row.className = 'ca-rank-row';
            row.innerHTML =
                '<span class="ca-rank-num">' + (i + 1) + '</span>' +
                '<span class="ca-rank-body"><strong>' + r.name + '</strong><em>' + r.department + '</em></span>' +
                '<span class="ca-rank-val">' + r.value + '</span>';
            row.addEventListener('click', function () {
                mergeFilters({ user_id: String(r.user_id) });
                fetchData({ resetDetailPage: true });
            });
            el.appendChild(row);
        });
        if (!data.top_requesters || !data.top_requesters.length) {
            el.innerHTML = '<p class="ca-empty">ยังไม่มีข้อมูล</p>';
        }
    }

    function statusBadgeClass(status) {
        return 'ca-status ca-status-' + status;
    }

    function escapeHtml(text) {
        var div = document.createElement('div');
        div.textContent = text == null ? '' : String(text);
        return div.innerHTML;
    }

    function renderDetailPagination(pagination) {
        var nav = qs('#detailPagination');
        if (!nav) return;
        nav.innerHTML = '';
        if (!pagination || pagination.total_pages <= 1) return;

        var ul = document.createElement('ul');
        ul.className = 'pagination pagination-sm mb-0';

        function addPage(label, page, disabled, active) {
            var li = document.createElement('li');
            li.className = 'page-item' + (disabled ? ' disabled' : '') + (active ? ' active' : '');
            var btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'page-link';
            btn.innerHTML = label;
            if (!disabled && !active) {
                btn.addEventListener('click', function () {
                    state.detail_page = page;
                    fetchData();
                });
            }
            li.appendChild(btn);
            ul.appendChild(li);
        }

        addPage('<i class="fas fa-chevron-left"></i>', pagination.prev_page, !pagination.has_prev, false);

        var startPage = Math.max(pagination.page - 2, 1);
        var endPage = Math.min(pagination.page + 2, pagination.total_pages);
        if (startPage > 1) {
            addPage('1', 1, false, pagination.page === 1);
            if (startPage > 2) {
                var dots = document.createElement('li');
                dots.className = 'page-item disabled';
                dots.innerHTML = '<span class="page-link">…</span>';
                ul.appendChild(dots);
            }
        }
        for (var p = startPage; p <= endPage; p++) {
            addPage(String(p), p, false, p === pagination.page);
        }
        if (endPage < pagination.total_pages) {
            if (endPage < pagination.total_pages - 1) {
                var dots2 = document.createElement('li');
                dots2.className = 'page-item disabled';
                dots2.innerHTML = '<span class="page-link">…</span>';
                ul.appendChild(dots2);
            }
            addPage(String(pagination.total_pages), pagination.total_pages, false, pagination.page === pagination.total_pages);
        }

        addPage('<i class="fas fa-chevron-right"></i>', pagination.next_page, !pagination.has_next, false);

        var info = document.createElement('p');
        info.className = 'ca-table-page-info';
        info.textContent = 'หน้า ' + pagination.page + ' / ' + pagination.total_pages + ' · ' + pagination.per_page + ' รายการต่อหน้า';

        nav.appendChild(ul);
        nav.appendChild(info);
    }

    function renderDetails(data) {
        var tbody = qs('#detailTableBody');
        var countEl = qs('#detailCount');
        var searchEl = qs('#detailSearch');
        if (!tbody) return;
        var rows = data.details || [];
        var pagination = data.details_pagination || {};
        if (countEl) {
            var total = pagination.total != null ? pagination.total : rows.length;
            countEl.textContent = fmt(total) + ' รายการ';
        }
        if (searchEl && document.activeElement !== searchEl) {
            suppressSearchFetch = true;
            searchEl.value = state.detail_search || '';
            suppressSearchFetch = false;
        }
        tbody.innerHTML = '';
        rows.forEach(function (r) {
            var tr = document.createElement('tr');
            tr.innerHTML =
                '<td><span class="ca-detail-id">' + escapeHtml(r.booking_id) + '</span><strong>' + escapeHtml(r.title) + '</strong></td>' +
                '<td>' + escapeHtml(r.user_name) + '<br><small class="text-muted">' + escapeHtml(r.department) + '</small></td>' +
                '<td>' + escapeHtml(r.start_time) + '–' + escapeHtml(r.end_time) + '<br><small>' + escapeHtml(r.duration_hrs) + ' ชม.</small></td>' +
                '<td>' + escapeHtml(r.car) + '</td>' +
                '<td><span class="' + statusBadgeClass(r.status) + '">' + escapeHtml(r.status_label) + '</span></td>';
            tbody.appendChild(tr);
        });
        if (!rows.length) {
            tbody.innerHTML = '<tr><td colspan="5" class="text-center text-muted py-4">ไม่พบรายการตามตัวกรอง</td></tr>';
        }
        renderDetailPagination(pagination);
    }

    function renderAll(data) {
        lastData = data;
        window.__lastGeneratedAt = data.generated_at;
        var err = qs('#analyticsError');
        if (err) err.classList.add('d-none');
        updateKpis(data.kpis || {});
        renderBreadcrumb(data.breadcrumb || []);
        renderTrendChart(data);
        renderStatusChart(data);
        renderDeptChart(data);
        renderWeekdayChart(data);
        renderDriverChart(data);
        renderCarUtil(data);
        renderRequesters(data);
        renderDetails(data);
        var filterHint = qs('#activeFilterHint');
        if (filterHint) {
            var keys = Object.keys(data.filters || {});
            filterHint.textContent = keys.length > 1 || (keys.length === 1 && keys[0] !== 'period')
                ? 'กำลังกรองข้อมูล — คลิก breadcrumb หรือ รีเซ็ต เพื่อกลับ'
                : '';
        }
    }

    function bindControls() {
        qsa('[data-period]').forEach(function (btn) {
            btn.addEventListener('click', function () {
                mergeFilters({ period: btn.getAttribute('data-period'), month: null });
                syncSlicers();
                fetchData({ resetDetailPage: true });
            });
        });
        var resetBtn = qs('#analyticsReset');
        if (resetBtn) {
            resetBtn.addEventListener('click', function () {
                state = { period: state.period || '6m', detail_page: 1, detail_per_page: state.detail_per_page || 15 };
                var searchEl = qs('#detailSearch');
                if (searchEl) searchEl.value = '';
                syncSlicers();
                fetchData();
            });
        }
        var searchEl = qs('#detailSearch');
        if (searchEl) {
            searchEl.addEventListener('input', function () {
                if (suppressSearchFetch) return;
                clearTimeout(detailSearchTimer);
                detailSearchTimer = setTimeout(function () {
                    var value = searchEl.value.trim();
                    if (value) {
                        state.detail_search = value;
                    } else {
                        delete state.detail_search;
                    }
                    fetchData({ resetDetailPage: true });
                }, 350);
            });
        }
    }

    document.addEventListener('DOMContentLoaded', function () {
        if (!apiUrl) return;
        bindControls();
        syncSlicers();
        if (cfg.initialData) {
            renderAll(cfg.initialData);
        } else {
            fetchData();
        }

        var darkObserver = new MutationObserver(function () {
            if (lastData) renderAll(lastData);
        });
        darkObserver.observe(document.body, { attributes: true, attributeFilter: ['class'] });
    });
})();
