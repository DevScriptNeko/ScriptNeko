/* Suggestions never own the translation draft; applying one is a normal input. */
(function (root) {
    'use strict';
    /** @param {import('../docs/editor-suggestions.d.ts').SuggestionPorts} ports */
    function createSuggestions({selected, beginRead, cancelRead, createLifetime, aiApi, memoryApi, document, t, onInput, onError}) {
        const life=createLifetime();
        /** @type {Set<() => void>} */ const cards=new Set();
        function clearCards(){for(const release of cards)release();cards.clear();}
        function resetAI(){
            const button=/** @type {HTMLButtonElement|null} */(document.getElementById('btn-ai-translate'));
            if(button){button.disabled=false;button.dataset.i18n='editor.translateAI';button.textContent=t('editor.translateAI');}
        }
        // ---- TM ----



        function resetTM() {
            cancelRead('tm');clearCards();
            document.getElementById('tm-box')?.classList.remove('has-results');
            const list=document.getElementById('tm-inline');list?.replaceChildren();list?.setAttribute('aria-busy','false');
            const badge = document.getElementById('tm-count');
            if (badge) { badge.textContent = ''; badge.style.display = 'none'; }
        }

        /** @param {string} text @param {string} currentTarget */
        async function fetchTM(text, currentTarget) {
            if(!life.current())return;
            resetTM();
            const task = beginRead('tm'), current=life.ticket();
            const box = document.getElementById('tm-box');
            const el = document.getElementById('tm-inline');
            if (!el) return;
            const tmBadge = document.getElementById('tm-count');
            if (!text?.trim()) return;
            el.setAttribute('aria-busy','true');
            const loading=document.createElement('p');loading.className='sn-resource-empty';loading.dataset.i18n='editor.memoryLoading';loading.textContent=t('editor.memoryLoading');el.append(loading);
            const isCurrent = () => current()&&task.isCurrent();
            const r = await memoryApi('/translation-memory/suggestions', 'POST', {source: text}, {signal: task.signal});
            if (!isCurrent()) return;
            el.setAttribute('aria-busy','false');el.replaceChildren();
            if(!r.success) {
                const message=document.createElement('p');message.className='sn-resource-empty';message.textContent=r.error||t('editor.memoryUnavailable');if(!r.error)message.dataset.i18n='editor.memoryUnavailable';message.setAttribute('role','status');
                const retry=document.createElement('button');retry.type='button';retry.className='btn-editor';retry.dataset.i18n='avatars.retry';retry.textContent=t('avatars.retry');
                cards.add(life.listen(retry,'click',()=>{if(isCurrent())void fetchTM(text,currentTarget);}));el.append(message,retry);return;
            }
            const target = /** @type {HTMLTextAreaElement|null} */(document.getElementById('tgt-ta'))?.value ?? currentTarget;
            const suggestions = (r.success ? r.suggestions : []).filter(s => s.target_text && s.target_text !== target);
            if (!suggestions.length) { if(box) box.classList.remove('has-results');const empty=document.createElement('p');empty.className='sn-resource-empty';empty.dataset.i18n='editor.memoryEmpty';empty.textContent=t('editor.memoryEmpty');el.append(empty);if(tmBadge){tmBadge.textContent='';tmBadge.style.display='none';} return; }
            if(box) box.classList.add('has-results');
            if(tmBadge){tmBadge.textContent=String(suggestions.length);tmBadge.style.display='';}
            // Text is data, never an inline handler (apostrophes used to break clicks).
            for (const s of suggestions) {
                const card = document.createElement('button');
                card.type = 'button'; card.className = 'tm-card';
                const source = document.createElement('div'); source.className = 'tm-src'; source.textContent = s.source_text;
                const translation = document.createElement('div'); translation.className = 'tm-tgt'; translation.textContent = s.target_text;
                const meta = document.createElement('div'); meta.className = 'tm-cnt';
                const key=s.match_type==='exact'?'tm.exactMetadata':s.match_type==='normalized'?'tm.normalizedMetadata':'tm.similarMetadata';
                const values={count:s.usage_count,percent:Math.floor(s.similarity*100)};
                meta.dataset.i18n=key;meta.dataset.i18nValues=JSON.stringify(values);meta.textContent=t(key,values);
                card.dataset.matchType=s.match_type;
                const action = document.createElement('span'); action.className='tm-use';action.dataset.i18n='editor.useThis';action.textContent=t('editor.useThis');
                card.append(meta, translation, source, action);
                cards.add(life.listen(card,'click',()=>{if(isCurrent())applyTM(s.target_text);}));
                el.appendChild(card);
            }
        }

        /** @param {string} text */
        function applyTM(text) {
            if(!life.current())return;
            const ta = /** @type {HTMLTextAreaElement} */(document.getElementById('tgt-ta'));
            if (ta.readOnly) return;
            ta.value = text;
            onInput();
            ta.focus();
        }

        // ---- AI translation ----

        async function aiTranslate() {
            if(!life.current())return;
            const d = selected();
            if (!d || !d.source_text) return;
            const btn = /** @type {HTMLButtonElement} */(document.getElementById('btn-ai-translate'));
            if (btn.disabled) return;
            const task = beginRead('ai'),current=life.ticket();
            const hadFocus = document.activeElement === btn;
            btn.disabled = true; btn.dataset.i18n = 'project.translating'; btn.textContent = t('project.translating');
            const r = await aiApi('/translation-suggestions', 'POST', {source: d.source_text, speaker: d.speaker || '', provider: /** @type {HTMLSelectElement} */(document.getElementById('editor-ai-provider')).value}, {signal: task.signal, timeoutMs: 120000});
            if (!current()||!task.isCurrent()) return;
            btn.disabled = false; btn.dataset.i18n = 'editor.translateAI'; btn.textContent = t('editor.translateAI');
            // Disabling the focused button can move focus to body. Leave any
            // control chosen during the request alone, including another tab.
            if (hadFocus && document.activeElement === document.body && btn.getClientRects().length) {
                btn.focus({preventScroll: true});
            }
            if (r.success) {
                /** @type {HTMLTextAreaElement} */(document.getElementById('ai-ta')).value = r.translated || '';
                /** @type {HTMLButtonElement} */(document.getElementById('btn-ai-copy')).disabled = false;
            } else onError(r.error || t('editor.aiTranslationFailed'));
        }

        function useAiTranslation() {
            if(!life.current())return;
            const aiText = /** @type {HTMLTextAreaElement} */(document.getElementById('ai-ta')).value;
            const target = /** @type {HTMLTextAreaElement} */(document.getElementById('tgt-ta'));
            if (!aiText || target.readOnly) return;
            target.value = aiText;
            onInput();
            target.focus();
        }

        /** Only a genuinely changed original invalidates its dependent reads.
         * @param {string} source @param {string} target */
        function sourceChanged(source,target) {
            if(!life.current())return;
            cancelRead('ai');resetAI();
            const field=/** @type {HTMLTextAreaElement|null} */(document.getElementById('ai-ta'));
            if(field)field.value='';
            const copy=/** @type {HTMLButtonElement|null} */(document.getElementById('btn-ai-copy'));
            if(copy)copy.disabled=true;
            void fetchTM(source,target);
        }

        return Object.freeze({resetTM, fetchTM, applyTM, aiTranslate, useAiTranslation, sourceChanged,
            suspend(){cancelRead('ai');resetTM();life.suspend();resetAI();},
            resume(){life.resume();resetAI();},
            dispose(){cancelRead('ai');resetTM();life.dispose();resetAI();}});
    }
    if (typeof module !== 'undefined') module.exports = createSuggestions;
    else Object.assign(root,{ScriptNekoSuggestions:createSuggestions});
})(globalThis);
