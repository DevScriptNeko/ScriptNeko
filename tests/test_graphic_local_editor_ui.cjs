/* Real browser controller, isolated API receipts and SSE. No native process or filesystem is used. */
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {chromium, expect} = require('@playwright/test');

const base = path.resolve(__dirname, '..');
const PROJECT = 'a'.repeat(32), GRAPHIC = 'b'.repeat(32), VERSION = 'c'.repeat(32), SOURCE = 'd'.repeat(32), SESSION = 'e'.repeat(32);
const selection = {graphic_id:GRAPHIC,version_id:VERSION,expected_graphic_revision:7,expected_source_version_id:SOURCE,name:'scene.png'};
const journalKey = 'scriptneko:test:graphic-local-editor';
const messages = JSON.parse(fs.readFileSync(path.join(base, 'locales/en.json'), 'utf8')).messages;
const markup = fs.readFileSync(path.join(base, 'appearance/neko/graphics-workspace.html'), 'utf8').match(/<dialog id="graphics-local-editor-dialog"[\s\S]*?<\/dialog>/)?.[0];
assert.ok(markup, 'The production local editor dialog is present');
let browser;
test.before(async () => { browser = await chromium.launch(); });
test.after(async () => { await browser?.close(); });

async function fixture(t, options = {}) {
    const page = await browser.newPage({viewport:{width:options.width || 1280,height:900}});
    t.after(() => page.close());
    const network = [], errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.route('**/*', route => {
        network.push(route.request().url());
        return route.request().url() === 'http://127.0.0.1:20912/graphic-local-editor'
            ? route.fulfill({contentType:'text/html',body:'<!doctype html><html><body>'+markup+'</body></html>'})
            : route.abort();
    });
    await page.goto('http://127.0.0.1:20912/graphic-local-editor');
    await page.addScriptTag({path:path.join(base, 'static/graphic-local-editor.js')});
    await page.evaluate(({options, PROJECT, GRAPHIC, SESSION, selection, journalKey, messages}) => {
        const nativeBase = '/api/v1/projects/'+PROJECT+'/graphics/local-editor';
        const state = window.localEditorTest = {
            available:options.available !== false,
            program:options.program === false ? null : {filename:'paint.exe'},
            journal:options.journal ?? null,
            blockStorage:options.blockStorage === true,
            pendingOpen:options.pendingOpen === true,
            pendingImport:options.pendingImport === true,
            uncertainImportOnce:options.uncertainImportOnce === true,
            missingOpenOnce:options.missingOpenOnce === true,
            sequence:0, changed:0, calls:[], streams:[], operations:{}, selections:0, opens:0, imports:0, discards:0
        };
        if(options.resumeReceipt)state.operations[options.resumeReceipt.operation_id] = options.resumeReceipt;
        class Events extends EventTarget {
            constructor(url) { super(); this.url = url; this.closed = false; this.onerror = null; state.streams.push(this); }
            close() { this.closed = true; }
            progress(value) { this.dispatchEvent(new MessageEvent('progress', {data:JSON.stringify(value)})); }
        }
        window.EventSource = Events;
        const storage = {
            getItem(key) { if(key !== journalKey)throw Error('Unexpected journal key'); return state.journal; },
            setItem(key, value) {
                if(key !== journalKey)throw Error('Unexpected journal key');
                if(state.blockStorage)throw new DOMException('Storage blocked', 'SecurityError');
                state.journal = value;
            }
        };
        const receipt = (operation_id, kind, status, extra = {}) => ({
            success:true, operation_id, kind, state:status, revision:1,
            program:state.program, error:null, session_id:null, version_id:null, ...extra
        });
        const api = {
            operationId() { return (++state.sequence).toString(16).padStart(32, '0'); },
            async request(url, options = {}) {
                const method = options.method || 'GET', json = structuredClone(options.json);
                state.calls.push({url, method, ...(json === undefined ? {} : {json})});
                if(method === 'GET' && url === nativeBase)return {success:true,available:state.available,program:state.program};
                if(method === 'GET' && url.startsWith(nativeBase+'/operations/')) {
                    const value = state.operations[url.slice((nativeBase+'/operations/').length)];
                    if(!value)throw Object.assign(Error('No admitted operation'), {status:404});
                    return structuredClone(value);
                }
                if(method !== 'POST' || !state.available)throw Error('Unexpected native request');
                let value;
                if(url === nativeBase+'/program-selections') {
                    state.selections++; state.program = {filename:'paint.exe'};
                    value = receipt(json.operation_id, 'selection', 'selected');
                } else if(url === nativeBase+'/sessions') {
                    state.opens++;
                    if(state.missingOpenOnce && state.opens === 1)throw Error('Lost request before admission');
                    value = receipt(json.operation_id, 'open', state.pendingOpen ? 'opening' : 'opened', state.pendingOpen ? {} : {session_id:SESSION});
                } else if(url === nativeBase+'/sessions/'+SESSION+'/imports') {
                    state.imports++;
                    value = state.uncertainImportOnce && state.imports === 1
                        ? receipt(json.operation_id, 'import', 'uncertain', {session_id:SESSION,error:{code:'uncertain',message:'The save outcome is not confirmed'}})
                        : receipt(json.operation_id, 'import', state.pendingImport ? 'importing' : 'imported', {session_id:SESSION,version_id:state.pendingImport ? null : 'f'.repeat(32)});
                } else if(url === nativeBase+'/sessions/'+SESSION+'/discard') {
                    state.discards++;
                    value = receipt(json.operation_id, 'discard', 'discarded', {session_id:SESSION});
                } else throw Error('Unexpected native route: '+url);
                state.operations[json.operation_id] = value;
                return structuredClone(value);
            }
        };
        window.graphicLocalEditor = window.ScriptNekoGraphicLocalEditor.create({
            document, window, api, projectId:PROJECT, storage, storageKey:journalKey,
            t:key => messages[key] || key, changed:() => state.changed++
        });
        window.openLocalImage = () => window.graphicLocalEditor.open(selection);
        window.pendingNativeReceipt = extra => {
            const pending = JSON.parse(state.journal).pending;
            return {...state.operations[pending.operation_id], ...extra};
        };
        window.openLocalImage();
    }, {options, PROJECT, GRAPHIC, SESSION, selection, journalKey, messages});
    await expect(page.locator('#graphics-local-editor-dialog')).toBeVisible();
    await expect.poll(() => page.evaluate(() => localEditorTest.calls.filter(item => item.method === 'GET').length)).toBeGreaterThan(0);
    return {page, errors, network};
}

