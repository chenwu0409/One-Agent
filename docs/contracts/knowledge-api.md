# 知识层对外 API 契约 v3（工作台接入用）

**这份文档给谁看**：将来开发 One Agent 工作台（Electron 客户端）的人或 Agent。
按本文件接入即可，**不需要改 M4 的数据形状，也不需要读数据库**。

**它是什么**：M4 段 5 预留的"将来有客户视图"那一面——知识层对外接口的**逐条说明**：
怎么鉴权、每个接口能传什么、返回哪些字段、哪些字段会被裁剪、看不见的时候返回什么。

**上位契约**：[知识与经验候选 v7](knowledge.md) 的"对外接口"与"经验资产目录与移交导出"两节
（语义口径以它为准）；本文是那份契约的**接入手册**（逐字段、逐示例、附在线与离线两种查看方式）。

**v3 相对 v2 的变化**（E1 阶段一：经验资产化）：新增 **2 条只读接口**
（经验资产目录 `/v3/knowledge/assets`、移交导出 `/v3/knowledge/assets/export`），
路径与 `operation_id` 只增不改。

**v2 相对 v1 的变化**（阶段二：经验闭环）：新增 **2 条操作接口**（提报、试用登记）与
**2 条读取接口**（试用登记、试用采用事实），路径与 `operation_id` 只增不改。

---

## 零、先看这里：怎么查看 API 文档

有三种看法，按你手上有没有跑起来的服务选：

| 场景 | 怎么看 | 说明 |
|---|---|---|
| **本机跑着服务**（最常用） | 浏览器打开 `http://127.0.0.1:8000/docs` | FastAPI 生成的交互式文档，可以直接试调；机器可读的那份是 `http://127.0.0.1:8000/openapi.json` |
| **离线 / 代码评审** | 读仓库里的快照 `docs/contracts/knowledge-openapi.json` | 只含 `/v3/knowledge/*` 这 12 条路径与其依赖的 schema；可直接用来生成客户端类型 |
| **要逐条说明与示例** | 本文件 | 字段表、错误行为、可见性规则、接入建议都在这里 |

**离线快照怎么保持是真的**：快照由脚本从运行中的应用生成，改了接口必须重新导出，
否则回归会失败——

```powershell
# 重新导出（改了 /v3/knowledge/* 之后必须跑）
.venv\Scripts\python.exe scripts\export_knowledge_openapi.py

# 只核对是否漂移（回归里跑的也是这个）
.venv\Scripts\python.exe scripts\export_knowledge_openapi.py --check
```

**开发工作台的 Agent 从哪里进**：本仓根目录 `AGENTS.md` → `DEVELOPMENT.md` →
`docs/contracts/README.md`（契约索引）→ 本文件。`DEVELOPMENT.md` 第 1 节也指向这里。

---

## 一、鉴权与身份

请求一律带 `Authorization: Bearer <令牌>`；跨租户访问再带 `x-ap-tenant: <租户号>`。

| 头 | 什么时候要 | 说明 |
|---|---|---|
| `Authorization: Bearer <token>` | 配了令牌时**必须** | 令牌由 `ap tokens --issue` 签发；令牌本身只存哈希 |
| `x-ap-tenant: <tenant>` | 访问非默认租户时 | 缺失时用令牌自带的租户；本机未配令牌时按本机回环访问处理 |

**权限范围**（令牌带哪些能力）决定你能不能看见、能做什么：

| 范围 | 能做什么 |
|---|---|
| `read` | 读候选、已发布经验、撤回记录、引用历史、试用记录、经验资产目录与移交导出（**读接口都要这一档**） |
| `approve` | **发布、撤回、提报、试用登记四个操作入口都要这一档**；另外，带这一档的主体**能看到本租户的全部条目**（不只是自己创建的） |
| `run` | 提交任务类动作（本批接口不涉及） |

三条要记住的：

