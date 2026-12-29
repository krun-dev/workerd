# Distribution changes

## Unreleased

- Forward test handlers through the revocable WebSocket wrapper when isolate memory budgets are enabled. Run the redirect suite with and without a memory budget.

- Consolidate the patch series into CPU budgets, memory budgets and resource metrics. Verify each topic against its source tree when regenerating patches.

- Update the official workerd submodule to [v1.20261225.1](https://github.com/cloudflare/workerd/releases/tag/v1.20261225.1) and Bazel to 9.4.0. Use upstream V8 16.1.169.4 and redirect handling. The `error` redirect mode is on by default from compatibility date 2026-12-22. Earlier dates require `fetch_redirect_error`.
- Use upstream isolate recycling for static Workers. Preserve opt-in draining, bounded overlap for named dynamic Workers and resource metrics. Use either upstream `limits.memoryMb` or the experimental memory budget for a Worker.
- Allow explicitly selected named entrypoints (comma-separated) on a static service to renew their CPU budget between event-loop turns. Preserve cumulative CPU metrics and request-wide enforcement for dynamically loaded Workers.
- Update V8 from 15.8.62.5 to 15.8.62.112 for upstream security fixes. Keep the workerd release and resource controls unchanged.
- Route new requests for a named dynamic Worker to a replacement isolate while accepted requests, response streams, and background tasks finish on the memory-retired isolate. Keep memory retirement to two live generations per name.
- Build V8 with multiple pointer-compression cages so that independently created Worker isolate groups do not share one 4 GiB heap address space. Each group retains its own cage limit.
- Expose opt-in V8 heap and external memory samples for successfully started, named dynamic workers in a WorkerLoader namespace.
- Report best-effort per-request execution-thread CPU time in streaming tail outcomes, with nanosecond transport precision and optional measurement without enforcement.
- Update the pinned official workerd release to v1.20261116.1 and port the CPU and memory budget patches to its Rust/C++ server architecture and pinned toolchain.
- Add opt-in per-isolate memory budgets for statically configured and dynamically loaded JavaScript Workers. Retire an exceeded isolate, cancel unfinished work when required, and reload it for later requests.
- Support Workers RPC and streaming tail sessions while a memory budget is active, including cancellation and bounded delivery of the memory-exceeded outcome. Durable Objects, Workflows, and other unmanaged CustomEvents remain unsupported with this budget. The budget measures V8 heap and external memory, not process RSS.
- Build and test Linux AMD64 natively, with CPU, memory, dynamic Worker isolation, and packaging checks in the release gate. Publish the upstream-compatible Linux AMD64 executable name.

## 1.20260920.1-krun.0

- Upgrade the pinned official release to v1.20260920.1 (90faec3319d87b3ca98f8f522a1cc4295538d5ef). The CPU budget patch applies unchanged.
- Build and test natively on Linux AMD64.
- Match upstream Release assets: workerd-linux-64.gz only; provenance and full packages remain in Actions artifacts.

## Versioning and packaging changes (previously unreleased)

- Preserve the exact upstream release version and append `-krun.N`, starting at zero for each new upstream version.
- Add `next-version` to increment the downstream revision or reset it when changing upstream, and validate VERSION against the pinned upstream tag.
- Publish `workerd-linux-64.gz` alongside the full distribution archive, following upstream's Linux binary naming.
- Keep the historical `1.20260916.1-cpu.1` release unchanged.

## 1.20260916.1-cpu.1

- Base: Cloudflare workerd v1.20260916.1, commit adda2635656d09e541b0feeea796da9d2a8bc10e.
- Add experimental per-request execution-thread CPU accounting and termination in the standalone server host.
- Add startup CPU budgeting and configurable watchdog polling; polling defaults to 10 ms.
- Runtime changes are limited to server.c++, BUILD.bazel and a new experimental-cpu-limit.h. V8 source is unchanged by this distribution.
- The distribution is maintained independently and is not an official Cloudflare release.
