# 升级 workerd 与维护补丁

每次升级从 Cloudflare 的正式发布标签开始，重新生成当前版本所需的全部差异。历史补丁留在发行仓库的 Git 历史中。`patches/series` 决定应用顺序，目录中只保留本次发行实际使用的补丁。

## 如何划分功能

| 应用顺序 | 职责 | 回归重点 |
| --- | --- | --- |
| `0001-cpu-budget.patch` | 请求和启动 CPU 预算、受信任入口按轮计费 | 超限中断、跨轮重置、非受信任入口仍按请求累计 |
| `0002-memory-budget.patch` | isolate 内存预算、重建、在途请求排空、具名动态实例代次上限 | 静态与动态 Worker 超限回收、并发请求、后台任务 |
| `0003-resource-metrics.patch` | streaming tail CPU 时间和 WorkerLoader 内存采样 | 关闭限额时单独采集、跨轮累计、排空期间的采样 |

同一功能的修复合入原主题。例如，修改 CPU 计费规则时重导第 1 份，调整跨轮统计时重导第 3 份。多个主题可以修改同一文件，必须按顺序应用。只有新增可独立维护和移除的能力才增加主题。若上游已完全覆盖某个主题，删除它并重新编号。三份是当前划分，数量随实际差异变化。

## 1. 确定上游版本和保留范围

在发行仓库根目录操作，先确认工作区和 submodule 干净。逐项对照上游源码与测试，记录每项能力采用上游实现、保留部分差异或继续维护的理由。检查兼容日期、默认开关、错误处理和资源回收语义。例如，原生重定向支持可以替代旧回移补丁，仍须测试旧日期、显式启用和新日期默认开启三条路径。

下面用 `v1.20261225.1` 示范。升级时换成目标标签。仅重组当前版本时跳过切换标签和 `next-version`，重复运行该命令会递增修订号。

```sh
git submodule update --init --recursive
tag=v1.20261225.1
git -C upstream/workerd fetch origin "refs/tags/$tag:refs/tags/$tag"
git -C upstream/workerd switch --detach "$tag"
git add upstream/workerd
python3 scripts/distro.py next-version
```

核对 `upstream/workerd/.bazelversion`、`docker/Dockerfile.build` 和工具链版本。将环境专用的镜像、下载源和凭据留在构建环境中。更新 `CHANGES.md`、行为文档和回归用例。

## 2. 在独立工作树中按主题重做

使用一个新的临时目录。以下命令在同一终端执行，`$port` 指向独立工作树，官方 submodule 保持干净。

```sh
mkdir -p .build
scratch=$(mktemp -d "$PWD/.build/upgrade.XXXXXX")
port="$scratch/source"
base=$(git rev-parse :upstream/workerd)
git -C upstream/workerd worktree add --detach "$port" "$base"
```

依次迁移仍需维护的主题。例如，先尝试应用 CPU 补丁。遇到冲突时对照新版实现手工迁移，避免把上游已实现的部分再次引入。

```sh
git -C "$port" apply --index "$PWD/patches/0001-cpu-budget.patch"
git -C "$port" diff --cached --check
git -C "$port" diff --cached
git -C "$port" commit -m 'Enforce CPU budgets'
```

按相同方式处理内存和指标。手工修改后先在临时工作树中暂存对应文件。每个主题最终保留一个提交，必要时用 `git -C "$port" rebase -i "$base"` 合并修复提交并调整顺序。仅整理补丁时，在重排前记录 `git -C "$port" rev-parse 'HEAD^{tree}'`，重排后核对树哈希完全相同。升级上游时源码会变化，应审查实际差异并验证行为。

## 3. 导出整套补丁

按临时工作树中的提交顺序传入主题名。删减主题时同步调整参数。

```sh
git -C "$port" log --reverse --oneline "$base..HEAD"
git -C "$port" diff --stat "$base" HEAD
python3 scripts/export_patches.py "$port" "$scratch/next" \
  cpu-budget memory-budget resource-metrics
cat "$scratch/next/series"
```

脚本从发行仓库暂存的 submodule 提交起步，检查线性历史和提交数，逐份输出修改统计。在临时 Git 索引中顺序回放，每步都比对对应提交的源码树。验证通过后写入新目录，已有目录不会被覆盖。导出结果只包含文件差异和顺序清单。

检查新补丁的功能边界、增删行数和多个主题重复修改的文件。确认无误后整体替换，旧目录留在临时目录中供比较。

```sh
mv patches "$scratch/previous" && mv "$scratch/next" patches
git add -A -- patches
git diff --cached --stat -- patches
git diff --cached --check
```

## 4. 验收与发布

```sh
python3 -m unittest discover -s tests -p 'test_*.py'
python3 scripts/distro.py prepare
git -C upstream/workerd status --porcelain
```

- `prepare` 从固定提交重新导出源码并按顺序应用补丁。重复条目、遗漏的补丁文件和应用失败都会阻止构建。官方 submodule 的状态输出应为空。
- 评审时说明上游版本、各主题的去留、补丁数量和净代码变化。仅整理补丁时附上新旧树哈希或干净源码目录的逐文件比较结果。
- 提交发行仓库中的完整变更后，在干净的 Linux AMD64 构建环境运行 `python3 scripts/distro.py release`。确认编译、重定向、原生内存回收、CPU、内存、动态加载和指标测试全部通过，在 `dist/` 下执行 `sha256sum -c *.sha256`。补丁清单和构建记录已变化时，重新生成制品。
- 确认导出结果已保存后，用 `git -C upstream/workerd worktree remove "$port"` 清理临时工作树。旧发行版本可通过 Git 恢复。
