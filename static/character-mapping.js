/* Shared character-to-speaker connection view. Storage and project writes belong to its host. */
(() => {
    'use strict';
    const NS = 'http://www.w3.org/2000/svg';
    const KEY = 'wizard.characterMapping.';
    const fields = ['id', 'name', 'gender', 'desc', 'aliases', 'speakers', 'external_refs'];
    const normalName = value => value.normalize('NFKC').trim().replace(/\s+/gu, ' ').toLocaleLowerCase('en');
    const clone = value => structuredClone(value);

    // Scores describe name similarity, not a calibrated probability. Speaker labels
    // stay literal throughout: this normalization is used only to rank proposals.
    const matchName = value => normalName(value).normalize('NFD').replace(/(\p{Script=Latin})\p{M}+/gu, '$1').normalize('NFC').replace(/[^\p{L}\p{N}]+/gu, ' ').trim().replace(/\s+/gu, ' ');
    function editDistance(left, right, limit) {
        if (Math.abs(left.length - right.length) > limit) return limit + 1;
        let previous = Array.from({length: right.length + 1}, (_, index) => index <= limit ? index : Infinity), beforePrevious = null;
        for (let i = 1; i <= left.length; i++) {
            const current = Array(right.length + 1).fill(Infinity);
            current[0] = i <= limit ? i : Infinity;
            let minimum = current[0];
            // Only the bounded edit-distance band can still produce a match.
            for (let j = Math.max(1, i - limit); j <= Math.min(right.length, i + limit); j++) {
                current[j] = Math.min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + Number(left[i - 1] !== right[j - 1]));
                if (beforePrevious && i > 1 && j > 1 && left[i - 1] === right[j - 2] && left[i - 2] === right[j - 1]) current[j] = Math.min(current[j], beforePrevious[j - 2] + 1);
                minimum = Math.min(minimum, current[j]);
            }
            if (minimum > limit) return limit + 1;
            beforePrevious = previous; previous = current;
        }
        return previous[right.length];
    }
    function nameSimilarity(label, candidate) {
        if (label.literal === candidate.literal) return {score: 100, reason: 'exact'};
        if (label.simple === candidate.simple) return {score: 98, reason: 'exact'};
        if (label.signature === candidate.signature) return {score: 96, reason: 'nameParts'};
        if (label.tokens.every(token => token.length >= 3 && candidate.tokens.includes(token)) && label.tokens.length < candidate.tokens.length) return {score: 92, reason: 'nameParts'};
        const shortest = Math.min(label.simple.length, candidate.simple.length);
        if (shortest < 5 || label.simple[0] !== candidate.simple[0]) return null;
        const limit = shortest >= 10 ? 2 : 1;
        if (Math.abs(label.simple.length - candidate.simple.length) > limit) return null;
        // One insertion/deletion changes this histogram by 1, substitution by 2,
        // and transposition by 0. This lower bound prunes impossible matches
        // without changing which bounded spelling matches can be proposed.
        let difference = 0;
        for (const [letter, count] of label.letters) {
            difference += Math.abs(count - (candidate.letters.get(letter) || 0));
            if (difference > limit * 2) return null;
        }
        for (const [letter, count] of candidate.letters) if (!label.letters.has(letter)) {
            difference += count;
            if (difference > limit * 2) return null;
        }
        const distance = editDistance(label.simple, candidate.simple, limit);
        return distance <= limit ? {score: 92 - distance * 4, reason: 'spelling'} : null;
    }
    function nameParts(value) {
        const literal = normalName(value), simple = matchName(value), tokens = simple.split(' ').filter(Boolean);
        if (!simple) return null;
        const letters = new Map();
        for (const letter of simple) letters.set(letter, (letters.get(letter) || 0) + 1);
        return {literal, simple, tokens, signature: [...tokens].sort().join(' '), letters};
    }

    function mount(host, initial) {
        if (!(host instanceof HTMLElement)) throw new TypeError('Expected a character mapping host element');
        let options = {...initial}, characters = [], speakers = [], disabled = false, readOnly = false;
        let selectedCharacter = null, selectedSpeaker = null, characterQuery = '', speakerQuery = '';
        let characterPage = 0, speakerPage = 0;
        const pageSize = 100;
        let ownerIndex = new Map(), characterIndex = new Map(), linkCounts = new Map();
        let destroyed = false, frame = 0, autoProposals = null, proposalPage = 0, skippedProposals = 0;
        let generatingProposals = false, proposalGeneration = 0;
        const root = document.createElement('section');
        root.className = 'sn-character-mapping';
        const translate = (name, values = {}) => {
            const t = options.t || window.I18N?.t?.bind(window.I18N);
            return t ? t(KEY + name, values) : KEY + name;
        };
        const node = (tag, className, text) => {
            const element = document.createElement(tag);
            if (className) element.className = className;
            if (text !== undefined) element.textContent = text;
            return element;
        };
        const owners = name => ownerIndex.get(name) || [];
        const color = id => `var(--cm-color-${(characterIndex.get(id)?.index % 6) + 1})`;
        const value = () => characters.map(character => Object.fromEntries(fields.filter(field => field in character).map(field => [field, clone(character[field])])));
        const speakerName = speaker => speaker.name === '' ? translate('narrator') : speaker.name;
        const characterName = character => character.name.trim() ? character.name : translate('unnamedCharacter');
        const notify = () => { if (!disabled && !readOnly && typeof options.onChange === 'function') options.onChange(value()); };
        function indexCharacters() {
            ownerIndex = new Map(); characterIndex = new Map(); linkCounts = new Map();
            const labels = new Set(speakers.filter(speaker => speaker.name !== null).map(speaker => speaker.name));
            for (const [index, character] of characters.entries()) {
                characterIndex.set(character.id, {character, index});
                let count = 0;
                for (const name of new Set(character.speakers)) {
                    if (!ownerIndex.has(name)) ownerIndex.set(name, []);
                    ownerIndex.get(name).push(character);
                    if (labels.has(name)) count++;
                }
                linkCounts.set(character.id, count);
            }
        }

        const toolbar = node('div', 'sn-cm-toolbar');
        const summary = node('p', 'sn-cm-summary');
        const suggest = node('button', 'sn-cm-suggest');
        suggest.type = 'button';
        suggest.dataset.mappingAction = 'suggest';
        const automatic = node('button', 'sn-cm-suggest sn-cm-auto');
        automatic.type = 'button'; automatic.dataset.mappingAction = 'auto';
        const tools = node('div', 'sn-cm-tools');
        tools.append(automatic, suggest);
        toolbar.append(summary, tools);
        const instruction = node('p', 'sn-cm-instruction');
        const live = node('p', 'sn-cm-live');
        live.setAttribute('role', 'status');
        live.setAttribute('aria-live', 'polite');
        const board = node('div', 'sn-cm-board');
        const paths = document.createElementNS(NS, 'svg');
        paths.classList.add('sn-cm-threads');
        paths.setAttribute('aria-hidden', 'true');
        paths.setAttribute('focusable', 'false');
        const columns = ['characters', 'speakers'].map(kind => {
            const column = node('section', 'sn-cm-column');
            const heading = node('h4', 'sn-cm-column-heading');
            const label = node('label', 'sn-cm-search');
            const searchLabel = node('span', 'sn-cm-search-label');
            const input = node('input');
            input.type = 'search';
            input.autocomplete = 'off';
            input.dataset.mappingSearch = kind;
            label.append(searchLabel, input);
            const list = node('div', 'sn-cm-list');
            const pagination = node('div', 'sn-cm-pagination');
            const previous = node('button', '', '‹');
            previous.type = 'button'; previous.dataset.mappingAction = 'previous'; previous.dataset.mappingColumn = kind;
            const range = node('span', 'sn-cm-page-range');
            const next = node('button', '', '›');
            next.type = 'button'; next.dataset.mappingAction = 'next'; next.dataset.mappingColumn = kind;
            pagination.append(previous, range, next);
            column.append(heading, label, list, pagination);
            board.append(column);
            return {column, heading, searchLabel, input, list, pagination, previous, range, next};
        });
        board.append(paths);
        const review = node('section', 'sn-cm-review');
        review.hidden = true;
        review.setAttribute('role', 'region');
        const reviewTitle = node('h4', 'sn-cm-review-title');
        const reviewHint = node('p', 'sn-cm-review-hint');
        const reviewSummary = node('p', 'sn-cm-review-summary');
        const reviewList = node('div', 'sn-cm-review-list');
        const reviewPagination = node('div', 'sn-cm-pagination');
        const reviewPrevious = node('button', '', '‹');
        reviewPrevious.type = 'button'; reviewPrevious.dataset.mappingAction = 'proposalPrevious';
        const reviewRange = node('span', 'sn-cm-page-range');
        const reviewNext = node('button', '', '›');
        reviewNext.type = 'button'; reviewNext.dataset.mappingAction = 'proposalNext';
        reviewPagination.append(reviewPrevious, reviewRange, reviewNext);
        const reviewActions = node('div', 'sn-cm-review-actions');
        const applyProposals = node('button', 'sn-cm-suggest sn-cm-review-apply');
        applyProposals.type = 'button'; applyProposals.dataset.mappingAction = 'applyProposals';
        const cancelProposals = node('button', 'sn-cm-suggest');
        cancelProposals.type = 'button'; cancelProposals.dataset.mappingAction = 'cancelProposals';
        reviewActions.append(applyProposals, cancelProposals);
        review.append(reviewTitle, reviewHint, reviewSummary, reviewList, reviewPagination, reviewActions);
        root.append(toolbar, instruction, review, board, live);
        host.append(root);

        function port(parent, className) {
            const dot = node('span', 'sn-cm-port ' + className);
            dot.setAttribute('aria-hidden', 'true');
            parent.append(dot);
        }
        function portrait(character) {
            const avatar = node('span', 'sn-cm-avatar');
            avatar.setAttribute('aria-hidden', 'true');
            avatar.textContent = Array.from(character.name.trim())[0] || '?';
            if (typeof character.portraitUrl === 'string') {
                try {
                    const url = new URL(character.portraitUrl, location.href);
                    if (url.origin === location.origin && ['http:', 'https:'].includes(url.protocol) && !url.username && !url.password) {
                        const image = node('img');
                        image.alt = '';
                        image.loading = 'lazy';
                        image.src = url.href;
                        image.addEventListener('error', () => image.remove(), {once: true});
                        avatar.append(image);
                    }
                } catch (_) { /* Invalid or external image URLs use the initials. */ }
            }
            return avatar;
        }
        function characterRow(character) {
            const button = node('button', 'sn-cm-character');
            button.type = 'button';
            button.dataset.characterId = character.id;
            button.dataset.mappingAction = 'character';
            button.style.setProperty('--cm-connection', color(character.id));
            const copy = node('span', 'sn-cm-character-copy');
            copy.append(node('strong', '', characterName(character)));
            const count = linkCounts.get(character.id) || 0;
            copy.append(node('small', 'sn-cm-count', translate('characterLinks', {count})));
            const aliases = (character.aliases || []).filter(alias => typeof alias === 'string' && alias.trim());
            if (aliases.length) copy.append(node('small', 'sn-cm-aliases', aliases.join(' · ')));
            button.append(portrait(character), copy);
            port(button, 'sn-cm-port-character');
            button.setAttribute('aria-label', translate('selectCharacter', {name: characterName(character)}));
            return button;
        }
        function speakerRow(speaker, index) {
            const row = node('div', 'sn-cm-speaker');
            row.dataset.speakerIndex = String(index);
            if (speaker.name === '') row.classList.add('sn-cm-narrator');
            const button = node('button', 'sn-cm-speaker-connect');
            button.type = 'button';
            button.dataset.mappingAction = 'speaker';
            button.dataset.speakerIndex = String(index);
            const copy = node('span', 'sn-cm-speaker-copy');
            copy.append(node('strong', '', speakerName(speaker)));
            copy.append(node('small', 'sn-cm-count', translate('dialogueCount', {count: speaker.count})));
            const sample = speaker.samples.find(sample => typeof sample === 'string' && sample.length);
            if (sample) copy.append(node('span', 'sn-cm-sample', sample));
            const assignment = node('span', 'sn-cm-assignment');
            copy.append(assignment);
            button.append(copy);
            port(button, 'sn-cm-port-speaker');
            button.setAttribute('aria-label', translate('selectSpeaker', {name: speakerName(speaker)}));
            const unlink = node('button', 'sn-cm-unlink', '×');
            unlink.type = 'button';
            unlink.dataset.mappingAction = 'unlink';
            unlink.dataset.speakerIndex = String(index);
            unlink.title = translate('unlinkSpeaker', {name: speakerName(speaker)});
            unlink.setAttribute('aria-label', unlink.title);
            row.append(button, unlink);
            return row;
        }
        function visible(query, values) { return !query || values.some(value => normalName(value).includes(query)); }
        function pageColumn(column, total, page) {
            column.total = total;
            column.pagination.hidden = total <= pageSize;
            column.previous.disabled = disabled || page === 0;
            column.next.disabled = disabled || (page + 1) * pageSize >= total;
            column.range.textContent = translate('pageRange', {start: Math.min(total, page * pageSize + 1), end: Math.min(total, (page + 1) * pageSize), total});
        }
        function renderLists() {
            columns[0].list.replaceChildren();
            columns[1].list.replaceChildren();
            const visibleCharacters = characters.filter(character => visible(characterQuery, [character.name, ...(character.aliases || [])]));
            characterPage = Math.min(characterPage, Math.max(0, Math.ceil(visibleCharacters.length / pageSize) - 1));
            for (const character of visibleCharacters.slice(characterPage * pageSize, (characterPage + 1) * pageSize)) columns[0].list.append(characterRow(character));
            if (!visibleCharacters.length) columns[0].list.append(node('p', 'sn-cm-empty', translate(characters.length ? 'noSearchResults' : 'noCharacters')));
            const visibleSpeakers = speakers.map((speaker, index) => ({speaker, index})).filter(({speaker}) => speaker.name !== null && visible(speakerQuery, [speakerName(speaker)]));
            speakerPage = Math.min(speakerPage, Math.max(0, Math.ceil(visibleSpeakers.length / pageSize) - 1));
            for (const {speaker, index} of visibleSpeakers.slice(speakerPage * pageSize, (speakerPage + 1) * pageSize)) {
                columns[1].list.append(speakerRow(speaker, index));
            }
            if (!visibleSpeakers.length) columns[1].list.append(node('p', 'sn-cm-empty', translate(speakers.some(speaker => speaker.name !== null) ? 'noSearchResults' : 'noSpeakers')));
            const unknown = speakers.filter(speaker => speaker.name === null).reduce((sum, speaker) => sum + speaker.count, 0);
            if (unknown) columns[1].list.append(node('p', 'sn-cm-unknown', translate('unknownSpeakers', {count: unknown})));
            pageColumn(columns[0], visibleCharacters.length, characterPage);
            pageColumn(columns[1], visibleSpeakers.length, speakerPage);
            paintState();
        }
        function paintState() {
            const assignable = speakers.filter(speaker => speaker.name !== null);
            const linked = assignable.filter(speaker => owners(speaker.name).length === 1).length;
            summary.textContent = translate('linkedCount', {linked, total: assignable.length});
            const selected = characters.find(character => character.id === selectedCharacter);
            const waitingSpeaker = speakers.find(speaker => speaker.name === selectedSpeaker);
            instruction.textContent = selected ? translate('selectedCharacter', {name: characterName(selected)}) : waitingSpeaker && selectedSpeaker !== null ? translate('selectedSpeaker', {name: speakerName(waitingSpeaker)}) : translate('connectHint');
            suggest.disabled = disabled || readOnly || !characters.length || !assignable.some(speaker => speaker.name !== '' && !owners(speaker.name).length);
            automatic.disabled = suggest.disabled || generatingProposals;
            paintReviewState();
            for (const [index, column] of columns.entries()) {
                const page = index === 0 ? characterPage : speakerPage;
                column.previous.disabled = disabled || page === 0;
                column.next.disabled = disabled || (page + 1) * pageSize >= column.total;
            }
            for (const button of columns[0].list.querySelectorAll('[data-character-id]')) {
                button.disabled = disabled || readOnly;
                button.setAttribute('aria-pressed', String(button.dataset.characterId === selectedCharacter));
                const count = linkCounts.get(button.dataset.characterId) || 0;
                button.querySelector('.sn-cm-count').textContent = translate('characterLinks', {count});
            }
            for (const row of columns[1].list.querySelectorAll('.sn-cm-speaker')) {
                const speaker = speakers[Number(row.dataset.speakerIndex)];
                const assigned = owners(speaker.name);
                const button = row.querySelector('.sn-cm-speaker-connect');
                button.disabled = disabled || readOnly;
                button.setAttribute('aria-pressed', String(selectedSpeaker !== null && speaker.name === selectedSpeaker));
                row.classList.toggle('sn-cm-linked', assigned.length === 1);
                row.classList.toggle('sn-cm-conflict', assigned.length > 1);
                row.style.setProperty('--cm-connection', assigned.length ? color(assigned[0].id) : 'var(--cm-line-idle)');
                const assignment = row.querySelector('.sn-cm-assignment');
                assignment.textContent = assigned.length > 1 ? translate('conflictingLink') : assigned.length ? characterName(assigned[0]) : translate('unlinked');
                row.querySelector('.sn-cm-unlink').disabled = disabled || readOnly || !assigned.length;
                row.querySelector('.sn-cm-unlink').hidden = !assigned.length;
            }
            scheduleThreads();
        }
        function connect(name, id) {
            if (disabled || readOnly || !characters.some(character => character.id === id) || !speakers.some(speaker => speaker.name === name)) return;
            clearProposals();
            for (const character of owners(name)) character.speakers = character.speakers.filter(speaker => speaker !== name);
            characterIndex.get(id).character.speakers.push(name);
            indexCharacters();
            selectedSpeaker = null;
            paintState();
            live.textContent = translate('connected', {speaker: speakerName(speakers.find(speaker => speaker.name === name)), character: characterName(characters.find(character => character.id === id))});
            notify();
        }
        function matchNames() {
            if (disabled || readOnly) return;
            clearProposals();
            const names = new Map();
            for (const character of characters) for (const name of [character.name, ...(character.aliases || [])]) {
                const normalized = normalName(name);
                if (!normalized) continue;
                if (!names.has(normalized)) names.set(normalized, new Set());
                names.get(normalized).add(character.id);
            }
            let count = 0;
            for (const speaker of speakers) {
                if (speaker.name === null || speaker.name === '' || owners(speaker.name).length) continue;
                const candidates = names.get(normalName(speaker.name));
                if (candidates?.size !== 1) continue;
                characterIndex.get([...candidates][0]).character.speakers.push(speaker.name);
                count++;
            }
            indexCharacters();
            paintState();
            live.textContent = translate('matchedNames', {count});
            if (count) notify();
        }
        function clearProposals() {
            proposalGeneration++; generatingProposals = false; review.removeAttribute('aria-busy');
            autoProposals = null; proposalPage = 0; review.hidden = true; reviewList.replaceChildren();
            automatic.disabled = suggest.disabled;
        }
        async function proposeAutomatically() {
            if (disabled || readOnly) return;
            const generation = ++proposalGeneration;
            const available = speakers.filter(speaker => typeof speaker.name === 'string' && speaker.name !== '' && !owners(speaker.name).length);
            autoProposals = []; proposalPage = 0; generatingProposals = true;
            review.setAttribute('aria-busy', 'true');
            renderReview(); paintState(); live.textContent = translate('autoWorking');
            const proposals = [];
            const indexes = {literal: new Map(), simple: new Map(), signature: new Map(), token: new Map(), spelling: new Map()};
            const indexed = (index, key, entry) => {
                if (!index.has(key)) index.set(key, new Set());
                index.get(key).add(entry);
            };
            const candidatesFor = label => {
                const solid = new Set();
                for (const kind of ['literal', 'simple', 'signature']) for (const entry of indexes[kind].get(label[kind]) || []) solid.add(entry);
                const candidates = new Set(solid);
                if (label.tokens.every(token => token.length >= 3)) {
                    const groups = label.tokens.map(token => indexes.token.get(token));
                    if (groups.every(Boolean)) {
                        groups.sort((left, right) => left.size - right.size);
                        for (const entry of groups[0]) if (groups.every(group => group.has(entry))) candidates.add(entry);
                    }
                }
                // A full name scores at least 96. Spelling matches score at most
                // 88, so they cannot cross the required eight-point margin.
                if (!solid.size && label.simple.length >= 5) for (let length = label.simple.length - 2; length <= label.simple.length + 2; length++) {
                    for (const entry of indexes.spelling.get(label.simple[0] + ':' + length) || []) candidates.add(entry);
                }
                return candidates;
            };
            let started = performance.now(), iterations = 0;
            const stillCurrent = () => !destroyed && !disabled && !readOnly && proposalGeneration === generation;
            // Yield before computation so the progress state and cancellation are painted.
            await new Promise(resolve => setTimeout(resolve, 0));
            if (!stillCurrent()) return;
            for (const character of characters) {
                const entry = {id: character.id, names: []};
                for (const value of [character.name, ...(character.aliases || [])]) {
                    const parts = nameParts(value);
                    if (parts) {
                        entry.names.push(parts);
                        for (const kind of ['literal', 'simple', 'signature']) indexed(indexes[kind], parts[kind], entry);
                        for (const token of parts.tokens) indexed(indexes.token, token, entry);
                        if (parts.simple.length >= 5) indexed(indexes.spelling, parts.simple[0] + ':' + parts.simple.length, entry);
                    }
                    if (++iterations % 32 === 0 && performance.now() - started >= 8) {
                        await new Promise(resolve => setTimeout(resolve, 0));
                        if (!stillCurrent()) return;
                        started = performance.now();
                    }
                }
            }
            for (const speaker of available) {
                if (++iterations % 32 === 0 && performance.now() - started >= 8) {
                    await new Promise(resolve => setTimeout(resolve, 0));
                    if (!stillCurrent()) return;
                    started = performance.now();
                }
                const label = nameParts(speaker.name);
                if (!label) continue;
                const candidates = [];
                for (const character of candidatesFor(label)) {
                    let best = null;
                    for (const candidate of character.names) {
                        const similarity = nameSimilarity(label, candidate);
                        if (similarity && (!best || similarity.score > best.score)) best = similarity;
                        if ((++iterations % 32 === 0 || label.simple.length > 128 || candidate.simple.length > 128) && performance.now() - started >= 8) {
                            await new Promise(resolve => setTimeout(resolve, 0));
                            if (!stillCurrent()) return;
                            started = performance.now();
                        }
                        if (best?.score === 100) break;
                    }
                    if (best) candidates.push({id: character.id, ...best});
                }
                candidates.sort((left, right) => right.score - left.score || left.id.localeCompare(right.id));
                const best = candidates[0];
                // Similar candidates need a human choice; array order must never break a tie.
                if (!best || best.score < 84 || (candidates[1] && best.score - candidates[1].score < 8)) continue;
                proposals.push({speaker: speaker.name, characterId: best.id, score: best.score, reason: best.reason, selected: true});
            }
            if (!stillCurrent()) return;
            autoProposals = proposals; generatingProposals = false; review.removeAttribute('aria-busy');
            skippedProposals = available.length - autoProposals.length;
            renderReview(); paintState();
            live.textContent = translate('autoSummary', {count: autoProposals.length, skipped: skippedProposals});
        }
        function paintReviewState() {
            if (!autoProposals) return;
            const selected = autoProposals.filter(proposal => proposal.selected).length;
            applyProposals.textContent = translate('autoApply', {count: selected});
            applyProposals.disabled = disabled || readOnly || generatingProposals || !selected;
            cancelProposals.disabled = disabled || readOnly;
            reviewPrevious.disabled = disabled || proposalPage === 0;
            reviewNext.disabled = disabled || (proposalPage + 1) * pageSize >= autoProposals.length;
            for (const input of reviewList.querySelectorAll('input')) input.disabled = disabled || readOnly;
        }
        function renderReview() {
            if (!autoProposals) return;
            review.hidden = false;
            review.setAttribute('aria-label', translate('autoTitle'));
            reviewTitle.textContent = translate('autoTitle');
            reviewHint.textContent = translate('autoHint');
            reviewSummary.textContent = generatingProposals ? translate('autoWorking') : translate('autoSummary', {count: autoProposals.length, skipped: skippedProposals});
            reviewList.replaceChildren();
            for (const [index, proposal] of autoProposals.slice(proposalPage * pageSize, (proposalPage + 1) * pageSize).entries()) {
                const character = characterIndex.get(proposal.characterId)?.character;
                const row = node('label', 'sn-cm-proposal');
                const checkbox = node('input'); checkbox.type = 'checkbox'; checkbox.checked = proposal.selected;
                checkbox.dataset.mappingProposal = String(proposalPage * pageSize + index);
                checkbox.setAttribute('aria-label', translate('autoSelect', {speaker: proposal.speaker, character: characterName(character)}));
                const copy = node('span', 'sn-cm-proposal-copy');
                copy.append(node('strong', '', proposal.speaker + ' → ' + characterName(character)));
                copy.append(node('small', '', translate('autoReason.' + proposal.reason)));
                row.append(checkbox, copy, node('span', 'sn-cm-confidence', translate('autoConfidence', {score: proposal.score})));
                reviewList.append(row);
            }
            if (!autoProposals.length && !generatingProposals) reviewList.append(node('p', 'sn-cm-empty', translate('autoNoMatches')));
            reviewPagination.hidden = autoProposals.length <= pageSize;
            reviewRange.textContent = translate('pageRange', {start: Math.min(autoProposals.length, proposalPage * pageSize + 1), end: Math.min(autoProposals.length, (proposalPage + 1) * pageSize), total: autoProposals.length});
            reviewPrevious.setAttribute('aria-label', translate('autoPrevious'));
            reviewNext.setAttribute('aria-label', translate('autoNext'));
            cancelProposals.textContent = translate('autoCancel');
            paintReviewState();
        }
        function applyAutomaticProposals() {
            if (disabled || readOnly || generatingProposals || !autoProposals) return;
            let count = 0;
            const labels = new Set(speakers.map(speaker => speaker.name));
            for (const proposal of autoProposals) {
                if (!proposal.selected || owners(proposal.speaker).length) continue;
                const character = characterIndex.get(proposal.characterId)?.character;
                if (!character || !labels.has(proposal.speaker)) continue;
                character.speakers.push(proposal.speaker); count++;
            }
            clearProposals(); indexCharacters(); paintState();
            live.textContent = translate('autoApplied', {count});
            if (count) notify();
        }
        function clicked(event) {
            const button = event.target.closest('[data-mapping-action]');
            if (!button || !root.contains(button) || disabled || button.disabled) return;
            if (['previous', 'next'].includes(button.dataset.mappingAction)) {
                const delta = button.dataset.mappingAction === 'next' ? 1 : -1;
                const column = button.dataset.mappingColumn === 'characters' ? 0 : 1;
                if (column === 0) characterPage += delta; else speakerPage += delta;
                columns[column].list.scrollTop = 0;
                return renderLists();
            }
            if (readOnly) return;
            if (button.dataset.mappingAction === 'auto') return proposeAutomatically();
            if (button.dataset.mappingAction === 'applyProposals') return applyAutomaticProposals();
            if (button.dataset.mappingAction === 'cancelProposals') return clearProposals();
            if (['proposalPrevious', 'proposalNext'].includes(button.dataset.mappingAction)) {
                proposalPage += button.dataset.mappingAction === 'proposalNext' ? 1 : -1;
                reviewList.scrollTop = 0;
                return renderReview();
            }
            if (button.dataset.mappingAction === 'suggest') return matchNames();
            if (button.dataset.mappingAction === 'character') {
                const id = button.dataset.characterId;
                if (selectedSpeaker !== null) connect(selectedSpeaker, id);
                selectedCharacter = selectedCharacter === id ? null : id;
                return paintState();
            }
            const speaker = speakers[Number(button.dataset.speakerIndex)];
            if (button.dataset.mappingAction === 'speaker') {
                if (selectedCharacter) connect(speaker.name, selectedCharacter);
                else { selectedSpeaker = selectedSpeaker === speaker.name ? null : speaker.name; paintState(); }
            } else if (button.dataset.mappingAction === 'unlink') {
                clearProposals();
                for (const character of owners(speaker.name)) character.speakers = character.speakers.filter(name => name !== speaker.name);
                indexCharacters();
                paintState();
                live.textContent = translate('disconnected', {name: speakerName(speaker)});
                notify();
            }
        }
        function searched(event) {
            if (event.target.dataset.mappingProposal !== undefined) {
                if (disabled || readOnly || !autoProposals) return;
                const proposal = autoProposals[Number(event.target.dataset.mappingProposal)];
                if (proposal) { proposal.selected = event.target.checked; paintReviewState(); }
                return;
            }
            if (disabled || !event.target.dataset.mappingSearch) return;
            if (event.target.dataset.mappingSearch === 'characters') { characterQuery = normalName(event.target.value); characterPage = 0; }
            else { speakerQuery = normalName(event.target.value); speakerPage = 0; }
            renderLists();
        }
        function scheduleThreads() {
            if (destroyed || frame) return;
            frame = requestAnimationFrame(drawThreads);
        }
        function drawThreads() {
            frame = 0;
            if (destroyed) return;
            paths.replaceChildren();
            const bounds = board.getBoundingClientRect();
            paths.setAttribute('viewBox', `0 0 ${Math.max(1, bounds.width)} ${Math.max(1, bounds.height)}`);
            if (!bounds.width || !bounds.height) return;
            const clipped = (point, list) => { const box = list.getBoundingClientRect(); return point.y >= box.top && point.y <= box.bottom; };
            const endpoints = new Map();
            for (const button of columns[0].list.querySelectorAll('[data-character-id]')) {
                const point = button.querySelector('.sn-cm-port').getBoundingClientRect();
                const endpoint = {x: point.left + point.width / 2, y: point.top + point.height / 2};
                if (clipped(endpoint, columns[0].list)) endpoints.set(button.dataset.characterId, endpoint);
            }
            for (const row of columns[1].list.querySelectorAll('.sn-cm-speaker')) {
                const speaker = speakers[Number(row.dataset.speakerIndex)];
                const point = row.querySelector('.sn-cm-port').getBoundingClientRect();
                const end = {x: point.left + point.width / 2, y: point.top + point.height / 2};
                if (!clipped(end, columns[1].list)) continue;
                for (const character of owners(speaker.name)) {
                    const start = endpoints.get(character.id);
                    if (!start) continue;
                    const bend = Math.max(12, (end.x - start.x) * .5);
                    const path = document.createElementNS(NS, 'path');
                    path.setAttribute('d', `M ${start.x - bounds.left} ${start.y - bounds.top} C ${start.x - bounds.left + bend} ${start.y - bounds.top}, ${end.x - bounds.left - bend} ${end.y - bounds.top}, ${end.x - bounds.left} ${end.y - bounds.top}`);
                    path.setAttribute('fill', 'none');
                    path.style.stroke = color(character.id);
                    paths.append(path);
                }
            }
        }
        function relabel() {
            suggest.textContent = translate('matchNames');
            automatic.textContent = translate('autoMatch');
            for (const [index, kind] of ['characters', 'speakers'].entries()) {
                columns[index].heading.textContent = translate(kind + 'Title');
                columns[index].searchLabel.textContent = translate('search' + kind[0].toUpperCase() + kind.slice(1));
                columns[index].input.placeholder = columns[index].searchLabel.textContent;
                for (const direction of ['previous', 'next']) {
                    columns[index][direction].setAttribute('aria-label', translate(direction + kind[0].toUpperCase() + kind.slice(1)));
                }
            }
            renderLists();
            renderReview();
        }
        function update(next = {}) {
            if (destroyed) return;
            let nextCharacters = characters, nextSpeakers = speakers;
            if ('characters' in next) {
                if (!Array.isArray(next.characters) || next.characters.some(character => !character || typeof character.id !== 'string' || typeof character.name !== 'string' || !Array.isArray(character.speakers) || character.speakers.some(name => typeof name !== 'string') || (character.aliases !== undefined && (!Array.isArray(character.aliases) || character.aliases.some(name => typeof name !== 'string')))) || new Set(next.characters.map(character => character.id)).size !== next.characters.length) throw new TypeError('Expected canonical characters with unique IDs and string speaker bindings');
                nextCharacters = clone(next.characters);
            }
            if ('speakers' in next) {
                if (!Array.isArray(next.speakers) || next.speakers.some(speaker => !speaker || (speaker.name !== null && typeof speaker.name !== 'string') || !Number.isSafeInteger(speaker.count) || speaker.count < 0) || new Set(next.speakers.map(speaker => speaker.name)).size !== next.speakers.length) throw new TypeError('Expected unique speaker labels and non-negative dialogue counts');
                nextSpeakers = next.speakers.map(speaker => ({...clone(speaker), samples: Array.isArray(speaker.samples) ? speaker.samples.filter(sample => typeof sample === 'string') : []}));
            }
            options = {...options, ...next};
            if ('characters' in next || 'speakers' in next || options.readOnly === true || (options.disabled === true && generatingProposals)) clearProposals();
            characters = nextCharacters; speakers = nextSpeakers;
            if (!characters.some(character => character.id === selectedCharacter)) selectedCharacter = null;
            if (!speakers.some(speaker => speaker.name === selectedSpeaker)) selectedSpeaker = null;
            disabled = options.disabled === true;
            readOnly = options.readOnly === true;
            if (readOnly) { selectedCharacter = null; selectedSpeaker = null; }
            for (const column of columns) column.input.disabled = disabled;
            if ('characters' in next || 'speakers' in next || 't' in next) { indexCharacters(); relabel(); }
            else {
                paintState();
            }
        }
        try { update(initial); }
        catch (error) { cancelAnimationFrame(frame); root.remove(); throw error; }
        root.addEventListener('click', clicked);
        root.addEventListener('input', searched);
        root.addEventListener('scroll', scheduleThreads, true);
        root.addEventListener('load', scheduleThreads, true);
        window.addEventListener('resize', scheduleThreads);
        document.addEventListener('i18n:changed', relabel);
        const observer = typeof ResizeObserver === 'function' ? new ResizeObserver(scheduleThreads) : null;
        observer?.observe(board);
        return Object.freeze({
            update,
            getValue: value,
            destroy() {
                if (destroyed) return;
                destroyed = true;
                clearProposals();
                cancelAnimationFrame(frame);
                observer?.disconnect();
                root.removeEventListener('click', clicked);
                root.removeEventListener('input', searched);
                root.removeEventListener('scroll', scheduleThreads, true);
                root.removeEventListener('load', scheduleThreads, true);
                window.removeEventListener('resize', scheduleThreads);
                document.removeEventListener('i18n:changed', relabel);
                root.remove();
            },
        });
    }
    window.ScriptNekoCharacterMapping = Object.freeze({mount});
})();
