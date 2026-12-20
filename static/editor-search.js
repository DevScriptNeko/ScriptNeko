/* Search owns queries, filter snapshots and view resources; navigation remains in the coordinator. */
(function(root) {
    'use strict';
    /** @param {import('../docs/editor-search.d.ts').SearchPorts} ports
     * @returns {import('../docs/editor-search.d.ts').SearchController} */
    function create(ports) {
        const {document, t, toast} = ports;
        const lifetime = ports.createLifetime();

        /** @type {Set<number> | null} */ let _advFilterIds = null;
        /** @type {Set<string> | null} */ let _advFilterFileKeys = null;
        /** @type {import('../docs/editor-search.d.ts').MatchEntry[] | null} */ let _advFilterRows = null;
        let _advFilterRequest = 0, _advFilterPending = false, _advFilterError = '';
        let searchGeneration = 0, searchQueuePending = false, lastSearchQuery = '';
        let lastSearchScope = 'source,target', searchOffset = 0, searchTotal = 0;
        const searchLimit = 20;
        /** @type {string | null} */ let searchSnapshot = null;
        let searchPageError = false, searchLoading = false, mounted = false;
        /** @type {(() => void) | null} */ let searchDebounceTimer = null;
        /** @type {import('../docs/editor-search.d.ts').AppliedFilters} */
        let appliedFilters = Object.freeze({unapproved:false, with_comments:false, with_attachments:false,
            charLimitOn:false, char_limit:0, beingEdited:false, edited_by:'', mine:ports.mineOnly()});
        let draftError = '', countGeneration = 0;
        /** @type {(() => void) | null} */ let countDebounceTimer = null;
        /** @type {Map<string, number>} */ const countCache = new Map();
        /** @type {Map<string, Promise<number | null>>} */ const countReads = new Map();

        /** @param {string} id */
        function element(id) { const el = document.getElementById(id); if (!el) throw new Error('Missing search control: ' + id); return el; }
        /** @param {string} id */
        function input(id) { const el = element(id); if (!(el instanceof HTMLInputElement)) throw new Error('Invalid search input: ' + id); return el; }
        /** @param {string} id */
        function select(id) { const el = element(id); if (!(el instanceof HTMLSelectElement)) throw new Error('Invalid search select: ' + id); return el; }
        /** @param {string} tag @param {string} [className] @param {string} [text] */
        function groupNode(tag, className = '', text = '') { const el = document.createElement(tag); el.className = className; el.textContent = text; return el; }
        // ---- Advanced dialogue filters ----
        function readDraftFilters() {
            return {
                unapproved: input('af-unapproved').checked,
                with_comments: input('af-comments').checked,
                with_attachments: input('af-attachments').checked,
                charLimitOn: input('af-charlimit').checked,
                char_limit: Number(input('char-limit-input').value),
                beingEdited: input('af-being-edited').checked,
                edited_by: select('af-editedby-user').value,
                mine: !!ports.userId && input('editor-file-mine').checked
            };
        }

        function updateFilterButton() {
            const panel = element('adv-filter-panel'), button = element('editor-file-filter-toggle');
            const open = panel.classList.contains('open');
            button.setAttribute('aria-expanded', String(open));
            button.classList.toggle('active', open || _hasAdvFilter());
        }

        function toggleFilterPanel() {
            if (!lifetime.current()) return;
            const panel = element('adv-filter-panel');
            const open = panel.classList.toggle('open');
            updateFilterButton();
            if (open) { _populateEditedBySelect(); void refreshCountBadges(); }
        }

        function _populateEditedBySelect() {
            const sel = select('af-editedby-user');
            const current = sel.value;
            const empty=new Option(t('common.choose'),'');empty.setAttribute('data-i18n','common.choose');
            sel.replaceChildren(empty);
            ports.userNames().forEach(name => sel.add(new Option(name, name)));
            if (current && !Array.from(sel.options).some(option => option.value === current)) sel.add(new Option(current, current));
            sel.value = current;
        }

        async function clearAdvFilters() {
            if (!lifetime.current()) return;
            document.querySelectorAll('#adv-filter-panel input[type=checkbox]').forEach(control => { if (control instanceof HTMLInputElement) control.checked = false; });
            select('af-editedby-user').value = '';
            return applyAdvFilters();
        }

        async function applyAdvFilters() {
            if (!lifetime.current()) return;
            const filters = readDraftFilters();
            if (filters.charLimitOn && !validCharLimit(filters.char_limit)) {
                draftError = t('editor.filterInvalidLimit');
                _updateAdvFilterInfo();
                return;
            }
            draftError = '';
            appliedFilters = Object.freeze(filters);
            if (ports.mineOnly() !== filters.mine) ports.toggleMine();
            return refreshAdvFilters();
        }

        /** @param {number} value */
        function validCharLimit(value) { return Number.isInteger(value) && value > 0 && value <= 2147483647; }

        // Refreshes only the committed snapshot. Navigation and data updates never commit a draft.
        async function refreshAdvFilters() {
            if (!lifetime.current()) return;
            const current = lifetime.ticket();
            const request = ++_advFilterRequest;
            const filters = appliedFilters;
            const needsServer = filters.unapproved || filters.with_comments || filters.with_attachments || filters.charLimitOn || filters.edited_by;
            _advFilterError = '';
            _advFilterPending = !!needsServer;
            _advFilterRows = needsServer ? [] : null;
            _advFilterIds = needsServer ? new Set() : null;
            updateFilterButton();
            computeAdvFilterFileKeys(); ports.filterFiles(); _updateAdvFilterInfo();
            if (!needsServer || _advFilterError) return;
            // One project-wide snapshot powers both file visibility and navigation.
            const params = new URLSearchParams();
            /** @type {('unapproved' | 'with_comments' | 'with_attachments')[]} */
            const flags = ['unapproved', 'with_comments', 'with_attachments'];
            for (const name of flags) if (filters[name]) params.set(name, '1');
            if (filters.edited_by) params.set('edited_by', filters.edited_by);
            if (filters.charLimitOn) params.set('char_limit', String(filters.char_limit));
            const result = await ports.collectMatches(Object.fromEntries(params), () => current() && request === _advFilterRequest);
            if (!current() || request !== _advFilterRequest) return;
            _advFilterPending = false;
            if (!result.success || !Array.isArray(result.matches)) _advFilterError = result.error || t('editor.filtersLoadFailed');
            else {
                _advFilterRows = result.matches || [];
                _advFilterIds = new Set(_advFilterRows.map(row => row.id));
            }
            computeAdvFilterFileKeys(); ports.filterFiles(); _updateAdvFilterInfo();
        }

        function computeAdvFilterFileKeys() {
            const filters = appliedFilters;
            if (!_hasAdvFilter()) { _advFilterFileKeys = null; return; }
            if (_advFilterPending || _advFilterError) { _advFilterFileKeys = new Set(); return; }
            if (filters.beingEdited) {
                _advFilterFileKeys = new Set(ports.participants().flatMap(user =>
                    user.participant_id !== ports.participantId() && user.entry_id !== null && user.file_key !== null &&
                    (_advFilterIds === null || _advFilterIds.has(user.entry_id)) ? [user.file_key] : []));
            } else _advFilterFileKeys = _advFilterRows === null ? null : new Set(_advFilterRows.map(row => row.file_key));
        }

        /** @param {Readonly<{id:number}>} dialogueEntry */
        function _dlgMatchesAdvFilter(dialogueEntry) {
            if (_advFilterPending || _advFilterError) return false;
            if (_advFilterIds !== null && !_advFilterIds.has(dialogueEntry.id)) return false;
            if (appliedFilters.beingEdited && !ports.participants().some(user => user.entry_id === dialogueEntry.id && user.participant_id !== ports.participantId())) return false;
            return true;
        }

        function _hasAdvFilter() {
            const filters = appliedFilters;
            return filters.unapproved || filters.with_comments || filters.with_attachments || filters.charLimitOn || filters.beingEdited || !!filters.edited_by || filters.mine;
        }

        function _updateAdvFilterInfo() {
            const info = element('af-match-info');
            if (!info) return;
            info.setAttribute('role', 'status');
            info.setAttribute('aria-live', 'polite');
            if (draftError) { info.textContent = draftError; return; }
            if (!_hasAdvFilter()) { info.textContent = ''; return; }
            if (_advFilterPending) { info.textContent = t('editor.filtersLoading'); return; }
            if (_advFilterError) {
                info.textContent = _advFilterError + ' ';
                const retry = groupNode('button', 'btn-editor', t('editor.groupRetry'));
                retry.onclick = () => { info.tabIndex = -1; info.focus({preventScroll:true}); return refreshAdvFilters(); }; info.append(retry);
                return;
            }
            const matches = ports.entries().filter(_dlgMatchesAdvFilter).length;
            info.textContent = t('editor.filterMatchCount',{count:matches,total:ports.entries().length});
        }

        /** @param {string} name @param {number | null} count */
        function showFilterCount(name, count) {
            const badge = document.querySelector(`[data-filter-count="${name}"]`);
            if (!(badge instanceof HTMLElement)) return;
            badge.hidden = count === null;
            badge.textContent = count === null ? '' : String(count);
        }

        function updatePresenceCount() {
            const ids = new Set(ports.participants().filter(user => user.participant_id !== ports.participantId()
                && user.entry_id !== null).map(user => user.entry_id));
            showFilterCount('beingEdited', ids.size);
        }

        // The endpoint returns total plus at most one row; no project-wide row scan or polling.
        async function refreshCountBadges() {
            if (!lifetime.current() || !element('adv-filter-panel').classList.contains('open')) return;
            countDebounceTimer?.(); countDebounceTimer = null;
            const current = lifetime.ticket(), generation = countGeneration;
            const charLimit = Number(input('char-limit-input').value);
            updatePresenceCount();
            /** @type {Array<[string, string | null]>} */
            const queries = [['unapproved','unapproved=1'], ['with_comments','with_comments=1'],
                ['with_attachments','with_attachments=1'], ['char_limit',validCharLimit(charLimit) ? `char_limit=${charLimit}` : null]];
            await Promise.allSettled(queries.map(async ([name, query]) => {
                if (query === null) { showFilterCount(name, null); return; }
                const cached = countCache.get(query);
                if (cached !== undefined) { showFilterCount(name, cached); return; }
                showFilterCount(name, null);
                let pending = countReads.get(query);
                if (!pending) {
                    pending = ports.request(`/dialogue-matches?limit=1&${query}`).then(result =>
                        result.success && typeof result.total === 'number' && Number.isInteger(result.total) && result.total >= 0 ? result.total : null,
                        () => null);
                    countReads.set(query, pending);
                }
                const count = await pending;
                if (!current() || generation !== countGeneration) return;
                countReads.delete(query);
                if (count !== null) countCache.set(query, count);
                // A changed draft limit must not receive the response for the previous limit.
                if (name !== 'char_limit' || query === `char_limit=${Number(input('char-limit-input').value)}`) showFilterCount(name, count);
            }));
        }

        function invalidateFilterCounts() {
            ++countGeneration; countCache.clear(); countReads.clear();
            countDebounceTimer?.(); countDebounceTimer = null;
            document.querySelectorAll('[data-filter-count]').forEach(badge => { if (badge instanceof HTMLElement) badge.hidden = true; });
            if (lifetime.current() && element('adv-filter-panel').classList.contains('open')) {
                // A batch can emit many entry updates; one trailing read refreshes its totals.
                countDebounceTimer = lifetime.timeout(() => { countDebounceTimer = null; void refreshCountBadges(); }, 225);
            }
        }

        // ---- Search ----



        function getSearchScope() {
            const scope = [];
            if (input('scope-src').checked) scope.push('source');
            if (input('scope-tgt').checked) scope.push('target');
            return scope.join(',') || 'source,target';
        }

        // Live search-as-you-type, debounced. Mirrors the legacy editor's 3-character minimum.
        /** @param {string} q @param {boolean} [immediate] */
        function onSearchInput(q, immediate = false) {
            if (!lifetime.current()) return;
            q = (q || '').trim();
            closeSearch(false, true); // invalidate immediately, including the debounce interval
            if (q.length < 3) return;
            if (immediate) return runSearch(q);
            searchDebounceTimer = lifetime.timeout(() => void runSearch(q), 300);
        }

        /** @param {string} q */
        async function runSearch(q) {
            if (!lifetime.current()) return;
            // Retry removes its button; move focus before the read, never on a late response.
            if (document.activeElement?.closest('#search-results-list button')) input('search-input').focus({preventScroll:true});
            ports.closeHistory();
            q = (q || '').trim();
            closeSearch(false, true);
            input('search-input').value = q;
            if (q.length < 3) return;
            const current = lifetime.ticket();
            const generation = searchGeneration;
            lastSearchQuery = q;
            lastSearchScope = getSearchScope();
            searchLoading = true;
            element('dialogue-view').style.display = 'none';
            element('placeholder-area').style.display = 'none';
            element('search-panel').style.display = 'block';
            element('search-panel').scrollTop = 0;
            element('clear-search-btn').style.display = '';
            element('search-panel-title').textContent = t('editor.searching');
            const list = element('search-results-list');
            list.textContent = t('editor.searchLoading');
            const result = await ports.request(`/dialogue-search?q=${encodeURIComponent(q)}&scope=${lastSearchScope}&limit=${searchLimit}&offset=0`);
            if (!current() || generation !== searchGeneration) return;
            searchLoading = false;
            if (!result.success || !Array.isArray(result.results) || typeof result.total !== 'number' || typeof result.snapshot !== 'string') {
                list.textContent = result.error || t('editor.searchFailed');
                const retry = groupNode('button', 'btn-editor', t('editor.groupRetry'));
                retry.onclick = () => runSearch(q); list.append(retry);
                element('search-panel-title').textContent = t('editor.searchError');
                return;
            }
            searchSnapshot = result.snapshot;
            searchTotal = result.total || 0;
            searchOffset = result.results.length;
            element('open-queue-btn').style.display = searchTotal ? '' : 'none';
            updateSearchPanelTitle();
            list.replaceChildren();
            if (!result.results.length) list.textContent = t('editor.searchEmpty');
            else appendSearchResults(result.results);
        }

        function updateSearchPanelTitle() {
            element('search-panel-title').textContent =
                t(searchTotal===1?'editor.searchResultOne':'editor.searchResultMany',{count:searchTotal,query:lastSearchQuery});
        }

        /** @param {import('../docs/editor-search.d.ts').SearchEntry[]} results */
        function appendSearchResults(results) {
            const current = lifetime.ticket(), generation = searchGeneration;
            const list = element('search-results-list');
            const existing = new Set([...list.querySelectorAll('[data-entry-id]')].map(row => Number(row.getAttribute('data-entry-id'))));
            results.forEach(result => {
                if (existing.has(result.id)) return;
                existing.add(result.id);
                const row = groupNode('div', 'search-result-item');
                row.setAttribute('role', 'button'); row.tabIndex = 0;
                row.dataset.entryId = String(result.id);
                row.onclick = () => { if (current() && generation === searchGeneration) void ports.navigateResult(result); };
                row.append(groupNode('div', 'sr-file', `${result.file_key} · ${result.unit_id}`),
                    groupNode('div', 'sr-src', (result.source_text || '').slice(0, 160)));
                if (result.target_text) row.append(groupNode('div', 'sr-tgt', '→ ' + result.target_text.slice(0, 160)));
                list.append(row);
            });
        }

        async function loadMoreSearchResults() {
            if (!lifetime.current()) return;
            if (searchLoading || searchPageError || !lastSearchQuery || searchOffset >= searchTotal) return;
            const current = lifetime.ticket();
            const generation = searchGeneration, offset = searchOffset;
            searchLoading = true;
            element('search-loading-indicator').style.display = 'block';
            const result = await ports.request(`/dialogue-search?q=${encodeURIComponent(lastSearchQuery)}&scope=${lastSearchScope}&limit=${searchLimit}&offset=${offset}&snapshot=${searchSnapshot}`);
            if (!current() || generation !== searchGeneration) return;
            element('search-loading-indicator').style.display = 'none';
            searchLoading = false;
            if (!result.success || !Array.isArray(result.results) || typeof result.total !== 'number') {
                searchPageError = true;
                toast(result.error || t('editor.searchPageFailed'), 'err');
                const list = element('search-results-list');
                list.querySelector('.query-retry')?.remove();
                const retry = groupNode('button', 'btn-editor query-retry', t('editor.workflowReload'));
                retry.onclick = () => runSearch(lastSearchQuery); list.append(retry);
                return;
            }
            document.querySelector('#search-results-list .query-retry')?.remove();
            searchTotal = result.total;
            searchOffset = result.results.length ? offset + result.results.length : searchTotal;
            appendSearchResults(result.results);
            updateSearchPanelTitle();
        }



        function closeSearch(keepCurrentView = false, keepInput = false) {
            if (!lifetime.current()) return;
            const restoreFocus = document.activeElement === element('clear-search-btn');
            ++searchGeneration;
            searchDebounceTimer?.(); searchDebounceTimer = null;
            searchLoading = false; searchQueuePending = false;
            lastSearchQuery = ''; searchOffset = 0; searchTotal = 0; searchSnapshot = null; searchPageError = false;
            element('search-loading-indicator').style.display = 'none';
            element('open-queue-btn').style.display = 'none';
            element('search-panel').style.display = 'none';
            element('clear-search-btn').style.display = 'none';
            if (!keepInput) input('search-input').value = '';
            if (restoreFocus) input('search-input').focus({preventScroll:true});
            if (keepCurrentView) return;
            ports.restoreView();
        }

        async function openSearchAsQueue() {
            if (!lifetime.current()) return;
            if (!lastSearchQuery || searchLoading || searchQueuePending) return;
            const current = lifetime.ticket();
            const generation = searchGeneration;
            searchQueuePending = true;
            const r = await ports.collectQueue(lastSearchQuery, lastSearchScope, () => current() && generation === searchGeneration);
            if (!current() || generation !== searchGeneration) return;
            searchQueuePending = false;
            if (!r.success || !Array.isArray(r.results) || !r.results.length) { toast(r.error || t('editor.searchQueueEmpty'), 'err'); return; }
            ports.activateQueue(r.results, lastSearchQuery);
        }



        function mount() {
            if (mounted) return; mounted = true; lifetime.own(() => {mounted = false;});
            const mine = input('editor-file-mine');
            mine.disabled = !ports.userId;
            const mineRow = mine.closest('.sn-filter-row');
            if (mineRow instanceof HTMLElement) mineRow.hidden = !ports.userId;
            element('af-available').textContent = t('editor.filtersAvailable', {count:ports.userId ? 7 : 6});
            lifetime.listen(input('char-limit-input'), 'change', () => void refreshCountBadges());
            lifetime.listen(element('adv-filter-panel'), 'change', () => { draftError = ''; _updateAdvFilterInfo(); });
            lifetime.listen(element('af-apply'), 'click', () => void applyAdvFilters());
            lifetime.listen(element('af-reset'), 'click', () => void clearAdvFilters());
            lifetime.listen(document, 'i18n:changed', () => {
                element('af-available').textContent = t('editor.filtersAvailable', {count:ports.userId ? 7 : 6});
                _populateEditedBySelect(); _updateAdvFilterInfo();
            });
            const panel = element('search-panel');
            lifetime.listen(panel, 'scroll', () => { if (panel.scrollTop + panel.clientHeight >= panel.scrollHeight - 150) void loadMoreSearchResults(); });
        }
        function invalidate() { ++searchGeneration; ++_advFilterRequest; ++countGeneration; countReads.clear(); countDebounceTimer?.(); countDebounceTimer = null; searchDebounceTimer?.(); searchDebounceTimer = null; searchLoading = false; searchQueuePending = false; }
        return Object.freeze({start: mount, input: onSearchInput, run: runSearch, close: closeSearch,
            loadMore: loadMoreSearchResults, hasMore: () => !!lastSearchQuery && !searchLoading && !searchPageError && searchOffset < searchTotal,
            queue: openSearchAsQueue, toggleFilters: toggleFilterPanel, clearFilters: clearAdvFilters,
            applyFilters: applyAdvFilters, refreshFilters: refreshAdvFilters, invalidateFilterCounts, populateUsers: _populateEditedBySelect,
            matches: _dlgMatchesAdvFilter, hasFilters: _hasAdvFilter,
            fileKeys: () => _advFilterFileKeys === null ? null : new Set(_advFilterFileKeys), updateInfo: _updateAdvFilterInfo,
            onPresenceChanged() {
                if (!lifetime.current()) return;
                updatePresenceCount();
                if (appliedFilters.beingEdited) { computeAdvFilterFileKeys(); ports.filterFiles(); _updateAdvFilterInfo(); }
            },
            suspend() { invalidate(); lifetime.suspend(); },
            resume() {
                lifetime.resume(); mount();
                if (_hasAdvFilter()) void refreshAdvFilters();
                updateFilterButton(); void refreshCountBadges();
                const query = input('search-input').value.trim();
                if (query.length >= 3) void runSearch(query);
            },
            dispose() { invalidate(); lifetime.dispose(); }});
    }
    const api = Object.freeze({create});
    if (typeof module !== 'undefined') module.exports = api;
    else Object.assign(root, {ScriptNekoEditorSearch: api});
})(globalThis);
