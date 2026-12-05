const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { test } = require('node:test');

function setup(href = 'https://example.test/') {
  const calls = { history: [], fetch: [], forms: [], downloads: [], removed: [], revoked: [] };
  class TestURL extends URL {
    static createObjectURL(blob) { assert.equal(blob, 'export-data'); return 'blob:synthetic'; }
    static revokeObjectURL(url) { calls.revoked.push(url); }
  }
  const document = {
    body: { append() {} },
    createElement(tag) {
      return {
        children: [], append(child) { this.children.push(child); },
        submit() { calls.forms.push({ action: this.action, method: this.method,
          target: this.target, rel: this.rel,
          data: Object.fromEntries(this.children.map(input => [input.name, input.value])) }); },
        click() { calls.downloads.push({ href: this.href, filename: this.download }); },
        remove() { calls.removed.push(tag); },
      };
    },
  };
  const context = vm.createContext({ URL: TestURL, document,
    window: { location: { href }, history: { replaceState(...args) { calls.history.push(args); } } },
    fetch: async (...args) => {
      calls.fetch.push(args);
      return { ok: true, blob: async () => 'export-data' };
    },
    setTimeout(callback) { callback(); },
  });
  const source = fs.readFileSync(path.join(__dirname, '../static/location-privacy.js'), 'utf8');
  const privacy = vm.runInContext(source + '\nQuasiHexPrivacy;', context);
  return { privacy, calls, context };
}

test('legacy values are consumed once and removed from the current URL', () => {
  const { privacy, calls } = setup('https://example.test/?lat=0&lon=0&name=synthetic&south=1&zoom=18&keep=yes#help');
  assert.deepEqual(calls.history, [[null, '', '/?keep=yes#help']]);
  assert.equal(privacy.takeInitialLocation().name, 'synthetic');
  assert.equal(privacy.takeInitialLocation().name, undefined);
  assert.equal(setup().calls.history.length, 0);
});

test('API places sensitive values in a no-store JSON body and preserves cancellation', async () => {
  const { privacy, calls } = setup();
  const signal = { testSignal: true };
  await privacy.api('/api/name', { lat: 0, lon: 0 }, { signal });
  const [url, options] = calls.fetch[0];
  assert.equal(url, '/api/name');
  assert.equal(options.method, 'POST');
  assert.equal(options.cache, 'no-store');
  assert.equal(options.headers['Content-Type'], 'application/json');
  assert.equal(options.signal, signal);
  assert.deepEqual(JSON.parse(options.body), { lat: 0, lon: 0 });
  assert.equal(calls.history.length, 0);
});

test('detailed map uses a cleaned-up POST form with no query and no opener', () => {
  const { privacy, calls } = setup();
  privacy.openMap({ lat: 0, lon: 0, zoom: 18 });
  assert.deepEqual(calls.forms, [{ action: '/hex-view', method: 'POST', target: '_blank',
    rel: 'noopener', data: { lat: '0', lon: '0', zoom: '18' } }]);
  assert.deepEqual(calls.removed, ['form']);
});

test('exports download a blob instead of navigating to a location-bearing URL', async () => {
  const { privacy, calls } = setup();
  await privacy.download('/api/export/csv', { south: 0, west: 0, north: 1, east: 1 }, 'cells.csv');
  assert.equal(calls.fetch[0][0], '/api/export/csv');
  assert.deepEqual(calls.downloads, [{ href: 'blob:synthetic', filename: 'cells.csv' }]);
  assert.deepEqual(calls.revoked, ['blob:synthetic']);
  assert.deepEqual(calls.removed, ['a']);
});

test('export failures do not create misleading downloads', async () => {
  const { privacy, calls, context } = setup();
  context.fetch = async () => ({ ok: false, status: 400 });
  await assert.rejects(privacy.download('/api/export/csv', {}, 'cells.csv'), /Export failed \(400\)/);
  assert.equal(calls.downloads.length, 0);
});

test('viewport bodies preserve antimeridian and full-world semantics', () => {
  const context = vm.createContext({});
  const source = fs.readFileSync(path.join(__dirname, '../static/map-grid.js'), 'utf8');
  const mapApi = vm.runInContext(source + '\nQuasiHexMap;', context);
  const map = (west, east) => ({ getBounds: () => ({ getSouth: () => 0,
    getNorth: () => 1, getWest: () => west, getEast: () => east }) });
  const wrapped = mapApi.viewportValues(map(179, 181));
  assert.equal(wrapped.west, 179);
  assert.equal(wrapped.east, -179);
  const world = mapApi.viewportValues(map(-190, 190));
  assert.equal(world.west, -180);
  assert.equal(world.east, 180);
});
