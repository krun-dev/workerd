# workerd

基于官方 [Cloudflare workerd](https://github.com/cloudflare/workerd)，以尽量少的改动满足部署需求。官方源码通过 submodule 固定版本，所需改动以补丁维护。

当前基线为 [v1.20261225.1](https://github.com/cloudflare/workerd/releases/tag/v1.20261225.1)。从兼容日期 `2026-12-22` 起，官方默认支持 `redirect: "error"`。更早的日期需显式启用 `fetch_redirect_error`，仅启用 `nodejs_compat` 不会改变这一行为。

## 已实现能力

资源限制扩展复用 workerd 的限额与生命周期接口；CPU 指标通过请求观察器和 streaming tail 输出。CPU 和内存预算均为实验性能力，默认关闭，可以单独或同时启用。

| 能力 | 行为 |
| --- | --- |
| 请求 CPU 预算 | 按请求执行上下文累计执行线程的 CPU 时间，不计入等待 I/O 或其他 Worker 执行的时间；超限后中断当前 JavaScript 执行。它限制累计 CPU 时间，不限制 CPU 使用百分比。 |
| 请求 CPU 指标 | 将执行线程的 CPU 时间写入 streaming tail 的 `outcome.cpuTime`（毫秒，支持小数），可单独启用，无需启用 CPU 预算。 |
| 启动 CPU 预算 | 限制模块初始化及动态导入阶段的 JavaScript CPU 时间，避免初始化死循环。 |
| isolate 内存预算 | 按 V8 报告的 JS 堆与外部内存计量，包括 ArrayBuffer backing store；同一 isolate 的并发请求共享额度，各 isolate 分别限制。 |
| isolate 内存指标 | `WorkerLoader.getMemoryUsage()` 返回该 Loader 中具名 Worker 最近采集到的 V8 堆和外部内存字节数。采集可独立于限额开启。 |
| V8 多 cage | 每个新建的 Worker isolate group 使用独立的指针压缩地址空间；多个 Worker 不再共用一个 4 GiB 的 V8 堆 cage。每个 group 自身仍受 cage 大小约束。 |
| 内存超限延迟销毁 | 旧实例停止接单，允许在途请求和后台任务在宽限期内完成，完成后提前清理；到期或内存继续增长超过紧急阈值时强制终止。没有后续请求也会清理旧实例。 |
| 按需重新加载 | 内存超限实例清理后，后续请求通过原配置创建新实例，重新初始化全局状态；退出期间的新请求等待，并发请求共享一次重建。不会自动重放失败请求。 |
| 连接与资源清理 | 强制取消在途任务、后台任务和可撤销连接，释放入口引用与 isolate；支持普通 HTTP、流式响应、WebSocket 和 service binding `fetch()` 的相关路径。 |
| Linux AMD64 构建与发版 | GitHub Actions 构建、测试后发布 `workerd-linux-64.gz`；版本沿用上游版本并追加 `-krun.N`，同一上游版本递增，更换上游版本后从 `-krun.0` 开始。 |

以上描述当前 `main` 的能力。内存预算尚未包含在 `v1.20260920.1-krun.0` 的已发布二进制中；各版本包含的改动见 [CHANGES.md](CHANGES.md)。

## 配置与运行

如需超限后立即终止实例，可直接配置官方的 `limits.memoryMb`。如需等待在途请求完成，请使用下面的实验性内存预算。两种内存上限互斥，详见[内存策略](docs/memory-limit.md)。

进程中的各 Worker 默认使用相同的预算配置，分别计量。可单独指定一个受信任的静态服务入口，按每轮 JS 执行限制 CPU。

| 环境变量 | 默认值 | 说明 |
| --- | --- | --- |
| `WORKERD_EXPERIMENTAL_CPU_MS` | `0` | 请求 CPU 预算，单位 ms；`0` 关闭，最大 `3600000`。 |
| `WORKERD_EXPERIMENTAL_CPU_TURN_SERVICE` | 未设置 | 静态服务名，需与下项同时指定。 |
| `WORKERD_EXPERIMENTAL_CPU_TURN_ENTRYPOINT` | 未设置 | 该服务的具名入口，支持逗号分隔多个名称（自动忽略首尾空白与空项）。只匹配完整名称，默认入口、Actor 和动态 Worker 始终按请求累计。 |
| `WORKERD_EXPERIMENTAL_CPU_METRICS` | `0` | 设置为 `1` 时，在未设置 CPU 预算时也计量请求 CPU 时间；开启 CPU 预算时自动计量。 |
| `WORKERD_EXPERIMENTAL_STARTUP_CPU_MS` | `1000` | 启动及动态导入 CPU 预算，单位 ms；仅在请求 CPU 预算开启时生效，范围 `1..3600000`。 |
| `WORKERD_EXPERIMENTAL_CPU_POLL_MS` | `10` | CPU watchdog 检查间隔，单位 ms，范围 `1..100`；实际中断时间可能超过预算。 |
| `WORKERD_EXPERIMENTAL_MEMORY_MB` | `0` | 每个 isolate 的内存预算，单位 MiB；`0` 关闭，开启时范围 `16..2048`。 |
| `WORKERD_EXPERIMENTAL_MEMORY_METRICS` | `0` | 设置为 `1` 时，为动态 Worker 在启动、执行及 GC 的安全点采样，仅对本 Loader 中已启动的具名 Worker 返回数据。 |
| `WORKERD_EXPERIMENTAL_MEMORY_DRAIN_MS` | `5000` | 内存超限后的最长等待时间，单位 ms，范围 `0..60000`；`0` 表示立即终止。 |

例如，限制请求 CPU 时间为 50 ms、每个 isolate 内存为 128 MiB，并允许超限实例最多等待 5 秒：

```sh
WORKERD_EXPERIMENTAL_CPU_MS=50 \
WORKERD_EXPERIMENTAL_MEMORY_MB=128 \
WORKERD_EXPERIMENTAL_MEMORY_DRAIN_MS=5000 \
./workerd serve config.capnp
```

例如，给平台的管理入口按每轮 JS 执行分配 200 ms，同时给业务请求分配累计 200 ms 的预算。

```sh
WORKERD_EXPERIMENTAL_CPU_MS=200 \
WORKERD_EXPERIMENTAL_CPU_TURN_SERVICE=entry \
WORKERD_EXPERIMENTAL_CPU_TURN_ENTRYPOINT=Management,Private,IsolateActivity \
./workerd serve config.capnp
```

受信任入口返回事件循环后，下次进入 JS 时重新获得预算。同步调用、嵌套进入和本轮微任务共用额度，
单纯 `await Promise.resolve()` 不会重置预算。CPU 指标仍累计所有轮次。该策略允许通过定时器等多次唤醒的任务
累计消耗超过单次请求的额度，仅适合平台管理代码。未指定上述两项时，所有入口保留按请求累计的行为。

CPU 超限中断当前执行，不自动重建整个 isolate。内存超限则淘汰旧 isolate；强制终止时，尚未发送响应头的 HTTP 请求返回 `503`，已开始的流式响应和 WebSocket 只能中断连接。

## 支持范围与限制

- 构建和发版目标为 **Linux AMD64**，采用 Ubuntu 24.04 构建容器与上游固定的工具链和 sysroot。静态链接仅完成独立实验，尚未接入正式发行流程，见 [静态链接验证](docs/static-linking.md)。
- 内存预算已验证静态和动态加载的 JavaScript Worker、Workers RPC 和 streaming tail；超限时会取消未结束的会话。**开启内存预算时拒绝 Durable Object / Workflow 配置和其他未纳入生命周期管理的 CustomEvent**；Python、Inspector 等路径尚未验证。
- 内存计量不覆盖所有原生分配，也不是 RSS 硬上限。预算以上保留 16 MiB 紧急余量，检测和中断仍可能超调；销毁 isolate 后，分配器也可能保留空闲内存供复用。
- 多 cage 会增加虚拟地址空间预留和每个 isolate 的内存开销；应同时监控进程 RSS、Pod 内存和虚拟地址空间，并按实际 Worker 数量和负载进行容量测试。
- CPU 时间只覆盖 Worker 执行线程中的请求执行，不包含启动和其他操作系统线程；尾部事件或采集数据丢失时会少记，适用于监控而非结算。
- 同步 JavaScript 阻塞事件循环时，仍可能影响其他业务直至中断；这些预算不提供完整的进程级资源隔离，也不保证业务 `finally` 或 JS disposer 执行。

内存退出、重建、watchdog 和连接清理的详细说明见 [内存预算文档](docs/memory-limit.md)。

## 上游升级与补丁维护

升级时从官方发布标签重新整理 CPU 预算、内存预算和资源指标三个主题。将修复合入对应主题，移除上游已覆盖的差异，再整体导出补丁。具体步骤和验收标准见[升级 workerd 与维护补丁](docs/patch-maintenance.md)。

## 构建与验证

需要 Git、Python 3 和 Docker，在 Linux AMD64 环境运行：

```sh
git submodule update --init --recursive
python3 scripts/distro.py build
python3 scripts/distro.py test
```

已预装与 `docker/Dockerfile.build` 相同工具和固定版本 Bazel 的 Linux 构建容器可设置 `WORKERD_BUILD_NATIVE=1`，直接运行上述命令，无需 Docker 守护进程。仅在隔离、无凭据的构建环境中启用。

构建从干净的官方源码应用补丁；发布流程要求测试通过，并核对源码、构建记录与被测试二进制的哈希。

GitHub 托管 runner 使用 Actions Cache 同时保存 Bazel 编译产物（`actions`）与外部依赖归档（`repository`）。两类缓存均按架构、上游版本和构建工具链复用，快照体积受限以留在 10 GiB 仓库配额内；`main` 上的构建更新可供其他分支和标签读取的缓存。每次构建仍会运行二进制回归测试。常驻 runner 可通过 `WORKERD_BUILD_CACHE` 使用自己的持久盘。

同一份源码已经通过完整构建时，发版可通过 `reuse_run_id` 使用该次验证的制品。

## 目录结构

```text
upstream/workerd/        官方源码 submodule
patches/                自维护补丁及应用顺序
scripts/                版本管理、构建、测试和打包脚本
docker/                 Linux AMD64 构建环境
tests/                  测试脚本与 Worker 示例
docs/                   实验和验证记录
.github/workflows/      GitHub 检查及 Release 构建流程
VERSION                 上游版本 + krun 修订号
CHANGES.md              版本变更记录
LICENSE                 许可证
.build/                 临时源码、缓存和构建记录（不提交）
dist/                   二进制及打包产物（不提交）
```
