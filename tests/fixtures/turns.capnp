using W = import "/workerd/workerd.capnp";
const config :W.Config = (
  services = [
    (name = "test:entry", worker = (
      compatibilityDate = "2026-09-28",
      compatibilityFlags = ["experimental"],
      modules = [
        (name = "turns.js", esModule = embed "turns.js"),
        (name = "worker-a.js", esModule = embed "worker-a.js"),
        (name = "bad-module.js", esModule = embed "bad-module.js")
      ],
      bindings = [
        (name = "LOADER", workerLoader = (id = "test")),
        (name = "SOURCE", text = embed "worker-a.js")
      ]
    ))
  ],
  sockets = [
    (name = "ordinary", address = "127.0.0.1:18871", http = (), service = "test:entry"),
    (name = "trusted", address = "127.0.0.1:18872", http = (),
      service = (name = "test:entry", entrypoint = "Management")),
    (name = "private", address = "127.0.0.1:18873", http = (),
      service = (name = "test:entry", entrypoint = "Private")),
    (name = "activity", address = "127.0.0.1:18874", http = (),
      service = (name = "test:entry", entrypoint = "Activity"))
  ]
);
