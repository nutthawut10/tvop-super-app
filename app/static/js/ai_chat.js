(function () {
    function csrfToken() {
        var m = document.querySelector('meta[name="csrf-token"]');
        return m ? m.getAttribute('content') : '';
    }

    function tt(key, fallback, vars) {
        return (window.t || function (k, f) { return f || k; })(key, fallback, vars);
    }

    function escapeHtml(s) {
        return String(s || '')
            .replace(/&/g, '&amp;').replace(/</g, '&lt;')
            .replace(/>/g, '&gt;').replace(/"/g, '&quot;');
    }

    // inline: **bold**, *italic*, `code` — ทำหลังตัด list marker แล้ว เพื่อไม่ให้ "* item" ถูกมองเป็น italic
    function inline(s) {
        s = s.replace(/==(.+?)==/g, '<mark class="ai-mark">$1</mark>');
        s = s.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
        s = s.replace(/(^|[\s(])\*([^*\n]+?)\*(?=[\s).,!?:;]|$)/g, '$1<em>$2</em>');
        s = s.replace(/`([^`]+)`/g, '<code>$1</code>');
        return s;
    }

    function carTimeFields(action) {
        var slot = action.time_defaults || {};
        return '<div class="ai-when" data-ai-when>' +
            '<label>วันที่<input type="date" name="date" required min="' + escapeHtml(slot.min || '') + '" value="' + escapeHtml(slot.date || '') + '"></label>' +
            '<label>เริ่ม<input type="time" name="start" required step="300" value="' + escapeHtml(slot.start || '') + '"></label>' +
            '<label>ถึง<input type="time" name="end" required step="300" value="' + escapeHtml(slot.end || '') + '"></label>' +
            '<button type="button" class="ai-act-choice ai-when-go" data-ai-act-when>ใช้เวลานี้</button>' +
            '</div>';
    }

    function carStepHtml(action, status, buttons, tick, choiceList) {
        var presets = [];
        var cars = [];
        var changeTime = null;
        (choiceList || []).forEach(function (c) {
            if (c.field === 'when' && c.value === 'clear') changeTime = c;
            else if (c.field === 'when') presets.push(c);
            else if (c.field === 'car_id') cars.push(c);
        });
        var has = {};
        (action.rows || []).forEach(function (row) { has[row.label] = row.value; });
        var done = {
            time: !action.time_picker,
            place: !action.purpose_picker,
            phone: !action.phone_picker,
            car: !!has['รถ']
        };
        var order = ['time', 'place', 'phone'];
        if (action.needs_review) order.push('review');
        order.push('car');
        done.review = !action.needs_review;
        var current = 'done';
        order.forEach(function (id) { if (current === 'done' && !done[id]) current = id; });
        var labels = { time: 'เวลา', place: 'จุดหมาย', phone: 'เบอร์', review: 'ตรวจ', car: 'รถ' };
        var leads = {
            time: 'เลือกช่วงเวลา หรือเปิดกำหนดเองด้านล่าง',
            place: 'พิมพ์จุดหมาย แล้วกดใช้จุดหมายนี้',
            phone: 'ใส่เบอร์ที่ติดต่อได้ระหว่างเดินทาง',
            review: action.lead || 'ตรวจสิ่งที่อ่านจากคำสั่ง ถ้าตรงกดใช้ตามนี้',
            car: 'เลือกรถว่าง ชี้ที่ชื่อรถเพื่อดูรูปตัวอย่าง',
            done: action.lead || 'ข้อมูลครบแล้ว กดยืนยันส่งคำขอ'
        };
        var track = '<ol class="ai-track">' + order.map(function (id, i) {
            var state = id === current ? 'is-now' : (done[id] ? 'is-done' : '');
            return '<li class="' + state + '"><i>' + (done[id] ? '' : (i + 1)) + '</i><span>' + labels[id] + '</span></li>';
        }).join('') + '</ol>';
        var facts = (action.rows || []).map(function (row) {
            var editSpec = null;
            if (row.label === 'วันเวลา' && changeTime) editSpec = { field: 'when', value: 'clear', text: 'เปลี่ยน' };
            else if (row.label === 'จุดหมายปลายทาง') editSpec = { field: 'edit', value: 'purpose', text: 'แก้' };
            else if (row.label === 'เบอร์ติดต่อ') editSpec = { field: 'edit', value: 'phone', text: 'แก้' };
            else if (row.label === 'ผู้ขับ' || row.label === 'คนขับ') editSpec = { field: 'edit', value: 'driver', text: 'แก้' };
            var edit = editSpec
                ? '<button type="button" class="ai-fact-edit" data-ai-act-choice data-field="' + editSpec.field + '" data-value="' + editSpec.value + '">' + editSpec.text + '</button>'
                : '';
            return '<div class="ai-fact"><span>' + escapeHtml(row.label) + '</span><b>' + escapeHtml(row.value) + '</b>' + edit + '</div>';
        }).join('');
        var body = '';
        if (current === 'time') {
            body = '<div class="ai-step"><div class="ai-presets">' + presets.map(function (c) {
                return '<button type="button" class="ai-preset" data-ai-act-choice data-field="when" data-value="' + escapeHtml(c.value) + '"><b>' + escapeHtml(c.label) + '</b><small>' + escapeHtml(c.hint || '') + '</small></button>';
            }).join('') + '</div><details class="ai-custom"><summary>กำหนดเวลาเอง</summary>' + carTimeFields(action) + '</details></div>';
        } else if (current === 'place') {
            body = '<div class="ai-step"><div class="ai-need" data-ai-need="">' +
                '<label>จุดหมายปลายทาง <em>*</em><input name="purpose" required maxlength="180" placeholder="เช่น สำนักงานใหญ่"></label>' +
                '<button type="button" class="ai-act-choice ai-when-go" data-ai-act-fill data-field="purpose">ใช้จุดหมายนี้</button></div></div>';
        } else if (current === 'phone') {
            body = '<div class="ai-step"><div class="ai-need" data-ai-need="">' +
                '<label>เบอร์ติดต่อ <em>*</em><input name="phone" required inputmode="tel" maxlength="20" placeholder="08xxxxxxxx"></label>' +
                '<button type="button" class="ai-act-choice ai-when-go" data-ai-act-fill data-field="phone">ใช้เบอร์นี้</button></div></div>';
        } else if (current === 'review') {
            var accept = (choiceList || []).filter(function (c) { return c.field === 'review'; })[0];
            var driverChoices = (choiceList || []).filter(function (c) { return c.field === 'driver'; });
            var driverHtml = driverChoices.map(function (c) {
                return '<button type="button" class="ai-preset" data-ai-act-choice data-field="driver" data-value="' + escapeHtml(c.value) + '"><b>' + escapeHtml(c.label) + '</b><small>' + escapeHtml(c.hint || '') + '</small></button>';
            }).join('');
            var acceptHtml = action.ask_driver ? '' :
                '<button type="button" class="ai-preset ai-preset-wide" data-ai-act-choice data-field="review" data-value="ok"><b>' +
                escapeHtml((accept && accept.label) || 'ใช้ตามนี้') + '</b><small>' +
                escapeHtml((accept && accept.hint) || 'แล้วไปเลือกรถ') + '</small></button>';
            body = '<div class="ai-step"><p class="ai-review-note">' +
                (action.ask_driver ? 'เลือกก่อนว่าขับเองหรือขอคนขับ รายการด้านบนกดแก้ได้' : 'ถ้าข้อไหนไม่ตรง กดแก้ที่รายการนั้น') +
                '</p>' + (driverHtml ? '<div class="ai-presets">' + driverHtml + '</div>' : '') + acceptHtml + '</div>';
        } else if (current === 'car') {
            body = '<div class="ai-step"><div class="ai-presets">' + cars.map(function (c) {
                var imageAttr = c.image ? ' data-image="' + escapeHtml(c.image) + '"' : '';
                var wide = c.value === 'none' ? ' ai-preset-wide' : '';
                return '<button type="button" class="ai-preset' + wide + '" data-ai-act-choice data-field="car_id" data-value="' + escapeHtml(c.value) + '"' + imageAttr + '><b>' + escapeHtml(c.label) + '</b><small>' + escapeHtml(c.hint || '') + '</small></button>';
            }).join('') + '</div></div>';
        }
        var lead = leads[current] || '';
        if (current === 'time' && action.lead && action.lead.indexOf('ยังขาด') !== 0) lead = action.lead;
        var later = order.filter(function (id) { return id !== current && !done[id]; }).map(function (id) { return labels[id]; });
        var laterHtml = later.length ? '<p class="ai-later">ถัดไป · ' + later.join(' · ') + '</p>' : '';
        return '<section class="ai-act ai-act-steps is-' + escapeHtml(status) + '" data-ai-act="' + action.id + '" data-token="' + escapeHtml(action.token || '') + '" data-status="' + escapeHtml(status) + '">' +
            '<header class="ai-act-head"><i class="fas fa-car-side"></i><div><strong>' + escapeHtml(action.title || 'จองรถบริษัท') + '</strong><p>' + escapeHtml(lead) + '</p></div>' + tick + '</header>' +
            track +
            (facts ? '<div class="ai-facts">' + facts + '</div>' : '') +
            body + laterHtml +
            (buttons ? '<div class="ai-act-actions">' + buttons + '</div>' : '') +
            '</section>';
    }

    function actionCardHtml(action) {
        if (!action || !action.id) return '';
        var status = action.status || '';
        var rows = (action.rows || []).map(function (row) {
            return '<div class="ai-act-row"><span>' + escapeHtml(row.label) + '</span><strong>' + escapeHtml(row.value) + '</strong></div>';
        }).join('');
        var open = status === 'collecting' || status === 'ready';
        function choiceBtn(c, extraClass) {
            var imageAttr = c.image ? ' data-image="' + escapeHtml(c.image) + '"' : '';
            return '<button type="button" class="ai-act-choice' + (extraClass ? ' ' + extraClass : '') + '" data-ai-act-choice data-field="' + escapeHtml(c.field) + '" data-value="' + escapeHtml(c.value) + '"' + imageAttr + '><b>' + escapeHtml(c.label) + '</b>' +
                (c.hint ? '<small>' + escapeHtml(c.hint) + '</small>' : '') + '</button>';
        }
        var choiceList = open ? (action.choices || []) : [];
        var choices = choiceList.map(function (c) { return choiceBtn(c); }).join('');
        var picker = '';
        if (open && action.time_picker) {
            var slot = action.time_defaults || {};
            picker = '<div class="ai-when" data-ai-when>' +
                '<label>วันที่<input type="date" name="date" required min="' + escapeHtml(slot.min || '') + '" value="' + escapeHtml(slot.date || '') + '"></label>' +
                '<label>เริ่ม<input type="time" name="start" required step="300" value="' + escapeHtml(slot.start || '') + '"></label>' +
                '<label>ถึง<input type="time" name="end" required step="300" value="' + escapeHtml(slot.end || '') + '"></label>' +
                '<button type="button" class="ai-act-choice ai-when-go" data-ai-act-when>ใช้เวลานี้</button>' +
                '</div>';
        }
        if (open && action.purpose_picker) {
            picker += '<div class="ai-need" data-ai-need>' +
                '<label>จุดหมายปลายทาง <em>*</em><input name="purpose" required maxlength="180" placeholder="เช่น สำนักงานใหญ่"></label>' +
                '<button type="button" class="ai-act-choice ai-when-go" data-ai-act-fill data-field="purpose">ใช้จุดหมายนี้</button>' +
                '</div>';
        }
        if (open && action.phone_picker) {
            picker += '<div class="ai-need" data-ai-need>' +
                '<label>เบอร์ติดต่อ <em>*</em><input name="phone" required inputmode="tel" maxlength="20" placeholder="08xxxxxxxx"></label>' +
                '<button type="button" class="ai-act-choice ai-when-go" data-ai-act-fill data-field="phone">ใช้เบอร์นี้</button>' +
                '</div>';
        }
        var buttons = '';
        if (status === 'ready') {
            buttons += '<button type="button" class="ai-act-go" data-ai-act-confirm><i class="fas fa-check"></i> ' + escapeHtml(action.confirm_label || 'ยืนยัน') + '</button>';
        }
        if (action.download && status === 'confirmed') {
            buttons += '<a class="ai-act-link" target="_blank" rel="noopener" href="' + escapeHtml(action.download) + '"><i class="fas fa-download"></i> ' + escapeHtml(action.download_label || 'ดาวน์โหลดใบคำขอ') + '</a>';
        }
        if (action.href && (status === 'info' || status === 'notice' || status === 'confirmed' || status === 'failed')) {
            buttons += '<a class="ai-act-link ai-act-link-quiet" href="' + escapeHtml(action.href) + '">' + escapeHtml(action.href_label || 'เปิดหน้า') + '</a>';
        }
        if (status === 'collecting' || status === 'ready' || status === 'info') {
            buttons += '<button type="button" class="ai-act-stop" data-ai-act-cancel>ยกเลิก</button>';
        }
        var tick = status === 'confirmed' ? '<span class="ai-act-tick" aria-hidden="true"></span>' : '';
        if (open && action.icon === 'fa-car-side') {
            return carStepHtml(action, status, buttons, tick, choiceList, picker);
        }
        return '<section class="ai-act is-' + escapeHtml(status) + '" data-ai-act="' + action.id + '" data-token="' + escapeHtml(action.token || '') + '" data-status="' + escapeHtml(status) + '">' +
            '<header class="ai-act-head"><i class="fas ' + escapeHtml(action.icon || 'fa-bolt') + '"></i><div><strong>' + escapeHtml(action.title || '') + '</strong><p>' + escapeHtml(action.lead || '') + '</p></div>' + tick + '</header>' +
            (rows ? '<div class="ai-act-rows">' + rows + '</div>' : '') +
            picker +
            (choices ? '<div class="ai-act-choices">' + choices + '</div>' : '') +
            (buttons ? '<div class="ai-act-actions">' + buttons + '</div>' : '') +
            '</section>';
    }

    function tableHtml(rows) {
        // rows: escaped lines "| a | b |" — บรรทัดที่ 2 เป็นตัวคั่น |---|:--:|
        var cells = rows.map(function (r) {
            return r.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map(function (c) { return c.trim(); });
        });
        var hasHead = cells.length > 1 && cells[1].every(function (c) { return /^:?-{2,}:?$/.test(c); });
        var out = '<div class="ai-table-wrap"><table class="ai-table">';
        var start = 0;
        if (hasHead) {
            out += '<thead><tr>' + cells[0].map(function (c) { return '<th>' + inline(c) + '</th>'; }).join('') + '</tr></thead>';
            start = 2;
        }
        out += '<tbody>';
        for (var i = start; i < cells.length; i++) {
            out += '<tr>' + cells[i].map(function (c) { return '<td>' + inline(c) + '</td>'; }).join('') + '</tr>';
        }
        return out + '</tbody></table></div>';
    }

    function renderMarkdown(text) {
        var lines = escapeHtml(text).split('\n');
        var html = [];
        var list = null; // 'ul' | 'ol'
        var table = [];
        function closeList() {
            if (list) { html.push('</' + list + '>'); list = null; }
        }
        function flushTable() {
            if (table.length) { html.push(tableHtml(table)); table = []; }
        }
        lines.forEach(function (line) {
            var t = line.trim();
            // ตาราง Markdown
            if (/^\|.*\|\s*$/.test(t)) {
                closeList();
                table.push(t);
                return;
            }
            flushTable();
            var m;
            if ((m = /^\s*[-•*]\s+(.+)$/.exec(line))) {
                if (list !== 'ul') { closeList(); html.push('<ul>'); list = 'ul'; }
                html.push('<li>' + inline(m[1]) + '</li>');
                return;
            }
            if ((m = /^\s*\d+[.)]\s+(.+)$/.exec(line))) {
                if (list !== 'ol') { closeList(); html.push('<ol class="ai-steps">'); list = 'ol'; }
                html.push('<li>' + inline(m[1]) + '</li>');
                return;
            }
            closeList();
            if (t === '') {
                html.push('<div class="ai-gap"></div>');
            } else if (/^(-{3,}|\*{3,}|_{3,})$/.test(t)) {
                html.push('<hr class="ai-hr">');
            } else if ((m = /^&gt;\s?(.+)$/.exec(t))) {
                // callout: > **เคล็ดลับ:** ...
                html.push('<div class="ai-callout">' + inline(m[1]) + '</div>');
            } else if ((m = /^(#{1,3})\s+(.+)$/.exec(t))) {
                var tag = m[1].length >= 3 ? 'h4' : 'h3';
                html.push('<' + tag + ' class="ai-h">' + inline(m[2]) + '</' + tag + '>');
            } else {
                html.push('<p>' + inline(line) + '</p>');
            }
        });
        closeList();
        flushTable();
        return html.join('');
    }

    function safeHref(u) {
        var s = String(u || '').trim();
        if (!s) return '';
        if (/^(https?:\/\/|\/|#)/i.test(s) && !/^\s*javascript:/i.test(s)) return s;
        return '';
    }

    function sourcesHtml(sources) {
        if (!sources || !sources.length) return '';
        return '<div class="ai-sources"><span class="ai-sources-label"><i class="fas fa-link"></i> ' +
            escapeHtml(tt('ai.sources_label', 'แหล่งอ้างอิง')) + '</span>' +
            sources.map(function (s) {
                var label = s.title || s.source || tt('ai.source', 'แหล่งข้อมูล');
                if (s.page) label += ' ' + s.page;
                var kind = escapeHtml(s.kind || 'db');
                var icon = s.kind === 'doc' ? 'file-alt' : (s.kind === 'guide' ? 'book' : 'database');
                var inner = '<i class="fas fa-' + icon + '"></i> ' + escapeHtml(label);
                var href = safeHref(s.url);
                if (href) {
                    return '<a class="ai-src ai-src--' + kind + ' ai-src--link" href="' +
                        escapeHtml(href) + '" target="_blank" rel="noopener noreferrer">' +
                        inner + ' <i class="fas fa-arrow-up-right-from-square ai-src-go"></i></a>';
                }
                return '<span class="ai-src ai-src--' + kind + '">' + inner + '</span>';
            }).join('') + '</div>';
    }

    function insightsHtml(insights) {
        if (!insights || !insights.length) return '';
        return '<div class="ai-insights">' + insights.map(function (t) {
            return '<span class="ai-insight"><i class="fas fa-sparkles"></i> ' + escapeHtml(t) + '</span>';
        }).join('') + '</div>';
    }

    function followupsHtml(followups) {
        if (!followups || !followups.length) return '';
        return '<div class="ai-followups"><div class="ai-followups-label">' +
            escapeHtml(tt('ai.followups_label', 'ถามต่อได้เลย')) + '</div><div class="ai-followups-row">' +
            followups.map(function (q) {
                return '<button type="button" class="ai-follow" data-ai-follow="' + escapeHtml(q) + '">' +
                    '<i class="fas fa-arrow-trend-up"></i> ' + escapeHtml(q) + '</button>';
            }).join('') + '</div></div>';
    }

    var CHART_JS_SRC = 'https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js';
    var CHART_JS_SRI = 'sha384-e6nUZLBkQ86NJ6TVVKAeSaK8jWa3NhkYWZFomE39AvDbQWeie9PlQqM3pmYW5d1g';
    var CHART_TYPES = { bar: 1, line: 1, doughnut: 1, pie: 1, radar: 1 };
    var CHART_COLORS = [
        'rgba(124, 58, 237, 0.85)', 'rgba(6, 182, 212, 0.85)', 'rgba(16, 185, 129, 0.85)',
        'rgba(245, 158, 11, 0.85)', 'rgba(239, 68, 68, 0.85)', 'rgba(79, 70, 229, 0.85)',
        'rgba(14, 165, 233, 0.85)', 'rgba(236, 72, 153, 0.85)'
    ];
    var chartJsWaiters = null;

    function ensureChartJs(cb) {
        if (typeof Chart !== 'undefined') { cb(); return; }
        if (chartJsWaiters) { chartJsWaiters.push(cb); return; }
        chartJsWaiters = [cb];
        var s = document.createElement('script');
        s.src = CHART_JS_SRC;
        s.integrity = CHART_JS_SRI;
        s.crossOrigin = 'anonymous';
        s.onload = function () {
            var q = chartJsWaiters || [];
            chartJsWaiters = null;
            q.forEach(function (fn) { try { fn(); } catch (e) {} });
        };
        s.onerror = function () {
            var q = chartJsWaiters || [];
            chartJsWaiters = null;
            q.forEach(function (fn) { try { fn(new Error('chart')); } catch (e) {} });
        };
        document.head.appendChild(s);
    }

    function sanitizeChart(raw) {
        if (!raw || typeof raw !== 'object') return null;
        var type = String(raw.type || 'bar').toLowerCase();
        if (!CHART_TYPES[type]) type = 'bar';
        var labels = (raw.labels || []).map(function (x) { return String(x || '').slice(0, 48); }).filter(Boolean).slice(0, 16);
        if (labels.length < 2) return null;
        var datasets = [];
        (raw.datasets || []).slice(0, 3).forEach(function (ds) {
            if (!ds || !Array.isArray(ds.data)) return;
            var data = [];
            for (var i = 0; i < labels.length; i++) {
                var n = Number(ds.data[i]);
                if (!isFinite(n)) return;
                data.push(n);
            }
            datasets.push({ label: String(ds.label || tt('ai.value', 'ค่า')).slice(0, 40), data: data });
        });
        if (!datasets.length) return null;
        return {
            type: type,
            title: String(raw.title || tt('ai.chart', 'กราฟ')).slice(0, 80),
            labels: labels,
            datasets: datasets,
            horizontal: !!raw.horizontal
        };
    }

    function chartFallbackTable(spec) {
        var head = '<th></th>' + spec.datasets.map(function (ds) {
            return '<th>' + escapeHtml(ds.label) + '</th>';
        }).join('');
        var body = spec.labels.map(function (lab, i) {
            return '<tr><td>' + escapeHtml(lab) + '</td>' + spec.datasets.map(function (ds) {
                return '<td>' + escapeHtml(String(ds.data[i])) + '</td>';
            }).join('') + '</tr>';
        }).join('');
        return '<table class="ai-table"><thead><tr>' + head + '</tr></thead><tbody>' + body + '</tbody></table>';
    }

    function chartConfig(spec, inDock) {
        var dark = !inDock && document.body.classList.contains('dark-mode');
        var ink = dark ? '#e8eef8' : '#0f172a';
        var grid = dark ? 'rgba(255,255,255,0.08)' : 'rgba(15,23,42,0.08)';
        var isCircle = spec.type === 'doughnut' || spec.type === 'pie';
        var datasets = spec.datasets.map(function (ds, di) {
            var colors = spec.labels.map(function (_, i) { return CHART_COLORS[(i + di) % CHART_COLORS.length]; });
            return {
                label: ds.label,
                data: ds.data,
                backgroundColor: isCircle || spec.datasets.length === 1 ? colors : CHART_COLORS[di % CHART_COLORS.length],
                borderColor: isCircle ? '#fff' : CHART_COLORS[di % CHART_COLORS.length].replace('0.85', '1'),
                borderWidth: isCircle ? 2 : 2,
                fill: spec.type === 'line' ? false : true,
                tension: 0.3,
                borderRadius: spec.type === 'bar' ? 6 : 0
            };
        });
        return {
            type: spec.type,
            data: { labels: spec.labels, datasets: datasets },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                indexAxis: spec.horizontal && spec.type === 'bar' ? 'y' : 'x',
                plugins: {
                    legend: {
                        display: isCircle || spec.datasets.length > 1,
                        labels: { color: ink, boxWidth: 10, font: { size: 11 } }
                    },
                    title: { display: false }
                },
                scales: isCircle || spec.type === 'radar' ? {} : {
                    x: { ticks: { color: ink, font: { size: 10 }, maxRotation: 45 }, grid: { color: grid } },
                    y: { ticks: { color: ink, font: { size: 10 } }, grid: { color: grid }, beginAtZero: true }
                }
            }
        };
    }

    function buildChartCard(spec) {
        var card = document.createElement('div');
        card.className = 'ai-chart-card';
        var head = document.createElement('div');
        head.className = 'ai-chart-head';
        var title = document.createElement('div');
        title.className = 'ai-chart-title';
        title.textContent = spec.title || tt('ai.chart', 'กราฟ');
        var tog = document.createElement('button');
        tog.type = 'button';
        tog.className = 'ai-chart-toggle';
        tog.textContent = tt('ai.table', 'ตาราง');
        tog.setAttribute('aria-pressed', 'false');
        head.appendChild(title);
        head.appendChild(tog);
        var canvasWrap = document.createElement('div');
        canvasWrap.className = 'ai-chart-canvas-wrap';
        var cv = document.createElement('canvas');
        cv.setAttribute('data-ai-chart-canvas', '');
        cv.setAttribute('role', 'img');
        cv.setAttribute('aria-label', spec.title || tt('ai.chart', 'กราฟ'));
        cv._spec = spec;
        canvasWrap.appendChild(cv);
        var table = document.createElement('div');
        table.className = 'ai-chart-data';
        table.hidden = true;
        table.innerHTML = chartFallbackTable(spec);
        tog.addEventListener('click', function () {
            var showTable = table.hidden;
            table.hidden = !showTable;
            canvasWrap.hidden = showTable;
            tog.textContent = showTable ? tt('ai.chart', 'กราฟ') : tt('ai.table', 'ตาราง');
            tog.setAttribute('aria-pressed', showTable ? 'true' : 'false');
        });
        card.appendChild(head);
        card.appendChild(canvasWrap);
        card.appendChild(table);
        return card;
    }

    function metaBarHtml(meta) {
        meta = meta || {};
        var bits = [];
        if (meta.depth) {
            var depthMap = {
                deep: ['brain', tt('ai.depth.deep', 'วิเคราะห์ลึก')], expert: ['brain', tt('ai.depth.expert', 'เจาะลึก')], friendly: ['brain', tt('ai.depth.friendly', 'ตอบเร็ว')],
                playful: ['face-grin-stars', tt('ai.depth.playful', 'โหมดสนุก')], guard: ['shield-halved', tt('ai.depth.guard', 'นโยบาย PDPA')]
            };
            var dm = depthMap[meta.depth] || ['brain', meta.depth];
            bits.push('<span class="ai-meta-chip' + (meta.depth === 'guard' ? ' ai-meta-chip--guard' : '') + '"><i class="fas fa-' + dm[0] + '"></i> ' + escapeHtml(dm[1]) + '</span>');
        }
        if (meta.tools && meta.tools.length) {
            bits.push('<span class="ai-meta-chip"><i class="fas fa-screwdriver-wrench"></i> ' + escapeHtml(tt('ai.tools_used', 'ใช้ {n} เครื่องมือ', { n: meta.tools.length })) + '</span>');
        }
        if (meta.latency_ms) {
            bits.push('<span class="ai-meta-chip"><i class="fas fa-bolt"></i> ' + Math.round(meta.latency_ms / 100) / 10 + 's</span>');
        }
        if (!bits.length) return '';
        return '<div class="ai-meta-bar">' + bits.join('') + '</div>';
    }

    function initChat(root) {
        if (!root) return;
        var stream = root.querySelector('[data-ai-stream]');
        var form = root.querySelector('[data-ai-form]');
        var input = root.querySelector('[data-ai-input]');
        var empty = root.querySelector('[data-ai-empty]');
        var convIdInput = root.querySelector('[data-ai-convid]');
        var titleEl = root.querySelector('[data-ai-title]');
        var sendUrl = root.getAttribute('data-send-url');
        var convUrl = root.getAttribute('data-conv-url');
        var feedbackUrl = root.getAttribute('data-feedback-url');
        var convId = convIdInput ? convIdInput.value : '';
        var convList = root.querySelector('.ai-conv-list');
        var side = root.querySelector('.ai-side');
        var busy = false;
        var hydrating = false;
        var loadGen = 0;
        var pendingSend = '';
        var activeTyping = null;
        var chartInstances = [];
        var inDock = root.classList.contains('ai-dock') || !!root.closest('.ai-dock');
        var listUrl = root.getAttribute('data-list-url') || '';
        var storePrefix = 'ai.chat.v1.' + (root.getAttribute('data-user-id') || 'anon');
        var fullPageLink = root.querySelector('[data-ai-fullpage]');
        var fullPageBase = fullPageLink ? fullPageLink.getAttribute('href') : '';

        function actionEndpoint(id, op) {
            return String(sendUrl || '').replace(/\/chat\/?$/, '/actions/' + id + '/' + op);
        }

        function retireActions(keepId) {
            if (!stream) return;
            stream.querySelectorAll('[data-ai-act]').forEach(function (el) {
                if (String(el.getAttribute('data-ai-act')) === String(keepId)) return;
                var st = el.getAttribute('data-status') || '';
                if (st === 'collecting' || st === 'ready' || st === 'info') el.classList.add('is-stale');
            });
        }

        function showBanner(banner) {
            if (!form) return;
            var bar = form.querySelector('[data-ai-draft-banner]');
            if (!bar) {
                bar = document.createElement('button');
                bar.type = 'button';
                bar.className = 'ai-draft-banner';
                bar.setAttribute('data-ai-draft-banner', '');
                form.insertBefore(bar, form.firstChild);
            }
            if (!banner || !banner.id) {
                bar.hidden = true;
                return;
            }
            bar.hidden = false;
            bar.innerHTML = '<i class="fas fa-bolt"></i><span>กำลังทำเรื่อง ' + escapeHtml(banner.title || '') + '</span>';
            bar.onclick = function () {
                var card = stream && stream.querySelector('[data-ai-act="' + banner.id + '"]');
                if (card) card.scrollIntoView({ behavior: 'smooth', block: 'center' });
            };
        }

        function toast(message, ok) {
            if (!message) return;
            var el = document.createElement('div');
            el.className = 'ai-toast' + (ok ? ' is-ok' : ' is-bad');
            el.textContent = message;
            root.appendChild(el);
            requestAnimationFrame(function () { el.classList.add('is-in'); });
            setTimeout(function () {
                el.classList.remove('is-in');
                setTimeout(function () { if (el.parentNode) el.parentNode.removeChild(el); }, 280);
            }, 2800);
        }

        function storeGet(key) {
            try { return localStorage.getItem(storePrefix + '.' + key) || ''; } catch (e) { return ''; }
        }
        function storeSet(key, val) {
            try {
                if (val) localStorage.setItem(storePrefix + '.' + key, String(val));
                else localStorage.removeItem(storePrefix + '.' + key);
            } catch (e) {}
        }
        function syncPageUrl(id) {
            if (inDock) return;
            try {
                var url = new URL(window.location.href);
                if (id) url.searchParams.set('c', String(id));
                else url.searchParams.delete('c');
                history.replaceState(null, '', url.pathname + url.search + url.hash);
            } catch (e) {}
        }

        function rememberConv(id) {
            convId = id || '';
            if (convIdInput) convIdInput.value = convId;
            storeSet('conv', convId);
            syncPageUrl(convId);
            if (fullPageLink && fullPageBase) {
                var basePath = fullPageBase.split('?')[0];
                fullPageLink.href = convId ? (basePath + '?c=' + encodeURIComponent(convId)) : basePath;
            }
        }

        function setSideOpen(open) {
            if (!side) return;
            side.classList.toggle('is-open', !!open);
            root.classList.toggle('is-side-open', !!open);
            root.querySelectorAll('[data-ai-side-toggle]').forEach(function (btn) {
                btn.setAttribute('aria-expanded', open ? 'true' : 'false');
            });
        }

        function nearBottom() {
            if (!stream) return true;
            return stream.scrollHeight - stream.scrollTop - stream.clientHeight < 120;
        }

        function scrollBottom(force) {
            if (!stream) return;
            if (force || nearBottom()) stream.scrollTop = stream.scrollHeight;
        }

        function resetStream() {
            // เก็บ timer ของ typing indicator ก่อนล้าง DOM ไม่ให้ค้าง
            if (activeTyping) { clearTyping(activeTyping); activeTyping = null; }
            chartInstances.forEach(function (ch) { try { ch.destroy(); } catch (e) {} });
            chartInstances = [];
            stream.innerHTML = '';
        }

        function mountCharts(wrap, charts) {
            var slot = wrap.querySelector('[data-ai-charts-slot]');
            if (!slot) return;
            var list = (charts || []).map(sanitizeChart).filter(Boolean);
            if (!list.length) {
                if (slot.parentNode) slot.parentNode.removeChild(slot);
                return;
            }
            list.forEach(function (spec) { slot.appendChild(buildChartCard(spec)); });
            ensureChartJs(function (err) {
                if (err || typeof Chart === 'undefined') {
                    slot.querySelectorAll('.ai-chart-data').forEach(function (t) { t.hidden = false; });
                    slot.querySelectorAll('.ai-chart-canvas-wrap').forEach(function (w) { w.hidden = true; });
                    slot.querySelectorAll('.ai-chart-toggle').forEach(function (b) {
                        b.textContent = tt('ai.chart', 'กราฟ');
                        b.disabled = true;
                    });
                    return;
                }
                slot.querySelectorAll('[data-ai-chart-canvas]').forEach(function (cv) {
                    if (!cv._spec) return;
                    try {
                        chartInstances.push(new Chart(cv.getContext('2d'), chartConfig(cv._spec, inDock)));
                    } catch (e) {}
                });
                scrollBottom(false);
            });
        }

        function hideEmpty() {
            if (empty) empty.style.display = 'none';
        }

        function clearLoading() {
            if (!stream) return;
            stream.querySelectorAll('[data-ai-loading]').forEach(function (el) {
                if (el.parentNode) el.parentNode.removeChild(el);
            });
        }

        function showLoading() {
            if (!stream) return;
            clearLoading();
            hideEmpty();
            var el = document.createElement('div');
            el.className = 'ai-loading';
            el.setAttribute('data-ai-loading', '');
            el.innerHTML = '<span class="ai-loading-dot"></span><span>' +
                escapeHtml(tt('ai.loading_history', 'กำลังโหลดบทสนทนาล่าสุด…')) + '</span>';
            stream.appendChild(el);
        }

        function restoreEmpty() {
            resetStream();
            if (empty) {
                stream.appendChild(empty);
                empty.style.display = '';
            }
        }

        function cancelHydrate() {
            loadGen += 1;
            hydrating = false;
            clearLoading();
        }

        function appendMsg(role, content, meta) {
            hideEmpty();
            meta = meta || {};
            var wrap = document.createElement('div');
            wrap.className = 'ai-msg' + (role === 'user' ? ' is-user' : ' is-bot');
            var avatar = '<div class="ai-avatar"><i class="fas fa-' + (role === 'user' ? 'user' : 'wand-magic-sparkles') + '"></i></div>';
            if (role !== 'user') {
                content = String(content || '')
                    .replace(/<<<CHART>>>[\s\S]*?<<<END>>>/gi, '')
                    .replace(/```(?:chart|json-chart)[\s\S]*?```/gi, '');
            }
            var body = role === 'user' ? escapeHtml(content).replace(/\n/g, '<br>') : renderMarkdown(content);
            var extra = '';
            if (role === 'assistant') {
                extra += metaBarHtml(meta);
                extra += insightsHtml(meta.insights);
                extra += '<div class="ai-bubble">' + body + '</div>';
                if (meta.action) extra += actionCardHtml(meta.action);
                extra += '<div class="ai-charts" data-ai-charts-slot></div>';
                extra += sourcesHtml(meta.sources);
                extra += followupsHtml(meta.followups);
                if (meta.messageId) {
                    var fb = meta.feedback === 1 || meta.feedback === -1 ? meta.feedback : 0;
                    extra += '<div class="ai-fb" data-mid="' + meta.messageId + '" role="group" aria-label="' + escapeHtml(tt('ai.rate', 'ให้คะแนนคำตอบ')) + '">' +
                        '<button type="button" data-rate="1" class="' + (fb === 1 ? 'is-on' : '') + '" aria-pressed="' + (fb === 1) + '" aria-label="' + escapeHtml(tt('ai.useful', 'มีประโยชน์')) + '" title="' + escapeHtml(tt('ai.useful', 'มีประโยชน์')) + '"><i class="far fa-thumbs-up"></i></button>' +
                        '<button type="button" data-rate="-1" class="' + (fb === -1 ? 'is-on' : '') + '" aria-pressed="' + (fb === -1) + '" aria-label="' + escapeHtml(tt('ai.not_useful', 'ยังไม่ตรง')) + '" title="' + escapeHtml(tt('ai.not_useful', 'ยังไม่ตรง')) + '"><i class="far fa-thumbs-down"></i></button>' +
                        '</div>';
                }
                wrap.innerHTML = avatar + '<div class="ai-msg-body">' + extra + '</div>';
            } else {
                wrap.innerHTML = avatar + '<div class="ai-msg-body"><div class="ai-bubble">' + body + '</div></div>';
            }
            stream.appendChild(wrap);
            if (role === 'assistant') mountCharts(wrap, meta.charts);
            if (meta.action && meta.action.id) retireActions(meta.action.id);
            // ข้อความของผู้ใช้เอง / ประวัติที่กำลังโหลด → เลื่อนลงล่างเสมอ; คำตอบบอทเลื่อนเฉพาะเมื่อผู้ใช้อยู่ใกล้ล่างอยู่แล้ว
            scrollBottom(role === 'user' || meta.forceScroll);
            return wrap;
        }

        var THINK_STEPS = [
            tt('ai.thinking.1', 'กำลังเข้าใจคำถาม…'),
            tt('ai.thinking.2', 'ดึงข้อมูลจากระบบ…'),
            tt('ai.thinking.3', 'ค้นเอกสาร knowledge base…'),
            tt('ai.thinking.4', 'วิเคราะห์และเรียบเรียงคำตอบ…')
        ];

        function typing() {
            var el = document.createElement('div');
            el.className = 'ai-msg is-bot is-thinking';
            el.setAttribute('data-typing', '1');
            el.innerHTML =
                '<div class="ai-msg-body"><div class="ai-think" role="status">' +
                '<span class="ai-think-shine" data-think-label>' + THINK_STEPS[0] + '</span>' +
                '</div></div>';
            stream.appendChild(el);
            scrollBottom(true);
            var label = el.querySelector('[data-think-label]');
            var step = 0;
            el._timer = setInterval(function () {
                if (!label || !label.isConnected) return;
                label.classList.add('is-out');
                window.setTimeout(function () {
                    if (!label.isConnected) return;
                    step = (step + 1) % THINK_STEPS.length;
                    label.textContent = THINK_STEPS[step];
                    label.classList.remove('is-out');
                }, 220);
            }, 1700);
            activeTyping = el;
            return el;
        }

        function clearTyping(el) {
            if (!el) return;
            if (el._timer) clearInterval(el._timer);
            if (el.parentNode) el.parentNode.removeChild(el);
            if (activeTyping === el) activeTyping = null;
        }

        function autosize() {
            if (!input) return;
            input.style.height = 'auto';
            input.style.height = Math.min(input.scrollHeight, 140) + 'px';
        }

        function upsertConvItem(id, title) {
            if (!convList || !id) return;
            var existing = convList.querySelector('[data-ai-conv="' + id + '"]');
            if (existing) {
                var span = existing.querySelector('span');
                if (span && title) span.textContent = title;
                return;
            }
            var item = document.createElement('div');
            item.className = 'ai-conv-item is-active';
            item.setAttribute('data-ai-conv', id);
            item.setAttribute('role', 'button');
            item.setAttribute('tabindex', '0');
            var span2 = document.createElement('span');
            span2.textContent = title || tt('ai.new_title', 'บทสนทนาใหม่');
            var del = document.createElement('button');
            del.type = 'button';
            del.className = 'ai-conv-del';
            del.setAttribute('data-ai-del', id);
            del.setAttribute('aria-label', tt('ai.delete_chat', 'ลบบทสนทนา'));
            del.title = tt('ai.delete', 'ลบ');
            del.innerHTML = '<i class="fas fa-trash"></i>';
            item.appendChild(span2);
            item.appendChild(del);
            var placeholder = convList.querySelector('[data-ai-conv-empty]');
            if (placeholder) placeholder.parentNode.removeChild(placeholder);
            convList.querySelectorAll('[data-ai-conv]').forEach(function (b) { b.classList.remove('is-active'); });
            convList.insertBefore(item, convList.firstChild);
        }

        function send(text) {
            text = (text || '').trim();
            if (!text || busy) return;
            if (hydrating) {
                pendingSend = text;
                if (input) { input.value = ''; autosize(); }
                return;
            }
            pendingSend = '';
            busy = true;
            appendMsg('user', text);
            if (input) { input.value = ''; autosize(); }
            var tip = typing();
            var btn = form && form.querySelector('[type="submit"]');
            if (btn) btn.disabled = true;
            var sentIn = convId; // ถ้าผู้ใช้สลับบทสนทนาระหว่างรอ อย่าเอาคำตอบไปแปะผิดห้อง
            fetch(sendUrl, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'X-CSRFToken': csrfToken()
                },
                body: JSON.stringify({ message: text, conversation_id: convId || null })
            }).then(function (r) {
                // 429 (rate limit) / 5xx อาจไม่ใช่ JSON — แปลงเป็นข้อความอ่านได้แทน "เชื่อมต่อไม่สำเร็จ"
                return r.json().catch(function () {
                    return { ok: false, message: r.status === 429
                        ? tt('ai.err.rate', 'ถามถี่เกินไป กรุณารอสักครู่แล้วลองใหม่')
                        : (r.status === 403 ? tt('ai.err.session', 'เซสชันหมดอายุหรือไม่มีสิทธิ์ กรุณารีเฟรชหน้า') : tt('ai.err.http', 'ระบบขัดข้อง ({status}) กรุณาลองใหม่', { status: r.status })) };
                });
            }).then(function (d) {
                clearTyping(tip);
                if (String(convId || '') !== String(sentIn || '')) return; // สลับห้องไปแล้ว
                if (!d.ok) {
                    appendMsg('assistant', d.message || tt('ai.err.generic', 'เกิดข้อผิดพลาด'));
                    return;
                }
                rememberConv(d.conversation_id);
                if (titleEl && d.title) titleEl.textContent = d.title;
                appendMsg('assistant', d.answer, {
                    sources: d.sources,
                    messageId: d.message_id,
                    followups: d.followups,
                    insights: d.insights,
                    charts: d.charts,
                    depth: d.depth,
                    tools: d.tools,
                    latency_ms: d.latency_ms,
                    action: d.action
                });
                showBanner(d.draft_banner);
                upsertConvItem(convId, d.title);
            }).catch(function () {
                clearTyping(tip);
                if (String(convId || '') !== String(sentIn || '')) return;
                appendMsg('assistant', tt('ai.err.connect', 'เชื่อมต่อไม่สำเร็จ กรุณาลองใหม่'));
            }).finally(function () {
                busy = false;
                if (btn) btn.disabled = false;
                if (input) input.focus();
            });
        }

        if (form) {
            form.addEventListener('submit', function (e) {
                e.preventDefault();
                send(input && input.value);
            });
        }
        if (input) {
            input.addEventListener('keydown', function (e) {
                if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
                    e.preventDefault();
                    send(input.value);
                }
            });
            input.addEventListener('input', autosize);
        }
        root.querySelectorAll('[data-ai-chip]').forEach(function (chip) {
            chip.addEventListener('click', function () {
                send(chip.getAttribute('data-ai-chip') || chip.textContent);
            });
        });

        var carPop = document.querySelector('.ai-car-pop');
        if (!carPop) {
            carPop = document.createElement('div');
            carPop.className = 'ai-car-pop';
            carPop.setAttribute('role', 'tooltip');
            carPop.hidden = true;
            carPop.innerHTML = '<img alt=""><strong></strong><small>รูปตัวอย่าง</small>';
            document.body.appendChild(carPop);
        }
        var carPopBtn = null;
        function placeCarPop(btn) {
            var rect = btn.getBoundingClientRect();
            var width = 248;
            var height = carPop.offsetHeight || 190;
            var left = rect.left + (rect.width / 2) - (width / 2);
            left = Math.max(8, Math.min(left, window.innerWidth - width - 8));
            var top = rect.top - height - 10;
            if (top < 8) top = Math.min(rect.bottom + 10, window.innerHeight - height - 8);
            carPop.style.left = left + 'px';
            carPop.style.top = top + 'px';
        }
        function showCarPop(btn) {
            var src = btn.getAttribute('data-image');
            if (!src) return;
            var img = carPop.querySelector('img');
            var cap = carPop.querySelector('strong');
            var label = (btn.querySelector('b') && btn.querySelector('b').textContent) || '';
            if (img.getAttribute('src') !== src) img.setAttribute('src', src);
            img.alt = label;
            cap.textContent = label;
            carPop.hidden = false;
            carPopBtn = btn;
            placeCarPop(btn);
            requestAnimationFrame(function () { carPop.classList.add('is-on'); });
        }
        function hideCarPop() {
            carPop.classList.remove('is-on');
            carPop.hidden = true;
            carPopBtn = null;
        }
        stream.addEventListener('pointerover', function (e) {
            if (e.pointerType === 'touch') return;
            var btn = e.target.closest('[data-image]');
            if (!btn || !stream.contains(btn)) return;
            showCarPop(btn);
        });
        stream.addEventListener('pointerout', function (e) {
            var btn = e.target.closest('[data-image]');
            if (!btn || (e.relatedTarget && btn.contains(e.relatedTarget))) return;
            hideCarPop();
        });
        stream.addEventListener('focusin', function (e) {
            var btn = e.target.closest('[data-image]');
            if (btn && stream.contains(btn)) showCarPop(btn);
        });
        stream.addEventListener('focusout', hideCarPop);
        stream.addEventListener('scroll', function () {
            if (carPopBtn && stream.contains(carPopBtn)) placeCarPop(carPopBtn);
            else hideCarPop();
        }, { passive: true });
        if (carPop.querySelector('img')) {
            carPop.querySelector('img').addEventListener('load', function () {
                if (carPopBtn) placeCarPop(carPopBtn);
            });
        }

        stream.addEventListener('keydown', function (e) {
            if (e.key !== 'Enter' || e.shiftKey || e.isComposing) return;
            var input = e.target.closest ? e.target.closest('.ai-need input') : null;
            if (!input || !stream.contains(input)) return;
            e.preventDefault();
            var go = input.closest('.ai-need').querySelector('[data-ai-act-fill]');
            if (go) go.click();
        });

        stream.addEventListener('click', function (e) {
            hideCarPop();
            var actBtn = e.target.closest('[data-ai-act-confirm], [data-ai-act-cancel], [data-ai-act-choice], [data-ai-act-when], [data-ai-act-fill]');
            if (actBtn) {
                var card = actBtn.closest('[data-ai-act]');
                if (!card || card.classList.contains('is-busy') || card.classList.contains('is-stale')) return;
                var id = card.getAttribute('data-ai-act');
                var token = card.getAttribute('data-token') || '';
                var op = actBtn.hasAttribute('data-ai-act-confirm') ? 'confirm' : (actBtn.hasAttribute('data-ai-act-cancel') ? 'cancel' : 'choose');
                var body = { token: token };
                if (actBtn.hasAttribute('data-ai-act-fill')) {
                    var box = actBtn.closest('.ai-need');
                    var input = box ? box.querySelector('input') : null;
                    var typed = input ? input.value.trim() : '';
                    if (!typed) {
                        toast(actBtn.getAttribute('data-field') === 'phone' ? 'กรอกเบอร์ติดต่อ' : 'กรอกจุดหมายปลายทาง', false);
                        if (input) input.focus();
                        return;
                    }
                    body.field = actBtn.getAttribute('data-field');
                    body.value = typed;
                } else if (actBtn.hasAttribute('data-ai-act-when')) {
                    var when = actBtn.closest('[data-ai-when]');
                    var date = when.querySelector('[name="date"]').value;
                    var startAt = when.querySelector('[name="start"]').value;
                    var endAt = when.querySelector('[name="end"]').value;
                    if (!date || !startAt || !endAt) {
                        toast('เลือกวันที่ เวลาเริ่ม และเวลาสิ้นสุด', false);
                        return;
                    }
                    body.field = 'when';
                    body.value = 'custom:' + date + '|' + startAt + '|' + endAt;
                } else if (op === 'choose') {
                    body.field = actBtn.getAttribute('data-field');
                    body.value = actBtn.getAttribute('data-value');
                }
                card.classList.add('is-busy');
                fetch(actionEndpoint(id, op), {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken() },
                    body: JSON.stringify(body)
                }).then(function (r) { return r.json().catch(function () { return { ok: false, message: 'ระบบขัดข้อง' }; }); })
                .then(function (d) {
                    card.classList.remove('is-busy');
                    if (d.action) {
                        var fresh = document.createElement('div');
                        fresh.innerHTML = actionCardHtml(d.action);
                        if (fresh.firstChild) card.replaceWith(fresh.firstChild);
                        if (d.action.status === 'confirmed' || d.action.status === 'cancelled' || d.action.status === 'failed') {
                            showBanner(null);
                        }
                    }
                    if (d.message) toast(d.message, !!d.ok);
                    else if (d.ok && op === 'confirm') toast('บันทึกแล้ว', true);
                    else if (d.ok && op === 'cancel') toast('ยกเลิกร่างแล้ว', true);
                }).catch(function () {
                    card.classList.remove('is-busy');
                    toast('เชื่อมต่อไม่สำเร็จ', false);
                });
                return;
            }
            var follow = e.target.closest('[data-ai-follow]');
            if (follow) {
                send(follow.getAttribute('data-ai-follow'));
                return;
            }
            var btn = e.target.closest('[data-rate]');
            if (!btn) return;
            var wrap = btn.closest('[data-mid]');
            if (!wrap) return;
            fetch(feedbackUrl, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken() },
                body: JSON.stringify({ message_id: wrap.getAttribute('data-mid'), rating: parseInt(btn.getAttribute('data-rate'), 10) })
            }).then(function (r) {
                if (!r.ok) return;
                wrap.querySelectorAll('button').forEach(function (b) {
                    b.classList.remove('is-on');
                    b.setAttribute('aria-pressed', 'false');
                });
                btn.classList.add('is-on');
                btn.setAttribute('aria-pressed', 'true');
            }).catch(function () {});
        });

        function convItemUrl(id) {
            // data-conv-url เป็น url_for(..., conversation_id=0) → แทนเลข 0 ท้าย path เท่านั้น
            return convUrl.replace(/\/0(?=$|\?)/, '/' + encodeURIComponent(id));
        }

        function openConv(id, item, fallbacks) {
            if (busy) return; // ระหว่างรอคำตอบ อย่าสลับห้อง — กันคำตอบไปโผล่ผิดบทสนทนา
            if (!id) return;
            var hasMsgs = !!(stream && stream.querySelector('.ai-msg'));
            if (String(convId || '') === String(id) && hasMsgs && !hydrating) {
                setSideOpen(false);
                return;
            }
            var gen = ++loadGen;
            hydrating = true;
            showLoading();
            fetch(convItemUrl(id), { credentials: 'same-origin' }).then(function (r) {
                if (!r.ok) throw new Error('http ' + r.status);
                return r.json();
            }).then(function (d) {
                if (gen !== loadGen || busy) return;
                if (!d.ok) throw new Error('fail');
                rememberConv(d.id);
                resetStream();
                if (titleEl) titleEl.textContent = d.title || tt('ai.conversations', 'บทสนทนา');
                var hist = (d.messages || []).filter(function (m) {
                    return m.role === 'user' || m.role === 'assistant';
                });
                if (hist.length > 80) hist = hist.slice(hist.length - 80);
                if (!hist.length && empty) {
                    stream.appendChild(empty);
                    empty.style.display = '';
                }
                var lastAssist = -1;
                hist.forEach(function (m, i) { if (m.role === 'assistant') lastAssist = i; });
                hist.forEach(function (m, i) {
                    appendMsg(m.role, m.content, {
                        sources: m.sources,
                        messageId: m.role === 'assistant' ? m.id : null,
                        feedback: m.feedback,
                        followups: i === lastAssist ? m.followups : [],
                        insights: m.insights,
                        charts: m.charts,
                        depth: m.depth,
                        tools: m.tools,
                        action: m.action,
                        forceScroll: true
                    });
                });
                root.querySelectorAll('[data-ai-conv]').forEach(function (b) { b.classList.remove('is-active'); });
                if (item) item.classList.add('is-active');
                setSideOpen(false);
            }).catch(function () {
                if (gen !== loadGen || busy) return;
                if (String(storeGet('conv')) === String(id)) rememberConv('');
                var next = (fallbacks || []).filter(function (x) {
                    return x && String(x) !== String(id);
                })[0];
                if (next) {
                    openConv(next, null, (fallbacks || []).filter(function (x) { return String(x) !== String(id); }));
                    return;
                }
                if (!stream.querySelector('.ai-msg')) restoreEmpty();
            }).finally(function () {
                if (gen === loadGen) {
                    hydrating = false;
                    clearLoading();
                    if (pendingSend && !busy) {
                        var queued = pendingSend;
                        pendingSend = '';
                        send(queued);
                    }
                }
            });
        }

        if (convList) {
            convList.addEventListener('click', function (e) {
                var del = e.target.closest('[data-ai-del]');
                if (del) {
                    e.stopPropagation();
                    var delId = del.getAttribute('data-ai-del');
                    if (!confirm(tt('ai.confirm_delete', 'ลบบทสนทนานี้?'))) return;
                    fetch(convItemUrl(delId), {
                        method: 'DELETE',
                        headers: { 'X-CSRFToken': csrfToken() }
                    }).then(function (r) {
                        if (!r.ok) { alert(tt('ai.err.delete', 'ลบบทสนทนาไม่สำเร็จ กรุณาลองใหม่')); return; }
                        var row = del.closest('[data-ai-conv]');
                        if (row && row.parentNode) row.parentNode.removeChild(row);
                        if (String(convId) === String(delId)) {
                            rememberConv('');
                            if (root.querySelector('[data-ai-new]')) {
                                root.querySelector('[data-ai-new]').click();
                            }
                        }
                    }).catch(function () {});
                    return;
                }
                var item = e.target.closest('[data-ai-conv]');
                if (item) openConv(item.getAttribute('data-ai-conv'), item);
            });
            convList.addEventListener('keydown', function (e) {
                if (e.key !== 'Enter' && e.key !== ' ') return;
                var item = e.target.closest('[data-ai-conv]');
                if (!item || e.target.closest('[data-ai-del]')) return;
                e.preventDefault();
                openConv(item.getAttribute('data-ai-conv'), item);
            });
        }

        // PDPA: ลบประวัติแชททั้งหมดของฉัน
        root.querySelectorAll('[data-ai-purge]').forEach(function (btn) {
            btn.addEventListener('click', function () {
                if (busy) return;
                if (!confirm(tt('ai.confirm_purge', 'ลบประวัติแชททั้งหมดของคุณ? การกระทำนี้ย้อนกลับไม่ได้'))) return;
                btn.disabled = true;
                fetch(btn.getAttribute('data-url'), {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken() },
                    body: '{}'
                }).then(function (r) {
                    if (!r.ok) throw new Error('http ' + r.status);
                    return r.json();
                }).then(function (d) {
                    if (!d.ok) throw new Error('fail');
                    if (convList) {
                        convList.querySelectorAll('[data-ai-conv]').forEach(function (row) { row.parentNode.removeChild(row); });
                        var ph = convList.querySelector('[data-ai-conv-empty]');
                        if (!ph) {
                            ph = document.createElement('div');
                            ph.className = 'ai-conv-empty';
                            ph.setAttribute('data-ai-conv-empty', '');
                            convList.appendChild(ph);
                        }
                        ph.textContent = tt('ai.purged', 'ลบประวัติแล้ว {n} บทสนทนา', { n: (d.deleted || 0) });
                    }
                    var fresh = root.querySelector('[data-ai-new]');
                    if (fresh) fresh.click();
                }).catch(function () {
                    alert(tt('ai.err.purge', 'ลบข้อมูลไม่สำเร็จ กรุณาลองใหม่'));
                }).finally(function () { btn.disabled = false; });
            });
        });

        root.querySelectorAll('[data-ai-new]').forEach(function (btn) {
            btn.addEventListener('click', function () {
                if (busy) return;
                pendingSend = '';
                cancelHydrate();
                rememberConv('');
                resetStream();
                if (empty) {
                    stream.appendChild(empty);
                    empty.style.display = '';
                }
                if (titleEl) titleEl.textContent = tt('ai.org_title', 'ผู้ช่วยองค์กร');
                root.querySelectorAll('[data-ai-conv]').forEach(function (b) { b.classList.remove('is-active'); });
                setSideOpen(false);
                if (input) input.focus();
            });
        });

        root.querySelectorAll('[data-ai-side-toggle]').forEach(function (btn) {
            btn.addEventListener('click', function (e) {
                e.stopPropagation();
                setSideOpen(!side.classList.contains('is-open'));
            });
        });
        root.addEventListener('click', function (e) {
            if (!side || !side.classList.contains('is-open')) return;
            if (side.contains(e.target) || e.target.closest('[data-ai-side-toggle]')) return;
            if (window.matchMedia('(max-width: 860px)').matches) setSideOpen(false);
        });
        document.addEventListener('keydown', function (e) {
            if (e.key === 'Escape' && side && side.classList.contains('is-open')) setSideOpen(false);
        });

        function bootChat() {
            var q = '';
            try { q = new URLSearchParams(window.location.search).get('c') || ''; } catch (e) {}
            var saved = storeGet('conv');
            var first = convList && convList.querySelector('[data-ai-conv]');
            var firstId = first ? first.getAttribute('data-ai-conv') : '';
            var bootId = q || saved || firstId;
            var fallbacks = [saved, firstId].filter(function (x, i, arr) {
                return x && String(x) !== String(bootId) && arr.indexOf(x) === i;
            });
            if (!bootId) {
                if (inDock && listUrl) {
                    fetch(listUrl, { credentials: 'same-origin' }).then(function (r) { return r.json(); }).then(function (d) {
                        var item = (d.items || [])[0];
                        if (item && item.id) openConv(item.id);
                    }).catch(function () {});
                }
                return;
            }
            var row = convList ? convList.querySelector('[data-ai-conv="' + bootId + '"]') : null;
            openConv(bootId, row, fallbacks);
        }
        root._aiBoot = bootChat;
        if (!inDock) bootChat();
    }

    document.addEventListener('DOMContentLoaded', function () {
        document.querySelectorAll('[data-ai-root]').forEach(initChat);
        var fab = document.getElementById('aiFab');
        var dock = document.getElementById('aiDock');
        if (!fab || !dock) return;

        function syncGrowBtn(expanded) {
            var btn = dock.querySelector('[data-ai-dock-grow]');
            if (!btn) return;
            btn.setAttribute('aria-pressed', expanded ? 'true' : 'false');
            btn.title = expanded ? tt('ai.shrink_dock', 'ย่อกล่องแชท') : tt('ai.expand_dock', 'ขยายกล่องแชท');
            btn.setAttribute('aria-label', btn.title);
            var ic = btn.querySelector('i');
            if (ic) ic.className = expanded ? 'fas fa-compress' : 'fas fa-expand';
        }
        function setDockExpanded(on) {
            dock.classList.toggle('is-expanded', !!on);
            try {
                var uid = dock.getAttribute('data-user-id') || 'anon';
                localStorage.setItem('ai.chat.v1.' + uid + '.dockSize', on ? '1' : '0');
            } catch (e) {}
            syncGrowBtn(!!on);
        }
        function setDockOpen(open) {
            var wasOpen = dock.classList.contains('is-open');
            dock.classList.toggle('is-open', open);
            fab.classList.toggle('is-open', open);
            document.body.classList.toggle('ai-dock-noscroll', open);
            fab.setAttribute('aria-expanded', open ? 'true' : 'false');
            dock.setAttribute('aria-hidden', open ? 'false' : 'true');
            if (open) {
                if (typeof dock._aiBoot === 'function' && !dock._aiBooted) {
                    dock._aiBooted = true;
                    dock._aiBoot();
                }
                var input = dock.querySelector('[data-ai-input]');
                if (input) setTimeout(function () { input.focus(); }, 120);
            } else if (wasOpen) {
                fab.focus(); // คืนโฟกัสให้ปุ่มเปิด (a11y)
            }
        }
        try {
            var uid0 = dock.getAttribute('data-user-id') || 'anon';
            if (localStorage.getItem('ai.chat.v1.' + uid0 + '.dockSize') === '1') {
                setDockExpanded(true);
            }
        } catch (e) {}
        var growBtn = dock.querySelector('[data-ai-dock-grow]');
        if (growBtn) {
            growBtn.addEventListener('click', function () {
                setDockExpanded(!dock.classList.contains('is-expanded'));
            });
        }

        // Focus trap แบบเบา ๆ: Tab วนอยู่ใน dock ขณะเปิด
        dock.addEventListener('keydown', function (e) {
            if (e.key !== 'Tab' || !dock.classList.contains('is-open')) return;
            var focusables = dock.querySelectorAll('button, [href], input, textarea, select, [tabindex]:not([tabindex="-1"])');
            var list = Array.prototype.filter.call(focusables, function (el) { return !el.disabled && el.offsetParent !== null; });
            if (!list.length) return;
            var first = list[0], last = list[list.length - 1];
            if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
            else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
        });

        fab.addEventListener('click', function () {
            setDockOpen(!dock.classList.contains('is-open'));
        });

        var close = dock.querySelector('[data-ai-dock-close]');
        if (close) close.addEventListener('click', function () { setDockOpen(false); });

        document.addEventListener('keydown', function (e) {
            if (e.key !== 'Escape' || !dock.classList.contains('is-open')) return;
            if (dock.classList.contains('is-expanded')) {
                setDockExpanded(false);
                return;
            }
            setDockOpen(false);
        });
    });
})();
