# Auto Ontology 能力缺口清单

> 决策：本体层改用 [NVIDIA Auto Ontology](https://github.com/NVIDIA/auto-ontology)（Apache-2.0），
> 本仓库保留取数运行时（工具、交付校验、只生成不执行）。
> 本文只记录"它没有、或与我们契约不一致"的能力，供后续决定补不补。

- 核查日期：2026-12-05
- 核查依据：仓库 `README.md`（commit [`9fba324`](https://github.com/nvidia/auto-ontology/blob/9fba32446a03a62290a4314a336e409fcfb61c52/README.md)）、仓库 API 元数据
- 核查方式：**只读了公开文档，尚未实际部署运行**；标「未确认」的条目必须实测后才能下结论
- 上游状态：19.2k stars / 1.7k forks / 299 open issues；**明确声明暂不接受外部 PR**

## 一、它可以直接接替的部分

| 能力 | 依据 |
|---|---|
| 术语（名称、描述、同义词）与术语到列的映射 | README「Terms」 |
| 关系与 join 路径，含桥表、语义外键 | README「Relationships」「Join」 |
| 同构表族（term families，按 schema 副本分组） | README「group copies of a schema into term families」 |
| 从元数据自动生成草稿（列描述、术语命名、FK 候选） | README「Generate」 |
| 从查询历史生成 SQL attributes（度量口径） | README「SQL attributes」 |
| 向量召回 + rerank 的术语检索 | README「Retrieve」 |
| 人工 certify 的 Web UI | README「Certify」 |
| MCP 只读工具（search_terms / get_term / check_answerable 等） | README「MCP server」 |
| Ossie YAML 导入导出 | README「Import / Export」 |

## 二、缺口清单

### P0：迁移前必须解决，否则取数契约被破坏

| # | 缺口 | 它的情况 | 影响 | 建议 |
|---|---|---|---|---|
| 1 | **只生成、不执行** | `ask_question` 会真的执行 SQL 并返回行；未见"只生成"模式 | 直接接入会绕过现有安全边界 | 运行时不接它的问答；只取它导出的模型数据 |
| 2 | **Hive 支持** | 连接器 10 个，无 Hive；最近的是 Apache Kyuubi（Spark SQL 网关） | 无法对 Hive 表做采样/画像，生成质量下降 | 先连 MySQL 元数据；Kyuubi 作为可选采样源（未确认） |
| 3 | **Hive 分区与账期语义** | 不认识 `_D/_M`、`P_DAY/P_MON`、默认 T-2 / 上一自然月、分区必须有界 | 生成的 SQL 可能缺分区过滤，交付校验必拦 | 保留现有 `temporal_conventions.py` 在装载期自动补策略 |
| 4 | **交付校验（sqlglot AST 规则）** | 有"静态检查 + LLM judge"，但非 Hive 专用，无 DROP/CREATE 配对、`temp_oa_<pid>_result_table` 命名、源表可溯、字段存在、分区双侧有界 | 模型可能产出不可执行脚本 | 保留 `ontology_core/authored_sql.py`，继续做交付闸门 |
| 5 | **不可变版本与完整性** | 本体存 Postgres；Ossie YAML 是交换格式，无版本目录、无 sha256、无活动指针/回滚 | 无法回答"这条 SQL 用的是哪一版本体" | 保留现有 `versions/<v>` + `active-version.json` + sha256 |
| 6 | **生成期间换版检测** | 无对应机制 | 一轮生成中途换本体，结果口径不一致 | 保留 `ConversationTools.check_snapshot()` |
| 7 | **权限与审计接入** | Better Auth + API Token；后端信任 `x-auto-ontology-user-id` 头，摄入/编译接口无鉴权 | 与我们 JWT/RBAC、`audit_logs` 是两套 | 服务放私有网络；导入动作写 `ossie_import` 审计 |

### P1：迁移期需要补，否则流程断裂

| # | 缺口 | 它的情况 | 影响 | 建议 |
|---|---|---|---|---|
| 8 | **草稿工作流**（revision CAS、xlsx/tsv 导入预览、诊断 ID、关系确认闸门） | 有 UI/API 编辑与 certify；无 xlsx 批量导入、无 revision CAS、无稳定诊断 ID | 现有工作台与导入流程不可用 | 保留 `management/` 草稿与校验；只从 Ossie YAML 生成 draft |
| 9 | **评测中心（六维结构比较、包版本锁定）** | 有独立的 `auto-ontology-eval`（BIRD 类基准），非结构化六维比较 | 无法评估"我们关心的口径/分区/关联" | 保留 `evaluation/` |
| 10 | **中文召回质量** | 用 embedding + rerank；中文分词与业务术语效果**未确认** | 中文口语需求可能召回不稳 | 实测；必要时保留现有 n-gram 词项召回做兜底 |
| 11 | **显式表名锚点** | 未见"用户点名物理表 → 强制入选"的机制（未确认） | 用户指定外部表时行为不确定 | 实测；必要时在调用侧补 |
| 12 | **同构表族（市分表）识别** | 文档称 term families，但**未确认**能否识别"同 schema、仅城市 token 不同"的模式 | 全省口径可能只取到一个市 | 实测；必要时用现有 `_build_families` 逻辑兜底 |
| 13 | **模型端点依赖** | 需 REASONING / NON_REASONING / EMBED / RERANK 四类端点 | DeepSeek 无 embedding/rerank | 另配本地 bge 一类；评估成本与延迟 |
| 14 | **字段/术语接口对接** | 有 REST/API，但字段级 schema 未核对 | 工作台读不到它生成的字段详情 | 以 Ossie YAML 为准做转换，不直连它的 API |

### P2：可后补或观察

| # | 缺口 | 说明 |
|---|---|---|
| 15 | **SQL attributes → 业务口径** | 它是"经审核的 SQL 表达式"，我们的 `BusinessRule` 是条件表达式，语义不同；先落到描述，不生成 `rules.ttl` |
| 16 | **PII 标签治理** | 它有 PII 检测；是否进我们的包、如何脱敏未定 |
| 17 | **备份/恢复与多副本** | 本体在 Postgres，需补备份策略与多副本一致性方案 |
| 18 | **审计日志统一** | 两套日志格式，需定义归档与检索口径 |
| 19 | **Ossie 版本兼容锁定** | 交换格式会演进，需固定 converter 版本并留 fixture |

## 三、迁移期的架构边界（避免边做边破）

```
Auto Ontology（旁挂，只做生成）
   └── Ossie YAML ──→ 转换器 ──→ draft.json ──→ 人工 certify ──→ 发布 versions/<v>
                                                                     │
取数运行时（本仓库保留）：工具检索 · temporal_conventions · authored_sql 交付校验 · 只生成不执行
```

- 它**不在**请求链路上：挂掉、换模型都不影响取数。
- 它**不接触**我们的 Hive 连接与执行口。
- 它输出的任何内容都必须经过现有 `DraftValidator` 与交付校验。

## 四、必须实测的六件事

1. 连 MySQL `ontology` / `ontology_meta` 后，术语与列映射的准确率（抽 20 个对象人工看）。
2. 能否识别同构表族（市分表），以及全省口径是否会自动扩全。
3. 中文需求下的术语召回与 rerank 效果。
4. Ossie YAML 的实际字段结构（导出后用 fixture 冻结）。
5. Kyuubi 作为 Hive 采样源的可行性（方言、开销、权限）。
6. 不接问答、只用导出数据时，它的部署是否可裁掉前端与 MCP（降低运维面）。

## 五、变更记录

| 日期 | 变更 |
|---|---|
| 2026-12-05 | 初版；按 README 与仓库元数据梳理，未运行时验证 |
