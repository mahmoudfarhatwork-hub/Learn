const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const root = path.resolve(__dirname, '..');
const html = fs.readFileSync(path.join(root, 'web', 'index.html'), 'utf8');
const scriptMatch = html.match(/<script>([\s\S]*?)<\/script>/i);
assert.ok(scriptMatch, 'generated page must include its application script');

function createApp(fetchImpl = async () => { throw new Error('Unexpected network request'); }) {
  const elements = new Map();
  const document = {
    getElementById(id) {
      if (!elements.has(id)) {
        elements.set(id, { id, value: '', innerHTML: '', textContent: '', hidden: false, max: 0, valueAsNumber: 0 });
      }
      return elements.get(id);
    },
    querySelectorAll() { return []; },
    querySelector() { return null; },
  };
  const localStorage = { nyx: '{}', nyxs: '', nyxrunner: JSON.stringify({ url: 'http://127.0.0.1:8765', token: 'test-token' }) };
  const context = vm.createContext({ document, localStorage, URL, fetch: fetchImpl, scrollTo() {}, console, atob });
  new vm.Script(scriptMatch[1], { filename: 'web/index.html:inline-script' }).runInContext(context);
  return { context, document, elements, localStorage };
}

function plain(value) { return JSON.parse(JSON.stringify(value)); }

test('the application loads all 132 steps and 12 server-backed defensive labs', () => {
  const app = createApp();
  assert.equal(vm.runInContext('STEPS.length', app.context), 132);
  assert.equal(vm.runInContext('Object.keys(LABS).length', app.context), 12);
  assert.equal(vm.runInContext('first()', app.context), 0);
});


test('scenario checkpoint feedback explains incorrect answers', () => {
  const app = createApp();
  vm.runInContext('cur = STEPS.findIndex(step => step.id === "assessment_html")', app.context);
  const questions = plain(vm.runInContext('STEPS[cur].quiz', app.context));
  const wrongAnswers = questions.map(question => (question[2] + 1) % question[1].length);
  app.document.querySelectorAll = (selector) => selector === '.t' ? [{ checked: true }] : [];
  app.document.querySelector = (selector) => {
    const match = selector.match(/\[name=q(\d+)\]:checked/);
    return match ? { value: String(wrongAnswers[Number(match[1])]) } : null;
  };
  vm.runInContext('check()', app.context);
  const feedback = app.document.getElementById('out').textContent;
  assert.match(feedback, /الإجابة الصحيحة/);
  assert.match(feedback, /راجع الإجابات التالية/);
  assert.match(feedback, new RegExp(questions[0][1][questions[0][2]]));
});

test('HTML output helper escapes user-controlled markup', () => {
  const app = createApp();
  const escaped = vm.runInContext('esc(`<img src=x onerror="alert(1)">`)', app.context);
  assert.equal(escaped, '&lt;img src=x onerror=&quot;alert(1)&quot;&gt;');
});

test('security lab submissions call the local HTTP API, not a browser regex callback', async () => {
  const requests = [];
  const fetchMock = async (url, options = {}) => {
    requests.push({ url: String(url), options });
    return {
      ok: true,
      status: 200,
      json: async () => ({
        ok: true,
        status: 200,
        message: 'نجح الاختبار: الخادم منع قراءة سجل لا يملكه الحساب (403).',
        details: { control_status: 403 },
      }),
    };
  };
  const app = createApp(fetchMock);
  vm.runInContext('cur = STEPS.findIndex(step => step.lab === "idor")', app.context);
  app.document.getElementById('f0').value = '1002';
  await vm.runInContext('run()', app.context);
  assert.match(requests[0].url, /\/labs\/idor\/attempt$/);
  assert.equal(requests[0].options.headers['X-Nyx-Runner-Token'], 'test-token');
  assert.deepEqual(JSON.parse(requests[0].options.body).values, ['1002']);
  assert.match(app.document.getElementById('out').textContent, /منع قراءة سجل/);
  assert.equal(vm.runInContext('typeof LABS.idor.run', app.context), 'undefined');
});

test('runner page exposes language selector, code editor, and connection settings', () => {
  const app = createApp();
  vm.runInContext('runner()', app.context);
  assert.match(app.document.getElementById('v').innerHTML, /runner-code/);
  assert.match(app.document.getElementById('v').innerHTML, /runner-token/);
  assert.match(app.document.getElementById('v').innerHTML, /JavaScript/);
});

test('malformed JSON is handled by the mass-assignment lab without throwing', () => {
  const app = createApp();
  const result = plain(vm.runInContext('LABS.mass.run(["{"])', app.context));
  assert.equal(result[1], 0);
  assert.match(result[0], /JSON غير صالح/);
});

test('completing all saved steps displays a completion screen', () => {
  const app = createApp();
  vm.runInContext('done = Object.fromEntries(STEPS.map(step => [step.id, 1])); cur = first(); show();', app.context);
  assert.equal(vm.runInContext('cur', app.context), 132);
  assert.match(app.document.getElementById('v').innerHTML, /أكملت المسار بالكامل/);
});

test('Supabase sync blocks insecure remote HTTP endpoints before making a request', async () => {
  const app = createApp();
  for (const [id, value] of Object.entries({ u: 'http://example.supabase.co', k: 'sb_publishable_test', e: 'student@example.com', p: 'password' })) app.document.getElementById(id).value = value;
  await vm.runInContext('doSync()', app.context);
  assert.match(app.document.getElementById('out').textContent, /استخدم HTTPS للمشروعات البعيدة/);
});

test('Supabase sync uses an explicit conflict key and does not persist credentials', async () => {
  const requests = [];
  const fetchMock = async (url, options = {}) => {
    requests.push({ url: String(url), options });
    if (String(url).includes('/auth/v1/token')) return { ok: true, status: 200, text: async () => JSON.stringify({ access_token: 'temporary-token', user: { id: 'user-1' } }) };
    if (String(url).includes('/rest/v1/progress?select=done')) return { ok: true, status: 200, text: async () => '[]' };
    if (String(url).includes('on_conflict=user_id')) return { ok: true, status: 201, text: async () => '' };
    throw new Error(`Unexpected URL: ${url}`);
  };
  const app = createApp(fetchMock);
  for (const [id, value] of Object.entries({ u: 'https://example.supabase.co', k: 'sb_publishable_test', e: 'student@example.com', p: 'not-persisted-password' })) app.document.getElementById(id).value = value;
  await vm.runInContext('doSync()', app.context);
  assert.ok(requests.some(request => request.url.includes('on_conflict=user_id')));
  assert.ok(requests.some(request => request.url.includes('user_id=eq.user-1')), 'progress reads must be scoped to the authenticated user');
  assert.equal(app.document.getElementById('out').textContent, 'تم دمج التقدم المحلي مع تقدم الحساب ومزامنته.');
  assert.equal(app.document.getElementById('p').value, '');
  assert.equal(app.localStorage.nyxs.includes('student@example.com'), false);
  assert.equal(app.localStorage.nyxs.includes('not-persisted-password'), false);
});
