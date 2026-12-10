# WB 第一包交付记录（后台多身份口径 + 上传同意凭据）

文档 ID：WB-RESULTS｜修订：0.1｜更新日期：2026-12-10。状态：**已交付，未推送**。

本文件登记"工作台与多身份"包**第一包**（后台口径，不做界面）的实际交付内容、
执行的命令与读数，以及**没做到的部分**。开工记录见 [WB/DESIGN.md](DESIGN.md)，
对外口径见 [工作台与多身份（后台口径）v1](../../../contracts/workbench-multi-identity.md)。

## 一、交付了什么

### 1.1 归属与可见性（`src/apcore/workbench/ownership.py`）

- 归属三层：企业 `company_id`、群 `group_id`、人 `owner`（＝租户内令牌主体）；
  租户仍是**物理隔离**边界（每个租户一份任务库），未改。
- 可见性判据**只有一处**：`ownership.visible_to`。带人批准权限（`approve`）的主体可见全部，
  否则**仅创建者可见**；**归属未标注**的历史记录只有带批准权限的主体可见。
- 归属从创建起就在：由服务端从调用身份推导并落库，不接受客户端声明归属主体。
- 裁剪清单集中在 `ownership.INTERNAL_ONLY_FIELDS`，不散落在各接口字段拼装里。

### 1.2 双视图（`src/apcore/workbench/views.py`）

- 同一批 `/v3` 入口支持 `view=client|internal`；**不传 `view` 时按身份判定**
  （带批准权限拿完整视图，其余拿对外视图）。
- **完整视图要权限**：显式 `view=internal` 同样需要人批准权限，
  没有就按 `forbidden`（403）拒——客户端不能靠一个查询参数把自己升格成内部人，
  否则内部旋钮就等于对外公开了。显式要**对外视图**任何人都可以（那是更紧的一侧）。
- 完整视图＝既有领域模型本身（`Task`／`Run`／`Delivery`／`IntakeSession`），
  只做**加字段**（归属），既有语义未改。
- 对外视图是独立瘦模型：模型名与参数、场景标识、预算档与单价、工具名与能力内部 ID、
  落盘路径与内容哈希等内部旋钮一律不出现；
  **裁剪清单 `ownership.INTERNAL_ONLY_FIELDS` 被回归逐个对外视图模型核对过**
  （清单里的字段名一个都不许出现），所以它是可执行的口径，不是注释。
- 对外只表达业务口径：结论＝通过／未通过／未知／已过期；执行档位＝快速／标准／精细。
  档位映射由 `config/budgets.yaml` 的 `tiers` 维护，**匹配不上显示"未标注档位"，不猜**。

### 1.3 上传与同意凭据（`src/apcore/workbench/uploads.py`、`api_models.py`）

- 上传必须带**同意凭据三要素**（谁同意／依据什么／范围多大），**缺一直接拒，
  文件不落盘、记录不落库**。
- 归属从身份推导；附件**在线留存 3 年**，到期时间写在记录里。
- **撤回即删**：删除原始文件并留**删除回执**，回执**分别记正文数（0）与附件数**，
  同意与撤回记录**长期保留**。
- **调取留痕**：读原始内容是显式动作（谁、何时、读了哪一份），记入审计。

### 1.4 写路径按归属校验（读路径之外的新增收紧）

- 读路径早就按归属过滤了；本包把**写路径也补上**：看不见的东西**也动不了**。
- 已加校验的入口（按任务／会话／运行／交付物派生归属）：
  改任务、起运行、停运行、建计划、建规划任务（读／推进／停止）、
  起修复周期（读／推进／停止／恢复）、接续（建／读／列表／**启用**／推进／停止／恢复）、
  复核自动化（建／读／推进／停止／恢复）、代码检查任务（建／读／列表／跑／停／取日志与截图）、
  复核任务（建／读／列表／跑／恢复／停）、建交付物、验收交付物、
  理解会话的尝试（建／读／跑／停）与**理解草案（读／确认）**。
