# 知识层对外 API 契约 v4（工作台接入用）

**这份文档给谁看**：将来开发 One Agent 工作台（Electron 客户端）的人或 Agent。
按本文件接入即可，**不需要改 M4 的数据形状，也不需要读数据库**。

**它是什么**：M4 段 5 预留的"将来有客户视图"那一面——知识层对外接口的**逐条说明**：
怎么鉴权、每个接口能传什么、返回哪些字段、哪些字段会被裁剪、看不见的时候返回什么。

**上位契约**：[知识与经验候选 v9](knowledge.md) 的"对外接口"、"经验资产目录与移交导出"、
"客户事实、业务线归集与引用留痕"三节（语义口径以它为准）；本文是那份契约的**接入手册**
（逐字段、逐示例、附在线与离线两种查看方式）。

**v4 相对 v3 的变化**（队列第 1 项阶段一：企业上下文与知识库体系底座）：新增
**11 条接口**（8 条新路径：客户事实的提草案／详情／确认／改版／撤下／引用记录、
业务线归集、检索入口），语义见本文第五节；路径与 `operation_id` 只增不改，
既有接口的字段与行为一个字没动。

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
| **离线 / 代码评审** | 读仓库里的快照 `docs/contracts/knowledge-openapi.json` | 只含 `/v3/knowledge/*` 这 20 条路径与其依赖的 schema；可直接用来生成客户端类型 |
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

## 三、读取接口（15 条）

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

> 本节这 4 条是 v2／v3 就有的（发布、撤回、提报、试用登记），**每条都要 `approve` 范围**。
> v4 新增的 6 条操作接口（提事实草案、确认、改版、撤下、落引用记录、建业务线）
> 在**第五节**，它们的权限口径**不完全一样**，别照搬本节。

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

## 五、客户事实、业务线归集与检索（v4 新增，队列第 1 项阶段一）

这一节把「这家企业的业务上下文」变成**能查、能引用、有出处**的东西：
客户口径文档、模板、报表里固下来的那几句话，现在是**客户事实**；一次交付引用了哪条
事实的哪一版，会落成一条**引用记录**；事实之上还有一层最轻的**业务线归集**（项目之上一层）。

**语义口径以 [知识与经验候选 v9](knowledge.md) 的
「客户事实、业务线归集与引用留痕」一节为准**，本节是接入手册。

### 5.0 这一节的硬约束（先看这四条）

1. **事实由人确认，不由模型自己宣布**：模型能提**草案**，但确认得有人在产品里点一下，
   并且要 `approve` 权限范围 ＋ 确认留档三要素（**谁确认／什么时候／凭什么**）。
2. **草案不可被引用**：交付引用的永远是确认过的事实。
3. **范围外不引用、跨业务线不引用**：这次交付的适用范围要落在事实的适用范围之内；
   事实归在别的业务线下时引不到。
4. **可见性判据只有一处**（与既有知识层同一处）：默认只有创建者可见，
   带 `approve` 范围的主体能看见本租户全部条目。

