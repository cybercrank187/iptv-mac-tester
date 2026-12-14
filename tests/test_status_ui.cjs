const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

function createApp(statuses) {
    const elements = new Map();
    const events = {};
    let tick;
    let cleared = false;
    const document = {
        getElementById(id) {
            if (!elements.has(id)) {
                const classes = new Set();
                elements.set(id, {
                    addEventListener(type, handler) { events[`${id}:${type}`] = handler; },
                    classList: {
                        add(name) { classes.add(name); },
                        remove(name) { classes.delete(name); },
                        contains(name) { return classes.has(name); },
                        toggle(name, force) {
                            if (force) classes.add(name);
                            else classes.delete(name);
                        },
                    },
                });
            }
            return elements.get(id);
        },
        querySelectorAll() { return []; },
        body: { classList: { toggle() {}, contains() { return false; } } },
    };
    const context = {
        document, navigator: {},
        window: { addEventListener() {}, MAC_UPLOAD_ENDPOINT: 'https://example.test/api/upload' },
        localStorage: { getItem() { return null; }, setItem() {} },
        TextEncoder, console, alert() {},
        fetch: async (url, options) => {
            if (options.method === 'POST') {
                return { ok: true, text: async () => JSON.stringify({ uploadId: 'abc', dispatchAccepted: true }) };
            }
            const item = statuses.shift();
            return { ok: true, status: item.http || 200, json: async () => item };
        },
        setInterval(handler, delay) { assert.equal(delay, 5000); tick = handler; return 1; },
        clearInterval() { cleared = true; },
    };
    vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../script.js'), 'utf8'), context);
    return {
        elements,
        async start() { elements.get('macList').value = 'Test'; await events['submitMacListBtn:click'](); },
        async tick() { await tick(); },
        isCleared() { return cleared; },
    };
}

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

test('reports invalid progress rather than showing an incorrect estimate', async () => {
    const app = createApp([{ status: 'processing', tested: 5, total: 4, elapsedSeconds: 3 }]);
    await app.start();
    await app.tick();
    assert.match(app.elements.get('runStatus').textContent, /Ungueltiger Testfortschritt/);
    assert.equal(app.isCleared(), true);
    assert.equal(app.elements.get('runStatus').classList.contains('is-loading'), false);
});