const button = (page, name) => page.locator('#graphics-local-editor-'+name);
const journal = page => page.evaluate(() => JSON.parse(localEditorTest.journal));

test('choosing an application opens a private session, retains the program and imports a saved version exactly once', async t => {
    const {page, errors, network} = await fixture(t, {program:false,pendingImport:true});
    await expect(button(page, 'open')).toBeDisabled();
    await button(page, 'choose').click();
    await expect(button(page, 'program')).toHaveText('paint.exe');
    await expect.poll(() => page.evaluate(() => localEditorTest.opens)).toBe(1);
    await expect(button(page, 'import')).toBeVisible();
    assert.deepEqual((await journal(page)).sessions, {[GRAPHIC]:SESSION});
    const openCommand = await page.evaluate(() => localEditorTest.calls.find(item => item.method === 'POST' && item.url.endsWith('/sessions')));
    assert.deepEqual(openCommand.json, {operation_id:openCommand.json.operation_id,graphic_id:GRAPHIC,version_id:VERSION,expected_graphic_revision:7,expected_source_version_id:SOURCE});
    await button(page, 'import').click();
    await expect.poll(() => page.evaluate(() => localEditorTest.streams.length)).toBe(1);
    await page.evaluate(() => {
        const receipt = pendingNativeReceipt({state:'imported',revision:2,version_id:'f'.repeat(32)});
        localEditorTest.streams[0].progress(receipt);
        localEditorTest.streams[0].progress(receipt);
    });
    await expect.poll(() => page.evaluate(() => localEditorTest.changed)).toBe(1);
    assert.deepEqual(await journal(page), {pending:null,sessions:{}});
    await expect(button(page, 'import')).toBeHidden();
    await expect(button(page, 'program')).toHaveText('paint.exe');
    await button(page, 'close').click();await page.evaluate(() => openLocalImage());
    await expect(button(page, 'open')).toBeEnabled();
    assert.equal(await page.evaluate(() => localEditorTest.selections), 1);
    assert.equal(await page.evaluate(() => localEditorTest.imports), 1);
    assert.equal(await page.evaluate(() => localEditorTest.changed), 1);
    assert.deepEqual(errors, []);assert.deepEqual(network, ['http://127.0.0.1:20912/graphic-local-editor']);
});

