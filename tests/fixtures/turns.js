import { WorkerEntrypoint } from "cloudflare:workers";
import worker from "./worker-a.js";

export default worker;

export class Private extends WorkerEntrypoint {
  fetch(request) {
    return worker.fetch(request, this.env);
  }
}

export class Activity extends WorkerEntrypoint {
  fetch(request) {
    return worker.fetch(request, this.env);
  }
}

export class Management extends WorkerEntrypoint {
  fetch(request) {
    const url = new URL(request.url);
    if (url.pathname !== "/child") {
      return worker.fetch(request, this.env);
    }

    // The loader namespace and key yield the same name (test:entry) as the
    // static service. The child must still use a cumulative request budget.
    const child = this.env.LOADER.get("entry", () => ({
      compatibilityDate: "2026-09-28",
      mainModule: "child.js",
      globalOutbound: null,
      modules: {
        "worker-a.js": { js: this.env.SOURCE },
        "child.js": {
          js: `import { WorkerEntrypoint } from "cloudflare:workers";
            import worker from "./worker-a.js";
            export class Management extends WorkerEntrypoint {
              fetch(request) {
                return worker.fetch(request, this.env);
              }
            }`,
        },
      },
    }));
    url.pathname = "/chunks";
    return child.getEntrypoint("Management").fetch(url.toString());
  }
}
