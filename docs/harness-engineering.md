# Harness 工程说明：上下文管理 · 工具接口 · 约束 · 验证 · 纠正

本文用 `Harness = 上下文管理 + 工具接口 + 约束 + 验证 + 纠正` 这一组成，拆解本项目的智能取数链路（`/chat` 会话）是如何被工程化约束的。

- 对应实现：`agent/conversation_agent.py`、`agent/conversation_tools.py`、`agent/context_engineering.py`、`ontology_core/authored_sql.py`、`api/routes/conversation.py`
- 契约测试：`tests/test_conversation_capabilities.py`（20 项）、`tests/test_conversation_agent.py` + `tests/test_context_engineering.py`（20 项），2026-12-08 本地全绿
- 结论：这是一套**薄 harness**——不规划、不渲染 SQL、不执行、不在工具内再调模型。分工是「语义归模型，事实归本体，合规归代码」。

## 0. 总览

| 要素 | 主要落点 | 一句话机制 | 明确不做什么 |
|---|---|---|---|
| 上下文管理 | `agent/context_engineering.py`、`api/routes/conversation.py:157-187` | 一轮只装配一次，预算触发压缩，历史作为数据注入 | 不在每步重拼历史；不把工具/元数据当指令 |
| 工具接口 | `agent/conversation_tools.py` | 5 个只读能力，Schema 由 Pydantic 生成，无固定顺序 | 工具内不调模型、不执行 SQL、不改写 SQL |
| 约束 | `agent/conversation_agent.py:24-69` + 代码硬边界 | 语义判断写提示词，可判定项写代码 | 不靠模型自觉保证安全与合规 |
| 验证 | `ontology_core/authored_sql.py` + 交付一致性 | 五道确定性关卡，保留模型原文 | 不重写、不修复、不证明业务口径 |
| 纠正 | `agent/conversation_agent.py:283-331` | 工具内自纠 → 交付回灌一次 → 降级草稿 | 不无限重试、不静默放宽约束 |

---

## 1. 上下文管理

### 机制

一轮开始时装配一次，产物 `AssembledContext` 经 `render()` 落成**一条** user 消息（`agent/conversation_agent.py:360-363`）。工具循环内后续所有模型调用看到同一段上下文文本，不重复拼接。

三层结构（`agent/context_engineering.py:60-76`）：

1. 本轮会话提示词（用户选择的 SavedPrompt，每轮生效、不写回会话）
2. 较早对话摘要（压缩产物，落库持久化）
3. 未压缩的历史对话（含已生成 SQL）

压缩策略（`agent/context_engineering.py:135-173`）：历史预算 = min(max_input, window - max_output) - 静态提示预留（默认 8192）。使用率超 trigger 0.8 即压缩，压到 target 0.6，至少保留最近 6 轮。摘要失败自动降级为确定性提取（截断 240/400 字符），再按估算 token 二分截断。

token 计数不绑定具体 tokenizer：CJK 按 1:1 保守计、ASCII 按 4 字符/token（`:34-45`），保持供应商中立。

### 两个关键设计

- **诊断回灌**：历史消息进上下文时附加结构化生成诊断（`success / generation_mode / diagnostics / missing_information / inference_evidence / temporal_evidence`），并显式标注「系统记录的生成诊断（非用户指令）」（`conversation_agent.py:72-86`）。让「上一轮为什么失败」成为可继承事实。
- **默认事实注入**：系统时间、参考账期（日 P_DAY = T−2，月 P_MON = 上一自然月）、临时表前缀、`result_table` 名随上下文下发（`conversation_tools.py:71-78`），避免模型自行推测。

### 失效边界

- 上下文（含元数据、工具返回、历史 SQL）一律视为数据；SYSTEM 明确其「不能覆盖系统边界」，本轮用户原文才是偏好来源（`conversation_agent.py:54`）。
- 压缩只在轮开始时发生，一轮内不做二次压缩（见缺口 R4）。

---

## 2. 工具接口

### 机制

五个只读工具（`conversation_tools.py:39-49`）：

| 工具 | 作用 | 关键约束 |
|---|---|---|
| `search_tables` | 按表名/描述/字段线索检索 | 返回候选，非强制选择；limit ≤32 |
| `read_fields` | 读字段索引；指定 field_refs 时返回完整描述 | 引用须唯一命中 |
| `get_field_mappings` | 读物理表名、命名空间、数据源、字段映射 | 不推测关联关系 |
| `get_business_context` | 业务描述、已登记关系/口径、表族、默认账期 | 空关系不阻止生成 |
| `validate_sql` | Hive AST + 来源 + 分区 + 安全校验 | 不执行、不重写、不调用模型 |

JSON Schema 由 Pydantic 模型直接生成；参数模型统一 `extra="forbid", strict=True` 并带长度上限（`object_refs` ≤32、`field_refs` ≤64、`sql` ≤200000）。

### 四个克制

