const {test, expect} = require('./editor_ui_transport.cjs');
const {projectTab,projectSettingsSection}=require('./editor_ui_public.cjs');
const {chooseFile, readWorkflow} = require('./editor_ui_files.cjs');
const chatThread = (page, key) => page.locator('.sn-chat-window[data-chat-key="' + key + '"]');

function observeResources() {
    const registrations = new Map(), intervals = new Map();
    const add = EventTarget.prototype.addEventListener, remove = EventTarget.prototype.removeEventListener;
    const capture = options => typeof options === 'boolean' ? options : !!options?.capture;
    EventTarget.prototype.addEventListener = function(type, listener, options) {
        if (!registrations.has(this)) registrations.set(this, []);
        const entries = registrations.get(this), useCapture = capture(options);
        if (!entries.some(entry => entry.type === type && entry.listener === listener && entry.capture === useCapture)) {
            entries.push({type, listener, capture: useCapture});
        }
        return add.call(this, type, listener, options);
    };
    EventTarget.prototype.removeEventListener = function(type, listener, options) {
        const entries = registrations.get(this) || [], useCapture = capture(options);
        registrations.set(this, entries.filter(entry => entry.type !== type || entry.listener !== listener || entry.capture !== useCapture));
        return remove.call(this, type, listener, options);
    };
    const schedule = window.setInterval, cancel = window.clearInterval;
    window.setInterval = function(callback, delay, ...args) {
        const id = schedule.call(this, callback, delay, ...args); intervals.set(id, delay); return id;
    };
    window.clearInterval = function(id) { intervals.delete(id); return cancel.call(this, id); };
    const count = (target, type) => (registrations.get(target) || []).filter(entry => entry.type === type).length;
    window.editorResourceEvidence = () => ({
        polls: [...intervals.values()].filter(delay => delay === 30000).length,
        storage: count(window, 'storage'),
        contacts: count(document.getElementById('chat-users'), 'click'),
        input: count(document.getElementById('chat-dock'), 'input'),
        avatars: count(document.getElementById('presence-avatars'), 'click'),
        avatarKeys: count(document.getElementById('presence-avatars'), 'keydown'),
        comments: count(document.getElementById('comments-list'), 'click'),
        searchScroll: count(document.getElementById('search-panel'), 'scroll'),
        filterInput: count(document.getElementById('char-limit-input'), 'input'),
        assignmentKeys: count(document.getElementById('assign-dropdown'), 'keydown'),
        historyScroll: count(document.getElementById('history-panel'), 'scroll'),
        noteInput: count(document.getElementById('sticky-ta'), 'input'),
        glossaryHover: count(document.getElementById('src-ta'), 'mouseover'),
        glossaryMove: count(document.getElementById('src-ta'), 'mousemove'),
        glossaryOut: count(document.getElementById('src-ta'), 'mouseout'),
        batchInput: count(document.getElementById('bulk-find'), 'input'),
        tasksRefresh: count(document.getElementById('tasks-refresh-btn'), 'click')
    });
}

async function start(page) {
    await page.setViewportSize({width: 1280, height: 900});
    await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
    await page.goto('http://127.0.0.1:20136/__fixture_login');
    await page.evaluate(() => scriptNekoTestDOM.ready());
    await chooseFile(page, 'dialogue.json');
    await expect(page.locator('#tgt-ta')).toBeVisible();
    await expect.poll(() => page.evaluate(() => scriptNekoTransportProbe.join()?.subscription_id)).toMatch(/^[a-f0-9]{32}$/);
}
async function transition(page, name, persisted = true) {
    await page.evaluate(({name, persisted}) => window.dispatchEvent(new PageTransitionEvent(name, {persisted})), {name, persisted});
}
async function group(page, name) {
    const result = await page.evaluate(name => {
        const projectId = JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent).PROJECT_ID;
        return scriptNekoApi.result(`/api/v1/projects/${projectId}/chat/groups`,
            {method: 'POST', json: {name, member_ids: [], operation_id: scriptNekoApi.operationId()}});
    }, name);
    expect(result.success).toBe(true);
    await page.locator('#chat-bell').click();
    await page.locator('#chat-contact-group-' + result.group_id).click();
    await expect(chatThread(page, 'group:' + result.group_id).locator('[data-chat-action="send"]')).toBeEnabled();
    return result.group_id;
}