- **写路径的响应也裁剪**：客户侧主体调写接口拿到的同样是对外视图，
  不是完整模型——内部旋钮（模型名、授权标识、落盘路径、执行配置、来源定位指针）
  不顺着写响应流到客户侧。本版覆盖**任务、运行、交付物、理解草案**四类。
  **仍有缺口**：规划任务、修复周期、理解尝试、监督观察等内部流程型写入口的响应未裁剪
  （这些是内部执行链路），已在契约里写明、留第二包前处理。
- 回归 `tests/test_workbench_multi_identity.py` 有一项专门盯这条：
  客户侧主体改别人的任务、起别人的运行、停别人的运行都被 403 拒，
  而拥有者自己照常能改（别把正常流程堵死）。

### 1.5 接口面

- 既有 8 条只读路径（任务、运行、交付物、理解会话）新增 `view` 参数，语义不变：
  `GET /v3/tasks`、`/v3/tasks/{task_id}`、`/v3/tasks/{task_id}/runs`、
  `/v3/runs/{run_id}`、`/v3/runs/{run_id}/deliveries`、`/v3/deliveries/{delivery_id}`、
  `/v3/intake-sessions`、`/v3/intake-sessions/{session_id}`。
- `POST /v3/tasks` 与 `POST /v3/intake-sessions` 新增可选 `group_id`；
  归属主体与企业仍由服务端推导，客户端不能指定。
- 新增 6 条上传路径：`POST/GET /v3/uploads`、`GET /v3/uploads/{id}`、
  `GET /v3/uploads/{id}/content`、`DELETE /v3/uploads/{id}`、
  `GET /v3/uploads/{id}/deletions`。
- **存储不变**：不新增数据库表（沿用 `records` 表新增 kind）、**不改 `user_version`**；
  既有记录没有归属字段时按"归属未标注"处理，**不猜归属、不改写历史行**。

### 1.6 接入面

- 契约 [docs/contracts/workbench-multi-identity.md](../../../contracts/workbench-multi-identity.md) v1。
- 离线快照 [docs/contracts/workbench-openapi.json](../../../contracts/workbench-openapi.json)
  （12 条路径），由 `scripts/export_workbench_openapi.py` 从运行中的实现导出；
  `--check` 只核对是否漂移。
- `docs/contracts/README.md` 索引新增一行，并登记在索引顶部的接入指引里。

### 1.7 改动文件清单

| 类型 | 文件 |
|---|---|
| 新增 | `src/apcore/workbench/{__init__,ownership,views,uploads,api_models}.py` |
| 新增 | `scripts/export_workbench_openapi.py` |
| 新增 | `tests/test_workbench_multi_identity.py`、`tests/test_workbench_api_contract.py` |
| 新增 | `docs/contracts/workbench-multi-identity.md`、`docs/contracts/workbench-openapi.json` |
| 新增 | `docs/eval/one-agent-upgrade/WB/DESIGN.md`、`WB/RESULTS.md` |
| 改 | `src/apcore/tasks/{models,store,service,api_models,intake_sessions}.py`（归属字段、落库、读路径过滤与 403、**写路径按归属校验**） |
| 改 | `src/apcore/api.py`（`view` 参数与上传路由） |
| 改 | `src/apcore/knowledge/workbench.py`（`visible_to` 转调新单一入口，**语义一字未改**） |
| 改 | `src/apcore/tenancy.py`（`Tenant.company`）、`config/tenants.yaml`（`company` 示例）、`config/budgets.yaml`（`tiers`） |
| 改 | `docs/contracts/README.md`、`DEVELOPMENT.md`、`docs/eval/one-agent-upgrade/M1/CLOSURE.md`、`docs/eval/one-agent-upgrade/STATUS.md` |
| 改 | `tests/test_automatic_verification.py`、`tests/test_review_automation_api.py`、`tests/test_semantic_review_api.py`、`tests/test_task_continuation.py`（**只改读身份的权限范围**，依据见 5.1） |

