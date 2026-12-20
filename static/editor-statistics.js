/* One read owner and renderer for the project workspace and public statistics page. */
(function(root) {
    'use strict';
    /** @typedef {import('../docs/editor-statistics').StatisticsPage} Page */
    /** @typedef {import('../docs/editor-statistics').StatisticsSummary} Summary */
    /** @typedef {import('../docs/editor-statistics').StatisticsStages} Stages */
    /** @param {unknown} value @returns {value is Record<string, unknown>} */
    const record = value => !!value && typeof value === 'object' && !Array.isArray(value);
    /** @param {unknown} value @returns {value is number} */
    const count = value => Number.isSafeInteger(value) && /** @type {number} */(value) >= 0;
    /** @param {unknown} value @returns {value is string | null} */
    const nullableText = value => value === null || typeof value === 'string';
    /** @param {unknown} value @returns {value is string} */
    function calendarDay(value) {
        if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
        const date = new Date(value + 'T00:00:00Z');
        return Number.isFinite(date.getTime()) && date.toISOString().slice(0,10) === value;
    }
    /** @type {Array<keyof Stages>} */ const stageKeys = ['untranslated','translated','edited','approved'];
    /** @param {unknown} value @param {number} total @returns {value is Stages} */
    function stages(value, total) {
        return record(value) && stageKeys.every(key => count(value[key])) &&
            stageKeys.reduce((sum,key) => sum + /** @type {number} */(value[key]), 0) === total;
    }
    /** @param {unknown} value @param {string} projectId @returns {value is Page} */
    function validPage(value, projectId) {
        if (!record(value) || value.success !== true || value.project_id !== projectId || !record(value.project)) return false;
        const p = value.project;
        if (!['total_files','completed_files','total_dialogues','total_edits','total_chars','total_words'].every(key => count(p[key])) ||
            /** @type {number} */(p.completed_files) > /** @type {number} */(p.total_files) ||
            !stages(p.pipeline_files, /** @type {number} */(p.total_files)) || !stages(p.pipeline_dialogues, /** @type {number} */(p.total_dialogues))) return false;
        if (!Array.isArray(value.leaderboard) || !value.leaderboard.every(row => record(row) && typeof row.username === 'string' && count(row.edits))) return false;
        if (!nullableText(value.username) || !(value.user === null || record(value.user) && count(value.user.edits) && count(value.user.comments))) return false;
        if ((value.user === null) !== (value.username === null) || !calendarDay(value.activity_today) || !Array.isArray(value.activity)) return false;
        const days = new Set();
        return value.activity.every(row => {
            if (!record(row) || !calendarDay(row.day) || !count(row.cnt) || days.has(row.day)) return false;
            days.add(row.day); return true;
        });
    }
    /** @param {unknown} value @param {string} projectId @returns {value is Summary} */
    function validSummary(value, projectId) {
        if (!record(value) || value.success !== true || value.project_id !== projectId || !record(value.overview)) return false;
        const ov = value.overview;
        if (!['total','translated','file_count','speaker_count','source_chars','target_chars'].every(key => count(ov[key])) ||
            /** @type {number} */(ov.translated) > /** @type {number} */(ov.total) || !nullableText(ov.last_modified)) return false;
        /** @param {unknown} row */
        const translatedRow = row => record(row) && count(row.total) && count(row.translated) && row.translated <= row.total;
        return Array.isArray(value.files) && value.files.every(row => translatedRow(row) && typeof row.file_key === 'string' && nullableText(row.last_modified)) &&
            Array.isArray(value.speakers) && value.speakers.every(row => translatedRow(row) && typeof row.speaker === 'string');
    }
    /** @param {ReadonlyArray<Readonly<{day: string, cnt: number}>>} rows @param {string} today @param {7 | 30} days */
    function activitySeries(rows, today, days) {
        if (!calendarDay(today) || (days !== 7 && days !== 30)) throw new Error('Invalid statistics calendar');
        const counts = new Map(rows.map(row => [row.day,row.cnt]));
        return Array.from({length:days}, (_,index) => {
            const day = new Date(today + 'T00:00:00Z'); day.setUTCDate(day.getUTCDate() - days + index + 1);
            const key = day.toISOString().slice(0,10); return {day:key,cnt:counts.get(key) || 0};
        });
    }
    /** @param {number} edits @returns {ReturnType<import('../docs/editor-statistics').StatisticsHelpers['rank']>} */
    function rank(edits) {
        if (edits >= 10000) return {icon:'🏆',key:'legend'};
        if (edits >= 2000) return {icon:'⭐',key:'expert'};
        if (edits >= 500) return {icon:'🎖️',key:'veteran'};
        if (edits >= 100) return {icon:'✏️',key:'translator'};
        if (edits >= 1) return {icon:'🌱',key:'beginner'};
        return {icon:'👋',key:'new'};
    }
    /** @param {import('../docs/editor-statistics').StatisticsPorts} ports @returns {import('../docs/editor-statistics').StatisticsController} */
    function create(ports) {
        if (!/^[0-9a-f]{32}$/.test(ports.projectId)) throw new Error('Statistics require a canonical project ID');
        const {document,esc} = ports, lifetime = ports.createLifetime(), documentWindow = document.defaultView;
        if (!documentWindow) throw new Error('Statistics require a document window');
        const view = documentWindow;
        let language=ports.readLanguage();
        /** @param {string} key @param {Readonly<Record<string,string|number>>} [values] */
        const label=(key,values)=>ports.t('editor.statistics.'+key,values);
        /** @param {string} key @param {Readonly<Record<string,string|number>>} [values] */
        const caption=(key,values)=>esc(label(key,values));
        const bodyId = ports.bodyId || 'stats-modal-body', surfaceId = ports.surfaceId || 'stats-modal';
        const pageRegion = 'v3-statistics-analytics', summaryRegion = 'v3-statistics-breakdown';
        let opened = false, paused = false, disposed = false, generation = 0;
        /** @type {'dialogues'|'files'} */ let pipelineMode = 'dialogues';
        /** @type {7|30} */ let period = 30;
        /** @type {Page | null} */ let pageData = null;
        /** @type {Summary | null} */ let summaryData = null;
        const sectionFailures={page:false,summary:false};
        /** @type {string|null} */ let pageFocusSelector = null;
        /** @type {Set<AbortController>} */ const reads = new Set();
        /** @param {string} id */
        function element(id) {const node = document.getElementById(id); if (!node) throw new Error('Missing statistics control: '+id); return node;}
        /** @param {number} n */ const fmt = n => n.toLocaleString([language,'en']);
        /** @param {number} done @param {number} total */ const percent = (done,total) => total > 0 ? (done / total * 100).toFixed(1) : '0.0';
        /** @param {number} n @param {string} label */
        const tile = (n,label) => `<div class="stat-tile"><div class="stat-lbl">${esc(label)}</div><div class="stat-val">${fmt(n)}</div></div>`;
        function abortReads() {for (const controller of reads) controller.abort(); reads.clear();}
        /** @param {string} tab */ function route(tab) {document.dispatchEvent(new view.CustomEvent('v3:show-tab',{detail:{tab}}));}
        function mount() {
            element(bodyId).innerHTML = `<section id="${pageRegion}" aria-label="${caption('title')}" aria-busy="true"><p role="status" data-i18n="editor.statistics.loading">${caption('loading')}</p></section>
                <details class="v3-statistics-details"><summary>${caption('breakdown')}</summary><section id="${summaryRegion}" aria-busy="true"><p role="status" data-i18n="editor.statistics.loading">${caption('loading')}</p></section></details>`;
        }
        /** @param {string} region @param {string} message @param {'page'|'summary'} section */
        function error(region,message,section,restore=false,key='') {
            sectionFailures[section]=true;
            const wrap = element(region), text = document.createElement('p'), button = document.createElement('button');
            if(section==='summary')wrap.closest('details')?.setAttribute('open','');
            const focused = focusWithin(wrap) || (restore && document.activeElement === document.body);
            rememberPageFocus(wrap);
            text.className = 'sp-err'; text.textContent = message;if(key)text.setAttribute('data-i18n','editor.statistics.'+key); text.setAttribute('role','status');
            button.type = 'button'; button.className = 'btn-editor'; button.dataset.statsRetry = section; button.textContent = label('retry');button.setAttribute('data-i18n','editor.statistics.retry');
            wrap.replaceChildren(text,button); wrap.setAttribute('aria-busy','false');
            if(focused)button.focus({preventScroll:true});
        }
        /** @param {HTMLElement} region */
        function focusWithin(region) {return document.activeElement instanceof view.HTMLButtonElement && region.contains(document.activeElement);}
        /** @param {HTMLElement} region */
        function rememberPageFocus(region) {
            const active=document.activeElement;
            if(!(active instanceof view.HTMLButtonElement)||!region.contains(active))return;
            if(active.dataset.mode==='dialogues'||active.dataset.mode==='files')pageFocusSelector=`button[data-mode="${active.dataset.mode}"]`;
            if(active.dataset.days==='7'||active.dataset.days==='30')pageFocusSelector=`button[data-days="${active.dataset.days}"]`;
        }
        /** @param {unknown} result */ function errorMessage(result) {return record(result) && result.success === false && typeof result.error === 'string' ? result.error : label('invalid');}
        /** @param {'page'|'summary'} section */
        async function loadSection(section,restore=false) {
            if (!opened || !lifetime.current()) return;
            const current = lifetime.ticket(), own = generation, controller = new view.AbortController();
            const region = section === 'page' ? pageRegion : summaryRegion;
            reads.add(controller); element(region).setAttribute('aria-busy','true');
            const valid = () => current() && opened && own === generation;
            try {
                /** @type {(signal: AbortSignal) => Promise<Page | Summary | import('../docs/editor-statistics').StatisticsFailure>} */
                const request = signal => section === 'page' ? ports.requestPage(signal) : ports.request(signal);
                const result = await lifetime.read(request,controller);
                // Lifetime releases its controller at settlement. Epochs, not a settled
                // signal, decide whether this response may update the current surface.
                if (!valid()) return;
                if (section === 'page' && validPage(result,ports.projectId)) {pageData = result;sectionFailures.page=false;renderPage(restore);}
                else if (section === 'summary' && validSummary(result,ports.projectId)) {summaryData=result;sectionFailures.summary=false;renderSummary(result,restore);}
                else error(region,errorMessage(result),section,restore,record(result)&&result.success===false&&typeof result.error==='string'?'':'invalid');
            } catch (failure) {if (valid()) error(region,label('error'),section,restore,'error');}
            finally {reads.delete(controller);}
        }
        function refreshCaptions() {
            const details=element(bodyId).querySelector('.v3-statistics-details > summary');
            if(details)details.textContent=label('breakdown');
            element(pageRegion).setAttribute('aria-label',label('title'));
        }
        async function refresh() {
            if (!opened || !lifetime.current()) return;
            language=ports.readLanguage();
            ++generation; abortReads();
            const region=document.getElementById(pageRegion);
            if(!region||!element(bodyId).contains(region))mount();
            refreshCaptions();
            // Each read paints immediately. A held analytics read cannot hide a
            // summary error or prevent retrying that independent read.
            await Promise.all([loadSection('page'),loadSection('summary')]);
        }
        /** @param {Stages} data */
        function pipeline(data) {
            const total = Object.values(data).reduce((a,b) => a+b,0);
            const segments = stageKeys.map(key => {
                const pct = total ? data[key] / total * 100 : 0;
                return data[key] ? `<div class="ps-seg s-${key}" style="width:${pct.toFixed(2)}%" title="${caption(key)}: ${fmt(data[key])}"></div>` : '';
            }).join('');
            const tiles=stageKeys.map(key=>`<div class="ps-tile"><div class="ps-lbl"><span class="ps-dot s-${key}"></span>${caption(key)}</div><div class="ps-count-main s-${key}">${fmt(data[key])}</div><div class="ps-percent">${percent(data[key],total)}%</div></div>`).join('');
            const legend=stageKeys.map(key=>`<span><span class="ps-dot s-${key}" aria-hidden="true"></span><strong>${percent(data[key],total)}%</strong> ${caption(key)}</span>`).join('');
            return `<div class="pipeline-tiles" id="pipeline-tiles">${tiles}</div><div class="pipeline-bar" id="pipeline-bar">${segments}</div><div class="sn-statistics-legend">${legend}</div>`;
        }
        /** @param {ReadonlyArray<{day:string,cnt:number}>} series */
        function activitySvg(series) {
            const max = Math.max(4,...series.map(row => row.cnt));
            const width = Math.max(320,Math.min(800,document.getElementById('activity-chart')?.clientWidth || element(bodyId).clientWidth || 800));
            const left = 56, top = 8, right = width-8, chartW = right-left, chartH = 122;
            const grid = [0,0.25,0.5,0.75,1].map(fraction => {
                const y = top + chartH * (1-fraction); return `<line x1="${left}" y1="${y}" x2="${right}" y2="${y}" stroke="var(--border)"/><text x="50" y="${y+4}" text-anchor="end" font-size="13" fill="var(--muted)">${fmt(Math.round(max*fraction))}</text>`;
            }).join('');
            const bars = series.map((row,index) => {
                const x = left + index*chartW/period, h = row.cnt ? Math.max(2,row.cnt/max*chartH) : 0;
                const last = index === period-1;
                const label = (period === 7 ? width >= 410 || index % 2 === 0 : index % 7 === 0 && index < period - 3) || last ? `<text x="${last ? right : x+chartW/period/2}" y="151" text-anchor="${last ? 'end' : 'middle'}" font-size="13" fill="var(--muted)">${row.day.slice(5)}</text>` : '';
                return `${label}<rect x="${x}" y="${top+chartH-h}" width="${Math.max(1,chartW/period-2)}" height="${h}" rx="2" fill="var(--primary)"><title>${row.day}: ${row.cnt}</title></rect>`;
            }).join('');
            return `<svg class="chart-svg" viewBox="0 0 ${width} 160" role="img" aria-label="${caption('chart')}" xmlns="http://www.w3.org/2000/svg">${grid}${bars}</svg>`;
        }
        /** @param {Page} data */
        function activity(data) {
            const series=activitySeries(data.activity,data.activity_today,period);
            return `${series.some(row => row.cnt) ? "" : `<p class="sn-stat-hint">${caption("noEdits")}</p>`}<div class="chart-wrap" id="activity-chart">${activitySvg(series)}</div><details class="v3-chart-data"><summary>${caption('chart')}</summary><div class="stats-scroll"><table class="stats-table"><tbody>${series.map(row => `<tr><th scope="row">${row.day}</th><td>${fmt(row.cnt)}</td></tr>`).join('')}</tbody></table></div></details>`;
        }
        /** Decorative local icons carry no actions or external image requests. */
        const icons={
            dialogues:'<path d="M21 11.5a8.4 8.4 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.4 8.4 0 0 1-3.8-.9L3 21l1.9-5.7a8.4 8.4 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.4 8.4 0 0 1 3.8-.9H13a8.5 8.5 0 0 1 8 8v.5Z"/><path d="M8 11h.01M12 11h.01M16 11h.01"/>',
            files:'<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8ZM14 2v6h6"/>',
            edits:'<path d="m16 3 5 5-12 12-6 1 1-6ZM14 5l5 5"/>',
            chars:'<path d="M3 4h14M10 4v16M6 20h8M15 10h7M18.5 10v10M16 20h5"/>',
            completed:'<path d="m3 12 5 5L20 5M11 17l2 2L23 9"/>',
            words:'<path d="m12 3 10 6-10 6L2 9ZM2 13l10 6 10-6M2 17l10 6 10-6"/>',
            target:'<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1"/>',
            activity:'<path d="M4 20V10h4v10ZM10 20V4h4v16ZM16 20v-8h4v8Z"/>',
            team:'<circle cx="9" cy="7" r="3"/><path d="M3 21v-3a6 6 0 0 1 12 0v3M17 4a3 3 0 0 1 0 6M18 14a5 5 0 0 1 3 4v3"/>',
            person:'<circle cx="12" cy="7" r="4"/><path d="M5 21v-2a7 7 0 0 1 14 0v2"/>'
        };
        /** @param {keyof typeof icons} name */
        const icon=name=>`<span class="sn-statistics-icon" data-kind="${name}" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" focusable="false">${icons[name]}</svg></span>`;
        /** @param {keyof typeof icons} name @param {string} value @param {string} key */
        const kpi=(name,value,key)=>`<div class="stat-tile sn-statistics-kpi">${icon(name)}<div class="sn-statistics-kpi-copy"><div class="stat-lbl">${caption(key)}</div><div class="stat-val">${value}</div></div></div>`;
        function renderPage(restore=false) {
            if (!pageData) return;
            const data = pageData, p = data.project, pct = percent(p.completed_files,p.total_files);
            const project = `<div class="sn-statistics-kpis">${kpi('dialogues',fmt(p.total_dialogues),'dialogues')}${kpi('files',fmt(p.total_files),'files')}${kpi('edits',fmt(p.total_edits),'edits')}${kpi('chars',fmt(p.total_chars),'chars')}${kpi('completed',fmt(p.completed_files)+' / '+fmt(p.total_files),'completedFiles')}${kpi('words',fmt(p.total_words),'words')}</div>`;
            const pipe = `<section class="sp-card sn-statistics-pipeline"><div class="sp-card-title">${icon('words')}<h3>${caption('pipeline')}</h3><div class="ps-toggle"><button type="button" class="ps-toggle-btn${pipelineMode === 'dialogues' ? ' active' : ''}" data-mode="dialogues" aria-pressed="${pipelineMode === 'dialogues'}">${caption('byDialogues')}</button><button type="button" class="ps-toggle-btn${pipelineMode === 'files' ? ' active' : ''}" data-mode="files" aria-pressed="${pipelineMode === 'files'}">${caption('byFiles')}</button></div></div>${pipeline(pipelineMode === 'files' ? p.pipeline_files : p.pipeline_dialogues)}</section>`;
            const completion = `<section class="sp-card sn-statistics-completion-card"><div class="sp-card-title">${icon('target')}<h3>${caption('completionTitle')}</h3></div><div class="sn-statistics-donut" style="--completion:${pct}%" role="img" aria-label="${caption('completion',{completed:fmt(p.completed_files),total:fmt(p.total_files)})}: ${pct}%"><span class="prog-pct">${pct}%</span></div><p class="prog-sub">${caption('completion',{completed:fmt(p.completed_files),total:fmt(p.total_files)})}</p></section>`;
            const chart = `<section class="sp-card sn-statistics-chart"><div class="sp-card-title">${icon('activity')}<h3>${caption('activity')}</h3><div class="chart-period">${([7,30]).map(days => `<button type="button" class="chart-period-btn${days === period ? ' active' : ''}" data-days="${days}" aria-pressed="${days === period}">${caption(days === 7 ? 'days7' : 'days30')}</button>`).join('')}</div></div>${activity(data)}</section>`;
            const avatar = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'%3E%3Crect width='100' height='100' fill='%23e2e2ea'/%3E%3Ccircle cx='50' cy='38' r='18' fill='%23b8b8c8'/%3E%3Cellipse cx='50' cy='88' rx='32' ry='24' fill='%23b8b8c8'/%3E%3C/svg%3E";
            const highest=Math.max(1,...data.leaderboard.map(row=>row.edits));
            const league = `<section class="sp-card sn-statistics-league"><div class="sp-card-title">${icon('team')}<h3>${caption('league')}</h3></div><div class="sn-statistics-league-list">${data.leaderboard.map((row,index) => `<div class="lb-row"><div class="lb-pos ${['gold','silver','bronze'][index] || ''}">${index+1}.</div><img class="lb-avatar" src="${avatar}" alt=""><div class="lb-copy"><div class="lb-name">${esc(row.username)}</div><div class="lb-count">${caption('editCount',{count:fmt(row.edits)})}</div><div class="stats-mini-bar" aria-hidden="true"><div class="stats-mini-fill" style="width:${percent(row.edits,highest)}%"></div></div></div></div>`).join('') || `<p>${caption('empty')}</p>`}</div></section>`;
            const user = data.user, level = rank(user?.edits || 0);
            const personal = user ? `<section class="sp-card sn-statistics-personal"><div class="sp-card-title">${icon('person')}<h3>${caption('personal')}</h3></div><div class="ach-welcome"><img class="lb-avatar" src="${avatar}" alt=""><span>${esc(data.username || '')}</span></div><div class="sn-statistics-personal-metrics">${tile(user.edits,label('edits'))}${tile(user.comments,label('comments'))}<div class="ach-rank"><div class="ach-rank-lbl">${caption('level')}</div><div class="ach-rank-val">${level.icon} ${caption(level.key)}</div></div></div></section>` : '';
            const wrap = element(pageRegion);
            const focused=focusWithin(wrap)||(restore&&document.activeElement===document.body);
            rememberPageFocus(wrap);
            wrap.innerHTML = `${p.total_files ? "" : `<p class="sn-stat-hint">${caption("noFiles")}</p>`}${project}<div class="sp-section sp-grid sn-statistics-stage-row">${pipe}${completion}</div><div class="sp-section sp-grid sn-statistics-activity-row">${chart}<div class="sn-statistics-people-stack">${league}${personal}</div></div>`;
            const chartRegion=document.getElementById('activity-chart');
            if(chartRegion?.clientWidth)chartRegion.innerHTML=activitySvg(activitySeries(data.activity,data.activity_today,period));
            wrap.setAttribute('aria-busy','false');
            if(focused)focusButton(pageFocusSelector||`button[data-days="${period}"]`);
        }
        /** @param {Summary} data */
        function renderSummary(data,restore=false) {
            const ov = data.overview, pct = percent(ov.translated,ov.total);
            /** @param {string} name @param {number} total @param {number} translated @param {string|null|undefined} [modified] */
            const row = (name,total,translated,modified) => {
                const value = percent(translated,total);
                return `<tr><th scope="row" title="${esc(name)}">${esc(name)}</th><td data-caption="${caption('total')}">${fmt(total)}</td><td data-caption="${caption('translated')}">${fmt(translated)}</td><td data-caption="%" class="stats-pct">${value}%</td>${modified !== undefined ? `<td data-caption="${caption('lastModified')}">${esc(modified || '—')}</td>` : ''}<td><div class="stats-mini-bar"><div class="stats-mini-fill" style="width:${value}%"></div></div></td></tr>`;
            };
            const wrap = element(summaryRegion);
            const focused=focusWithin(wrap)||(restore&&document.activeElement===document.body);
            wrap.innerHTML = `<div class="stats-overview">${tile(ov.total,label('total'))}${tile(ov.translated,label('translated'))}${tile(ov.total-ov.translated,label('remaining'))}${tile(ov.file_count,label('files'))}${tile(ov.speaker_count,label('speakers'))}${tile(ov.source_chars,label('sourceChars'))}${tile(ov.target_chars,label('targetChars'))}</div><div class="stats-progress-wrap"><div class="stats-progress-bar"><div class="stats-progress-fill" style="width:${pct}%"></div></div><p class="stats-progress-label">${caption('content',{percent:pct,translated:fmt(ov.translated),total:fmt(ov.total)})}</p></div><h3 class="stats-section">${caption('byFile')}</h3><div class="stats-scroll"><table class="stats-table"><thead><tr><th>${caption('file')}</th><th>${caption('total')}</th><th>${caption('translated')}</th><th>%</th><th>${caption('lastModified')}</th><th></th></tr></thead><tbody>${data.files.map(f => row(f.file_key,f.total,f.translated,f.last_modified)).join('') || `<tr><td colspan="6">${caption('empty')}</td></tr>`}</tbody></table></div><h3 class="stats-section">${caption('topSpeakers')}</h3><div class="stats-scroll"><table class="stats-table"><thead><tr><th>${caption('speaker')}</th><th>${caption('total')}</th><th>${caption('translated')}</th><th>%</th><th></th></tr></thead><tbody>${data.speakers.map(s => row(s.speaker,s.total,s.translated)).join('') || `<tr><td colspan="5">${caption('empty')}</td></tr>`}</tbody></table></div>`;
            wrap.setAttribute('aria-busy','false');
            if(focused){const details=element(bodyId).querySelector('.v3-statistics-details > summary');if(details&&details instanceof view.HTMLElement)details.focus({preventScroll:true});}
        }
        function bind() {
            if(typeof view.addEventListener==='function')lifetime.listen(view,'resize',()=>{
                if(!opened||!lifetime.current()||!pageData||sectionFailures.page)return;
                const chart=document.getElementById('activity-chart');
                if(chart)chart.innerHTML=activitySvg(activitySeries(pageData.activity,pageData.activity_today,period));
            });
            lifetime.listen(document,'i18n:changed',()=>{
                // A refresh may replace text in the active catalog without
                // changing its language tag. Repaint accepted data in both cases.
                language=ports.readLanguage();
                if(opened) {
                    refreshCaptions();
                    if(pageData&&!sectionFailures.page) {
                        const busy=element(pageRegion).getAttribute('aria-busy');renderPage();
                        element(pageRegion).setAttribute('aria-busy',busy||'false');
                    }
                    if(summaryData&&!sectionFailures.summary) {
                        const busy=element(summaryRegion).getAttribute('aria-busy');renderSummary(summaryData);
                        element(summaryRegion).setAttribute('aria-busy',busy||'false');
                    }
                }
            });
            lifetime.listen(element(bodyId),'click',event => {
                const target = event.target instanceof view.Element ? event.target.closest('button') : null;
                if (!(target instanceof view.HTMLButtonElement) || !element(bodyId).contains(target) || !opened) return;
                const retry = target.dataset.statsRetry;
                if (retry === 'page' || retry === 'summary') {const focused=target===document.activeElement;target.disabled = true; void loadSection(retry,focused); return;}
                const mode = target.dataset.mode, days = target.dataset.days;
                if ((mode === 'dialogues' || mode === 'files') && pageData) {pipelineMode = mode; renderPage(); focusButton(`button[data-mode="${mode}"]`);}
                else if ((days === '7' || days === '30') && pageData) {period = days === '7' ? 7 : 30; renderPage(); focusButton(`button[data-days="${days}"]`);}
            });
        }
        /** @param {string} selector */
        function focusButton(selector) {const button = element(pageRegion).querySelector(selector); if (button instanceof view.HTMLButtonElement) button.focus({preventScroll:true});}
        function open() {
            if (disposed || paused) return;
            if (!ports.pageMode && element(surfaceId).dataset.v3Panel && document.body.dataset.v3Tab !== 'statistics') {route('statistics'); return;}
            if (!lifetime.current()) {lifetime.resume(); bind();}
            opened = true; if (!ports.pageMode) element(surfaceId).style.display = 'flex'; void refresh();
        }
        function close() {
            if (disposed) return;
            if (!ports.pageMode && element(surfaceId).dataset.v3Panel && document.body.dataset.v3Tab === 'statistics') {route('editor'); return;}
            opened = false; ++generation; abortReads(); pageData = null; summaryData = null;
            if (!ports.pageMode) element(surfaceId).style.display = 'none'; lifetime.suspend();
        }
        function suspend() {if (disposed) return; paused = true; ++generation; abortReads(); lifetime.suspend();}
        function resume() {if (disposed) return; paused = false; if (!lifetime.current()) {lifetime.resume(); bind();} if (opened) void refresh();}
        function dispose() {disposed = true; opened = false; ++generation; abortReads(); pageData = null; summaryData = null; lifetime.dispose();}
        bind(); return Object.freeze({open,close,refresh,suspend,resume,dispose});
    }
    if (typeof module !== 'undefined') module.exports = Object.freeze({create,validPage,validSummary,activitySeries,rank});
    else Object.assign(root,{ScriptNekoEditorStatistics:Object.freeze({create})});
})(globalThis);