test('20 persisted lifecycle cycles own one poll and one listener; final disposal releases the migrated resources', async ({page}) => {
    await page.addInitScript(observeResources);
    await start(page);
    const initial = await page.evaluate(() => editorResourceEvidence());
    // Personal notes release their editor-owned storage listener. The sole
    // shared i18n and project-assistant shortcut listeners belong to the whole
    // page; synthetic editor pagehide retains that fixed two-listener base.
    // Comments own both rich-reference binding and dialogue-link navigation.
    // Only the chat reconciliation poll remains; notifications use account events.
    expect(initial).toEqual({polls: 1, storage: 3, contacts: 1, input: 1, avatars: 1, avatarKeys: 1, comments: 2, searchScroll: 1, filterInput: 0, assignmentKeys: 1, historyScroll:1, noteInput:1, glossaryHover:1, glossaryMove:1, glossaryOut:1, batchInput:1, tasksRefresh:1});
    const errors = []; page.on('pageerror', error => errors.push(error.message));
    for (let cycle = 0; cycle < 20; ++cycle) {
        await transition(page, 'pagehide');
        expect(await page.evaluate(() => editorResourceEvidence())).toEqual({polls: 0, storage: 2, contacts: 0, input: 0, avatars: 0, avatarKeys: 0, comments: 0, searchScroll: 0, filterInput: 0, assignmentKeys: 0, historyScroll:0, noteInput:0, glossaryHover:0, glossaryMove:0, glossaryOut:0, batchInput:0, tasksRefresh:0});
        expect(await page.evaluate(() => scriptNekoTransportProbe.socket().connected)).toBe(false);
        await transition(page, 'pageshow');
        // Twenty reconnects share the ordinary test budget. Keep observing ACKs
        // promptly instead of accumulating the default one-second poll backoff
        // after acknowledgements that have already arrived. Deadlines stay unchanged.
        await expect.poll(() => page.evaluate(() => scriptNekoTransportProbe.join()?.subscription_id),
            {intervals:[100,200]}).toMatch(/^[a-f0-9]{32}$/);
        expect(await page.evaluate(() => editorResourceEvidence())).toEqual(initial);
    }
    await transition(page, 'pagehide', false);
    expect(await page.evaluate(() => editorResourceEvidence())).toEqual({polls: 0, storage: 2, contacts: 0, input: 0, avatars: 0, avatarKeys: 0, comments: 0, searchScroll: 0, filterInput: 0, assignmentKeys: 0, historyScroll:0, noteInput:0, glossaryHover:0, glossaryMove:0, glossaryOut:0, batchInput:0, tasksRefresh:0});
    expect(await page.evaluate(() => scriptNekoTransportProbe.socket().connected)).toBe(false);
    expect(errors).toEqual([]);
});