## 二、执行的命令与读数

| 命令 | 读数 |
|---|---|
| `.venv\Scripts\python.exe -m pytest tests/test_workbench_multi_identity.py -q` | **23 passed** |
| `.venv\Scripts\python.exe -m pytest tests/test_workbench_api_contract.py -q` | **5 passed** |
| `.venv\Scripts\python.exe -m pytest tests/test_task_api.py tests/test_intake_session_api.py tests/test_knowledge_workbench.py tests/test_task_facts.py tests/test_ops.py -q` | **68 passed** |
| `.venv\Scripts\python.exe -m pytest -q`（全仓） | 见第四节"全仓回归" |
| `.venv\Scripts\python.exe scripts\export_workbench_openapi.py --check` | **PASS**（快照与实现不漂移） |
| `.venv\Scripts\python.exe scripts\check_development_docs.py` | 见第四节 |

环境：Windows／PowerShell，Python 走仓库内 `.venv`；`PYTHONDONTWRITEBYTECODE=1`；
凭据只从环境变量取、不落盘；**本包未开跑任何真实模型调用、未消耗额度、未部署、未推送**。

## 三、验收分层（如实分列，不合并成"通过"）

| 层次 | 状态 | 依据 |
|---|---|---|
| 实现完成 | **是** | 上表改动文件全部落地 |
| 行为验证（离线、自建测试） | **是** | 28 项新增回归（23＋5）＋68 项受影响关联回归通过；全仓回归见第四节 |
| 目标效果（真实客户场景） | **未测** | 需要真实客户数据与真实人员，**本包未做**（另需授权） |
| 独立复核 | **部分** | 独立 Agent 复核跑了两轮：第一轮全面对照**被服务商额度上限打断**、未产出报告；第二轮限长复核报出 6 条口径（3 条不通过、1 条部分不通过），**已逐条修并补回归**（见 5.2）；**人类第三方独立审核至今未发生**，如实登记 |
| 界面证据 | **不适用** | 本包不含界面；Electron 客户端属第二包 |

## 四、全仓回归与文档检查

- 全仓回归读数见本节末次运行的输出（命令：`.venv\Scripts\python.exe -m pytest -q`）。
  输入身份：HEAD＝`d41004f` ＋ 本包未提交改动（新增 `src/apcore/workbench/`、
  `tests/test_workbench_*.py`、`scripts/export_workbench_openapi.py`；
  改 `src/apcore/{api.py,tenancy.py,tasks/*,knowledge/workbench.py}`、
  `config/{tenants,budgets}.yaml`）。
- 文档检查：`.venv\Scripts\python.exe scripts\check_development_docs.py`。

**末次全仓回归读数（2026-12-10，一次干净运行）**：

| 命令 | 读数 |
|---|---|
| `.venv\Scripts\python.exe -m pytest -q`（全仓） | **2002 passed**（耗时 16 分 12 秒，零失败、零跳过） |
| `.venv\Scripts\python.exe scripts\check_development_docs.py` | **PASS**（文档登记表一致） |
| `.venv\Scripts\python.exe scripts\export_workbench_openapi.py --check` | **PASS**（快照与实现不漂移） |

说明：这一次运行前清掉了上一次残留的 pytest 进程，避免两个回归并发互相干扰
存储与临时目录；读数来自单一干净运行。

## 五、独立复核与未验证项

- **独立 Agent 复核**：第一次复核（全面逐条对照）在**运行途中被服务商 Token Plan
  额度上限打断**，没有产出报告（如实登记，不冒充"已复核"）；随后改为**限长复核**
  （只查 6 条关键口径），结论见下。
- **未做（如实登记）**：
  - **人类第三方独立审核至今未发生**；
  - **客户视图的真实联调**（真实客户数据与真实人员）未做；
  - **"不出境"**不是代码能单独保证的：代码只保证不主动把内容发往境外地址，
    供应商是否留存与用于训练属采购与合同层面，**本包不含**；
  - **集团跨租户汇总读模型**未做（本包只保证企业声明与可查）。

