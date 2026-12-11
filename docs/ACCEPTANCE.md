# ReelBench 探针校准接入交付链 — 验收说明

日期：2026-12-11　运行环境：Python 3.11.2，仅标准库 + 仓库 `src` 布局，SQLite WAL。

## 1. 结论

- 已把**版级金标准混合模型**接进真实交付链（`inspect` / `stage` / `dispatch` / `collect` 共用同一校准见证），调用者仍只提交候选卷与 `payload_budget`，请求文档形状不变。
- 同一趟 `examples/shift-dispatch.json`（预算 32 字节 PCM）部署了**一条**自动规则 `coverage-first-cheapest`：实际产出并实收 3 个完整录音——`anchor` 16 位 `native`（16 PCM 字节）、`broad` 8 位 `listen`（8 字节）、`spare` 8 位 `listen`（8 字节），合计恰好 32 字节；3 个 WAV 均在听审端实收、解码并从关闭后的台账读回。
- 两项独立回归（金标准等比例放大不变性；8 位文件装入合法高人声 16 位授权外壳）与 `shift-start → shift-end` 追加场景均用**真实 CLI 子进程 + 真实 HTTP 服务**复跑通过：**80 个 unittest 全部通过；验收驱动 57/57 检查通过**。
- 一键复跑：`bash scripts/run_acceptance.sh`（日志 `task-runs/run.log`，结构化记录 `task-runs/acceptance/transcript.json`）。

## 2. 校准模型与接线

对每个已登记源段（保留其探针版 `detector`、有效帧数 `frames`、阳性帧数 `positive`），只用**该段自己版本**的独立金标准：

- `s = speech.positive / speech.frames`（已知人声检出率）
- `b = background.positive / background.frames`（已知背景阳性率）
- 段内观测率 `p/n` 由真实人声份额 `q` 与背景份额混合：`p/n = q·s + (1−q)·b`
- 精确反解：`q = (p/n − b) / (s − b)`，段内推算人声帧量 `q·n`（`fractions.Fraction` 精确值）
- 整卷估计占比：`Q = Σ(qᵢ·nᵢ) / Σnᵢ`，按原源段归属求和；不跨版借证，不猜任何单帧人声。

判定（阈值含半）：

| 条件 | 见证状态 | 位深允许 |
| --- | --- | --- |
| 所有段均可校准且 `0 ≤ qᵢ ≤ 1`，`Q < 1/2` | `calibrated-mixture` | `listen`(8bit) 与 `native`(16bit) 均可 |
| 同上且 `Q ≥ 1/2`（含恰为 1/2） | `calibrated-mixture` | 仅 `native`(16bit) |
| 缺该版金标准 / 缺 `speech` 或 `background` 类（0 帧）/ `s ≤ b` / 任一 `qᵢ` 超出 `[0,1]` / 无读数 | `calibrated-mixture-insufficient`，`speech_fraction=null` | 证据不足，保守仅 `native`；原精度路线仍可走 |

`inspect <reel>` 的 `witness` 同时给出：校准结论 `speech_fraction`（分子/分母对）、`native_required`、`evidence_status`、逐条 `attribution`（观测率、两个分量率、段份额、段人声帧量、状态、原因）、`detectors` 金标准原件视图，以及 `legacy_dashboard`（旧看板的原始阳性占比与旧阈值结论），用于对照。原因是带精确分数的字符串，另有结构化 `attribution[].reasons`。

改动文件：

| 文件 | 改动 |
| --- | --- |
| `src/reelbench/gauges/calibrate.py` | 新增：`SpanAttribution`、`attribute_span`、`calibrated_report`（混合反解、物理范围与证据不足判定） |
| `src/reelbench/gauges/report.py` | `ProbeReport` 增加 `attribution` 与 `view()` 的模型/归属/旧看板块；阈值常量 `HALF` |
| `src/reelbench/gauges/api.py` | 导出校准入口 |
| `src/reelbench/dispatch/plan.py` | 新增 `choose_coverage`（部署规则）；保留原 `choose`（精度优先） |
| `src/reelbench/dispatch/api.py` | 新增 `plan_coverage` / `build_plan` 与规则名；`plan` 保持原精度优先 |
| `src/reelbench/gateway/work.py` | `proof()` 改走 `calibrated_report`；`dispatch` 改走 `plan_coverage`；`collect` 在新收件路径核验当前源身份 |
| `src/reelbench/courier/listener.py` | `verify_audio` 增加实际 WAV 位深与授权模式一致性核验（帧/率核验原有） |
| `tests/test_calibration.py`、`tests/test_shift_chain.py` | 新增 19 个针对性测试 |
| `tests/test_gateway.py`、`tests/test_ledger.py` | 把 3 个仍按“无校准/反解越界也可 listen”的旧夹具更新为校准后契约（测试意图不变） |
| `scripts/acceptance.py`、`scripts/run_acceptance.sh` | 真实 CLI/HTTP 端到端复跑与断言 |
| `docs/SPEC.md`、`README.md` | 契约与运行说明更新 |

