/**
 * Kaizen Admin Analytics — Power BI style cross-filter dashboard.
 */
(function (global) {
    'use strict';

    var PALETTE = [
        '#10b981', '#6366f1', '#8b5cf6', '#f59e0b', '#3b82f6',
        '#ec4899', '#14b8a6', '#f97316', '#64748b', '#ef4444'
    ];

    var STATUS_COLORS = {
        pending: '#94a3b8',
        pending_supervisor: '#3b82f6',
        pending_admin: '#f59e0b',
        approved: '#10b981',
        rejected: '#ef4444',
        implemented: '#8b5cf6'
    };

    var STATUS_LABELS = {
        pending_admin: 'รอ Admin',
        pending_supervisor: 'รอหัวหน้า',
        pending: 'ส่งกลับ',
        approved: 'อนุมัติ',
        rejected: 'ปฏิเสธ',
        implemented: 'นำไปใช้',
        __pending__: 'รอดำเนินการ'
    };

    var STATUS_ORDER = [
        'pending_admin', 'pending_supervisor', 'pending',
        'approved', 'rejected', 'implemented'
    ];

    var JOB_LEVEL_LABELS = {};

    function personalClassLabel(key) {
        return JOB_LEVEL_LABELS[key] || key || 'ไม่ระบุ';
    }

    function sortPersonalClasses(keys) {
        return keys.slice().sort(function (a, b) {
            var na = parseInt(String(a).replace(/\D/g, ''), 10);
            var nb = parseInt(String(b).replace(/\D/g, ''), 10);
            if (!isNaN(na) && !isNaN(nb) && na !== nb) return na - nb;
            return String(a).localeCompare(String(b), 'th');
        });
    }

    var SLICE_LABELS = {
        status: 'สถานะ',
        department: 'แผนก',
        job_level: 'Personal Class',
        category_id: 'หมวด',
        user_id: 'ผู้ส่ง',
        month: 'เดือน',
        benefit_topic: 'ผลประโยชน์',
        waste_type: 'Waste',
        location: 'สถานที่'
    };

    var charts = {};
    var allRecords = [];
    var availableMonths = [];
    var monthTrendKeys = [];
    var monthTrendLabels = [];
    var monthTrendCounts = [];
    var selectedMonth = '';
    var trendSpan = 'week';
    var crossFilters = {};
    var reportDim = 'overview';
    var analyticsUrl = '';
    var analyticsMode = 'admin';
    var totalEmployees = 0;
    var chartTab = 'trend';
    var onSummaryUpdate = null;
    var benefitMeta = [];
    var wasteMeta = [];
    var loadSeq = 0;

    var PENDING_STATUSES = ['pending_admin', 'pending_supervisor', 'pending'];

    if (typeof Chart !== 'undefined') {
        Chart.defaults.font.family = "'Prompt', 'Segoe UI', system-ui, sans-serif";
        Chart.defaults.font.size = 12;
        Chart.defaults.color = '#64748b';
        Chart.defaults.plugins.tooltip.backgroundColor = 'rgba(15, 23, 42, 0.92)';
        Chart.defaults.plugins.tooltip.padding = 12;
        Chart.defaults.plugins.tooltip.cornerRadius = 10;
        Chart.defaults.animation.duration = 500;
    }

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
            ctx.font = '800 1.45rem system-ui, sans-serif';
            ctx.fillText(String(total), x, y - 6);
            ctx.fillStyle = document.body.classList.contains('dark-mode') ? '#94a3b8' : '#64748b';
            ctx.font = '600 0.68rem system-ui, sans-serif';
            ctx.fillText('รายการ', x, y + 16);
            ctx.restore();
        }
    };

    var arcSliceLabelPlugin = {
        id: 'arcSliceLabel',
        afterDatasetsDraw: function (chart) {
            if (chart.config.type !== 'doughnut') return;
            var meta = chart.getDatasetMeta(0);
            if (!meta || !meta.data.length) return;
            var data = chart.data.datasets[0].data;
            var total = data.reduce(function (a, b) { return a + (b || 0); }, 0);
            if (!total) return;
            var ctx = chart.ctx;
            ctx.save();
            ctx.textAlign = 'center';
            ctx.textBaseline = 'middle';
            ctx.font = '700 10px Prompt, system-ui, sans-serif';
            meta.data.forEach(function (arc, i) {
                var value = data[i];
                if (!value) return;
                var pct = value / total;
                if (pct < 0.07) return;
                var pos = arc.tooltipPosition();
                ctx.fillStyle = 'rgba(255,255,255,0.95)';
                ctx.shadowColor = 'rgba(15,23,42,0.35)';
                ctx.shadowBlur = 4;
                ctx.fillText(Math.round(pct * 100) + '%', pos.x, pos.y);
                ctx.shadowBlur = 0;
            });
            ctx.restore();
        }
    };

    var barEndLabelPlugin = {
        id: 'barEndLabel',
        afterDatasetsDraw: function (chart) {
            if (chart.config.type !== 'bar') return;
            var meta = chart.getDatasetMeta(0);
            if (!meta) return;
            var data = chart.data.datasets[0].data;
            var ctx = chart.ctx;
            var isHorizontal = chart.options.indexAxis === 'y';
            ctx.save();
            ctx.fillStyle = document.body.classList.contains('dark-mode') ? '#cbd5e1' : '#475569';
            ctx.font = '700 10px Prompt, system-ui, sans-serif';
            ctx.textBaseline = 'middle';
            meta.data.forEach(function (bar, i) {
                var value = data[i];
                if (value == null || value === 0) return;
                var label = fmtNum(value);
                if (isHorizontal) {
                    ctx.textAlign = 'left';
                    ctx.fillText(label, bar.x + 6, bar.y);
                } else {
                    ctx.textAlign = 'center';
                    ctx.fillText(label, bar.x, bar.y - 6);
                }
            });
            ctx.restore();
        }
    };

    var linePointLabelPlugin = {
        id: 'linePointLabel',
        afterDatasetsDraw: function (chart) {
            if (chart.config.type !== 'line') return;
            var meta = chart.getDatasetMeta(0);
            if (!meta) return;
            var data = chart.data.datasets[0].data;
            var ctx = chart.ctx;
            ctx.save();
            ctx.fillStyle = document.body.classList.contains('dark-mode') ? '#6ee7b7' : '#047857';
            ctx.font = '700 10px Prompt, system-ui, sans-serif';
            ctx.textAlign = 'center';
            ctx.textBaseline = 'bottom';
            meta.data.forEach(function (pt, i) {
                var value = data[i];
                if (value == null || value === 0) return;
                ctx.fillText(fmtNum(value), pt.x, pt.y - 10);
            });
            ctx.restore();
        }
    };

    var DOUGHNUT_PLUGINS = [centerTotalPlugin, arcSliceLabelPlugin];
    var BAR_PLUGINS = [barEndLabelPlugin];
    var LINE_PLUGINS = [linePointLabelPlugin];

    function chartScaleColors() {
        return {
            tick: document.body.classList.contains('dark-mode') ? '#94a3b8' : '#64748b',
            grid: document.body.classList.contains('dark-mode') ? 'rgba(148,163,184,0.12)' : 'rgba(148,163,184,0.15)'
        };
    }

    function shortenChartLabel(text, maxLen) {
        text = String(text == null ? '' : text);
        maxLen = maxLen || 24;
        return text.length > maxLen ? text.slice(0, maxLen - 1) + '…' : text;
    }

    function sumValues(arr) {
        return arr.reduce(function (a, b) { return a + (b || 0); }, 0);
    }

    function pctText(value, total) {
        if (!total) return '0%';
        return Math.round((value / total) * 100) + '%';
    }

    function legendWithStats(opts) {
        opts = opts || {};
        var fontSize = opts.fontSize || 10;
        var maxLabel = opts.maxLabel || 24;
        return {
            position: 'bottom',
            labels: {
                boxWidth: 10,
                padding: opts.padding || 10,
                font: { size: fontSize, weight: '600' },
                usePointStyle: true,
                color: chartScaleColors().tick,
                generateLabels: function (chart) {
                    var ds = chart.data.datasets[0];
                    var total = sumValues(ds.data);
                    return chart.data.labels.map(function (label, i) {
                        var value = ds.data[i] || 0;
                        return {
                            text: shortenChartLabel(label, maxLabel) + ' · ' + fmtNum(value) + ' (' + pctText(value, total) + ')',
                            fillStyle: Array.isArray(ds.backgroundColor) ? ds.backgroundColor[i] : ds.backgroundColor,
                            strokeStyle: 'transparent',
                            lineWidth: 0,
                            hidden: false,
                            index: i
                        };
                    });
                }
            }
        };
    }

    function doughnutTooltip() {
        return {
            callbacks: {
                label: function (ctx) {
                    var total = sumValues(ctx.dataset.data);
                    var value = ctx.raw || 0;
                    return ' ' + ctx.label + ': ' + fmtNum(value) + ' (' + pctText(value, total) + ')';
                }
            }
        };
    }

    function emptyDoughnutData(message) {
        message = message || 'ไม่มีข้อมูล';
        return {
            labels: [message],
            values: [1],
            colors: ['#e2e8f0'],
            meta: [null],
            isEmpty: true
        };
    }

    function fmtNum(n) {
        return Number(n || 0).toLocaleString('th-TH');
    }

    function fmtBaht(n) {
        return Number(n || 0).toLocaleString('th-TH', { maximumFractionDigits: 0 });
    }

    function benefitLabel(key) {
        for (var i = 0; i < benefitMeta.length; i++) {
            if (benefitMeta[i].key === key) return benefitMeta[i].label_th;
        }
        return key || 'ไม่ระบุ';
    }

    function wasteLabel(key) {
        for (var i = 0; i < wasteMeta.length; i++) {
            if (wasteMeta[i].key === key) return wasteMeta[i].label + ' (' + wasteMeta[i].label_th + ')';
        }
        return key || 'ไม่ระบุ';
    }

    function escHtml(v) {
        return String(v == null ? '' : v)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    }

    function meterCell(label, pct) {
        var width = Math.max(0, Math.min(100, Number(pct) || 0));
        return '<span class="kz-rpt-meter-wrap">' +
            '<span class="kz-rpt-meter"><i style="width:' + width + '%"></i></span>' +
            '<em>' + escHtml(String(label)) + '</em></span>';
    }

    function setText(id, text) {
        var el = document.getElementById(id);
        if (el) el.textContent = text;
    }

    function monthLabel(key) {
        if (!key) return 'ทั้งหมด';
        var parts = key.split('-');
        if (parts.length !== 2) return key;
        var d = new Date(parseInt(parts[0], 10), parseInt(parts[1], 10) - 1, 1);
        return d.toLocaleDateString('th-TH', { month: 'short', year: 'numeric' });
    }

    function destroyChart(key) {
        if (charts[key]) {
            charts[key].destroy();
            charts[key] = null;
        }
    }

    function matchesFilters(rec, ignoreKey) {
        return Object.keys(crossFilters).every(function (key) {
            if (key.endsWith('__label')) return true;
            if (ignoreKey && key === ignoreKey) return true;
            var val = crossFilters[key];
            if (val == null || val === '') return true;
            if (key === 'category_id') return String(rec.category_id) === String(val);
            if (key === 'user_id') return String(rec.user_id) === String(val);
            if (key === 'status' && val === '__pending__') {
                return PENDING_STATUSES.indexOf(rec.status) !== -1;
            }
            if (key === 'benefit_topic') {
                return (rec.benefit_topics || []).indexOf(val) !== -1;
            }
            if (key === 'waste_type') {
                return (rec.waste_types || []).indexOf(val) !== -1;
            }
            return rec[key] === val;
        });
    }

    function filteredRecords(ignoreKey) {
        return allRecords.filter(function (rec) {
            return matchesFilters(rec, ignoreKey);
        });
    }

    function computeSummary(records) {
        var summary = {
            total: records.length,
            pending_admin: 0,
            pending_supervisor: 0,
            pending_return: 0,
            approved: 0,
            rejected: 0,
            implemented: 0,
            total_points: 0,
            quick_wins: 0,
            submitters: {},
            time_hours_month: 0,
            cost_baht_year: 0,
            people_impact: 0
        };
        records.forEach(function (r) {
            if (r.status === 'pending_admin') summary.pending_admin++;
            else if (r.status === 'pending_supervisor') summary.pending_supervisor++;
            else if (r.status === 'pending') summary.pending_return++;
            else if (r.status === 'approved') summary.approved++;
            else if (r.status === 'rejected') summary.rejected++;
            else if (r.status === 'implemented') summary.implemented++;
            summary.total_points += r.points || 0;
            if (r.status === 'approved' && (r.points || 0) >= 70) summary.quick_wins++;
            if (r.user_id) summary.submitters[r.user_id] = true;
            summary.time_hours_month += r.time_hours_month || 0;
            summary.cost_baht_year += r.cost_baht_year || 0;
            summary.people_impact += r.people_impact || 0;
        });
        summary.pending = summary.pending_admin + summary.pending_supervisor + summary.pending_return;
        summary.participation_rate = Object.keys(summary.submitters).length;
        return summary;
    }

    function buildStatsPayload(summary, records) {
        var deptMap = {};
        var catMap = {};
        records.forEach(function (r) {
            deptMap[r.department] = (deptMap[r.department] || 0) + 1;
            var ck = String(r.category_id || '0');
            if (!catMap[ck]) {
                catMap[ck] = { id: r.category_id, name: r.category_name, color: r.category_color, count: 0 };
            }
            catMap[ck].count++;
        });
        return {
            total: summary.total,
            pending: summary.pending,
            pending_admin: summary.pending_admin,
            pending_supervisor: summary.pending_supervisor,
            pending_return: summary.pending_return,
            approved: summary.approved,
            rejected: summary.rejected,
            implemented: summary.implemented,
            total_points: summary.total_points,
            quick_wins: summary.quick_wins,
            participation_rate: summary.participation_rate,
            total_employees: totalEmployees,
            departments: Object.keys(deptMap).map(function (name) {
                return { name: name, count: deptMap[name] };
            }).sort(function (a, b) { return b.count - a.count; }),
            categories: Object.keys(catMap).map(function (k) { return catMap[k]; })
                .sort(function (a, b) { return b.count - a.count; })
        };
    }

    function toggleFilter(key, value, label) {
        if (crossFilters[key] === value) {
            delete crossFilters[key];
        } else {
            crossFilters[key] = value;
            crossFilters[key + '__label'] = label || value;
        }
        renderAll();
        syncQueueFilters();
    }

    function clearFilters() {
        crossFilters = {};
        renderAll();
        syncQueueFilters();
    }

    function syncQueueFilters() {
        if (analyticsMode !== 'admin') return;
        if (typeof global.dispatchEvent === 'function') {
            global.dispatchEvent(new CustomEvent('kz-analytics-filter', {
                detail: {
                    department: crossFilters.department || '',
                    status: crossFilters.status || '',
                    category_id: crossFilters.category_id || '',
                    user_q: crossFilters.user_id ? (crossFilters.user_id__label || '') : ''
                }
            }));
        }
    }

    function renderSlicers() {
        var wrap = document.getElementById('kzAnalyticsSlicers');
        var chips = document.getElementById('kzAnalyticsSlicerChips');
        if (!wrap || !chips) return;
        var keys = Object.keys(crossFilters).filter(function (k) { return !k.endsWith('__label'); });
        if (!keys.length) {
            wrap.hidden = true;
            chips.innerHTML = '';
            return;
        }
        wrap.hidden = false;
        chips.innerHTML = keys.map(function (key) {
            var label = crossFilters[key + '__label'] || crossFilters[key];
            return '<button type="button" class="kz-analytics-slicer" data-key="' + escHtml(key) + '">' +
                escHtml(SLICE_LABELS[key] || key) + ': ' + escHtml(label) +
                ' <i class="fas fa-times"></i></button>';
        }).join('');
        chips.querySelectorAll('.kz-analytics-slicer').forEach(function (btn) {
            btn.addEventListener('click', function () {
                var key = btn.getAttribute('data-key');
                delete crossFilters[key];
                delete crossFilters[key + '__label'];
                renderAll();
                syncQueueFilters();
            });
        });
    }

    function highlightSelection(chart, selectedIndex) {
        if (!chart || !chart.data.datasets[0]) return;
        var ds = chart.data.datasets[0];
        var base = ds.backgroundColor;
        if (!Array.isArray(base)) return;
        ds.backgroundColor = base.map(function (c, i) {
            if (selectedIndex == null) return c;
            return i === selectedIndex ? c : (typeof c === 'string' ? c.replace(/cc$/, '44') : c);
        });
        chart.update('none');
    }

    function chartClickSlice(chartKey, filterKey, labels, values, metaKey) {
        return function (evt, elements) {
            if (!elements.length) return;
            var idx = elements[0].index;
            var value = metaKey ? values[idx] : labels[idx];
            var label = labels[idx];
            toggleFilter(filterKey, value, label);
        };
    }

    function chartBorderColor() {
        return document.body.classList.contains('dark-mode') ? '#1e293b' : '#fff';
    }

    function renderStatusChart(records) {
        var canvas = document.getElementById('statusChart');
        if (!canvas || typeof Chart === 'undefined') return;
        destroyChart('status');
        var pairs = STATUS_ORDER.map(function (st) {
            return {
                key: st,
                label: STATUS_LABELS[st],
                count: records.filter(function (r) { return r.status === st; }).length,
                color: STATUS_COLORS[st]
            };
        }).filter(function (p) { return p.count > 0; });

        var isEmpty = !pairs.length;
        if (isEmpty) {
            var empty = emptyDoughnutData();
            pairs = [{ key: null, label: empty.labels[0], count: 0, color: empty.colors[0] }];
        }

        var labels = pairs.map(function (p) { return p.label; });
        var data = isEmpty ? [0] : pairs.map(function (p) { return p.count; });
        var metaKeys = pairs.map(function (p) { return p.key; });
        var colors = pairs.map(function (p) { return p.color; });
        var selectedIdx = crossFilters.status
            ? metaKeys.indexOf(crossFilters.status)
            : -1;

        charts.status = new Chart(canvas.getContext('2d'), {
            type: 'doughnut',
            data: {
                labels: labels,
                datasets: [{
                    data: data,
                    backgroundColor: colors.map(function (c, i) {
                        if (isEmpty) return '#e2e8f0';
                        if (selectedIdx >= 0 && i !== selectedIdx) return c + '55';
                        return c;
                    }),
                    borderWidth: 3,
                    borderColor: chartBorderColor(),
                    hoverOffset: 8
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                cutout: '58%',
                onClick: isEmpty ? undefined : chartClickSlice('status', 'status', labels, metaKeys, true),
                plugins: {
                    legend: isEmpty ? { display: false } : legendWithStats({ fontSize: 9, padding: 8, maxLabel: 18 }),
                    tooltip: isEmpty ? { enabled: false } : doughnutTooltip()
                }
            },
            plugins: isEmpty ? [centerTotalPlugin] : DOUGHNUT_PLUGINS
        });
    }

    function renderDeptChart(records) {
        var canvas = document.getElementById('deptChart');
        if (!canvas || typeof Chart === 'undefined') return;
        destroyChart('dept');
        var map = {};
        records.forEach(function (r) {
            map[r.department] = (map[r.department] || 0) + 1;
        });
        var entries = Object.keys(map).map(function (k) {
            return { name: k, count: map[k] };
        }).sort(function (a, b) { return b.count - a.count; }).slice(0, 8)
            .filter(function (e) { return e.count > 0; });

        var isEmpty = !entries.length;
        var labels = isEmpty ? ['ไม่มีข้อมูล'] : entries.map(function (e) { return e.name; });
        var values = isEmpty ? [0] : entries.map(function (e) { return e.count; });
        var colors = isEmpty
            ? ['#e2e8f0']
            : labels.map(function (_, i) { return PALETTE[i % PALETTE.length]; });

        charts.dept = new Chart(canvas.getContext('2d'), {
            type: 'doughnut',
            data: {
                labels: labels,
                datasets: [{
                    data: values,
                    backgroundColor: colors.map(function (c, i) {
                        if (isEmpty) return '#e2e8f0';
                        if (!crossFilters.department) return c;
                        return labels[i] === crossFilters.department ? c : c + '44';
                    }),
                    borderWidth: 3,
                    borderColor: chartBorderColor()
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                cutout: '58%',
                onClick: isEmpty ? undefined : chartClickSlice('dept', 'department', labels, labels, false),
                plugins: {
                    legend: isEmpty ? { display: false } : legendWithStats({ fontSize: 9, padding: 8, maxLabel: 20 }),
                    tooltip: isEmpty ? { enabled: false } : doughnutTooltip()
                }
            },
            plugins: DOUGHNUT_PLUGINS
        });
    }

    function renderJobLevelChart(records) {
        var canvas = document.getElementById('jobLevelChart');
        if (!canvas || typeof Chart === 'undefined') return;
        destroyChart('jobLevel');
        var map = {};
        records.forEach(function (r) {
            var pc = r.personal_class || r.job_level || 'ไม่ระบุ';
            map[pc] = (map[pc] || 0) + 1;
        });
        var keys = sortPersonalClasses(Object.keys(map));
        var labels = keys.map(personalClassLabel);
        var values = keys.map(function (k) { return map[k]; });
        var colors = keys.map(function (_, i) { return PALETTE[i % PALETTE.length]; });

        charts.jobLevel = new Chart(canvas.getContext('2d'), {
            type: 'bar',
            data: {
                labels: labels,
                datasets: [{
                    label: 'จำนวนงาน',
                    data: values,
                    backgroundColor: colors.map(function (c, i) {
                        if (!crossFilters.job_level) return c + 'cc';
                        return keys[i] === crossFilters.job_level ? c + 'cc' : c + '33';
                    }),
                    borderColor: colors,
                    borderWidth: 1,
                    borderRadius: 8,
                    maxBarThickness: 22
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                indexAxis: 'y',
                layout: { padding: { right: 28 } },
                onClick: chartClickSlice('jobLevel', 'job_level', labels, keys, true),
                plugins: {
                    legend: { display: false },
                    tooltip: {
                        callbacks: {
                            label: function (ctx) {
                                return ' ' + ctx.label + ': ' + fmtNum(ctx.raw) + ' งาน';
                            }
                        }
                    }
                },
                scales: {
                    x: {
                        beginAtZero: true,
                        title: { display: true, text: 'จำนวน (งาน)', font: { size: 10, weight: '700' }, color: chartScaleColors().tick },
                        grid: { color: chartScaleColors().grid },
                        ticks: { precision: 0, color: chartScaleColors().tick, font: { size: 10, weight: '600' } }
                    },
                    y: {
                        grid: { display: false },
                        ticks: { font: { size: 10, weight: '700' }, color: chartScaleColors().tick, autoSkip: false }
                    }
                }
            },
            plugins: BAR_PLUGINS
        });
    }

    function renderCategoryChart(records) {
        var canvas = document.getElementById('categoryChart');
        if (!canvas || typeof Chart === 'undefined') return;
        destroyChart('category');
        var map = {};
        records.forEach(function (r) {
            var k = String(r.category_id || '0');
            if (!map[k]) {
                map[k] = { id: r.category_id, name: r.category_name, color: r.category_color, count: 0 };
            }
            map[k].count++;
        });
        var items = Object.keys(map).map(function (k) { return map[k]; })
            .sort(function (a, b) { return b.count - a.count; });
        var labels = items.map(function (c) { return c.name; });
        var ids = items.map(function (c) { return c.id; });
        var values = items.map(function (c) { return c.count; });
        var colors = items.map(function (c, i) { return c.color || PALETTE[i % PALETTE.length]; });

        charts.category = new Chart(canvas.getContext('2d'), {
            type: 'bar',
            data: {
                labels: labels,
                datasets: [{
                    label: 'จำนวนงาน',
                    data: values,
                    backgroundColor: colors.map(function (c, i) {
                        if (!crossFilters.category_id) return c + 'cc';
                        return String(ids[i]) === String(crossFilters.category_id) ? c + 'cc' : c + '33';
                    }),
                    borderColor: colors,
                    borderWidth: 1,
                    borderRadius: 8,
                    maxBarThickness: 18
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                indexAxis: 'y',
                layout: { padding: { right: 32 } },
                onClick: chartClickSlice('category', 'category_id', labels, ids, true),
                plugins: {
                    legend: { display: false },
                    tooltip: {
                        callbacks: {
                            label: function (ctx) {
                                return ' ' + ctx.label + ': ' + fmtNum(ctx.raw) + ' งาน';
                            }
                        }
                    }
                },
                scales: {
                    x: {
                        beginAtZero: true,
                        title: { display: true, text: 'จำนวน (งาน)', font: { size: 10, weight: '700' }, color: chartScaleColors().tick },
                        grid: { color: chartScaleColors().grid },
                        ticks: { precision: 0, color: chartScaleColors().tick, font: { size: 10, weight: '600' } }
                    },
                    y: {
                        grid: { display: false },
                        ticks: { font: { size: 10, weight: '700' }, color: chartScaleColors().tick, autoSkip: false }
                    }
                }
            },
            plugins: BAR_PLUGINS
        });
    }

    function renderKeyedBarChart(chartId, canvasId, records, getKeys, labelFn, filterKey) {
        var canvas = document.getElementById(canvasId);
        if (!canvas || typeof Chart === 'undefined') return;
        destroyChart(chartId);
        var map = {};
        records.forEach(function (r) {
            (getKeys(r) || []).forEach(function (k) {
                if (!k) return;
                map[k] = (map[k] || 0) + 1;
            });
        });
        var keys = Object.keys(map).sort(function (a, b) { return map[b] - map[a]; }).slice(0, 10);
        var labels = keys.map(labelFn);
        var values = keys.map(function (k) { return map[k]; });
        var colors = keys.map(function (_, i) { return PALETTE[i % PALETTE.length]; });
        var selected = crossFilters[filterKey];

        charts[chartId] = new Chart(canvas.getContext('2d'), {
            type: 'bar',
            data: {
                labels: labels.length ? labels : ['ไม่มีข้อมูล'],
                datasets: [{
                    label: 'จำนวนงาน',
                    data: values.length ? values : [0],
                    backgroundColor: (values.length ? colors : ['#e2e8f0']).map(function (c, i) {
                        if (!selected) return c + 'cc';
                        return keys[i] === selected ? c + 'cc' : c + '33';
                    }),
                    borderColor: values.length ? colors : ['#cbd5e1'],
                    borderWidth: 1,
                    borderRadius: 8,
                    maxBarThickness: 18
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                indexAxis: 'y',
                layout: { padding: { right: 32 } },
                onClick: keys.length ? chartClickSlice(chartId, filterKey, labels, keys, true) : undefined,
                plugins: {
                    legend: { display: false },
                    tooltip: {
                        callbacks: {
                            label: function (ctx) {
                                return ' ' + ctx.label + ': ' + fmtNum(ctx.raw) + ' งาน';
                            }
                        }
                    }
                },
                scales: {
                    x: {
                        beginAtZero: true,
                        title: { display: true, text: 'จำนวน (งาน)', font: { size: 10, weight: '700' }, color: chartScaleColors().tick },
                        grid: { color: chartScaleColors().grid },
                        ticks: { precision: 0, color: chartScaleColors().tick, font: { size: 10, weight: '600' } }
                    },
                    y: {
                        grid: { display: false },
                        ticks: { font: { size: 10, weight: '700' }, color: chartScaleColors().tick, autoSkip: false }
                    }
                }
            },
            plugins: BAR_PLUGINS
        });
    }

    function renderBenefitChart(records) {
        renderKeyedBarChart('benefit', 'benefitChart', records, function (r) {
            return r.benefit_topics;
        }, benefitLabel, 'benefit_topic');
    }

    function renderWasteChart(records) {
        renderKeyedBarChart('waste', 'wasteChart', records, function (r) {
            return r.waste_types;
        }, wasteLabel, 'waste_type');
    }

    function renderLocationChart(records) {
        renderKeyedBarChart('location', 'locationChart', records, function (r) {
            return [r.location || 'ไม่ระบุ'];
        }, function (k) { return k; }, 'location');
    }

    function pad2(n) { return String(n).padStart(2, '0'); }

    function isoDate(d) {
        return d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate());
    }

    function parseIso(value) {
        var parts = String(value || '').split('-');
        if (parts.length < 3) return null;
        var d = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
        return isNaN(d.getTime()) ? null : d;
    }

    function addDays(d, n) {
        var x = new Date(d.getFullYear(), d.getMonth(), d.getDate());
        x.setDate(x.getDate() + n);
        return x;
    }

    function startOfWeek(d) {
        var x = new Date(d.getFullYear(), d.getMonth(), d.getDate());
        x.setDate(x.getDate() - ((x.getDay() + 6) % 7));
        return x;
    }

    function trendAnchor() {
        if (selectedMonth && /^\d{4}-\d{2}$/.test(selectedMonth)) {
            var parts = selectedMonth.split('-');
            var year = Number(parts[0]);
            var month = Number(parts[1]) - 1;
            var today = new Date();
            if (today.getFullYear() === year && today.getMonth() === month) {
                return new Date(today.getFullYear(), today.getMonth(), today.getDate());
            }
            return new Date(year, month + 1, 0);
        }
        return new Date();
    }

    function countCreated(keyFn) {
        var map = {};
        allRecords.forEach(function (rec) {
            if (!rec.created_on) return;
            var key = keyFn(rec.created_on);
            if (!key) return;
            map[key] = (map[key] || 0) + 1;
        });
        return map;
    }

    function buildTrend(span) {
        var anchor = trendAnchor();
        var keys = [];
        var labels = [];
        var map = {};
        var title = 'แนวโน้มรายเดือน';
        var axis = 'เดือน';
        var hint = 'คลิกแท่งเพื่อเลือกเดือน';

        if (span === '7d' || span === '30d') {
            var days = span === '7d' ? 7 : 30;
            title = span === '7d' ? 'แนวโน้ม 7 วัน' : 'แนวโน้ม 30 วัน';
            axis = 'วัน';
            hint = 'จำนวนไอเดียในแต่ละวัน';
            map = countCreated(function (iso) { return iso; });
            for (var i = days - 1; i >= 0; i--) {
                var day = addDays(anchor, -i);
                keys.push(isoDate(day));
                labels.push(day.getDate() + '/' + (day.getMonth() + 1));
            }
        } else if (span === 'week') {
            title = 'แนวโน้มรายสัปดาห์';
            axis = 'สัปดาห์';
            hint = 'รวมไอเดียต่อสัปดาห์ 12 สัปดาห์ล่าสุด';
            map = countCreated(function (iso) {
                var d = parseIso(iso);
                return d ? isoDate(startOfWeek(d)) : '';
            });
            var weekStart = startOfWeek(anchor);
            for (var w = 11; w >= 0; w--) {
                var ws = addDays(weekStart, -7 * w);
                keys.push(isoDate(ws));
                labels.push(ws.getDate() + '/' + (ws.getMonth() + 1));
            }
        } else if (span === 'quarter') {
            title = 'แนวโน้มรายไตรมาส';
            axis = 'ไตรมาส';
            hint = 'รวมไอเดีย 4 ไตรมาสล่าสุด';
            map = countCreated(function (iso) {
                var d = parseIso(iso);
                if (!d) return '';
                return d.getFullYear() + '-Q' + (Math.floor(d.getMonth() / 3) + 1);
            });
            var qIndex = Math.floor(anchor.getMonth() / 3);
            var year = anchor.getFullYear();
            for (var qi = 3; qi >= 0; qi--) {
                var q = qIndex - qi;
                var y = year;
                while (q < 0) { q += 4; y -= 1; }
                keys.push(y + '-Q' + (q + 1));
                labels.push('Q' + (q + 1) + ' ' + String(y).slice(2));
            }
        } else if (span === 'year') {
            title = 'แนวโน้มรายปี';
            axis = 'ปี';
            hint = 'รวมไอเดียในแต่ละปี';
            map = countCreated(function (iso) { return String(iso).slice(0, 4); });
            var years = Object.keys(map).filter(Boolean).sort();
            var thisYear = String(anchor.getFullYear());
            if (years.indexOf(thisYear) < 0) years.push(thisYear);
            keys = years;
            labels = years.map(function (y) { return y; });
        } else {
            var hasDates = allRecords.some(function (rec) { return rec.created_on; });
            map = (!selectedMonth && hasDates)
                ? countCreated(function (iso) { return String(iso).slice(0, 7); })
                : {};
            if (selectedMonth || !hasDates) {
                monthTrendKeys.forEach(function (key, idx) {
                    map[key] = monthTrendCounts[idx] || 0;
                });
            }
            var end = new Date(anchor.getFullYear(), anchor.getMonth(), 1);
            for (var mi = 5; mi >= 0; mi--) {
                var md = new Date(end.getFullYear(), end.getMonth() - mi, 1);
                var mk = md.getFullYear() + '-' + pad2(md.getMonth() + 1);
                keys.push(mk);
                labels.push(monthLabel(mk));
            }
        }

        return {
            keys: keys,
            labels: labels,
            values: keys.map(function (key) { return map[key] || 0; }),
            title: title,
            axis: axis,
            hint: hint
        };
    }

    function renderMonthChart() {
        var canvas = document.getElementById('monthChart');
        if (!canvas || typeof Chart === 'undefined') return;
        destroyChart('month');

        var trend = buildTrend(trendSpan);
        var keys = trend.keys;
        var labels = trend.labels;
        var values = trend.values;
        var ctx = canvas.getContext('2d');
        var gradient = ctx.createLinearGradient(0, 0, 0, 220);
        gradient.addColorStop(0, '#34d399');
        gradient.addColorStop(1, '#059669');
        var scale = chartScaleColors();
        var dense = keys.length > 16;

        setText('monthChartTitle', trend.title);
        setText('monthChartHint', trend.hint);
        document.querySelectorAll('[data-trend]').forEach(function (btn) {
            var on = btn.getAttribute('data-trend') === trendSpan;
            btn.classList.toggle('active', on);
            btn.setAttribute('aria-selected', on ? 'true' : 'false');
        });

        charts.month = new Chart(ctx, {
            type: 'bar',
            data: {
                labels: labels,
                datasets: [{
                    label: 'ไอเดีย',
                    data: values,
                    backgroundColor: keys.map(function (key, i) {
                        if (!values[i]) return 'rgba(148, 163, 184, 0.22)';
                        if (trendSpan === 'month' && selectedMonth === key) return '#047857';
                        return gradient;
                    }),
                    borderRadius: 8,
                    borderSkipped: false,
                    maxBarThickness: dense ? 14 : 36
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                layout: { padding: { top: 18 } },
                onClick: trendSpan === 'month' ? function (evt, elements) {
                    if (!elements.length) return;
                    var month = keys[elements[0].index];
                    if (!/^\d{4}-\d{2}$/.test(month)) return;
                    selectedMonth = selectedMonth === month ? '' : month;
                    crossFilters = {};
                    var sel = document.getElementById('kzAnalyticsMonth');
                    if (sel) sel.value = selectedMonth;
                    loadData();
                } : undefined,
                plugins: {
                    legend: { display: false },
                    tooltip: {
                        callbacks: {
                            label: function (item) {
                                return ' ' + fmtNum(item.raw) + ' ไอเดีย';
                            }
                        }
                    }
                },
                scales: {
                    x: {
                        grid: { display: false },
                        ticks: {
                            color: scale.tick,
                            font: { size: dense ? 9 : 11, weight: '700' },
                            maxRotation: 0,
                            autoSkip: dense,
                            maxTicksLimit: dense ? 8 : 12
                        },
                        title: { display: true, text: trend.axis, font: { size: 10, weight: '700' }, color: scale.tick }
                    },
                    y: {
                        beginAtZero: true,
                        grace: '18%',
                        grid: { color: scale.grid },
                        ticks: { precision: 0, color: scale.tick, font: { size: 10, weight: '600' } },
                        title: { display: true, text: 'จำนวนไอเดีย', font: { size: 10, weight: '700' }, color: scale.tick }
                    }
                }
            },
            plugins: dense ? [] : BAR_PLUGINS
        });
        var total = values.reduce(function (a, b) { return a + b; }, 0);
        setText('monthChartTotal', fmtNum(total) + ' รายการ');
    }

    function renderTopSubmitters(records) {
        var ol = document.getElementById('kzDashTopSubmitters');
        if (!ol) return;
        var map = {};
        records.forEach(function (r) {
            if (!r.user_id) return;
            if (!map[r.user_id]) {
                map[r.user_id] = {
                    user_id: r.user_id,
                    name: r.user_name,
                    department: r.department,
                    points: 0,
                    submissions: 0
                };
            }
            map[r.user_id].points += r.points || 0;
            map[r.user_id].submissions++;
        });
        var list = Object.keys(map).map(function (k) { return map[k]; })
            .sort(function (a, b) { return b.points - a.points || b.submissions - a.submissions; })
            .slice(0, 6);
        if (!list.length) {
            ol.innerHTML = '<li class="kz-adash-leaders-empty kz-pdash-empty">ไม่มีข้อมูลในช่วงที่เลือก</li>';
            return;
        }
        ol.innerHTML = list.map(function (u, i) {
            var active = crossFilters.user_id && String(crossFilters.user_id) === String(u.user_id);
            return '<li class="kz-analytics-leader' + (active ? ' is-active' : '') + '" data-user-id="' + u.user_id + '" role="button" tabindex="0">' +
                '<span class="kz-adash-leader-rank">' + (i + 1) + '</span>' +
                '<span class="kz-adash-leader-avatar">' + escHtml((u.name || '?').charAt(0).toUpperCase()) + '</span>' +
                '<span class="kz-adash-leader-meta">' +
                    '<strong>' + escHtml(u.name) + '</strong>' +
                    '<em>' + escHtml(u.department || '—') + ' · ' + u.submissions + ' งาน</em>' +
                '</span>' +
                '<span class="kz-adash-leader-pts">' + fmtNum(u.points) + '</span>' +
                '</li>';
        }).join('');
        ol.querySelectorAll('.kz-analytics-leader').forEach(function (row) {
            row.addEventListener('keydown', function (e) {
                if (e.key !== 'Enter' && e.key !== ' ') return;
                e.preventDefault();
                row.click();
            });
            row.addEventListener('click', function () {
                var uid = parseInt(row.getAttribute('data-user-id'), 10);
                var name = row.querySelector('strong') ? row.querySelector('strong').textContent : '';
                toggleFilter('user_id', uid, name);
            });
        });
    }

    function renderReportTable(records) {
        var table = document.getElementById('kzAnalyticsReportTable');
        var titleEl = document.getElementById('kzAnalyticsReportTitle');
        var metaEl = document.getElementById('kzAnalyticsReportMeta');
        if (!table) return;
        var thead = table.querySelector('thead');
        var tbody = table.querySelector('tbody');
        var dim = reportDim;

        if (dim === 'overview') {
            if (titleEl) titleEl.innerHTML = '<i class="fas fa-th-large"></i> ภาพรวม';
            if (thead) thead.innerHTML = '<tr><th>ตัวชี้วัด</th><th>ค่า</th></tr>';
            var peopleCount = {};
            var deptCount = {};
            var levelCount = {};
            var approved = 0;
            var points = 0;
            records.forEach(function (r) {
                if (r.user_id) peopleCount[r.user_id] = true;
                deptCount[r.department] = true;
                levelCount[r.personal_class || r.job_level || 'ไม่ระบุ'] = true;
                if (r.status === 'approved' || r.status === 'implemented') approved++;
                points += r.points || 0;
            });
            var overviewRows = [
                ['ไอเดียทั้งหมด', fmtNum(records.length)],
                ['ผู้ส่ง (ไม่ซ้ำ)', fmtNum(Object.keys(peopleCount).length)],
                ['แผนกที่มีผลงาน', fmtNum(Object.keys(deptCount).length)],
                ['Personal Class', fmtNum(Object.keys(levelCount).length)],
                ['อนุมัติ / ใช้แล้ว', fmtNum(approved)],
                ['คะแนนรวม', fmtNum(points)]
            ];
            if (analyticsMode !== 'public') {
                var timeH = 0, costY = 0, peopleN = 0;
                records.forEach(function (r) {
                    timeH += r.time_hours_month || 0;
                    costY += r.cost_baht_year || 0;
                    peopleN += r.people_impact || 0;
                });
                overviewRows.push(['ประหยัดเวลา (ชม./เดือน)', fmtNum(Math.round(timeH))]);
                overviewRows.push(['ประหยัดต้นทุน (บาท/ปี)', fmtBaht(costY)]);
                overviewRows.push(['ผู้ได้รับประโยชน์ (คน)', fmtNum(peopleN)]);
            }
            if (analyticsMode === 'public' && totalEmployees) {
                var rate = (Object.keys(peopleCount).length / totalEmployees * 100).toFixed(1);
                overviewRows.splice(2, 0, ['Participation', rate + '%']);
            }
            tbody.innerHTML = overviewRows.map(function (row) {
                return '<tr><td>' + escHtml(row[0]) + '</td><td><strong>' + escHtml(row[1]) + '</strong></td></tr>';
            }).join('');
        } else if (dim === 'person') {
            if (titleEl) titleEl.innerHTML = '<i class="fas fa-user"></i> รายงานรายคน';
            var showImpact = analyticsMode !== 'public';
            if (thead) {
                thead.innerHTML = showImpact
                    ? '<tr><th>#</th><th>ชื่อ</th><th>แผนก</th><th>Personal Class</th><th>งาน</th><th>คะแนน</th><th>อนุมัติ</th><th>ชม./เดือน</th><th>บาท/ปี</th></tr>'
                    : '<tr><th>#</th><th>ชื่อ</th><th>แผนก</th><th>Personal Class</th><th>งาน</th><th>คะแนน</th><th>อนุมัติ</th></tr>';
            }
            var people = {};
            records.forEach(function (r) {
                if (!r.user_id) return;
                if (!people[r.user_id]) {
                    people[r.user_id] = {
                        name: r.user_name, department: r.department,
                        job_level: r.personal_class || r.job_level || 'ไม่ระบุ',
                        count: 0, points: 0, approved: 0, time: 0, cost: 0
                    };
                }
                people[r.user_id].count++;
                people[r.user_id].points += r.points || 0;
                people[r.user_id].time += r.time_hours_month || 0;
                people[r.user_id].cost += r.cost_baht_year || 0;
                if (r.status === 'approved' || r.status === 'implemented') people[r.user_id].approved++;
            });
            var rows = Object.keys(people).map(function (k) { return people[k]; })
                .sort(function (a, b) { return b.points - a.points || b.count - a.count; });
            tbody.innerHTML = rows.length ? rows.map(function (p, i) {
                var extra = showImpact
                    ? '</td><td>' + fmtNum(Math.round(p.time)) + '</td><td>' + fmtBaht(p.cost)
                    : '';
                return '<tr><td>' + (i + 1) + '</td><td>' + escHtml(p.name) + '</td><td>' + escHtml(p.department) +
                    '</td><td>' + escHtml(personalClassLabel(p.job_level)) + '</td><td>' + p.count +
                    '</td><td>' + fmtNum(p.points) + '</td><td>' + p.approved + extra + '</td></tr>';
            }).join('') : '<tr><td colspan="' + (showImpact ? 9 : 7) + '" class="kz-analytics-empty">ไม่มีข้อมูล</td></tr>';
        } else if (dim === 'job_level') {
            if (titleEl) titleEl.innerHTML = '<i class="fas fa-layer-group"></i> รายงาน Personal Class';
            if (thead) thead.innerHTML = '<tr><th>Personal Class</th><th>จำนวนงาน</th><th>คะแนนรวม</th><th>เฉลี่ย/งาน</th><th>อนุมัติ</th></tr>';
            var levels = {};
            records.forEach(function (r) {
                var pc = r.personal_class || r.job_level || 'ไม่ระบุ';
                if (!levels[pc]) levels[pc] = { count: 0, points: 0, approved: 0 };
                levels[pc].count++;
                levels[pc].points += r.points || 0;
                if (r.status === 'approved' || r.status === 'implemented') levels[pc].approved++;
            });
            var lrows = sortPersonalClasses(Object.keys(levels)).map(function (k) {
                return { key: k, data: levels[k] };
            });
            tbody.innerHTML = lrows.length ? lrows.map(function (row) {
                var avg = row.data.count ? Math.round(row.data.points / row.data.count) : 0;
                return '<tr><td>' + escHtml(personalClassLabel(row.key)) + '</td><td>' + row.data.count +
                    '</td><td>' + fmtNum(row.data.points) + '</td><td>' + avg + '</td><td>' + row.data.approved + '</td></tr>';
            }).join('') : '<tr><td colspan="5" class="kz-analytics-empty">ไม่มีข้อมูล</td></tr>';
        } else if (dim === 'department') {
            if (titleEl) titleEl.innerHTML = '<i class="fas fa-building"></i> รายงานแผนก';
            var showDeptImpact = analyticsMode !== 'public';
            if (thead) {
                thead.innerHTML = showDeptImpact
                    ? '<tr><th>แผนก</th><th>จำนวนงาน</th><th>ผู้ส่ง</th><th>คะแนนรวม</th><th>ชม./เดือน</th><th>บาท/ปี</th><th>Top ผู้ส่ง</th></tr>'
                    : '<tr><th>แผนก</th><th>จำนวนงาน</th><th>ผู้ส่ง</th><th>คะแนนรวม</th><th>Top ผู้ส่ง</th></tr>';
            }
            var depts = {};
            records.forEach(function (r) {
                if (!depts[r.department]) depts[r.department] = { count: 0, points: 0, time: 0, cost: 0, users: {} };
                depts[r.department].count++;
                depts[r.department].points += r.points || 0;
                depts[r.department].time += r.time_hours_month || 0;
                depts[r.department].cost += r.cost_baht_year || 0;
                if (r.user_id) {
                    if (!depts[r.department].users[r.user_id]) {
                        depts[r.department].users[r.user_id] = { name: r.user_name, points: 0 };
                    }
                    depts[r.department].users[r.user_id].points += r.points || 0;
                }
            });
            var drows = Object.keys(depts).map(function (k) { return { name: k, data: depts[k] }; })
                .sort(function (a, b) { return b.data.count - a.data.count; });
            tbody.innerHTML = drows.length ? drows.map(function (row) {
                var top = Object.keys(row.data.users).map(function (uid) { return row.data.users[uid]; })
                    .sort(function (a, b) { return b.points - a.points; })[0];
                var extra = showDeptImpact
                    ? '</td><td>' + fmtNum(Math.round(row.data.time)) + '</td><td>' + fmtBaht(row.data.cost)
                    : '';
                return '<tr><td>' + escHtml(row.name) + '</td><td>' + row.data.count + '</td><td>' +
                    Object.keys(row.data.users).length + '</td><td>' + fmtNum(row.data.points) + extra +
                    '</td><td>' + escHtml(top ? top.name : '—') + '</td></tr>';
            }).join('') : '<tr><td colspan="' + (showDeptImpact ? 7 : 5) + '" class="kz-analytics-empty">ไม่มีข้อมูล</td></tr>';
        } else if (dim === 'benefit') {
            if (titleEl) titleEl.innerHTML = '<i class="fas fa-chart-line"></i> รายงานผลประโยชน์';
            if (thead) thead.innerHTML = '<tr><th>หัวข้อ</th><th>จำนวนงาน</th><th>ชม./เดือน</th><th>บาท/ปี</th><th>ผู้ได้ประโยชน์</th></tr>';
            var byKey = {};
            (benefitMeta || []).forEach(function (m) {
                byKey[m.key] = { key: m.key, label: m.label_th, count: 0, time: 0, cost: 0, people: 0 };
            });
            records.forEach(function (r) {
                (r.benefit_topics || []).forEach(function (key) {
                    if (!byKey[key]) {
                        byKey[key] = { key: key, label: benefitLabel(key), count: 0, time: 0, cost: 0, people: 0 };
                    }
                    byKey[key].count++;
                });
                if (byKey.time_saving && (r.benefit_topics || []).indexOf('time_saving') >= 0) {
                    byKey.time_saving.time += r.time_hours_month || 0;
                }
                if (byKey.cost_saving && (r.benefit_topics || []).indexOf('cost_saving') >= 0) {
                    byKey.cost_saving.cost += r.cost_baht_year || 0;
                }
                if (byKey.people_impact && (r.benefit_topics || []).indexOf('people_impact') >= 0) {
                    byKey.people_impact.people += r.people_impact || 0;
                }
            });
            var brows = Object.keys(byKey).map(function (k) { return byKey[k]; })
                .filter(function (row) { return row.count > 0; })
                .sort(function (a, b) { return b.count - a.count; });
            var maxB = brows.reduce(function (m, row) { return Math.max(m, row.count); }, 0) || 1;
            tbody.innerHTML = brows.length ? brows.map(function (row) {
                var pct = Math.round(row.count / maxB * 100);
                return '<tr><td>' + escHtml(row.label) + '</td><td>' + meterCell(row.count, pct) +
                    '</td><td>' + fmtNum(Math.round(row.time)) + '</td><td>' + fmtBaht(row.cost) +
                    '</td><td>' + fmtNum(row.people) + '</td></tr>';
            }).join('') : '<tr><td colspan="5" class="kz-analytics-empty">ยังไม่มีข้อมูลผลประโยชน์จากฟอร์มส่งงาน</td></tr>';
        } else if (dim === 'waste') {
            if (titleEl) titleEl.innerHTML = '<i class="fas fa-recycle"></i> รายงาน Waste';
            if (thead) thead.innerHTML = '<tr><th>ประเภท Waste</th><th>จำนวนงาน</th><th>สัดส่วน</th></tr>';
            var wmap = {};
            records.forEach(function (r) {
                (r.waste_types || []).forEach(function (k) {
                    wmap[k] = (wmap[k] || 0) + 1;
                });
            });
            var totalW = Object.keys(wmap).reduce(function (s, k) { return s + wmap[k]; }, 0);
            var wrows = (wasteMeta.length ? wasteMeta.map(function (m) { return m.key; }) : Object.keys(wmap))
                .filter(function (k) { return wmap[k]; })
                .sort(function (a, b) { return wmap[b] - wmap[a]; });
            tbody.innerHTML = wrows.length ? wrows.map(function (k) {
                var pct = totalW ? Math.round(wmap[k] / totalW * 100) : 0;
                return '<tr><td>' + escHtml(wasteLabel(k)) + '</td><td>' + wmap[k] +
                    '</td><td>' + meterCell(pct + '%', pct) + '</td></tr>';
            }).join('') : '<tr><td colspan="3" class="kz-analytics-empty">ยังไม่มีข้อมูล Waste จากฟอร์มส่งงาน</td></tr>';
        }
        if (metaEl) {
            metaEl.textContent = fmtNum(records.length) + ' รายการ · ' + monthLabel(selectedMonth);
        }
        var printMeta = document.getElementById('kzPrintMeta');
        if (printMeta) {
            printMeta.textContent = 'ช่วงเวลา: ' + monthLabel(selectedMonth) +
                ' · ' + fmtNum(records.length) + ' รายการ · สร้างเมื่อ ' +
                new Date().toLocaleString('th-TH');
        }
    }

    function updateKpis(summary) {
        if (analyticsMode === 'public') {
            setText('statPending', fmtNum(summary.pending));
            setText('execIdeas', fmtNum(summary.total));
            setText('statApproved', fmtNum(summary.approved));
            setText('statImplemented', fmtNum(summary.implemented));
            setText('statPoints', fmtNum(summary.total_points));
            setText('execQuickWins', fmtNum(summary.quick_wins));
            var submitterCount = summary.participation_rate;
            var rate = totalEmployees
                ? (submitterCount / totalEmployees * 100).toFixed(1) + '%'
                : '0%';
            setText('execParticipation', rate);
            setText('execEmployees', fmtNum(totalEmployees));
            setText('chipPendingTotal', fmtNum(summary.pending));
        } else if (analyticsMode === 'supervisor') {
            setText('statPending', fmtNum(summary.pending));
            setText('execIdeas', fmtNum(summary.total));
            setText('statApproved', fmtNum(summary.approved));
            setText('statImplemented', fmtNum(summary.implemented));
            setText('statPoints', fmtNum(summary.total_points));
            setText('execQuickWins', fmtNum(summary.quick_wins));
            setText('execParticipation', fmtNum(summary.participation_rate));
            setText('execEmployees', fmtNum(totalEmployees));
        } else {
            setText('statPending', fmtNum(summary.pending_admin));
            setText('execIdeas', fmtNum(summary.total));
            setText('statApproved', fmtNum(summary.approved));
            setText('statImplemented', fmtNum(summary.implemented));
            setText('statPoints', fmtNum(summary.total_points));
            setText('execQuickWins', fmtNum(summary.quick_wins));
            setText('execParticipation', fmtNum(summary.participation_rate));
            setText('execEmployees', fmtNum(totalEmployees));
        }
        setText('chipPendingAdmin', fmtNum(summary.pending_admin));
        setText('chipPendingSupervisor', fmtNum(summary.pending_supervisor));
        setText('chipPendingReturn', fmtNum(summary.pending_return));
        setText('chipApproved', fmtNum(summary.approved));
        setText('chipRejected', fmtNum(summary.rejected));
        setText('chipImplemented', fmtNum(summary.implemented));
        setText('impactTime', fmtNum(Math.round(summary.time_hours_month || 0)));
        setText('impactCost', fmtBaht(summary.cost_baht_year || 0));
        setText('impactPeople', fmtNum(summary.people_impact || 0));
    }

    function renderPublicCharts() {
        destroyChart('status');
        destroyChart('dept');
        destroyChart('jobLevel');
        destroyChart('category');
        destroyChart('month');

        if (chartTab === 'trend') {
            renderMonthChart();
            return;
        }
        if (chartTab === 'breakdown') {
            renderStatusChart(filteredRecords('status'));
            renderDeptChart(filteredRecords('department'));
            return;
        }
        if (chartTab === 'people') {
            renderJobLevelChart(filteredRecords('job_level'));
            return;
        }
        if (chartTab === 'category') {
            renderCategoryChart(filteredRecords('category_id'));
        }
    }

    function switchPublicChartTab(tab) {
        chartTab = tab || 'trend';
        document.querySelectorAll('.kz-pdash-view-tab').forEach(function (btn) {
            var id = btn.getAttribute('data-chart-tab');
            var active = id === chartTab;
            btn.classList.toggle('active', active);
            btn.setAttribute('aria-selected', active ? 'true' : 'false');
        });
        document.querySelectorAll('.kz-pdash-view[data-chart-panel]').forEach(function (panel) {
            var id = panel.getAttribute('data-chart-panel');
            var active = id === chartTab;
            panel.classList.toggle('active', active);
            panel.hidden = !active;
        });
        renderPublicCharts();
        if (chartTab === 'people') {
            renderTopSubmitters(filteredRecords());
        }
    }

    function renderAll() {
        var records = filteredRecords();
        var summary = computeSummary(records);
        updateKpis(summary);
        renderSlicers();

        if (analyticsMode === 'public') {
            renderPublicCharts();
            renderTopSubmitters(records);
        } else {
            renderStatusChart(filteredRecords('status'));
            renderDeptChart(filteredRecords('department'));
            renderJobLevelChart(filteredRecords('job_level'));
            renderCategoryChart(filteredRecords('category_id'));
            renderMonthChart();
            renderTopSubmitters(records);
            renderBenefitChart(filteredRecords('benefit_topic'));
            renderWasteChart(filteredRecords('waste_type'));
            renderLocationChart(filteredRecords('location'));
        }

        renderReportTable(records);

        document.querySelectorAll('.kz-analytics-chip').forEach(function (btn) {
            var val = btn.getAttribute('data-value');
            var active = crossFilters.status === val;
            if (val === '__pending__') {
                active = crossFilters.status === '__pending__';
            }
            btn.classList.toggle('is-active', active);
        });

        document.querySelectorAll('.kz-analytics-dim-btn').forEach(function (btn) {
            var dim = btn.getAttribute('data-dim') || 'overview';
            btn.classList.toggle('active', reportDim === dim);
            btn.setAttribute('aria-selected', reportDim === dim ? 'true' : 'false');
        });

        if (typeof onSummaryUpdate === 'function') {
            onSummaryUpdate(buildStatsPayload(summary, records));
        }
    }

    function populateMonthSelect(months) {
        var sel = document.getElementById('kzAnalyticsMonth');
        if (!sel) return;
        var html = '<option value="">ทั้งหมด</option>';
        months.forEach(function (m) {
            html += '<option value="' + escHtml(m) + '">' + escHtml(monthLabel(m)) + '</option>';
        });
        sel.innerHTML = html;
        sel.value = selectedMonth;
    }

    async function loadData() {
        if (!analyticsUrl) return;
        var seq = ++loadSeq;
        try {
            var url = analyticsUrl;
            if (selectedMonth) {
                url += (url.indexOf('?') >= 0 ? '&' : '?') +
                    'month=' + encodeURIComponent(selectedMonth);
            }
            var res = await fetch(url);
            if (!res.ok) throw new Error('load failed (' + res.status + ')');
            var data = await res.json();
            if (!data.success) throw new Error(data.message || 'load failed');
            // Drop responses superseded by a newer request (fast month switching).
            if (seq !== loadSeq) return;
            allRecords = data.records || [];
            availableMonths = data.available_months || [];
            totalEmployees = data.total_employees || 0;
            monthTrendKeys = data.month_keys || [];
            monthTrendLabels = data.month_labels || [];
            monthTrendCounts = data.month_counts || [];
            benefitMeta = data.benefit_meta || [];
            wasteMeta = data.waste_meta || [];
            populateMonthSelect(availableMonths);
            renderAll();
        } catch (err) {
            if (seq !== loadSeq) return;
            if (window.KzDialog) {
                window.KzDialog.error('Analytics', 'โหลดข้อมูลไม่สำเร็จ');
            }
        }
    }

    var listenersBound = false;

    function init(opts) {
        opts = opts || {};
        analyticsUrl = opts.analyticsUrl || analyticsUrl || '';
        analyticsMode = opts.mode || analyticsMode || 'admin';
        onSummaryUpdate = opts.onSummaryUpdate || onSummaryUpdate || null;
        if (opts.defaultMonth != null) selectedMonth = opts.defaultMonth;

        if (!listenersBound) {
            listenersBound = true;
            var monthSel = document.getElementById('kzAnalyticsMonth');
            if (monthSel) {
                monthSel.addEventListener('change', function () {
                    selectedMonth = monthSel.value;
                    crossFilters = {};
                    loadData();
                });
            }

            document.querySelectorAll('.kz-analytics-dim-btn').forEach(function (btn) {
                btn.addEventListener('click', function () {
                    document.querySelectorAll('.kz-analytics-dim-btn').forEach(function (b) {
                        b.classList.remove('active');
                        b.setAttribute('aria-selected', 'false');
                    });
                    btn.classList.add('active');
                    btn.setAttribute('aria-selected', 'true');
                    reportDim = btn.getAttribute('data-dim') || 'overview';
                    renderReportTable(filteredRecords());
                });
            });

            document.querySelectorAll('.kz-analytics-chip').forEach(function (btn) {
                btn.addEventListener('click', function () {
                    var val = btn.getAttribute('data-value');
                    toggleFilter('status', val, STATUS_LABELS[val] || val);
                });
            });

            var clearBtn = document.getElementById('kzAnalyticsClearFilters');
            if (clearBtn) clearBtn.addEventListener('click', clearFilters);

            var printBtn = document.getElementById('kzAnalyticsPrintBtn');
            if (printBtn) {
                printBtn.addEventListener('click', function () {
                    document.body.classList.add('kz-print-analytics');
                    window.print();
                });
            }
            window.addEventListener('afterprint', function () {
                document.body.classList.remove('kz-print-analytics');
            });

            document.querySelectorAll('.kz-pdash-view-tab').forEach(function (btn) {
                btn.addEventListener('click', function () {
                    switchPublicChartTab(btn.getAttribute('data-chart-tab') || 'trend');
                });
            });

            document.addEventListener('click', function (e) {
                var btn = e.target.closest('[data-trend]');
                if (!btn || !document.getElementById('kzAnalytics')) return;
                var next = btn.getAttribute('data-trend') || 'month';
                if (next === trendSpan) return;
                trendSpan = next;
                renderMonthChart();
            });
        }

        crossFilters = {};
        return loadData();
    }

    global.KaizenAnalytics = {
        init: init,
        reload: loadData,
        setAnalyticsUrl: function (url) {
            analyticsUrl = url || '';
            return loadData();
        },
        clearFilters: clearFilters,
        getFilters: function () { return Object.assign({}, crossFilters); }
    };
})(window);