**这一节提供的 11 条接口**（8 条新路径）：

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/v3/knowledge/facts` | 事实清单 |
| GET | `/v3/knowledge/facts/{fact_id}` | 事实详情 |
| POST | `/v3/knowledge/facts` | 提一条**事实草案** |
| POST | `/v3/knowledge/facts/{fact_id}/confirm` | **人点确认** |
| POST | `/v3/knowledge/facts/{fact_id}/revise` | 改版（新的一版仍是草案） |
| POST | `/v3/knowledge/facts/{fact_id}/withdraw` | 撤下（历史与引用记录都留着） |
| GET | `/v3/knowledge/facts/{fact_id}/references` | 这条事实的引用历史 |
| POST | `/v3/knowledge/facts/{fact_id}/references` | 落一条**引用记录** |
| GET | `/v3/knowledge/business-lines` | 业务线清单 |
| POST | `/v3/knowledge/business-lines` | 建一条业务线（或给它加项目） |
| GET | `/v3/knowledge/context` | 检索入口（事实 ＋ 经验 ＋ 客户材料） |

### 5.1 事实清单

```
GET /v3/knowledge/facts?business_line_id=&source_kind=&keyword=&limit=200
```

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `business_line_id` | string | 否 | 只看这条业务线下的事实 |
| `source_kind` | string | 否 | 只看某一类来源（`material`／`upload`／`decision`／`delivery`／`experience`） |
| `keyword` | string | 否 | 在标题与正文里找 |
| `limit` | int | 否 | 1–1000，默认 200 |

返回 `FactView` 数组（服务端过滤：只返回调用方看得见的）。

`FactView` 字段：

| 字段 | 类型 | 说明 |
|---|---|---|
| `fact_id` | string | 事实号（`f-` ＋ 16 位摘要） |
| `title` / `statement` | string | 一句人话标题与事实正文 |
| `business_line_id` | string | 归集位置（空＝还没归到任何业务线下） |
| `source_kind` | string | 来源类型（机器值） |
| `source_label` | string | 来源类型的业务叫法（界面照它显示，如「上传材料」） |
| `source_excerpt` | string | **来源摘录**：这句话的依据是哪一段 |
| `scope` | string | 适用范围（点分路径；多范围用 `+` 分隔） |
| `version` | int | 第几版 |
| `state` | string | `draft`（草案）／`confirmed`（已确认）／`withdrawn`（已撤下） |
| `referenceable` | bool | 现在是否可被引用（**只有已确认的事实可被引用**） |
| `owner` / `tenant_id` | string | 归属主体与租户 |
| `created_at` / `updated_at` | datetime | 时间 |
| `confirmation` | object\|null | 人确认留档：`confirmer`、`confirmed_at`、`basis` |
| `reference_count` | int | 这条事实被引用过多少次 |

### 5.2 事实详情

```
GET /v3/knowledge/facts/{fact_id}
```

返回 `FactView`（字段同 5.1）。

**不存在 → 404；存在但看不见 → 403。** 界面别把这两件事显示成同一个。

### 5.3 提一条事实草案

```
POST /v3/knowledge/facts
Content-Type: application/json

{
  "title": "对账口径：按差异单逐笔核对",
  "statement": "出月报前先按差异单逐笔核对，差异单为空的月份才可直接汇总。",
  "scope": "project-alpha.report",
  "source_kind": "upload",
  "source_ref": "上传件 upl-123",
  "source_excerpt": "三、对账口径：差异单逐笔核对后再汇总。",
  "business_line_id": ""
}
```

| 字段 | 说明 |
|---|---|
| `title` / `statement` | 一句人话标题与事实正文 |
| `scope` | 适用范围（点分路径；多范围用 `+` 分隔）——**事实能不能被引用由它决定** |
| `source_kind` | 来源类型：`material`／`upload`／`decision`／`delivery`／`experience` |
| `source_ref` | 来源指针（指得到产品已经记录的东西） |
| `source_excerpt` | **从来源里摘出来的那一段**——空摘录不入库（说得出「依据是哪一段」才收） |
| `business_line_id` | 可空；给了就必须真实存在，否则 404 |

**要点**：

- 落库状态是 `draft`，**提草案不等于事实成立**；草案不可被引用。
- **同样的内容再提一次就是同一条**（幂等）：返回同一条事实，不追加新版本、不改状态。
- **模型与客户端的默认令牌可以提草案**（要 `run` 范围）；**确认不行**（见 5.4）。
- 返回 `FactView`（201）。

### 5.4 人点确认

```
POST /v3/knowledge/facts/{fact_id}/confirm
Content-Type: application/json