test('persisted pagehide closes its exact polling SID while an application POST response is held', async ({page}, testInfo) => {
    await page.addInitScript(() => {
        const original = window.fetch, observed = [];
        window.fetch = function (input, options) {
            if (options?.method === 'POST' && options.body === '1' && options.keepalive === true) {
                const request = new Request(input, options), url = new URL(request.url);
                if (url.pathname === '/socket.io/' && observed.length < 16) observed.push({
                    url: request.url, mode: request.mode, credentials: request.credentials,
                    keepalive: request.keepalive, cache: request.cache,
                });
            }
            // Observe native Request semantics; do not modify request options,
            // transport responses or the actual fetch implementation.
            return Reflect.apply(original, this, [input, options]);
        };
        window.scriptNekoPollingCloseProbe = () => structuredClone(observed);
    });
    await start(page);
    const origin = new URL(page.url()).origin;
    // The existing twenty-cycle case covers repeated capacity reuse. These
    // cycles force the pending-POST branch that Socket.IO's pagehide XHR
    // cleanup otherwise leaves waiting for an undeliverable drain callback.
    for (let cycle = 0; cycle < 3; ++cycle) {
        await expect.poll(() => page.evaluate(() => {
            const engine = scriptNekoTransportProbe.socket().io.engine;
            return engine.writeBuffer.length === 0 && engine.transport.writable;
        })).toBe(true);
        const sid = await page.evaluate(() => scriptNekoTransportProbe.socket().io.engine.id);
        const ownedCloseURL = new URL('/socket.io/', origin);
        ownedCloseURL.search = new URLSearchParams({EIO: '4', transport: 'polling', sid}).toString();
        let held = false, release;
        const handler = async route => {
            const request = route.request(), url = new URL(request.url());
            if (held || request.method() !== 'POST' || url.searchParams.get('sid') !== sid ||
                !request.postData()?.includes('account.v1.subscribe')) return route.continue();
            const response = await route.fetch(); expect(response.status()).toBe(200);
            held = true;
            await new Promise(resolve => { release = resolve; });
            await route.fulfill({response});
        };
        await page.route('**/socket.io/**', handler);
        try {
            await page.evaluate(() => scriptNekoTransportProbe.socket().emit('account.v1.subscribe', {}, () => {}));
            await expect.poll(() => held).toBe(true);
            const closeResponse = page.waitForResponse(response => {
                const request = response.request();
                return request.resourceType() === 'fetch' && request.method() === 'POST' && request.postData() === '1' &&
                    request.url() === ownedCloseURL.href;
            });
            await transition(page, 'pagehide');
            const response = await closeResponse;
            expect(response.status()).toBe(200);
            // Routed Chromium metadata omits Sec-Fetch-Mode. Assert the native
            // Request's real mode instead. The vendor Fetch close has its own
            // timestamped URL; only our exact keepalive close matches above.
            const closes = await page.evaluate(() => scriptNekoPollingCloseProbe());
            expect(closes).toHaveLength(cycle + 1);
            expect(closes[cycle]).toEqual({url: response.url(), mode: 'same-origin',
                credentials: 'same-origin', keepalive: true, cache: 'no-store'});
            expect(await page.evaluate(() => scriptNekoTransportProbe.socket().connected)).toBe(false);
        } finally {
            release?.();
            await page.unroute('**/socket.io/**', handler);
        }
        await transition(page, 'pageshow');
        await expect.poll(() => page.evaluate(() => scriptNekoTransportProbe.join()?.subscription_id),
            {intervals: [100, 200]}).toMatch(/^[a-f0-9]{32}$/);
        expect(await page.evaluate(() => scriptNekoTransportProbe.socket().io.engine.id)).not.toBe(sid);
    }
    await testInfo.attach('owned-polling-closes.json', {
        body: JSON.stringify(await page.evaluate(() => scriptNekoPollingCloseProbe()), null, 2),
        contentType: 'application/json',
    });
});

