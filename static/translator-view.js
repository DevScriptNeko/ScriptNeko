// The host chooses this adapter before its first snapshot. It owns no transport
// or global handlers; callbacks receive literal file keys, never generated code.
function ScriptNekoTranslatorView({document, projectId, createSection, bindRunButton, bindFileMenu, jobLabel, openLogs, openReview, emptyLabel, t, readLanguage}) {
    const statuses = {
        completed: {dot:'green', fill:'green', state:'completed', key:'status.completed'},
        processing: {dot:'amber', fill:'purple', state:'processing', key:'status.processing'},
        running: {dot:'amber', fill:'purple', state:'processing', key:'status.processing'},
        error: {dot:'red', fill:'red', state:'error', key:'status.error'},
        pending: {dot:'blue', fill:'amber', state:'pending', key:'status.pending'},
        empty: {dot:'gray', fill:'gray', state:'empty', key:'translatorView.empty'},
    };
    const order = {error:0, processing:1, running:1, pending:2, completed:3, empty:4};
    const rows = new Map();
    const progress = info => info.status === 'completed' ? 100 :
        (Number.isFinite(info.progress) ? Math.max(0, Math.min(100, info.progress)) : 0);

    function updateSummary(project) {
        let total = 0, completed = 0, processing = 0, errors = 0, sum = 0;
        for (const info of Object.values(project?.files || {})) {
            if (info.status === 'empty') continue;
            total++;
            if (info.status === 'completed') completed++;
            else if (['processing', 'running'].includes(info.status)) processing++;
            else if (info.status === 'error') errors++;
            sum += progress(info);
        }
        const pct = total ? Math.round(sum / total) : 0;
        for (const [id, value] of Object.entries({
            'ts-pct':pct + '%', 'ts-processing':processing, 'ts-completed':completed,
            'ts-errors':errors, 'ts-total':total,
        })) {
            const element = document.getElementById(id);
            if (element) element.textContent = value;
        }
        const ring = document.getElementById('ts-ring-fill');
        if (ring) ring.style.strokeDashoffset = 2 * Math.PI * 50 * (1 - pct / 100);
    }

    function updateRow(row, key, info) {
        const cfg = statuses[info.status] || statuses.pending;
        const pct = progress(info);
        row.dataset.status = info.status || 'pending';
        row.className = 'tree-file-row status-' + cfg.state;
        row.querySelector('.ft-dot').className = 'ft-dot ft-dot-' + cfg.dot;
        const label = row.querySelector('.ft-status-label');
        label.className = 'ft-status-label ft-status-' + cfg.state;
        label.textContent = jobLabel(info, t(cfg.key));
        const fill = row.querySelector('.ft-progress-fill');
        fill.className = 'ft-progress-fill ft-fill-' + cfg.fill;
        fill.style.width = pct + '%';
        row.querySelector('.ft-pct').textContent = pct > 0 ? pct + '%' : '–';
        row.querySelector('.tf-progress').textContent = pct + '%';
        const words = info.words_total ?? info.lines_total;
        row.cells[4].textContent = words != null ? Number(words).toLocaleString(readLanguage()) : '–';
        row.cells[5].textContent = info.duration || '–';
        bindRunButton(row.querySelector('.ft-btn-run'), key, info.status || 'pending');
        bindFileMenu(row.querySelector('.ft-actions'),key,info.status||'pending',info.job?.state);
    }

    function renderFiles(folderName, files, container, selected) {
        // Retain the theme's single-column, scrollable file-list container.
        container.className = 'file-tree-container';
        if (!Object.keys(files).length) {
            const message = document.createElement('p');
            message.className = 'file-list-empty';
            message.setAttribute('role', 'status');
            message.textContent = emptyLabel();
            container.replaceChildren(message);
            return;
        }
        const table = document.createElement('table');
        table.className = 'file-table';
        table.innerHTML = `<colgroup><col class="col-check"><col class="col-name"><col class="col-status"><col class="col-progress"><col class="col-words"><col class="col-time"><col class="col-actions"></colgroup>
            <thead><tr><th data-i18n-data-label="translatorView.selectAll"><input type="checkbox" class="ft-check-all" data-i18n-aria-label="translatorView.selectAll"></th><th data-i18n="translatorView.fileName"></th><th data-i18n="translatorView.status"></th><th data-i18n="translatorView.progress"></th><th data-i18n="translatorView.words"></th><th data-i18n="translatorView.time"></th><th></th></tr></thead><tbody></tbody>`;
        const all = table.querySelector('.ft-check-all');
        all.id = 'ft-check-all-' + folderName;
        all.onchange = () => table.querySelectorAll('.ft-check').forEach(check => { check.checked = all.checked; });
        const syncSelection = () => {
            const checks = [...table.querySelectorAll('.ft-check')];
            all.checked = checks.every(check => check.checked);
            all.indeterminate = !all.checked && checks.some(check => check.checked);
        };
        const entries = Object.entries(files).sort((a, b) => (order[a[1].status] ?? 2) - (order[b[1].status] ?? 2));
        for (const [path, info] of entries) {
            const key = folderName + '/' + path;
            const row = document.createElement('tr');
            row.dataset.file = key;
            row.innerHTML = `<td><input type="checkbox" class="ft-check"></td>
                <td><span class="ft-file-icon">📄</span><span class="tf-progress" style="display:none"></span><span class="ft-name"></span></td>
                <td><div class="ft-status"><span class="ft-dot"></span><span class="ft-status-label"></span></div></td>
                <td><div class="ft-progress-wrap"><div class="ft-progress-bar"><div class="ft-progress-fill"></div></div><span class="ft-pct"></span></div></td>
                <td data-i18n-data-label="translatorView.words" style="color:var(--text-soft);font-size:12px"></td><td data-i18n-data-label="translatorView.time" style="color:var(--text-soft);font-size:12px"></td>
                <td><div class="ft-actions"><button type="button" class="ft-btn ft-btn-run"></button></div></td>`;
            // A basename alone cannot distinguish chapter-a/scene.json from
            // chapter-b/scene.json; touch users cannot rely on a hover tooltip.
            row.querySelector('.ft-name').textContent = path;
            row.querySelector('.ft-check').setAttribute('aria-label', path);
            row.querySelector('.ft-check').checked = selected.has(key);
            row.querySelector('.ft-check').onchange = syncSelection;
            for (const [label, action] of [['translatorView.logs', openLogs], ['translatorView.preview', openReview]]) {
                const destination = Object.freeze({project_id:projectId, file_key:path});
                const button = document.createElement('button');
                button.type = 'button'; button.className = 'ft-btn'; button.setAttribute('data-i18n',label); button.textContent = t(label);
                button.onclick = event => { event.stopPropagation(); action(key,destination); };
                row.querySelector('.ft-actions').append(button);
            }
            updateRow(row, key, info);
            rows.set(key, row);
            table.tBodies[0].append(row);
        }
        syncSelection();
        container.replaceChildren(table);
        window.I18N.apply(undefined, table);
    }

    function renderProjects(projects) {
        const container = document.getElementById('projects-container');
        if (!container) return;
        // Polling/realtime can replace the table while the user selects files.
        // Carry only current checked keys; disappeared files are not reselected.
        const selected = new Set([...rows].filter(([, row]) => row.querySelector('.ft-check').checked).map(([key]) => key));
        rows.clear();
        const project = projects?.[projectId];
        container.replaceChildren();
        if (project) container.append(createSection(project.folder, project,
            (name, files, target) => renderFiles(name, files, target, selected)));
        updateSummary(project);
    }

    return Object.freeze({renderProjects, updateSummary: projects => updateSummary(projects?.[projectId])});
}
