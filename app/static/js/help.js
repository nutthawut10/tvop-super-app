(function () {
    var root = document.querySelector('[data-help-root]');
    if (!root) return;

    var filter = root.querySelector('[data-help-filter]');
    var grid = root.querySelector('[data-help-grid]');
    var empty = root.querySelector('[data-help-empty]');
    if (filter && grid) {
        filter.addEventListener('input', function () {
            var q = (filter.value || '').trim().toLowerCase();
            var n = 0;
            grid.querySelectorAll('[data-help-card]').forEach(function (card) {
                var hay = (card.getAttribute('data-name') || card.textContent || '').toLowerCase();
                var hit = !q || hay.indexOf(q) >= 0;
                card.hidden = !hit;
                if (hit) n += 1;
            });
            if (empty) empty.hidden = n > 0;
        });
    }

    var search = root.querySelector('[data-help-search]');
    if (search) {
        search.addEventListener('input', function () {
            var q = (search.value || '').trim().toLowerCase();
            root.querySelectorAll('[data-help-sec]').forEach(function (sec) {
                var hide = !!(q && sec.textContent.toLowerCase().indexOf(q) < 0);
                sec.hidden = hide;
                var id = (sec.id || '').replace(/^sec-/, '');
                root.querySelectorAll('[data-toc="' + id + '"]').forEach(function (toc) {
                    toc.hidden = hide;
                });
            });
        });
    }

    var lightbox = document.createElement('div');
    lightbox.className = 'hp-lightbox';
    lightbox.innerHTML = '<button type="button" class="hp-lightbox-close" aria-label="close">&times;</button><img alt="">';
    document.body.appendChild(lightbox);
    var lightboxImg = lightbox.querySelector('img');
    function closeZoom() { lightbox.classList.remove('is-open'); }
    lightbox.addEventListener('click', function (ev) {
        if (ev.target === lightbox || ev.target.closest('.hp-lightbox-close')) closeZoom();
    });
    document.addEventListener('keydown', function (ev) {
        if (ev.key === 'Escape') closeZoom();
    });
    root.querySelectorAll('[data-help-zoom]').forEach(function (btn) {
        btn.addEventListener('click', function () {
            var src = btn.getAttribute('data-full');
            if (!src) return;
            lightboxImg.src = src;
            lightboxImg.alt = btn.getAttribute('aria-label') || '';
            lightbox.classList.add('is-open');
        });
    });

    var printBtn = root.querySelector('[data-help-print]');
    if (printBtn) printBtn.addEventListener('click', function () { window.print(); });
    window.addEventListener('beforeprint', function () {
        root.querySelectorAll('.hp-faq details').forEach(function (d) { d.setAttribute('open', ''); });
    });

    var links = root.querySelectorAll('[data-toc]');
    if (links.length) {
        if (links[0]) links[0].classList.add('is-active');
        if ('IntersectionObserver' in window) {
            var io = new IntersectionObserver(function (entries) {
                var visible = entries.filter(function (en) { return en.isIntersecting; });
                if (!visible.length) return;
                visible.sort(function (a, b) { return a.boundingClientRect.top - b.boundingClientRect.top; });
                var id = (visible[0].target.id || '').replace(/^sec-/, '');
                links.forEach(function (a) {
                    a.classList.toggle('is-active', a.getAttribute('data-toc') === id);
                });
            }, { rootMargin: '-18% 0px -72% 0px', threshold: [0, 0.2] });
            root.querySelectorAll('[data-help-sec]').forEach(function (sec) { io.observe(sec); });
        }
    }
})();
