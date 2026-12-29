import assert from 'node:assert/strict';
import { WorkerEntrypoint } from 'cloudflare:workers';

let hits = 0;
export class Origin extends WorkerEntrypoint {
  fetch(request) {
    const { pathname, searchParams } = new URL(request.url);
    if (pathname === '/hits') return Response.json(hits);
    hits++;
    const status = Number(searchParams.get('status') || 200);
    const headers = searchParams.has('location') ? { Location: '/destination' } : {};
    return new Response(null, { status, headers });
  }
}

export default {
  async test(controller, env) {
    const url = 'https://example.invalid/';
    const init = { redirect: 'error' };
    if (!env.enabled) {
      assert.throws(() => new Request(url, init), TypeError);
      await assert.rejects(fetch(url, init), TypeError);
      assert.equal(await (await fetch(url + 'hits')).json(), 0);
    } else {
      const request = new Request(url, init);
      assert.equal(request.clone().redirect, 'error');
      assert.equal((await fetch(request)).status, 200);
      for (const status of [301, 302, 303, 307, 308]) {
        for (const suffix of ['', '&location']) {
          await assert.rejects(fetch(url + '?status=' + status + suffix, init), TypeError);
        }
      }
      assert.equal(await (await fetch(url + 'hits')).json(), 11);
      assert.equal((await fetch(url + '?status=304', init)).status, 304);
    }
    const redirect = url + '?status=302&location';
    assert.equal((await fetch(redirect, { redirect: 'manual' })).status, 302);
    assert.equal((await fetch(redirect, { redirect: 'follow' })).status, 200);
  },
};
