const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

function createApp(statuses, { failImage = false, invalidImage = false, poolResponses = [], admin = false } = {}) {
    const elements = new Map();
    const events = {};
    let cleared = false;
    let nextTimerId = 0;
    const timers = new Map();
    const storage = new Map(admin ? [['admin_auth', 'true']] : []);
    const requests = [];
    const revoked = [];
    const downloads = [];
    function createElement(tagName, id) {
        const classes = new Set();
        const element = {
            tagName: tagName.toUpperCase(),
            children: [],
            style: {},
            addEventListener(type, handler) {
                if (id) events[`${id}:${type}`] = handler;
            },
            getAttribute(name) {
                return name === 'data-tab' ? id?.replace('Tab', '') : null;
            },
            appendChild(child) { this.children.push(child); return child; },
            classList: {
                add(name) { classes.add(name); },
                remove(name) { classes.delete(name); },
                contains(name) { return classes.has(name); },
                toggle(name, force) {
                    if (force) classes.add(name);
                    else classes.delete(name);
                },
            },
        };
        let innerHTML = '';
        Object.defineProperty(element, 'innerHTML', {
            get() { return innerHTML; },
            set(value) {
                innerHTML = value;
                element.children = [];
            },
        });
        return element;
    }
    const document = {
        getElementById(id) {
            if (!elements.has(id)) {
                elements.set(id, createElement('div', id));
            }
            return elements.get(id);
        },
        createElement(tagName) { return createElement(tagName); },
        querySelectorAll(selector) {
            if (selector === '.tab-btn') {
                return ['uploadTab', 'resultsTab', 'poolTab'].map(id => createElement('button', id));
            }
            if (selector === '.tab-content') {
                return ['upload', 'results', 'pool'].map(id => this.getElementById(id));
            }
            return [];
        },
        body: { classList: { toggle() {}, contains() { return false; } } },
    };
    const context = {
        document, navigator: {},
        window: { addEventListener() {}, MAC_UPLOAD_ENDPOINT: 'https://example.test/api/upload' },
        localStorage: {
            getItem(key) { return storage.get(key) || null; },
            setItem(key, value) { storage.set(key, value); },
            removeItem(key) { storage.delete(key); },
        },
        URL: {
            createObjectURL() { return 'blob:thumbnail-1'; },
            revokeObjectURL(url) { revoked.push(url); },
        },
        Image: class {
            set src(value) {
                if (invalidImage) this.onerror();
                else this.onload();
            }
        },
        TextEncoder, console, alert() {},
        fetch: async (url, options = {}) => {
            requests.push({ url, method: options.method || 'GET' });
            if (options.method === 'POST' && url.endsWith('/thumbnail-test?id=abc')) {
                return { ok: true, status: 202, json: async () => ({ status: 'processing' }) };
            }
            if (options.method === 'POST') {
                return { ok: true, text: async () => JSON.stringify({ uploadId: 'abc', dispatchAccepted: true }) };
            }
            if (url.includes('/thumbnail?')) {
                if (failImage) return { ok: false, status: 503 };
                return { ok: true, blob: async () => ({}) };
            }
            if (url.startsWith('results/pool.json')) {
                const item = await poolResponses.shift();
                if (item instanceof Error) throw item;
                return { ok: true, json: async () => item };
            }
            const item = statuses.shift();
            return { ok: true, status: item.http || 200, json: async () => item };
        },
        setInterval(handler, delay) {
            const id = ++nextTimerId;
            timers.set(id, { handler, delay });
            return id;
        },
        clearInterval(id) { timers.delete(id); cleared = true; },
    };
    vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../script.js'), 'utf8'), context);
    context.downloadFile = (content, filename, type) => { downloads.push({ content, filename, type }); };
    return {
        elements,
        requests,
        revoked,
        downloads,
        async start() { elements.get('macList').value = 'Test'; await events['submitMacListBtn:click'](); },
        async openResults() {
            await events['resultsTab:click']({ target: createElement('button', 'resultsTab') });
        },
        async openPool() {
            await events['poolTab:click']({ target: createElement('button', 'poolTab') });
            await new Promise(resolve => setImmediate(resolve));
        },
        async openUpload() {
            await events['uploadTab:click']({ target: createElement('button', 'uploadTab') });
        },
        async tick() {
            const timer = [...timers.values()].find(item => item.delay === 5000);
            assert.ok(timer);
            await timer.handler();
        },
        async tickPool() {
            const timer = [...timers.values()].find(item => item.delay === 15000);
            assert.ok(timer);
            await timer.handler();
        },
        hasPoolTimer() { return [...timers.values()].some(item => item.delay === 15000); },
        logout() { events['logoutBtn:click'](); },
        clear() { events['refreshBtn:click'](); },
        filter() { events['filterRuntime:input'](); },
        downloadTxt() { events['downloadTxtBtn:click'](); },
        downloadJson() { events['downloadJsonBtn:click'](); },
        state() {
            return vm.runInContext('({ currentUploadId, thumbnailTestState, currentResults, adminPoolResults })', context);
        },
        isCleared() { return cleared; },
    };
}