1. **默认只有创建者可见**。没有 `approve` 范围的主体，看得见的就是自己创建的那些条目。
2. **`approve` 范围不是"给别人发通知"，是"能看见全部 + 能批准"**。签发令牌时按需给，别图省事全给。
3. **客户端传入的身份标识不能当授权依据**：请求里**没有**"我要看谁的"这种字段，
   可见性只按服务端解析出的身份与权限范围判。

---

## 二、通用约定

| 项 | 口径 |
|---|---|
| 前缀 | `/v3/knowledge/*`（与既有 `/v3/tasks`、`/v3/capabilities` 同族） |
| 内容类型 | 请求与响应均为 `application/json` |
| 时间 | ISO 8601，带时区（如 `2026-12-10T08:30:00+00:00`） |
| 状态取值 | 结构化档位：`proposed`／`evaluated`／`published`／`withdrawn`（已提出／已评估／已发布／已撤回） |
| 适用范围 | 点分路径（`project.alpha.report`）；多范围用 `+` 分隔 |
| 分页 | `limit`（1–100，默认 50）与 `after`（上一批最后一条的 `candidate_id`）；返回 `next_cursor`（没有更多时为 `null`） |
| 幂等 | 本批接口**不支持幂等键**：发布与撤回是"人批准一次落一条记录"，重复调用会被状态门挡住（409） |
| 视图参数 | `view=client`（**默认**）或 `view=internal`；取值非法返回 `invalid_request`（400） |

### 错误体与错误码

所有错误都是同一个外壳：

```json
{"error": "forbidden", "message": "这条候选不属于你", "contract_version": "..."}
```

| `error` | HTTP | 什么时候 |
|---|---|---|
| `unauthenticated` | 401 | 没带令牌或令牌不对 |
| `forbidden` | 403 | 令牌有效但缺这一档权限；或**条目存在但你看不见** |
| `not_found` | 404 | 条目不存在，或**跨租户**（不区分，避免泄露存在性） |
| `conflict` | 409 | 状态冲突（例如：撤回一条还没发布的经验；重复发布） |
| `invalid_request` | 400 | 参数不对（例如 `view` 非法、批准留档三要素缺失） |
| 请求体字段不合法 | 422 | FastAPI 的入参校验（缺必填字段、类型不对） |

**一条重要区分**：**看得见但没有权限 → 403；不存在或跨租户 → 404**。
接口**不返回空列表**来暗示"你不能看"——列表接口在服务端过滤，返回的每一条都是你有权看的；
单条接口在看不见时明确报 403。

---

## 三、读取接口（10 条）

### 3.1 候选列表

```
GET /v3/knowledge/candidates?view=client&limit=50&after=<candidate_id>
```

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `view` | `client`\|`internal` | 否 | 默认 `client` |
| `limit` | int | 否 | 1–100，默认 50 |
| `after` | string | 否 | 游标：只返回 `candidate_id` 更大的条目 |

返回 `KnowledgeCandidatePage`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `items` | array | 候选条目（见 3.3 字段表） |
| `next_cursor` | string\|null | 没有更多时为 `null`；有更多时是本批最后一条的 `candidate_id` |

### 3.2 候选详情

```
GET /v3/knowledge/candidates/{candidate_id}?view=client
```

返回单条候选（`client` 或 `internal` 视图）。不存在或跨租户 → 404；存在但看不见 → 403。

### 3.3 候选条目字段

`view=client`（对外视图，**默认**）：

| 字段 | 类型 | 说明 |
|---|---|---|
| `candidate_id` | string | 候选号 |
| `title` | string | 标题 |
| `statement` | string | 结论正文 |
| `scope` | string | 适用范围（点分路径，多范围用 `+` 分隔） |
| `version` | int | 第几版 |
| `state` | string | 状态档位：`proposed`／`evaluated`／`published`／`withdrawn` |
| `owner` | string | **归属主体＝创建者**（不随状态流转改变） |
| `tenant_id` | string | **归属租户** |
| `created_at` | datetime | 首次提出时间 |
| `updated_at` | datetime | 最近一次状态变化时间 |
| `published` | bool | 是否有过发布 |
| `revoked` | bool | 当前是否已被撤回（误撤回被撤销后为 false） |
| `revoked_at` | datetime\|null | 撤回时间 |
| `revoked_by` | string\|null | 撤回的批准人 |
| `validation_count` | int | 验证次数 |
| `rejected_attempts` | int | 其中被否定的次数（发布依据里带反例条数） |
| `adoption_count` | int | 被引用次数 |
| `approval` | object\|null | 人批准留档：`approver`（批准人）、`approved_at`（批准时间）、`basis`（依据） |