test('resumed view observes a held edit receipt and saves newer typing once through the canonical API', async ({page}) => {
    await start(page);
    const requests = []; let release, held = false;
    await page.route('**/api/v1/projects/*/documents/*/entries/*', async route => {
        if (route.request().method() !== 'PATCH') return route.continue();
        requests.push({path: new URL(route.request().url()).pathname, body: route.request().postDataJSON()});
        if (requests.length !== 1) return route.continue();
        const response = await route.fetch(); expect(response.status()).toBe(200); held = true;
        await new Promise(resolve => { release = resolve; }); await route.fulfill({response});
    });
    try {
        await page.locator('#tgt-ta').fill('Committed before suspension');
        await expect.poll(() => held).toBe(true);
        await transition(page, 'pagehide'); await transition(page, 'pageshow');
        const newerReceipt = page.waitForResponse(response => response.request().method() === 'PATCH'
            && response.request().postDataJSON()?.changes?.target_text === 'Newer text after resume');
        await page.locator('#tgt-ta').fill('Newer text after resume');
        release();
        const response = await newerReceipt;
        expect(response.status()).toBe(200);
        expect(await response.json()).toMatchObject({success: true});
        // A canonical refresh can clear the transient Saved label. Observe the
        // actual receipt, clean field and persisted row instead.
        await expect(page.locator('#tgt-ta')).not.toHaveClass(/\bdirty\b/);
        await expect(page.locator('#tgt-ta')).toHaveValue('Newer text after resume');
        expect(requests).toHaveLength(2);
        expect(requests[0].body.operation_id).not.toBe(requests[1].body.operation_id);
        expect(requests.map(request => request.body.changes.target_text)).toEqual(['Committed before suspension', 'Newer text after resume']);
        const saved = await page.evaluate(async path => {
            const documentPath = path.slice(0, path.lastIndexOf('/'));
            const result = await scriptNekoApi.result(documentPath + '?limit=500');
            return result.dialogues.find(entry => entry.id === Number(path.split('/').at(-1)));
        }, requests[0].path);
        expect(saved.target_text).toBe('Newer text after resume');
    } finally { release?.(); await page.unrouteAll({behavior: 'wait'}); }
});

test('personal notes retain newer typing across suspension while the original browser lock settles',async({page})=>{
    await page.addInitScript(()=>{
        const request=navigator.locks.request.bind(navigator.locks), set=Storage.prototype.setItem;
        window.noteWriteEvidence={locks:0,held:false,writes:[]};
        navigator.locks.request=async(key,action)=>{
            if(!key.startsWith('scriptneko:notes:v1:'))return request(key,action);
            const evidence=window.noteWriteEvidence;
            if(++evidence.locks===1){evidence.held=true;await new Promise(resolve=>window.releaseNoteLock=resolve);}
            return request(key,action);
        };
        Storage.prototype.setItem=function(key,value){
            if(key.startsWith('scriptneko:notes:v1:')&&!key.endsWith(':draft')&&!key.endsWith(':open'))window.noteWriteEvidence.writes.push(JSON.parse(value).content);
            return set.call(this,key,value);
        };
    });
    await start(page);await page.locator('#sticky-tab').click();
    try {
        await page.locator('#sticky-ta').fill('Older note waiting for its lock');
        await expect.poll(()=>page.evaluate(()=>noteWriteEvidence.held)).toBe(true);
        await page.locator('#sticky-ta').fill('Newer note before suspension');
        await transition(page,'pagehide');await transition(page,'pageshow');
        await expect(page.locator('#sticky-ta')).toHaveValue('Newer note before suspension');
        await page.evaluate(()=>releaseNoteLock());
        await expect.poll(()=>page.evaluate(()=>noteWriteEvidence.writes)).toEqual(['Older note waiting for its lock','Newer note before suspension']);
        await expect(page.locator('#sticky-ft')).toBeHidden();
        const evidence=await page.evaluate(()=>noteWriteEvidence);
        expect(evidence.locks).toBe(2);expect(evidence.writes).toEqual(['Older note waiting for its lock','Newer note before suspension']);
        await page.reload();await expect(page.locator('#tgt-ta')).toBeVisible();
        await expect(page.locator('#sticky-ta')).toHaveValue('Newer note before suspension');
    } finally {await page.evaluate(()=>window.releaseNoteLock?.());}
});

test('resumed chat observes its original pending receipt without recreating a sent draft or sending again', async ({page}) => {
    await start(page); const id = await group(page, 'Lifecycle exact message');
    const thread = chatThread(page, 'group:' + id), input = thread.locator('textarea');
    const requests = []; let release, held = false;
    await page.route(`**/chat/groups/${id}/messages`, async route => {
        if (route.request().method() !== 'POST') return route.continue();
        requests.push(route.request().postDataJSON()); const response = await route.fetch();
        expect(response.status()).toBe(200); held = true;
        await new Promise(resolve => { release = resolve; }); await route.fulfill({response});
    });
    try {
        await input.fill('Send exactly once across resume'); await thread.locator('[data-chat-action="send"]').click();
        await expect.poll(() => held).toBe(true);
        await transition(page, 'pagehide'); await transition(page, 'pageshow');
        await expect(input).toHaveJSProperty('readOnly', true);
        release(); await expect(input).toHaveValue('');
        await expect(thread.locator('[data-chat-action="send"]')).toBeEnabled();
        await expect(thread.locator('.chat-messages .chat-msg-body')).toHaveText('Send exactly once across resume');
        expect(requests).toHaveLength(1);
        expect(await page.evaluate(() => Object.keys(scriptNekoTestStorage.chat().records))).toEqual([]);
    } finally { release?.(); await page.unrouteAll({behavior: 'wait'}); }
});