### 5.1 既有测试按新口径更新的 4 处（记录依据，不删测试）

新口径"同租户内默认仅创建者可见、带人批准权限的可见全部"与 4 项既有测试的旧假设冲突
（那些测试里"有读权限就能读别人的东西"，且任务多半是直接建在存储层、**没有归属**）。
按 DEVELOPMENT.md 第 5 节"旧测试与新目标冲突时记录依据，不能删除测试只为变绿"，
这 4 处**只改读身份的权限范围（补上人批准权限），不改测试要验的那件事**：

| 文件 | 改了什么 | 测试原本要验的 |
|---|---|---|
| `tests/test_automatic_verification.py` | 读身份补 `approve` | 自动核验查询是只读的 |
| `tests/test_review_automation_api.py` | 读身份补 `approve` | 复核自动化的读／写权限边界 |
| `tests/test_semantic_review_api.py` | 读身份补 `approve` | 复核任务的写需要 run 权限、跨租户读不到 |
| `tests/test_task_continuation.py` | 读身份补 `approve` | 接续的读／写权限边界 |

### 5.2 独立复核发现的问题与处理

独立复核（限长版）报了 6 条口径，**3 条不通过、1 条部分不通过**，逐条处理如下：

| 复核发现 | 处理 |
|---|---|
| **删除回执被覆盖**：回执 id 固定、二次撤回把首张覆盖成 0，"撤回记录长期保留"不成立 | **已修**：每张回执一个唯一 id，按发生时间排序；新增回归盯住"撤两次留两张" |
| **写路径不裁剪**：客户侧主体调写接口直接拿到模型名、授权标识、落盘路径、执行配置等内部旋钮 | **已修（覆盖四类）**：任务、运行、交付物、理解草案的**写响应**也走对外视图；新增回归盯住"客户建任务拿不到内部旋钮"。**仍有缺口**：规划任务、修复周期、理解尝试、监督观察等内部流程型写入口的响应未裁剪，已在契约里写明是已知缺口、留第二包前处理 |
| **归属校验漏口**：启用接续、读草案、确认草案三处没按归属判 | **已修**：三处补上按归属校验（草案从它的理解会话继承归属） |
| **上传可挂到看不见的任务**：客户端能指定 `task_id` 挂到别人的事上 | **已修**：挂任务时校验该任务可见，看不见按 `forbidden` 拒；新增回归盯住 |
| 口径漂移：上传需要 `run` 权限、上传详情不返回内容哈希 | **已补进契约**（原来没写） |

### 5.3 交接记录

换模型或移交时先读 [HANDOVER.md](HANDOVER.md)（基线与读数、代码地图、
必须守住的不变量、环境与命令坑、下一步的顺序与退出条件、禁止事项）。

## 六、待所有者决定的事项

| 事项 | 现状处理 |
|---|---|
| 档位（快速／标准／精细）与模型档案、预算档案的具体对应 | 机制与配置位已落；`config/budgets.yaml` 现在只有 `quick`／`standard` 两档，`precise` 待定。匹配不上显示"未标注档位" |
| 历史记录的归属是否补录 | 本包**不提供认领入口**；历史任务在完整视图标注"归属未标注" |
| 群是否应放宽可见性（同群可见） | 本包**不放宽**：默认最紧，群只是归属维度与筛选维度 |
| 撤回是否需要人批准（像知识层的发布／撤回那样） | 本包当前按"上传者本人可撤回"实现；**尚未**按人批准留档三要素实现，待所有者定 |

## 七、下一包（Electron 客户端）的依赖

- 本包后台口径已就位，Electron 可直接照
  [workbench-openapi.json](../../../contracts/workbench-openapi.json) 生成客户端类型。
- 第二包需要所有者决定的：多身份令牌怎么签发、怎么进工作台；界面验收口径。
- 群与外部聊天平台的绑定（薄后台配置管理页）落点待定，数据模型由存储底座包提供。
