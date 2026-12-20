/* One browser-local hook connection and matcher. Canonical navigation belongs to composition. */
(function(root) {
    'use strict';
    /** @typedef {import('../docs/editor-hook.d.ts').HookEntry} Entry */
    /** @typedef {{n:string,a:string}} Form */
    /** @typedef {Readonly<Entry & {_forms:readonly Readonly<Form>[]}>} IndexedEntry */
    /** @typedef {{norm:string,ascii:string}} History */
    /** @typedef {{q:string,len:number,base:Int32Array,buckets:number[],work:Int32Array}} Query */
    /** @param {import('../docs/editor-hook.d.ts').HookPorts} ports */
    function create(ports) {
        const {document,readPreference:lsGet,writePreference:lsSet,t,toast}=ports;
        const lifetime=ports.createLifetime();
        const HOOK_LOOKBACK=6;
        const MAX_RECONNECT_ATTEMPTS=3;
        /** @type {WebSocket|null} */ let hookWS=null;
        /** @type {(() => void)|null} */ let connection=null;
        /** @type {(() => void)|null} */ let reconnectTimer=null;
        /** @type {(() => void)|null} */ let refreshTimer=null;
        /** @type {(() => void)|null} */ let messageTimer=null;
        let hookEnabled=false, reconnectDelay=1000, reconnectAttempts=0, intentVersion=0, indexGeneration=0, messageVersion=0;
        let hookMatchSource=true,hookMatchTarget=true,indexLoading=false,formsReady=false;
        /** @type {string|null} */ let waitingText=null;
        /** @type {string|null} */ let lastRawText=null;
        let lastRawTime=0,hookLastMatchedIndex=-1;
        /** @type {History[]} */ let hookHistory=[];
        /** @type {readonly IndexedEntry[]} */ let hookIndex=[];
        /** @type {Map<string,number[]>} */ let hookExactMap=new Map(),hookAsciiMap=new Map();
        /** @type {{rawText:string,version:number}|null} */ let pendingMessage=null;
        /** @type {object|null} */ let processing=null;
        let started=false,disposed=false;
        /** @type {{state:'connected'|'connecting'|'error'|'disconnected';key:string}} */ let connectionStatus={state:'disconnected',key:'hook.statusDisconnected'};
        /** @type {{status:'exact'|'fuzzy'|'none';similarity:number}|null} */ let matchDiagnostic=null;
        /** @param {string} id */ const element=id=>document.getElementById(id);
        /** @param {string} id */ const input=id=>/** @type {HTMLInputElement} */(element(id));

        function resetMatches() {
            hookHistory=[];hookLastMatchedIndex=-1;lastRawText=null;lastRawTime=0;
        }
        /** @param {Readonly<{preserveText?:boolean}>} [options] */
        function clearIndex({preserveText=false}={}) {
            // A transport reconnect needs a fresh authorized index, but the
            // current native text still belongs to this active editor lifetime.
            // Suspension, disable and disposal always drop it.
            const preserve=preserveText&&lifetime.current()&&hookEnabled;
            const waiting=preserve?(waitingText??pendingMessage?.rawText??null):null;
            ++indexGeneration;++messageVersion;
            refreshTimer?.();messageTimer?.();refreshTimer=messageTimer=null;
            pendingMessage=null;indexLoading=preserve;waitingText=waiting;
            // Every index invalidation cancels that navigation, including sync.
            // Its eventual finally cannot clear a newer job (identity checked).
            processing=null;
            hookIndex=[];hookExactMap=new Map();hookAsciiMap=new Map();formsReady=false;
            resetMatches();
        }
        /** @param {unknown} row @returns {row is Entry} */
        function validEntry(row) {
            if(!row||typeof row!=='object')return false;
            const value=/** @type {Record<string,unknown>} */(row);
            return Number.isSafeInteger(value.id)&&Number(value.id)>0&&
                typeof value.file_key==='string'&&!!value.file_key&&typeof value.document_id==='string'&&!!value.document_id&&
                Number.isSafeInteger(value.unit_order)&&
                ['source_text','target_text'].every(key=>value[key]===null||typeof value[key]==='string');
        }
        /** @param {Readonly<Entry>} row @returns {Readonly<Entry>} */
        function entrySnapshot(row) {
            return Object.freeze({id:row.id,document_id:row.document_id,file_key:row.file_key,
                unit_order:row.unit_order,source_text:row.source_text,target_text:row.target_text});
        }
        /** @param {Readonly<Entry>} row @returns {IndexedEntry} */
        function indexed(row) {
            return Object.freeze({...entrySnapshot(row),_forms:Object.freeze(hookEntryForms(row).map(form=>Object.freeze(form)))});
        }
        /** @param {boolean} [preserveWaiting] */
        async function loadIndex(preserveWaiting=false) {
            const waiting=preserveWaiting?waitingText:null;
            clearIndex();
            if(!lifetime.current()||!hookEnabled)return;
            indexLoading=true;waitingText=waiting;
            const generation=indexGeneration,alive=lifetime.ticket();
            const current=()=>alive()&&hookEnabled&&generation===indexGeneration;
            try {
                const result=await ports.readIndex(current);
                if(!current())return;
                if(!result.success)throw new Error(result.error||t('hook.indexUnavailable'));
                if(!Array.isArray(result.entries)||!result.entries.every(validEntry)||
                    new Set(result.entries.map(row=>row.id)).size!==result.entries.length)throw new Error(t('hook.invalidIndex'));
                hookIndex=Object.freeze(result.entries.map(indexed));
                formsReady=false;indexLoading=false;resetMatches();
                const latest=waitingText;waitingText=null;
                if(latest!==null)queueText(latest);
            } catch(error) {
                if(current()) {
                    indexLoading=false;waitingText=null;
                    toast(error instanceof Error?error.message:t('hook.indexUnavailable'),'err');
                }
            }
        }
        function refreshIndex() {
            const waiting=indexLoading?waitingText:pendingMessage?.rawText??null;
            clearIndex();
            if(lifetime.current()&&hookEnabled) {
                indexLoading=true;waitingText=waiting;
                refreshTimer=lifetime.timeout(()=>{refreshTimer=null;void loadIndex(true);},150);
            }
        }
        function loadMatchFields() {
            hookMatchSource=lsGet('hook_match_source')!=='0';hookMatchTarget=lsGet('hook_match_target')!=='0';
            input('hook-match-source').checked=hookMatchSource;input('hook-match-target').checked=hookMatchTarget;
        }
        function settings() {
            if(!lifetime.current())return;
            input('hook-host').value=lsGet('hook_host')||'127.0.0.1';input('hook-port').value=lsGet('hook_port')||'2333';
            input('hook-enabled-toggle').checked=hookEnabled;loadMatchFields();
        }
        /** @param {'source'|'target'} field @param {boolean} on */
        function matchField(field,on) {
            if(!lifetime.current())return;
            if(field==='source')hookMatchSource=on;else hookMatchTarget=on;
            if(!hookMatchSource&&!hookMatchTarget) {
                if(field==='source')hookMatchTarget=true;else hookMatchSource=true;
            }
            lsSet('hook_match_source',hookMatchSource?'1':'0');lsSet('hook_match_target',hookMatchTarget?'1':'0');
            input('hook-match-source').checked=hookMatchSource;input('hook-match-target').checked=hookMatchTarget;
            ++messageVersion;processing=null;messageTimer?.();messageTimer=null;pendingMessage=null;waitingText=null;
            hookIndex=Object.freeze(hookIndex.map(indexed));
            formsReady=false;hookExactMap=new Map();hookAsciiMap=new Map();resetMatches();
        }
        /** @param {'connected'|'connecting'|'error'|'disconnected'} state @param {string} key */
        function status(state,key) {
            if(!lifetime.current())return;
            connectionStatus={state,key};
            const dot=element('hook-status-dot'),label=element('hook-status-text'),toolbarDot=element('hook-toolbar-dot'),toolbarText=element('hook-toolbar-text');
            if(dot)dot.className='hook-status-dot '+state;
            if(toolbarDot)toolbarDot.className='hook-badge-dot '+(hookEnabled?state:'');
            if(label)label.textContent=t(key);
            if(toolbarText)toolbarText.textContent=hookEnabled?({
                connected:t('hook.statusConnected'),connecting:t('hook.statusConnecting'),
                error:t('hook.badgeError'),disconnected:t('hook.badgeOff')
            }[state]):t('hook.badgeOff');
        }
        function scheduleReconnect() {
            reconnectTimer?.();reconnectTimer=null;
            if(!lifetime.current()||!hookEnabled)return;
            if(reconnectAttempts>=MAX_RECONNECT_ATTEMPTS){status('error','hook.statusError');return;}
            ++reconnectAttempts;
            reconnectTimer=lifetime.timeout(()=>{reconnectTimer=null;connect();},reconnectDelay);
            reconnectDelay=Math.min(reconnectDelay*1.6,15000);
        }
        function connect() {
            if(!lifetime.current()||!hookEnabled||hookWS)return;
            reconnectTimer?.();reconnectTimer=null;
            status('connecting','hook.statusConnecting');
            let socket;
            try {socket=ports.openSocket(`ws://${lsGet('hook_host')||'127.0.0.1'}:${lsGet('hook_port')||'2333'}/api/ws/text/origin`);}
            catch {status('error','hook.statusError');scheduleReconnect();return;}
            hookWS=socket;
            const alive=lifetime.ticket(),current=()=>alive()&&hookEnabled&&hookWS===socket;
            const release=lifetime.own(()=>{
                socket.onopen=socket.onmessage=socket.onerror=socket.onclose=null;
                if(hookWS===socket)hookWS=null;
                if(connection===release)connection=null;
                if(socket.readyState<2)socket.close();
            });
            connection=release;
            socket.onopen=()=>{if(current()){reconnectDelay=1000;reconnectAttempts=0;status('connected','hook.statusConnected');}};
            socket.onmessage=event=>{if(current())queueText(event.data);};
            socket.onerror=()=>{if(current())status('error','hook.statusError');};
            socket.onclose=()=>{
                if(!current())return;
                release();
                status('connecting','hook.statusReconnecting');scheduleReconnect();
            };
        }
        function disconnect() {
            ++messageVersion;reconnectTimer?.();messageTimer?.();reconnectTimer=messageTimer=null;
            pendingMessage=null;waitingText=null;processing=null;connection?.();connection=null;
            status('disconnected','hook.statusDisconnected');
        }
        function saveSettings() {
            if(!lifetime.current())return;
            lsSet('hook_host',input('hook-host').value.trim()||'127.0.0.1');lsSet('hook_port',input('hook-port').value.trim()||'2333');
            toast(t('common.saved'),'ok');if(hookEnabled){disconnect();reconnectDelay=1000;reconnectAttempts=0;connect();}
        }
        /** @param {boolean} enabled */
        function enable(enabled) {
            if(!lifetime.current())return;
            ++intentVersion;
            lsSet('hook_enabled',enabled?'1':'0');
            if(enabled===hookEnabled)return;
            hookEnabled=enabled;input('hook-enabled-toggle').checked=enabled;
            reconnectDelay=1000;reconnectAttempts=0;
            if(enabled){void loadIndex();connect();}else{clearIndex();disconnect();}
        }
        /** @param {unknown} rawText */
        function queueText(rawText) {
            if(!lifetime.current()||!hookEnabled||typeof rawText!=='string'||!rawText.length)return;
            if(indexLoading){waitingText=rawText;return;}
            const receivedAt=Date.now();
            if(rawText===lastRawText&&receivedAt-lastRawTime<400)return;
            lastRawText=rawText;lastRawTime=receivedAt;
            pendingMessage={rawText,version:++messageVersion};messageTimer?.();
            messageTimer=lifetime.timeout(()=>{messageTimer=null;void drain();},50);
        }
        async function drain() {
            if(!lifetime.current()||processing||!pendingMessage)return;
            const job={};processing=job;
            const message=pendingMessage;pendingMessage=null;
            try {await handleText(message.rawText,message.version);}
            catch {ports.onError();}
            finally {
                // An old suspended read cannot block or clear a resumed connection's work.
                if(processing===job) {
                    processing=null;
                    if(lifetime.current()&&pendingMessage) {
                        messageTimer?.();messageTimer=lifetime.timeout(()=>{messageTimer=null;void drain();},50);
                    }
                }
            }
        }
        function yieldToBrowser() {
            return new Promise(resolve=>{
                if(!lifetime.current()){resolve(false);return;}
                const release=lifetime.own(()=>resolve(false));
                lifetime.timeout(()=>{resolve(true);release();},0);
            });
        }
        function start() {
            if(started||!lifetime.current())return;
            started=true;settings();
            mountLanguage();
            if(lsGet('hook_enabled')==='1')enable(true);
            const current=lifetime.ticket(),version=intentVersion;
            // Only a server-validated generated launcher may request startup.
            // A manual choice or a suspended/disposed page supersedes it.
            if(ports.launchIntent)void Promise.resolve().then(()=>current()?ports.launchIntent?.():false).then(allowed=>{
                if(allowed===true&&current()&&version===intentVersion)enable(true);
            }).catch(()=>{});
        }
        function suspend() {
            if(!lifetime.current())return;
            ++intentVersion;hookEnabled=false;settings();clearIndex();disconnect();lifetime.suspend();
        }
        function resume() {
            if(disposed||lifetime.current())return;
            lifetime.resume();mountLanguage();settings();
            if(lsGet('hook_enabled')==='1')enable(true);
        }
        function mountLanguage(){
            lifetime.listen(document,'i18n:changed',()=>{
                status(connectionStatus.state,connectionStatus.key);
                if(matchDiagnostic)hookUpdateMatchDiagnostic(matchDiagnostic.status,matchDiagnostic.similarity);
            });
        }
        function dispose() {
            if(disposed)return;
            ++intentVersion;hookEnabled=false;clearIndex();disconnect();lifetime.dispose();disposed=true;
        }

        // The existing exact/ASCII/fuzzy matching rules are preserved below.
        /** @param {string} s */
        function hookNormalize(s) {
            // NFKC folds half-width/full-width variants and compatibility characters
            // to one canonical form — a common, silent source of "identical to the
            // eye but not to ===" mismatches between hooked game memory and the
            // scene JSON's stored text.
            return (s || '').normalize('NFKC').replace(/[\s　]+/g, '').trim();
        }

        // Diacritic-insensitive skeleton of an already-normalized string.
        // LunaTranslator (and some in-game text hooks) silently DROP characters they
        // can't encode, so Polish "wygląda"/"głos"/"piękność" arrive as
        // "wyglda"/"gos"/"pikno". We mirror that by DROPPING — not transliterating —
        // every non-ASCII character, so both sides line up again.
        /** @param {string} norm */
        function hookAscii(norm) {
            return (norm || '').replace(/[^\x00-\x7F]/g, '');
        }

        // Levenshtein similarity, 1 = identical, 0 = nothing in common. Cheap
        // early-outs keep this fast enough to run over a whole project's worth of
        // candidates when no exact match is found.
        /** @param {string} a @param {string} b */
        function hookSimilarity(a, b) {
            if (a === b) return 1;
            const la = a.length, lb = b.length;
            if (!la || !lb) return 0;
            if (Math.abs(la - lb) / Math.max(la, lb) > 0.4) return 0;
            /** @type {number[]} */ let prev = new Array(lb + 1);
            for (let j = 0; j <= lb; j++) prev[j] = j;
            for (let i = 1; i <= la; i++) {
                /** @type {number[]} */ const cur = new Array(lb + 1);
                cur[0] = i;
                for (let j = 1; j <= lb; j++) {
                    const cost = a.charCodeAt(i - 1) === b.charCodeAt(j - 1) ? 0 : 1;
                    cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost);
                }
                prev = cur;
            }
            return 1 - prev[lb] / Math.max(la, lb);
        }

        // Match forms for one entry. The hooked game text can be EITHER the original
        // (source_text) or the translation (target_text) — a translator proof-reading
        // a patched build sees the target language on screen, so Luna captures that.
        // We therefore index both fields and match against whichever fits.
        /** @param {Readonly<Entry>} e @returns {Form[]} */
        function hookEntryForms(e) {
            /** @type {Form[]} */ const forms = [];
            const fields = [];
            if (hookMatchSource) fields.push(e.source_text);
            if (hookMatchTarget) fields.push(e.target_text);
            for (const t of fields) {
                const n = hookNormalize(t || '');
                if (!n || forms.some(f => f.n === n)) continue;  // skip empty / source===target
                forms.push({ n, a: hookAscii(n) });
            }
            return forms;
        }

        // Build direct exact-match lookups once per hook index/settings change. Large
        // projects can have 90k+ entries; scanning all of them for every ordinary exact
        // line creates a visible queue even before fuzzy matching is needed.
        function hookEnsureMatchMaps() {
            if (formsReady) return;
            hookExactMap = new Map();
            hookAsciiMap = new Map();
            /** @param {Map<string,number[]>} map @param {string} key @param {number} index */
            const add = (map, key, index) => {
                if (!key) return;
                const positions = map.get(key);
                if (positions) {
                    if (positions[positions.length - 1] !== index) positions.push(index);
                } else map.set(key, [index]);
            };
            for (let i = 0; i < hookIndex.length; i++) {
                const forms = hookIndex[i]._forms;
                for (const f of forms) {
                    add(hookExactMap, f.n, i);
                    add(hookAsciiMap, f.a, i);
                }
            }
            formsReady = true;
        }

        // A hooked line prepared for fast fuzzy scanning over a whole project. The
        // character-frequency table (bucketed by charCode, collisions only ever
        // OVER-count so they never drop a real match) lets hookQuerySim reject the
        // overwhelming majority of candidates in O(len) — before the O(len²)
        // Levenshtein — turning a multi-second scan over 90k+ entries into ~50ms.
        /** @param {string} q @returns {Query} */
        function hookPrepQuery(q) {
            const base = new Int32Array(1024);
            const buckets = [];
            for (let i = 0; i < q.length; i++) {
                const b = q.charCodeAt(i) & 1023;
                if (base[b] === 0) buckets.push(b);
                base[b]++;
            }
            return { q, len: q.length, base, buckets, work: new Int32Array(1024) };
        }

        // Similarity of a prepared query against one candidate, but only computed in
        // full when the candidate could plausibly clear `threshold`. Two cheap gates
        // come first: length difference, then shared-character count (edit distance is
        // at least maxLen − sharedChars). Returns 0 for anything provably below.
        /** @param {Query} q @param {string} cand @param {number} threshold */
        function hookQuerySim(q, cand, threshold) {
            const la = q.len, lb = cand.length;
            if (!la || !lb) return 0;
            const maxL = la > lb ? la : lb;
            if ((maxL - (la < lb ? la : lb)) / maxL > 1 - threshold) return 0;
            const k = Math.floor((1 - threshold) * maxL + 1e-9);  // max tolerated edit distance
            const work = q.work, base = q.base, buckets = q.buckets;
            for (let i = 0; i < buckets.length; i++) { const b = buckets[i]; work[b] = base[b]; }
            let shared = 0;
            for (let i = 0; i < lb; i++) {
                const b = cand.charCodeAt(i) & 1023;
                if (work[b] > 0) { work[b]--; shared++; }
            }
            if (maxL - shared > k) return 0;  // too few common chars — can't be within k edits
            return hookSimilarity(q.q, cand);
        }

        // Best similarity of the hooked line (as prepared full + ASCII-skeleton
        // queries) against any of an entry's forms.
        /** @param {readonly Form[]} forms @param {Query} qFull @param {Query|null} qAscii @param {number} threshold */
        function hookBestSim(forms, qFull, qAscii, threshold) {
            let best = 0;
            for (const f of forms) {
                const s1 = hookQuerySim(qFull, f.n, threshold);
                if (s1 > best) best = s1;
                if (qAscii && f.a) {
                    const s2 = hookQuerySim(qAscii, f.a, threshold);
                    if (s2 > best) best = s2;
                }
            }
            return best;
        }

        // True if any of an entry's forms equals a remembered history key. Prefers the
        // ASCII skeleton (Luna strips diacritics on every line) and falls back to the
        // full form for pure-ASCII / non-Latin lines.
        /** @param {readonly Form[]} forms @param {History} hist */
        function hookFormsMatchHist(forms, hist) {
            return forms.some(f => (hist.ascii && f.a) ? f.a === hist.ascii : f.n === hist.norm);
        }

        /** @param {'exact'|'fuzzy'|'none'} status @param {number} sim */
        function hookUpdateMatchDiagnostic(status, sim) {
            matchDiagnostic={status,similarity:sim};
            const el = document.getElementById('hook-match-status');
            if (!el) return;
            if (status === 'exact') { el.textContent = t('hook.matchExact'); el.style.color = '#34d399'; }
            else if (status === 'fuzzy') { el.textContent = t('hook.matchFuzzy',{percent:Math.round(sim * 100)}); el.style.color = '#fbbf24'; }
            else { el.textContent = t('hook.matchNone'); el.style.color = '#f87171'; }
        }

        /** @param {string} rawText @param {number} version */
        async function handleText(rawText, version) {
            const alive=lifetime.ticket(),navigation=ports.captureNavigation();
            const messageCurrent=()=>alive()&&hookEnabled&&version===messageVersion;
            const current=()=>messageCurrent()&&navigation();
            if(!current())return;

            const preview = document.getElementById('hook-last-text');
            if (preview) preview.textContent = rawText.length > 120 ? rawText.slice(0, 120) + '…' : rawText;

            if (!hookIndex.length) return;
            const norm = hookNormalize(rawText);
            if (!norm) return;
            const normAscii = hookAscii(norm);
            // Only trust the ASCII skeleton when it still carries most of the line;
            // otherwise a mostly non-Latin (e.g. Japanese) source collapses to "" and
            // would match everything.
            const useAscii = normAscii.length >= Math.max(4, Math.floor(0.6 * norm.length));

            // Precompute forms and direct exact-match maps once.
            hookEnsureMatchMaps();

            // Search the WHOLE project, not just the currently open file — there's
            // no way to know in advance which scene file a hooked line belongs to.
            let candidates = (hookExactMap.get(norm) || []).slice();

            const HOOK_FUZZY_THRESHOLD = 0.82;
            let bestSim = candidates.length ? 1 : 0;

            if (!candidates.length && useAscii) {
                // Exact hit once diacritics are ignored — covers accents that
                // LunaTranslator dropped or mangled (Polish ogonki/kreski, etc.).
                candidates = (hookAsciiMap.get(normAscii) || []).slice();
                if (candidates.length) bestSim = 0.99;
            }

            if (!candidates.length) {
                // No exact hit — the hooked text can differ slightly from the stored
                // line (LunaTranslator's own cleanup rules, ruby text, punctuation
                // variants) without actually being a different one. Fall back to
                // similarity search over both fields and both shapes; the length check
                // inside hookBestSim keeps this cheap for obviously-unrelated lines.
                const qFull = hookPrepQuery(norm);
                const qAscii = useAscii ? hookPrepQuery(normAscii) : null;
                let scored = [];
                for (let i = 0; i < hookIndex.length; i++) {
                    // A fuzzy miss is the expensive path. Yield periodically so newer
                    // WebSocket events can arrive and cancel work for an obsolete line.
                    if (i > 0 && i % 4096 === 0) {
                        if(!await yieldToBrowser()||!current())return;
                    }
                    const sim = hookBestSim(hookIndex[i]._forms, qFull, qAscii, HOOK_FUZZY_THRESHOLD);
                    if (sim >= HOOK_FUZZY_THRESHOLD) scored.push({ i, sim });
                }
                if (scored.length) {
                    bestSim = scored.reduce((best,row)=>Math.max(best,row.sim),0);
                    candidates = scored.filter(s => s.sim >= bestSim - 0.05).map(s => s.i);
                }
            }
            if(!current())return;
            hookUpdateMatchDiagnostic(candidates.length ? (bestSim >= 0.999 ? 'exact' : 'fuzzy') : 'none', bestSim);
            if (!candidates.length) return; // not found anywhere in the project

            let winner;
            if (candidates.length === 1) {
                winner = candidates[0];
            } else {
                // Repeated line — disambiguate using how many of the recent hooked
                // lines (in order) match the entries immediately preceding each
                // candidate. Longest consecutive backward run wins. Lookback never
                // crosses a file boundary (the whole point is candidates can now be
                // in different scenes, so file A's tail must not "explain" file B's
                // candidate just because they're adjacent in the flat index).
                let bestScore = -1;
                /** @type {number[]} */ let bestCandidates = [];
                for (const c of candidates) {
                    let score = 0;
                    const fk = hookIndex[c].file_key;
                    for (let k = 1; k <= Math.min(HOOK_LOOKBACK, hookHistory.length); k++) {
                        const idx2 = c - k;
                        if (idx2 < 0 || hookIndex[idx2].file_key !== fk) break;
                        const hist = hookHistory[hookHistory.length - k];
                        if (hookFormsMatchHist(hookIndex[idx2]._forms, hist)) score++;
                        else break;
                    }
                    if (score > bestScore) { bestScore = score; bestCandidates = [c]; }
                    else if (score === bestScore) bestCandidates.push(c);
                }
                if (bestCandidates.length === 1) {
                    winner = bestCandidates[0];
                } else {
                    // Still tied (e.g. no history yet) — prefer proximity to where we
                    // last were, then the earliest occurrence.
                    bestCandidates.sort((a, b) => {
                        const da = Math.abs(a - hookLastMatchedIndex), db = Math.abs(b - hookLastMatchedIndex);
                        if (da !== db) return da - db;
                        return a - b;
                    });
                    winner = bestCandidates[0];
                }
            }

            const winnerEntry=hookIndex[winner];
            if(!winnerEntry||!current())return;
            const outcome=await ports.navigate(entrySnapshot(winnerEntry),messageCurrent);
            if(!messageCurrent()||outcome==='missing')return;
            hookHistory.push({norm,ascii:useAscii?normAscii:''});
            if(hookHistory.length>HOOK_LOOKBACK)hookHistory.shift();
            hookLastMatchedIndex=winner;
            if(outcome==='jumped') {
                const dot=element('hook-toolbar-dot');
                if(dot){dot.classList.remove('jumped');void dot.offsetWidth;dot.classList.add('jumped');}
            }
        }
        return Object.freeze({start,settings,saveSettings,enable,matchField,resetMatches,clearIndex,refreshIndex,suspend,resume,dispose});
    }
    Object.assign(root,{ScriptNekoEditorHook:Object.freeze({create})});
})(globalThis);
