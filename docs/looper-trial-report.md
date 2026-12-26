# Looper v0.17.5 试跑总结报告

- **试跑仓库**：`https://github.com/waitforcopilot/digitwin-gas-station-sr`（公开仓库，默认分支 `dev`）
- **试跑 PR**：`https://github.com/waitforcopilot/digitwin-gas-station-sr/pull/1`（分支 `looper-trial/calibration-input`，`OPEN`，非草稿，未合并）
- **报告生成时间**：`2026-12-26 20:47 CST`（北京时间）

---

## 1. 一句话结论与适用范围

**结论**：**完整闭环已跑通（仅限 `review --loop` + `fix --loop` 且开启 `reviewer`/`fixer` 自动发现的模式下）**。Looper `v0.17.5` 在单个小改动 PR 上成功完成了“自动审查 → 自动修复并推送 → 回复并解决评论（含外部 Codex 评论）→ 自动复审并无新意见收敛”。

**适用范围**：本结论仅代表 Linux amd64 上单仓库、单小 PR（2 个 Python 文件、无 CI 阻塞、无合并动作）的实测表现，**不能直接外推**到多仓库并发、大型 PR、CI 失败自修复、自动合并或无人值守长期运行场景。

---

## 2. 环境与版本

| 项目 | 版本 / 值 | 备注 |
| --- | --- | --- |
| 操作系统 / 架构 / 用户 | `Linux` / `x86_64`（amd64） / `ai` | 无线上服务、无生产密钥 |
| Looper CLI / `looperd` | `0.17.5` / `0.17.5` | CLI：`/home/ai/.local/bin/looper`；已停止 |
| `gh`（试跑前） | `2.23.0`（Debian 系统包） | 不支持 `--json baseRefOid`，导致首次 `takeover` 报错 |
| `gh`（升级后） | `2.108.0`（用户目录 `/home/ai/.local/bin/gh`） | 官方压缩包 SHA256 校验通过，未用 `sudo` |
| `agy` | `1.5.29`（多账号 CLI：`agy1`/`agy2`/`agy3`） | 通过临时 shim `/tmp/looper-agy-bin/agy` 指向 `agy1` |
| `git` / `python3` | `2.39.5` / `3.11.2` | `.venv` 安装 `opencv-python`、`numpy`、`pydantic` |

---

## 3. 完整时间线（北京时间）