`view=internal`（完整视图）= 上面**全部字段**，再加：

| 字段 | 类型 | 说明 |
|---|---|---|
| `task_id` | string | 归属任务号 |
| `source_kind` | string | 来源种类（`run`／`delivery`／`decision`／`refuted`） |
| `source_ref` | string | 来源内部指针 |
| `capability_id` | string | 能力内部 ID（`experience_<候选号>`） |
| `validation_refs` | string[] | 验证记录号 |
| `validation_task_ids` | string[] | 验证所在任务号 |
| `validation_run_ids` | string[] | 验证所在运行号 |
| `publication_ids` | string[] | 发布记录号 |
| `revocation_ids` | string[] | 撤回记录号 |
| `adoption_ids` | string[] | 引用记录号 |

**内部旋钮不进对外视图**：模型名与参数、场景标识、预算档与单价、工具名与能力内部 ID、
归属任务与运行的内部 ID、来源内部指针——对外视图里一个都没有。
裁剪规则集中定义在 `src/apcore/knowledge/workbench.py` 的 `INTERNAL_ONLY_FIELDS`，
**不散落在各接口的字段拼装里**；审计用的批准留档**不因裁剪而缺失**。

### 3.4 已发布经验（列表与详情）

```
GET /v3/knowledge/experiences?view=client&limit=50&after=<candidate_id>
GET /v3/knowledge/experiences/{candidate_id}?view=client
```

形状：`KnowledgeExperiencePage`（`items` + `next_cursor`）与单条 `KnowledgeExperienceView`。

条目字段（`client`）：`candidate_id`、`title`、`statement`、`scope`、`version`、
`owner`、`tenant_id`、`published_at`、
**`available`（现在是否可用：撤回后为 false，误撤回被撤销后恢复 true）**、
`revoked`、`revoked_at`、`revoked_by`、`validation_count`、`rejected_attempts`、
`adoption_count`、`approval`。
`view=internal` 另加：`task_id`、`source_kind`、`source_ref`、`capability_id`、
`publication_ids`、`validation_refs`、`validation_run_ids`、`revocation_ids`、`adoption_ids`。

**列表里含已被撤回的经验**：撤回只追加，历史要看得见；用 `available` 区分"现在还用不用"。

### 3.5 撤回记录

```
GET /v3/knowledge/candidates/{candidate_id}/revocations
```

返回数组（按发生顺序），每条：

| 字段 | 类型 | 说明 |
|---|---|---|
| `revocation_id` | string | 撤回号 |
| `candidate_id` | string | 候选号 |
| `scope` / `version` | string / int | 撤回时的适用范围与版本 |
| `replaces` | string | 撤销一次误撤回时，指向被取代的旧撤回号；否则空串 |
| `at` | datetime | 撤回时间 |
| `actor` | string | 发起撤回的主体（批准人） |
| `reason` | string | 撤回理由 |
| `approval` | object | 人批准留档（`approver`／`approved_at`／`basis`） |
| `owner` / `tenant_id` | string | 归属主体与归属租户 |

### 3.6 引用历史

```
GET /v3/knowledge/candidates/{candidate_id}/adoptions
```

返回数组，每条：`adoption_id`、`candidate_id`、`scope`、`version`、`at`、`actor`、
`reason`、`owner`、`tenant_id`。
**撤回前的引用仍然查得到**（撤回只追加，历史不抹）。

### 3.7 试用登记（v2 新增）

```
GET /v3/knowledge/candidates/{candidate_id}/trials
```