test('pending SSE resumes through operation GET after closing without a second opening POST', async t => {
    const {page, errors} = await fixture(t, {pendingOpen:true});
    assert.equal(await page.evaluate(() => localEditorTest.opens), 0, 'A previously selected program does not launch on merely showing the panel');
    await expect(button(page, 'open')).toBeEnabled();await button(page, 'open').click();
    await expect.poll(() => page.evaluate(() => localEditorTest.streams.length)).toBe(1);
    const pending = (await journal(page)).pending;
    await button(page, 'close').click();
    assert.equal(await page.evaluate(() => localEditorTest.streams[0].closed), true);
    await page.evaluate(() => openLocalImage());
    await expect.poll(() => page.evaluate(() => localEditorTest.streams.length)).toBe(2);
    assert.equal(await page.evaluate(() => localEditorTest.streams.at(-1).closed), false, 'Reopening must keep the new SSE subscription alive');
    assert.equal(await page.evaluate(() => localEditorTest.opens), 1);
    const reads = await page.evaluate(() => localEditorTest.calls.filter(item => item.method === 'GET' && item.url.includes('/operations/')));
    assert.deepEqual(reads.map(item => item.url), ['/api/v1/projects/'+PROJECT+'/graphics/local-editor/operations/'+pending.operation_id]);
    await page.evaluate(SESSION => {
        const value = pendingNativeReceipt({state:'opened',revision:2,session_id:SESSION});
        localEditorTest.streams.at(-1).progress(value);
        localEditorTest.streams.at(-1).progress(value);
    }, SESSION);
    await expect(button(page, 'import')).toBeVisible();
    assert.deepEqual((await journal(page)).sessions, {[GRAPHIC]:SESSION});
    assert.equal(await page.evaluate(() => localEditorTest.streams.at(-1).closed), true);
    assert.equal(await page.evaluate(() => localEditorTest.opens), 1);
    assert.deepEqual(errors, []);
});

test('reconciling a saved program selection does not launch an application as a side effect of recovery', async t => {
    const operation_id = '1'.repeat(32);
    const pending = {operation_id,kind:'selection',graphic_id:GRAPHIC,path:'/api/v1/projects/'+PROJECT+'/graphics/local-editor/program-selections',body:{operation_id}};
    const resumeReceipt = {success:true,operation_id,kind:'selection',state:'selected',revision:2,program:{filename:'paint.exe'},error:null,session_id:null,version_id:null};
    const {page, errors} = await fixture(t, {journal:JSON.stringify({pending,sessions:{}}),resumeReceipt});
    await expect(button(page, 'open')).toBeEnabled();await expect(button(page, 'program')).toHaveText('paint.exe');
    assert.deepEqual(await journal(page), {pending:null,sessions:{}});
    assert.equal(await page.evaluate(() => localEditorTest.calls.filter(item => item.method === 'POST').length), 0);
    assert.equal(await page.evaluate(() => localEditorTest.opens), 0);
    assert.deepEqual(errors, []);
});

test('a missing operation requires explicit retry with the exact original operation id and command', async t => {
    const {page, errors} = await fixture(t, {missingOpenOnce:true});
    await expect(button(page, 'open')).toBeEnabled();await button(page, 'open').click();
    await expect(button(page, 'reconcile')).toBeVisible();
    const pending = (await journal(page)).pending;
    await button(page, 'close').click();await page.evaluate(() => openLocalImage());
    await expect(button(page, 'reconcile')).toHaveText(messages['graphics.localEditor.retryOriginal']);
    assert.equal(await page.evaluate(() => localEditorTest.opens), 1);
    assert.deepEqual((await journal(page)).pending, pending);
    await button(page, 'reconcile').click();await expect(button(page, 'import')).toBeVisible();
    const commands = await page.evaluate(() => localEditorTest.calls.filter(item => item.method === 'POST'));
    assert.equal(commands.length, 2);assert.deepEqual(commands[1], commands[0]);
    assert.equal(commands[1].json.operation_id, pending.operation_id);
    assert.deepEqual(errors, []);
});

