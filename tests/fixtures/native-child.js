let calls = 0;
export default {
  fetch(request) {
    if (new URL(request.url).pathname === '/retain') {
      globalThis.retained = new Uint8Array(40 * 1024 * 1024).fill(1);
    }
    return new Response(String(++calls));
  },
};