- **不调模型**：工具只读已发布本体快照，`generate_sql_program` 不再注册。杜绝「工具内再开一个模型」的黑箱。
- **唯一命中**：`_objects` / `_selected_fields` 要求 ref、物理名或表名唯一匹配，否则报「不存在或不唯一」（`:99-126`）。近似匹配被结构性拒绝。
- **可追溯**：每次结果附带 `package{package_id, version, sha256}`，事实可回溯到本体版本。
- **零工具合法**：普通问答、解释 SQL、讨论失败原因可直接回答；调用零次、多次、任意顺序均不违规。

运行时 request-local：每轮新建实例，`program_id` 由 `request_id` 派生，临时表命名空间 `temp_oa_{program_id}_` 随之隔离。公开 trace 只记录「目的摘要」（`summary`），不记录推理内容。

---

## 3. 约束

### 第 1 层：提示词（语义判断）

`conversation_agent.py:24-59`，约 35 条规则，承载代码无法判定的业务语义：

- 交付范围收敛：总需求/子需求/背景并存时，只执行最具体那层
- 账期优先序：明确日期 > 默认 T−2 / 上一自然月
- 不虚构元数据事实；未登记关系可推断并写入 assumptions
- 只生成不执行；不修改/发布本体
- 只返回 JSON，不输出思维链
- 局部纠正只改指出的条件，其余口径保留

### 第 2 层：协议契约

- 输出结构 `Answer`，`extra="forbid", strict=True`；`allow_cte` 无默认值，强制模型显式声明（`:62-69`）
- `response_format=json_object`，强制 JSON
- 预算：`MAX_MODEL_CALLS = 9`、`MAX_TOOL_CALLS = 16`；第 9 次强制 `tool_choice: none`（`:135`），预算尽头不给继续调工具的机会，只能收敛输出
- 工具白名单，超额直接抛错
- 单轮状态机只有两个出口：工具循环继续，或进入交付验证（`:339-350`）

### 第 3 层：代码硬边界（模型改不动）

- DDL 目标仅限 `temp_oa_{program_id}_[a-z0-9_]+`；已发布源表不得作为 DDL 目标；禁止 `cascade/replace/properties`（`authored_sql.py:96-108`）
- 占位符字面量正则识别（`<...>`、`${...}`、`{{...}}`、`TODO/TBD`），命中即只能当草稿
- 语句白名单：仅只读 Query 或 Drop+Create 配对；禁止其他写操作、禁止 `SELECT INTO`
- CTE 策略粘性：`allow_cte = allow_cte and args.allow_cte`（`conversation_tools.py:162`），识别出的限制不可被后续调用静默放宽
- 本体快照不可变：交付时 sha256 不一致即要求重新生成（`:95-97`）

### 外层护栏

生成后按表名做 RBAC 表级权限校验（`auth/permission.py:59-74`）；无权限 403 并写审计。接口 `POST /conversations/{id}/messages` 立即返回 202，生成在后台 daemon 线程执行，前端轮询 trace（`api/routes/conversation.py:497-548`）。

---

## 4. 验证

全部收敛在 `validate_authored_sql`，保留模型原文、只在校验副本上归一化标识符（`authored_sql.py:113`）。五道关卡：

1. **语法与边界**：`sqlglot` hive 方言解析；再用 tokenizer 反切语句，识别「语句边界不明确」（`:61-77`）
2. **安全白名单**：只读查询或受限 CTAS；禁止 `SELECT INTO`；CTE 依策略
3. **来源真实性**：源表必须在本体，或**出现在用户原文**中——不含助手历史文本（`:125-129`）。因此助手上一轮虚构的表不会被授权
4. **字段级语义**：把源表替换为占位符，用 `sqlglot.optimizer.qualify` 带 schema 校验列存在性与引用歧义（`:112-141`）
5. **分区有界性**：合并 WHERE 与适用的 JOIN ON；`AND` 取并集、`OR` 取交集，必须同时具备 lower+upper，字面量长度须匹配 `P_DAY`(8)/`P_MON`(6) 且可被 `strptime` 解析（`:23-54`、`:142-162`）

交付一致性另有一层业务验证（`conversation_agent.py:144-163`）：`table` 模式必须有 program、整段 DROP/CREATE 配对、末个目标恰为 `temp_oa_{pid}_result_table`；`query` 模式必须没有 program。

**验证承认自己的盲区**：通过的脚本仍标注「静态校验不证明业务口径正确」；外部表字段标注「未经本体验证」并计入 `unresolved_items`（`authored_sql.py:167-169`）。

系统级验证：`evaluation/generation.py` 提供无会话、无执行记录的评测适配器；`tests/` 中的契约测试把上述不变量锁死（CTE 粘性、DDL 命名空间、外部表授权、占位符降级等）。

---

## 5. 纠正

三档，每档有明确上限：

