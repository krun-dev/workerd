import assert from 'node:assert/strict';

const url = 'https://worker.invalid/';
const count = async worker => (await worker.fetch(url)).text();

export default {
  async test(controller, env) {
    const load = () => env.LOADER.get('child', () => ({
      compatibilityDate: '2026-09-28',
      mainModule: 'child.js',
      modules: { 'child.js': env.SOURCE },
    })).getEntrypoint();
    const old = load();
    assert.equal(await count(old), '1');
    assert.equal(await count(env.STATIC), '1');
    // An over-budget response may arrive before workerd checks retained bytes at JS exit.
    await old.fetch(url + 'retain').catch(() => {});
    assert.equal(await count(load()), '1');
    await assert.rejects(count(old));
    assert.equal(await count(env.STATIC), '2');
    await env.STATIC.fetch(url + 'retain').catch(() => {});
    assert.equal(await count(env.STATIC), '1');
    assert.equal(await count(load()), '2');
  },
};
