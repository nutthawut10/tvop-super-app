/**
 * Supervisor picker on Kaizen submit / edit form.
 * Same-dept list: JL7+ (or strictly above submitter if submitter is JL7+).
 * User must tick one person — never auto-selected. Max 1 supervisor.
 */
(function () {
    'use strict';

    var dataEl = document.getElementById('kzSubmitPickerData');
    if (!dataEl || !window.KaizenUserPicker) return;

    var usersUrl = dataEl.dataset.usersUrl;
    var staticUrl = dataEl.dataset.staticUrl || '/static/';
    var currentUserId = parseInt(dataEl.dataset.currentUserId, 10) || 0;
    var currentUserJl = parseInt(dataEl.dataset.currentJl, 10) || 0;
    var minJl = parseInt(dataEl.dataset.minJl, 10) || 7;
    var maxSelect = parseInt(dataEl.dataset.maxSelect, 10) || 1;
    var initialRaw = (dataEl.dataset.initialIds || '').trim();
    var initialIds = initialRaw
        ? initialRaw.split(',').map(function (v) { return parseInt(v, 10); }).filter(Boolean)
        : [];

    var hintEl = document.getElementById('submitSupervisorHint');
    var blockEl = document.getElementById('submitSupervisorBlock');
    var autoPanel = document.getElementById('kzSupAutoPanel');
    var autoMeta = document.getElementById('kzSupAutoMeta');
    var autoList = document.getElementById('kzSupAutoList');
    var autoEmpty = document.getElementById('kzSupAutoEmpty');
    var modeAutoBtn = document.getElementById('kzSupModeAuto');
    var modeCustomBtn = document.getElementById('kzSupModeCustom');
    var deptEl = document.getElementById('submitter_department');

    var allUsers = [];
    var autoMatches = [];
    var mode = 'auto';

    var picker = KaizenUserPicker.create({
        rootId: 'submitSupervisorPicker',
        hiddenId: 'submitSupervisorIds',
        triggerId: 'submitSupervisorTrigger',
        panelId: 'submitSupervisorPanel',
        searchId: 'submitSupervisorSearch',
        listId: 'submitSupervisorList',
        emptyId: 'submitSupervisorEmpty',
        chipsId: 'submitSupervisorChips',
        staticUrl: staticUrl,
        multi: true,
        maxSelect: maxSelect,
        onChange: function () {
            if (mode === 'auto') renderAutoList();
            updateHint();
            if (typeof window.__kzRefreshReview === 'function') {
                window.__kzRefreshReview();
            }
        }
    });

    if (!picker) return;

    function escHtml(str) {
        return String(str == null ? '' : str)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    }

    function escAttr(str) {
        return escHtml(str).replace(/"/g, '&quot;').replace(/'/g, '&#39;');
    }

    function initials(name) {
        return escHtml((name || '?').charAt(0).toUpperCase());
    }

    function parseJobLevel(user) {
        if (user && user.job_level > 0) return user.job_level;
        var s = String((user && user.job_title) || '');
        var m = s.match(/(?:jl|pc)\s*-?\s*(\d+)/i);
        if (m) return parseInt(m[1], 10);
        m = s.match(/^(\d+)$/);
        return m ? parseInt(m[1], 10) : 0;
    }

    function jobLevelLabel(user) {
        var raw = String((user && user.job_title) || '');
        var m = raw.match(/(JL|PC)\s*-?\s*\d+/i);
        if (m) return m[0].replace(/\s+/g, '').toUpperCase();
        var n = parseJobLevel(user);
        return n ? ('JL' + n) : '';
    }

    /** Minimum JL to list: JL7+, or strictly above submitter when submitter is already JL7+. */
    function eligibleMinJl() {
        if (currentUserJl >= minJl) return currentUserJl + 1;
        return minJl;
    }

    function jlFilterLabel() {
        var need = eligibleMinJl();
        if (currentUserJl >= minJl) {
            return 'JL' + need + ' ขึ้นไป (สูงกว่าคุณ)';
        }
        return 'JL' + need + ' ขึ้นไป';
    }

    function sameDept(a, b) {
        return String(a || '').trim().toLowerCase() === String(b || '').trim().toLowerCase();
    }

    function currentDept() {
        return deptEl ? String(deptEl.value || '').trim() : '';
    }

    function avatarHtml(user) {
        var pic = user.profile_picture;
        if (pic) {
            return '<img src="' + escAttr(staticUrl + pic) + '" alt="" class="kz-up-avatar-img" ' +
                'onerror="this.style.display=\'none\';this.nextElementSibling.style.display=\'flex\'">' +
                '<span class="kz-up-avatar-fallback" style="display:none">' + initials(user.name) + '</span>';
        }
        return '<span class="kz-up-avatar-fallback">' + initials(user.name) + '</span>';
    }

    function filterSelf(users) {
        return (users || []).filter(function (u) { return u.id !== currentUserId; });
    }

    /** Custom + auto lists: never show self; only JL-eligible candidates. */
    function filterEligible(users) {
        var need = eligibleMinJl();
        return filterSelf(users).filter(function (u) {
            return parseJobLevel(u) >= need;
        });
    }

    function findAutoMatches(dept) {
        if (!dept) return [];
        var need = eligibleMinJl();
        return allUsers.filter(function (u) {
            return sameDept(u.department, dept) && parseJobLevel(u) >= need;
        }).sort(function (a, b) {
            var d = parseJobLevel(b) - parseJobLevel(a);
            if (d) return d;
            return String(a.name || '').localeCompare(String(b.name || ''), 'th');
        });
    }

    function setMode(next, opts) {
        opts = opts || {};
        mode = next === 'custom' ? 'custom' : 'auto';
        if (blockEl) {
            blockEl.classList.toggle('is-auto', mode === 'auto');
            blockEl.classList.toggle('is-custom', mode === 'custom');
        }
        if (autoPanel) autoPanel.hidden = mode !== 'auto';
        if (modeAutoBtn) {
            modeAutoBtn.classList.toggle('is-active', mode === 'auto');
            modeAutoBtn.setAttribute('aria-selected', mode === 'auto' ? 'true' : 'false');
        }
        if (modeCustomBtn) {
            modeCustomBtn.classList.toggle('is-active', mode === 'custom');
            modeCustomBtn.setAttribute('aria-selected', mode === 'custom' ? 'true' : 'false');
        }
        if (mode === 'auto' && opts.apply !== false) {
            applyAuto({ keepSelection: !!opts.keepSelection });
        } else {
            updateHint();
        }
    }

    function applyAuto(opts) {
        opts = opts || {};
        var dept = currentDept();
        autoMatches = findAutoMatches(dept);
        renderAutoMeta(dept);

        if (!dept) {
            if (!opts.keepSelection) picker.clear();
            renderAutoList();
            updateHint();
            return;
        }

        if (opts.keepSelection) {
            // Keep only picks that are still eligible in the new list.
            var pickIds = picker.getValues().filter(function (id) {
                return autoMatches.some(function (u) { return u.id === id; });
            }).slice(0, maxSelect);
            picker.setValues(pickIds);
        } else {
            // Show candidates — never auto-tick.
            picker.clear();
        }
        renderAutoList();
        updateHint();
    }

    function renderAutoMeta(dept) {
        if (!autoMeta) return;
        if (!dept) {
            autoMeta.innerHTML =
                '<span class="kz-sup-pill kz-sup-pill--muted"><i class="fas fa-building"></i> ยังไม่เลือกแผนก</span>' +
                '<span class="kz-sup-pill"><i class="fas fa-layer-group"></i> ' + escHtml(jlFilterLabel()) + '</span>' +
                '<span class="kz-sup-pill"><i class="fas fa-user-check"></i> เลือกได้ 1 คน</span>';
            return;
        }
        autoMeta.innerHTML =
            '<span class="kz-sup-pill"><i class="fas fa-building"></i> ' + escHtml(dept) + '</span>' +
            '<span class="kz-sup-pill"><i class="fas fa-layer-group"></i> ' + escHtml(jlFilterLabel()) + '</span>' +
            '<span class="kz-sup-count">' + autoMatches.length + ' คน</span>';
    }

    function renderAutoList() {
        if (!autoList || !autoEmpty) return;
        var selectedIds = picker.getValues();
        var need = eligibleMinJl();

        if (!currentDept()) {
            autoList.innerHTML = '';
            autoEmpty.hidden = false;
            autoEmpty.innerHTML =
                '<div class="kz-sup-empty-icon"><i class="fas fa-sitemap"></i></div>' +
                '<strong>เลือกแผนกก่อน</strong>' +
                '<p>ระบบจะแสดงรายชื่อ JL' + need + ' ขึ้นไปในแผนกนั้น ให้คุณติ๊กเลือก 1 คน</p>';
            return;
        }

        if (!autoMatches.length) {
            autoList.innerHTML = '';
            autoEmpty.hidden = false;
            autoEmpty.innerHTML =
                '<div class="kz-sup-empty-icon"><i class="fas fa-user-slash"></i></div>' +
                '<strong>ไม่พบหัวหน้า ' + escHtml(jlFilterLabel()) + ' ในแผนกนี้</strong>' +
                '<p>สลับไป「กำหนดเอง」เพื่อค้นหาและเลือกจากทุกแผนก</p>' +
                '<button type="button" class="kz-sup-empty-btn" id="kzSupEmptyCustom">' +
                    '<i class="fas fa-sliders-h"></i> กำหนดเอง' +
                '</button>';
            var btn = document.getElementById('kzSupEmptyCustom');
            if (btn) btn.addEventListener('click', function () { setMode('custom'); });
            return;
        }

        autoEmpty.hidden = true;
        autoList.innerHTML = autoMatches.map(function (u) {
            var on = selectedIds.indexOf(u.id) >= 0;
            var jl = jobLevelLabel(u);
            return '<button type="button" class="kz-sup-card' + (on ? ' is-on' : '') +
                '" data-id="' + u.id + '" aria-pressed="' + (on ? 'true' : 'false') + '">' +
                '<span class="kz-up-avatar">' + avatarHtml(u) + '</span>' +
                '<span class="kz-sup-card-body">' +
                    '<strong>' + escHtml(u.name) + '</strong>' +
                    '<em>' + escHtml(u.department || '—') +
                        (u.employee_id ? ' · ' + escHtml(u.employee_id) : '') + '</em>' +
                '</span>' +
                (jl ? '<span class="kz-sup-jl">' + escHtml(jl) + '</span>' : '') +
                '<span class="kz-sup-card-check" aria-hidden="true"><i class="fas fa-check"></i></span>' +
            '</button>';
        }).join('');
    }

    function updateHint() {
        if (!hintEl) return;
        var selected = picker.getSelected ? picker.getSelected() : [];
        if (mode === 'auto') {
            if (!currentDept()) {
                hintEl.innerHTML = '<i class="fas fa-info-circle"></i> เลือกแผนกด้านบน — แล้วติ๊กเลือกหัวหน้า 1 คนจากรายชื่อ';
                return;
            }
            if (!autoMatches.length) {
                hintEl.innerHTML = '<i class="fas fa-info-circle"></i> ไม่พบ ' + escHtml(jlFilterLabel()) +
                    ' ในแผนกนี้ — ใช้โหมดกำหนดเองได้';
                return;
            }
            if (!selected.length) {
                hintEl.innerHTML = '<i class="fas fa-hand-pointer"></i> ติ๊กเลือกหัวหน้า <strong>1 คน</strong> จากรายชื่อด้านบน' +
                    ' · ถ้าไม่เลือก ระบบจะส่งตรง Admin ตรวจ';
                return;
            }
            hintEl.innerHTML = '<i class="fas fa-user-check"></i> หัวหน้าที่เลือก: <strong>' +
                escHtml(selected[0].name) + '</strong>';
            return;
        }
        if (!selected.length) {
            hintEl.innerHTML = '<i class="fas fa-info-circle"></i> ไม่เลือกหัวหน้า — ระบบจะส่งตรง Admin ตรวจ';
        } else {
            hintEl.innerHTML = '<i class="fas fa-user-check"></i> หัวหน้าที่เลือก: <strong>' +
                escHtml(selected[0].name) + '</strong>';
        }
    }

    if (autoList) {
        autoList.addEventListener('click', function (e) {
            var card = e.target.closest('.kz-sup-card');
            if (!card) return;
            var id = parseInt(card.getAttribute('data-id'), 10);
            if (!id) return;
            var ids = picker.getValues();
            var idx = ids.indexOf(id);
            if (idx >= 0) {
                picker.setValues([]);
            } else {
                // Single-select: replace any previous pick.
                picker.setValues([id]);
            }
            // setValues fires onChange → refreshes step-5 workflow preview.
            renderAutoList();
            updateHint();
        });
    }

    function onModeClick(next) {
        if (next === mode) return;
        if (next === 'auto') setMode('auto', { keepSelection: false });
        else setMode('custom');
    }

    if (modeAutoBtn) modeAutoBtn.addEventListener('click', function () { onModeClick('auto'); });
    if (modeCustomBtn) modeCustomBtn.addEventListener('click', function () { onModeClick('custom'); });

    if (deptEl) {
        deptEl.addEventListener('change', function () {
            if (mode === 'auto') applyAuto({ keepSelection: false });
        });
    }

    fetch(usersUrl)
        .then(function (r) {
            if (!r.ok) throw new Error('load failed');
            return r.json();
        })
        .then(function (data) {
            if (!data.success) throw new Error(data.message || 'load failed');
            allUsers = filterEligible(data.data || []);
            picker.setUsers(allUsers);

            var dept = currentDept();
            autoMatches = findAutoMatches(dept);
            var autoIds = autoMatches.map(function (u) { return u.id; });
            var saved = initialIds.filter(function (id) { return id !== currentUserId; })
                .slice(0, maxSelect);

            if (saved.length) {
                var allSavedInAuto = saved.every(function (id) { return autoIds.indexOf(id) >= 0; });
                picker.setValues(saved);
                if (allSavedInAuto && dept) {
                    setMode('auto', { keepSelection: true, apply: true });
                } else {
                    setMode('custom');
                }
            } else {
                // List candidates for the current department; do not pre-select.
                setMode('auto', { keepSelection: false });
            }
        })
        .catch(function () {
            setMode('custom');
            if (hintEl) {
                hintEl.innerHTML = '<i class="fas fa-exclamation-circle"></i> โหลดรายชื่อหัวหน้าไม่สำเร็จ — รีเฟรชหน้าแล้วลองใหม่';
            }
        });

})();