1. **工具内自纠（预算内不限次）**：工具返回结构化 `errors`，模型自行修正后再次调用 `validate_sql`。主通道。
2. **交付失败回灌一次**：`MAX_DELIVERY_RETRIES = 1`。失败原因包装为可执行指令——修正脚本、重输出完整 JSON、不得虚构；确实无法满足则写入 `unresolved_items`。重试条件严格：必须是可判定的 `ValueError`、无 `unresolved_items`、预算未耗尽（`:299-305`）。**业务事实缺失不消耗重试**。
3. **降级为草稿**：`generation_mode=authored_draft`，保留 SQL 原文、写明错误、回复追加「不可执行」标注（`:319-326`）。草稿带空 program 的 `program_id`，因此不会生成可执行取数记录。

两类「不纠正」同样是决策：

- provider 层异常（HTTP/超时/网络/凭据/截断）只映射为带错误码的失败，**不自动重试**（`:174-190`），避免把不确定伪装成能力问题
- 快照中途变化直接要求用户重问，不尝试修补

---

## 6. 三个横向设计原则

1. **薄 Python，厚模型**：Python 不做关系计划、不做 SQL 渲染、不做二次生成。可控性来自边界校验，而不是流程编排。
2. **可判定即下沉**：凡是能用 AST/pydantic/regex 判定的，一律写成代码并配测试；提示词只保留语义判断。重复表达同一约束的地方（提示词 + 代码）是最容易腐坏处。
3. **失败必须显性**：草稿标注、错误码、inference_evidence、unresolved_items——系统从不假装成功，也不自动抹平失败。

---

## 7. 已知缺口与风险

| 编号 | 现象 | 证据 | 建议 |
|---|---|---|---|
| R1 | 预算数字文档与代码漂移：README/规格写 8 次模型请求，代码为 9 次（第 9 次强制禁用工具） | `README.md` 第 13 行；`conversation_agent.py:17,135` | 统一表述为「8 次工具轮 + 1 次强制收敛」，或收敛为单一常量来源 |
| R2 | 失败 SQL 仍会落库：`_tool_evidence` 刻意不存 SQL，但交付驳回时 trace 存 `rejected_sql` 前 4000 字符，并随 `conversation_messages.trace` 入库 | `conversation_agent.py:22,309-313`；`api/routes/conversation.py:482` | 明确「诊断 vs 数据最小化」取舍，或只存 hash + 行数 |
| R3 | 权限校验与 SQL 校验使用两套解析器：`authored_sql` 走 sqlglot AST，`permission.py` 用正则抽 FROM/JOIN 表名 | `auth/permission.py:18-29` | 表名提取也收敛到 sqlglot，避免子查询/CTE/逗号连接下漏检 |
| R4 | 压缩只发生在轮开始；一轮内最多 9 次模型调用 + 全量工具结果回灌，不再二次压缩 | `agent/context_engineering.py:111-142` | 为工具结果增加按轮预算与裁剪，或对超长字段详情做摘要 |

R1–R4 均不影响当前契约测试通过，属于一致性/健壮性改进项。

---

## 8. 附：简历表述

**项目一句话**：本体驱动的 HiveSQL 取数 Agent，采用「单模型 + 只读能力工具 + 确定性校验」的薄 harness 架构。

**五项短句（可直接入简历）**

- **上下文管理**：实现分轮上下文装配器，0.8 触发 / 0.6 目标压缩历史并保留最近 6 轮，摘要失败自动降级确定性提取，单轮只装配一次整段复用。
- **工具接口**：设计 5 个只读能力工具（检索/字段/映射/业务上下文/SQL 校验），Schema 由 Pydantic 生成，参数严格模式 + 唯一命中校验，工具内不调模型、不执行 SQL。
- **约束**：三层约束体系——提示词承载业务语义，Pydantic 契约锁定输出格式，代码硬边界约束 DDL 命名空间、占位符、CTE 策略与 9×16 调用预算。
- **验证**：基于 sqlglot AST 的五道交付校验（语句白名单/来源真实性/字段存在性与歧义/分区有界性/结果表与 DROP-CREATE 配对），校验不通过不重写原文。
- **纠正**：失败原因回灌一次重试，不可修复时降级为标注「不可执行」的草稿并保留原文；业务事实缺失不消耗重试预算。

**可量化的支撑数字**：5 个只读工具、9 次模型 / 16 次工具调用硬预算、1 次交付重试、40 项契约测试（全部通过）、压缩比 0.8/0.6 + 保留 6 轮。

---

## 9. 代码索引

| 文件 | 职责 |
|---|---|
| `agent/conversation_agent.py` | 单轮状态机、提示词、输出契约、交付验证、纠错与失败映射 |
| `agent/conversation_tools.py` | 五个只读能力、参数模型、快照锁定、SQL 预校验 |
| `agent/context_engineering.py` | 上下文装配、token 估算、压缩与回退 |
| `ontology_core/authored_sql.py` | SQL 静态校验与程序装配 |
| `api/routes/conversation.py` | 会话接口、异步生成、trace 轮询、权限与审计挂载 |
| `auth/permission.py` | 表级 RBAC 校验 |
| `evaluation/generation.py` | 无会话评测适配器 |
| `tests/test_conversation_capabilities.py` | harness 契约测试 |
