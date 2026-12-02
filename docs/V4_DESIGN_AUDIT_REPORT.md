# Digitwin Gas Station V4 详细设计独立技术审计报告

## 第十三轮复审（最终冻结结论：`PASS` / `AUDIT_PASS`，基于 `docs/V4_DETAILED_DESIGN.md` v4.0-rev12 / 364 行）

### 复审元信息

| 项目 | 内容 |
|---|---|
| **复审对象** | `docs/V4_DETAILED_DESIGN.md`（v4.0-rev12，364 行） |
| **复审时间** | `2026-12-02T00:48:52Z` — `2026-12-02T00:50:54Z` |
| **审计工具** | `codex` CLI (`OpenAI Codex v0.172.0`)，只读沙箱 `-s read-only` |
| **使用模型** | `gpt-6.2-sol`（`model_reasoning_effort="medium"`） |
| **实际执行命令** | `codex exec --skip-git-repo-check -s read-only -C /Users/waitforpro/source/digitwin/gas-station/digitwin-gas-station-sr-v3.12 -m gpt-6.2-sol -c model_reasoning_effort="medium" "<审计提示词>"` |
| **Token 消耗** | `57,945` |
| **最终审计结论** | **`PASS`**（门禁判定：**`AUDIT_PASS`**） |
| **关闭核验统计** | **`CLOSED`：9 项（P0-1~P0-4, P1-1~P1-4, P2-1） / `PARTIALLY_CLOSED`：0 项 / `OPEN`：0 项** |

| 优先级 | `CLOSED` | `PARTIALLY_CLOSED` | `OPEN` |
|---|---:|---:|---:|
| P0 | **4** | 0 | 0 |
| P1 | **4** | 0 | 0 |
| P2 | **1** | 0 | 0 |
| **合计** | **9** | **0** | **0** |

> **最终审计结论：`PASS`（`AUDIT_PASS`）。** `docs/V4_DETAILED_DESIGN.md` `v4.0-rev12`（364 行）已完成全部 **9 项**历史问题的实质性、无歧义闭合（**`CLOSED` 9 / `PARTIALLY_CLOSED` 0 / `OPEN` 0**），未发现新引入的契约矛盾、逻辑冲突或工程红线违规；基线脚本 `tests/audit_verify.py` 只读复跑 **5/5 通过**（退出码 `0`）。`v4.0-rev12` 具备冻结为 V4 实施与验收基线的条件。

---

### 全部九项逐一闭合核验（v4.0-rev12）

| 问题 | 判定 | rev12 行号与证据 |
|---|---|---|
| **P1-1 快照请求合并** | **`CLOSED`** | **第 262 行**明确要求在启动 300 ms 定时器前、满 8 条提前升级前、定时器回调执行前检查同一个 `snapshotPending`。满 8 条先触发时取消定时器，置位后发送强制快照请求；超时先触发时也先置位，后续乱序包只能缓存或丢弃，无法重新挂表或重复请求；收到快照后清理旧缓冲并复位门闩。 |
| **P1-2 视频延迟样本范围** | **`CLOSED`** | **第 260、324、342 行**在协议、评测和性能预算中统一规定，所有无新视频参与帧的 `/ws/tracks` 报文均填写 `backendHandleMs: null`，并排除出视频 P95 分母（覆盖等待新帧或断流期间仅含 `predicted`／`stale` 状态的 `upserts`、纯 `removedIds` 和心跳）。含新视频参与帧的报文使用参与机位的入站时钟公式，纯遥测使用自身入站时钟。 |
| **P0-1 标定与投影** | **`CLOSED`** | **第 147–154、287–291 行**保留原帧检测、接地点去畸变及 `K_new` 坐标域掩膜检查；`solvePnP` 限于离线标定，未标定 `H_init` 禁止进入融合或 `/ws/tracks`。 |
| **P0-2 多机位失检与切主** | **`CLOSED`** | **第 162–166、174 行**保留逐路 120 ms 等帧仲裁、保持起点只记录一次及恢复时补计；错位备机不得清零失检计时，全断流继续累计，`totalMissedMs > 2500 ms` 删除；主视角失检超过 500 ms 且备机正常检出时可切主。 |
| **P0-3 POS 交易归属** | **`CLOSED`** | **第 257–258 行**保留 BOS／POS 权威边界、单枪去重及水位与状态原子提交；未知结算进入 `unmatched_pos_settlement`，双标识冲突记录 `pos_order_conflict` 并保留既有交易状态，旧 `transactionEpoch` 直接丢弃。 |
| **P0-4 来源隔离与重启换代** | **`CLOSED`** | **第 99、250–252、262 行**保留生产验签、回放隔离及真实检出推进观测时钟；每次进程启动或重启须在发布前分配严格递增的新 `epoch`，客户端先校验 `epoch`，再按 `seq` 去重。 |
| **P1-3 XR 遥测队列** | **`CLOSED`** | **第 120、261、271、345 行**保留数值遥测 `≤ 5 Hz`、状态跃迁直发、按枪合并和 Tier 1 优先；旧数值不得覆盖新结算态，每帧最多上传 4 张纹理，合并跃迁按首个尚未渲染事件计时。 |
| **P1-4 多站联网边界** | **`CLOSED`** | **第 358–364 行**保留流源白名单、禁用无鉴权静态回退、站点私有清单、HTTP／静态资源／WS／设备归属鉴权及资源上限；跨站访问验收要求 HTTP `403`、WS `4403`。 |
| **P2-1 交接、场景与测试口径** | **`CLOSED`** | **第 24、250 行**保留基线和旧资产隔离规则；实际解析 `web/scenes/scene-couche-tard.json:4` 得到 `yolo-bytetrack`、25 条车辆轨迹、7 条行人轨迹、共 1,093 个点，与 `HANDOVER.md:159` 一致；资产缺少 `provenance`，归为 `legacy_unverified`。 |

