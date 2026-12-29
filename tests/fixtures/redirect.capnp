using W = import "/workerd/workerd.capnp";
const config :W.Config = (
  services = [
    (name = "opt-in", worker = (
      modules = .modules,
      compatibilityDate = "2026-09-28",
      compatibilityFlags = ["nodejs_compat", "fetch_redirect_error"],
      globalOutbound = (name = "current", entrypoint = "Origin"),
      bindings = [(name = "enabled", json = "true")]
    )),
    (name = "current", worker = (
      modules = .modules,
      compatibilityDate = "2026-12-22",
      globalOutbound = (name = "default", entrypoint = "Origin"),
      bindings = [(name = "enabled", json = "true")]
    )),
    (name = "default", worker = (
      modules = .modules,
      compatibilityDate = "2026-09-28",
      compatibilityFlags = ["nodejs_compat"],
      globalOutbound = (name = "opt-in", entrypoint = "Origin"),
      bindings = [(name = "enabled", json = "false")]
    ))
  ]
);
const modules :List(W.Worker.Module) = [
  (name = "redirect.js", esModule = embed "redirect.js")
];
