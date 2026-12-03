(function () {
    const prefix = window.SK_PREFIX || '/skill';
    // Skill Matrix is view-only. Scores / IDP / promotion come from Excel import.

    // ปุ่มพิมพ์ + ฟอร์มที่ต้องยืนยันก่อนส่ง — ใช้ data-attribute แทน inline handler (เป็นมิตรกับ CSP)
    document.addEventListener('click', function (ev) {
        if (ev.target.closest('[data-sk-print]')) window.print();
    });
    document.addEventListener('submit', function (ev) {
        const form = ev.target.closest('form[data-sk-confirm]');
        if (form && !window.confirm(form.getAttribute('data-sk-confirm') || 'ยืนยัน?')) ev.preventDefault();
    });

    // ------------------------------------------------------------------ editing toolkit
    function csrfToken() {
        const m = document.querySelector('meta[name="csrf-token"]');
        return m ? m.getAttribute('content') : '';
    }

    let toastTimer = null;
    function toast(msg, kind) {
        let el = document.getElementById('skToast');
        if (!el) {
            el = document.createElement('div');
            el.id = 'skToast';
            el.className = 'sk-toast';
            el.setAttribute('role', 'status');
            document.body.appendChild(el);
        }
        el.textContent = msg;
        el.className = 'sk-toast is-show ' + (kind || 'ok');
        clearTimeout(toastTimer);
        toastTimer = setTimeout(() => el.classList.remove('is-show'), 3200);
    }
    window.skToast = toast;

    function postJSON(url, body, method) {
        return fetch(url, {
            method: method || 'POST',
            credentials: 'same-origin',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': csrfToken(),
                'X-Requested-With': 'XMLHttpRequest',
            },
            body: JSON.stringify(body || {}),
        }).then((r) => r.json()
            .then((data) => ({ ok: r.ok && data.success !== false, data }))
            // เซสชันหมด (redirect ไปหน้า login) หรือ 500 เป็น HTML → r.json() พัง ต้องบอกผู้ใช้ให้รู้เรื่อง
            .catch(() => ({ ok: false, data: { message: r.status === 403 ? 'ไม่มีสิทธิ์ทำรายการนี้' : (r.redirected || r.status === 401 ? 'เซสชันหมดอายุ — กรุณาเข้าสู่ระบบใหม่' : `เซิร์ฟเวอร์ตอบผิดปกติ (${r.status})`) } })));
    }

    // modal: เปิด / เติมค่า / เปลี่ยน action
    function openModal(modal, opener) {
        modal.hidden = false;
        modal.classList.add('is-open');
        document.body.classList.add('sk-modal-lock');
        modal._skOpener = opener || document.activeElement;
        const first = modal.querySelector('[autofocus], input:not([type=hidden]):not([readonly]), select, textarea');
        if (first) setTimeout(() => first.focus(), 30);
    }
    function closeModal(modal) {
        modal.classList.remove('is-open');
        modal.hidden = true;
        if (!document.querySelector('.sk-modal.is-open')) document.body.classList.remove('sk-modal-lock');
        const opener = modal._skOpener;
        modal._skOpener = null;
        if (opener && typeof opener.focus === 'function') {
            try { opener.focus(); } catch (e) { /* detached */ }
        }
    }
    function fillForm(form, values) {
        Object.keys(values || {}).forEach((key) => {
            const fields = form.querySelectorAll(`[name="${key}"]`);
            fields.forEach((field) => {
                const val = values[key];
                const str = val === null || val === undefined ? '' : String(val);
                if (field.type === 'checkbox') {
                    field.checked = Boolean(val) && val !== '0' && val !== 'false';
                } else if (field.type === 'radio') {
                    field.checked = String(field.value) === str;
                } else if (field.tagName === 'SELECT') {
                    // ค่าเดิมไม่อยู่ในตัวเลือก (เช่น unit code ที่ยังไม่มีในตาราง) → เพิ่ม option ให้ ไม่งั้นบันทึกแล้วค่าจะหายเป็นว่าง
                    if (str && !Array.from(field.options).some((o) => o.value === str)) {
                        const opt = document.createElement('option');
                        opt.value = str; opt.textContent = `${str} (ค่าเดิม)`;
                        opt.setAttribute('data-sk-added', '1');
                        field.appendChild(opt);
                    }
                    field.value = str;
                } else {
                    field.value = str;
                }
            });
            // ข้อความแสดงผล (ไม่ใช่ input) เช่น การ์ดผู้ใช้ระบบหลัก
            form.querySelectorAll(`[data-sk-text="${key}"]`).forEach((el) => {
                el.textContent = values[key] === null || values[key] === undefined ? '' : String(values[key]);
            });
        });
        syncUserBox(form, values || {});
    }

    // ---------------------------------------------------------------- ตัวตนจากระบบหลัก (users) ในฟอร์มพนักงาน
    // ผูกบัญชีแล้ว → ช่องรหัส / ชื่อ / ตำแหน่ง / JL / แผนก ล็อก (เซิร์ฟเวอร์ซิงก์จาก users เอง) เหลือแก้เฉพาะข้อมูล Skill
    const IDENTITY_FIELDS = ['employee_code', 'full_name', 'position_title', 'jl_label', 'source_department'];
    function setIdentityLocked(form, locked) {
        const wrap = form.querySelector('[data-sk-identity]');
        if (wrap) wrap.classList.toggle('is-locked', locked);
        IDENTITY_FIELDS.forEach((name) => {
            const el = form.querySelector(`[name="${name}"]`);
            if (!el) return;
            el.readOnly = locked;
            el.tabIndex = locked ? -1 : 0;
        });
        const note = form.querySelector('[data-sk-identity-note]');
        if (note) note.textContent = locked ? 'อ่านจากระบบหลัก — แก้ที่นั่นที่เดียว' : 'กรอกเองได้ (คนที่ยังไม่มีบัญชีระบบหลัก)';
    }
    function userMeta(u) {
        return [u.code, u.dept || '—', u.title || '—', u.email].filter(Boolean).join(' · ');
    }
    function syncUserBox(form, values) {
        const box = form.querySelector('[data-sk-user-box]');
        if (!box) return;
        const hidden = form.querySelector('[data-sk-user-id]');
        const card = box.querySelector('[data-sk-user-card]');
        const pick = box.querySelector('[data-sk-user-pick]');
        const state = box.querySelector('[data-sk-user-state]');
        const results = box.querySelector('[data-sk-user-results]');
        const search = box.querySelector('[data-sk-user-search]');
        if (results) { results.hidden = true; results.innerHTML = ''; }
        if (search) search.value = '';
        const linked = /^\d+$/.test(String(hidden ? hidden.value : ''));
        if (linked && card && values && values.user_name !== undefined) {
            const nameEl = card.querySelector('[data-sk-text="user_name"]');
            const metaEl = card.querySelector('[data-sk-text="user_meta"]');
            const iniEl = card.querySelector('[data-sk-text="user_initial"]');
            if (nameEl) nameEl.textContent = values.user_name || '';
            if (metaEl) metaEl.textContent = userMeta({ code: values.user_code, dept: values.user_dept, title: values.user_title, email: values.user_email });
            if (iniEl) iniEl.textContent = (values.user_name || '?').slice(0, 1);
        }
        if (card) card.hidden = !linked;
        if (pick) pick.hidden = linked;
        if (state) {
            state.textContent = linked ? 'ผูกแล้ว · ซิงก์อัตโนมัติ' : (hidden && hidden.value === 'auto' ? 'จับคู่ด้วยรหัสตอนบันทึก' : 'ยังไม่ผูก · กรอกเอง');
            state.classList.toggle('is-linked', linked);
        }
        setIdentityLocked(form, linked);
    }
    function pickUser(form, u) {
        const hidden = form.querySelector('[data-sk-user-id]');
        if (hidden) hidden.value = String(u.id);
        // เติมตัวตนจากบัญชีให้เห็นทันที (เซิร์ฟเวอร์จะซิงก์ทับอีกรอบตอนบันทึก)
        const fill = { employee_code: u.code, full_name: u.name, source_department: u.dept };
        if (u.title && !/^(?:jl|pc)\s*-?\s*\d+$/i.test(u.title)) fill.position_title = u.title;
        if (u.jl) fill.jl_label = u.jl;
        Object.keys(fill).forEach((k) => {
            const el = form.querySelector(`[name="${k}"]`);
            if (el && fill[k]) el.value = fill[k];
        });
        syncUserBox(form, { user_name: u.name, user_code: u.code, user_dept: u.dept, user_title: u.title, user_email: u.email });
        toast(`เลือกบัญชี ${u.name} — กด "บันทึก" เพื่อผูก`, 'ok');
    }
    let userSearchTimer = null;
    let userSearchSeq = 0;
    document.addEventListener('input', function (ev) {
        const input = ev.target.closest('[data-sk-user-search]');
        if (!input) return;
        const box = input.closest('[data-sk-user-box]');
        const list = box.querySelector('[data-sk-user-results]');
        const q = input.value.trim();
        clearTimeout(userSearchTimer);
        if (q.length < 2) { list.hidden = true; list.innerHTML = ''; return; }
        userSearchTimer = setTimeout(() => {
            const seq = ++userSearchSeq;
            list.innerHTML = '<li class="sk-user-hint">กำลังค้นหา…</li>';
            list.hidden = false;
            fetch(`${skillApiBase()}/api/users/search?q=${encodeURIComponent(q)}`, { credentials: 'same-origin', headers: { 'X-Requested-With': 'XMLHttpRequest' } })
                .then((r) => r.json())
                .then((data) => {
                    if (seq !== userSearchSeq) return;
                    const items = (data && data.items) || [];
                    const myCode = box.getAttribute('data-sk-emp-code') || '';
                    if (!items.length) { list.innerHTML = '<li class="sk-user-hint">ไม่พบบัญชีในระบบหลัก — กรอกตัวตนเองด้านล่างได้</li>'; return; }
                    list.innerHTML = '';
                    items.forEach((u) => {
                        const li = document.createElement('li');
                        const taken = u.linked_code && u.linked_code !== myCode;
                        li.className = 'sk-user-item' + (taken ? ' is-taken' : '') + (u.active ? '' : ' is-off');
                        li.setAttribute('role', 'option');
                        li.innerHTML = `<span class="sk-avatar" aria-hidden="true"></span><span class="sk-user-item-main"><b></b><small></small></span><span class="sk-user-item-tag"></span>`;
                        li.querySelector('.sk-avatar').textContent = (u.name || '?').slice(0, 1);
                        li.querySelector('b').textContent = u.name || u.code;
                        li.querySelector('small').textContent = userMeta(u);
                        li.querySelector('.sk-user-item-tag').textContent = taken ? `ผูกกับ ${u.linked_code} แล้ว` : (u.active ? '' : 'ปิดใช้งาน');
                        if (!taken) li.addEventListener('click', () => pickUser(input.closest('form'), u));
                        list.appendChild(li);
                    });
                })
                .catch(() => { list.innerHTML = '<li class="sk-user-hint">ค้นหาไม่สำเร็จ</li>'; });
        }, 220);
    });
    function skillApiBase() {
        const m = window.location.pathname.match(/^(.*?\/skill)(?:\/|$)/);
        return m ? m[1] : '/scan/skill';
    }
    document.addEventListener('click', function (ev) {
        const change = ev.target.closest('[data-sk-user-change]');
        const unlink = ev.target.closest('[data-sk-user-unlink]');
        const cancel = ev.target.closest('[data-sk-user-cancel]');
        const auto = ev.target.closest('[data-sk-user-auto]');
        const btn = change || unlink || cancel || auto;
        if (!btn) return;
        const form = btn.closest('form');
        const box = form.querySelector('[data-sk-user-box]');
        const hidden = form.querySelector('[data-sk-user-id]');
        if (change) {
            // เปิดช่องค้นหาโดยยังคงบัญชีเดิมไว้จนกว่าจะเลือกคนใหม่
            box.querySelector('[data-sk-user-pick]').hidden = false;
            box.querySelector('[data-sk-user-card]').hidden = true;
            const s = box.querySelector('[data-sk-user-search]');
            if (s) s.focus();
            return;
        }
        if (cancel) { syncUserBox(form); return; }
        if (unlink) {
            hidden.value = '';
            syncUserBox(form);
            toast('ปลดบัญชี — ช่องตัวตนแก้เองได้แล้ว กด "บันทึก" เพื่อยืนยัน', 'ok');
            return;
        }
        if (auto) { hidden.value = 'auto'; syncUserBox(form); }
    });
    document.addEventListener('click', function (ev) {
        const opener = ev.target.closest('[data-sk-open]');
        if (opener) {
            const modal = document.getElementById(opener.getAttribute('data-sk-open'));
            if (!modal) return;
            const form = modal.querySelector('form');
            if (form) {
                form.reset();
                // ล้าง option "(ค่าเดิม)" ที่เติมไว้จากการเปิดครั้งก่อน
                form.querySelectorAll('select option[data-sk-added]').forEach((o) => o.remove());
                const err = form.querySelector('[data-sk-form-error]');
                if (err) { err.hidden = true; err.textContent = ''; }
                const fill = opener.getAttribute('data-sk-fill');
                if (fill) {
                    try { fillForm(form, JSON.parse(fill)); } catch (e) { /* ignore bad JSON */ }
                } else {
                    syncUserBox(form, {}); // ฟอร์มที่ค่ามาจากเซิร์ฟเวอร์ — ให้สถานะกล่องบัญชีตรงกับ hidden หลัง reset
                }
                const action = opener.getAttribute('data-sk-action');
                if (action) form.action = action;
                const title = opener.getAttribute('data-sk-title');
                const t = modal.querySelector('[data-sk-modal-title]');
                if (t) t.textContent = title || t.getAttribute('data-default') || t.textContent;
                const code = opener.getAttribute('data-sk-code');
                if (code) {
                    form.querySelectorAll('[data-sk-confirm-code]').forEach((el) => { el.textContent = code; });
                    const cin = form.querySelector('[data-sk-confirm-input], input[name="confirm"]');
                    if (cin) { cin.placeholder = code; cin.value = ''; cin.setAttribute('aria-label', `พิมพ์ ${code} เพื่อยืนยัน`); }
                }
                const sub = opener.getAttribute('data-sk-sub');
                const s = modal.querySelector('[data-sk-modal-sub]');
                if (s) {
                    const text = sub || s.getAttribute('data-default') || '';
                    s.textContent = text;
                    s.hidden = !text.trim();
                }
            }
            openModal(modal, opener);
            return;
        }
        const closer = ev.target.closest('[data-sk-close]');
        if (closer) {
            const modal = closer.closest('.sk-modal');
            if (modal) closeModal(modal);
            return;
        }
        if (ev.target.classList && ev.target.classList.contains('sk-edit-modal') && ev.target === modalDownTarget) closeModal(ev.target);
    });
    let modalDownTarget = null;
    document.addEventListener('mousedown', function (ev) {
        modalDownTarget = ev.target.classList && ev.target.classList.contains('sk-edit-modal') ? ev.target : null;
    });
    document.addEventListener('keydown', function (ev) {
        const open = document.querySelector('.sk-edit-modal.is-open');
        if (!open) return;
        if (ev.key === 'Escape') { closeModal(open); return; }
        if (ev.key !== 'Tab') return;
        const nodes = Array.from(open.querySelectorAll('a[href], button:not([disabled]), input:not([disabled]):not([type=hidden]), select:not([disabled]), textarea:not([disabled])'));
        if (!nodes.length) return;
        const first = nodes[0];
        const last = nodes[nodes.length - 1];
        if (ev.shiftKey && document.activeElement === first) { ev.preventDefault(); last.focus(); }
        else if (!ev.shiftKey && document.activeElement === last) { ev.preventDefault(); first.focus(); }
    });

    // ฟอร์มใน modal ที่ติด data-sk-ajax → ส่งเป็น fetch แล้วรีโหลดหน้าเมื่อสำเร็จ (error โชว์ในฟอร์ม ไม่ต้องรีโหลด)
    document.addEventListener('submit', function (ev) {
        if (ev.defaultPrevented) return;
        const form = ev.target.closest('form[data-sk-ajax]');
        if (!form) return;
        ev.preventDefault();
        const err = form.querySelector('[data-sk-form-error]');
        const btn = form.querySelector('button[type=submit]');
        if (btn) btn.disabled = true;
        const fd = new FormData(form);
        fetch(form.action, {
            method: 'POST',
            credentials: 'same-origin',
            headers: { 'X-Requested-With': 'XMLHttpRequest' },
            body: fd,
        })
            .then((r) => r.json())
            .then((data) => {
                if (!data.success) throw new Error(data.message || 'บันทึกไม่สำเร็จ');
                toast(data.message || 'บันทึกแล้ว', 'ok');
                const modal = form.closest('.sk-modal');
                if (modal) closeModal(modal);
                setTimeout(() => window.location.reload(), 350);
            })
            .catch((e) => {
                if (err) { err.textContent = e.message; err.hidden = false; }
                else toast(e.message, 'bad');
            })
            .finally(() => { if (btn) btn.disabled = false; });
    });

    // inline: เปลี่ยนคะแนน Actual ในตารางรายคน → บันทึกทันที แล้วอัปเดต Gap / สถานะ / KPI
    function applySummary(summary) {
        if (!summary) return;
        const map = { total: 'total', pass: 'pass', develop: 'develop', critical: 'critical', achievement: 'achievement' };
        Object.keys(map).forEach((key) => {
            document.querySelectorAll(`[data-sk-sum="${key}"]`).forEach((el) => {
                el.textContent = key === 'achievement' ? `${summary[key]}%` : summary[key];
            });
        });
    }
    function applyPromotion(p) {
        if (!p) return;
        const el = document.querySelector('[data-sk-readiness]');
        if (el) {
            el.textContent = p.readiness_th || '—';
            el.className = `sk-tone ${p.readiness_tone || 'pending'}`;
        }
        const c = document.querySelector('[data-sk-promo-critical]');
        if (c) c.textContent = p.critical_gaps;
        const d = document.querySelector('[data-sk-promo-develop]');
        if (d) d.textContent = p.development_gaps;
    }
    function applyRow(tr, row) {
        if (!tr || !row) return;
        tr.setAttribute('data-tone', row.tone);
        const gap = tr.querySelector('[data-sk-cell="gap"]');
        if (gap) {
            gap.textContent = row.gap === null || row.gap === undefined ? '—' : row.gap;
            gap.className = `sk-gap ${row.tone}`;
        }
        const pri = tr.querySelector('[data-sk-cell="priority"]');
        if (pri) {
            pri.textContent = row.priority_th || '';
            pri.className = `sk-tone ${row.tone}`;
        }
        const req = tr.querySelector('[data-sk-cell="required"]');
        if (req) req.textContent = row.required === null ? '—' : row.required;
        const ev = tr.querySelector('[data-sk-cell="evidence"]');
        if (ev) ev.textContent = row.evidence || '—';
        const st = tr.querySelector('[data-sk-cell="review"]');
        if (st) st.textContent = (row.review_status_th || row.review_status || '') + (row.assessor ? ` · ${row.assessor}` : '');
    }
    // จำค่าเดิมของทุกช่องคะแนนไว้ก่อน เพื่อคืนค่าได้เมื่อบันทึกไม่ผ่าน
    document.querySelectorAll('select[data-sk-score]').forEach((sel) => sel.setAttribute('data-prev', sel.value));
    document.addEventListener('change', function (ev) {
        const sel = ev.target.closest('select[data-sk-score]');
        if (!sel) return;
        const url = sel.getAttribute('data-url');
        const field = sel.getAttribute('data-sk-score') || 'actual_level';
        const tr = sel.closest('tr');
        const body = {};
        body[field] = sel.value === '' ? null : Number(sel.value);
        const prev = sel.getAttribute('data-prev');
        sel.disabled = true;
        postJSON(url, body)
            .then(({ ok, data }) => {
                if (!ok) {
                    // บันทึกไม่ผ่าน → คืนค่าเดิมในช่อง ไม่ให้หน้าจอโชว์คะแนนที่ไม่ได้อยู่ในฐาน
                    if (prev !== null) sel.value = prev;
                    throw new Error(data.message || 'บันทึกไม่สำเร็จ');
                }
                sel.setAttribute('data-prev', sel.value);
                applyRow(tr, data.row);
                applySummary(data.summary);
                applyPromotion(data.promotion);
                tr.classList.add('is-saved');
                setTimeout(() => tr.classList.remove('is-saved'), 900);
                toast(data.message || 'บันทึกแล้ว', 'ok');
                // แถวที่เพิ่งแก้ให้คงเห็นอยู่ ไม่หายไปตามตัวกรอง KPI ทันที — ผู้ใช้กดการ์ดใหม่เองถ้าต้องการ
            })
            .catch((e) => toast(e.message, 'bad'))
            .finally(() => { sel.disabled = false; });
    });

    function parseChart(raw) {
        if (!raw) return null;
        try {
            return typeof raw === 'string' ? JSON.parse(raw) : raw;
        } catch (err) {
            return null;
        }
    }

    const palette = {
        ink: '#10231f',
        muted: '#5b6f6a',
        teal: 'rgba(13,148,136,.85)',
        tealSoft: 'rgba(15,118,110,.22)',
        orange: 'rgba(217,119,6,.88)',
        grid: 'rgba(16,35,31,.08)',
    };

    function isDark() {
        return document.body.classList.contains('dark-mode');
    }

    function tickColor() {
        return isDark() ? '#d5e3df' : palette.ink;
    }

    function contrastText(color) {
        const raw = String(color || '');
        const hex = raw.startsWith('#') ? raw.slice(1) : '';
        if (hex.length === 6) {
            const r = parseInt(hex.slice(0, 2), 16);
            const g = parseInt(hex.slice(2, 4), 16);
            const b = parseInt(hex.slice(4, 6), 16);
            return (r * 299 + g * 587 + b * 114) / 1000 > 150 ? '#10231f' : '#ffffff';
        }
        if (raw.indexOf('rgba(15,118,110,.22)') !== -1 || raw.indexOf('rgba(15,118,110,.28)') !== -1) {
            return '#134e4a';
        }
        return '#ffffff';
    }

    const valueLabelPlugin = {
        id: 'skValueLabels',
        afterDatasetsDraw: function (chart) {
            const ctx = chart.ctx;
            const type = chart.config.type;
            ctx.save();
            ctx.font = '600 11px Prompt, "Segoe UI", sans-serif';
            chart.data.datasets.forEach(function (dataset, di) {
                const meta = chart.getDatasetMeta(di);
                if (!meta || meta.hidden) return;
                const values = dataset.data || [];
                const colors = dataset.backgroundColor;
                if (type === 'doughnut' || type === 'pie') {
                    const total = values.reduce(function (sum, n) { return sum + Number(n || 0); }, 0);
                    const labels = chart.data.labels || [];
                    meta.data.forEach(function (arc, i) {
                        const value = Number(values[i] || 0);
                        if (!value || !total) return;
                        const pct = Math.round(value / total * 100);
                        if (pct < 6) return;
                        const pos = arc.tooltipPosition();
                        ctx.fillStyle = contrastText(Array.isArray(colors) ? colors[i] : colors);
                        ctx.textAlign = 'center';
                        ctx.textBaseline = 'middle';
                        ctx.font = '700 11px Prompt, "Segoe UI", sans-serif';
                        ctx.fillText(String(value), pos.x, pos.y - 7);
                        ctx.font = '600 9px Prompt, "Segoe UI", sans-serif';
                        ctx.fillText(pct + '%', pos.x, pos.y + 6);
                    });
                    return;
                }
                const horizontal = chart.options.indexAxis === 'y';
                meta.data.forEach(function (el, i) {
                    const value = values[i];
                    if (value == null || value === '') return;
                    const text = String(value) + (dataset.valueSuffix || '');
                    ctx.fillStyle = tickColor();
                    ctx.font = '700 10px Prompt, "Segoe UI", sans-serif';
                    if (horizontal) {
                        ctx.textAlign = 'left';
                        ctx.textBaseline = 'middle';
                        ctx.fillText(text, el.x + 6, el.y);
                    } else {
                        ctx.textAlign = 'center';
                        ctx.textBaseline = 'bottom';
                        ctx.fillText(text, el.x, el.y - 4);
                    }
                });
            });
            ctx.restore();
        },
    };

    function doughnutLegend(values) {
        return {
            position: 'bottom',
            labels: {
                boxWidth: 10,
                color: tickColor(),
                font: { size: 11 },
                generateLabels: function (chart) {
                    const data = chart.data;
                    const nums = (data.datasets[0] && data.datasets[0].data) || [];
                    const fills = (data.datasets[0] && data.datasets[0].backgroundColor) || [];
                    const total = nums.reduce(function (sum, n) { return sum + Number(n || 0); }, 0);
                    return (data.labels || []).map(function (label, i) {
                        const value = Number(nums[i] || 0);
                        const pct = total ? Math.round(value / total * 100) : 0;
                        return {
                            text: label + '  ' + value + ' (' + pct + '%)',
                            fillStyle: Array.isArray(fills) ? fills[i] : fills,
                            strokeStyle: 'transparent',
                            hidden: false,
                            index: i,
                        };
                    });
                },
            },
        };
    }

    function doughnut(id, labels, values, colors) {
        const el = document.getElementById(id);
        if (!el || !window.Chart) return;
        if (el._skChart) el._skChart.destroy();
        el._skChart = new Chart(el, {
            type: 'doughnut',
            plugins: [valueLabelPlugin],
            data: {
                labels,
                datasets: [{
                    data: values,
                    backgroundColor: colors || ['#0f766e', '#d97706', '#0284c7', '#6366f1', '#94a3b8'],
                    borderWidth: 0,
                    hoverOffset: 4,
                }],
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                cutout: '56%',
                layout: { padding: 8 },
                plugins: {
                    legend: doughnutLegend(values),
                },
            },
        });
    }

    function bars(id, spec) {
        const el = document.getElementById(id);
        if (!el || !window.Chart) return;
        if (el._skChart) el._skChart.destroy();
        el._skChart = new Chart(el, {
            type: 'bar',
            plugins: [valueLabelPlugin],
            data: {
                labels: spec.labels,
                datasets: spec.datasets,
            },
            options: {
                indexAxis: spec.horizontal ? 'y' : 'x',
                responsive: true,
                maintainAspectRatio: false,
                layout: { padding: spec.horizontal ? { right: 28 } : { top: 18 } },
                plugins: {
                    legend: { display: spec.legend !== false, position: 'bottom', labels: { color: tickColor(), boxWidth: 10 } },
                    tooltip: {
                        callbacks: {
                            title: function (items) {
                                if (!items.length) return '';
                                const i = items[0].dataIndex;
                                const full = spec.fullLabels && spec.fullLabels[i];
                                if (full) return full;
                                const lab = (spec.labels || [])[i];
                                return Array.isArray(lab) ? lab.join(' ') : lab;
                            },
                        },
                    },
                },
                scales: spec.scales || {
                    x: {
                        beginAtZero: true,
                        max: spec.maxX,
                        ticks: { color: tickColor() },
                        grid: { color: palette.grid },
                    },
                    y: {
                        beginAtZero: true,
                        max: spec.maxY,
                        ticks: { color: tickColor() },
                        grid: { color: palette.grid },
                    },
                },
            },
        });
    }

    function renderAdminCharts(payload) {
        if (!payload || !window.Chart) return;
        doughnut('skChartReadiness', payload.readiness.labels, payload.readiness.values, payload.readiness.colors);
        doughnut('skChartPriority', payload.priority.labels, payload.priority.values, payload.priority.colors);
        doughnut('skChartIdp', payload.idp.labels, payload.idp.values, payload.idp.colors);
        if (payload.talent && payload.talent.labels && payload.talent.labels.length) {
            doughnut('skChartTalent', payload.talent.labels, payload.talent.values, payload.talent.colors);
        }
        bars('skChartCategory', {
            labels: payload.category.labels,
            datasets: [
                { label: 'รายการทั้งหมด', data: payload.category.totals, backgroundColor: palette.tealSoft, borderRadius: 8 },
                { label: 'ยังมี Gap', data: payload.category.gaps, backgroundColor: palette.orange, borderRadius: 8 },
            ],
        });
        bars('skChartTopGaps', {
            horizontal: true,
            legend: false,
            labels: payload.topGaps.labels,
            datasets: [{ label: 'จำนวนคนที่มี Gap', data: payload.topGaps.values, backgroundColor: palette.orange, borderRadius: 8 }],
        });
        bars('skChartJl', {
            maxY: 100,
            labels: payload.byJl.labels,
            datasets: [{ label: 'Achievement %', data: payload.byJl.achievement, backgroundColor: palette.teal, borderRadius: 8, valueSuffix: '%' }],
        });
        bars('skChartUnit', {
            labels: payload.byUnit.labels,
            fullLabels: payload.byUnit.fullLabels,
            datasets: [
                { label: 'Achievement %', data: payload.byUnit.achievement, backgroundColor: palette.teal, borderRadius: 8, yAxisID: 'y', valueSuffix: '%' },
                { label: 'Critical รายการ', data: payload.byUnit.critical, backgroundColor: 'rgba(220,38,38,.72)', borderRadius: 8, yAxisID: 'y1' },
            ],
            scales: {
                x: {
                    ticks: {
                        color: tickColor(),
                        maxRotation: 0,
                        minRotation: 0,
                        autoSkip: false,
                        font: { size: 11, lineHeight: 1.15 },
                    },
                    grid: { color: palette.grid },
                },
                y: { beginAtZero: true, max: 100, ticks: { color: tickColor() }, grid: { color: palette.grid }, title: { display: true, text: '%', color: tickColor() } },
                y1: { beginAtZero: true, position: 'right', ticks: { color: tickColor() }, grid: { drawOnChartArea: false }, title: { display: true, text: 'Critical', color: tickColor() } },
            },
        });
    }

    function renderCharts() {
        const jsonNode = document.getElementById('skChartData');
        if (jsonNode) {
            const payload = parseChart(jsonNode.textContent);
            if (payload) {
                window.skRenderBar('skChart', payload.labels || [], payload.required || [], payload.actual || []);
            }
        }
        document.querySelectorAll('canvas[data-sk-chart]').forEach((el) => {
            const payload = parseChart(el.getAttribute('data-sk-chart'));
            if (!payload) return;
            window.skRenderBar(el.id, payload.labels || [], payload.required || [], payload.actual || []);
        });
        const adminNode = document.getElementById('skAdminCharts');
        if (adminNode) {
            renderAdminCharts(parseChart(adminNode.textContent));
        }
        const history = parseChart((document.getElementById('skHistoryCharts') || {}).textContent);
        if (history && history.labels) {
            lineChart('skHistoryAch', history.labels, [
                { label: 'Achievement %', data: history.achievement, borderColor: '#0f766e', backgroundColor: 'rgba(15,118,110,.16)' },
                { label: 'Actual เฉลี่ย', data: history.avg_actual, borderColor: '#0284c7', backgroundColor: 'rgba(2,132,199,.10)' },
            ], 100);
            bars('skHistoryMix', {
                labels: history.labels,
                datasets: [
                    { label: 'ผ่าน', data: history.pass, backgroundColor: 'rgba(5,150,105,.8)', borderRadius: 8 },
                    { label: 'Gap', data: history.develop, backgroundColor: 'rgba(217,119,6,.8)', borderRadius: 8 },
                    { label: 'Critical', data: history.critical, backgroundColor: 'rgba(220,38,38,.75)', borderRadius: 8 },
                ],
            });
        }
        const orgTrend = parseChart((document.getElementById('skOrgTrendCharts') || {}).textContent);
        if (orgTrend && orgTrend.labels) {
            lineChart('skOrgTrendAch', orgTrend.labels, [
                { label: 'Achievement %', data: orgTrend.achievement, borderColor: '#0f766e', backgroundColor: 'rgba(15,118,110,.16)' },
            ], 100);
            bars('skOrgTrendMix', {
                labels: orgTrend.labels,
                datasets: [
                    { label: 'พนักงาน', data: orgTrend.people, backgroundColor: palette.teal, borderRadius: 8 },
                    { label: 'Critical', data: orgTrend.critical, backgroundColor: 'rgba(220,38,38,.72)', borderRadius: 8 },
                ],
            });
        }
    }

    function lineChart(id, labels, datasets, maxY) {
        const el = document.getElementById(id);
        if (!el || !window.Chart) return;
        if (el._skChart) el._skChart.destroy();
        el._skChart = new Chart(el, {
            type: 'line',
            data: {
                labels,
                datasets: datasets.map((d) => Object.assign({
                    tension: 0.28,
                    fill: true,
                    pointRadius: 4,
                    pointHoverRadius: 6,
                    borderWidth: 2,
                }, d)),
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { position: 'bottom' } },
                scales: {
                    x: { ticks: { color: tickColor() }, grid: { color: palette.grid } },
                    y: { beginAtZero: true, max: maxY, ticks: { color: tickColor() }, grid: { color: palette.grid } },
                },
            },
        });
    }

    window.skRenderBar = function (canvasId, labels, required, actual) {
        const el = document.getElementById(canvasId);
        if (!el || !window.Chart) return;
        if (el._skChart) {
            el._skChart.destroy();
        }
        el._skChart = new Chart(el, {
            type: 'bar',
            plugins: [valueLabelPlugin],
            data: {
                labels,
                datasets: [
                    { label: 'Required', data: required, backgroundColor: 'rgba(15,118,110,.28)', borderRadius: 6 },
                    { label: 'Actual', data: actual, backgroundColor: 'rgba(13,148,136,.85)', borderRadius: 6 },
                ],
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                layout: { padding: { top: 18 } },
                plugins: { legend: { position: 'bottom', labels: { color: tickColor() } } },
                scales: {
                    x: { ticks: { display: labels.length < 14, maxRotation: 60, autoSkip: true, color: tickColor() }, grid: { color: palette.grid } },
                    y: { min: 0, max: 5, ticks: { stepSize: 1, color: tickColor() }, grid: { color: palette.grid } },
                },
            },
        });
    };

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', renderCharts);
    } else {
        renderCharts();
    }

    const peopleModal = document.getElementById('skPeopleModal');
    const peopleTitle = document.getElementById('skPeopleTitle');
    const peopleSub = document.getElementById('skPeopleSub');
    const peopleBody = document.getElementById('skPeopleBody');
    const peopleSearch = document.getElementById('skPeopleSearch');

    function initials(name) {
        const parts = String(name || '').trim().split(/\s+/).filter(Boolean);
        const a = (parts[0] || '').charAt(0);
        const b = (parts[1] || '').charAt(0);
        return ((a + b) || '?').toUpperCase();
    }

    function matchesFilter(tone, filter) {
        if (!filter || filter === 'all') return true;
        if (filter === 'gap') return tone === 'develop' || tone === 'critical';
        if (filter === 'pass') return tone === 'pass' || tone === 'exceed';
        return tone === filter;
    }

    function applyScoreFilter(filter) {
        document.querySelectorAll('#skKpis [data-sk-filter]').forEach((btn) => {
            btn.classList.toggle('is-on', btn.getAttribute('data-sk-filter') === filter);
        });
        document.querySelectorAll('.sk-score tbody tr[data-tone]').forEach((row) => {
            row.hidden = !matchesFilter(row.getAttribute('data-tone'), filter);
        });
        document.querySelectorAll('.sk-score tbody tr.sk-cat-row').forEach((row) => {
            let next = row.nextElementSibling;
            let visible = false;
            while (next && !next.classList.contains('sk-cat-row')) {
                if (!next.hidden) visible = true;
                next = next.nextElementSibling;
            }
            row.hidden = !visible;
        });
        const card = document.getElementById('skScoreCard');
        if (card && filter !== 'all') card.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }

    function reportFilters() {
        const params = new URLSearchParams();
        // คงรอบ (?cycle=) และโหมดดูแทน (?as=) ของหน้าปัจจุบันไว้เสมอ
        const page = new URLSearchParams(window.location.search);
        ['cycle', 'as'].forEach((name) => {
            const v = page.get(name);
            if (v) params.set(name, v);
        });
        const form = document.querySelector('.sk-app .sk-toolbar');
        if (!form) return params;
        ['unit', 'department', 'jl', 'track'].forEach((name) => {
            const el = form.querySelector(`[name="${name}"]`);
            if (el && el.value) params.set(name, el.value);
        });
        return params;
    }

    function closePeopleModal() {
        if (!peopleModal) return;
        peopleModal.hidden = true;
        peopleModal.classList.remove('is-open');
        document.body.classList.remove('sk-modal-open');
    }

    function openPeopleModal() {
        if (!peopleModal) return;
        peopleModal.hidden = false;
        peopleModal.classList.add('is-open');
        document.body.classList.add('sk-modal-open');
    }

    function renderPeople(data) {
        peopleTitle.textContent = data.title || 'รายชื่อ';
        peopleSub.textContent = `${data.count || 0} คน — กดการ์ดเพื่อดู Skill Matrix`;
        peopleBody.innerHTML = '';
        const rows = data.people || [];
        if (peopleSearch) {
            peopleSearch.hidden = rows.length < 8;
            peopleSearch.value = '';
        }
        if (!rows.length) {
            const empty = document.createElement('p');
            empty.className = 'sk-sub';
            empty.textContent = 'ไม่พบพนักงานในกลุ่มนี้';
            peopleBody.appendChild(empty);
            return;
        }
        rows.forEach((p) => {
            const a = document.createElement('a');
            a.className = 'sk-person';
            a.href = p.url;
            a.dataset.search = [p.name, p.code, p.jl, p.unit, p.department, p.position].join(' ').toLowerCase();
            const av = document.createElement('span');
            av.className = 'sk-avatar';
            av.textContent = initials(p.name);
            const info = document.createElement('div');
            info.className = 'sk-person-main';
            const top = document.createElement('div');
            top.className = 'sk-person-top';
            const name = document.createElement('b');
            name.textContent = p.name;
            const code = document.createElement('span');
            code.className = 'sk-code';
            code.textContent = p.code;
            top.appendChild(name);
            top.appendChild(code);
            const tags = document.createElement('div');
            tags.className = 'sk-person-tags';
            [p.jl, p.unit, p.department || p.position].filter(Boolean).forEach((label) => {
                const chip = document.createElement('span');
                chip.className = 'sk-mini-chip';
                chip.textContent = label;
                tags.appendChild(chip);
            });
            info.appendChild(top);
            info.appendChild(tags);
            const go = document.createElement('span');
            go.className = 'sk-person-go';
            go.innerHTML = '<i class="fas fa-chart-simple"></i> ดู Skill';
            a.appendChild(av);
            a.appendChild(info);
            a.appendChild(go);
            peopleBody.appendChild(a);
        });
    }

    document.addEventListener('click', function (ev) {
        const closer = ev.target.closest('[data-sk-close-people]');
        if (closer || (peopleModal && ev.target === peopleModal)) {
            closePeopleModal();
            return;
        }
        const btn = ev.target.closest('[data-sk-people]');
        if (!btn || !peopleModal || !peopleTitle || !peopleSub || !peopleBody) return;
        const kind = btn.getAttribute('data-sk-people');
        const key = btn.getAttribute('data-key') || '';
        const params = reportFilters();
        params.set('list', kind);
        params.set('key', key);
        peopleTitle.textContent = 'กำลังโหลด…';
        peopleSub.textContent = 'ดึงรายชื่อตามตัวกรองปัจจุบัน';
        if (peopleSearch) peopleSearch.hidden = true;
        peopleBody.innerHTML = '<p class="sk-sub" style="margin:0">กำลังโหลดรายชื่อ…</p>';
        openPeopleModal();
        fetch(`${prefix}/admin/reports/people?${params.toString()}`, {
            credentials: 'same-origin',
            headers: { 'X-Requested-With': 'XMLHttpRequest' },
        })
            .then((r) => r.json())
            .then((data) => {
                if (!data.success) {
                    peopleSub.textContent = data.message || 'โหลดรายชื่อไม่สำเร็จ';
                    peopleBody.innerHTML = '';
                    return;
                }
                renderPeople(data);
            })
            .catch(() => {
                peopleSub.textContent = 'โหลดรายชื่อไม่สำเร็จ';
                peopleBody.innerHTML = '';
            });
    });

    document.addEventListener('keydown', function (ev) {
        if (ev.key === 'Escape' && peopleModal && peopleModal.classList.contains('is-open')) {
            closePeopleModal();
        }
    });

    if (peopleSearch) {
        peopleSearch.addEventListener('input', function () {
            const q = peopleSearch.value.trim().toLowerCase();
            peopleBody.querySelectorAll('.sk-person').forEach((row) => {
                row.hidden = Boolean(q) && !(row.dataset.search || '').includes(q);
            });
        });
    }

    document.addEventListener('click', function (ev) {
        const kpi = ev.target.closest('#skKpis [data-sk-filter]');
        if (kpi) applyScoreFilter(kpi.getAttribute('data-sk-filter'));
    });

    (function initAdminMatrix() {
        const root = document.querySelector('[data-sk-matrix]');
        if (!root) return;
        const page = document.querySelector('.sk-matrix-page');
        const rows = root.querySelectorAll('tbody tr');
        const live = root.querySelector('[data-sk-mx-q]');
        const countEl = root.querySelector('[data-sk-mx-count]');
        const catBtns = root.querySelectorAll('[data-sk-mx-cat]');
        const kpis = document.querySelectorAll('[data-sk-mx-filter]');
        const densityBtn = root.querySelector('[data-sk-mx-density]');
        let toneFilter = '';

        function visibleCats() {
            const on = [];
            catBtns.forEach((btn) => {
                if (btn.classList.contains('is-on')) on.push(btn.getAttribute('data-sk-mx-cat'));
            });
            return on;
        }

        function apply() {
            const q = (live && live.value.trim().toLowerCase()) || '';
            const cats = visibleCats();
            const hideCats = catBtns.length && cats.length && cats.length < catBtns.length;
            const catSet = hideCats ? new Set(cats) : null;
            root.querySelectorAll('[data-cat]').forEach((el) => {
                const cat = el.getAttribute('data-cat');
                el.hidden = Boolean(catSet && cat && !catSet.has(cat));
            });
            let shown = 0;
            rows.forEach((row) => {
                const search = row.getAttribute('data-search') || '';
                const tones = ' ' + (row.getAttribute('data-tones') || '') + ' ';
                const worst = row.getAttribute('data-worst') || '';
                let ok = !q || search.indexOf(q) !== -1;
                if (ok && toneFilter === 'critical') ok = tones.indexOf(' critical ') !== -1;
                else if (ok && toneFilter === 'develop') ok = tones.indexOf(' develop ') !== -1;
                else if (ok && toneFilter === 'pending') ok = tones.indexOf(' pending ') !== -1;
                else if (ok && toneFilter === 'pass') ok = tones.indexOf(' pass ') !== -1 || tones.indexOf(' exceed ') !== -1;
                else if (ok && toneFilter === 'ok') ok = worst === 'pass' || worst === 'exceed';
                row.hidden = !ok;
                if (ok) shown += 1;
            });
            if (countEl) countEl.textContent = shown + ' แถว';
        }

        if (live) live.addEventListener('input', apply);
        catBtns.forEach((btn) => {
            btn.addEventListener('click', function () {
                btn.classList.toggle('is-on');
                btn.setAttribute('aria-pressed', btn.classList.contains('is-on') ? 'true' : 'false');
                if (!visibleCats().length) {
                    catBtns.forEach((b) => {
                        b.classList.add('is-on');
                        b.setAttribute('aria-pressed', 'true');
                    });
                }
                apply();
            });
        });
        kpis.forEach((kpi) => {
            kpi.addEventListener('click', function () {
                const next = kpi.getAttribute('data-sk-mx-filter') || '';
                toneFilter = toneFilter === next ? '' : next;
                kpis.forEach((k) => k.classList.toggle('is-on', (k.getAttribute('data-sk-mx-filter') || '') === toneFilter));
                apply();
            });
        });
        if (densityBtn && page) {
            densityBtn.addEventListener('click', function () {
                const on = page.classList.toggle('is-dense');
                densityBtn.setAttribute('aria-pressed', on ? 'true' : 'false');
                densityBtn.textContent = on ? 'โปร่ง' : 'หนาแน่น';
            });
        }
    })();

    (function initAdminImport() {
        const form = document.querySelector('[data-sk-import]');
        if (!form) return;
        const cycle = form.querySelector('[data-sk-import-cycle]');
        const nameInput = form.querySelector('[name="cycle_name"]');
        const codeInput = form.querySelector('[name="cycle_code"]');
        const newBox = form.querySelector('[data-sk-import-new]');
        const existingBox = form.querySelector('[data-sk-import-existing]');
        const errorBox = form.querySelector('[data-sk-import-error]');
        // JS คุมการโชว์/ซ่อนเอง — CSS :has() เป็นแค่ตัวเสริมสำหรับเบราว์เซอร์ใหม่
        form.classList.add('is-js');

        function fillFromCycle() {
            if (!cycle || !nameInput) return;
            const opt = cycle.options[cycle.selectedIndex];
            if (!opt) return;
            nameInput.value = opt.getAttribute('data-name') || '';
            if (codeInput) codeInput.value = opt.getAttribute('data-code') || '';
        }

        function showError(msg) {
            if (!errorBox) {
                if (msg) window.alert(msg);
                return;
            }
            errorBox.textContent = msg || '';
            errorBox.hidden = !msg;
        }

        function syncMode() {
            const existing = form.querySelector('input[name="mode"][value="existing"]');
            const on = Boolean(existing && existing.checked);
            if (cycle) cycle.disabled = !on;
            if (nameInput) nameInput.required = !on;
            if (newBox) newBox.classList.toggle('is-on', !on);
            if (existingBox) existingBox.classList.toggle('is-on', on);
            form.querySelectorAll('.sk-choice-card').forEach((card) => {
                const input = card.querySelector('input');
                card.classList.toggle('is-on', Boolean(input && input.checked));
            });
            if (on) fillFromCycle();
            else {
                if (nameInput) nameInput.value = '';
                if (codeInput) codeInput.value = '';
            }
            showError('');
        }

        form.querySelectorAll('input[name="mode"]').forEach((el) => el.addEventListener('change', syncMode));
        if (cycle) cycle.addEventListener('change', fillFromCycle);
        form.querySelectorAll('.sk-file input[type="file"]').forEach((input) => {
            input.addEventListener('change', function () {
                const name = input.closest('.sk-file') && input.closest('.sk-file').querySelector('.sk-file-name');
                if (name) name.textContent = (input.files && input.files[0] && input.files[0].name) || 'ยังไม่ได้เลือกไฟล์';
                showError('');
            });
        });
        syncMode();
        form.addEventListener('submit', function (ev) {
            const file = form.querySelector('input[name="file"]');
            const jd = form.querySelector('input[name="jd_file"]');
            if ((!file || !file.files.length) && (!jd || !jd.files.length)) {
                ev.preventDefault();
                showError('กรุณาเลือกไฟล์ผลรอบนี้ หรือไฟล์คลังตำแหน่งอย่างน้อยหนึ่งไฟล์');
                if (file) file.focus();
            }
        });
    })();

    (function initAdminPromotion() {
        const root = document.querySelector('[data-sk-promo]');
        if (!root) return;
        const live = root.querySelector('[data-sk-promo-q]');
        const countEl = root.querySelector('[data-sk-promo-count]');
        const rows = root.querySelectorAll('tbody tr');
        if (!live) return;
        live.addEventListener('input', function () {
            const q = live.value.trim().toLowerCase();
            let shown = 0;
            rows.forEach((row) => {
                const ok = !q || (row.getAttribute('data-search') || '').indexOf(q) !== -1;
                row.hidden = !ok;
                if (ok) shown += 1;
            });
            if (countEl) countEl.textContent = shown + ' รายการในหน้านี้';
        });
    })();
})();