---

### 只读验证与工程红线（v4.0-rev12）

- **只读复跑 5/5 通过，退出码 `0`**：使用 `.venv/bin/python -B` 和 `PYTHONDONTWRITEBYTECODE=1`，并在进程内将 `tests/audit_verify.py:24` 调用的 `py_compile.compile()` 替换为内存 `compile()`，未修改脚本或写入 `.pyc`。五项均实际执行，两个投影样本 `(-0.72, +1.08) m`、`(+5.89, +0.93) m` 均落在油岛外。
- **工程红线**：未发现 `rev12` 修订引入新的契约矛盾、逻辑冲突或工程红线违规。第 6–8 行的生产假数据、照片贴地、HSV 盲猜禁令与第 154、180、250–251、352 行的准入、材质、来源及视觉降级规则一致。

---
---

## 历史轮次归档

- **第十二轮复审**（2026-12-02T00:44:56Z–00:47:09Z）：Token `61,208` | `NEEDS_REVISION`（`CLOSED` 7 / `PARTIALLY_CLOSED` 2 / `OPEN` 0）
- **第十一轮复审**（2026-12-02T00:40:43Z–00:43:00Z）：Token `65,507` | `NEEDS_REVISION`（`CLOSED` 6 / `PARTIALLY_CLOSED` 3 / `OPEN` 0）
- **第十轮复审**（2026-12-02T00:36:18Z–00:38:27Z）：Token `60,637` | `NEEDS_REVISION`（`CLOSED` 5 / `PARTIALLY_CLOSED` 4 / `OPEN` 0）
- **第九轮复审**（2026-12-02T00:30:18Z–00:33:27Z）：Token `70,603` | `NEEDS_REVISION`（`CLOSED` 4 / `PARTIALLY_CLOSED` 5 / `OPEN` 0）
- **第八轮复审**（2026-12-01T14:42:14Z–14:45:52Z）：Token `66,710` | `NEEDS_REVISION`（`CLOSED` 3 / `PARTIALLY_CLOSED` 6 / `OPEN` 0）
- **第七轮复审**（2026-12-01T14:34:11Z–14:38:16Z）：Token `61,365` | `NEEDS_REVISION`（`CLOSED` 3 / `PARTIALLY_CLOSED` 6 / `OPEN` 0）
- **第六轮复审**（2026-12-01T14:27:24Z–14:31:16Z）：Token `83,968` | `NEEDS_REVISION`（`CLOSED` 3 / `PARTIALLY_CLOSED` 6 / `OPEN` 0）
- **第五轮复审**（2026-12-01T14:18:04Z–14:22:05Z）：Token `99,449` | `NEEDS_REVISION`（`CLOSED` 1 / `PARTIALLY_CLOSED` 8 / `OPEN` 0）
- **第四轮复审**（2026-12-01T14:05:21Z–14:08:57Z）：Token `83,563` | `NEEDS_REVISION`（`CLOSED` 1 / `PARTIALLY_CLOSED` 8 / `OPEN` 0）
- **第三轮复审**（2026-12-01T13:54:31Z–13:58:34Z）：Token `86,562` | `NEEDS_REVISION`（`CLOSED` 0 / `PARTIALLY_CLOSED` 9 / `OPEN` 0）
- **第二轮复审**（2026-12-01T13:45:42Z–13:49:54Z）：Token `100,162` | `NEEDS_REVISION`（`CLOSED` 0 / `PARTIALLY_CLOSED` 9 / `OPEN` 0）
- **第一轮初审**（2026-12-01T13:33:54Z–13:39:53Z）：Token `134,753` | `NEEDS_REVISION`（P0 4 / P1 4 / P2 1）
