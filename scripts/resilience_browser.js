/* Browser resilience suite: API down, first keystrokes on a fresh form, slow API + repeated clicks,
 * response lost after commit + retry (same Idempotency-Key, no duplicate), 503 + retry, field-level 422.
 * Needs a local API on :8000 (moto-backed, empty tables) and the static frontend on :3000.
 * Run: node scripts/resilience_browser.js */
const { chromium } = require('playwright');
const API = 'http://localhost:8000/api/v1';
const ok = (...a) => console.log('✔', ...a);
const lots = async () => (await (await fetch(API + '/inventory')).json()).lots.length;
(async () => {
  const b = await chromium.launch();
  const errors = [];
  const page = async (actor = 'organizer:demo') => {
    const c = await b.newContext({ viewport: { width: 1280, height: 900 } });
    await c.addInitScript(a => localStorage.setItem('warmchain.actor', a), actor);
    const p = await c.newPage(); p.on('pageerror', e => errors.push(e.message)); return p;
  };

  // 1. API completely down: every screen degrades gracefully
  const down = await page();
  await down.route('**/api/v1/**', r => r.abort('connectionrefused'));
  for (const path of ['/', '/donations/', '/requests/', '/tasks/', '/audit/']) {
    await down.goto('http://localhost:3000' + path);
    await down.getByText(/Cannot reach the WarmChain API/).first().waitFor({ timeout: 10000 });
  }
  ok('API down: all 5 screens show "Cannot reach the WarmChain API" (no blank page)');

  // 2a. Regression: the very first keystrokes on a fresh form are kept
  const fresh = await page();
  await fresh.goto('http://localhost:3000/donations/');
  await fresh.getByLabel('Quantity').pressSequentially('35');
  const v = await fresh.getByLabel('Quantity').inputValue();
  if (v !== '35') throw new Error('first keystrokes lost: field holds ' + JSON.stringify(v));
  await fresh.getByRole('button', { name: 'Confirm 1 row · 35 units' }).waitFor();
  ok('fresh form: typed "35", field holds "35", button shows 35 units');

  // 2. Slow API + double click: button locks, one effect
  const slow = await page();
  await slow.route('**/api/v1/donations/confirm', async r => { await new Promise(x => setTimeout(x, 1500)); await r.continue(); });
  await slow.goto('http://localhost:3000/donations/');
  await slow.getByLabel('Quantity').fill('7');
  const btn = slow.getByRole('button', { name: /Confirm 1 row/ });
  await slow.route('**/api/v1/donations/confirm', async r => { await new Promise(x => setTimeout(x, 3000)); await r.continue(); });
  await btn.click();
  const saving = slow.getByRole('button', { name: 'Saving…' });
  await saving.waitFor({ timeout: 2000 });
  if (!(await saving.isDisabled())) throw new Error('button not disabled while saving');
  await saving.click({ force: true, timeout: 500 }).catch(() => {});
  await saving.click({ force: true, timeout: 500 }).catch(() => {});
  await slow.getByText(/Saved 1 lot/).waitFor();
  if (await lots() !== 1) throw new Error('double click created ' + await lots());
  ok('slow API + triple click: button showed "Saving…", exactly 1 lot saved');

  // 3. Server commits, response lost; user retries with the same key -> replay, no duplicate
  const flaky = await page();
  let dropped = 0, keys = [];
  await flaky.route('**/api/v1/donations/confirm', async r => {
    keys.push(r.request().headers()['idempotency-key']);
    if (dropped === 0) { dropped++; await r.fetch(); return r.abort('connectionreset'); } // server DID save
    return r.continue();
  });
  await flaky.goto('http://localhost:3000/donations/');
  await flaky.getByLabel('Quantity').fill('9');
  await flaky.getByRole('button', { name: /Confirm 1 row/ }).click();
  await flaky.getByRole('button', { name: /Try again \(safe: applied at most once\)/ }).click();
  await flaky.getByText(/Saved 1 lot/).waitFor();
  if (keys.length !== 2 || keys[0] !== keys[1]) throw new Error('retry used a different key ' + keys);
  if (await lots() !== 2) throw new Error('lost response + retry created ' + (await lots() - 1) + ' lots');
  ok('response lost after commit → "Try again" reused the same Idempotency-Key → replayed, no duplicate (2 lots total)');

  // 4. 503 from the server: retry button shown, then succeeds
  const busy = await page();
  let n = 0;
  await busy.route('**/api/v1/requests', async r => {
    if (r.request().method() === 'POST' && n++ === 0)
      return r.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ error: { code: 'SERVICE_UNAVAILABLE', message: 'The database is temporarily unavailable. Please try again.' } }) });
    return r.continue();
  });
  await busy.goto('http://localhost:3000/requests/');
  await busy.getByLabel('Quantity needed').fill('12');
  await busy.getByRole('button', { name: 'Add', exact: true }).click();
  await busy.getByText(/temporarily unavailable/).waitFor();
  await busy.getByRole('button', { name: /Try again/ }).click();
  await busy.getByText(/^Added:/).waitFor();
  ok('503 → clear message + safe retry → request added');

  // 5. Validation errors from the server are shown per field
  const val = await page();
  await val.route('**/api/v1/donations/confirm', r => r.fulfill({ status: 422, contentType: 'application/json',
    body: JSON.stringify({ error: { code: 'VALIDATION_ERROR', message: 'Some fields are invalid.', details: { fields: [{ field: 'rows.0.quantity', message: 'Input should be less than or equal to 10000' }] } } }) }));
  await val.goto('http://localhost:3000/donations/');
  await val.getByLabel('Quantity').fill('5');
  await val.getByRole('button', { name: /Confirm 1 row/ }).click();
  await val.getByText('rows.0.quantity').waitFor();
  ok('server 422 → field-level message shown');

  const integ = await (await fetch(API + '/integrity')).json();
  ok('integrity after all failures:', integ.ok, `(${integ.lots} lots, ${integ.requests} requests)`);
  console.log('page errors:', errors);
  if (errors.length) process.exit(1);
  await b.close();
})().catch(e => { console.error('FAIL', e.message); process.exit(1); });
