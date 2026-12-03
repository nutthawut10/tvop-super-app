/**
 * Global theme utilities — dark mode detection & Chart.js theming
 */
(function (global) {
    'use strict';

    var STORAGE_KEY = 'app_dark_mode';

    function isDarkMode() {
        return document.body.classList.contains('dark-mode');
    }

    function setDarkMode(enabled) {
        document.body.classList.toggle('dark-mode', !!enabled);
        localStorage.setItem(STORAGE_KEY, enabled ? 'true' : 'false');
        document.dispatchEvent(new CustomEvent('app-themechange', {
            detail: { dark: !!enabled }
        }));
    }

    function toggleDarkMode() {
        setDarkMode(!isDarkMode());
    }

    function loadDarkMode() {
        var saved = localStorage.getItem(STORAGE_KEY);
        if (saved === 'true') {
            document.body.classList.add('dark-mode');
        } else if (saved === null && window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches) {
            document.body.classList.add('dark-mode');
            localStorage.setItem(STORAGE_KEY, 'true');
        }
    }

    function chartColors() {
        var dark = isDarkMode();
        return {
            text: dark ? '#b0b4c8' : '#64748b',
            grid: dark ? 'rgba(255,255,255,0.06)' : 'rgba(0,0,0,0.04)',
            tooltipBg: dark ? '#1a1a35' : '#ffffff',
            tooltipText: dark ? '#e0e0f0' : '#334155',
            border: dark ? '#2a2a4a' : '#e2e8f0',
            pending: dark ? '#3d3d5c' : '#e2e8f0',
            pendingHover: dark ? '#4a4a6a' : '#cbd5e1'
        };
    }

    function applyChartTheme(options) {
        var c = chartColors();
        options = options || {};
        options.plugins = options.plugins || {};
        options.plugins.legend = options.plugins.legend || {};
        options.plugins.legend.labels = options.plugins.legend.labels || {};
        options.plugins.legend.labels.color = c.text;
        options.plugins.tooltip = options.plugins.tooltip || {};
        options.plugins.tooltip.backgroundColor = c.tooltipBg;
        options.plugins.tooltip.titleColor = c.tooltipText;
        options.plugins.tooltip.bodyColor = c.tooltipText;
        options.scales = options.scales || {};
        Object.keys(options.scales).forEach(function (key) {
            var scale = options.scales[key];
            if (!scale) return;
            scale.grid = scale.grid || {};
            if (scale.grid.color === undefined) scale.grid.color = c.grid;
            scale.ticks = scale.ticks || {};
            if (scale.ticks.color === undefined) scale.ticks.color = c.text;
        });
        return options;
    }

    global.AppTheme = {
        STORAGE_KEY: STORAGE_KEY,
        isDarkMode: isDarkMode,
        setDarkMode: setDarkMode,
        toggleDarkMode: toggleDarkMode,
        loadDarkMode: loadDarkMode,
        chartColors: chartColors,
        applyChartTheme: applyChartTheme
    };
})(window);