| 时间（CST） | 执行者 | 动作 | 提交号 | 链接 |
| --- | --- | --- | --- | --- |
| `18:22` | 用户 / 我 | 第 1 步预检通过；检测到默认 `agy` 未登录而停止 | — | — |
| `18:31`–`18:33` | 用户 / 我 | 说明系统使用 `agy1`/`agy2`/`agy3` 并授权自行裁决；配置临时 shim `/tmp/looper-agy-bin/agy` → `agy1` | — | — |
| `18:35`–`18:36` | 我 | 下载并安装 Looper `v0.17.5`，克隆试跑仓库 | `57e9055`（`dev` 基线） | — |
| `18:40:00` | 我 | 完成重构与 11 项 `unittest`，提交并推送 `looper-trial/calibration-input`，开 PR #1 | `e7c324b` | [PR #1](https://github.com/waitforcopilot/digitwin-gas-station-sr/pull/1) |
| `18:41:02` | Copilot | 自动触发但提示额度不足未能审查 | `e7c324b` | [Review](https://github.com/waitforcopilot/digitwin-gas-station-sr/pull/1#pullrequestreview-6513916634) |
| `18:41:04` | Codex | 自动审查完成（汇总评论，首轮无发现） | `e7c324b` | [Comment](https://github.com/waitforcopilot/digitwin-gas-station-sr/pull/1#issuecomment-8091013301) |
| `18:42:15`–`18:43:31` | Looper | 首次 `looper takeover` 失败（`gh 2.23.0` 缺少 `baseRefOid`），停止 `looperd` | — | — |
| `18:54:04` | 我 | 校验并安装 `gh 2.108.0` 至 `~/.local/bin/gh` | — | — |
| `18:56:16`–`19:05:24` | Looper (`reviewer` #1) | `takeover` 启动首轮审查（`run_c6207fe5...`），发布 2 条 `[P2]` 意见 | `e7c324b` | [Review](https://github.com/waitforcopilot/digitwin-gas-station-sr/pull/1#pullrequestreview-6514012320) |
| `19:05:30`–`19:13:43` | Looper (`fixer` #2) | 自动修复并推送 `4fc1111`，回复并 resolve 2 条 Looper 讨论串 | `4fc1111` | [Summary](https://github.com/waitforcopilot/digitwin-gas-station-sr/pull/1#issuecomment-8091586803) |
| `19:12:28` | Copilot | 提示额度不足未能审查 | `4fc1111` | [Review](https://github.com/waitforcopilot/digitwin-gas-station-sr/pull/1#pullrequestreview-6514043434) |
| `19:13:43`–`20:02:23` | Looper | `takeover` 模式下 `reviewer` 持续 `waiting` 未自动复审；满 60 分钟后执行 `takeover stop` 和 `daemon stop` | — | — |
| `20:11:50`–`20:12:24` | 我 | 备份 `~/.looper/config.toml`，仅开启试跑项目的 `reviewer`/`fixer` `autoDiscovery = true`，启动 `looperd` 并运行 `looper review ... --loop`（Loop #3） | — | — |
| `20:12:27`–`20:18:51` | Looper (`reviewer` #3) | 审查 `4fc1111`（`run_bc01a8ff...`），无意见（`outcome=clean`） | `4fc1111` | [Review](https://github.com/waitforcopilot/digitwin-gas-station-sr/pull/1#pullrequestreview-6514325778) |
| `20:24:27` | 我 / Looper | 运行 `looper fix ... --loop`（Loop #4），因无待修项跳过 | — | — |
| `20:25:11` | 我 | 按要求推送“拒绝自相交四点地面四边形”改动（**该要求本身有误**，会误拒合法非周界顺序） | `979cd5d` | — |
| `20:25:26` | Copilot | 提示额度不足未能审查 | `979cd5d` | [Review](https://github.com/waitforcopilot/digitwin-gas-station-sr/pull/1#pullrequestreview-6514363393) |
| `20:26:20` | Codex | 提出 `[P2]` 意见：不应拒绝非周界顺序的合法 4 点对应 | `979cd5d` | [Inline](https://github.com/waitforcopilot/digitwin-gas-station-sr/pull/1#discussion_r5060467595) |
| `20:26:56`–`20:33:17` | Looper (`reviewer` #3) | **自动触发复审** `979cd5d`（`run_e3be0922...`），独立提出同一 `[P2]` 意见 | `979cd5d` | [Inline](https://github.com/waitforcopilot/digitwin-gas-station-sr/pull/1#discussion_r5060497605) |
| `20:33:23`–`20:40:00` | Looper (`fixer` #4) | **自动修复**并推送 `7b14524`，同时回复并 resolve **Codex 与 Looper** 两条讨论串 | `7b14524` | [Summary](https://github.com/waitforcopilot/digitwin-gas-station-sr/pull/1#issuecomment-8093184182) |
| `20:38:30` | Copilot | 提示额度不足未能审查 | `7b14524` | [Review](https://github.com/waitforcopilot/digitwin-gas-station-sr/pull/1#pullrequestreview-6514450039) |
| `20:40:00`–`20:45:47` | Looper (`reviewer` #3) | **自动触发复审** `7b14524`（`run_de522aa9...`），于 `20:44:40` 发布 clean review（无新意见）；随后因达到 `maxPublishesPerPR = 3` 自动 `paused`（`review_fix_budget_exhausted`） | `7b14524` | [Review](https://github.com/waitforcopilot/digitwin-gas-station-sr/pull/1#pullrequestreview-6514480979) |
| `20:46:16` | 我 | 停止 Loop #3（Loop #4 已为 `completed`），停止 `looperd`，恢复 `config.toml` 与备份完全一致 | — | — |

---

## 4. 关键说法核对与循环能力

### 核对结论
| 待核对说法 | 核对结果 | 差异 / 补充说明 |
| --- | --- | --- |
| `e7c324b`：初始提交，Looper 提 2 条意见，自动修复为 `4fc1111` | **一致** | 两项意见分别为 `r5060177235` 与 `r5060177241`，均在 `4fc1111` 修复并 resolve |
| `takeover` 模式下无自动复审；改用 `review --loop` / `fix --loop` 并开启自动发现后才成功 | **一致** | `takeover` 期间配置中 `reviewer.discovery.autoDiscovery = false`，日志无 `reviewer discovery`；开启后立即出现周期性 `reviewer discovery` |
| `979cd5d` 由我按要求推送，会误拒合法点位，该要求本身有错 | **一致** | 仅校验 `dst64` 输入顺序自相交会误拒 Z/X 形等合法 4 点对应，且漏掉 `image_points` 交叉而 `ground_points` 有序的错配 |
| `979cd5d` 后自动复审；`fixer` 自动推 `7b14524`；之后自动复审且无新意见 | **一致（补细节）** | `7b14524` 自动复审于 `20:44:40 CST` 发布 clean review 后，因 Loop #3 累计发布满 3 次（`4fc1111`/`979cd5d`/`7b14524`）进入 `paused`（`review_fix_budget_exhausted`） |
| 在 `7b14524` 上重跑单测并实测 X 形合法点通过、错配点拒绝 | **一致** | `17/17` 通过；X 形/Z 形重投影误差 `0.000000m`；双向交叉错配均抛中文 `ValueError` 被拒绝 |

### 循环能力矩阵
| 能力 | 结果 | 证据 |
| --- | --- | --- |
| 自动审查 | **通过** | 首轮 `e7c324b` 检出 2 条真问题；复审 `979cd5d` 独立检出退化回归 |
| 自动修复 | **通过** | 自动推送 `4fc1111` 与 `7b14524`，同时修复并 resolve Looper 和外部 Codex 评论 |
| 自动复审 | **通过（需正确配置）** | 开启 `autoDiscovery = true` 且用 `--loop` 后，`979cd5d`（1m45s 后）与 `7b14524`（0.1s 后）均自动触发 |
| 自动收敛 | **通过** | `7b14524` 复审输出 `outcome: "clean"`，无新增意见；预算上限 `review_fix_budget_exhausted` 保护生效 |

---

## 5. 每条审查意见明细

| 提交 | 来源 | 意见摘要 | 真问题 / 误报 | 是否修好 | 验证方法 |
| --- | --- | --- | --- | --- | --- |
| `e7c324b` | Looper | 拒绝 4 中 3 共线或重复控制点等欠定输入（[r5060177235](https://github.com/waitforcopilot/digitwin-gas-station-sr/pull/1#discussion_r5060177235)） | **真问题** | **已修好**（`4fc1111`） | 归一化 DLT 秩校验（`rank >= 8`）；实测拒绝 3/4 共线与重复点，5 点含 3 共线通过 |
| `e7c324b` | Looper | `test_failed_homography_does_not_create_output_file` 未把 `out_path` 传入被测路径（[r5060177241](https://github.com/waitforcopilot/digitwin-gas-station-sr/pull/1#discussion_r5060177241)） | **真问题** | **已修好**（`4fc1111`） | 改走 `main()`（mock `cv2`/`sys.argv`/`input`）与 `save_calibration()` 验证失败未建目录/文件 |
| `979cd5d` | Codex | 不应拒绝非周界顺序的合法 4 点对应（[r5060467595](https://github.com/waitforcopilot/digitwin-gas-station-sr/pull/1#discussion_r5060467595)） | **真问题** | **已修好**（`7b14524`） | 由 Looper `fixer` 移除 `_is_self_intersecting_quad`，改为 `_has_consistent_projective_sign` |
| `979cd5d` | Looper | 同上，且指出漏掉 `image_points` 交叉错配（[r5060497605](https://github.com/waitforcopilot/digitwin-gas-station-sr/pull/1#discussion_r5060497605)） | **真问题** | **已修好**（`7b14524`） | 实测 `unittest` 17/17 通过，X/Z 形合法顺序通过，双向交叉错配均抛出中文 `ValueError` |

---

## 6. 遇到的问题与解决办法

| 问题 | 现象 | 解决办法 |
| --- | --- | --- |
| `agy` 多账号登录 | 默认 `agy` 未登录，系统使用 `agy1`/`agy2`/`agy3` | 创建临时 shim `/tmp/looper-agy-bin/agy` 指向 `agy1` 并加入 `PATH` |
| `gh` 版本过旧 | Debian `gh 2.23.0` 报 `Unknown JSON field: "baseRefOid"` | 下载官方 `gh 2.108.0` 并校验 SHA256，安装到 `~/.local/bin/gh` |
| `takeover` 不自动复审 | `4fc1111` 推送后 `reviewer` 持续 `waiting` 超过 45 分钟 | 改用 `looper review --loop` + `looper fix --loop`，并在项目中开启 `reviewer`/`fixer` `autoDiscovery = true` |
| 同账号无法 `REQUEST_CHANGES` | `waitforcopilot` 自审 PR #1 返回 GitHub HTTP 422 | Looper 自动降级为 `--event COMMENT`（`outcome=non_blocking`）发布行内意见 |
| 网络波动 | `looperd.log` 偶发 `Bad Gateway` / `unexpected EOF` | 仅影响单次轮询，Looper 自动在下一周期重试恢复 |
| 权限弹窗 | 无（Looper 使用 `--dangerously-skip-permissions` 非交互调用 `agy`） | 仅在本机隔离测试仓库运行，未使用 `sudo` |

---

## 7. 人工介入清单

| 次数 | 执行者 | 做了什么 | 是否必需 |
| --- | --- | --- | --- |
| 1 | 用户 | 告知系统使用 `agy1`/`agy2`/`agy3` 并授权自行裁决 | 是（环境差异） |
| 2 | 用户 / 我 | 升级 `gh` 至 `2.108.0` 并续跑 | 是（系统包版本过旧） |
| 3 | 用户 / 我 | 放弃 `takeover`，改为 `--loop` 并开启 `autoDiscovery = true` | 是（验证自动复审） |
| 4 | 我 | 在 `4fc1111` clean review 后按要求推送 `979cd5d` | 否（仅用于触发复审演示） |

---

## 8. 耗时与额度

| 轮次 | 角色 / 提交 | 起止时间（CST） | 总耗时 | `agy` 额度消耗 |
| --- | --- | --- | --- | --- |
| 第 1 轮（`takeover`） | `reviewer` #1 / `e7c324b` | `18:56:19`–`19:05:24` | 约 9m05s（`review` 480s、`publish` 24s） | 无法获取 |
| 第 1 轮（`takeover`） | `fixer` #2 / `4fc1111` | `19:05:30`–`19:13:43` | 约 8m13s（`repair` 约 6m42s） | 无法获取 |
| 第 2 轮（`--loop`） | `reviewer` #3 / `4fc1111` | `20:12:27`–`20:18:51` | 约 6m24s（`review` 314s、`publish` 24s） | 无法获取 |
| 第 3 轮（自动） | `reviewer` #3 / `979cd5d` | `20:26:56`–`20:33:17` | 约 6m21s（`review` 310s、`publish` 30s） | 无法获取 |
| 第 2 轮（自动） | `fixer` #4 / `7b14524` | `20:33:23`–`20:40:00` | 约 6m37s（`repair` 约 5m01s） | 无法获取 |
| 第 4 轮（自动） | `reviewer` #3 / `7b14524` | `20:40:00`–`20:45:47` | 约 5m47s（`review` 260s、`publish` 40s） | 无法获取 |

> **说明**：`agy` 未提供单次调用精确 token/额度消耗读数，故全部写为“无法获取”，未作估算。

---

## 9. 未验证项

以下能力本次试跑**未核实**：
- `issue` 到 `PR` 的自动规划与开发（`planner` / `worker` 均保持关闭）
- CI 失败后的自动排查与修复（试跑仓库无 CI check）
- 自动合并（全程禁用 `--merge` 与 `autoMerge`）
- 大型 PR / 多文件跨模块重构
- 多天长期驻留运行与 `looperd` 崩溃自动拉起

---

## 10. 可复现的最短步骤

```bash
# 1. 安装（无需 sudo）
export PATH="/tmp/looper-agy-bin:$HOME/.local/bin:$PATH"
LOOPER_VERSION=v0.17.5 sh /tmp/looper-install.sh
# 确保 ~/.local/bin/gh >= 2.108.0，且 PATH 中的 agy 已登录

# 2. 备份并仅在目标 [[projects]] 下开启自动发现
cp ~/.looper/config.toml ~/.looper/config.toml.bak
# 将 [projects.roles.reviewer.discovery].autoDiscovery 与 [projects.roles.fixer].autoDiscovery 设为 true
# 保持 planner/worker autoDiscovery = false、reviewer.autoMerge.enabled = false

# 3. 启动
looper daemon start
looper review owner/repo#PR --loop
looper fix owner/repo#PR --loop

# 4. 停止与恢复
looper stop <reviewer-seq>
looper stop <fixer-seq>
looper daemon stop
cp ~/.looper/config.toml.bak ~/.looper/config.toml
```

---

## 11. 用于正式项目前必须解决的事项

### 已证实的风险
1. **权限跳过风险**：Looper 以 `--dangerously-skip-permissions` 调用 `agy`，提示注入或误操作可能直接修改/推送代码或访问本地文件。
2. **同账号自审限制**：PR 作者与 GitHub 令牌为同一账号时，无法提交 `REQUEST_CHANGES`（HTTP 422），只能降级为 `COMMENT`。
3. **`gh` 版本依赖**：系统旧版 `gh 2.23.0` 无法兼容 Looper `v0.17.5` 的 `baseRefOid` 查询。
4. **配置易踩坑**：默认 `takeover` 不开启 `reviewer.discovery.autoDiscovery`，容易误以为没有自动复审能力。
5. **网络抖动**：轮询 GitHub GraphQL 偶发 `Bad Gateway` / `unexpected EOF`，虽可重试但会拖慢发现延迟。

### 我的建议
1. 为 Looper 单独准备低权限机器人 GitHub 账号与细粒度令牌（与 PR 作者分离），从而支持正式 `REQUEST_CHANGES` 与分支保护规则。
2. 在隔离容器/专用虚拟机中运行 `looperd` 与 `agy`，不与生产密钥或线上服务混布。
3. 正式仓库配置必跑 CI 检查，并先保持 `autoMerge = false`，由人工最终确认合并。
4. 根据 PR 复杂度合理设置 `maxPublishesPerPR` 和 `maxPushesPerPR`（本次默认 3 次发布刚好在最终 clean review 后触发 `paused`）。
5. 使用 `supervisor` / `systemd` 等托管 `looperd`，不要在生产环境依赖 detached 模式。

---

**收尾状态核实**：`looperd` 已停止，无残留 `looperd` 或由 Looper 启动的 `agy` 进程（仅保留系统原有的 3 个 `agy ... remote-control serve` 进程，未做干预）；`~/.looper/config.toml` 已恢复并与备份完全一致；PR #1、分支 `looper-trial/calibration-input`、安装文件与 `~/.looper/` 日志全部保留。