test('pending group creation settles after resume and cannot leave an enabled duplicate creation form', async ({page}) => {
    await start(page); await page.locator('#chat-bell').click(); await page.locator('#chatw-newgroup-btn').click();
    await page.locator('#newgroup-name').fill('Lifecycle exact creation');
    const requests = []; let release, held = false;
    await page.route('**/chat/groups', async route => {
        if (route.request().method() !== 'POST') return route.continue();
        requests.push(route.request().postDataJSON()); const response = await route.fetch();
        expect(response.status()).toBe(200); held = true;
        await new Promise(resolve => { release = resolve; }); await route.fulfill({response});
    });
    try {
        await page.locator('[onclick="ScriptNekoEditor.actions.submitNewGroup()"]').click(); await expect.poll(() => held).toBe(true);
        await transition(page, 'pagehide'); await transition(page, 'pageshow');
        release(); await expect(page.locator('#chatw-newgroup')).toBeHidden();
        await expect(page.locator('#chat-users .chat-user').filter({hasText: 'Lifecycle exact creation'})).toHaveCount(1);
        expect(requests).toHaveLength(1);
    } finally { release?.(); await page.unrouteAll({behavior: 'wait'}); }
});

test('late notification read from the suspended epoch cannot resurrect its badge', async ({page}) => {
    await start(page); let release, held = false, completed = false;
    await page.route('**/api/v1/notifications', async route => {
        const response = await route.fetch(), data = await response.json(); held = true;
        await new Promise(resolve => { release = resolve; });
        await route.fulfill({json: {...data, unread: 87}}); completed = true;
    }, {times: 1});
    try {
        await page.locator('#notif-bell').click(); await expect.poll(() => held).toBe(true);
        await transition(page, 'pagehide'); await transition(page, 'pageshow');
        await expect(page.locator('#notif-badge')).toBeHidden();
        release(); await expect.poll(() => completed).toBe(true);
        await expect(page.locator('#notif-badge')).toBeHidden();
    } finally { release?.(); await page.unrouteAll({behavior: 'wait'}); }
});

test('resuming a held group read preserves typed name and obtains the current revision before saving', async ({page}) => {
    await start(page); const id = await group(page, 'Lifecycle managed read');
    let release, held = false;
    await page.route('**/chat/groups', async route => {
        const response = await route.fetch(); held = true;
        await new Promise(resolve => { release = resolve; }); await route.fulfill({response});
    }, {times: 1});
    try {
        await chatThread(page, 'group:' + id).locator('[data-chat-action="manage"]').click(); await expect.poll(() => held).toBe(true);
        await page.locator('#managegroup-name').fill('Name typed while the group read is held');
        await transition(page, 'pagehide'); await transition(page, 'pageshow');
        await expect(page.locator('[onclick="ScriptNekoEditor.actions.saveManageGroup()"]')).toBeEnabled();
        await expect(page.locator('#managegroup-name')).toHaveValue('Name typed while the group read is held');
        release();
        const saved = page.waitForResponse(response => response.url().endsWith('/chat/groups/' + id) && response.request().method() === 'PATCH');
        await page.locator('[onclick="ScriptNekoEditor.actions.saveManageGroup()"]').click();
        expect((await saved).status()).toBe(200);
        await expect(page.locator('#chat-users .chat-user').filter({hasText: 'Name typed while the group read is held'})).toHaveCount(1);
    } finally { release?.(); await page.unrouteAll({behavior: 'wait'}); }
});

