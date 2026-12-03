/**
 * Shared Kaizen analytics dashboard (home + admin).
 */
(function (global) {
    'use strict';

    var PALETTE = [
        '#10b981', '#059669', '#34d399', '#6366f1', '#8b5cf6',
        '#f59e0b', '#f97316', '#3b82f6', '#ec4899', '#64748b'
    ];

    var STATUS_COLORS = {
        pending: '#94a3b8',
        pending_supervisor: '#3b82f6',
        pending_admin: '#f59e0b',
        approved: '#10b981',
        rejected: '#ef4444',
        implemented: '#8b5cf6'
    };

    var categoryChart, monthChart, deptChart, statusChart;

    if (typeof Chart !== 'undefined') {
        Chart.defaults.font.family = "'Segoe UI', system-ui, -apple-system, sans-serif";
        Chart.defaults.font.size = 12;
        Chart.defaults.color = '#64748b';
        Chart.defaults.plugins.tooltip.backgroundColor = 'rgba(15, 23, 42, 0.92)';
        Chart.defaults.plugins.tooltip.padding = 12;
        Chart.defaults.plugins.tooltip.cornerRadius = 10;
        Chart.defaults.plugins.tooltip.titleFont = { weight: '600', size: 13 };
        Chart.defaults.animation.duration = 700;
        Chart.defaults.animation.easing = 'easeOutQuart';
    }

    var valueLabelPlugin = {
        id: 'valueLabels',
        afterDatasetsDraw: function (chart) {
            var types = ['bar', 'line'];
            if (types.indexOf(chart.config.type) === -1) return;
            var ctx = chart.ctx;
            chart.data.datasets.forEach(function (dataset, di) {
                var meta = chart.getDatasetMeta(di);
                if (meta.hidden) return;
                meta.data.forEach(function (el, index) {
                    var value = dataset.data[index];
                    if (value == null || value === 0) return;
                    var pos = el.tooltipPosition();
                    ctx.save();
                    ctx.font = '700 11px system-ui, sans-serif';
                    ctx.fillStyle = chart.config.type === 'line' ? '#059669' : '#334155';
                    ctx.textAlign = 'center';
                    ctx.textBaseline = 'bottom';
                    var y = chart.config.type === 'bar' ? pos.y - 6 : pos.y - 10;
                    ctx.fillText(value, pos.x, y);
                    ctx.restore();
                });
            });
        }
    };

    var doughnutSegmentPlugin = {
        id: 'doughnutSegmentLabels',
        afterDraw: function (chart) {
            if (chart.config.type !== 'doughnut') return;
            var ctx = chart.ctx;
            var dataset = chart.data.datasets[0];
            if (!dataset) return;
            var total = dataset.data.reduce(function (a, b) { return a + (b || 0); }, 0);
            if (!total) return;
            var meta = chart.getDatasetMeta(0);
            meta.data.forEach(function (arc, i) {
                var value = dataset.data[i];
                if (!value) return;
                var pct = Math.round(value / total * 100);
                if (pct < 6) return;
                var pos = arc.tooltipPosition();
                ctx.save();
                ctx.textAlign = 'center';
                ctx.textBaseline = 'middle';
                ctx.fillStyle = '#fff';
                ctx.font = '700 12px system-ui, sans-serif';
                ctx.fillText(String(value), pos.x, pos.y - 5);
                ctx.font = '600 10px system-ui, sans-serif';
                ctx.fillStyle = 'rgba(255,255,255,0.92)';
                ctx.fillText(pct + '%', pos.x, pos.y + 10);
                ctx.restore();
            });
        }
    };

    var centerTotalPlugin = {
        id: 'centerTotal',
        beforeDraw: function (chart) {
            if (chart.config.type !== 'doughnut') return;
            var dataset = chart.data.datasets[0];
            if (!dataset) return;
            var total = dataset.data.reduce(function (a, b) { return a + (b || 0); }, 0);
            var area = chart.chartArea;
            if (!area) return;
            var ctx = chart.ctx;
            var x = (area.left + area.right) / 2;
            var y = (area.top + area.bottom) / 2;
            ctx.save();
            ctx.textAlign = 'center';
            ctx.textBaseline = 'middle';
            ctx.fillStyle = document.body.classList.contains('dark-mode') ? '#f1f5f9' : '#0f172a';
            ctx.font = '800 1.55rem system-ui, sans-serif';
            ctx.fillText(String(total), x, y - 6);
            ctx.fillStyle = '#94a3b8';
            ctx.font = '600 0.68rem system-ui, sans-serif';
            ctx.fillText('รายการ', x, y + 16);
            ctx.restore();
        }
    };

    function fmtNum(n) {
        return Number(n || 0).toLocaleString('th-TH');
    }

    function escHtml(v) {
        return String(v == null ? '' : v)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    }

    function setElText(id, text) {
        var el = document.getElementById(id);
        if (el) el.textContent = text;
    }

    function fetchJson(url) {
        return fetch(url).then(function (r) {
            if (!r.ok) throw new Error('HTTP ' + r.status);
            return r.json();
        });
    }

    function showError(msg) {
        if (window.KzDialog) {
            window.KzDialog.error('เกิดข้อผิดพลาด', msg || 'ไม่สามารถโหลดข้อมูลได้');
        }
    }

    function baseChartOptions(extra) {
        var opts = {
            responsive: true,
            maintainAspectRatio: false,
            layout: { padding: { top: 16, right: 8, bottom: 4, left: 4 } },
            plugins: {
                legend: { display: false },
                tooltip: {
                    callbacks: {
                        label: function (ctx) {
                            var label = ctx.dataset.label || ctx.label || '';
                            var val = ctx.parsed.y != null ? ctx.parsed.y : ctx.parsed;
                            if (typeof val === 'object') val = ctx.raw;
                            return (label ? label + ': ' : '') + val;
                        }
                    }
                }
            }
        };
        if (extra) Object.keys(extra).forEach(function (k) { opts[k] = extra[k]; });
        return opts;
    }

    function renderTopSubmitters(list) {
        var ol = document.getElementById('kzDashTopSubmitters');
        if (!ol) return;
        if (!list || !list.length) {
            ol.innerHTML = '<li class="kz-adash-leaders-empty">ยังไม่มีข้อมูล</li>';
            return;
        }
        ol.innerHTML = list.map(function (u, i) {
            var initial = (u.name || '?').charAt(0).toUpperCase();
            var rank = i + 1;
            return '<li class="kz-adash-leader">' +
                '<span class="kz-adash-leader-rank">' + rank + '</span>' +
                '<span class="kz-adash-leader-avatar">' + escHtml(initial) + '</span>' +
                '<span class="kz-adash-leader-meta">' +
                    '<strong>' + escHtml(u.name) + '</strong>' +
                    '<em>' + escHtml(u.department || '—') + ' · ' + (u.submissions || 0) + ' งาน</em>' +
                '</span>' +
                '<span class="kz-adash-leader-pts">' + fmtNum(u.points) + '</span>' +
                '</li>';
        }).join('');
    }

    function renderStatusChart(data) {
        var canvas = document.getElementById('statusChart');
        if (!canvas || typeof Chart === 'undefined') return;
        var ctx = canvas.getContext('2d');
        if (statusChart) statusChart.destroy();

        statusChart = new Chart(ctx, {
            type: 'doughnut',
            data: {
                labels: ['รอ Admin', 'รอหัวหน้า', 'ส่งกลับ', 'อนุมัติ', 'ปฏิเสธ', 'นำไปใช้'],
                datasets: [{
                    data: [
                        data.pending_admin || 0,
                        data.pending_supervisor || 0,
                        data.pending_return || 0,
                        data.approved || 0,
                        data.rejected || 0,
                        data.implemented || 0
                    ],
                    backgroundColor: [
                        STATUS_COLORS.pending_admin,
                        STATUS_COLORS.pending_supervisor,
                        STATUS_COLORS.pending,
                        STATUS_COLORS.approved,
                        STATUS_COLORS.rejected,
                        STATUS_COLORS.implemented
                    ],
                    borderWidth: 3,
                    borderColor: '#fff',
                    hoverOffset: 8
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                cutout: '62%',
                plugins: {
                    legend: {
                        position: 'bottom',
                        labels: {
                            boxWidth: 10,
                            boxHeight: 10,
                            padding: 14,
                            font: { size: 11, weight: '600' },
                            usePointStyle: true,
                            pointStyle: 'circle'
                        }
                    },
                    tooltip: {
                        callbacks: {
                            label: function (ctx) {
                                var total = ctx.dataset.data.reduce(function (a, b) { return a + b; }, 0);
                                var pct = total ? Math.round(ctx.raw / total * 100) : 0;
                                return ctx.label + ': ' + ctx.raw + ' (' + pct + '%)';
                            }
                        }
                    }
                }
            },
            plugins: [centerTotalPlugin, doughnutSegmentPlugin]
        });
    }

    function renderDeptChart(depts) {
        var canvas = document.getElementById('deptChart');
        if (!canvas || typeof Chart === 'undefined') return;
        var ctx = canvas.getContext('2d');
        if (deptChart) deptChart.destroy();

        var labels = depts.map(function (d) { return d.name || 'ไม่ระบุ'; });
        var values = depts.map(function (d) { return d.count; });
        var colors = labels.map(function (_, i) { return PALETTE[i % PALETTE.length]; });

        deptChart = new Chart(ctx, {
            type: 'doughnut',
            data: {
                labels: labels,
                datasets: [{
                    data: values,
                    backgroundColor: colors,
                    borderWidth: 3,
                    borderColor: '#fff',
                    hoverOffset: 6
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                cutout: '58%',
                plugins: {
                    legend: {
                        position: 'bottom',
                        labels: {
                            boxWidth: 10,
                            padding: 10,
                            font: { size: 10, weight: '600' },
                            usePointStyle: true,
                            pointStyle: 'circle'
                        }
                    },
                    tooltip: {
                        callbacks: {
                            label: function (ctx) {
                                var total = ctx.dataset.data.reduce(function (a, b) { return a + b; }, 0);
                                var pct = total ? Math.round(ctx.raw / total * 100) : 0;
                                return ctx.label + ': ' + ctx.raw + ' (' + pct + '%)';
                            }
                        }
                    }
                }
            },
            plugins: [doughnutSegmentPlugin]
        });
    }

    function renderCategoryChart(categories) {
        var canvas = document.getElementById('categoryChart');
        if (!canvas || typeof Chart === 'undefined') return;
        var ctx = canvas.getContext('2d');
        if (categoryChart) categoryChart.destroy();

        var labels = categories.map(function (c) { return c.name; });
        var values = categories.map(function (c) { return c.count; });
        var colors = categories.map(function (c, i) { return c.color || PALETTE[i % PALETTE.length]; });

        categoryChart = new Chart(ctx, {
            type: 'bar',
            data: {
                labels: labels,
                datasets: [{
                    label: 'ไอเดีย',
                    data: values,
                    backgroundColor: colors.map(function (c) { return c + 'cc'; }),
                    borderColor: colors,
                    borderWidth: 1,
                    borderRadius: 6,
                    borderSkipped: false,
                    maxBarThickness: 14
                }]
            },
            options: baseChartOptions({
                indexAxis: 'y',
                scales: {
                    x: {
                        beginAtZero: true,
                        grid: { color: 'rgba(148, 163, 184, 0.15)', drawBorder: false },
                        ticks: { precision: 0, font: { size: 10 } }
                    },
                    y: {
                        grid: { display: false },
                        ticks: { font: { size: 10, weight: '600' }, color: '#475569' }
                    }
                },
                plugins: {
                    legend: { display: false },
                    tooltip: {
                        callbacks: {
                            label: function (ctx) { return ' ' + ctx.raw + ' ไอเดีย'; }
                        }
                    }
                }
            })
        });
    }

    function renderMonthChart(labels, counts) {
        var canvas = document.getElementById('monthChart');
        if (!canvas || typeof Chart === 'undefined') return;
        var ctx = canvas.getContext('2d');
        if (monthChart) monthChart.destroy();

        var gradient = ctx.createLinearGradient(0, 0, 0, 280);
        gradient.addColorStop(0, 'rgba(16, 185, 129, 0.35)');
        gradient.addColorStop(1, 'rgba(16, 185, 129, 0.02)');

        monthChart = new Chart(ctx, {
            type: 'line',
            data: {
                labels: labels,
                datasets: [{
                    label: 'ไอเดียที่ส่ง',
                    data: counts,
                    borderColor: '#059669',
                    backgroundColor: gradient,
                    pointBackgroundColor: '#fff',
                    pointBorderColor: '#059669',
                    pointBorderWidth: 3,
                    pointRadius: 6,
                    pointHoverRadius: 8,
                    fill: true,
                    tension: 0.38,
                    borderWidth: 3
                }]
            },
            options: baseChartOptions({
                scales: {
                    x: {
                        grid: { display: false },
                        ticks: { font: { size: 11, weight: '600' }, color: '#475569' }
                    },
                    y: {
                        beginAtZero: true,
                        grid: { color: 'rgba(148, 163, 184, 0.18)', drawBorder: false },
                        ticks: { precision: 0, font: { size: 11 } }
                    }
                },
                plugins: {
                    legend: { display: false },
                    tooltip: {
                        callbacks: {
                            label: function (ctx) { return ' ' + ctx.raw + ' รายการ'; }
                        }
                    }
                }
            }),
            plugins: [valueLabelPlugin]
        });
    }

    async function loadStats(opts) {
        opts = opts || {};
        if (!opts.statsUrl) return null;
        if (!document.getElementById('monthChart')) return null;

        try {
            var data = await fetchJson(opts.statsUrl);
            if (!data.success) {
                showError(data.message || 'โหลดสถิติไม่สำเร็จ');
                return null;
            }

            var pendingKpiField = opts.pendingKpiField || 'pending';
            var chipPendingField = opts.chipPendingField || 'pending';
            var pendingKpiVal = data[pendingKpiField];
            if (pendingKpiVal == null) pendingKpiVal = data.pending || 0;
            var chipPendingVal = data[chipPendingField];
            if (chipPendingVal == null) chipPendingVal = data.pending || 0;

            setElText('execEmployees', fmtNum(data.total_employees));
            setElText('execIdeas', fmtNum(data.total));
            setElText('execQuickWins', fmtNum(data.quick_wins));
            setElText('execParticipation', data.participation_rate + '%');
            setElText('statPending', fmtNum(pendingKpiVal));
            setElText('statApproved', fmtNum(data.approved));
            setElText('statImplemented', fmtNum(data.implemented));
            setElText('statPoints', fmtNum(data.total_points));
            setElText('chipPending', fmtNum(chipPendingVal));
            setElText('chipApproved', fmtNum(data.approved));
            setElText('chipRejected', fmtNum(data.rejected));
            setElText('chipImplemented', fmtNum(data.implemented));

            renderTopSubmitters(data.top_submitters || []);

            var monthTotal = (data.month_counts || []).reduce(function (a, b) { return a + b; }, 0);
            setElText('monthChartTotal', fmtNum(monthTotal) + ' รายการ');

            if (typeof Chart !== 'undefined') {
                renderStatusChart(data);
                renderDeptChart(data.departments || []);
                renderCategoryChart(data.categories || []);
                renderMonthChart(data.month_labels || [], data.month_counts || []);
            }

            if (typeof opts.onLoaded === 'function') opts.onLoaded(data);
            return data;
        } catch (err) {
            showError('โหลดสถิติไม่สำเร็จ กรุณารีเฟรชหน้า');
            return null;
        }
    }

    document.addEventListener('DOMContentLoaded', function () {
        var el = document.getElementById('kzDashData');
        if (!el || el.dataset.autoLoad !== '1') return;
        loadStats({
            statsUrl: el.dataset.statsUrl,
            pendingKpiField: 'pending',
            chipPendingField: 'pending'
        });
    });

    global.KaizenDashboard = { loadStats: loadStats };
})(window);
