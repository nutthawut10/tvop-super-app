/**

 * Kaizen image lightbox — open/close modal, prev/next, keyboard, focus trap

 */

(function () {

    'use strict';



    var modal = document.getElementById('kzLightbox');

    if (!modal) return;



    var imgEl = document.getElementById('kzLightboxImg');

    var captionEl = document.getElementById('kzLightboxCaption');

    var counterEl = document.getElementById('kzLightboxCounter');

    var btnPrev = document.getElementById('kzLightboxPrev');

    var btnNext = document.getElementById('kzLightboxNext');



    var items = [];

    var index = 0;

    var lastFocus = null;



    function focusableIn(el) {

        return Array.from(el.querySelectorAll(

            'button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])'

        )).filter(function (node) {

            return !node.disabled && node.offsetParent !== null;

        });

    }



    function collectGroup(group) {

        return Array.from(document.querySelectorAll('.kz-lightbox-trigger[data-group="' + group + '"]'));

    }



    function showAt(i) {

        if (!items.length) return;

        index = (i + items.length) % items.length;

        var el = items[index];

        var src = el.getAttribute('data-src') || el.querySelector('img')?.src || '';

        var cap = el.getAttribute('data-caption') || el.querySelector('img')?.alt || '';

        imgEl.src = src;

        imgEl.alt = cap;

        captionEl.textContent = cap;

        counterEl.textContent = (index + 1) + ' / ' + items.length;

        btnPrev.classList.toggle('d-none', items.length <= 1);

        btnNext.classList.toggle('d-none', items.length <= 1);

    }



    function trapFocus(e) {

        if (!modal.classList.contains('open')) return;

        if (e.key !== 'Tab') return;

        var nodes = focusableIn(modal);

        if (!nodes.length) return;

        var first = nodes[0];

        var last = nodes[nodes.length - 1];

        if (e.shiftKey && document.activeElement === first) {

            e.preventDefault();

            last.focus();

        } else if (!e.shiftKey && document.activeElement === last) {

            e.preventDefault();

            first.focus();

        }

    }



    function open(group, startEl) {

        items = collectGroup(group);

        if (!items.length) return;

        index = Math.max(0, items.indexOf(startEl));

        lastFocus = document.activeElement;

        showAt(index);

        modal.classList.add('open');

        modal.setAttribute('aria-hidden', 'false');

        document.body.classList.add('kz-lightbox-open');

        document.addEventListener('keydown', trapFocus);

        modal.querySelector('.kz-lightbox-close')?.focus();

    }



    function close() {

        modal.classList.remove('open');

        modal.setAttribute('aria-hidden', 'true');

        document.body.classList.remove('kz-lightbox-open');

        document.removeEventListener('keydown', trapFocus);

        imgEl.src = '';

        if (lastFocus && lastFocus.focus) lastFocus.focus();

    }



    document.addEventListener('click', function (e) {

        var trigger = e.target.closest('.kz-lightbox-trigger');

        if (trigger) {

            e.preventDefault();

            var group = trigger.getAttribute('data-group') || 'default';

            open(group, trigger);

            return;

        }

        if (e.target.closest('[data-kz-lightbox-close]')) {

            close();

        }

    });



    btnPrev?.addEventListener('click', function (e) {

        e.stopPropagation();

        showAt(index - 1);

    });



    btnNext?.addEventListener('click', function (e) {

        e.stopPropagation();

        showAt(index + 1);

    });



    document.addEventListener('keydown', function (e) {

        if (!modal.classList.contains('open')) return;

        if (e.key === 'Escape') close();

        if (e.key === 'ArrowLeft') showAt(index - 1);

        if (e.key === 'ArrowRight') showAt(index + 1);

    });

})();


