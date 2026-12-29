using W = import "/workerd/workerd.capnp";
const config :W.Config = (
  services = [
    (name = "probe", worker = (
      compatibilityDate = "2026-09-28",
      modules = [(name = "probe.js", esModule = embed "native-memory.js")],
      bindings = [
        (name = "STATIC", service = "limited"),
        (name = "LOADER", workerLoader = (limits = (memoryMb = 32))),
        (name = "SOURCE", text = embed "native-child.js")
      ]
    )),
    (name = "limited", worker = (
      compatibilityDate = "2026-09-28",
      limits = (memoryMb = 32),
      modules = [(name = "child.js", esModule = embed "native-child.js")]
    ))
  ]
);
