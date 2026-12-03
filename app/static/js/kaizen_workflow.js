/**
 * Shared Digital Workflow UI for Kaizen approval.
 */
(function (global) {
    'use strict';

    var liveTimers = {};

    function escHtml(str) {
        return String(str == null ? '' : str)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    }

    function parseStartedTs(step) {
        if (step.started_at_iso) {
            var t = new Date(step.started_at_iso).getTime();
            if (!isNaN(t)) return t;
        }
        return null;
    }

    function formatDurationSec(seconds) {
        seconds = Math.max(0, Math.floor(seconds || 0));
        if (seconds === 0) return '0 วินาที';
        if (seconds < 60) return seconds + ' วินาที';
        var minutes = Math.floor(seconds / 60);
        if (minutes < 60) {
            var rem = seconds % 60;
            return rem ? (minutes + ' นาที ' + rem + ' วิ') : (minutes + ' นาที');
        }
        var hours = Math.floor(minutes / 60);
        var remM = minutes % 60;
        if (hours < 24) {
            return remM ? (hours + ' ชม. ' + remM + ' น.') : (hours + ' ชม.');
        }
        var days = Math.floor(hours / 24);
        var remH = hours % 24;
        return remH ? (days + ' วัน ' + remH + ' ชม.') : (days + ' วัน');
    }

    function stepIcon(stepType, action, isOpen) {
        if (isOpen) return 'fas fa-hourglass-half fa-spin-pulse';
        var map = {
            submit: 'fas fa-paper-plane',
            assign: 'fas fa-user-tag',
            supervisor: action === 'rejected' ? 'fas fa-times' : 'fas fa-user-tie',
            admin: 'fas fa-user-shield'
        };
        if (action === 'withdrawn') return 'fas fa-ban';
        return map[stepType] || 'fas fa-circle';
    }

    function stepTone(step, isOpen) {
        if (isOpen) return 'current';
        if (step.action === 'rejected' || step.action === 'cancelled' || step.action === 'withdrawn') return 'danger';
        if (step.action === 'returned') return 'warn';
        return 'done';
    }

    function renderDurationBadge(step) {
        var isOpen = step.is_open;
        if (isOpen) {
            var ts = parseStartedTs(step);
            if (ts) {
                var sec = Math.floor((Date.now() - ts) / 1000);
                return '<span class="kz-wf-dur is-live" data-started-ts="' + ts + '">' +
                    '<i class="far fa-stopwatch"></i> ' + escHtml(formatDurationSec(sec)) +
                    ' <em class="kz-wf-live-label">กำลังนับ...</em></span>';
            }
            return '<span class="kz-wf-dur is-live"><i class="fas fa-circle"></i> กำลังดำเนินการ</span>';
        }
        if (step.duration && step.duration !== '—') {
            return '<span class="kz-wf-dur"><i class="far fa-stopwatch"></i> ' + escHtml(step.duration) + '</span>';
        }
        return '';
    }

    function findOpenStep(workflow) {
        if (!workflow || !workflow.steps) return null;
        for (var i = workflow.steps.length - 1; i >= 0; i--) {
            if (workflow.steps[i].is_open) return workflow.steps[i];
        }
        return null;
    }

    function renderLiveBanner(workflow) {
        var open = findOpenStep(workflow);
        if (!open) return '';
        var ts = parseStartedTs(open);
        if (!ts) return '';
        var sec = Math.floor((Date.now() - ts) / 1000);
        return '<div class="kz-wf-live-banner" data-started-ts="' + ts + '">' +
            '<span class="kz-wf-live-pulse"></span>' +
            '<div class="kz-wf-live-banner-text">' +
                '<strong>' + escHtml(open.step_label) + '</strong>' +
                '<span>รอมาแล้ว <em class="kz-wf-live-elapsed">' + escHtml(formatDurationSec(sec)) + '</em></span>' +
            '</div>' +
        '</div>';
    }

    function renderWorkflowTimeline(workflow) {
        if (!workflow || !workflow.steps || !workflow.steps.length) {
            return '<div class="kz-wf-empty"><i class="fas fa-route"></i> ยังไม่มีประวัติ workflow</div>';
        }

        var html = renderLiveBanner(workflow);
        html += '<div class="kz-wf-track">';
        workflow.steps.forEach(function (step, idx) {
            var isOpen = step.is_open;
            var tone = stepTone(step, isOpen);
            var dur = renderDurationBadge(step);

            html += '<article class="kz-wf-node kz-wf-node--' + tone + '">' +
                '<div class="kz-wf-node-rail">' +
                    (idx ? '<span class="kz-wf-line"></span>' : '') +
                    '<span class="kz-wf-dot"><i class="' + stepIcon(step.step_type, step.action, isOpen) + '"></i></span>' +
                '</div>' +
                '<div class="kz-wf-node-body">' +
                    '<div class="kz-wf-node-head">' +
                        '<strong>' + escHtml(step.step_label) + '</strong>' +
                        '<em>' + escHtml(step.action_label) + '</em>' +
                        dur +
                    '</div>' +
                    '<div class="kz-wf-node-meta">' +
                        (step.actor_name ? '<span><i class="fas fa-user"></i> ' + escHtml(step.actor_name) + '</span>' : '') +
                        (step.assignee_name ? '<span><i class="fas fa-arrow-right"></i> ' + escHtml(step.assignee_name) + '</span>' : '') +
                        (step.started_at ? '<span><i class="far fa-clock"></i> ' + escHtml(step.started_at) +
                            (step.completed_at ? ' → ' + escHtml(step.completed_at) : '') + '</span>' : '') +
                    '</div>' +
                    (step.comment ? '<p class="kz-wf-comment">' + escHtml(step.comment) + '</p>' : '') +
                '</div>' +
            '</article>';
        });
        html += '</div>';

        html += '<div class="kz-wf-summary">' +
            '<span class="kz-wf-status-pill">' + escHtml(workflow.status_label || workflow.status) + '</span>';
        var sups = workflow.assigned_supervisors || [];
        if (sups.length) {
            html += '<span class="kz-wf-assignees"><i class="fas fa-users"></i> ' +
                sups.map(function (u) { return escHtml(u.name); }).join(', ') + '</span>';
        } else if (workflow.assigned_supervisor && workflow.assigned_supervisor.name) {
            html += '<span><i class="fas fa-user-tie"></i> หัวหน้า: ' +
                escHtml(workflow.assigned_supervisor.name) + '</span>';
        } else {
            html += '<span class="kz-wf-muted"><i class="fas fa-user-slash"></i> ยังไม่มอบหมายหัวหน้า</span>';
        }
        html += '</div>';

        return html;
    }

    function renderWorkflowStrip(workflow) {
        if (!workflow) return '';
        var steps = [
            { key: 'submit', label: 'ส่งงาน', icon: 'fa-paper-plane' },
            { key: 'supervisor', label: 'หัวหน้า', icon: 'fa-user-tie' },
            { key: 'admin', label: 'Admin', icon: 'fa-user-shield' },
            { key: 'done', label: 'เสร็จสิ้น', icon: 'fa-flag-checkered' }
        ];
        var st = workflow.status;
        var state = [true, false, false, false];
        var currentIdx = -1;

        if (st === 'pending_supervisor') {
            state = [true, false, false, false];
            currentIdx = 1;
        } else if (st === 'pending_admin') {
            state = [true, true, false, false];
            currentIdx = 2;
        } else if (st === 'pending') {
            state = [true, false, false, false];
            currentIdx = 1;
            steps[1].label = 'แก้ไข';
            steps[1].icon = 'fa-edit';
        } else if (st === 'approved' || st === 'implemented') {
            state = [true, true, true, true];
            currentIdx = 3;
            if (st === 'implemented') steps[3].label = 'นำไปใช้';
        } else if (st === 'rejected') {
            state = [true, true, true, true];
            currentIdx = 3;
            steps[3].label = 'ปฏิเสธ';
            steps[3].icon = 'fa-times';
        } else if (st === 'cancelled') {
            state = [true, true, true, true];
            currentIdx = 3;
            steps[3].label = 'ถอนแล้ว';
            steps[3].icon = 'fa-ban';
        }

        // Preview of the path AFTER submit: highlight the first real checkpoint.
        var skipSupervisor = false;
        if (workflow.preview && (st === 'pending_supervisor' || st === 'pending_admin')) {
            state = [false, false, false, false];
            currentIdx = st === 'pending_supervisor' ? 1 : 2;
            if (st === 'pending_admin') {
                skipSupervisor = true;
                steps[1].label = 'ข้าม';
                steps[1].icon = 'fa-forward';
            }
        }

        var html = '<div class="kz-wf-strip-v2" role="list">';
        steps.forEach(function (s, i) {
            var cls = 'kz-wf-strip-v2-step';
            if (state[i]) cls += ' is-done';
            if (i === currentIdx) cls += ' is-current';
            if (skipSupervisor && i === 1) cls += ' is-skipped';
            if (i < steps.length - 1) {
                var connDone = state[i] && (state[i + 1] || i + 1 === currentIdx);
                html += '<div class="' + cls + '" role="listitem">' +
                    '<span class="kz-wf-strip-v2-dot"><i class="fas ' + s.icon + '"></i></span>' +
                    '<span class="kz-wf-strip-v2-label">' + escHtml(s.label) + '</span>' +
                '</div>';
                html += '<span class="kz-wf-strip-v2-conn' + (connDone ? ' is-done' : '') + '" aria-hidden="true"></span>';
            } else {
                html += '<div class="' + cls + '" role="listitem">' +
                    '<span class="kz-wf-strip-v2-dot"><i class="fas ' + s.icon + '"></i></span>' +
                    '<span class="kz-wf-strip-v2-label">' + escHtml(s.label) + '</span>' +
                '</div>';
            }
        });
        html += '</div>';
        return html;
    }

    function renderMyStatusHero(workflow) {
        if (!workflow) return '';
        var open = findOpenStep(workflow);
        var status = workflow.status;
        var icon = 'fa-circle';
        if (status === 'pending_supervisor') icon = 'fa-user-tie';
        else if (status === 'pending_admin') icon = 'fa-user-shield';
        else if (status === 'pending') icon = 'fa-edit';
        else if (status === 'approved') icon = 'fa-check-circle';
        else if (status === 'implemented') icon = 'fa-cogs';
        else if (status === 'rejected') icon = 'fa-times-circle';
        else if (status === 'cancelled') icon = 'fa-ban';

        if (['approved', 'implemented', 'rejected', 'cancelled'].indexOf(status) !== -1) {
            var htmlFinal = '<div class="kz-my-wf-hero kz-my-wf-hero--final kz-my-wf-hero--' + escHtml(status) + '">';
            htmlFinal += '<div class="kz-my-wf-hero-inner">';
            htmlFinal += '<span class="kz-my-wf-hero-icon ' + escHtml(status) + '"><i class="fas ' + icon + '"></i></span>';
            htmlFinal += '<div class="kz-my-wf-hero-text">';
            htmlFinal += '<strong>' + escHtml(workflow.status_label || status) + '</strong>';
            htmlFinal += '<span>Workflow เสร็จสิ้น</span>';
            htmlFinal += '</div></div></div>';
            return htmlFinal;
        }

        var waitText = '';
        if (open) {
            if (open.assignee_name) {
                waitText = 'ติดอยู่ที่ ' + open.assignee_name;
            } else if (status === 'pending_admin') {
                waitText = 'ติดอยู่ที่ทีม Admin';
            } else if (workflow.assigned_supervisors && workflow.assigned_supervisors.length) {
                waitText = 'ติดอยู่ที่ ' + workflow.assigned_supervisors.map(function (u) {
                    return u.name;
                }).join(', ');
            } else if (status === 'pending') {
                waitText = 'แก้ไขแล้วส่งใหม่ได้';
            }
        }

        var html = '<div class="kz-my-wf-hero kz-my-wf-hero--active kz-my-wf-hero--' + escHtml(status) + '">';
        html += '<div class="kz-my-wf-hero-inner">';
        if (open) {
            html += '<span class="kz-my-wf-hero-icon active"><span class="kz-my-wf-pulse"></span><i class="fas ' + icon + '"></i></span>';
        } else {
            html += '<span class="kz-my-wf-hero-icon ' + escHtml(status) + '"><i class="fas ' + icon + '"></i></span>';
        }
        html += '<div class="kz-my-wf-hero-text">';
        html += '<strong>' + escHtml(workflow.status_label || status) + '</strong>';
        if (waitText) {
            html += '<span class="kz-my-wf-hero-wait">' + escHtml(waitText) + '</span>';
        }
        html += '</div>';
        if (open) {
            var ts = parseStartedTs(open);
            if (ts) {
                html += '<div class="kz-my-wf-hero-time">';
                html += '<span class="kz-my-wf-hero-time-label">รอมาแล้ว</span>';
                html += '<span class="kz-wf-dur is-live kz-my-wf-elapsed" data-started-ts="' + ts + '">';
                html += '<i class="far fa-stopwatch"></i> …</span></div>';
            }
        }
        html += '</div></div>';
        return html;
    }

    function applyMyCardWorkflow(card, workflow) {
        if (!card || !workflow) return;
        var id = card.getAttribute('data-submission-id') || card.id.replace('kz-', '');
        var heroWrap = document.getElementById('kz-wf-hero-' + id);
        var stripWrap = document.getElementById('kz-wf-strip-' + id);
        var mount = document.getElementById('kz-wf-mount-' + id);
        if (heroWrap && workflow.status !== 'draft') {
            heroWrap.innerHTML = renderMyStatusHero(workflow);
            startLiveTimer(heroWrap);
        }
        if (stripWrap) {
            stripWrap.innerHTML = renderWorkflowStrip(workflow);
        }
        if (mount) {
            stopLiveTimer(mount);
            mount.innerHTML = renderWorkflowTimeline(workflow);
            startLiveTimer(mount);
        }
    }

    function renderWorkflowPreview(opts) {
        opts = opts || {};
        var supNames = opts.supervisorNames || [];
        var hasSupervisors = supNames.length > 0;
        var status = hasSupervisors ? 'pending_supervisor' : 'pending_admin';
        var strip = renderWorkflowStrip({ status: status, preview: true });
        var statusLabel = hasSupervisors ? 'รอหัวหน้างานตรวจ' : 'รอ Admin ตรวจ';

        var html = '<div class="kz-submit-wf-preview kz-wf-panel">';
        html += '<div class="kz-submit-wf-preview-head"><i class="fas fa-route"></i> เส้นทาง Workflow</div>';
        html += strip;
        html += '<div class="kz-wf-summary">';
        html += '<span class="kz-wf-status-pill">' + escHtml(statusLabel) + '</span>';
        if (hasSupervisors) {
            html += '<span class="kz-wf-assignees"><i class="fas fa-user-tie"></i> ' +
                escHtml(supNames[0]) +
                (supNames.length > 1 ? ' (+' + (supNames.length - 1) + ')' : '') +
                '</span>';
            html += '<span class="kz-wf-muted"><i class="fas fa-info-circle"></i> หัวหน้าที่เลือกตรวจ → ส่งต่อ Admin → อนุมัติ</span>';
        } else {
            html += '<span class="kz-wf-muted"><i class="fas fa-shield-halved"></i> ไม่ได้เลือกหัวหน้า — ส่งตรง Admin ตรวจ</span>';
        }
        html += '</div>';
        html += '<p class="kz-submit-wf-preview-note"><i class="far fa-lightbulb"></i> ตัวอย่างเส้นทางหลังกดส่งงาน — เวลาจะเริ่มนับเมื่อส่งจริง</p>';
        html += '</div>';
        return html;
    }

    function updateLiveTimers(container) {
        if (!container) return;
        var now = Date.now();
        container.querySelectorAll('.kz-wf-dur.is-live[data-started-ts]').forEach(function (el) {
            var started = parseInt(el.getAttribute('data-started-ts'), 10);
            if (!started) return;
            var sec = Math.floor((now - started) / 1000);
            el.innerHTML = '<i class="far fa-stopwatch"></i> ' + escHtml(formatDurationSec(sec)) +
                ' <em class="kz-wf-live-label">กำลังนับ...</em>';
        });
        container.querySelectorAll('.kz-wf-live-banner[data-started-ts]').forEach(function (el) {
            var started = parseInt(el.getAttribute('data-started-ts'), 10);
            if (!started) return;
            var sec = Math.floor((now - started) / 1000);
            var em = el.querySelector('.kz-wf-live-elapsed');
            if (em) em.textContent = formatDurationSec(sec);
        });
    }

    function stopLiveTimer(container) {
        if (!container) return;
        var id = container.getAttribute('data-wf-timer-id');
        if (id && liveTimers[id]) {
            clearInterval(liveTimers[id]);
            delete liveTimers[id];
        }
    }

    function startLiveTimer(container) {
        stopLiveTimer(container);
        if (!container.querySelector('[data-started-ts]')) return;
        updateLiveTimers(container);
        var timerId = 'wf_' + Date.now() + '_' + Math.random().toString(36).slice(2);
        container.setAttribute('data-wf-timer-id', timerId);
        liveTimers[timerId] = setInterval(function () {
            if (!document.body.contains(container)) {
                clearInterval(liveTimers[timerId]);
                delete liveTimers[timerId];
                return;
            }
            updateLiveTimers(container);
        }, 1000);
    }

    async function loadWorkflow(submissionId, workflowUrlTemplate) {
        var url = workflowUrlTemplate.replace(/\/0(\/|$)/, '/' + submissionId + '$1')
            .replace('submission_id=0', 'submission_id=' + submissionId);
        if (url.indexOf(String(submissionId)) === -1) {
            url = workflowUrlTemplate.replace('0', submissionId);
        }
        var res = await fetch(url);
        var data = await res.json();
        if (!data.success) throw new Error(data.message || 'โหลด workflow ไม่สำเร็จ');
        return data.workflow;
    }

    async function mountWorkflow(container, submissionId, workflowUrlTemplate) {
        if (!container) return null;
        stopLiveTimer(container);
        container.innerHTML = '<div class="kz-wf-loading"><i class="fas fa-spinner fa-spin"></i> โหลด workflow...</div>';
        try {
            var wf = await loadWorkflow(submissionId, workflowUrlTemplate);
            container.innerHTML = renderWorkflowStrip(wf) + renderWorkflowTimeline(wf);
            startLiveTimer(container);
            return wf;
        } catch (err) {
            container.innerHTML = '<div class="kz-wf-empty">' + escHtml(err.message || 'โหลดไม่สำเร็จ') + '</div>';
            return null;
        }
    }

    global.KaizenWorkflow = {
        escHtml: escHtml,
        formatDurationSec: formatDurationSec,
        renderWorkflowTimeline: renderWorkflowTimeline,
        renderWorkflowStrip: renderWorkflowStrip,
        renderWorkflowPreview: renderWorkflowPreview,
        renderMyStatusHero: renderMyStatusHero,
        applyMyCardWorkflow: applyMyCardWorkflow,
        loadWorkflow: loadWorkflow,
        mountWorkflow: mountWorkflow,
        startLiveTimer: startLiveTimer,
        stopLiveTimer: stopLiveTimer
    };
})(window);