test('an uncertain import retains its journal and retries the same command before reporting a single changed version', async t => {
    const {page, errors} = await fixture(t, {uncertainImportOnce:true});
    await expect(button(page, 'open')).toBeEnabled();await button(page, 'open').click();await expect(button(page, 'import')).toBeVisible();
    await button(page, 'import').click();
    await expect(button(page, 'reconcile')).toHaveText(messages['graphics.localEditor.retryOriginal']);
    await expect(button(page, 'reconcile')).toBeEnabled();
    const pending = (await journal(page)).pending;
    assert.equal(pending.kind, 'import');assert.equal(await page.evaluate(() => localEditorTest.changed), 0);
    assert.equal(await page.evaluate(() => localEditorTest.streams.length), 0, 'Terminal uncertain receipts require an explicit retry instead of an idle stream');
    await button(page, 'close').click();await page.evaluate(() => openLocalImage());
    await expect(button(page, 'reconcile')).toBeEnabled();assert.deepEqual((await journal(page)).pending, pending);
    await button(page, 'reconcile').click();
    await expect.poll(() => page.evaluate(() => localEditorTest.changed)).toBe(1);
    const imports = await page.evaluate(() => localEditorTest.calls.filter(item => item.method === 'POST' && item.url.endsWith('/imports')));
    assert.equal(imports.length, 2);assert.deepEqual(imports[0], imports[1]);
    assert.deepEqual(await journal(page), {pending:null,sessions:{}});
    assert.deepEqual(errors, []);
});

test('discarding a working copy clears only its session and does not report an imported version', async t => {
    const {page, errors} = await fixture(t);
    await expect(button(page, 'discard')).toBeHidden();
    await expect(button(page, 'open')).toBeEnabled();await button(page, 'open').click();
    await expect(button(page, 'discard')).toBeVisible();await button(page, 'discard').click();
    await expect(button(page, 'discard')).toBeHidden();await expect(button(page, 'import')).toBeHidden();
    assert.deepEqual(await journal(page), {pending:null,sessions:{}});
    assert.equal(await page.evaluate(() => localEditorTest.changed), 0);
    assert.equal(await page.evaluate(() => localEditorTest.discards), 1);
    assert.equal(await page.evaluate(() => localEditorTest.imports), 0);
    await expect(button(page, 'program')).toHaveText('paint.exe');
    const command = await page.evaluate(() => localEditorTest.calls.find(item => item.method === 'POST' && item.url.endsWith('/discard')));
    assert.match(command.json.operation_id, /^[a-f0-9]{32}$/);assert.deepEqual(Object.keys(command.json), ['operation_id']);
    assert.deepEqual(errors, []);
});

test('remote sessions show local-only availability and disable all native selection and opening', async t => {
    const {page, errors} = await fixture(t, {available:false,width:390});
    await expect(button(page, 'status')).toHaveText(messages['graphics.localEditor.localOnly']);
    await expect(button(page, 'choose')).toBeDisabled();await expect(button(page, 'open')).toBeDisabled();
    await expect(button(page, 'import')).toBeHidden();
    assert.equal(await page.evaluate(() => localEditorTest.calls.filter(item => item.method === 'POST').length), 0);
    assert.equal(await page.evaluate(() => localEditorTest.streams.length), 0);
    assert.deepEqual(errors, []);
});

for(const options of [{journal:'{"pending":{"path":"https://attacker.example/"},"sessions":{}}'}, {blockStorage:true}]) {
    test((options.journal ? 'malformed' : 'unwritable')+' journals block native commands without replacing the saved evidence', async t => {
        const {page, errors} = await fixture(t, options);
        if(options.blockStorage) {
            await expect(button(page, 'open')).toBeEnabled();await button(page, 'open').click();
        }
        await expect(button(page, 'choose')).toBeDisabled();await expect(button(page, 'open')).toBeDisabled();
        assert.equal(await page.evaluate(() => localEditorTest.calls.filter(item => item.method === 'POST').length), 0);
        assert.equal(await page.evaluate(() => localEditorTest.streams.length), 0);
        assert.equal(await page.evaluate(() => localEditorTest.journal), options.journal ?? null);
        assert.deepEqual(errors, []);
    });
}