{
  "confirmer": "客户方财务负责人",
  "confirmed_at": "2026-12-24T08:30:00+00:00",
  "basis": "与 2026 年 11 月对账流程文档第 3 节一致"
}
```

| 字段 | 说明 |
|---|---|
| `confirmer` | 谁点的确认（**业务记录**，不是授权依据） |
| `confirmed_at` | 什么时候点的 |
| `basis` | 凭什么（依据是什么） |

**三要素缺一直接拒**（`invalid_request`）；还要 `approve` 权限范围——
模型与客户端的默认令牌触发不了这个入口。

`confirmation` 里的 `confirmer` 是业务记录，**不是授权依据**：
授权依据永远是服务端解析出的身份与权限范围。界面只负责收集人给的留档，
**不得由前端或模型自动填充**。

确认后状态 `draft → confirmed`，`referenceable` 变成 true。返回 `FactView`。

### 5.5 改版

```
POST /v3/knowledge/facts/{fact_id}/revise
Content-Type: application/json

{
  "title": "对账口径：按差异单逐笔核对（含跨月）",
  "statement": "出月报前先按差异单逐笔核对；跨月差异单也要一并核。",
  "scope": "project-alpha.report",
  "source_kind": "upload",
  "source_ref": "上传件 upl-123",
  "source_excerpt": "三、对账口径：差异单逐笔核对（含跨月）后再汇总。"
}
```

**留空字段沿用当前版**（不用整条重填）。要点：

- 改版**追加一个新版本**（`version` ＋ 1），**旧版仍在**——「某次交付引用的是哪一版」查得到；
- **新的一版仍是草案**，同样要人点确认才成立；
- 已撤下的事实**不能改版**（`conflict`）；
- 返回 `FactView`（新版本）。

### 5.6 撤下

```
POST /v3/knowledge/facts/{fact_id}/withdraw
Content-Type: application/json

{
  "reason": "这条口径已被新的对账制度取代"
}
```

- **撤下是终点**：撤下之后不能再确认、不能再改版；
- **历史不抹**：既有版本与**引用记录**都留着（用过它的交付仍然查得到它）；
- 撤下后 `referenceable` 为 false，新的引用被拒（`conflict`）；
- 要 `approve` 范围；返回 `FactView`。

### 5.7 引用历史与落引用记录

```
GET /v3/knowledge/facts/{fact_id}/references
```

返回 `FactReferenceView` 数组（**只追加**：改版前的引用仍然查得到）。
`FactReferenceView` 字段：

| 字段 | 类型 | 说明 |
|---|---|---|
| `reference_id` | string | 引用号（`fr-` ＋ 事实号 ＋ 摘要） |
| `fact_id` / `fact_version` | string／int | 引的是哪条事实的**哪一版** |
| `business_line_id` | string | 事实所在业务线 |
| `task_id` | string | 那次交付所在的任务（**范围判定按它所属的项目算**） |
| `run_id` / `delivery_id` | string | 可空；留痕要能定位到哪次运行、哪份交付物 |
| `conclusion_ref` | string | **支撑了哪一句结论** |
| `scope` | string | 这次交付的适用范围 |
| `at` / `actor` / `reason` | | 时间、谁落的、为什么 |

```
POST /v3/knowledge/facts/{fact_id}/references
Content-Type: application/json

{
  "task_id": "task-007",
  "run_id": "run-003",
  "delivery_id": "dlv-002",
  "conclusion_ref": "结论第 2 段：11 月差异单已逐笔核对"
}
```

**四道不可绕过的门**（服务端判，接口不代劳）：

1. **看得见才引得到**（可见性判据只有一处）；
2. **只引确认过的事实**——草案与已撤下的事实引不到（`conflict`）；
3. **范围外不引用**——这次交付的范围要落在事实的适用范围之内（口径与既有范围判定一致）；
4. **业务线之间不自动互见**——事实归在别的业务线下时引不到（`conflict`）。

**引用记录是产品自己写下的引用事实**，不是模型的自述；返回 `FactReferenceView`（201）。

### 5.8 业务线归集

```
GET /v3/knowledge/business-lines
```

返回 `BusinessLineView` 数组：

| 字段 | 类型 | 说明 |
|---|---|---|
| `business_line_id` | string | 业务线号（`bl-` ＋ 16 位摘要，**只由名字决定**） |
| `name` | string | 业务线名字（如「对账」「客服」） |
| `project_ids` | array | 归在这条业务线下的项目号 |
| `owner` / `tenant_id` | string | 归属主体与租户 |
| `created_at` / `updated_at` | datetime | 时间 |
| `fact_count` | int | 这条业务线下有多少条事实（当前形态） |

```
POST /v3/knowledge/business-lines
Content-Type: application/json