test('refreshes the open pool automatically and reports temporary refresh errors', async () => {
    const entry = { mac: '00:1A:79:00:00:01', portal: 'https://example.test', runtime_days: 7 };
    const app = createApp([], {
        admin: true,
        poolResponses: [[], [entry], new Error('offline'), [entry]],
    });

    await app.openPool();
    assert.match(app.elements.get('poolStatus').textContent, /^0 gespeicherte/);
    assert.equal(app.elements.get('downloadPoolBtn').disabled, true);
    assert.equal(app.hasPoolTimer(), true);

    await app.tickPool();
    assert.match(app.elements.get('poolStatus').textContent, /^1 gespeicherte/);
    assert.equal(app.elements.get('downloadPoolBtn').disabled, false);
    assert.equal(app.state().adminPoolResults.length, 1);

    await app.tickPool();
    assert.match(app.elements.get('poolStatus').textContent, /Aktualisierung fehlgeschlagen.*letzten Stand/);
    assert.equal(app.state().adminPoolResults.length, 1);

    await app.tickPool();
    assert.match(app.elements.get('poolStatus').textContent, /^1 gespeicherte/);
    await app.openUpload();
    assert.equal(app.hasPoolTimer(), false);
    assert.equal(app.requests.filter(request => request.url.startsWith('results/pool.json')).length, 4);
});

test('ignores a pool response received after logout', async () => {
    let resolvePool;
    const pending = new Promise(resolve => { resolvePool = resolve; });
    const app = createApp([], { admin: true, poolResponses: [pending] });

    await app.openPool();
    app.logout();
    resolvePool([{ mac: '00:1A:79:00:00:01', portal: 'https://example.test', runtime_days: 7 }]);
    await new Promise(resolve => setImmediate(resolve));

    assert.equal(app.hasPoolTimer(), false);
    assert.equal(app.state().adminPoolResults.length, 0);
    assert.equal(app.elements.get('downloadPoolBtn').disabled, true);
});

test('refreshing the pool preserves current image results', async () => {
    const entry = {
        mac: '00:1A:79:00:00:01', portal: 'https://example.test', runtime_days: 7, channel_count: 5,
    };
    const app = createApp([
        { status: 'complete', tested: 1, working: [entry] },
        {
            status: 'complete', thumbnailTestStatus: 'complete', thumbnailTested: 1, tested: 1,
            working: [{ ...entry, thumbnailAvailable: true, thumbnail: 'thumbnails/0123456789abcdef.jpg' }],
        },
    ], { admin: true, poolResponses: [[], [entry]] });

    await app.start();
    await app.tick();
    await app.openResults();
    await app.openPool();
    await app.tickPool();
    await app.openResults();

    assert.equal(app.state().currentResults.length, 1);
    assert.match(app.elements.get('resultsList').children[0].innerHTML, /src="blob:thumbnail-1"/);
    assert.deepEqual(app.revoked, []);
    assert.equal(app.requests.filter(request => request.url.includes('/thumbnail-test')).length, 1);
});

test('keeps pool information out of the results page', () => {
    const html = fs.readFileSync(path.join(__dirname, '../index.html'), 'utf8');
    const section = html.slice(html.indexOf('<div id="results"'), html.indexOf('<div id="pool"'));
    const visibleText = section.replace(/<[^>]*>/g, '');
    assert.doesNotMatch(visibleText, /pool/i);
});

