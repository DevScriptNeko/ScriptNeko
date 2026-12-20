(function () {
    const circumference = 2 * Math.PI * 84;
    // The host refreshes the ring with the same summary as the counters.
    window.refreshDashboardSummary = function ({pct}) {
        const ring = document.getElementById('overall-ring');
        if (ring) {
            ring.style.strokeDasharray = circumference;
            ring.style.strokeDashoffset = circumference * (1 - pct / 100);
        }
        const label = document.getElementById('overall-pct');
        if (label) label.textContent = pct + '%';
    };

})();