test('an ordinary member can start, send a message and resume without administrator forms', async ({browser}) => {
    const admin = await browser.newPage(), member = await browser.newPage();
    const errors = []; member.on('pageerror', error => errors.push(error.message));
    try {
        await start(admin);
        const fixture = await admin.evaluate(() => scriptNekoApi.result('/__fixture_relay', {method: 'POST', json: {}}));
        expect(fixture.fixture).toBe(true);
        await member.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
        await member.goto('http://127.0.0.1:20136/__fixture_relay_login');
        await member.evaluate(() => scriptNekoTestDOM.ready());
        await chooseFile(member, 'a.json');
        await expect(member.locator('#tgt-ta')).toBeVisible();
        await expect(member.locator('#managegroup-member-list, .sn-chat-window [data-chat-action="manage"]')).toHaveCount(0);
        await expect(member.locator('#newgroup-member-list')).toHaveCount(1);
        await member.locator('[onclick="ScriptNekoEditor.actions.openChat()"]:visible').first().click();
        await member.locator('#chat-users .chat-user').filter({hasText: 'fixture-admin'}).click();
        const thread = chatThread(member, 'user:1'), input = thread.locator('textarea');
        await expect(thread.locator('[data-chat-action="send"]')).toBeEnabled();
        await expect(thread.locator('[data-chat-action="manage"]')).toHaveCount(0);
        await input.fill('Member draft retained across suspension');
        await transition(member, 'pagehide'); await transition(member, 'pageshow');
        await expect(input).toHaveValue('Member draft retained across suspension');
        await expect(thread.locator('[data-chat-action="send"]')).toBeEnabled();
        const receipt = member.waitForResponse(response => /\/chat\/users\/\d+\/messages$/.test(response.url()) && response.request().method() === 'POST');
        await thread.locator('[data-chat-action="send"]').click();
        expect((await receipt).status()).toBe(200);
        await expect(thread.locator('.chat-messages')).toContainText('Member draft retained across suspension');
        await expect(input).toHaveValue('');
        expect(errors).toEqual([]);
    } finally { await member.context().close(); await admin.context().close(); }
});

test('resumed search ignores an older epoch response after the user changes the query', async ({page}) => {
    await start(page);
    expect((await page.evaluate(() => scriptNekoApi.result('/__fixture_queries', {method:'POST', json:{}}))).fixture).toBe(true);
    await page.goto('http://127.0.0.1:20136/editor/QueryFixture/');
    await page.evaluate(() => scriptNekoTestDOM.ready());
    await chooseFile(page, 'a.json');
    await expect(page.locator('#tgt-ta')).toBeVisible();
    let release, held = false, completed = false;
    await page.route('**/dialogue-search?*', async route => {
        const response = await route.fetch(), data = await response.json(); held = true;
        await new Promise(resolve => { release = resolve; });
        data.results = data.results.map(row => ({...row, source_text:'Obsolete lifecycle search result'}));
        await route.fulfill({response, json:data}); completed = true;
    }, {times:1});
    try {
        await page.locator('#search-input').fill('Alpha'); await expect.poll(() => held).toBe(true);
        await transition(page, 'pagehide'); await transition(page, 'pageshow');
        await page.locator('#search-input').fill('Beta');
        await expect(page.locator('#search-results-list .search-result-item')).toHaveCount(2);
        release(); await expect.poll(() => completed).toBe(true);
        await expect(page.locator('#search-panel-title')).toContainText('"Beta"');
        await expect(page.locator('#search-results-list')).not.toContainText('Obsolete lifecycle');
    } finally { release?.(); await page.unrouteAll({behavior:'wait'}); }
});