## 3. 同一趟装运：部署的规则与另一种做法

`examples/shift-dispatch.json` 原样提交：`{"reels": ["anchor","broad","spare"], "payload_budget": 32}`，三个源段均为 8 帧 / 8000 Hz，探针计数都是 4 阳性 / 8 总帧。

校准事实（金标准来自 `examples/floor.json`、`examples/gate.json`）：

| 卷 | 源段/版本 | 金标准 `s` / `b` | 观测率 | 段反解 `q` | 整卷 `Q` | 校准后许可 |
| --- | --- | --- | --- | --- | --- | --- |
| `anchor` | anchor-a / `gate` | `1/2` / `0` | `1/2` | `(1/2−0)/(1/2−0)=1` | **`1/1`** | 仅 16bit native（16 B） |
| `broad` | broad-a / `floor` | `1` / `1/2` | `1/2` | `(1/2−1/2)/(1−1/2)=0` | **`0/1`** | 8bit listen（8 B）或 16bit native（16 B） |
| `spare` | spare-a / `floor` | `1` / `1/2` | `1/2` | `0` | **`0/1`** | 同上 |

旧看板对三者都报 `speech_fraction=[1,2]` 且按含半阈值一律 `native_required=true`；校准后 anchor 是“8 帧全人声”（gate 对人声只检出一半、对背景零误报，4 个阳性正好对应 8 个真人声帧），broad/spare 是“8 帧全背景”（floor 检出全部人声但对背景有一半误报，4 个阳性全部来自背景误报）。

**部署策略（唯一上线规则）：`coverage-first-cheapest`**——按请求顺序逐卷决策，选该校准见证允许的最便宜表示（`Q<1/2` 取 8bit listen，否则只能 native）， charges 不超过剩余预算即发，否则明确 deferred。本趟结果：

| 顺序 | 卷 | 选中表示 | 位深 | 帧数 | PCM 计费 |
| --- | --- | --- | --- | --- | --- |
| 1 | anchor | native | 16 | 8 | 16 |
| 2 | broad | listen | 8 | 8 | 8 |
| 3 | spare | listen | 8 | 8 | 8 |

`used_payload_bytes=32`、`free=0`、`waiting=[]`、`deferred_reels=[]`；WAV 头（实测每个文件 44 字节）不计预算。三个包裹经 CLI `collect` 全部实收，`receipts` 索引为 3 件 / 24 帧 / 32 PCM 字节；`wav-out receipt` 抽出的 WAV 与回执 `payload_sha256` 一致；`check-media`：anchor `same-recording`（16bit 逐样本一致），broad/spare 8bit `deviations_from_encode=0`、无缺失 span。

**同案另一种做法（未部署，仅作为对照在独立台账真实执行并测试）：`precision-first-native`**（即仓库原有 `dispatch.plan`/`choose`：每卷恒取 candidates[0] 的 16bit native，按 clerk 顺序首次适配）。同一预算下实际产出：

| 卷 | 精度优先做法 | 覆盖优先（已部署） | 差异 |
| --- | --- | --- | --- |
| anchor | 实收件：16bit native，8 帧，16 PCM B，`anchor-native.wav` | 相同 | 无变化 |
| broad | 实收件：**16bit native**，8 帧，16 PCM B | **8bit listen**，8 帧，8 PCM B | 实收到的音频位深 16→8（接受既定量化），计费 16→8 B |
| spare | **本趟不送出**：native 16 B 放不下剩余 0 B，进入 `deferred_reels`（`least_allowed_payload_bytes=8` 的 listen 也 `would_fit_remaining_capacity=false`），留待下一趟 | 实收件：8bit listen，8 帧，8 PCM B | 从“无实收件、下一趟再办”变为“本班实收 8bit 完整录音” |

两种做法 PCM 总计费都是 32 B；差别是**实收件数量 2 vs 3** 与 **broad 的音频精度 16bit vs 8bit**。精度优先更贴合“优先保留原始精度”，覆盖优先贴合“让更多完整录音本班可听审”；任务允许二选一，本交付按后者部署，前者保留为库规则、单测 `test_precision_first_alternative_receipts_differ` 与验收场景 D 均有真实产物（`task-runs/acceptance/alternative-precision/`）。

## 4. 运行命令

### 4.1 一键（测试 + CLI/HTTP 验收）

```sh
cd /workspace
bash scripts/run_acceptance.sh
# 等价的两段：
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 scripts/acceptance.py
```

最近一次完整运行：`Ran 80 tests ... OK`；验收驱动 `57/57 acceptance checks passed / ACCEPTANCE OK`，日志在 `task-runs/run.log`，逐命令记录在 `task-runs/acceptance/transcript.json`。