返回数组，每条：`trial_id`、`candidate_id`、`scope`、`version`、`statement`
（登记那一刻的建议原文快照）、`at`、`actor`、`reason`。

### 3.8 试用采用事实（v2 新增）

```
GET /v3/knowledge/candidates/{candidate_id}/uses
```

返回数组，每条：`use_id`、`candidate_id`、`scope`、`version`、`at`、`actor`、`reason`。

它记的是"这次任务真的用上了这条候选的建议"——**未发布阶段**的事实，
与 3.6 的引用历史（已发布经验被采用）是两回事。

### 3.9 经验资产目录（v3 新增）

```
GET /v3/knowledge/assets?view=client&limit=200
```

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `view` | `client`\|`internal` | 否 | 默认 `client` |
| `limit` | int | 否 | 1–1000，默认 200（最多返回多少条经验） |

返回 `KnowledgeAssetCatalog`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `tenant_id` | string | 归属租户 |
| `total` | int | **去重后的经验条数**（同一条经验出现在多个项目下也只算一条） |
| `projects` | array | 按项目归集的分组（见下） |

每个分组（`KnowledgeAssetGroup`）：

| 字段 | 类型 | 说明 |
|---|---|---|
| `project_id` | string | 项目号（归集位置＝适用范围的根段） |
| `project_name` | string | 项目名；**台账里查不到就留空**，不猜 |
| `count` | int | 这一组里的条目数 |
| `items` | array | 组内的经验条目 |

每个条目（`view=client`）：`candidate_id`、`title`、`statement`、`scope`、`version`、
`owner`、`tenant_id`、`published_at`、
**`available`（现在是否可用：撤回后为 false，误撤回被撤销后恢复 true）**、
`revoked`、`revoked_at`、`revoked_by`、`validation_count`、`rejected_attempts`、
`adoption_count`、`approval`、
`project_ids`（它涉及的每一个项目号）、`project_id`（首个项目号，主位置）、
`project_name`。
`view=internal` 另加：`task_id`、`source_kind`、`source_ref`、`capability_id`、
`publication_ids`、`validation_refs`、`validation_run_ids`、`revocation_ids`、`adoption_ids`。

**三条口径**（界面照这三条渲染就对了）：

1. **目录里只有已发布经验**——候选不在里面；
2. **已撤回的仍在目录里**，但 `available` 为假——**「在目录里」不等于「现在可用」**；
3. **归集维度当前只有项目一层**（业务线那一层先留位，不在接口里预留恒空字段）。

### 3.10 移交导出件（v3 新增）

```
GET /v3/knowledge/assets/export
```

返回 `KnowledgeAssetExport`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `schema_version` | int | 导出格式版本（当前 `1`） |
| `generated_at` | datetime | 生成时间 |
| `tenant_id` | string | 归属租户 |
| `entries` | array | 移交条目（见下） |
| `catalog_digest` | string | 整份目录的摘要 |

每个条目（`KnowledgeAssetExportEntry`）：

| 字段 | 类型 | 说明 |
|---|---|---|
| `candidate_id` | string | 候选号 |
| `title` / `statement` | string | 标题与做法正文 |
| `scope` | string | 适用范围 |
| `version` | int | 第几版 |
| `published_at` | datetime | 发布时间 |
| `available` | bool | 现在是否可用 |
| `revoked` | bool | 是否已被撤回 |
| `validation_count` / `rejected_attempts` / `adoption_count` | int | 验证次数／被否定的次数／引用次数 |
| `approval` | object\|null | 人批准留档 |
| `project_ids` / `project_id` / `project_name` | array / string / string | 归集位置 |
| **`content_digest`** | string | **本条内容摘要** |

**对方怎么核对内容没被改过**：

1. 拿收到的这条条目，**去掉 `content_digest` 字段**；
2. 按「键排序、无多余空白、UTF-8 编码」序列化（时间用条目里的原样字符串）；
3. 取 sha256 十六进制——**对上就说明这条内容没被改过**；
4. 整份目录的核对方式一样：把各条的 `content_digest` 按顺序放进 `{"entries": [...]}`，
   按同一口径取 sha256，与 `catalog_digest` 对上。

