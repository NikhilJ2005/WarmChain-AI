/* Demo rehearsal: drives the whole docs/DEMO_SCRIPT.md flow in a real browser.
 * Needs: a local API on :8000 with DEMO_RESET_KEY=warmchain-demo-local (AI may be faked),
 * the static frontend served on :3000, and Playwright (npm i -D playwright).
 * Run: node scripts/demo_rehearsal.js   (never point it at the live demo: it resets data) */
const { chromium } = require('playwright');
const API = 'http://localhost:8000/api/v1';
const step = (t, ...a) => console.log(`✔ [${t}]`, ...a);
const ctxFor = async (b, actor) => { const c = await b.newContext({ viewport: { width: 1280, height: 1000 }, deviceScaleFactor: 1 });
  await c.addInitScript(a => { if (!localStorage.getItem('warmchain.actor')) localStorage.setItem('warmchain.actor', a); }, actor); return c.newPage(); };
(async () => {
  const b = await chromium.launch();
  const left = await ctxFor(b, 'organizer:demo');
  left.on('dialog', d => d.accept());
  const errors = []; left.on('pageerror', e => errors.push(e.message));
  // Prep: reset from Demo controls
  await left.goto('http://localhost:3000/');
  await left.getByRole('button', { name: 'Demo controls…' }).click();
  await left.getByLabel('Demo key').fill('warmchain-demo-local');
  await left.getByRole('button', { name: 'Reset demo data' }).click();
  await left.getByText(/Reset complete/).waitFor(); step('prep', 'reset via Demo controls');
  // 0:00 dashboard
  await left.reload(); await left.getByText('▲ 30 short even after allocating all stock').waitFor();
  await left.getByText('All balances reconcile').waitFor(); step('0:00', 'dashboard 120 / 30 short / badge green');
  // 0:20 AI donation
  await left.goto('http://localhost:3000/donations/');
  await left.getByRole('textbox', { name: 'Donation message' }).fill('North received 15 jackets and 10 sweaters. More may come tomorrow.');
  await left.getByRole('button', { name: 'Read with AI' }).click();
  await left.getByText(/Drafted 2 rows/).waitFor();
  await left.getByRole('button', { name: /Confirm 2 rows · 25 units/ }).click();
  await left.getByText(/Saved 2 lots/).waitFor(); step('0:20', 'AI draft → confirm → saved');
  // 0:50 planner: approve Riverside then Old Town (blankets)
  await left.goto('http://localhost:3000/requests/');
  const plan = left.getByRole('region', { name: 'Allocation plan' });
  await plan.getByText('30 short after this plan').waitFor();
  await plan.locator('tbody tr', { hasText: 'Riverside' }).getByRole('button', { name: 'Approve' }).click();
  await plan.getByText(/Reserved 60 blankets/).waitFor();
  await plan.locator('tbody tr', { hasText: 'Old Town' }).filter({ hasText: 'Blanket' }).getByRole('button', { name: 'Approve' }).click();
  await plan.getByText(/Reserved 40 blankets/).waitFor(); step('0:50', 'approved Riverside 60 + Old Town 40');
  // 1:25 split screen
  await left.getByLabel('Acting as').selectOption('volunteer:v1');
  const right = await ctxFor(b, 'volunteer:v2');
  await left.goto('http://localhost:3000/tasks/'); await right.goto('http://localhost:3000/tasks/');
  const riv = p => p.locator('li', { hasText: 'Riverside Night Shelter' });
  await riv(left).getByRole('button', { name: 'Claim' }).waitFor(); await riv(right).getByRole('button', { name: 'Claim' }).waitFor();
  await riv(left).getByRole('button', { name: 'Claim' }).click();
  await riv(right).getByRole('button', { name: 'Claim' }).click();
  await right.getByText(/Already taken: this task is CLAIMED by v1/).waitFor();
  await left.getByRole('tab', { name: /My tasks/ }).click();
  await riv(left).getByRole('button', { name: 'Mark collected' }).click();
  await riv(left).getByRole('button', { name: 'Mark delivered' }).click();
  await left.getByText(/Delivered. Thank you!/).waitFor(); step('1:25', 'v2 rejected "Already taken by v1"; v1 delivered');
  // 2:05 race test on Old Town, then audit history
  await right.getByRole('button', { name: 'Start race' }).click();
  await right.getByText(/Exactly one winner/).waitFor(); step('2:05', 'race test: exactly one winner of 5');
  await left.goto('http://localhost:3000/audit/');
  await left.locator('tbody tr', { hasText: /delivered 60 blankets/i }).getByRole('button', { name: /^TASK-/ }).click();
  await left.waitForTimeout(800);
  const hist = (await left.locator('tbody tr td:nth-child(3)').allInnerTexts()).join(' ← ');
  if (!/Delivered ← Collected ← Claimed ← Approved/.test(hist)) throw new Error('history ' + hist);
  step('2:20', 'audit history', hist);
  const integ = await (await fetch(API + '/integrity')).json();
  step('2:35', 'integrity ok:', integ.ok, JSON.stringify(integ.tasks_by_status));
  console.log('page errors:', errors);
  await b.close();
})().catch(e => { console.error('FAIL', e.message); process.exit(1); });