test('a held queue request from the suspended epoch cannot open a queue in the resumed view', async ({page}) => {
    await start(page);
    expect((await page.evaluate(() => scriptNekoApi.result('/__fixture_queries', {method:'POST', json:{}}))).fixture).toBe(true);
    await page.goto('http://127.0.0.1:20136/editor/QueryFixture/'); await page.evaluate(() => scriptNekoTestDOM.ready()); await chooseFile(page, 'a.json'); await expect(page.locator('#tgt-ta')).toBeVisible();
    await page.locator('#search-input').fill('Beta');
    await expect(page.locator('#search-results-list .search-result-item')).toHaveCount(2);
    let release, held = false, completed = false;
    await page.route('**/dialogue-search?*limit=500&offset=0', async route => {
        const response = await route.fetch(); held = true;
        await new Promise(resolve => { release = resolve; }); await route.fulfill({response}); completed = true;
    }, {times:1});
    try {
        await page.locator('#open-queue-btn').click(); await expect.poll(() => held).toBe(true);
        await transition(page, 'pagehide'); await transition(page, 'pageshow');
        await page.locator('#search-input').fill('Alpha');
        await expect(page.locator('#search-panel-title')).toContainText('"Alpha"');
        release(); await expect.poll(() => completed).toBe(true);
        await expect(page.locator('#queue-banner')).not.toHaveClass(/show/);
        await expect(page.locator('#search-panel')).toBeVisible();
    } finally { release?.(); await page.unrouteAll({behavior:'wait'}); }
});

test('a file status receipt held through suspension cannot paint a newly selected document', async ({page}) => {
    await start(page);
    expect((await page.evaluate(() => scriptNekoApi.result('/__fixture_workflow', {method:'POST', json:{}}))).fixture).toBe(true);
    await page.goto('http://127.0.0.1:20136/editor/WorkflowFixture/'); await page.evaluate(() => scriptNekoTestDOM.ready());
    await chooseFile(page, 'a.json');
    await expect(page.locator('#tgt-ta')).toBeVisible();
    let release, held = false, completed = false, requests = 0;
    await page.route('**/documents/*/workflow', async route => {
        if (route.request().method() !== 'PATCH') return route.continue();
        ++requests; const response = await route.fetch(); expect(response.status()).toBe(200); held = true;
        await new Promise(resolve => {release = resolve;}); await route.fulfill({response}); completed = true;
    }, {times:1});
    try {
        await page.locator('#pipeline-select').selectOption('file:translated'); await expect.poll(() => held).toBe(true);
        await transition(page, 'pagehide'); await transition(page, 'pageshow');
        await chooseFile(page, "Bob's.json");
        release(); await expect.poll(() => completed).toBe(true);
        await expect(page.locator('#pipeline-select')).toBeEnabled();
        await expect(page.locator('#pipeline-select')).toHaveValue('untranslated');
        await expect(page.locator('#ed-toast')).not.toContainText('Plik →');
        expect((await readWorkflow(page)).workflow.pipeline_status).toBe('translated');
        expect((await readWorkflow(page, "Bob's.json")).workflow.pipeline_status).toBe('untranslated');
        expect(requests).toBe(1);
    } finally { release?.(); await page.unrouteAll({behavior:'wait'}); }
});

test('resuming file group settings preserves the draft and selected membership before publishing once', async ({page}) => {
    await start(page);
    await projectTab(page,'settings');await projectSettingsSection(page,'tools');
    await expect(page.locator('#new-group-name')).toBeEnabled();
    await page.locator('#new-group-name').fill('Lifecycle retained file group');
    const choice = page.locator('#group-file-selector input[type=checkbox]').first();
    await choice.check(); const fileKey = await choice.inputValue();
    await transition(page, 'pagehide'); await transition(page, 'pageshow');
    await expect(page.locator('#new-group-name')).toBeEnabled();
    await expect(page.locator('#new-group-name')).toHaveValue('Lifecycle retained file group');
    expect(await page.locator('#group-file-selector input:checked').evaluateAll(inputs => inputs.map(input => input.value))).toEqual([fileKey]);
    const requests = []; let release, held = false;
    await page.route('**/file-groups', async route => {
        if (route.request().method() !== 'POST') return route.continue();
        requests.push(route.request().postDataJSON());
        const response = await route.fetch(); expect(response.status()).toBe(200); held = true;
        await new Promise(resolve => {release = resolve;}); await route.fulfill({response});
    });
    try {
        await page.locator('[onclick="ScriptNekoEditor.actions.createGroup()"]:visible').click(); await expect.poll(() => held).toBe(true);
        await transition(page, 'pagehide'); await transition(page, 'pageshow');
        await expect(page.locator('#new-group-name')).toBeDisabled();
        release();
        await expect(page.locator('#new-group-name')).toBeEnabled();
        await expect(page.locator('#new-group-name')).toHaveValue('');
        await expect(page.locator('#groups-settings-list .group-row').filter({hasText:'Lifecycle retained file group'})).toHaveCount(1);
        expect(requests).toHaveLength(1); expect(requests[0].file_keys).toEqual([fileKey]);
    } finally {release?.(); await page.unrouteAll({behavior:'wait'});}
});