{
  "name": "对账业务线",
  "project_ids": ["P-001", "P-002"]
}
```

**四条口径**：

1. **业务线不是权限体系**：它只说明「哪些项目归在同一条业务线下」，
   可见性仍走既有那一处判据，**不新建任何权限模型**；
2. **靠人指认**：产品不自动识别业务线；
3. **项目必须真实存在**：项目编号取自既有项目台账，台账里查不到就拒收（`invalid_request`）
   ——**不替人猜项目**；
4. **同名即同一条**：再提一次同名的业务线就是**给它加项目**（返回同一条 `business_line_id`），
   不是新建一条；项目集合每变一次追加一行，旧记录仍在。

### 5.9 检索入口

```
GET /v3/knowledge/context?business_line_id=&keyword=&source_kind=
```

按**业务线、关键词、来源类型**查「事实 ＋ 经验 ＋ 客户材料」。
返回 `ContextSearchResult`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `tenant_id` | string | 归属租户 |
| `business_line_id` / `keyword` / `source_kind` | string | 用了哪些筛选条件（回显，便于核对「查的是什么」） |
| `hits` | array | 命中项（`ContextHit` 数组） |
| `note` | string | **没查到时如实写「没查到」** |

每个 `ContextHit`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `kind` | string | `fact`（事实）／`experience`（已发布经验）／`material`（客户材料） |
| `item_id` | string | 命中项的标识 |
| `title` | string | 标题 |
| `statement` | string | 命中正文（事实是事实正文；经验是做法正文；材料是文件名） |
| `source` | string | **来源说明**：这句话的依据在哪儿 |
| `business_line_id` / `scope` / `version` | | 归集位置、适用范围、版本 |
| `at` | datetime | 时间 |
| `rank_reason` | string | 排序依据（业务线匹配度、确认次数、适用范围宽窄） |

**五条口径**：

1. **带来源**：每条命中都说得出依据在哪儿；
2. **查不到就如实说查不到**：`hits` 为空时 `note` 写明「没查到」——
   **不编内容、不拿别的东西凑数**；
3. **只返回看得见的**：事实按既有判据过滤；经验沿用「只收已发布且未撤回 ＋ 看得见」；
   材料沿用上传那一处的判据；
4. **有排序依据**（事实·已确认优先，其次时间新近），**但不承诺「最优」**；
5. **给了业务线就只查那条业务线下的东西**。

### 5.10 这一节的已知边界

- **缺口清单本体不在这里**：属阶段二，本轮只留判据（见
  [知识契约 v9](knowledge.md) 第六节）；
- **上下文参与规划与执行不在这里**：属阶段三，本轮不动规划器；
- **业务线靠人指认**，产品不自动识别；
- **界面入口不在这里**：工作台接入面按上面这 11 条接口接。

---

## 六、接入建议（给写工作台的人或 Agent）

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
8. **确认按钮必须是人点的**（第五节 5.4）：界面收集确认人／确认时间／确认依据三项，
   缺项就别发请求，也**不要预填成固定值**；提草案（5.3）可以由模型代劳，
   **确认与撤下不行**。
9. **界面照 `state` 与 `referenceable` 渲染，不要自己推**：
   草案、已确认、已撤下三档由服务端判；`referenceable` 为 false 的事实不该出现在
   「可引用」的选择列表里。

---

## 七、变更规则与本版不覆盖的事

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
| **缺口清单本体与上下文参与规划执行** | 属队列第 1 项的阶段二／阶段三；第五节只给了判据与检索入口，不实现清单本体、不动规划器 |
| **业务线自动识别** | 靠人指认；第五节不提供自动归类接口 |
