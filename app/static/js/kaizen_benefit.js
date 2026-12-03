/**
 * Multi-select Kaizen benefit topics + follow-up fields.
 */
(function (global) {
    'use strict';

    var picker = document.getElementById('kzBenefitPicker');
    if (!picker) return;

    var TOPIC_LABELS = {
        time_saving: 'การประหยัดเวลา (Time Saving)',
        cost_saving: 'การประหยัดต้นทุน (Cost Saving)',
        people_impact: 'จำนวนผู้ได้รับประโยชน์ (People Impact)',
        frequency: 'ความถี่ในการใช้งาน (Frequency of Use)',
        safety_quality: 'ความปลอดภัย/คุณภาพ (Safety & Quality Impact)',
        environment: 'ผลกระทบด้านสิ่งแวดล้อม (Environmental Impact)',
        replicability: 'การขยายผล (Replicability)'
    };

    var OPTION_LABELS = {
        minutes: 'นาที',
        hours: 'ชั่วโมง',
        once: 'ต่อครั้ง',
        day: 'ต่อวัน',
        week: 'ต่อสัปดาห์',
        month: 'ต่อเดือน',
        year: 'ต่อปี'
    };

    function qsAll(sel, root) {
        return Array.prototype.slice.call((root || picker).querySelectorAll(sel));
    }

    function syncItem(item) {
        var inp = item.querySelector('input[name="benefit_topics"]');
        var on = !!(inp && inp.checked);
        item.classList.toggle('is-on', on);
        qsAll('.kz-benefit-fields input, .kz-benefit-fields select, .kz-benefit-fields textarea', item)
            .forEach(function (el) { el.disabled = !on; });
    }

    function syncAll() {
        qsAll('.kz-benefit-item').forEach(syncItem);
    }

    function selectedKeys() {
        return qsAll('input[name="benefit_topics"]:checked').map(function (el) { return el.value; });
    }

    function fieldVal(key, name) {
        var el = document.getElementById('bt_' + key + '_' + name);
        if (!el || el.disabled) return '';
        return String(el.value || '').trim();
    }

    function optLabel(v) {
        return OPTION_LABELS[v] || v || '';
    }

    function detailLine(key) {
        if (key === 'time_saving') {
            return ['ประหยัดเวลา', fieldVal(key, 'amount'), optLabel(fieldVal(key, 'unit')), optLabel(fieldVal(key, 'per'))]
                .filter(Boolean).join(' ');
        }
        if (key === 'cost_saving') {
            var per = fieldVal(key, 'per');
            var perLabel = per === 'month' ? 'บาท ต่อเดือน' : (per === 'year' ? 'บาท ต่อปี' : optLabel(per));
            return ['ประหยัดค่าใช้จ่ายประมาณ', fieldVal(key, 'amount'), perLabel].filter(Boolean).join(' ');
        }
        if (key === 'people_impact') {
            var line = 'ผู้ได้รับประโยชน์ประมาณ ' + (fieldVal(key, 'amount') || '—') + ' คน';
            var org = fieldVal(key, 'org');
            return org ? line + ' / หน่วยงาน ' + org : line;
        }
        if (key === 'frequency') {
            return ['ใช้งานประมาณ', fieldVal(key, 'amount'), 'ครั้ง', optLabel(fieldVal(key, 'per'))]
                .filter(Boolean).join(' ');
        }
        if (key === 'safety_quality') {
            var note = fieldVal(key, 'note');
            return note ? 'ผลลัพธ์/สิ่งที่ดีขึ้น: ' + note : '';
        }
        if (key === 'environment') {
            return ['ลด/ประหยัด', fieldVal(key, 'what'), 'ปริมาณ', fieldVal(key, 'amount'), 'หน่วย', fieldVal(key, 'unit')]
                .filter(Boolean).join(' ');
        }
        if (key === 'replicability') {
            var to = fieldVal(key, 'note');
            return to ? 'สามารถขยายผลไปยัง ' + to : '';
        }
        return '';
    }

    function itemRequiredEmpty(item) {
        var empty = [];
        qsAll('.kz-benefit-fields [id]', item).forEach(function (el) {
            if (el.disabled) return;
            var label = item.querySelector('label[for="' + el.id + '"]');
            var required = label && label.querySelector('.kz-req');
            if (required && !String(el.value || '').trim()) empty.push(el);
        });
        return empty;
    }

    function validate(strict) {
        if (!strict) return true;
        var keys = selectedKeys();
        if (!keys.length) {
            picker.classList.add('is-invalid');
            var firstBtn = picker.querySelector('.kz-benefit-btn');
            if (firstBtn) firstBtn.focus();
            if (global.KzDialog) {
                global.KzDialog.warn('กรุณาเลือกหัวข้อเกณฑ์', 'เลือกผลประโยชน์ Kaizen ได้มากกว่า 1 ข้อ');
            }
            return false;
        }
        picker.classList.remove('is-invalid');
        for (var i = 0; i < keys.length; i++) {
            var item = picker.querySelector('.kz-benefit-item[data-key="' + keys[i] + '"]');
            if (!item) continue;
            var empty = itemRequiredEmpty(item);
            if (empty.length) {
                empty[0].focus();
                var title = TOPIC_LABELS[keys[i]] || keys[i];
                if (global.KzDialog) {
                    global.KzDialog.warn('กรอกข้อมูลต่อท้าย', 'กรุณากรอกข้อมูลของหัวข้อ ' + title);
                }
                return false;
            }
        }
        return true;
    }

    function reviewHtml(reviewSection, reviewField) {
        var keys = selectedKeys();
        if (!keys.length) {
            return reviewSection('หัวข้อเกณฑ์ผลประโยชน์ Kaizen', 'fas fa-star-half-alt',
                reviewField('หัวข้อที่เลือก', '', true));
        }
        var body = keys.map(function (key) {
            var extra = detailLine(key);
            return '<div class="kz-review-benefit-item">' +
                '<strong>' + (TOPIC_LABELS[key] || key) + '</strong>' +
                (extra ? '<span>' + extra.replace(/&/g, '&amp;').replace(/</g, '&lt;') + '</span>' : '') +
                '</div>';
        }).join('');
        return reviewSection('หัวข้อเกณฑ์ผลประโยชน์ Kaizen', 'fas fa-star-half-alt', body);
    }

    picker.addEventListener('change', function (e) {
        var item = e.target.closest('.kz-benefit-item');
        if (!item) return;
        syncItem(item);
        picker.classList.remove('is-invalid');
        if (e.target.name === 'benefit_topics' && e.target.checked) {
            var first = item.querySelector('.kz-benefit-fields input, .kz-benefit-fields select, .kz-benefit-fields textarea');
            if (first) setTimeout(function () { first.focus(); }, 80);
        }
    });

    syncAll();

    function prepareSubmit() {
        qsAll('.kz-benefit-item').forEach(syncItem);
    }

    global.KaizenBenefit = {
        validate: validate,
        reviewHtml: reviewHtml,
        selectedKeys: selectedKeys,
        prepareSubmit: prepareSubmit
    };
})(window);
