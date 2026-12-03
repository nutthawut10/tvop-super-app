(function () {
    'use strict';

    function csrfToken() {
        var meta = document.querySelector('meta[name="csrf-token"]');
        if (meta && meta.content) return meta.content;
        var inp = document.querySelector('input[name="csrf_token"]');
        return inp ? inp.value : '';
    }

    function showToast(msg, isError) {
        var el = document.getElementById('rcToast');
        if (!el) {
            el = document.createElement('div');
            el.id = 'rcToast';
            el.className = 'rc-toast';
            document.body.appendChild(el);
        }
        el.textContent = msg;
        el.classList.toggle('is-err', !!isError);
        el.classList.add('show');
        clearTimeout(el._timer);
        el._timer = setTimeout(function () {
            el.classList.remove('show');
        }, 2800);
    }

    // 1. Profile Tabs
    document.querySelectorAll('[data-rc-tab]').forEach(function (btn) {
        btn.addEventListener('click', function () {
            var target = btn.getAttribute('data-rc-tab');
            var group = btn.closest('[data-rc-tabs]');
            if (!group) return;
            group.querySelectorAll('[data-rc-tab]').forEach(function (b) {
                b.classList.toggle('on', b === btn);
            });
            var scope = group.parentElement || document;
            scope.querySelectorAll('[data-rc-pane]').forEach(function (pane) {
                pane.hidden = pane.getAttribute('data-rc-pane') !== target;
            });
        });
    });

    // 2. Bulk checkbox selection in Candidates table
    var checkAll = document.getElementById('rcCheckAll');
    var bulkBar = document.getElementById('rcBulkBar');
    var bulkCount = document.getElementById('rcBulkCount');
    var rowChecks = Array.prototype.slice.call(document.querySelectorAll('.rc-row-check'));

    function syncBulkBar() {
        if (!bulkBar) return;
        var selected = rowChecks.filter(function (c) { return c.checked; });
        if (bulkCount) bulkCount.textContent = String(selected.length);
        bulkBar.hidden = selected.length === 0;
    }

    if (checkAll) {
        checkAll.addEventListener('change', function () {
            rowChecks.forEach(function (c) { c.checked = checkAll.checked; });
            syncBulkBar();
        });
    }
    rowChecks.forEach(function (c) {
        c.addEventListener('change', syncBulkBar);
    });
    var pdfBtn = document.getElementById('rcExportPdf');
    if (pdfBtn) {
        pdfBtn.addEventListener('click', function () {
            var ids = rowChecks.filter(function (c) { return c.checked; }).map(function (c) { return c.value; });
            if (!ids.length) return;
            var url = pdfBtn.getAttribute('data-url');
            window.location = url + '?' + ids.map(function (id) { return 'ids=' + encodeURIComponent(id); }).join('&');
        });
    }

    // 3. Kanban Drag & Drop
    var draggedCard = null;
    document.querySelectorAll('.rc-ticket[draggable="true"]').forEach(function (card) {
        card.addEventListener('dragstart', function (e) {
            draggedCard = card;
            card.classList.add('is-dragging');
            if (e.dataTransfer) {
                e.dataTransfer.effectAllowed = 'move';
                e.dataTransfer.setData('text/plain', card.getAttribute('data-cand-id') || '');
            }
        });
        card.addEventListener('dragend', function () {
            card.classList.remove('is-dragging');
            document.querySelectorAll('.rc-col.is-over').forEach(function (col) {
                col.classList.remove('is-over');
            });
            draggedCard = null;
        });
    });

    function refreshColumnCounts() {
        document.querySelectorAll('.rc-col[data-stage-col]').forEach(function (col) {
            var key = col.getAttribute('data-stage-col');
            var cards = col.querySelectorAll('.rc-ticket');
            var badge = col.querySelector('[data-col-count]');
            if (badge) badge.textContent = String(cards.length);
            var emptyHint = col.querySelector('.rc-col-empty');
            if (emptyHint) emptyHint.hidden = cards.length > 0;
            var stepBadge = document.querySelector('[data-step-count="' + key + '"]');
            if (stepBadge) stepBadge.textContent = String(cards.length);
        });
    }

    document.querySelectorAll('.rc-col[data-stage-col]').forEach(function (col) {
        col.addEventListener('dragover', function (e) {
            if (!draggedCard) return;
            e.preventDefault();
            col.classList.add('is-over');
        });
        col.addEventListener('dragleave', function (e) {
            if (!col.contains(e.relatedTarget)) {
                col.classList.remove('is-over');
            }
        });
        col.addEventListener('drop', function (e) {
            e.preventDefault();
            col.classList.remove('is-over');
            if (!draggedCard) return;
            var newStage = col.getAttribute('data-stage-col');
            var url = draggedCard.getAttribute('data-move-url');
            if (!newStage || !url) return;

            var listWrap = col.querySelector('.rc-col-list') || col;
            listWrap.appendChild(draggedCard);
            var sel = draggedCard.querySelector('select[name="stage"]');
            if (sel) sel.value = newStage;
            refreshColumnCounts();

            fetch(url, {
                method: 'POST',
                credentials: 'same-origin',
                headers: {
                    'Content-Type': 'application/json',
                    'X-Requested-With': 'XMLHttpRequest',
                    'X-CSRFToken': csrfToken()
                },
                body: JSON.stringify({ stage: newStage })
            })
                .then(function (r) { return r.json(); })
                .then(function (data) {
                    if (data && data.success) {
                        showToast(data.message || 'ย้ายขั้นเรียบร้อยแล้ว', false);
                    } else {
                        showToast((data && data.message) || 'ไม่สามารถย้ายขั้นได้', true);
                    }
                })
                .catch(function () {
                    showToast('เกิดข้อผิดพลาดในการบันทึกขั้น', true);
                });
        });
    });

    // 4. Smart JD Match live preview on Candidate Form
    var jdInput = document.querySelector('input[name="jd_match"]');
    var skillsInput = document.querySelector('input[name="skills"]');
    var expInput = document.querySelector('input[name="experience_years"]');
    var autoBtn = document.getElementById('rcCalcMatchBtn');
    if (autoBtn && jdInput) {
        autoBtn.addEventListener('click', function () {
            var names = ['skills', 'summary', 'achievements', 'education', 'degree', 'major', 'university', 'graduation_year', 'certificate', 'gpa', 'current_title', 'previous_title', 'experience_years', 'current_salary', 'expected_salary', 'available_days'];
            var payload = {};
            names.forEach(function (name) {
                var el = document.querySelector('[name="' + name + '"]');
                payload[name] = el ? el.value : '';
            });
            var reqSel = document.getElementById('f_requisition_id');
            payload.requisition_id = reqSel ? reqSel.value : '';
            fetch(autoBtn.getAttribute('data-url'), {
                method: 'POST',
                credentials: 'same-origin',
                headers: {
                    'Content-Type': 'application/json',
                    'X-CSRFToken': csrfToken(),
                    'X-Requested-With': 'XMLHttpRequest'
                },
                body: JSON.stringify(payload)
            }).then(function (r) { return r.json(); }).then(function (data) {
                if (!data || !data.success) {
                    showToast('คำนวณคะแนนไม่สำเร็จ', true);
                    return;
                }
                jdInput.value = String(data.match);
                jdInput.classList.add('is-ai-filled');
                showToast('ความตรงตำแหน่งจากข้อมูลที่กรอก: ' + data.match + '%', false);
            }).catch(function () {
                showToast('คำนวณคะแนนไม่สำเร็จ', true);
            });
        });
    }

    // 5. AI Resume Upload & Auto-Fill with Multi-Stage Progress Bar
    var dropzone = document.getElementById('rcAiDropzone');
    var aiFileInput = document.getElementById('rcAiResumeInput');
    var manualFileInput = document.getElementById('rcManualResumeInput');
    var statusBox = document.getElementById('rcAiStatusBox');
    var filledCountHint = document.getElementById('rcFilledCountHint');
    var progWrap = document.getElementById('rcAiProgressWrap');
    var progBar = document.getElementById('rcAiProgBar');
    var progPct = document.getElementById('rcAiProgPct');
    var progLabel = document.getElementById('rcAiProgLabel');
    var progTimer = null;

    function setAiProgress(pct, labelHtml, activeStep, state) {
        if (!progWrap || !progBar || !progPct || !progLabel) return;
        progWrap.hidden = false;
        var clamped = Math.max(0, Math.min(100, Math.round(pct)));
        progBar.style.width = clamped + '%';
        progBar.classList.toggle('is-done', state === 'done');
        progBar.classList.toggle('is-error', state === 'error');
        progPct.textContent = clamped + '%';
        if (labelHtml) progLabel.innerHTML = labelHtml;

        document.querySelectorAll('[data-ai-step]').forEach(function (stepEl) {
            var n = parseInt(stepEl.getAttribute('data-ai-step') || '0', 10);
            stepEl.classList.toggle('is-done', state === 'done' || n < activeStep);
            stepEl.classList.toggle('is-active', state !== 'done' && state !== 'error' && n === activeStep);
        });
    }

    function confidenceBand(score) {
        return score >= 85 ? 'is-high' : (score >= 70 ? 'is-mid' : 'is-low');
    }

    function confidenceHint(score, kind) {
        if (kind === 'draft') {
            return 'ความมั่นใจของร่างที่ AI เขียน ' + score + ' จาก 100';
        }
        var reason = score >= 85 ? 'พบในเอกสารชัด' : (score >= 70 ? 'ประกอบจากข้อความในเอกสาร' : 'ควรตรวจเอง');
        return reason + ' · ความมั่นใจ ' + score + ' จาก 100';
    }

    function clearConfidence(el) {
        if (!el) return;
        el.classList.remove('is-ai-filled');
        delete el.dataset.aiValue;
        var host = el.closest('label') || el.parentElement;
        var badge = host && host.querySelector(':scope > .rc-conf');
        if (badge) badge.remove();
    }

    function showConfidence(el, score, kind) {
        score = parseInt(score, 10);
        if (!el || !score) return;
        var host = el.closest('label') || el.parentElement;
        if (!host) return;
        var badge = host.querySelector(':scope > .rc-conf');
        if (!badge) {
            badge = document.createElement('span');
            badge.className = 'rc-conf';
            host.appendChild(badge);
        }
        badge.textContent = String(score);
        badge.classList.remove('is-high', 'is-mid', 'is-low');
        badge.classList.add(confidenceBand(score));
        var hint = confidenceHint(score, kind);
        badge.title = hint;
        badge.setAttribute('aria-label', hint);
    }

    function fillField(id, val, score) {
        if (val === undefined || val === null || val === '') return false;
        var el = document.getElementById(id);
        if (!el) return false;
        if (el.type === 'number' && Number(val) === 0 && Number(el.value) > 0) return false;
        el.value = String(val);
        el.classList.add('is-ai-filled');
        el.dataset.aiValue = el.value;
        showConfidence(el, score);
        return true;
    }

    document.addEventListener('input', function (event) {
        var el = event.target;
        if (!el || !el.dataset || el.dataset.aiValue === undefined) return;
        if (el.value !== el.dataset.aiValue) clearConfidence(el);
    });

    window.rcShowConfidence = showConfidence;
    window.rcClearConfidence = clearConfidence;

    var resumeObjectUrl = '';

    function fileExt(name) {
        var clean = String(name || '').split('?')[0].split('#')[0];
        return (clean.split('.').pop() || '').toLowerCase();
    }

    function staticResumeUrl(path) {
        var clean = String(path || '').replace(/\\/g, '/').replace(/^\/+/, '');
        if (!clean || clean.indexOf('uploads/recruit/') !== 0) return '';
        var prefix = window.location.pathname.indexOf('/scan/') === 0 ? '/scan' : '';
        return prefix + '/static/' + clean;
    }

    function paintInlinePreview(url, name, ext) {
        var box = document.getElementById('rcInlinePreview');
        if (!box) return;
        box.hidden = false;
        box.innerHTML = '';
        if (['png', 'jpg', 'jpeg', 'gif', 'webp'].indexOf(ext) >= 0) {
            var img = document.createElement('img');
            img.alt = name || 'เอกสารแนบ';
            img.src = url;
            box.appendChild(img);
        } else if (ext && ext !== 'doc') {
            var frame = document.createElement('iframe');
            frame.title = name || 'เอกสารแนบ';
            frame.src = url;
            box.appendChild(frame);
        }
    }

    function showResumePreview(file, serverUrl, serverName, serverPath) {
        var badge = document.getElementById('rcAttachedResumeBadge');
        var badgeTxt = document.getElementById('rcAttachedResumeText');
        if (!badge || !badgeTxt) return;
        var displayName = serverName || (file && file.name) || 'เอกสารแนบ';
        var path = serverPath || badge.getAttribute('data-path') || '';
        var url = serverUrl || staticResumeUrl(path);
        if (!url && file) {
            if (resumeObjectUrl) URL.revokeObjectURL(resumeObjectUrl);
            resumeObjectUrl = URL.createObjectURL(file);
            url = resumeObjectUrl;
        }
        var ext = fileExt(displayName);
        badge.hidden = false;
        badge.setAttribute('data-url', url);
        badge.setAttribute('data-path', path);
        badge.setAttribute('data-name', displayName);
        badge.setAttribute('data-ext', ext);
        badgeTxt.textContent = 'แนบแล้ว: ' + displayName;
        if (url) paintInlinePreview(url, displayName, ext);
    }

    var attachOnlyNext = false;

    function useManualResume(file, reason) {
        if (!dropzone) return;
        clearInterval(progTimer);
        dropzone.classList.remove('is-loading');
        dropzone.classList.add('is-manual');
        dropzone.setAttribute('data-llm', '0');
        var title = dropzone.querySelector('[data-ai-title]');
        var note = dropzone.querySelector('[data-ai-note]');
        var icon = dropzone.querySelector('[data-ai-icon] i');
        if (title) title.textContent = 'แนบเรซูเม่แล้วกรอกเอง';
        if (note) note.textContent = reason || 'แนบไฟล์ไว้กับใบสมัครแล้ว กรอกข้อมูลในช่องด้านล่างเอง';
        if (icon) icon.className = 'fas fa-file-arrow-up';
        var aiBtn = dropzone.querySelector('[data-ai-upload]');
        var manualBtn = dropzone.querySelector('[data-manual-upload]');
        if (aiBtn) aiBtn.hidden = true;
        if (manualBtn) {
            manualBtn.hidden = false;
            manualBtn.classList.add('rc-btn-primary');
            manualBtn.classList.remove('rc-btn-ghost');
        }
        if (progWrap) progWrap.hidden = true;
        if (!file) return;
        showResumePreview(file);
        var named = document.getElementById('rcManualResumeInput');
        if (named && named !== aiFileInput) {
            try {
                var transfer = new DataTransfer();
                transfer.items.add(file);
                named.files = transfer.files;
            } catch (err) { /* บางเบราว์เซอร์ไม่ให้ใส่ไฟล์ที่เลือกไว้ให้ช่องอื่น */ }
        }
    }

    function takeResume(file) {
        if (!file || !dropzone) return;
        if (attachOnlyNext || dropzone.getAttribute('data-llm') !== '1') {
            attachOnlyNext = false;
            useManualResume(file, 'แนบไฟล์ไว้กับใบสมัครแล้ว กรอกข้อมูลในช่องด้านล่างเอง');
            showToast('แนบเอกสารแล้ว กรอกข้อมูลในแบบฟอร์มได้เลย', false);
            return;
        }
        runAiResumeParse(file);
    }

    function runAiResumeParse(file) {
        if (!file || !dropzone) return;
        var parseUrl = dropzone.getAttribute('data-parse-url');
        if (!parseUrl) return;
        if (aiFileInput && aiFileInput.files && aiFileInput.files[0] !== file) {
            try {
                var transfer = new DataTransfer();
                transfer.items.add(file);
                aiFileInput.files = transfer.files;
            } catch (err) { /* บางเบราว์เซอร์ไม่ให้ตั้งไฟล์ที่ลากมาวาง */ }
        }
        showResumePreview(file);

        clearInterval(progTimer);
        dropzone.classList.add('is-loading');
        if (statusBox) statusBox.hidden = true;

        var currentPct = 6;
        setAiProgress(
            currentPct,
            '<i class="fas fa-circle-notch fa-spin" style="color:var(--rc-green-2)"></i> กำลังอัปโหลดไฟล์ <b>' + file.name + '</b>...',
            1,
            'running'
        );

        progTimer = setInterval(function () {
            if (currentPct < 32) {
                currentPct += 4;
                setAiProgress(
                    currentPct,
                    '<i class="fas fa-circle-notch fa-spin" style="color:var(--rc-green-2)"></i> กำลังอ่านข้อความ / OCR จากไฟล์ <b>' + file.name + '</b>...',
                    2,
                    'running'
                );
            } else if (currentPct < 78) {
                currentPct += 3;
                setAiProgress(
                    currentPct,
                    '<i class="fas fa-circle-notch fa-spin" style="color:var(--rc-green-2)"></i> AI LLM กำลังสกัดข้อมูลผู้สมัครและคำนวณ JD Match...',
                    3,
                    'running'
                );
            } else if (currentPct < 92) {
                currentPct += 1;
                setAiProgress(
                    currentPct,
                    '<i class="fas fa-circle-notch fa-spin" style="color:var(--rc-green-2)"></i> กำลังจัดโครงสร้างข้อมูลสำหรับกรอกลงฟอร์ม...',
                    3,
                    'running'
                );
            }
        }, 320);

        var fd = new FormData();
        fd.append('resume_file', file);
        var reqSel = document.getElementById('f_requisition_id');
        if (reqSel && reqSel.value) {
            fd.append('requisition_id', reqSel.value);
        }

        fetch(parseUrl, {
            method: 'POST',
            credentials: 'same-origin',
            headers: {
                'X-Requested-With': 'XMLHttpRequest',
                'X-CSRFToken': csrfToken()
            },
            body: fd
        })
            .then(function (r) { return r.json(); })
            .then(function (data) {
                clearInterval(progTimer);
                dropzone.classList.remove('is-loading');
                if (!data || !data.success) {
                    var errMsg = (data && data.message) || 'ไม่สามารถสกัดข้อมูลเรซูเม่ได้';
                    useManualResume(file, errMsg + ' ไฟล์ถูกแนบไว้แล้ว กรอกข้อมูลด้านล่างเอง');
                    showToast(errMsg, true);
                    return;
                }

                var f = data.fields || {};
                var confidence = data.confidence || {};
                var count = 0;
                var shownScores = [];
                function take(id, key, skipZero) {
                    if (skipZero && !f[key]) return;
                    if (fillField(id, f[key], confidence[key])) {
                        count++;
                        if (confidence[key]) shownScores.push(Number(confidence[key]));
                    }
                }
                take('f_full_name', 'full_name');
                take('f_email', 'email');
                take('f_phone', 'phone');
                take('f_location', 'location');
                take('f_education', 'education');
                take('f_degree', 'degree');
                take('f_major', 'major');
                take('f_university', 'university');
                take('f_graduation_year', 'graduation_year');
                take('f_certificate', 'certificate');
                take('f_gpa', 'gpa');
                take('f_current_title', 'current_title');
                take('f_current_company', 'current_company');
                take('f_employment_period', 'employment_period');
                take('f_previous_title', 'previous_title');
                take('f_previous_company', 'previous_company');
                take('f_previous_period', 'previous_period');
                take('f_experience_years', 'experience_years', true);
                take('f_current_salary', 'current_salary', true);
                take('f_expected_salary', 'expected_salary', true);
                take('f_available_days', 'available_days', true);
                take('f_skills', 'skills');
                take('f_achievements', 'achievements');
                take('f_summary', 'summary');
                take('f_jd_match', 'jd_match', true);
                if (f.recommended_req_id && reqSel && dropzone.getAttribute('data-lock-req') !== '1') {
                    reqSel.value = String(f.recommended_req_id);
                    reqSel.classList.add('is-ai-filled');
                    reqSel.dataset.aiValue = reqSel.value;
                    showConfidence(reqSel, confidence.recommended_req_id);
                    if (confidence.recommended_req_id) shownScores.push(Number(confidence.recommended_req_id));
                }
                var avgShown = shownScores.length
                    ? Math.round(shownScores.reduce(function (sum, n) { return sum + n; }, 0) / shownScores.length)
                    : (data.confidence_avg || 0);

                var pathInp = document.getElementById('rcUploadedResumePath');
                var nameInp = document.getElementById('rcUploadedResumeName');
                var badge = document.getElementById('rcAttachedResumeBadge');
                var badgeTxt = document.getElementById('rcAttachedResumeText');
                var hiddenCount = data.sensitive_hidden || (f.sensitive_hidden || 0);
                var hiddenInp = document.getElementById('f_sensitive_hidden');
                if (hiddenInp) hiddenInp.value = String(hiddenCount);
                if (pathInp) pathInp.value = data.resume_path || '';
                if (nameInp) nameInp.value = data.resume_name || file.name;
                if (badge && badgeTxt) {
                    showResumePreview(file, data.resume_url || '', data.resume_name || file.name, data.resume_path || '');
                }

                var providerInfo = data.provider + (data.model ? ' · ' + data.model : '');
                setAiProgress(
                    100,
                    '<span style="color:var(--rc-green-2)"><i class="fas fa-circle-check"></i> สกัดข้อมูลสำเร็จด้วย <b>' +
                        providerInfo + '</b> — กรอกแล้ว ' + count + ' ช่อง · ความมั่นใจเฉลี่ย <b>' + avgShown + '</b>'
                        + (f.jd_match ? ' · ตรง JD <b>' + f.jd_match + '%</b>' : '')
                        + (hiddenCount ? ' · ปกปิดข้อมูลอ่อนไหว ' + hiddenCount + ' จุด' : '') + '</span>',
                    4,
                    'done'
                );
                if (filledCountHint) {
                    filledCountHint.innerHTML = '<span class="rc-pill ok"><i class="fas fa-wand-magic-sparkles"></i> AI กรอกให้แล้ว ' + count + ' ช่อง · มั่นใจเฉลี่ย ' + avgShown + '</span>';
                }
                showToast('AI สกัดข้อมูลเรซูเม่และกรอกลงฟอร์มแล้ว (' + count + ' ช่อง)', false);
            })
            .catch(function () {
                useManualResume(file, 'เชื่อมต่อ AI ไม่ได้ในตอนนี้ ไฟล์ถูกแนบไว้แล้ว กรอกข้อมูลด้านล่างเอง');
                showToast('เชื่อมต่อ AI ไม่ได้ แนบไฟล์ไว้แล้ว กรอกเองได้เลย', true);
            });
    }

    if (dropzone && aiFileInput) {
        var aiChoice = dropzone.querySelector('[data-ai-upload]');
        if (aiChoice) {
            aiChoice.addEventListener('click', function () { attachOnlyNext = false; });
        }
        var manualChoice = dropzone.querySelector('[data-manual-upload]');
        if (manualChoice) {
            manualChoice.addEventListener('click', function () {
                attachOnlyNext = true;
                aiFileInput.click();
            });
        }
        aiFileInput.addEventListener('change', function () {
            if (aiFileInput.files && aiFileInput.files[0]) {
                takeResume(aiFileInput.files[0]);
            }
        });
        dropzone.addEventListener('dragover', function (e) {
            e.preventDefault();
            dropzone.classList.add('is-dragover');
        });
        dropzone.addEventListener('dragleave', function (e) {
            if (!dropzone.contains(e.relatedTarget)) {
                dropzone.classList.remove('is-dragover');
            }
        });
        dropzone.addEventListener('drop', function (e) {
            e.preventDefault();
            dropzone.classList.remove('is-dragover');
            if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0]) {
                var dropped = e.dataTransfer.files[0];
                if (aiFileInput && dropped) {
                    try {
                        var moved = new DataTransfer();
                        moved.items.add(dropped);
                        aiFileInput.files = moved.files;
                    } catch (err) { /* ใช้ไฟล์ที่ลากมาแสดงตัวอย่างได้ แม้ใส่กลับเข้าช่องไม่ได้ */ }
                }
                takeResume(dropped);
            }
        });
    }
    if (manualFileInput && dropzone) {
        manualFileInput.addEventListener('change', function () {
            if (manualFileInput.files && manualFileInput.files[0]) {
                useManualResume(manualFileInput.files[0], 'แนบไฟล์ไว้กับใบสมัครแล้ว กรอกข้อมูลในช่องด้านล่างเอง');
            }
        });
    }

    var jobPanel = document.getElementById('rcJobApply');
    var jobForm = document.getElementById('rcJobForm');
    if (jobPanel && jobForm) {
        var reqInput = document.getElementById('rcApplyReqId');
        var titleEl = document.getElementById('rcApplyTitle');
        var metaEl = document.getElementById('rcApplyMeta');
        var resumeName = document.getElementById('rcJobResumeName');
        var resumeInput = document.getElementById('rcJobResume');

        function closeJobForm() {
            jobPanel.hidden = true;
            document.querySelectorAll('.rc-job-card.is-picked').forEach(function (card) {
                card.classList.remove('is-picked');
            });
        }

        document.querySelectorAll('.rc-job-open').forEach(function (btn) {
            btn.addEventListener('click', function () {
                reqInput.value = btn.getAttribute('data-req-id') || '';
                var lockedReq = document.getElementById('f_requisition_id');
                if (lockedReq) lockedReq.value = reqInput.value;
                titleEl.textContent = btn.getAttribute('data-title') || '';
                metaEl.textContent = btn.getAttribute('data-meta') || '';
                document.querySelectorAll('.rc-job-card').forEach(function (card) {
                    card.classList.toggle('is-picked', card.getAttribute('data-req-id') === reqInput.value);
                });
                jobPanel.hidden = false;
                var nameField = jobForm.querySelector('[name="full_name"]');
                if (nameField) nameField.focus();
                jobPanel.scrollIntoView({ behavior: 'smooth', block: 'start' });
            });
        });

        ['rcApplyClose', 'rcApplyCancel'].forEach(function (id) {
            var el = document.getElementById(id);
            if (el) el.addEventListener('click', closeJobForm);
        });

        if (resumeInput && resumeName) {
            resumeInput.addEventListener('change', function () {
                var file = resumeInput.files && resumeInput.files[0];
                resumeName.textContent = file ? file.name : 'ยังไม่ได้เลือกไฟล์ · pdf, docx, jpg';
            });
        }

        jobForm.addEventListener('submit', function (e) {
            if (!reqInput.value) {
                e.preventDefault();
                showToast('เลือกตำแหน่งจากรายการก่อนส่งข้อมูล', true);
            }
        });
    }

    var viewer = document.getElementById('rcViewer');
    if (viewer) {
        var viewerBody = document.getElementById('rcViewerBody');
        var viewerTitle = document.getElementById('rcViewerTitle');
        var viewerOpen = document.getElementById('rcViewerOpen');

        function closeViewer() {
            viewer.hidden = true;
            if (viewerBody) viewerBody.innerHTML = '';
            document.body.classList.remove('rc-viewer-open');
        }

        function openViewer(url, name, extHint, pathHint) {
            var resolved = url || staticResumeUrl(pathHint);
            if (!resolved || !viewerBody) return;
            if (viewer.parentElement !== document.body) document.body.appendChild(viewer);
            var clean = resolved.split('?')[0].split('#')[0];
            var ext = (extHint || fileExt(name) || fileExt(clean) || '').toLowerCase();
            viewerTitle.textContent = name || 'เอกสารแนบ';
            viewerOpen.href = resolved;
            viewerBody.innerHTML = '';
            if (['png', 'jpg', 'jpeg', 'gif', 'webp'].indexOf(ext) >= 0) {
                var img = document.createElement('img');
                img.alt = name || 'เอกสารแนบ';
                img.addEventListener('error', function () {
                    var fallback = staticResumeUrl(pathHint);
                    if (fallback && img.src.indexOf(fallback) === -1) {
                        img.src = fallback;
                        viewerOpen.href = fallback;
                        return;
                    }
                    viewerBody.innerHTML = '';
                    var note = document.createElement('p');
                    note.className = 'rc-viewer-note';
                    note.textContent = 'เปิดรูปนี้ในหน้าไม่ได้ กดเปิดแท็บใหม่เพื่อดูไฟล์';
                    viewerBody.appendChild(note);
                });
                img.src = resolved;
                viewerBody.appendChild(img);
            } else if (ext === 'doc') {
                var note = document.createElement('p');
                note.className = 'rc-viewer-note';
                note.textContent = 'ไฟล์ .doc รุ่นเก่าเปิดในหน้านี้ไม่ได้ กดเปิดแท็บใหม่เพื่อดาวน์โหลดแล้วเปิดด้วย Word';
                viewerBody.appendChild(note);
            } else {
                var frame = document.createElement('iframe');
                frame.src = resolved;
                frame.title = name || 'เอกสารแนบ';
                viewerBody.appendChild(frame);
            }
            viewer.hidden = false;
            document.body.classList.add('rc-viewer-open');
        }

        document.addEventListener('click', function (e) {
            var trigger = e.target.closest('[data-rc-view-doc]');
            if (trigger) {
                e.preventDefault();
                e.stopPropagation();
                openViewer(
                    trigger.getAttribute('data-url') || trigger.getAttribute('href'),
                    trigger.getAttribute('data-name') || '',
                    trigger.getAttribute('data-ext') || '',
                    trigger.getAttribute('data-path') || ''
                );
                return;
            }
            if (e.target.closest('[data-rc-viewer-close]')) closeViewer();
        });
        document.addEventListener('keydown', function (e) {
            if (e.key === 'Escape' && !viewer.hidden) closeViewer();
        });
    }

    var recruiterFilter = document.getElementById('rcRecruiterFilter');
    var recruiterList = document.getElementById('rcRecruiterList');
    if (recruiterFilter && recruiterList) {
        var recruiterRows = recruiterList.querySelectorAll('.rc-recruiter');
        var recruiterCount = document.getElementById('rcRecruiterCount');
        var recruiterEmpty = document.getElementById('rcRecruiterEmpty');
        function applyRecruiterFilter() {
            var q = recruiterFilter.value.trim().toLowerCase();
            var shown = 0;
            recruiterRows.forEach(function (row) {
                var tier = row.getAttribute('data-tier') || '';
                var hit = (row.getAttribute('data-q') || '').indexOf(q) >= 0;
                var visible = q ? hit : (tier !== 'staff');
                row.hidden = !visible;
                if (visible) shown++;
            });
            if (recruiterCount) recruiterCount.textContent = String(shown);
            if (recruiterEmpty) recruiterEmpty.hidden = shown !== 0;
        }
        recruiterFilter.addEventListener('input', applyRecruiterFilter);
        applyRecruiterFilter();
    }

    var pool = document.querySelector('.rc-pool');
    if (pool) {
        var poolSearch = pool.querySelector('.rc-pool-search input');
        var poolRows = Array.prototype.slice.call(pool.querySelectorAll('.rc-pool-row'));
        var poolPanes = pool.querySelectorAll('.rc-pool-pane');
        var poolShown = pool.querySelector('.rc-pool-shown');
        var poolEmpty = pool.querySelector('.rc-pool-empty');

        function selectPool(id) {
            poolRows.forEach(function (row) {
                var on = row.getAttribute('data-pool') === String(id);
                row.classList.toggle('is-on', on);
                row.setAttribute('aria-selected', on ? 'true' : 'false');
            });
            poolPanes.forEach(function (pane) {
                pane.classList.toggle('is-on', pane.getAttribute('data-pool') === String(id));
            });
        }

        function filterPool() {
            var q = (poolSearch && poolSearch.value || '').trim().toLowerCase();
            var visible = [];
            poolRows.forEach(function (row) {
                var hit = !q || (row.getAttribute('data-find') || '').indexOf(q) >= 0;
                row.hidden = !hit;
                if (hit) visible.push(row);
            });
            if (poolShown) poolShown.textContent = visible.length + ' จาก ' + poolRows.length + ' คน';
            if (poolEmpty) poolEmpty.hidden = visible.length !== 0;
            if (!visible.length) {
                poolPanes.forEach(function (pane) { pane.classList.remove('is-on'); });
                return;
            }
            var current = pool.querySelector('.rc-pool-row.is-on:not([hidden])');
            selectPool((current || visible[0]).getAttribute('data-pool'));
        }

        poolRows.forEach(function (row) {
            row.addEventListener('click', function () {
                selectPool(row.getAttribute('data-pool'));
            });
        });
        if (poolSearch) poolSearch.addEventListener('input', filterPool);
    }

    document.querySelectorAll('[data-rc-combo]').forEach(function (box) {
        var hidden = box.querySelector('input[type="hidden"]');
        var input = box.querySelector('.rc-combo-input');
        var list = box.querySelector('.rc-combo-list');
        var toggle = box.querySelector('.rc-combo-toggle');
        var options = Array.prototype.slice.call(list.querySelectorAll('[role="option"]'));
        var active = -1;
        if (!hidden || !input || !list) return;

        function labelOf(value) {
            var valStr = String(value || '');
            var found = options.filter(function (opt) {
                return opt.getAttribute('data-value') === valStr;
            })[0];
            if (!found) return '';
            if (found.hasAttribute('data-display-label')) {
                return found.getAttribute('data-display-label');
            }
            return !valStr ? '' : found.textContent.trim();
        }

        function paint(showAll) {
            var q = showAll ? '' : input.value.trim().toLowerCase();
            var shown = 0;
            options.forEach(function (opt) {
                var blob = ((opt.getAttribute('data-find') || '') + ' ' + opt.textContent).toLowerCase();
                var hit = !q || blob.indexOf(q) >= 0;
                if (!hit && /^\d+$/.test(q)) {
                    var needle = q.replace(/^0+/, '');
                    hit = blob.split(/\s+/).some(function (part) {
                        return /^\d+$/.test(part) && part.replace(/^0+/, '') === needle;
                    });
                }
                opt.hidden = !hit;
                opt.classList.remove('is-on');
                if (hit) shown++;
            });
            var empty = list.querySelector('.rc-combo-empty');
            if (!empty) {
                empty = document.createElement('li');
                empty.className = 'rc-combo-empty';
                empty.textContent = 'ไม่พบรายการ';
                list.appendChild(empty);
            }
            empty.hidden = shown !== 0;
            list.hidden = false;
            input.setAttribute('aria-expanded', 'true');
            active = -1;
        }

        function closeList() {
            list.hidden = true;
            input.setAttribute('aria-expanded', 'false');
            input.value = labelOf(hidden.value);
        }

        function choose(opt) {
            var val = opt.getAttribute('data-value') || '';
            hidden.value = val;
            if (opt.hasAttribute('data-display-label')) {
                input.value = opt.getAttribute('data-display-label');
            } else {
                input.value = !val ? '' : opt.textContent.trim();
            }
            list.hidden = true;
            input.setAttribute('aria-expanded', 'false');
            hidden.dispatchEvent(new Event('change', { bubbles: true }));
            input.dispatchEvent(new Event('input', { bubbles: true }));
        }

        function move(step) {
            var visible = options.filter(function (opt) { return !opt.hidden; });
            if (!visible.length) return;
            active = (active + step + visible.length) % visible.length;
            visible.forEach(function (opt, i) { opt.classList.toggle('is-on', i === active); });
            visible[active].scrollIntoView({ block: 'nearest' });
        }

        input.addEventListener('focus', function () { paint(false); });
        input.addEventListener('input', function () { paint(false); });
        input.addEventListener('keydown', function (e) {
            if (e.key === 'ArrowDown') {
                e.preventDefault();
                if (list.hidden) paint(false);
                move(1);
            } else if (e.key === 'ArrowUp') {
                e.preventDefault();
                move(-1);
            } else if (e.key === 'Enter' && !list.hidden) {
                var current = list.querySelector('[role="option"].is-on') || options.filter(function (opt) { return !opt.hidden; })[0];
                if (current) {
                    e.preventDefault();
                    choose(current);
                }
            } else if (e.key === 'Escape') {
                closeList();
            }
        });
        if (toggle) {
            toggle.addEventListener('mousedown', function (e) {
                e.preventDefault();
                if (list.hidden) {
                    input.focus();
                    paint(true);
                } else {
                    closeList();
                }
            });
        }
        list.addEventListener('mousedown', function (e) {
            var opt = e.target.closest('[role="option"]');
            if (!opt) return;
            e.preventDefault();
            choose(opt);
        });
        input.addEventListener('blur', function () {
            setTimeout(function () {
                if (document.activeElement !== input) closeList();
            }, 80);
        });
    });

    document.addEventListener('click', function (ev) {
        var btn = ev.target.closest('[data-rc-copy]');
        if (!btn) return;
        var text = btn.getAttribute('data-rc-copy') || '';
        var done = function () { showToast('คัดลอกลิงก์แล้ว'); };
        var fallback = function () {
            var area = document.createElement('textarea');
            area.value = text;
            area.setAttribute('readonly', '');
            area.style.position = 'fixed';
            area.style.left = '-9999px';
            document.body.appendChild(area);
            area.select();
            try { document.execCommand('copy'); done(); }
            catch (err) { showToast('คัดลอกไม่สำเร็จ', true); }
            area.remove();
        };
        if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(text).then(done, fallback);
        } else {
            fallback();
        }
    });
})();