**导出的三条口径**：

1. **只出对外口径**——不带归属任务、来源指针、能力内部 ID 这些内部旋钮；
2. **只含调用方看得见的条目**——导出不放宽可见性；
3. **只读**——不改任何既有知识记录。

---

## 四、操作接口（4 条，都要人批准）

### 4.1 发布

```
POST /v3/knowledge/candidates/{candidate_id}/publish
Content-Type: application/json

{
  "approver": "所有者",
  "approved_at": "2026-12-10T08:30:00+00:00",
  "basis": "新任务验证通过，且反例已读",
  "reason": "同意把这条经验发布出去"
}
```

返回 `KnowledgePublicationView`：`publication_id`、`candidate_id`、`scope`、`version`、
`at`、`actor`、`reason`、`rejected_attempts`（反例条数）、`approval`、`owner`、`tenant_id`。

### 4.2 撤回

```
POST /v3/knowledge/candidates/{candidate_id}/revoke
Content-Type: application/json

{
  "approver": "所有者",
  "approved_at": "2026-12-10T08:30:00+00:00",
  "basis": "反例已确认，这条经验不再成立",
  "reason": "撤回这条经验",
  "counterexample_ref": "报告里的差异订单号 B-003",
  "replaces": ""
}
```

`counterexample_ref`（反例证据指针）与 `replaces`（撤销一次误撤回时填旧撤回号）可留空。

返回 `KnowledgeRevocationView`（字段同 3.5）。

### 4.3 提报候选（v2 新增）

```
POST /v3/knowledge/candidates
Content-Type: application/json

{
  "task_id": "这次做成的那个任务",
  "title": "先对账再汇总",
  "statement": "出报告前先逐笔对账，再汇总。",
  "source_kind": "run",
  "source_ref": "那次运行的 run_id"
}
```

| 字段 | 说明 |
|---|---|
| `task_id` | 来源任务（提报基于哪次已完成的工作）；它必须存在 |
| `title` / `statement` | 这条经验是什么、怎么做 |
| `source_kind` | `run`／`delivery`／`decision`／`refuted`——**来源指针**，必须指得到产品已经记录的事实；默认 `run` |
| `source_ref` | 对应的那条记录的标识；**可以留空** |

**来源留空时产品自己兜底**：留空就取该任务**最近一次已结束**的运行作为来源
（只认已结束的运行——没跑完的运行还不是"已经记录的事实"）。
这样界面上不必让人去翻运行号；一个已结束的运行都找不到就拒收（`invalid_request`）。

**范围不由调用方写**：产品按来源任务所属的项目算——范围写错会让这条经验在别的任务里被误用。
来源指不到已记录的事实就**不入库**（失败证据写进已证伪清单，只追加），返回 `invalid_request`。

返回 `KnowledgeCandidateView`（字段同 3.3），状态是"待验证"。
**提报只是候选**：不发布、不进能力目录、不带任何权限字段。

### 4.4 试用登记（v2 新增）

```
POST /v3/knowledge/candidates/{candidate_id}/trials
Content-Type: application/json

{
  "task_id": "交给哪个任务去试",
  "reason": "下一个对账任务照这条做，看看行不行"
}
```

| 字段 | 说明 |
|---|---|
| `task_id` | 被指派去试的任务；**不得**等于候选的归属任务，也不得没有项目归属 |
| `reason` | 为什么试这条 |

返回 `KnowledgeTrialView`：`trial_id`、`candidate_id`、`scope`、`version`、`statement`
（建议原文快照）、`at`、`actor`、`reason`。

**被拒的情况**（`conflict`）：候选已撤回、已经发布（已发布的经验不需要再试用）、
试用任务就是候选自己的任务、范围不覆盖那个任务。

登记之后，这条候选会出现在**那个任务**的可选能力里（别的任务看不见）——
这次试哪一条由模型在目录里选；选中了并且真的动手成功，产品就写一条采用事实（3.8）。