test('shows progress and estimated time before final result', async () => {
    const app = createApp([
        { http: 202 },
        { status: 'processing', tested: 0, total: 4, elapsedSeconds: 2 },
        { status: 'processing', tested: 2, total: 4, elapsedSeconds: 20 },
        { status: 'complete', tested: 4, working: [] },
    ]);
    await app.start();
    assert.equal(app.elements.get('runStatus').classList.contains('is-loading'), true);
    await app.tick();
    await app.tick();
    assert.match(app.elements.get('runStatus').textContent, /0 von 4.*noch nicht schätzbar/);
    await app.tick();
    assert.match(app.elements.get('runStatus').textContent, /2 von 4.*Laufzeit: 20 Sek\..*Dauert voraussichtlich noch ca\. 20 Sekunden/);
    await app.tick();
    assert.match(app.elements.get('runStatus').innerHTML, /0 von 4/);
    assert.equal(app.isCleared(), true);
    assert.equal(app.elements.get('runStatus').classList.contains('is-loading'), false);
});

test('results downloads include only image-confirmed entries that match filters', async () => {
    const entries = [
        { mac: '00:1A:79:00:00:01', portal: 'https://example.test', runtime_days: 7, channel_count: 5 },
        { mac: '00:1A:79:00:00:02', portal: 'https://example.test', runtime_days: 9, channel_count: 5 },
        { mac: '00:1A:79:00:00:03', portal: 'https://example.test', runtime_days: 1, channel_count: 5 },
    ];
    const app = createApp([
        { status: 'complete', tested: 3, working: entries },
        {
            status: 'complete', thumbnailTestStatus: 'complete', thumbnailTested: 3, tested: 3,
            working: [
                { ...entries[0], thumbnailAvailable: true, thumbnail: 'thumbnails/0123456789abcdef.jpg' },
                { ...entries[1], thumbnailAvailable: false },
                { ...entries[2], thumbnailAvailable: true, thumbnail: 'thumbnails/fedcba9876543210.jpg' },
            ],
        },
    ]);

    await app.start();
    await app.tick();
    assert.match(app.elements.get('resultsList').children[1].innerHTML, /⏳ Bildtest offen/);
    assert.equal(app.elements.get('downloadTxtBtn').disabled, true);
    app.downloadTxt();
    assert.equal(app.downloads.length, 0);

    await app.openResults();
    assert.equal(app.elements.get('downloadTxtBtn').disabled, false);
    assert.match(app.elements.get('filterInfo').textContent, /2 davon mit erfolgreichem Bildtest/);
    assert.match(app.elements.get('resultsList').children[0].innerHTML, /✅ Bildtest OK/);
    assert.match(app.elements.get('resultsList').children[1].innerHTML, /result-status-error">❌ Kein geeignetes Bild/);
    app.elements.get('filterRuntime').value = '5';
    app.filter();
    assert.match(app.elements.get('filterInfo').textContent, /1 davon mit erfolgreichem Bildtest/);
    app.downloadTxt();
    app.downloadJson();
    assert.equal(app.downloads[0].content, '00:1A:79:00:00:01|https://example.test|7');
    const json = JSON.parse(app.downloads[1].content);
    assert.equal(json.length, 1);
    assert.equal(json[0].mac, entries[0].mac);
    assert.equal(json[0].thumbnailAvailable, true);

    app.elements.get('filterRuntime').value = '8';
    app.filter();
    assert.equal(app.elements.get('downloadTxtBtn').disabled, true);
    assert.equal(app.elements.get('downloadJsonBtn').disabled, true);
    app.downloadJson();
    assert.equal(app.downloads.length, 2);
});

test('marks an unavailable preview with a red cross after the image test', async () => {
    const entry = {
        mac: '00:1A:79:00:00:01', portal: 'https://example.test', runtime_days: 7, channel_count: 5,
    };
    const app = createApp([
        { status: 'complete', tested: 1, working: [entry] },
        {
            status: 'complete', thumbnailTestStatus: 'complete', thumbnailTested: 1, tested: 1,
            working: [{ ...entry, thumbnailAvailable: true, thumbnail: 'thumbnails/0123456789abcdef.jpg' }],
        },
    ], { failImage: true });

    await app.start();
    await app.tick();
    await app.openResults();
    assert.match(app.elements.get('resultsList').children[0].innerHTML, /result-status-error">❌ Bild nicht abrufbar/);
    assert.equal(app.elements.get('downloadTxtBtn').disabled, true);
    app.downloadTxt();
    assert.equal(app.downloads.length, 0);
});

test('excludes an invalid or undecodable preview from results downloads', async () => {
    const entry = {
        mac: '00:1A:79:00:00:01', portal: 'https://example.test', runtime_days: 7, channel_count: 5,
    };
    const app = createApp([
        { status: 'complete', tested: 1, working: [entry] },
        {
            status: 'complete', thumbnailTestStatus: 'complete', thumbnailTested: 1, tested: 1,
            working: [{ ...entry, thumbnailAvailable: true, thumbnail: 'thumbnails/0123456789abcdef.jpg' }],
        },
    ], { invalidImage: true });

    await app.start();
    await app.tick();
    await app.openResults();
    assert.match(app.elements.get('resultsList').children[0].innerHTML, /❌ Bild nicht abrufbar/);
    assert.equal(app.elements.get('downloadTxtBtn').disabled, true);
    assert.deepEqual(app.revoked, ['blob:thumbnail-1']);
    app.downloadTxt();
    assert.equal(app.downloads.length, 0);
});

test('does not confirm an entry with an invalid thumbnail path', async () => {
    const entry = {
        mac: '00:1A:79:00:00:01', portal: 'https://example.test', runtime_days: 7, channel_count: 5,
    };
    const app = createApp([
        { status: 'complete', tested: 1, working: [entry] },
        {
            status: 'complete', thumbnailTestStatus: 'complete', thumbnailTested: 1, tested: 1,
            working: [{ ...entry, thumbnailAvailable: true, thumbnail: 'invalid.jpg' }],
        },
    ]);

    await app.start();
    await app.tick();
    await app.openResults();
    assert.match(app.elements.get('resultsList').children[0].innerHTML, /❌ Bild nicht abrufbar/);
    assert.equal(app.elements.get('downloadTxtBtn').disabled, true);
});

test('reports invalid progress rather than showing an incorrect estimate', async () => {
    const app = createApp([{ status: 'processing', tested: 5, total: 4, elapsedSeconds: 3 }]);
    await app.start();
    await app.tick();
    assert.match(app.elements.get('runStatus').textContent, /Ungueltiger Testfortschritt/);
    assert.equal(app.isCleared(), true);
    assert.equal(app.elements.get('runStatus').classList.contains('is-loading'), false);
});

test('keeps the initial upload summary free of thumbnail previews', async () => {
    const app = createApp([{
        status: 'complete',
        tested: 1,
        working: [{
            mac: '00:1A:79:00:00:01',
            portal: 'https://example.test',
            runtime_days: 7,
            channel_count: 5,
        }],
    }]);
    await app.start();
    await app.tick();

    const uploadResultList = app.elements.get('runStatus').children
        .find(child => child.className === 'upload-result-list');
    assert.ok(uploadResultList);
    assert.equal(
        uploadResultList.children.some(item => item.children.some(child => child.tagName === 'IMG')),
        false,
    );
    assert.equal(app.requests.some(request => request.url.includes('/thumbnail-test')), false);
});

test('starts the image test only when the results tab is opened', async () => {
    const app = createApp([
        {
            status: 'complete',
            tested: 1,
            working: [{
                mac: '00:1A:79:00:00:01',
                portal: 'https://example.test',
                runtime_days: 7,
                channel_count: 5,
            }],
        },
        {
            status: 'complete',
            thumbnailTestStatus: 'complete',
            thumbnailTested: 1,
            tested: 1,
            working: [{
                mac: '00:1A:79:00:00:01',
                portal: 'https://example.test',
                runtime_days: 7,
                channel_count: 5,
                thumbnail: 'thumbnails/0123456789abcdef.jpg',
                thumbnailAvailable: true,
            }],
        },
    ]);
    await app.start();
    await app.tick();
    assert.equal(app.requests.some(request => request.url.includes('/thumbnail-test')), false);

    await app.openResults();
    assert.equal(app.requests.some(request => request.url.includes('/thumbnail-test')), true);
    assert.deepEqual(app.requests.map(request => request.method), ['POST', 'GET', 'POST', 'GET', 'GET']);
    assert.match(app.elements.get('thumbnailTestStatus').textContent, /Bildtest abgeschlossen/);
    assert.equal(app.state().currentUploadId, 'abc');
    assert.equal(app.state().currentResults[0].thumbnailAvailable, true);
    assert.match(
        app.elements.get('resultsList').children[0].innerHTML,
        /src="blob:thumbnail-1"/,
    );
    app.filter();
    assert.equal(app.requests.filter(request => request.url.includes('/thumbnail?')).length, 1);
    app.clear();
    assert.deepEqual(app.revoked, ['blob:thumbnail-1']);
});
