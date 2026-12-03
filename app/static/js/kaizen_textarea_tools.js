/**
 * Kaizen form — textarea writing helpers (toolbar, templates, char count).
 */
(function (global) {
    'use strict';

    var MAX_TEXT_LEN = 10000;

    var TEMPLATES = {
        problem_statement: [
            { label: 'สถานการณ์ + ผลกระทบ', text: '【สถานการณ์ปัจจุบัน】\n\n【ผลกระทบ】\n- \n【ความถี่/ปริมาณ】\n' },
            { label: 'Time Study', text: 'ก่อนปรับปรุง: ___ นาที/ครั้ง\nหลังปรับปรุง (คาด): ___ นาที/ครั้ง\nจำนวนครั้ง/วัน: ___\n' }
        ],
        root_cause: [
            { label: '5 Why', text: 'Why 1: \nWhy 2: \nWhy 3: \nWhy 4: \nWhy 5 (สาเหตุราก): \n' },
            { label: 'สาเหตุหลัก/รอง', text: '【สาเหตุหลัก】\n\n【สาเหตุรอง】\n- \n' }
        ],
        improvement_desc: [
            { label: 'แผนดำเนินการ', text: 'ขั้นที่ 1: \nขั้นที่ 2: \nขั้นที่ 3: \nระยะเวลา: ___ สัปดาห์\nผู้รับผิดชอบ: \n' },
            { label: 'Before → After', text: 'Before: \n\nAfter: \n\nวิธีดำเนินการ: \n' }
        ],
        expected_result: [
            { label: 'ประโยชน์เชิงตัวเลข', text: 'ประหยัดเวลา: ___ นาที/วัน\nลดของเสีย: ___ %\nประหยัดต้นทุน: ___ บาท/เดือน\n' },
            { label: 'ประโยชน์ทั่วไป', text: '【ด้านความปลอดภัย】\n\n【ด้านคุณภาพ】\n\n【ด้านประสิทธิภาพ】\n' }
        ]
    };

    function insertAtCursor(textarea, text) {
        var start = textarea.selectionStart;
        var end = textarea.selectionEnd;
        var val = textarea.value;
        textarea.value = val.substring(0, start) + text + val.substring(end);
        var pos = start + text.length;
        textarea.selectionStart = textarea.selectionEnd = pos;
        textarea.focus();
        textarea.dispatchEvent(new Event('input', { bubbles: true }));
    }

    function insertLinePrefix(textarea, prefix) {
        var start = textarea.selectionStart;
        var val = textarea.value;
        var lineStart = val.lastIndexOf('\n', start - 1) + 1;
        var insert = (lineStart === 0 || val.charAt(lineStart - 1) === '\n') ? prefix : '\n' + prefix;
        insertAtCursor(textarea, insert);
    }

    function updateCount(textarea, counter) {
        if (!counter) return;
        var len = (textarea.value || '').length;
        counter.textContent = len.toLocaleString('th-TH') + ' / ' + MAX_TEXT_LEN.toLocaleString('th-TH') + ' ตัวอักษร';
        counter.classList.toggle('is-near-limit', len > 9500);
    }

    function buildToolbar(textarea) {
        var field = textarea.id || textarea.name || '';
        var templates = TEMPLATES[field] || [];

        var bar = document.createElement('div');
        bar.className = 'kz-ta-toolbar';
        bar.setAttribute('role', 'toolbar');
        bar.setAttribute('aria-label', 'เครื่องมือช่วยเขียน');

        var groups = [
            { icon: 'fa-list-ul', title: 'รายการ (•)', action: function () { insertLinePrefix(textarea, '• '); } },
            { icon: 'fa-list-ol', title: 'ลำดับ (1.)', action: function () { insertLinePrefix(textarea, '1. '); } },
            { icon: 'fa-indent', title: 'เว้นวรรค', action: function () { insertAtCursor(textarea, '    '); } },
            { icon: 'fa-minus', title: 'เส้นคั่น', action: function () { insertAtCursor(textarea, '\n———\n'); } }
        ];

        groups.forEach(function (g) {
            var btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'kz-ta-tool';
            btn.title = g.title;
            btn.innerHTML = '<i class="fas ' + g.icon + '"></i>';
            btn.addEventListener('click', function (e) {
                e.preventDefault();
                g.action();
                updateCount(textarea, textarea.closest('.kz-textarea-wrap')?.querySelector('.kz-ta-count'));
            });
            bar.appendChild(btn);
        });

        if (templates.length) {
            var wrap = document.createElement('div');
            wrap.className = 'kz-ta-template-wrap';
            var tplBtn = document.createElement('button');
            tplBtn.type = 'button';
            tplBtn.className = 'kz-ta-tool kz-ta-tool-template';
            tplBtn.title = 'แม่แบบข้อความ';
            tplBtn.innerHTML = '<i class="fas fa-file-alt"></i> แม่แบบ';
            var menu = document.createElement('div');
            menu.className = 'kz-ta-template-menu';
            menu.hidden = true;
            templates.forEach(function (t) {
                var item = document.createElement('button');
                item.type = 'button';
                item.className = 'kz-ta-template-item';
                item.textContent = t.label;
                item.addEventListener('click', function (e) {
                    e.preventDefault();
                    menu.hidden = true;
                    if (!textarea.value.trim()) {
                        textarea.value = t.text;
                    } else {
                        insertAtCursor(textarea, '\n' + t.text);
                    }
                    updateCount(textarea, textarea.closest('.kz-textarea-wrap')?.querySelector('.kz-ta-count'));
                });
                menu.appendChild(item);
            });
            tplBtn.addEventListener('click', function (e) {
                e.preventDefault();
                e.stopPropagation();
                menu.hidden = !menu.hidden;
            });
            document.addEventListener('click', function () { menu.hidden = true; });
            wrap.appendChild(tplBtn);
            wrap.appendChild(menu);
            bar.appendChild(wrap);
        }

        return bar;
    }

    function enhanceTextarea(textarea) {
        if (!textarea || textarea.dataset.kzTaEnhanced) return;
        textarea.dataset.kzTaEnhanced = '1';

        var wrap = document.createElement('div');
        wrap.className = 'kz-textarea-wrap';
        textarea.parentNode.insertBefore(wrap, textarea);
        wrap.appendChild(buildToolbar(textarea));
        wrap.appendChild(textarea);

        var foot = document.createElement('div');
        foot.className = 'kz-ta-foot';
        var count = document.createElement('span');
        count.className = 'kz-ta-count';
        var hint = document.createElement('span');
        hint.className = 'kz-ta-hint';
        hint.innerHTML = '<i class="far fa-keyboard"></i> Ctrl+Enter = ขึ้นบรรทัดใหม่';
        foot.appendChild(count);
        foot.appendChild(hint);
        wrap.appendChild(foot);

        textarea.addEventListener('input', function () { updateCount(textarea, count); });
        updateCount(textarea, count);

        textarea.addEventListener('keydown', function (e) {
            if (e.ctrlKey && e.key === 'Enter') {
                e.preventDefault();
                insertAtCursor(textarea, '\n');
            }
        });
    }

    function initKaizenTextareaTools() {
        var ids = ['problem_statement', 'root_cause', 'improvement_desc', 'expected_result'];
        ids.forEach(function (id) {
            var el = document.getElementById(id);
            if (el) enhanceTextarea(el);
        });
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initKaizenTextareaTools);
    } else {
        initKaizenTextareaTools();
    }

    global.KaizenTextareaTools = { enhanceTextarea: enhanceTextarea, insertAtCursor: insertAtCursor };
})(window);
