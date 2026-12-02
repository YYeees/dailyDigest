// node cron-trigger/test.mjs —— 不联网，用假 fetch 验证请求格式和重试逻辑
import assert from 'node:assert/strict';
import { dispatch } from './src/index.js';

const env = { REPO: 'YYeees/dailyDigest', WORKFLOW: 'digest.yml', REF: 'main', GITHUB_TOKEN: 'x' };
globalThis.setTimeout = (f) => f(); // 跳过退避等待

const seq = (...codes) => { const calls = []; const f = async (url, init) => { calls.push({ url, init }); const s = codes.shift(); return { status: s, text: async () => 'body' }; }; f.calls = calls; return f; };

let f = seq(204);
await dispatch(env, f);
assert.equal(f.calls[0].url, 'https://api.github.com/repos/YYeees/dailyDigest/actions/workflows/digest.yml/dispatches');
assert.equal(f.calls[0].init.headers.Authorization, 'Bearer x');
assert.ok(f.calls[0].init.headers['User-Agent']);
assert.deepEqual(JSON.parse(f.calls[0].init.body), { ref: 'main' });

f = seq(502, 204); await dispatch(env, f); assert.equal(f.calls.length, 2);
f = seq(401); await assert.rejects(dispatch(env, f), /401/); assert.equal(f.calls.length, 1);
f = seq(500, 500, 500); await assert.rejects(dispatch(env, f), /500/); assert.equal(f.calls.length, 3);
console.log('ok');
