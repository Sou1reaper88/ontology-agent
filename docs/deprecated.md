# 已废弃模块清单

本清单与代码里的 `# DEPRECATED 2026-12-05` 横幅一一对应，由 `tests/test_deprecated_inventory.py` 守护：
新增或删除废弃模块时，必须同时更新这里和文件横幅，否则测试会失败。

**这些模块当前仍可导入、仍被测试覆盖，但不参与取数链路**。删除前必须：全量测试通过、`/ready` 返回 `ontology: ok`、单次生成冒烟通过；每个阶段单独提交，便于 revert。

## 阶段 1：agent 层遗留链

| 模块 | 为什么废弃 | 现行实现 | 处理计划 |
|---|---|---|---|
| `agent/orchestrator.py` | 旧 LangGraph 八节点编排，API 未接入，只有测试引用 | `agent/conversation_agent.py` | 阶段 1 删除 |
| `agent/program_generation.py` | 旧脚本生成服务；`conversation_agent` 仅借用 `derive_program_id()`，迁移后整体删除 | `agent/conversation_agent.py` | 阶段 1 迁出 `derive_program_id` 后删除 |
| `agent/sql_authoring.py` | 旧 SQL 编写服务，无生产调用方 | `agent/conversation_tools.py` + `ontology_core/authored_sql.py` | 阶段 1 删除 |
| `agent/metadata_inference.py` | LLM 元数据推断服务，未接入会话生成，也不做失败兜底 | `ontology_core/metadata_candidates.py` | 阶段 1 删除 |
| `agent/program_planner.py` | 自适应程序规划器，未接入会话生成 | `agent/conversation_agent.py` | 阶段 1 删除 |

## 阶段 2：ontology_core 遗留链

| 模块 | 为什么废弃 | 现行实现 | 处理计划 |
|---|---|---|---|
| `ontology_core/planner.py` | 自然语言到 `QueryPlan` 的旧规划器，只服务影子预览 | `ontology_core/metadata_candidates.py` | 阶段 2 删除 |
| `ontology_core/compiler.py` | 旧 `QueryPlan` 到 SQL 的编译器，只服务影子预览 | `ontology_core/authored_sql.py` | 阶段 2 删除 |
| `ontology_core/query_plan.py` | 旧 `QueryPlan` 契约，仅被 planner/compiler 链使用 | `ontology_core/program_models.py` | 阶段 2 删除 |
| `ontology_core/resolver.py` | 旧语义索引，仅被 planner/program_validation 使用 | `ontology_core/metadata_candidates.py` | 阶段 2 删除 |
| `ontology_core/relational_plan.py` | 关系计划契约，仅被未接线的推理编译链使用 | `ontology_core/metadata_candidates.py` | 阶段 2 删除 |
| `ontology_core/relational_compiler.py` | 关系计划到 Hive 程序的编译器，未接入会话生成 | `ontology_core/authored_sql.py` | 阶段 2 删除 |
| `ontology_core/inference_validation.py` | 推理草稿校验器，仅被未接线的 LLM 推断链使用 | `ontology_core/authored_sql.py` | 阶段 2 删除 |
| `ontology_core/inference_to_relational.py` | 已校验草稿到关系计划的适配器，未接入会话生成 | `ontology_core/authored_sql.py` | 阶段 2 删除 |
| `ontology_core/inference_compiler.py` | 早期推理编译器，仅被包导出与测试引用 | `ontology_core/authored_sql.py` | 阶段 2 删除 |
| `ontology_core/relation_evidence.py` | 关系证据图，仅被未接线的 LLM 推断链使用 | `ontology_core/metadata_candidates.py` | 阶段 2 删除 |
| `ontology_core/program_validation.py` | 程序 DAG 绑定校验，仅被未接线的 `AdaptiveProgramPlanner` 使用 | `ontology_core/authored_sql.py` | 阶段 2 删除 |

## 部分废弃：`agent/ontology_shadow.py`

同一文件里混着两类代码，删改时必须区分：

| 部分 | 状态 |
|---|---|
| `OntologyRuntime` / `get_ontology_runtime` / `RuntimeHealth` | **生产在用**：`api/main.py` 启动恢复、`agent/conversation_tools.py` 读快照 |
| 影子预览（`OntologyShadowService`、`OntologyShadowResult`、`SqlDiff` 等） | 废弃，无调用方；阶段 2 随 planner/compiler 一起删除 |

## 待评估（阶段 3）

| 模块 | 情况 |
|---|---|
| `tools/metadata_lookup.py` | 被 `agent/sql_authoring.py` 与 `tools/llm_client.py` 的遗留函数引用，阶段 1 删除后需重新评估 |
| `tools/llm_client.py` | 同一文件既有生产在用的 `get_llm_client()`（会话模型与上下文压缩），也有遗留的结构化规划函数；需拆分，不能整删 |
| `tools/ontology_client.py` | **保留**：`/sql` 与 `/ontology` 页面仍走 MySQL 这条链路 |
