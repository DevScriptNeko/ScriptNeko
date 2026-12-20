(function () {
    function refresh() {
        var items = document.querySelectorAll('.file-card, .tree-file-row');
        var total = 0, proc = 0, done = 0, err = 0;
        items.forEach(function (el) {
            if (el.classList.contains('status-empty')) return; // puste pliki poza statystykami
            total++;
            if (el.classList.contains('status-completed')) done++;
            if (el.classList.contains('status-processing')) proc++;
            if (el.classList.contains('status-error')) err++;
        });
        var set = function (id, v) { var e = document.getElementById(id); if (e) e.textContent = v; };
        set('total-files', total);
        set('processing-files', proc);
        set('completed-files', done);
        set('error-files', err);
    }
    document.addEventListener('DOMContentLoaded', function () {
        refresh();
        setInterval(refresh, 1200);
    });
})();