test('a blocked optional realtime module preserves localized core editing without a handshake or XHR fallback', async ({page}, testInfo) => {
    await page.setViewportSize({width:1280,height:900});
    await page.addInitScript(() => localStorage.setItem('gtr_lang','pl'));
    let blocked = 0;
    const network = [], errors = [];
    page.on('pageerror', error => errors.push(error.message));
    page.on('request', request => {
        if (new URL(request.url()).pathname === '/socket.io/') network.push({
            method:request.method(),url:request.url(),type:request.resourceType(),
        });
    });
    // Only the optional local transport module fails. The application, API,
    // localization and every subsequent read/write use their real responses.
    await page.route('**/static/socket.io.esm.min.js', route => { ++blocked; return route.abort('failed'); });
    await page.goto('http://127.0.0.1:20136/__fixture_login');
    await page.evaluate(() => I18N.ready);
    const notice = await page.locator('#ed-toast').textContent();
    await testInfo.attach('blocked-transport-initial.json', {body:JSON.stringify({
        blocked,notice,fileButtons:await page.locator('#file-list button').count(),network,
    },null,2),contentType:'application/json'});
    expect(blocked).toBeGreaterThan(0);
    await expect(page.locator('#file-list').getByRole('button',{name:'dialogue.json',exact:true})).toBeVisible();
    expect(notice).toBe('Nie udało się uruchomić połączenia. Odśwież stronę.');
    await chooseFile(page,'dialogue.json');
    await expect(page.locator('#meta-key')).toHaveText('54.660');
    await expect(page.locator('#src-ta')).toContainText('Hot outside');
    await expect(page.locator('#tgt-ta')).toBeEditable();
    const value='Edytowanie działa bez opcjonalnego połączenia '+Date.now();
    const receipt=page.waitForResponse(response => response.request().method()==='PATCH'
        && /\/documents\/[^/]+\/entries\/\d+$/.test(new URL(response.url()).pathname)
        && response.request().postDataJSON()?.changes?.target_text===value);
    await page.locator('#tgt-ta').fill(value);
    const response=await receipt;
    expect(response.status()).toBe(200);
    expect((await response.json()).success).toBe(true);
    const path=new URL(response.url()).pathname,entryId=Number(path.split('/').at(-1));
    const stored=await page.request.get(new URL(path.slice(0,path.lastIndexOf('/'))+'?limit=100&offset=0',page.url()).href);
    expect(stored.status()).toBe(200);
    expect((await stored.json()).dialogues.find(entry=>entry.id===entryId).target_text).toBe(value);
    await expect(page.locator('#tgt-ta')).not.toHaveClass(/\bdirty\b/);
    await transition(page,'pagehide');await transition(page,'pageshow');
    await expect(page.locator('#tgt-ta')).toHaveValue(value);
    expect(await page.evaluate(() => scriptNekoTransportProbe.socket())).toBeNull();
    expect(network).toEqual([]);
    expect(errors).toEqual([]);
    await testInfo.attach('blocked-transport-final.json',{body:JSON.stringify({blocked,notice,network,entryId,value},null,2),contentType:'application/json'});
});