### 4.5 四条操作接口的硬约束

1. **必须带 `approve` 权限范围**——模型与客户端的默认令牌没有这一档，**触发不了**这四个入口。
2. **发布与撤回必须带人批准留档三要素**（批准人／批准时间／依据），缺一直接拒（`invalid_request`）。
   提报与试用登记是**人工动作**：它们要 `approve` 范围，但不要求留档三要素
   （提报与试用各自带着自己的业务理由：`title`／`statement` 与 `reason`）。
3. **撤回经批准后即时生效**：批准之后这条经验立刻不再被新任务采用，
   不存在"已批准但仍在用"的空窗。
4. **留档里的 `approver` 是业务记录，不是授权依据**——授权依据永远是服务端解析出的身份与权限范围。
   界面只负责**收集人给的留档**，不得由前端或模型自动填充。
5. 发布与撤回的其余判定（候选状态、验证读数、反例可读、只追加落库）**一律转调知识层既有实现**，
   接口不另写一套——所以不会出现"界面说发布了、库里其实没发布"。

---

## 五、接入建议（给写工作台的人或 Agent）

1. **类型从 OpenAPI 生成**，别手抄字段：读 `docs/contracts/knowledge-openapi.json`，
   或运行服务后读 `/openapi.json`；改了接口记得重新导出快照。
2. **默认用 `view=client`**。只有专家侧视图（调试、审计）才用 `view=internal`。
   客户侧界面**不要**请求 `internal`——服务端虽然不拦，但会把内部标识送到客户屏幕上。
3. **发布／撤回按钮必须是人点的**：界面收集批准人、批准时间、依据三项，缺项就别发请求；
   也不要把批准留档预填成固定值。提报与试用登记同理：界面上就是主人自己点的动作，
   按钮上的理由要人写，不许前端替人编。
4. **列表空 ≠ 没有权限**：列表返回空就是真的没有可见条目；想区分"没有"和"不能看"，
   先看状态码（403 才是不能看）。
5. **不要在客户端缓存归属与可见性判断**：可见性判定在服务端，客户端只按返回值渲染。
6. **失败处理**：403 就提示"需要更高权限或这条不属于你"，404 就提示"不存在"，
   409 就提示"状态已变（可能已被别人发布／撤回），刷新后重试"。
7. **不要直连数据库**：读库会让界面成为第二个真相；契约变了界面就该改，而不是绕过契约。

---

## 六、变更规则与本版不覆盖的事

**变更规则**：路径与 `operation_id` 视为稳定；字段只增不改、语义不复用；
要改就走本契约的修订（`docs/contracts/knowledge.md` 升版 + 本文件同步），并重新导出离线快照。
回归 `tests/test_knowledge_api_contract.py` 会核对：接口清单与本文件一致、离线快照与实现一致。

**本版不覆盖的事（工作台开工时要知道的已知缺口）**：

| 缺口 | 说明 |
|---|---|
| **任务／会话／交付物接口尚未按多身份口径改造** | 本批只把知识层做成了"带归属、服务端可见性、双视图"的样子。既有 `/v3/tasks` 等接口目前只有租户隔离（每个租户一份数据目录），**没有**"我的事／客户 A 的事"这一层归属，也没有双视图裁剪。工作台要展示任务与交付物时，这部分需要另立一包补齐 |
| **既有工作台契约维持现状** | `docs/contracts/task-workbench.md` 按 M2-D02 延期有效，本段不改它的语义；重开时按 IM-BOT-PLAN 0.7 第 13.12 节的清单统一增补 |
| **没有上传入口** | 本段不提供上传文件接口；将来若要上传经验材料，**与任务同等对待**：必须带归属与同意凭据（谁同意、依据什么、范围多大），**缺失即拒绝** |
| **界面与 Electron 客户端本体** | 属 M4 之后的"工作台与多身份"包；本文件只是把接入面写清楚 |
| **多身份实现** | 属 M5-A 阶段；本文件只把"归属 + 服务端可见性 + 双视图裁剪"的口径定下来 |
