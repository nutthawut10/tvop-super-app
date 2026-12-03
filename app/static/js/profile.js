(function () {
    'use strict';

    const CFG = window.PROFILE_CONFIG || {};
    const EN = (CFG.lang || document.documentElement.lang || 'th').indexOf('en') === 0;
    const L = EN ? {
        learning: 'In progress', done: 'Completed', certs: 'Certificates', ideas: 'Kaizen',
        cars: 'Car bookings', orders: 'Oil orders', claims: 'Pickups', streak: 'Streak',
        bottles: 'Bottles', missed: 'Missed months', emptyOil: 'No pickup history yet',
        emptyCourse: 'No course in progress', openLms: 'Open learning', emptyCar: 'No car bookings yet',
        emptyKz: 'No Kaizen ideas yet', emptySales: 'No oil orders yet', emptyUni: 'No uniform request yet',
        sizes: 'Saved sizes', points: 'pts', shirts: 'shirts', pants: 'pants',
        assessed: 'Assessed', passed: 'On target', develop: 'To develop', idp: 'Open plans',
        emptySkill: 'No skill assessment for this account yet', openSkill: 'Open matrix',
        emptyLogin: 'No sign-in history yet', loadFail: 'Could not load this section',
        saved: 'Thai name saved', badges: 'Badges', uni: 'Uniform', recorded: 'Recorded amount',
        emptyLatest: 'Nothing here yet'
    } : {
        learning: 'กำลังเรียน', done: 'เรียนจบ', certs: 'ใบประกาศ', ideas: 'Kaizen',
        cars: 'จองรถ', orders: 'สั่งน้ำมัน', claims: 'ครั้งที่เบิก', streak: 'เดือนต่อเนื่อง',
        bottles: 'ขวดทั้งหมด', missed: 'เดือนที่พลาด', emptyOil: 'ยังไม่มีข้อมูลการเบิก',
        emptyCourse: 'ยังไม่มีหลักสูตรที่กำลังเรียน', openLms: 'ไปศูนย์การเรียนรู้', emptyCar: 'ยังไม่มีประวัติจองรถ',
        emptyKz: 'ยังไม่มีไอเดีย Kaizen', emptySales: 'ยังไม่มีคำสั่งซื้อน้ำมัน', emptyUni: 'ยังไม่มีคำขอชุด',
        sizes: 'ไซซ์ที่บันทึกไว้', points: 'คะแนน', shirts: 'เสื้อ', pants: 'กางเกง',
        assessed: 'ประเมินแล้ว', passed: 'ถึงเกณฑ์', develop: 'ต้องพัฒนา', idp: 'แผนที่เปิดอยู่',
        emptySkill: 'ยังไม่มีการประเมินสมรรถนะของบัญชีนี้', openSkill: 'เปิด Skill Matrix',
        emptyLogin: 'ยังไม่มีข้อมูลการเข้าสู่ระบบ', loadFail: 'โหลดข้อมูลไม่สำเร็จ',
        saved: 'บันทึกชื่อภาษาไทยแล้ว', badges: 'เหรียญ', uni: 'ยูนิฟอร์ม', recorded: 'ยอดที่บันทึกไว้',
        emptyLatest: 'ยังไม่มีรายการ'
    };

    let oilChart = null;
    const charts = {};
    const chartQueue = {};

    function isPanelOn(name) {
        const panel = document.querySelector('[data-panel="' + name + '"]');
        return !!(panel && !panel.hidden);
    }
    function queueChart(panel, draw) {
        if (isPanelOn(panel)) requestAnimationFrame(draw);
        else {
            chartQueue[panel] = chartQueue[panel] || [];
            chartQueue[panel].push(draw);
        }
    }
    function playCharts(panel) {
        (chartQueue[panel] || []).forEach(function (draw) { draw(); });
        chartQueue[panel] = [];
        const root = document.querySelector('[data-panel="' + panel + '"]');
        if (!root) return;
        root.querySelectorAll('.pf-bar-fill, .pf-mix-fill, .course-bar-fill').forEach(function (bar) {
            if (bar.hasAttribute('data-w')) bar.style.width = (bar.getAttribute('data-w') || 0) + '%';
        });
        root.querySelectorAll('.pf-ring-val').forEach(function (path) {
            const p = Math.max(0, Math.min(100, Number(path.getAttribute('data-p')) || 0));
            path.setAttribute('stroke-dasharray', p + ' 100');
        });
        Object.keys(charts).forEach(function (id) {
            if (root.querySelector('#' + CSS.escape(id)) && charts[id]) charts[id].resize();
        });
        if (oilChart && panel === 'oil') oilChart.resize();
    }
    function doughnut(panel, canvasId, rows) {
        const clean = (rows || []).filter(function (row) { return row && row.count; });
        if (!clean.length) return '';
        queueChart(panel, function () {
            const canvas = document.getElementById(canvasId);
            if (!canvas || typeof Chart === 'undefined') return;
            if (charts[canvasId]) charts[canvasId].destroy();
            const colors = ['#6366f1', '#10b981', '#f59e0b', '#ef4444', '#0ea5e9', '#94a3b8', '#8b5cf6'];
            charts[canvasId] = new Chart(canvas, {
                type: 'doughnut',
                data: {
                    labels: clean.map(function (row) { return row.label; }),
                    datasets: [{ data: clean.map(function (row) { return row.count; }), backgroundColor: colors.slice(0, clean.length), borderWidth: 0, hoverOffset: 6 }]
                },
                options: {
                    responsive: true, maintainAspectRatio: false, cutout: '68%',
                    animation: { animateRotate: true, duration: 700 },
                    plugins: { legend: { position: 'bottom', labels: { boxWidth: 8, padding: 10, font: { size: 11 }, color: isDark() ? '#cbd5e1' : '#475569' } } }
                }
            });
        });
        return '<div class="pf-donut"><canvas id="' + canvasId + '"></canvas></div>';
    }
    function showTab(name) {
        document.querySelectorAll('.pf-tab').forEach(function (btn) {
            const on = btn.getAttribute('data-tab') === name;
            btn.classList.toggle('is-on', on);
            btn.setAttribute('aria-selected', on ? 'true' : 'false');
            btn.tabIndex = on ? 0 : -1;
        });
        document.querySelectorAll('.pf-panel').forEach(function (panel) {
            const on = panel.getAttribute('data-panel') === name;
            panel.classList.remove('is-on');
            if (on) {
                panel.hidden = false;
                void panel.offsetWidth;
                panel.classList.add('is-on');
            } else {
                panel.hidden = true;
            }
        });
        requestAnimationFrame(function () { playCharts(name); });
    }

    function csrfToken() {
        return CFG.csrfToken || document.querySelector('meta[name="csrf-token"]')?.content || '';
    }
    function escapeHtml(text) {
        const el = document.createElement('div');
        el.textContent = text == null ? '' : String(text);
        return el.innerHTML;
    }
    function setHtml(id, html) {
        const el = document.getElementById(id);
        if (el) el.innerHTML = html;
    }
    function showError(id) { setHtml(id, '<div class="pf-error"><i class="fas fa-exclamation-circle"></i>' + escapeHtml(L.loadFail) + '</div>'); }
    function isDark() { return document.body.classList.contains('dark-mode'); }
    function toast(text) {
        const el = document.getElementById('pfToast');
        if (!el) return;
        el.textContent = text;
        el.classList.add('show');
        setTimeout(function () { el.classList.remove('show'); }, 2200);
    }
    function tag(status, label) {
        const map = { pending: 'amber', approved: 'green', paid: 'green', received: 'green', ready: 'green', confirmed: 'green', rejected: 'red', cancelled: 'gray', packing: 'blue', submitted: 'amber', pending_admin: 'amber', pending_supervisor: 'blue', implemented: 'green' };
        return '<span class="pf-tag pf-tag-' + (map[status] || 'gray') + '">' + escapeHtml(label || status || '') + '</span>';
    }

    function previewAndSubmit(input) {
        if (!input.files || !input.files[0]) return;
        const file = input.files[0];
        if (file.size > 5 * 1024 * 1024) { alert(EN ? 'File is larger than 5MB' : 'ไฟล์ใหญ่เกินไป (สูงสุด 5MB)'); input.value = ''; return; }
        if (!file.type.startsWith('image/')) { alert(EN ? 'Please choose an image' : 'กรุณาเลือกไฟล์รูปภาพ'); input.value = ''; return; }
        const reader = new FileReader();
        reader.onload = function (e) {
            const letter = document.getElementById('avatarLetter');
            if (letter) letter.outerHTML = '<img src="' + e.target.result + '" alt="Profile" class="pf-avatar-img" id="avatarPreview">';
            else {
                const img = document.getElementById('avatarPreview');
                if (img) img.src = e.target.result;
            }
            document.getElementById('uploadForm').submit();
        };
        reader.readAsDataURL(file);
    }
    window.previewAndSubmit = previewAndSubmit;

    function kpi(icon, value, label, href) {
        return '<a class="pf-kpi" href="' + escapeHtml(href || '#') + '"><i class="fas ' + icon + '"></i><div class="pf-kpi-val" data-n="' + (value || 0) + '">0</div><div class="pf-kpi-label">' + escapeHtml(label) + '</div></a>';
    }
    function renderSummary(summary) {
        const row = document.getElementById('kpiRow');
        if (!row || !summary) return;
        row.innerHTML = [
            kpi('fa-oil-can', summary.oil_claims, L.claims, CFG.oilDash),
            kpi('fa-graduation-cap', summary.lms_completed, L.done, CFG.lmsCatalog),
            kpi('fa-certificate', summary.certificates, L.certs, CFG.lmsCatalog),
            kpi('fa-lightbulb', summary.kaizen, L.ideas, CFG.kaizenMy),
            kpi('fa-car', summary.car_total, L.cars, CFG.carMy),
            kpi('fa-shopping-bag', summary.oil_sales, L.orders, CFG.salesShop)
        ].join('');
        row.querySelectorAll('.pf-kpi-val').forEach(function (el) {
            const target = Number(el.getAttribute('data-n')) || 0;
            const start = performance.now();
            function tick(now) {
                const p = Math.min(1, (now - start) / 500);
                el.textContent = String(Math.round(target * (1 - Math.pow(1 - p, 3))));
                if (p < 1) requestAnimationFrame(tick);
            }
            requestAnimationFrame(tick);
        });
    }

    function renderOilStats(oil) {
        const el = document.getElementById('oilContent');
        if (!el) return;
        const hasPeriods = oil && oil.chart_labels && oil.chart_labels.length;
        const noData = !oil || (!hasPeriods && !(oil.total_claims));
        if (noData) { el.innerHTML = '<div class="pf-empty"><i class="fas fa-oil-can"></i>' + escapeHtml(L.emptyOil) + '</div>'; return; }
        let missed = '';
        if (oil.missed && oil.missed.length) {
            missed = '<div class="oil-missed"><div>' + escapeHtml(L.missed) + '</div>' + oil.missed.map(function (m) {
                return '<div>' + escapeHtml(m) + '</div>';
            }).join('') + '</div>';
        }
        el.innerHTML = '<div class="oil-stats">' +
            '<div class="oil-stat"><div class="oil-stat-val" style="color:#6366f1">' + oil.total_claims + '</div><div class="oil-stat-label">' + escapeHtml(L.claims) + '</div></div>' +
            '<div class="oil-stat"><div class="oil-stat-val" style="color:#10b981">' + oil.streak + '</div><div class="oil-stat-label">' + escapeHtml(L.streak) + '</div></div>' +
            '<div class="oil-stat"><div class="oil-stat-val" style="color:#f59e0b">' + oil.total_bottles + '</div><div class="oil-stat-label">' + escapeHtml(L.bottles) + '</div></div></div>' +
            '<div class="oil-chart-wrap"><canvas id="oilChart"></canvas></div>' + missed;
        queueChart('oil', function () {
        if (oilChart) oilChart.destroy();
        const canvas = document.getElementById('oilChart');
        if (!canvas || typeof Chart === 'undefined') return;
        oilChart = new Chart(canvas, {
            type: 'bar',
            data: {
                labels: oil.chart_labels || [],
                datasets: [{
                    data: (oil.chart_data || []).map(function (v) { return v > 0 ? v : 0.45; }),
                    backgroundColor: (oil.chart_data || []).map(function (v) { return v > 0 ? 'rgba(99,102,241,.75)' : 'rgba(148,163,184,.25)'; }),
                    borderRadius: 8, barPercentage: 0.62
                }]
            },
            options: {
                responsive: true, maintainAspectRatio: false,
                plugins: { legend: { display: false }, tooltip: { callbacks: { label: function (c) { const raw = (oil.chart_data || [])[c.dataIndex] || 0; return raw > 0 ? raw + (EN ? ' bottles' : ' ขวด') : (EN ? 'Not claimed' : 'ไม่ได้เบิก'); } } } },
                scales: {
                    x: { grid: { display: false }, ticks: { color: isDark() ? '#94a3b8' : '#94a3b8', font: { size: 9 }, maxRotation: 40 } },
                    y: { display: false, max: 4 }
                }
            }
        });
        });
    }

    function renderCourses(courses) {
        const el = document.getElementById('coursesContent');
        if (!el) return;
        if (!courses || !courses.length) {
            el.innerHTML = '<div class="pf-empty"><i class="fas fa-book-open"></i>' + escapeHtml(L.emptyCourse) + '</div><a class="course-link" href="' + escapeHtml(CFG.lmsCatalog || '#') + '">' + escapeHtml(L.openLms) + '</a>';
            return;
        }
        el.innerHTML = courses.map(function (c) {
            const thumb = c.thumbnail
                ? '<img src="' + escapeHtml(c.thumbnail) + '" class="course-thumb" alt="" data-title="' + escapeHtml((c.title || '?')[0]) + '">'
                : '<div class="course-thumb-placeholder">' + escapeHtml((c.title || '?')[0]) + '</div>';
            return '<a class="course-item" href="' + escapeHtml(c.url || CFG.lmsCatalog || '#') + '">' + thumb +
                '<div class="course-info"><div class="course-title">' + escapeHtml(c.title) + '</div>' +
                '<div class="course-detail">' + (c.total_lessons || 0) + (EN ? ' lessons' : ' บทเรียน') + '</div>' +
                '<div class="course-bar"><div class="course-bar-fill" data-w="' + Math.min(100, c.progress || 0) + '" style="width:0"></div></div>' +
                '<div class="course-pct">' + (c.progress || 0) + '%</div></div></a>';
        }).join('') + '<a class="course-link" href="' + escapeHtml(CFG.lmsCatalog || '#') + '">' + escapeHtml(L.openLms) + '</a>';
        el.querySelectorAll('img.course-thumb').forEach(function (img) {
            function fallback() {
                if (img.dataset.fell) return;
                img.dataset.fell = '1';
                const ph = document.createElement('div');
                ph.className = 'course-thumb-placeholder';
                ph.textContent = img.getAttribute('data-title') || '?';
                img.replaceWith(ph);
            }
            img.addEventListener('error', fallback);
            if (img.complete && img.naturalWidth === 0) fallback();
        });
        if (isPanelOn('lms')) playCharts('lms');
    }

    function renderBadges(badges, achievements, summary) {
        const section = document.getElementById('badgesSection');
        const el = document.getElementById('badgesContent');
        const all = [].concat(badges || [], achievements || []);
        if (summary) summary.badge_count = all.length;
        if (!all.length) { if (section) section.style.display = 'none'; return; }
        if (section) section.style.display = '';
        el.innerHTML = all.map(function (b) {
            return '<div class="pf-badge-item"><div class="pf-badge-icon" style="background:' + escapeHtml(b.color || '#6366f1') + '"><i class="' + escapeHtml(b.icon || 'fas fa-award') + '"></i></div><div><div class="pf-badge-name">' + escapeHtml(b.name) + '</div>' +
                (b.earned_at ? '<div class="pf-badge-date">' + escapeHtml(b.earned_at) + '</div>' : '') + '</div></div>';
        }).join('');
    }

    function renderCarBookings(bookings, statusRows) {
        const el = document.getElementById('carContent');
        if (!el) return;
        const labels = EN
            ? { pending: 'Pending', approved: 'Approved', rejected: 'Rejected', cancelled: 'Cancelled', maintenance: 'Maintenance' }
            : { pending: 'รอดำเนินการ', approved: 'อนุมัติ', rejected: 'ปฏิเสธ', cancelled: 'ยกเลิก', maintenance: 'ซ่อมบำรุง' };
        const chart = doughnut('car', 'carChart', (statusRows || []).map(function (row) {
            return { label: labels[row.status] || row.status, count: row.count };
        }));
        if ((!bookings || !bookings.length) && !chart) { el.innerHTML = '<div class="pf-empty"><i class="fas fa-car"></i>' + escapeHtml(L.emptyCar) + '</div>'; return; }
        el.innerHTML = chart + (bookings || []).map(function (b) {
            return '<div class="car-item"><div class="act-copy"><div class="car-title-row"><span class="car-title">' + escapeHtml(b.title) + '</span>' + tag(b.status, labels[b.status] || b.status) + '</div>' +
                '<div class="car-detail">' + escapeHtml(b.car) + ' · ' + escapeHtml(b.start) + '</div></div></div>';
        }).join('');
    }

    function renderKaizen(block) {
        const el = document.getElementById('kaizenContent');
        if (!el) return;
        const items = (block && block.items) || [];
        const chart = doughnut('kaizen', 'kzChart', (block && block.by_status) || []);
        if (!items.length && !chart) { el.innerHTML = '<div class="pf-empty"><i class="fas fa-lightbulb"></i>' + escapeHtml(L.emptyKz) + '</div>'; return; }
        el.innerHTML = chart + '<div class="oil-stats"><div class="oil-stat"><div class="oil-stat-val" style="color:#6366f1">' + (block.total || 0) + '</div><div class="oil-stat-label">' + escapeHtml(L.ideas) + '</div></div>' +
            '<div class="oil-stat"><div class="oil-stat-val" style="color:#f59e0b">' + (block.points || 0) + '</div><div class="oil-stat-label">' + escapeHtml(L.points) + '</div></div></div>' +
            items.map(function (item) {
                return '<a class="act-item" href="' + escapeHtml(item.url) + '"><div class="act-copy"><div class="act-top"><span class="act-title">' + escapeHtml(item.title) + '</span>' + tag(item.status, item.status_label) + '</div>' +
                    '<div class="act-meta">' + escapeHtml(item.code) + ' · ' + (item.points || 0) + ' ' + escapeHtml(L.points) + '</div></div></a>';
            }).join('');
    }

    function renderSales(block) {
        const el = document.getElementById('salesContent');
        if (!el) return;
        const items = (block && block.items) || [];
        const chart = doughnut('sales', 'salesChart', (block && block.by_status) || []);
        if (!items.length && !chart) { el.innerHTML = '<div class="pf-empty"><i class="fas fa-shopping-bag"></i>' + escapeHtml(L.emptySales) + '</div>'; return; }
        const recorded = ((block && block.by_status) || []).filter(function (row) { return row.status !== 'cancelled'; }).reduce(function (sum, row) { return sum + (row.amount || 0); }, 0);
        const money = recorded ? '<div class="act-meta" style="margin-bottom:8px">' + escapeHtml(L.recorded) + ' · ' + recorded.toLocaleString() + (EN ? ' THB' : ' บาท') + '</div>' : '';
        el.innerHTML = chart + money + items.map(function (item) {
            const amount = item.amount ? item.amount.toLocaleString() + (EN ? ' THB' : ' บาท') : '';
            return '<div class="act-item"><div class="act-copy"><div class="act-top"><span class="act-title">' + escapeHtml(item.no) + '</span>' + tag(item.status, item.status_label) + '</div>' +
                '<div class="act-meta">' + escapeHtml([item.package, amount, item.date].filter(Boolean).join(' · ')) + '</div></div></div>';
        }).join('');
    }

    function renderUniform(block) {
        const el = document.getElementById('uniformContent');
        if (!el) return;
        const items = (block && block.items) || [];
        const sizes = (block && block.sizes) || [];
        const chart = doughnut('uniform', 'uniChart', (block && block.by_status) || []);
        if (!items.length && !sizes.length && !chart) { el.innerHTML = '<div class="pf-empty"><i class="fas fa-shirt"></i>' + escapeHtml(L.emptyUni) + '</div>'; return; }
        const totals = '<div class="oil-stats"><div class="oil-stat"><div class="oil-stat-val" style="color:#6366f1">' + (block.total || 0) + '</div><div class="oil-stat-label">' + escapeHtml(L.uni) + '</div></div>' +
            '<div class="oil-stat"><div class="oil-stat-val" style="color:#0ea5e9">' + (block.shirts || 0) + '</div><div class="oil-stat-label">' + escapeHtml(L.shirts) + '</div></div>' +
            '<div class="oil-stat"><div class="oil-stat-val" style="color:#f59e0b">' + (block.pants || 0) + '</div><div class="oil-stat-label">' + escapeHtml(L.pants) + '</div></div></div>';
        let html = chart + totals + items.map(function (item) {
            return '<a class="act-item" href="' + escapeHtml(item.url) + '"><div class="act-copy"><div class="act-top"><span class="act-title">' + escapeHtml(item.no) + '</span>' + tag(item.status, item.status_label) + '</div>' +
                '<div class="act-meta">' + item.shirts + ' ' + escapeHtml(L.shirts) + ' · ' + item.pants + ' ' + escapeHtml(L.pants) + ' · ' + escapeHtml(item.date) + '</div></div></a>';
        }).join('');
        if (sizes.length) {
            html += '<div class="act-meta" style="margin-top:8px">' + escapeHtml(L.sizes) + '</div><div class="size-pills">' +
                sizes.map(function (s) { return '<span>' + escapeHtml([s.category, s.style, s.size].filter(Boolean).join(' ')) + '</span>'; }).join('') + '</div>';
        }
        el.innerHTML = html;
    }

    function renderSkillGap(skill) {
        const el = document.getElementById('skillGapContent');
        if (!el) return;
        if (!skill) {
            el.innerHTML = '<div class="pf-empty"><i class="fas fa-crosshairs"></i>' + escapeHtml(L.emptySkill) + '</div><a class="course-link" href="' + escapeHtml(CFG.skillMatrix || '#') + '">' + escapeHtml(L.openSkill) + '</a>';
            return;
        }
        const pct = Math.max(0, Math.min(100, Number(skill.achievement) || 0));
        const ring = '<svg class="pf-ring" viewBox="0 0 36 36" aria-hidden="true"><path d="M18 2.5 a 15.5 15.5 0 0 1 0 31 a 15.5 15.5 0 0 1 0 -31" fill="none" stroke="#e0e7ff" stroke-width="3.2"/><path class="pf-ring-val" data-p="' + pct + '" d="M18 2.5 a 15.5 15.5 0 0 1 0 31 a 15.5 15.5 0 0 1 0 -31" fill="none" stroke="#6366f1" stroke-width="3.2" stroke-linecap="round" stroke-dasharray="0 100"/></svg>';
        const gaps = (skill.gaps || []).map(function (g) {
            const mark = EN ? ('Gap ' + g.gap) : ('ขาด ' + g.gap);
            return '<div class="gap-line"><span>' + escapeHtml(g.name) + '</span><b>' + escapeHtml(mark) + '</b></div>';
        }).join('');
        el.innerHTML = '<div class="pf-split"><div>' + ring + '</div><div><div class="sr-stats">' +
            '<div class="sr-stat"><div class="sr-stat-val" style="color:#6366f1">' + (skill.achievement || 0) + '%</div><div class="sr-stat-label">' + escapeHtml(L.passed) + '</div></div>' +
            '<div class="sr-stat"><div class="sr-stat-val" style="color:#f59e0b">' + ((skill.develop || 0) + (skill.critical || 0)) + '</div><div class="sr-stat-label">' + escapeHtml(L.develop) + '</div></div>' +
            '<div class="sr-stat"><div class="sr-stat-val" style="color:#0ea5e9">' + (skill.open_idp || 0) + '</div><div class="sr-stat-label">' + escapeHtml(L.idp) + '</div></div></div>' +
            (skill.jd ? '<div class="act-meta">' + escapeHtml(skill.jd) + (skill.cycle ? ' · ' + skill.cycle : '') + '</div>' : '') + gaps + '</div></div>';
        if (isPanelOn('skill')) playCharts('skill');
    }

    function renderHeroSkill(skill) {
        const el = document.getElementById('heroSkill');
        if (!el) return;
        const href = CFG.skillMatrix || '#';
        if (!skill) {
            el.innerHTML = '<a class="pf-hskill is-empty" href="' + escapeHtml(href) + '"><span class="pf-hskill-ico"><i class="fas fa-chart-pie"></i></span><span><span class="pf-hskill-kicker">SKILL MATRIX</span><span class="pf-hskill-title">' + escapeHtml(L.emptySkill) + '</span><span class="pf-hskill-sub">' + escapeHtml(L.openSkill) + '</span></span></a>';
            return;
        }
        const pct = Math.max(0, Math.min(100, Number(skill.achievement) || 0));
        const ring = '<svg class="pf-ring" viewBox="0 0 36 36" aria-hidden="true"><path d="M18 2.5 a 15.5 15.5 0 0 1 0 31 a 15.5 15.5 0 0 1 0 -31" fill="none" stroke="rgba(255,255,255,.2)" stroke-width="3.2"/><path class="pf-ring-val" data-p="' + pct + '" d="M18 2.5 a 15.5 15.5 0 0 1 0 31 a 15.5 15.5 0 0 1 0 -31" fill="none" stroke="#fff" stroke-width="3.2" stroke-linecap="round" stroke-dasharray="0 100"/></svg>';
        const gaps = (skill.gaps || []).slice(0, 3).map(function (g) {
            const mark = EN ? ('Gap ' + g.gap) : ('ขาด ' + g.gap);
            return '<div class="pf-hgap"><span>' + escapeHtml(g.name) + '</span><b>' + escapeHtml(mark) + '</b></div>';
        }).join('');
        const meta = [skill.position, skill.jd, skill.cycle].filter(Boolean).join(' · ');
        el.innerHTML = '<a class="pf-hskill" href="' + escapeHtml(href) + '">' + ring +
            '<span><span class="pf-hskill-kicker">SKILL MATRIX</span><span class="pf-hskill-title">' + pct + '%</span><span class="pf-hskill-sub">' + escapeHtml(meta) + '</span>' +
            '<span class="pf-hskill-stats"><span>' + escapeHtml(L.passed) + ' ' + (skill.passed || 0) + '</span><span>' + escapeHtml(L.develop) + ' ' + ((skill.develop || 0) + (skill.critical || 0)) + '</span><span>' + escapeHtml(L.idp) + ' ' + (skill.open_idp || 0) + '</span></span></span>' +
            (gaps ? '<span class="pf-hskill-gaps">' + gaps + '</span>' : '') + '</a>';
        requestAnimationFrame(function () {
            el.querySelectorAll('.pf-ring-val').forEach(function (path) {
                const p = Math.max(0, Math.min(100, Number(path.getAttribute('data-p')) || 0));
                path.setAttribute('stroke-dasharray', p + ' 100');
            });
        });
    }

    function renderLoginActivity(activities) {
        const el = document.getElementById('loginContent');
        if (!el) return;
        if (!activities || !activities.length) { el.innerHTML = '<div class="pf-empty"><i class="fas fa-fingerprint"></i>' + escapeHtml(L.emptyLogin) + '</div>'; return; }
        const methodMap = { sso: 'MS SSO', oneid: 'OneID', manual: 'Password' };
        el.innerHTML = activities.map(function (a) {
            const icon = a.device === 'Mobile' ? 'mobile-alt' : (a.device === 'Tablet' ? 'tablet-alt' : 'desktop');
            return '<div class="login-row"><div><div class="login-date">' + escapeHtml(a.date) + '</div><div class="login-meta"><i class="fas fa-' + icon + '"></i> ' + escapeHtml(a.device) + ' · ' + escapeHtml(a.ip) + '</div></div>' +
                '<span class="login-method">' + escapeHtml(methodMap[a.method] || a.method) + '</span></div>';
        }).join('');
    }

    async function loadProfileData() {
        try {
            const res = await fetch(CFG.apiProfile, { credentials: 'same-origin' });
            if (!res.ok) throw new Error('HTTP ' + res.status);
            const data = await res.json();
            const summary = data.summary || {};
            renderSummary(summary);
            renderOverview(data);
            renderOilStats(data.oil);
            renderCourses(data.courses);
            renderBadges(data.badges, data.achievements, summary);
            renderCarBookings(data.car_bookings, data.car_status);
            renderKaizen(data.kaizen);
            renderSales(data.oil_sales);
            renderUniform(data.uniform);
            renderSkillGap(data.skill);
            renderHeroSkill(data.skill);
            renderLoginActivity(data.login_activity);
            playCharts('overview');
        } catch (e) {
            ['oilContent', 'coursesContent', 'carContent', 'kaizenContent', 'salesContent', 'uniformContent', 'skillGapContent', 'loginContent', 'overviewMix', 'overviewFeed'].forEach(showError);
        }
    }

    function renderSkillRadar(data) {
        const el = document.getElementById('skillRadarContent');
        if (!el) return;
        const skills = ((data && data.skills) || []).filter(function (s) { return s.total > 0 && s.pct > 0; });
        skills.sort(function (a, b) { return (b.pct || 0) - (a.pct || 0); });
        const rows = skills.slice(0, 6);
        if (!rows.length) { el.innerHTML = ''; return; }
        el.innerHTML = '<div class="pf-bars">' + rows.map(function (s) {
            return '<div class="pf-bar"><div class="pf-bar-row"><span class="pf-bar-name">' + escapeHtml(s.category) + '</span><span class="pf-bar-pct">' + (s.pct || 0) + '%</span></div>' +
                '<div class="pf-bar-track"><div class="pf-bar-fill" data-w="' + Math.min(100, s.pct || 0) + '"></div></div></div>';
        }).join('') + '</div>';
        if (isPanelOn('skill')) playCharts('skill');
    }

    function renderOverview(data) {
        const mix = document.getElementById('overviewMix');
        const feed = document.getElementById('overviewFeed');
        const summary = data.summary || {};
        if (mix) {
            const rows = [
                [L.claims, summary.oil_claims || 0, false],
                [L.ideas, summary.kaizen || 0, false],
                [L.learning, summary.lms_in_progress || 0, false],
                [L.done, summary.lms_completed || 0, false],
                [L.cars, summary.car_total || 0, false],
                [L.orders, summary.oil_sales || 0, false],
                [L.uni, summary.uniform || 0, false]
            ];
            if (data.skill) rows.push([L.passed, data.skill.achievement || 0, true]);
            const max = Math.max(1, ...rows.filter(function (row) { return !row[2]; }).map(function (row) { return row[1]; }));
            mix.innerHTML = '<div class="pf-mix">' + rows.map(function (row) {
                const width = row[2] ? Math.min(100, row[1]) : Math.round((row[1] / max) * 100);
                const num = row[2] ? (row[1] + '%') : String(row[1]);
                return '<div class="pf-mix-row"><span class="pf-mix-name">' + escapeHtml(row[0]) + '</span><div class="pf-mix-track"><div class="pf-mix-fill" data-w="' + width + '"></div></div><span class="pf-mix-n">' + escapeHtml(num) + '</span></div>';
            }).join('') + '</div>';
        }
        if (!feed) return;
        const bits = [];
        function push(icon, title, meta, href) {
            if (!title) return;
            const inner = '<span class="pf-feed-ico"><i class="fas ' + icon + '"></i></span><div class="act-copy"><div class="act-title">' + escapeHtml(title) + '</div><div class="act-meta">' + escapeHtml(meta || '') + '</div></div>';
            bits.push(href ? '<a class="pf-feed-item" href="' + escapeHtml(href) + '">' + inner + '</a>' : '<div class="pf-feed-item">' + inner + '</div>');
        }
        const oil = data.oil || {};
        let lastClaim = '';
        (oil.chart_data || []).forEach(function (value, index) { if (value > 0) lastClaim = (oil.chart_labels || [])[index] || ''; });
        if (lastClaim) push('fa-oil-can', lastClaim, L.claims, CFG.oilDash);
        const kz = ((data.kaizen && data.kaizen.items) || [])[0];
        if (kz) push('fa-lightbulb', kz.title, kz.code, kz.url);
        const course = (data.courses || [])[0];
        if (course) push('fa-graduation-cap', course.title, (course.progress || 0) + '%', course.url || CFG.lmsCatalog);
        const car = (data.car_bookings || [])[0];
        if (car) push('fa-car', car.title, car.start, CFG.carMy);
        const sale = ((data.oil_sales && data.oil_sales.items) || [])[0];
        if (sale) push('fa-shopping-bag', sale.no, [sale.package, sale.date].filter(Boolean).join(' · '), CFG.salesShop);
        const uni = ((data.uniform && data.uniform.items) || [])[0];
        if (uni) push('fa-shirt', uni.no, uni.date, uni.url || CFG.uniformMy);
        feed.innerHTML = bits.length ? bits.join('') : '<div class="pf-empty">' + escapeHtml(L.emptyLatest) + '</div>';
    }

    async function loadSkillRadar() {
        try {
            const res = await fetch(CFG.apiSkills, { credentials: 'same-origin' });
            if (!res.ok) throw new Error('HTTP ' + res.status);
            renderSkillRadar(await res.json());
        } catch (e) { /* radar is extra; the matrix card still shows the gap summary */ }
    }

    window.openThaiNameEdit = function () {
        document.getElementById('thaiNameModal').classList.add('show');
        const input = document.getElementById('thaiNameInput');
        const current = document.querySelector('.pf-thai-text');
        input.value = current ? current.textContent.trim() : '';
        setTimeout(function () { input.focus(); }, 120);
    };
    window.closeThaiNameEdit = function () { document.getElementById('thaiNameModal').classList.remove('show'); };
    window.saveThaiName = async function () {
        const input = document.getElementById('thaiNameInput');
        const name = input.value.trim();
        if (!name) { input.focus(); return; }
        const saveBtn = document.getElementById('thaiNameSaveBtn');
        saveBtn.disabled = true;
        try {
            const res = await fetch(CFG.apiThaiName, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken() },
                body: JSON.stringify({ thai_name: name })
            });
            const data = await res.json();
            if (!data.success) { alert(data.error || L.loadFail); return; }
            const hero = document.getElementById('thaiNameHero');
            let textEl = hero.querySelector('.pf-thai-text');
            const placeholder = hero.querySelector('.pf-thai-placeholder');
            if (placeholder) { placeholder.className = 'pf-thai-text'; placeholder.textContent = name; }
            else if (textEl) textEl.textContent = name;
            closeThaiNameEdit();
            toast(L.saved);
        } catch (e) {
            alert(L.loadFail);
        } finally {
            saveBtn.disabled = false;
        }
    };

    document.addEventListener('DOMContentLoaded', function () {
        const bar = document.querySelector('.pf-tabbar');
        if (bar) {
            bar.addEventListener('click', function (event) {
                const btn = event.target.closest('.pf-tab');
                if (btn) showTab(btn.getAttribute('data-tab'));
            });
            bar.addEventListener('keydown', function (event) {
                const tabs = Array.from(bar.querySelectorAll('.pf-tab'));
                const index = tabs.indexOf(document.activeElement);
                if (index < 0) return;
                if (event.key === 'ArrowRight' || event.key === 'ArrowLeft') {
                    event.preventDefault();
                    const next = tabs[(index + (event.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length];
                    next.focus();
                    showTab(next.getAttribute('data-tab'));
                }
            });
        }
        loadProfileData();
        loadSkillRadar();
        const removeForm = document.getElementById('removePhotoForm');
        if (removeForm) {
            removeForm.addEventListener('submit', function (e) {
                if (!confirm(EN ? 'Remove this photo?' : 'ต้องการลบรูปโปรไฟล์?')) e.preventDefault();
            });
        }
    });
})();
