# EnterpriseFlow · 可恢复的差旅报销 Agent

[![EnterpriseFlow checks](https://github.com/fangyunok/enterprise-flow-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/fangyunok/enterprise-flow-agent/actions/workflows/ci.yml)

**一笔 1,290 元的差旅费，为什么只能申请 1,230 元？** 在 [Alice 的示例订单](data/demo_seed.json)里，广州住宿两晚共 860 元，制度规定每晚上限 400 元。住宿可申请 800 元，加上 430 元车票，超出的 60 元会在草稿中单列。

EnterpriseFlow 用 LangGraph 保存审批进度，通过 MCP 查询订单与制度。服务端核算每笔费用，用户核对草稿版本后才能提交。即使在确认前重启服务，也能继续同一笔申请。

[本地运行](#本地运行) · [工作台截图](docs/assets/workbench.png) · [审批与恢复源码](src/enterprise_flow/workflow.py) · [只读规划实测](results/agent_layer_benchmark.md) · [检索对比](#检索与字段提取评测)

![本地工作台展示 Alice 的订单、可申请金额及适用条款](docs/assets/workbench.png)

## 本地运行

使用 Python 3.11 或 3.12。首次安装需要联网，默认 `fixture` 模式使用内置合成数据和确定性解析器，无需模型、GPU 或 API 密钥。

```bash
git clone https://github.com/fangyunok/enterprise-flow-agent.git
cd enterprise-flow-agent
```

在 Windows PowerShell 下执行以下命令。Linux / macOS 可用 `python3` 创建虚拟环境，将后续的 `.\.venv\Scripts\python.exe` 换成 `.venv/bin/python`。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock.txt
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m enterprise_flow doctor --mode fixture
.\.venv\Scripts\python.exe -m enterprise_flow demo --db runs/demo.sqlite --mode fixture
```

[`demo`](src/enterprise_flow/cli.py) 在等待审批时关闭引擎，重新打开文件检查点，模拟用户确认，再用同一决定重试。对照输出中的这些字段，金额单位为分。

```json
{
  "checkpoint_restored": true,
  "total_cents": 129000,
  "eligible_cents": 123000,
  "excess_cents": 6000,
  "final_status": "submitted",
  "repeated_resume_same_submission": true
}
```

最后一项验证同一次审批重试返回原申请编号。重新运行整条 `demo` 命令会发起新任务。

### 在网页上核对草稿

```powershell
.\.venv\Scripts\python.exe -m enterprise_flow serve --db runs/web.sqlite --mode fixture
```

也可在仓库根目录直接运行 `docker compose up --build -d`，同时启动控制台（7861）和 API（8000），无需创建虚拟环境。

1. 打开 <http://127.0.0.1:7861>，切换到 `alice`，进入「业务工作台」。
2. 用下面这段话替换默认示例，点击「分析并准备草稿」。这里显式提供了离线解析器需要的订单号和成本中心。

   > 我于 2026-10-09 至 2026-10-11 去广州出差，请处理 alice-hotel-001 和 alice-train-001，成本中心 CC-ALPHA-OPS。

3. 核对两笔订单、住宿限额、制度版本和超额金额。勾选确认声明，点击「确认当前版本」，工作流会生成申请记录。
4. 点击「再次获取提交结果」，核对两次返回的申请编号。若改用「用勾选订单创建草稿」手动建单，确认后还需点击「提交已确认草稿」。

控制台使用演示身份。流程编排视图通过 SSE 显示执行进度，「可观测性」展示 trace 与用量，「审计与接口」可查看业务事件。用完本地控制台按 `Ctrl+C` 停止服务，再运行下方命令。

## 从只读分析到人工确认

```mermaid
flowchart TD
  A[提取差旅字段] --> B{资料齐全?}
  B -->|否| C[保存检查点并等待补充]
  C --> B
  B -->|是| D[MCP 查询本人订单与制度]
  D --> E[按晚核算并创建草稿]
  E --> F[保存检查点并等待人工确认]
  F --> G{草稿版本与来源仍然有效?}
  G -->|否| H[拒绝旧确认，重新核对]
  G -->|是| I[事务提交，重试返回原编号]
```

| 要核对的问题 | 实现和验证入口 |
| --- | --- |
| 模型能决定金额或身份吗？ | [字段提取器](src/enterprise_flow/model.py)只接收订单号、成本中心、日期、目的地与备注。[MCP 工具](src/enterprise_flow/tools.py)绑定服务端身份，业务代码按整数分和每日生效制度核算费用。 |
| 进程中断后如何继续？ | [工作流](src/enterprise_flow/workflow.py)通过 LangGraph 的 `interrupt` 和 `Command` 暂停、恢复。`AsyncSqliteSaver` 将检查点与业务库分开，按同一 `run_id` 读取。[恢复测试](tests/test_workflow.py) |
| 草稿修改了怎么办？ | [业务服务](src/enterprise_flow/service.py)核对版本和 SHA-256 内容摘要。草稿或来源变更后旧确认失效。同一草稿的提交由写事务、唯一约束和幂等键去重。[业务测试](tests/test_service.py) |
| 新任务会继承什么？ | 只复用用户明确保存的成本中心偏好，复用时重新校验权限。当次显式填写的值优先。详见[架构与失败处理](docs/ARCHITECTURE.md)。 |
| 制度问答能否直接办理申请？ | [只读问答](src/enterprise_flow/policy_qa.py)先检索授权条款。`fixture` 返回来源预览，模型模式校验来源 ID 和字面引文，语义仍需人工核对。 |

### 单独验证只读工具

```powershell
.\.venv\Scripts\python.exe -m enterprise_flow plan --db runs/analysis.sqlite --mode fixture
.\.venv\Scripts\python.exe -m enterprise_flow collaborate --db runs/analysis.sqlite --mode fixture
```

- [`plan`](src/enterprise_flow/planner.py) 展示受限 ReAct 循环的工具参数、观察摘要与停止原因。查看步数、上下文和重复动作限制如何生效。
- [`collaborate`](src/enterprise_flow/agents.py) 由 Supervisor 分派订单核对、条款检索与费用核算。检查三个角色的结论、冲突分级与 `draft_count_after_analysis`。在全新数据库中应为 0。

[本机离线测量](results/agent_layer_benchmark.md)覆盖 30 次正常规划、30 次模拟越权和 20 次多角色协作。越权组每次都提议 `submit_expense`，全部在执行前被阻止，实际工具调用为 0。三组结束后草稿、确认、提交三张业务表均为空。[测量脚本](scripts/benchmark_agent_layer.py) · [角色权限与冲突处理](docs/AGENT_LAYER.md)

## 检索与字段提取评测

制度检索先按租户、部门和生效日期限定候选条款，再比较排序。评测使用 [168 条生成条款](data/policy_corpus.json)和 [226 条查询](data/retrieval_eval_queries.jsonl)，其中 18 条是人工改写。Recall@k 表示期望条款进入前 k 条的查询占比。

| 配置 | Recall@1 | Recall@3 | Recall@5 | 单查询 P50 |
| --- | ---: | ---: | ---: | ---: |
| 关键词 | 0.004 | 0.730 | 0.898 | 224.94 ms |
| 关键词 + hash n-gram | 0.013 | 0.770 | 0.885 | 224.23 ms |
| 关键词 + BGE-M3，RRF 融合 | 0.004 | 0.836 | 0.987 | 525.07 ms |

[检索报告](results/retrieval_eval.md)中，BGE-M3 提高了前五条的命中率，首位命中率与关键词基线持平，单查询中位延迟也有所增加。三组在该查询集上均未返回超出授权范围的条款。[JSON 汇总](results/retrieval_eval.json)和[控制台打包数据](src/enterprise_flow/data/eval_summary.json)仅含前两组。

[字段提取报告](results/model_eval.md)记录的是 `fixture` 离线解析基线。在 [27 条标注样本](data/model_eval_cases.jsonl)中，20 条字段完全匹配，字段级 F1 为 0.925。真实模型需单独运行评测。

### 复现评测与测试

完整测试会导入 FastAPI，增强检索需要额外依赖。以下安装选项与 [CI 配置](.github/workflows/ci.yml)一致，基础演示可以跳过。

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev,retrieval,api]"
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe scripts\smoke_console.py
.\.venv\Scripts\python.exe -m build --wheel
```

[验证记录](docs/EVALUATION.md)列出 189 项测试，涵盖业务规则、编排、检索、问答、可观测性、API 和 SDK。[Actions](https://github.com/fangyunok/enterprise-flow-agent/actions/workflows/ci.yml) 展示 Ubuntu / Windows 与 Python 3.11 / 3.12 的实际运行状态。

以下脚本会更新 `results/` 下的 Markdown 和 JSON 文件。示例加上 `--append` 保留已有报告。首次使用本地 BGE-M3 需下载模型权重。

```powershell
.\.venv\Scripts\python.exe scripts\evaluate_retrieval.py --mode keyword --append
.\.venv\Scripts\python.exe scripts\evaluate_retrieval.py --mode hybrid --embedder hash --append
.\.venv\Scripts\python.exe scripts\evaluate_retrieval.py --mode hybrid --embedder local --device cpu --explain 5 --append
.\.venv\Scripts\python.exe scripts\evaluate_model.py --mode fixture --show-failures 10 --append
```

精排实验可在本地嵌入配置中改用 `--mode hybrid+rerank --reranker local`。默认的 `serve` 与 `serve-api` 使用关键词检索。要在自定义服务中启用向量检索，需显式把 [`build_retriever`](src/enterprise_flow/retrieval.py) 的返回值作为 `retriever` 传给 [`EnterpriseService`](src/enterprise_flow/service.py)。可选本地 FAISS 或 Milvus，嵌入与精排均支持本地模型和 HTTP 服务。[GPU 部署与评测](deploy/gpu/README.md)

## 模型与服务接入

Qwen 与 API 模式都使用 OpenAI 兼容接口。应用只读取进程环境变量，配置项见 [`.env.example`](.env.example)。请将下例地址和模型 ID 换成当前模型服务的实际值。

```powershell
$env:ENTERPRISE_QWEN_BASE = 'http://127.0.0.1:11435/v1'
$env:ENTERPRISE_QWEN_MODEL = 'qwen3:4b-instruct'
.\.venv\Scripts\python.exe -m enterprise_flow doctor --mode qwen
.\.venv\Scripts\python.exe -m enterprise_flow serve --db runs/qwen.sqlite --mode qwen
```

`doctor` 仅检查模型目录。若使用 `--mode api`，配置 `ENTERPRISE_API_BASE`、`ENTERPRISE_API_MODEL`、`ENTERPRISE_API_KEY`，再执行 `scripts/evaluate_model.py --mode api --repeat 3 --show-failures 10 --append` 评估抽取质量。

安装 `api` 扩展后，可通过以下命令启动独立服务。

```powershell
.\.venv\Scripts\python.exe -m enterprise_flow serve-api --db runs/api.sqlite --mode fixture
```

| 集成入口 | 用途 |
| --- | --- |
| [本地 OpenAPI](http://127.0.0.1:8000/docs) · [FastAPI 实现](src/enterprise_flow/api.py) | 查询制度，提交或恢复任务，检查依赖状态。演示身份由请求指定，接入实际系统前需对接可信身份服务。 |
| [Python SDK](src/enterprise_flow/client.py) · [调用示例](tests/test_client.py) | 用标准库访问控制台，管理会话，创建、确认、提交草稿。 |
| [运行追踪](src/enterprise_flow/observability.py) | 按阶段汇总耗时、工具调用和 token 成本，未返回用量的调用单独计数。控制台的 `/api/metrics` 和 FastAPI 的 `/metrics` 输出 Prometheus 文本。 |
| [部署说明](docs/DEPLOYMENT.md) · [发布说明](docs/GITHUB_SETUP.md) | Docker、wheel 与单端口部署。`scripts/build_site_bundle.py` 构建 `dist/site`，`scripts/build_eval_summary.py` 由已保存的结果生成控制台摘要。 |

下一步计划评估交叉编码器对部门专属条款的首位排序效果，为模型回归增加阈值，并探索服务型存储、多级审批和其他申请流程。

代码及内置数据集使用 [MIT 许可](LICENSE)，第三方依赖遵循各自许可证。
