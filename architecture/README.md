# 架构图

三张图依据仓库源码（而非仅 README）绘制，框内写的是真实模块名，可直接对照 `agent/`、`api/`、`ontology_core/` 阅读。

![总体架构](01-overview.png)

**01-overview.png · 总体分层架构**

五层：客户端 SPA → 接入层 FastAPI → 会话编排层 agent → 本体内核 ontology_core → 数据与外部依赖，底部一行为旁路能力（审计 / 评测 / 监控 / 反馈）。

核心设计：同一个模型负责理解意图、分析口径、编写 SQL；Python 只读本体事实、计算参考账期、做交付校验，不重写模型 SQL，也不执行脚本。

![一次取数请求的调用链](02-request-flow.png)

**02-request-flow.png · 一次取数请求的完整调用链**

泳道图。请求先落库并以 202 返回，后台线程组装上下文后进入单模型 Function Calling 循环：模型按需调用 5 个只读能力（`search_tables`、`read_fields`、`get_field_mappings`、`get_business_context`、`validate_sql`），最多 8 轮工具调用加 1 次强制收口；随后本地做交付校验（AST、DROP/CREATE 配对、目标命名空间、分区有界、表权限），通过才落库为正式结果，失败降级为不可执行草稿。

![本体包发布与装载链路](03-ontology-package.png)

**03-ontology-package.png · 本体包发布与装载链路**

草稿 `draft.json` 是唯一可变状态（revision CAS）；校验通过后构建六文件 RDF 包（`manifest.yaml` + `core/domain/mappings/rules/shapes.ttl`），一次写入 `versions/<version>/` 不再重写；`active-version.json` 指针切换后，进程内 `OntologyRuntime` 换装不可变快照，生成中的会话检测到 sha256 变化即拒绝交付。回滚只移动指针。

## 画进图里的几个事实

- **只生成、不执行**：对话链路产出的取数程序（CTAS）不支持执行；`POST /execute` 只接受单条只读查询，用于预览。
- **两套本体来源并存**：会话与评测读已发布的 RDF 本体包（`ontology_core` + 进程内快照）；`/ontology`、`/sql` 与旧 `agent/orchestrator.py` 仍读 MySQL 的 `ontology` / `ontology_meta` 库，两者不是同一事实源。
- **执行通道尚未真正接入**：Celery broker 当前是 `memory://` 且 `always_eager`，Hive 执行器是 Mock（`impyla` 未在代码中使用）；Redis / Hive 属于配置文件里的名义依赖。
- **兼容链未接线**：`planner → QueryPlan → GenericSqlCompiler`、`inference_* → relational_compiler`、LangGraph 版 `orchestrator` 都有实现与测试，但不参与会话生成，也不做失败兜底。

## 重新生成

图由脚本绘制，改文案或调版式后重跑即可：

```powershell
python architecture/render_architecture.py
```

依赖 Pillow 与 Windows 自带的微软雅黑（`C:\Windows\Fonts\msyh.ttc`），输出 2 倍分辨率 PNG。