### 4.2 正常场景的真实 CLI 序列（驱动实际执行）

```sh
export PYTHONPATH=/workspace/src
DB=task-runs/acceptance/shift-dispatch/shop.sqlite3
python3 -m reelbench --db "$DB" calibrate examples/floor.json
python3 -m reelbench --db "$DB" calibrate examples/gate.json
python3 -m reelbench --db "$DB" append  examples/anchor.json
python3 -m reelbench --db "$DB" append  examples/broad.json
python3 -m reelbench --db "$DB" append  examples/spare.json
python3 -m reelbench --db "$DB" inspect anchor     # witness.speech_fraction = [1,1]
python3 -m reelbench --db "$DB" inspect broad      # [0,1]
python3 -m reelbench --db "$DB" dispatch examples/shift-dispatch.json \
  > task-runs/acceptance/shift-dispatch/dispatch-response.json
# 对响应中每个 parcel 的 envelope 落盘后：
python3 -m reelbench --db "$DB" collect envelopes/anchor.native.envelope.json
python3 -m reelbench --db "$DB" collect envelopes/broad.listen.envelope.json
python3 -m reelbench --db "$DB" collect envelopes/spare.listen.envelope.json
python3 -m reelbench --db "$DB" receipts
python3 -m reelbench --db "$DB" wav-out receipt anchor  wav/anchor-receipt.wav
python3 -m reelbench --db "$DB" check-media anchor
```

### 4.3 HTTP 入口（curl 独立复核，另用 23200 端口）

```sh
PYTHONPATH=src python3 -m reelbench --db /tmp/rb-curl2/shop.sqlite3 serve --port 23200 &
curl -s http://127.0.0.1:23200/healthz
curl -s -X POST -H 'Content-Type: application/json' --data @examples/floor.json  http://127.0.0.1:23200/calibrate
curl -s -X POST -H 'Content-Type: application/json' --data @examples/gate.json   http://127.0.0.1:23200/calibrate
for n in anchor broad spare; do curl -s -X POST -H 'Content-Type: application/json' --data @examples/$n.json http://127.0.0.1:23200/append; done
curl -s -X POST -H 'Content-Type: application/json' --data @examples/shift-dispatch.json http://127.0.0.1:23200/dispatch
# 三个 envelope 分别 POST /collect（实测 200，宽度 2/1/1），随后 GET /receipts、
# 并用 CLI `wav-out receipt broad` 从 HTTP 写入的台账抽出 8bit/8 帧 WAV（52 字节 = 44 头 + 8 PCM）。
```

验收驱动自身还会拉起 `python3 -m reelbench serve --port 0` 真实子进程（端口由 stdout JSON 取得），所有追加/回归的 HTTP 调用均经 `urllib` 实发。

## 5. 两项独立回归

### 回归一：金标准支持等比例放大不改变估计与允许位深

- 单测 `TestSupportScalingInvariance`：对 GATE/FLOOR 分别按 7×、2×、5×、3× 等比例放大 `speech` 与 `background` 计数（并覆盖只放大单类），同一探针读数的 `estimate`、`needs_native`、`dispatch.available` 的模式与计费完全一致。
- 真实 CLI  fresh 台账（`task-runs/acceptance/scaling/`）：重送 `gate` 放大 7×（`speech 28/56`、`background 0/56`）与 `floor` 放大 2×（`speech 16/16`、`background 8/16`），再登记**同一份** `anchor.json` / `broad.json`：`inspect anchor` 仍为 `[1,1] + native_required=true`，`inspect broad` 仍为 `[0,1] + false`。校准记录按版本不可变（既有 409 约束保留），所以放大证据在新台账中“精确重送”。

### 回归二：`collect` 独立核验实际 WAV 的帧、来源、位深（伪造外壳）

在更新后的 16 帧 `shift` 卷上，先经 HTTP `POST /stage/shift {"mode":"native"}` 取得账上确实允许的 16 位授权 `A_new`（offer：16 帧、width=2、32 PCM B、source_digest=新卷摘要）。

1. 取该卷先前 8 位 `listen` 的真实 WAV（8 帧、width=1），装进 `A_new` 授权外壳，并用 `sha256(wav)` **重算 `wave_sha256`**（传输校验自洽）后 `POST /collect` → **HTTP 409 `received media extent differs from the offer`**（8≠16 帧）；`GET /receipt/shift` 仍 404，`healthz.received=0`。curl 复核中同构的 8 帧/8 位伪造在 8 帧 native 授权下进一步命中新增位深核验：**409 `received WAV bit depth is 8-bit but the native authorization requires 16-bit`**。
2. 再构造帧数同为 16、但载荷为 8 位的 WAV 装入同一 native 外壳并重算校验 → **409 位深不符**。
3. 合法的完整 16 帧 16 位 envelope 经 HTTP 实收 → 200 回执（width=2、frames=16、payload=32）；同 envelope 重放 → 逐字段相同回执；`GET /receipt/shift` 读回一致；新 CLI 进程 `receipt shift` 一致。
4. `wav-out receipt shift` 两次写到不同路径得到**字节相同**的真实收件 WAV（76 B = 44 头 + 32 PCM，16bit/16 帧/8000 Hz）；`wav-out parcel <auth>` 抽出的暂存 WAV 与回执 WAV 字节相同；`check-media shift` = `same-recording`。

