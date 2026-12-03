/**

 * Kaizen submission 5-step wizard (Lean365 flow)

 */

(function (global) {

    'use strict';



    var WASTE_LABELS = {

        waiting: 'Waiting (รอคอย)',

        motion: 'Motion (การเคลื่อนไหว)',

        defect: 'Defect (ของเสีย)',

        overprocessing: 'Overprocessing (ทำเกินจำเป็น)',

        inventory: 'Inventory (สินค้าคงคลัง)',

        transportation: 'Transportation (การขนส่ง)',

        overproduction: 'Overproduction (ผลิตเกิน)',

        unused_talent: 'Unused Talent (ศักยภาพไม่ได้ใช้)',

        other: 'Other (อื่นๆ)'

    };

    var MAX_TEXT_LEN = 10000;
    var LAYOUT_STORAGE_KEY = 'kzSubmitLayoutMode';

    function validateBenefitTopic(strict) {
        if (global.KaizenBenefit && typeof global.KaizenBenefit.validate === 'function') {
            return global.KaizenBenefit.validate(strict);
        }
        if (!strict) return true;
        var checked = document.querySelectorAll('input[name="benefit_topics"]:checked');
        if (!checked.length) {
            warn('กรุณาเลือกหัวข้อเกณฑ์', 'เลือกหัวข้อผลประโยชน์ Kaizen');
            return false;
        }
        return true;
    }



    var previewUrls = {};



    function qs(id) { return document.getElementById(id); }



    function escHtml(val) {

        return String(val == null ? '' : val)

            .replace(/&/g, '&amp;')

            .replace(/</g, '&lt;')

            .replace(/>/g, '&gt;')

            .replace(/"/g, '&quot;');

    }



    function fmtDate(val) {

        if (!val) return '—';

        var p = String(val).split('-');

        if (p.length === 3) return p[2] + '/' + p[1] + '/' + p[0];

        return val;

    }



    function fileCount(input) {
        if (global.KzFileUpload && input && input.id) {
            return global.KzFileUpload.getCount(input.id);
        }
        return input && input.files ? input.files.length : 0;
    }



    function warn(title, text, icon) {

        if (global.KzDialog) {

            global.KzDialog.fire({
                icon: icon || 'warning',
                title: title,
                text: text || '',
                confirmButtonText: 'ตกลง',
                confirmButtonColor: icon === 'error' ? '#dc2626' : '#1b5e3b'
            });

        }

    }



    function revokePreviewUrls(containerId) {

        if (previewUrls[containerId]) {

            previewUrls[containerId].forEach(function (url) {

                try { URL.revokeObjectURL(url); } catch (e) { /* ignore */ }

            });

            previewUrls[containerId] = [];

        }

    }



    function initKaizenWizard() {

        var form = qs('kaizenForm');

        if (!form) return;



        form.setAttribute('novalidate', 'novalidate');



        var steps = [1, 2, 3, 4, 5];

        var currentStep = 1;

        var btnPrev = qs('btnKaizenPrev');

        var btnNext = qs('btnKaizenNext');

        var btnSaveDraft = qs('btnKaizenSaveDraft');

        var submitBtn = qs('btnKaizenSubmit');

        var draftIdInput = qs('kaizenDraftId');

        var savingDraft = false;

        var submitting = false;
        var nativeSubmit = false;

        var formDirty = false;

        var lastSavedAt = null;

        var saveStatusEl = qs('kaizenSaveStatus');

        var isEditMode = form.getAttribute('data-is-edit') === '1';

        var submitBtnDefaultHtml = submitBtn
            ? submitBtn.innerHTML
            : '<i class="fas fa-paper-plane"></i> ' + (form.getAttribute('data-submit-label') || 'ส่งงาน');

        var wizardStepInput = qs('kaizenWizardStep');

        var layoutMode = 'wizard';
        var pageForm = document.querySelector('.kz-page-form');
        var SCROLL_OFFSET = 96;



        function syncWizardStepInput(n) {
            if (wizardStepInput) wizardStepInput.value = String(n);
        }

        function resetSubmitBtn() {
            if (!submitBtn) return;
            submitBtn.disabled = false;
            submitBtn.innerHTML = submitBtnDefaultHtml;
        }

        function clearFieldErrors() {
            form.querySelectorAll('.is-invalid').forEach(function (el) {
                el.classList.remove('is-invalid');
            });
        }

        function markFieldInvalid(el) {
            if (!el) return;
            el.classList.add('is-invalid');
            try {
                el.scrollIntoView({ behavior: 'smooth', block: 'center' });
                el.focus({ preventScroll: true });
            } catch (e) { /* ignore */ }
        }

        function textTooLong(el) {
            return el && (el.value || '').length > MAX_TEXT_LEN;
        }

        function detectVisibleScrollStep() {
            var bestStep = currentStep;
            var bestScore = -1;
            steps.forEach(function (s) {
                var p = panel(s);
                if (!p) return;
                var rect = p.getBoundingClientRect();
                var visible = Math.max(0, Math.min(rect.bottom, window.innerHeight) - Math.max(rect.top, SCROLL_OFFSET));
                if (visible > bestScore) {
                    bestScore = visible;
                    bestStep = s;
                }
            });
            return bestStep;
        }

        function existingUploadCount(field) {
            var zone = document.querySelector('.kz-upload-zone[data-field="' + field + '"]');
            if (!zone) return 0;
            var existing = parseInt(zone.getAttribute('data-existing') || '0', 10) || 0;
            var deleted = 0;
            if (field === 'before_photos' || field === 'after_photos') {
                var grid = zone.closest('.col-12');
                if (grid && grid.previousElementSibling) {
                    grid.previousElementSibling.querySelectorAll('input[name="delete_photo_ids"]:checked').forEach(function () {
                        deleted += 1;
                    });
                }
            } else if (field === 'standard_docs') {
                form.querySelectorAll('.kz-doc-existing input[name="delete_attachment_ids"]:checked').forEach(function () {
                    deleted += 1;
                });
            }
            return Math.max(0, existing - deleted);
        }

        function reviewFileLabel(field, tone) {
            var newCount = fileCount(qs(field));
            var existing = existingUploadCount(field);
            var total = newCount + existing;
            if (!total) return '—';
            var unit = tone === 'doc' ? 'ไฟล์' : 'รูป';
            if (existing && newCount) return total + ' ' + unit + ' (เดิม ' + existing + ' + ใหม่ ' + newCount + ')';
            if (existing) return existing + ' ' + unit + ' (มีอยู่แล้ว)';
            return newCount + ' ' + unit;
        }

        function markDirty() {

            if (isEditMode) return;

            formDirty = true;

            updateSaveStatus('unsaved');

        }



        function updateSaveStatus(state, msg) {

            if (!saveStatusEl) return;

            saveStatusEl.className = 'kz-save-status kz-save-status--' + (state || 'idle');

            if (state === 'saved' && lastSavedAt) {

                saveStatusEl.innerHTML = '<i class="fas fa-check-circle"></i> บันทึกแล้ว ' + lastSavedAt;

            } else if (state === 'saving') {

                saveStatusEl.innerHTML = '<i class="fas fa-spinner fa-spin"></i> กำลังบันทึก...';

            } else if (state === 'unsaved') {

                saveStatusEl.innerHTML = '<i class="far fa-circle"></i> มีการเปลี่ยนแปลง — กด「บันทึกร่าง」เพื่อบันทึก';

            } else if (msg) {

                saveStatusEl.innerHTML = msg;

            } else {

                saveStatusEl.innerHTML = '<i class="far fa-save"></i> กด「บันทึกร่าง」เมื่อต้องการบันทึก (กรอกไม่ครบก็ได้)';

            }

        }



        function formatTimeNow() {

            var d = new Date();

            return ('0' + d.getHours()).slice(-2) + ':' + ('0' + d.getMinutes()).slice(-2);

        }



        function panel(id) { return qs('kaizenStep' + id); }



        function updateStepDots(n) {

            document.querySelectorAll('.kz-step-dot').forEach(function (dot) {

                var sn = parseInt(dot.getAttribute('data-step'), 10);

                dot.classList.toggle('active', sn === n);

                dot.classList.toggle('done', sn < n);

            });

        }



        function updateWizardActions(n) {

            if (layoutMode === 'scroll') {

                if (btnPrev) btnPrev.classList.add('d-none');

                if (btnNext) btnNext.classList.add('d-none');

                if (submitBtn) submitBtn.classList.remove('d-none');

                return;

            }

            if (btnPrev) btnPrev.classList.toggle('d-none', n <= 1);

            if (btnNext) btnNext.classList.toggle('d-none', n >= 5);

            if (submitBtn) submitBtn.classList.toggle('d-none', n !== 5);

        }



        function scrollToStepSection(n) {

            currentStep = n;
            syncWizardStepInput(n);

            var p = panel(n);

            if (p) {

                var top = p.getBoundingClientRect().top + window.pageYOffset - SCROLL_OFFSET;

                window.scrollTo({ top: Math.max(0, top), behavior: 'smooth' });

            }

            updateStepDots(n);

        }



        function applyLayoutMode(mode, options) {

            options = options || {};

            layoutMode = mode === 'scroll' ? 'scroll' : 'wizard';

            if (pageForm) {

                pageForm.classList.toggle('kz-layout-scroll', layoutMode === 'scroll');

                pageForm.classList.toggle('kz-layout-wizard', layoutMode === 'wizard');

            }

            form.classList.toggle('kz-layout-scroll', layoutMode === 'scroll');

            form.classList.toggle('kz-layout-wizard', layoutMode === 'wizard');

            document.querySelectorAll('.kz-layout-btn').forEach(function (btn) {

                btn.classList.toggle('active', btn.getAttribute('data-layout') === layoutMode);

            });

            if (layoutMode === 'scroll') {

                steps.forEach(function (s) {

                    var p = panel(s);

                    if (p) p.classList.remove('d-none');

                });

                updateWizardActions(currentStep);

                populateReview();

                if (!options.skipScroll) window.scrollTo({ top: 0, behavior: 'smooth' });

                return;

            }

            setStep(options.restoreStep || currentStep);

        }



        function setStep(n) {

            currentStep = n;
            syncWizardStepInput(n);

            if (layoutMode === 'scroll') {

                scrollToStepSection(n);

                return;

            }

            steps.forEach(function (s) {

                var p = panel(s);

                if (p) p.classList.toggle('d-none', s !== n);

            });

            updateStepDots(n);

            updateWizardActions(n);

            if (n === 5) populateReview();

            window.scrollTo({ top: 0, behavior: 'smooth' });

        }



        function validateStep(n, strict) {

            if (strict === undefined) strict = true;
            if (strict) clearFieldErrors();

            if (n === 1) {

                var title = qs('title');

                var dept = qs('submitter_department');

                var pos = qs('submitter_position');

                var loc = qs('location');

                if (!title || !title.value.trim()) {

                    markFieldInvalid(title);

                    warn('กรุณาระบุหัวข้อ', 'ระบุ Topic / Idea Title');

                    return false;

                }

                if (!dept || !dept.value.trim()) {

                    markFieldInvalid(dept);

                    warn('กรุณาเลือกแผนก', 'เลือก Department / Unit');

                    return false;

                }

                if (!pos || !pos.value.trim()) {

                    markFieldInvalid(pos);

                    warn('กรุณาระบุตำแหน่ง', 'ระบุ Position');

                    return false;

                }

                if (!loc || !loc.value.trim()) {

                    markFieldInvalid(loc);

                    warn('กรุณาระบุสถานที่', 'ระบุ Location / Work Area');

                    return false;

                }

                return true;

            }

            if (n === 2) {

                if (!strict) return true;

                var problem = qs('problem_statement');

                var root = qs('root_cause');

                var wastes = form.querySelectorAll('input[name="waste_types"]:checked');

                if (!problem || !problem.value.trim()) {

                    markFieldInvalid(problem);

                    warn('กรุณาระบุปัญหา', 'อธิบาย Current Problem');

                    return false;

                }

                if (textTooLong(problem)) {

                    markFieldInvalid(problem);

                    warn('ข้อความยาวเกินกำหนด', 'ปัญหาที่พบต้องไม่เกิน ' + MAX_TEXT_LEN.toLocaleString('th-TH') + ' ตัวอักษร');

                    return false;

                }

                if (!root || !root.value.trim()) {

                    markFieldInvalid(root);

                    warn('กรุณาระบุสาเหตุ', 'อธิบาย Root Cause');

                    return false;

                }

                if (textTooLong(root)) {

                    markFieldInvalid(root);

                    warn('ข้อความยาวเกินกำหนด', 'สาเหตุต้องไม่เกิน ' + MAX_TEXT_LEN.toLocaleString('th-TH') + ' ตัวอักษร');

                    return false;

                }

                if (!wastes.length) {

                    warn('กรุณาเลือกประเภท Waste', 'เลือก Type of Waste อย่างน้อย 1 ประเภท (เลือกได้หลายประเภท)');

                    return false;

                }

                return true;

            }

            if (n === 3) {

                if (!strict) return true;

                var solution = qs('improvement_desc');

                if (!solution || !solution.value.trim()) {

                    markFieldInvalid(solution);

                    warn('กรุณาระบุแนวทางแก้ไข', 'อธิบาย Proposed Solution');

                    return false;

                }

                if (textTooLong(solution)) {

                    markFieldInvalid(solution);

                    warn('ข้อความยาวเกินกำหนด', 'แนวทางแก้ไขต้องไม่เกิน ' + MAX_TEXT_LEN.toLocaleString('th-TH') + ' ตัวอักษร');

                    return false;

                }

                return true;

            }

            if (n === 4) {

                if (!strict) return true;

                var benefit = qs('expected_result');

                if (!benefit || !benefit.value.trim()) {

                    markFieldInvalid(benefit);

                    warn('กรุณาระบุผลประโยชน์', 'อธิบาย Expected Benefit');

                    return false;

                }

                if (textTooLong(benefit)) {

                    markFieldInvalid(benefit);

                    warn('ข้อความยาวเกินกำหนด', 'ผลประโยชน์ต้องไม่เกิน ' + MAX_TEXT_LEN.toLocaleString('th-TH') + ' ตัวอักษร');

                    return false;

                }

                if (!validateBenefitTopic(strict)) {
                    markFieldInvalid(document.getElementById('kzBenefitPicker'));
                    return false;
                }

                return true;

            }

            return true;

        }



        function validateStepForNext(n) {

            return validateStep(n, false);

        }



        function validateAllSteps() {

            for (var s = 1; s <= 4; s++) {

                if (!validateStep(s, true)) {

                    if (layoutMode === 'scroll') {

                        scrollToStepSection(s);

                    } else {

                        setStep(s);

                    }

                    return false;

                }

            }

            return true;

        }



        function reviewField(label, value, full) {
            var cls = full ? ' kz-review-field--full' : '';
            var text = value == null ? '' : String(value).trim();
            var valHtml = text
                ? '<span class="kz-review-val">' + escHtml(text) + '</span>'
                : '<span class="kz-review-val kz-review-empty">—</span>';
            return '<div class="kz-review-field' + cls + '">' +
                '<span class="kz-review-label">' + escHtml(label) + '</span>' +
                valHtml +
                '</div>';
        }

        function reviewSection(title, icon, bodyHtml) {
            return '<section class="kz-review-block">' +
                '<h3 class="kz-review-block-title"><i class="' + icon + '" aria-hidden="true"></i> ' + escHtml(title) + '</h3>' +
                '<div class="kz-review-block-body">' + bodyHtml + '</div>' +
                '</section>';
        }

        function reviewBenefitTopicHtml() {
            if (global.KaizenBenefit && typeof global.KaizenBenefit.reviewHtml === 'function') {
                return global.KaizenBenefit.reviewHtml(reviewSection, reviewField);
            }
            return reviewSection('หัวข้อเกณฑ์ผลประโยชน์ Kaizen', 'fas fa-star-half-alt',
                reviewField('หัวข้อที่เลือก', '', true));
        }

        function reviewFileStat(label, count, tone) {
            var has = count > 0;
            var unit = tone === 'doc' ? 'ไฟล์' : 'รูป';
            return '<div class="kz-review-file-stat kz-review-file-stat--' + tone + (has ? ' has-files' : '') + '">' +
                '<span class="kz-review-file-label">' + escHtml(label) + '</span>' +
                '<strong class="kz-review-file-count">' + (has ? count + ' ' + unit : '—') + '</strong>' +
                '</div>';
        }

        function populateReview() {

            var box = qs('kaizenReviewSummary');

            if (!box) return;



            var title = (qs('title') || {}).value || '';

            var deptEl = qs('submitter_department');
            var dept = '';
            if (deptEl) {
                // Prefer visible label (EN — Thai) over raw English value.
                if (deptEl.selectedIndex > 0 && deptEl.options[deptEl.selectedIndex]) {
                    dept = deptEl.options[deptEl.selectedIndex].text || deptEl.value || '';
                } else {
                    dept = deptEl.value || '';
                }
            }

            var pos = (qs('submitter_position') || {}).value || '';

            var loc = (qs('location') || {}).value || '';

            var pdate = (qs('problem_date') || {}).value || '';

            var problem = (qs('problem_statement') || {}).value || '';

            var root = (qs('root_cause') || {}).value || '';

            var wasteChecked = form.querySelectorAll('input[name="waste_types"]:checked');

            var waste = wasteChecked.length
                ? Array.from(wasteChecked).map(function (el) {
                    return WASTE_LABELS[el.value] || el.value;
                }).join(', ')
                : '';

            var solution = (qs('improvement_desc') || {}).value || '';

            var benefit = (qs('expected_result') || {}).value || '';

            var cat = qs('category_id');

            var catLabel = cat && cat.selectedIndex > 0 ? cat.options[cat.selectedIndex].text : '';

            var supNames = [];
            document.querySelectorAll('#submitSupervisorChips .kz-up-chip').forEach(function (chip) {
                var nameSpan = Array.from(chip.children).find(function (el) {
                    return el.tagName === 'SPAN' && !el.classList.contains('kz-up-avatar');
                });
                if (nameSpan && nameSpan.textContent.trim()) {
                    supNames.push(nameSpan.textContent.trim());
                }
            });
            if (!supNames.length) {
                document.querySelectorAll('#kzSupAutoList .kz-sup-card.is-on').forEach(function (card) {
                    var nameEl = card.querySelector('.kz-sup-card-body strong');
                    if (nameEl && nameEl.textContent.trim()) {
                        supNames.push(nameEl.textContent.trim());
                    }
                });
            }
            // Custom single-select: name on the trigger value text.
            if (!supNames.length) {
                var trigName = document.querySelector('#submitSupervisorTrigger .kz-up-selected-text strong');
                if (trigName && trigName.textContent.trim()) {
                    supNames.push(trigName.textContent.trim());
                }
            }
            var wfBox = qs('kaizenReviewWorkflow');
            if (wfBox && global.KaizenWorkflow && global.KaizenWorkflow.renderWorkflowPreview) {
                wfBox.innerHTML = global.KaizenWorkflow.renderWorkflowPreview({
                    supervisorNames: supNames
                });
            }

            box.innerHTML =
                reviewSection('ข้อมูลทั่วไป', 'fas fa-id-card',
                    '<div class="kz-review-grid kz-review-grid--balanced">' +
                    reviewField('หัวข้อ / Topic', title, true) +
                    reviewField('แผนก / Department', dept) +
                    reviewField('ตำแหน่ง / Position', pos) +
                    reviewField('สถานที่ / Location', loc) +
                    reviewField('วันที่พบปัญหา', fmtDate(pdate)) +
                    reviewField('หมวดหมู่', catLabel) +
                    '</div>') +
                reviewSection('ปัญหา & Waste', 'fas fa-exclamation-triangle',
                    '<div class="kz-review-stack">' +
                    reviewField('ปัญหาที่พบ', problem, true) +
                    reviewField('สาเหตุ (Root Cause)', root, true) +
                    reviewField('ประเภท Waste', waste, true) +
                    '</div>') +
                reviewSection('แนวทางแก้ไข & ผลประโยชน์', 'fas fa-lightbulb',
                    '<div class="kz-review-stack">' +
                    reviewField('แนวทางแก้ไข (Solution)', solution, true) +
                    reviewField('ผลประโยชน์ที่คาดหวัง (Benefit)', benefit, true) +
                    '</div>') +
                reviewBenefitTopicHtml() +
                reviewSection('ไฟล์แนบ', 'fas fa-paperclip',
                    '<div class="kz-review-files">' +
                    reviewField('รูป Before', reviewFileLabel('before_photos', 'before'), true) +
                    reviewField('รูป After', reviewFileLabel('after_photos', 'after'), true) +
                    reviewField('เอกสารแนบ', reviewFileLabel('standard_docs', 'doc'), true) +
                    '</div>');

        }



        function maybeRefreshReview() {

            if (layoutMode === 'scroll') populateReview();

        }



        form.addEventListener('input', maybeRefreshReview);

        form.addEventListener('change', maybeRefreshReview);

        // Supervisor picker updates a hidden field without firing form events —
        // expose a refresh hook so the step-5 workflow preview stays in sync.
        global.__kzRefreshReview = populateReview;



        if (btnNext) {

            btnNext.addEventListener('click', function () {

                if (!validateStepForNext(currentStep)) return;

                if (currentStep < 5) setStep(currentStep + 1);

            });

        }

        if (btnPrev) {

            btnPrev.addEventListener('click', function () {

                if (currentStep > 1) setStep(currentStep - 1);

            });

        }



        function toastSuccess(title, text) {

            if (global.KzDialog) {

                global.KzDialog.success(title, text || '');

            }

        }



        function saveDraft(options) {

            options = options || {};

            if (savingDraft || isEditMode) return Promise.reject(new Error('busy'));

            var draftApi = form.getAttribute('data-draft-api');

            if (!draftApi) return Promise.reject(new Error('no api'));

            savingDraft = true;

            updateSaveStatus('saving');

            if (btnSaveDraft && !options.silent) {

                btnSaveDraft.disabled = true;

                btnSaveDraft.innerHTML = '<i class="fas fa-spinner fa-spin"></i> กำลังบันทึก...';

            }

            if (global.KaizenBenefit && global.KaizenBenefit.prepareSubmit) global.KaizenBenefit.prepareSubmit();

            if (global.KzFileUpload) global.KzFileUpload.syncAll();

            var fd = new FormData(form);

            var stepForDraft = layoutMode === 'scroll' ? detectVisibleScrollStep() : currentStep;

            fd.set('wizard_step', String(stepForDraft));

            return fetch(draftApi, { method: 'POST', body: fd, credentials: 'same-origin' })

                .then(function (r) {
                    if (!r.ok) {
                        return r.json().catch(function () { return {}; }).then(function (data) {
                            throw new Error((data && data.message) || ('บันทึกไม่สำเร็จ (' + r.status + ')'));
                        });
                    }
                    return r.json();
                })

                .then(function (data) {

                    if (!data.success) throw new Error(data.message || 'บันทึกไม่สำเร็จ');

                    if (draftIdInput && data.draft_id) draftIdInput.value = data.draft_id;

                    if (data.uploads && global.KzFileUpload && global.KzFileUpload.applySaved) {
                        global.KzFileUpload.applySaved(data.uploads);
                    }

                    formDirty = false;

                    lastSavedAt = formatTimeNow();

                    updateSaveStatus('saved');

                    var hint = qs('kaizenDraftHint');

                    if (hint && data.code) {

                        hint.innerHTML = '<i class="fas fa-check-circle"></i> บันทึก <strong>' +

                            escHtml(data.code) + '</strong> แล้ว — กลับมากรอกต่อได้จาก「งานของฉัน」';

                    }

                    if (!options.silent) {

                        toastSuccess('บันทึกร่างแล้ว', data.message || '');

                    }

                    return data;

                })

                .catch(function (err) {

                    updateSaveStatus('idle', '<i class="fas fa-exclamation-circle"></i> ' + escHtml(err.message || 'บันทึกไม่สำเร็จ'));

                    if (!options.silent) warn('บันทึกไม่สำเร็จ', err.message || '', 'error');

                    throw err;

                })

                .finally(function () {

                    savingDraft = false;

                    if (btnSaveDraft) {

                        btnSaveDraft.disabled = false;

                        btnSaveDraft.innerHTML = '<i class="fas fa-save"></i> บันทึกร่าง';

                    }

                });

        }



        if (btnSaveDraft) {

            btnSaveDraft.addEventListener('click', function () { saveDraft(); });

        }



        if (!isEditMode) {

            form.addEventListener('input', markDirty);

            form.addEventListener('change', markDirty);

            updateSaveStatus('idle');

            window.addEventListener('beforeunload', function (e) {

                if (formDirty) {

                    e.preventDefault();

                    e.returnValue = '';

                }

            });

        }



        form.addEventListener('submit', function (e) {

            if (nativeSubmit) return;

            if (layoutMode === 'wizard' && currentStep < 5) {

                e.preventDefault();

                if (validateStepForNext(currentStep) && currentStep < 5) {

                    setStep(currentStep + 1);

                }

                return;

            }

            populateReview();

            if (!validateAllSteps()) {

                e.preventDefault();

                return;

            }

            if (global.KaizenBenefit && global.KaizenBenefit.prepareSubmit) global.KaizenBenefit.prepareSubmit();

            if (global.KzFileUpload) global.KzFileUpload.syncAll();

            if (submitting) {

                e.preventDefault();

                return;

            }

            submitting = true;

            if (submitBtn) {

                submitBtn.disabled = true;

                submitBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> กำลังส่ง...';

            }

            if (isEditMode) return;

            e.preventDefault();

            saveDraft({ silent: true }).then(function () {

                nativeSubmit = true;

                form.submit();

            }).catch(function (err) {

                submitting = false;

                resetSubmitBtn();

                warn('ส่งงานไม่สำเร็จ', (err && err.message) || 'บันทึกร่างก่อนส่งไม่สำเร็จ', 'error');

            });

        });

        window.addEventListener('pageshow', function (e) {

            if (e.persisted) {

                submitting = false;

                nativeSubmit = false;

                resetSubmitBtn();

            }

        });



        form.addEventListener('keydown', function (e) {

            if (e.key !== 'Enter') return;

            if (layoutMode === 'scroll') return;

            var tag = (e.target.tagName || '').toLowerCase();

            if (tag === 'textarea') return;

            if (currentStep < 5) {

                e.preventDefault();

                if (validateStepForNext(currentStep) && currentStep < 5) {

                    setStep(currentStep + 1);

                }

            }

        });



        document.querySelectorAll('.kz-step-dot').forEach(function (dot) {

            dot.style.cursor = 'pointer';

            dot.setAttribute('title', 'ไปขั้นตอนนี้');

            dot.addEventListener('click', function () {

                var target = parseInt(dot.getAttribute('data-step'), 10);

                if (isNaN(target)) return;

                if (layoutMode === 'scroll') {

                    scrollToStepSection(target);

                    return;

                }

                if (target <= currentStep) {

                    setStep(target);

                    return;

                }

                if (target === currentStep + 1 && validateStepForNext(currentStep)) {

                    setStep(target);

                }

            });

        });



        document.querySelectorAll('.kz-waste-card input').forEach(function (inp) {

            inp.addEventListener('change', function () {

                document.querySelectorAll('.kz-waste-card').forEach(function (c) {

                    var box = c.querySelector('input');

                    c.classList.toggle('selected', !!(box && box.checked));

                });

            });

            if (inp.checked) {

                inp.closest('.kz-waste-card')?.classList.add('selected');

            }

        });



        document.querySelectorAll('.kz-layout-btn').forEach(function (btn) {

            btn.addEventListener('click', function () {

                var mode = btn.getAttribute('data-layout');

                if (!mode || mode === layoutMode) return;

                applyLayoutMode(mode);

                try { localStorage.setItem(LAYOUT_STORAGE_KEY, mode); } catch (e) { /* ignore */ }

            });

        });



        var startStep = parseInt(form.getAttribute('data-wizard-start') || '1', 10);

        currentStep = Math.min(5, Math.max(1, startStep));

        syncWizardStepInput(currentStep);

        var savedLayout = 'wizard';

        try { savedLayout = localStorage.getItem(LAYOUT_STORAGE_KEY) || 'wizard'; } catch (e) { /* ignore */ }

        applyLayoutMode(savedLayout === 'scroll' ? 'scroll' : 'wizard', { skipScroll: true, restoreStep: currentStep });

    }



    function isImageFile(file) {
        if (file.type && file.type.startsWith('image/')) return true;
        return /\.(png|jpe?g|webp|gif|bmp|heic|avif)$/i.test(file.name || '');
    }

    global.kzPreview = function (input, containerId) {
        if (global.KzFileUpload && input && input.id) {
            global.KzFileUpload.addFiles(input.id, input.files);
            input.value = '';
            return;
        }
        var container = document.getElementById(containerId);
        if (!container) return;
        revokePreviewUrls(containerId);
        previewUrls[containerId] = [];
        container.innerHTML = '';
        var skipped = 0;
        if (input.files && input.files.length) {
            Array.from(input.files).forEach(function (file) {
                if (!isImageFile(file)) {
                    skipped++;
                    return;
                }
                var reader = new FileReader();
                reader.onload = function (e) {
                    var img = document.createElement('img');
                    img.src = e.target.result;
                    img.alt = file.name || 'preview';
                    container.appendChild(img);
                    previewUrls[containerId].push(e.target.result);
                };
                reader.onerror = function () { skipped++; };
                reader.readAsDataURL(file);
            });
        }
        if (skipped > 0) {
            warn('ไฟล์บางรายการถูกข้าม', 'รองรับเฉพาะไฟล์รูปภาพ (PNG, JPG, WebP)');
        }
    };



    if (document.readyState === 'loading') {

        document.addEventListener('DOMContentLoaded', initKaizenWizard);

    } else {

        initKaizenWizard();

    }

})(window);