对应针对性测试：`tests/test_shift_chain.py::CollectForgeryTest`（两个伪造 + 合法通过）、`TestShiftChainTest`（旧授权 + 读回 + 关闭边界）。

## 6. 本次追加：`shift-start` → 合法并入 `shift-end`

使用同一个 `shift` 卷、同一 8000 Hz：

1. 新台账登记 `floor`、`gate` 校准；`append examples/shift-start.json`（shift-a，start=0，8 帧，floor，4 阳性）→ 校准 `Q=0/1`，用仓库新增的 `examples/listen.json`（`{"mode":"listen"}`，与既有 `examples/native.json` 对称）执行 `stage shift examples/listen.json`，产出**可用** 8 帧 8 位 WAV（`task-runs/acceptance/shift-append/artifacts/old-listen-package.json`）。
2. `append examples/shift-end.json`（shift-b，start=8，8 帧，gate，4 阳性）合法相邻并入，卷变 16 帧；源摘要改变。
3. **新进程**（独立 CLI 子进程 / 新 `Workbench` / 独立 HTTP 服务）复核：`inspect shift` → 归属 `shift-a/floor q=0`、`shift-b/gate q=1`，整卷 `Q=(0+8)/16=[1,2]`，恰达半数 → `native_required=true`，HTTP 显式 `stage listen` 返回 409 `the current witness requires native precision`；`prepared shift` 中旧 listen 包裹 `source_is_current=false`（旧准备件仍保留可核对）。
4. 用旧 envelope 调 CLI 与 HTTP `collect` → 均 **409 `source spans have changed since the offer was staged`**（`collect` 现在把授权冻结的 `source_digest` 与当前卷身份比对），不能关闭更新后的卷；`receipt shift` 404。
5. 为完整 16 帧卷 `stage native`（16bit/32 PCM B）并经 HTTP 实收成功（见回归二第 3–4 步），交付代表当时完整录音。
6. 实收后沿用既有关闭边界：重复 `append shift-end.json` 返回 `created=false`（同文档幂等）；追加新段 `shift-c.json`（start=16）被拒 **409 `the listener already closed this reel`**；`integrity` = ok、intake=1。

## 7. 测试与产物索引

- 针对性测试：
  - `tests/test_calibration.py`（14 个）：gate/floor 反解数值、旧看板对照、混合版半阈值、精确分数、四类证据不足、不跨版补证、空读数、支持缩放不变（含模式/计费）、两条派工规则的同案差异。
  - `tests/test_shift_chain.py`（5 个）：覆盖派工三卷实收宽度、追加证据切换与旧授权失效、两类伪造外壳拒绝、合法回执幂等与 `wav-out` 读回、关闭边界。
  - 原 61 个测试全部保留通过（其中 3 个旧契约夹具按新校准门更新，见第 2 节）。
- 运行产物（已被 `.gitignore` 忽略，便于复核）：
  - `task-runs/run.log`：一键脚本完整输出。
  - `task-runs/acceptance/transcript.json`：57 项检查 + 46 条 CLI/HTTP 事件（含每条命令、返回码、解析后的 JSON）。
  - `task-runs/acceptance/shift-dispatch/`：派工响应、三份 envelope、三份收件 WAV。
  - `task-runs/acceptance/shift-append/`：旧包裹/envelope、两份伪造 envelope、新 native 包裹与 HTTP 回执、三份 shift WAV、HTTP 服务日志。
  - `task-runs/acceptance/scaling/`：放大金标准文档与独立台账。
  - `task-runs/acceptance/alternative-precision/`：精度优先对照的计划/回执 JSON 与两份 16bit WAV。

## 8. 边界与实现说明

- 仅使用 Python 3.11 标准库；未新增依赖；未改请求文档与 HTTP 路由形状，未改 SQLite schema（`user_version=1`）。
- 计费始终是 `frames × 位深字节数`（native=2、listen=1），WAV 头不占预算；两种表示都编码全卷全部帧。
- 证据不足一律 fail-closed 到 16bit native，但不阻断登记/派工/原精度交付；没有任何单帧人声标签被推断或存储。
- 本次未创建 git commit（按约定仅在明确要求时提交）；所有改动在工作区 `gsb_solo_1129_1` 分支。
