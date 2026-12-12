# 工作台与多身份包：交接记录

## 2026-12-12 桌面发行：**真实 COS 发布已完成**（第一次真传）+ 占位地址两道闸门（当前；先于下方各段）

**做了什么**：所有者把 COS 凭证填进 `desktop/release/cos-credentials.local.json` 后，
**真跑了一次发布**——6 个公开产物上传到腾讯云 COS，匿名下载全部可达，内容与本地一致。
真发布还**暴露了一个只有真跑才会出现的缺陷**：桶里的 `release-metadata.json` 里
下载地址还是占位地址（`https://REPLACE_BUCKET.cos.REGION.myqcloud.com/...`），
用户点下载会 404，而且要等到用户真去下载才会发现。现已修掉并加了两道闸门。

**发布事实**：

- 桶 `meetus-1404681563`，地域 `ap-guangzhou`，前缀 `releases/`；
  公开地址 `https://meetus-1404681563.cos.ap-guangzhou.myqcloud.com/releases/<文件名>`；
- 6 个产物全部上传成功，**匿名下载全部可达**；安装包 151,132,670 字节、
  SHA-256 `cc15b5a4846691b6cc394b737ea85dd3b2d46a72f40c1c3bdc13db93577241ad`
  （下载后重算一致）；桶里只有这 6 个公开产物（桶根列举返回 403，未开列举）；
- 结论文件 `desktop/dist/publish-report.json`：`uploaded: true`、`problems: []`。

**这一轮修掉的真缺陷（占位地址进桶）**：

- `desktop/packaging.config.json` 的 `publish.url`（**发布基址**，写进产物里的地址）
  从占位值改成真实地址；
- `desktop/scripts/release-metadata.cjs` 加 `resolvePublishBase()`：发布基址为空或含占位文字
  → **当场报错退出**（退出码 1），支持环境变量 `ONE_AGENT_PUBLISH_BASE_URL` 覆盖；
- `desktop/scripts/publish-release.cjs` 加 `assertNoPlaceholder()`：要传的文本产物里还有占位地址
  → **上传前拦截，退出码 1，一个文件都不传**；
- 两道闸门**都已实测**（注入 `REPLACE_BUCKET` → 拒绝上传；把覆盖变量设成占位值 → 产出脚本报错）；
- 回归：`tests/test_desktop_release.py` 共 **42 项**（新增 4 项占位相关断言）。

**两个地址别搞混**：

| 地址 | 写在哪 | 用途 |
|---|---|---|
| **发布基址** `publish.url` | `desktop/packaging.config.json` | **写进产物里**，客户端按它下载 |
| **公开基址** `public_base_url` | 凭证文件／仓库 Variable `COS_PUBLIC_BASE_URL` | 发布脚本**回读校验**用 |

**待所有者处理（阻塞项）**：自定义域名 `file.meetus.top` 的 **TLS 证书已于 2026-11-02 过期**
（`TrustAsia DV TLS RSA CA 2024`）。`curl -k` 能取到 200 且内容正确，但脚本用 Node `fetch`
回读校验时证书校验失败 → 首轮 `--upload` 判"这次发布不算数"（退出码 1）。
**这是证书问题，不是上传问题**：东西当时已经在桶里。需所有者**续签证书**；
续签前可临时用 COS 原生域名做回读（已实测全过、退出码 0）：

```powershell
cd desktop
$env:COS_PUBLIC_BASE_URL="https://meetus-1404681563.cos.ap-guangzhou.myqcloud.com"
npm run publish:release -- --upload
```

**依据**：[桌面发行与版本纪律契约](../../contracts/desktop-release.md)（`DESKTOP-RELEASE` 1.5）、
[发布流程手册](../../runbooks/desktop-release-publish.md)（`RELEASE-PUBLISH` 1.2，**踩过的坑全在里面**：
7.15 证书过期、7.16 占位地址进桶）。
**源文件修订**：DEV-ROOT 1.92、WB-DESIGN 0.13、STATUS（顶部条目）。

**没做/待办**：代码签名（无证书，按已定两步走）、自动升级（阶段三，只产出清单文件）、
GitHub Actions 那条路**尚未在真实自托管机器上跑过**、
卸载"同时删除用户数据"那道二次确认路径**尚未在真机上点过**；
**业务功能测试由所有者在主干改完后做**。

## 2026-12-12 桌面发行阶段二：安装包 + 打包/发布流程手册（先于下方各段）

**做了什么**：把"双击即用"变成"装完即用"——真打出一个 Windows 用户级 NSIS 安装包并装上跑起来，
并把这条**打包＋发布**流程写成**换台机器、换个 Agent 照做就能复现**的运行手册。

**入口（本地与 GitHub Actions 跑的是同一套脚本）**：

```powershell
cd desktop
npm install          # 只需第一次
npm run release:build            # 阶段 A：打包 + 体检（只产出，不上传）
npm run publish:release -- --dry-run   # 阶段 C：演练，列待传清单与校验值（默认行为）
npm run publish:release -- --upload    # 阶段 C：真传到腾讯云 COS + 回读公开地址校验
```

跑完 `release:build` 得到 `desktop/dist/` 下的安装包、SHA-256 校验文件、下载页与机器可读的构建结论
（`build-release-report.json`）；`publish:release` 得到 `publish-report.json`。
**打包脚本永远不上传；上传默认演练，真传必须显式发起。**

**依据**：[桌面发行与版本纪律契约](../../contracts/desktop-release.md)（`DESKTOP-RELEASE` 1.4）、
[发布流程手册](../../runbooks/desktop-release-publish.md)（`RELEASE-PUBLISH` 1.1，**踩过的坑全在里面**）。
**源文件修订**：DEV-ROOT 1.91、WB-DESIGN 0.12、STATUS（顶部条目）。

**COS 凭证（所有者填，我去取）**：本地文件 `desktop/release/cos-credentials.local.json`
（**已 `.gitignore`，绝不进版本库**，模板 `desktop/release/cos-credentials.example.json`）；
GitHub Actions 走仓库 Secrets `COS_SECRET_ID`／`COS_SECRET_KEY` 与 Vars
`COS_REGION`／`COS_BUCKET`／`COS_PREFIX`。环境变量优先级最高；脚本不把密钥写进任何文件／日志／报告。

**实跑读数**：

- 安装包 `desktop/dist/OneAgent-0.1.0-setup.exe`，144.1 MB，SHA-256 `0d4c71fc…`；
  本机静默装到 `%LOCALAPPDATA%\Programs\One Agent\`，开始菜单与桌面快捷方式就位，
  卸载项显示"One Agent 0.1.0"；
- **随包后台是真的**：`resources\backend\python.exe` 起得来（嵌入式 CPython 3.13.17 +
  按 `requirements.lock.txt` 装的锁定依赖），随机端口，运行时发现信息写在
  `%USERPROFILE%\.one-agent\runtime\workbench-runtime.json`，`/v1/meta` 探活通过，数据格式版本 1；
- 密钥落**用户数据目录**下的 `credentials`，**不在安装目录**；
- 卸载**默认保留** `%USERPROFILE%\.one-agent`，删数据是单独一个选项、要过两道确认；
- 安装目录体检：没有 `.env`／`credentials`，自研代码扫不出真实凭据。

**这一轮修掉的真缺陷**：本地 Ollama 带了个内置占位密钥，首启只看"有没有密钥"，
于是新装的机器永远被当成"已经配好了"，用户从来看不到"接入信息"页。
现在由后台算 `catalog.ready` 与每个来源的 `configured`（占位值不算配置好），
并去掉 Ollama 的内置占位密钥；新增 6 项回归。

**接续时补修的真缺陷（发布链路）**：发布脚本的公开地址拼接会把 `prefix` 无条件拼在 base 后面，
而 `public_base_url` 的合法写法有两种（**桶根地址**／**已含前缀**）——按后者填写时回读会去取
`.../releases/releases/xxx` 这个不存在的地址，于是"公开可下载"这条硬门槛永远过不去，
发布传完了也会被判"这次发布不算数"。现已改成先看 base 里有没有前缀再决定拼不拼，
并由回归锁住（`tests/test_desktop_release.py` 共 **38 项**；改回旧写法该回归立刻失败）。
手册新增已知坑 **7.14**，契约 DESKTOP-RELEASE 升 1.4。全仓回归 **2107 passed / 0 failed**。

**怎么再跑一次**：

```powershell
cd desktop
npm run release:build            # 阶段 A：完整打包 + 体检
npm run release:verify           # 只对已有产物做体检
npm run publish:release -- --dry-run   # 阶段 C：演练上传清单
cd ..; .venv\Scripts\python.exe -m pytest tests/test_desktop_release.py -q
```

**没做/待办**：代码签名（无证书，按已定两步走）、COS 桶名与地域（待所有者定）、
**尚无一次真实 COS 上传**（只实跑过演练）、GitHub Actions 那条路**尚未在真实自托管机器上跑过**、
自动升级（阶段三，只产出清单文件）；**业务功能测试由所有者在主干改完后做**，本轮只保证打包发布流程可用。
**已知边界**：卸载脚本按契约写好并通过编译，但**"删数据"那道二次确认路径尚未在真机上点过**。

## 2026-12-12 桌面发行阶段一：双击即用（先于下方各段）

**做了什么**：把工作台从"手动起后台 + 从源码目录跑界面"改成"用户双击一个入口就能用"。
桌面应用的主进程现在当后台的看门人——它复用已经健康的��台、否则自己拉起、
等后台真的可用再开窗口；后台端口是随机的（不再写死 8000）；界面用主进程带来的
一次性身份直接连上，**用户不用手抄令牌**；重复双击不会出现两个后台；谁起谁关；
后台起不来就明确报错、**不开空窗口**。

**依据**：[桌面发行与版本纪律契约](../../contracts/desktop-release.md)（`DESKTOP-RELEASE` 1.1）。
**源文件修订**：DEV-ROOT 1.88、WB-DESIGN 0.10、STATUS（顶部条目）。

**读数（真跑出来的，不是只看代码）**：
- 界面冒烟重跑：**46 屏、45 屏互不相同**（与既有基线一致）；
- `desktop/stage1_e2e.cjs` 六个场景全过：自己起后台（端口随机、界面直接以 `desktop` 身份连上）、
  第二个实例（自己退出、没多起后台）、关窗口（自己起的后台确实没了、发现信息清掉）、
  复用已有后台（界面关掉那个后台还在）、后台连不上（不开空窗口）、发行版数据目录
  （运行时发现信息、数据版本标记、状态与留痕全部落在 `%USERPROFILE%\.one-agent`，仓库里的 `.agent/` 没被碰）；
- `tests/test_desktop_release.py` 17 项通过（已进门禁常规回归集合）；`npm run check`、
  文档清单检查、推送前门禁通过。

**怎么再跑一次**：
- 阶段一端到端：`cd desktop; node stage1_e2e.cjs`（自己起后台）、`node stage1_e2e.cjs --mode=reuse`（复用已有后台）、
  `node stage1_e2e.cjs --mode=broken`（后台连不上）。普通 node 跑，不占桌面应用的单实例锁。
- 界面冒烟：先起 `desktop/smoke_backend.py`（默认 8765 端口），再
  `cd desktop; $env:ONE_AGENT_WORKBENCH_URL='http://127.0.0.1:8765'; npm run smoke:ui`。
- 双击那条路：`powershell -NoProfile -ExecutionPolicy Bypass -File scripts\start_workbench.ps1`。

**这一轮同时改的两处口径（如实记）**：
- **双击入口不再自己起后台**（`scripts/start_workbench.ps1`）——后台的生死由桌面应用管，
  两个后台会互相抢同一个数据目录。要连"已经在跑的后台"用 `-ExternalBackend <地址>`，那条路不接管后台生死。
- **桌面应用与验收脚本分家**（`desktop/main.cjs`）——界面冒烟与真机端到端这两个脚本是
  `require` 主进程文件来借用窗口与接口的，被脚本加载时**不抢单实例锁**（否则会把真的应用挡在门外）、
  **不接管后台生死**。因此现在**可以在桌面应用开着的情况下跑验收**。

**仍未做（属阶段二／三）**：安装包与代码签名、自动升级与更新源、公开下载页、许可与隐私口径；
打包后的后台运行时路径要等阶段二的打包产物才有。

**待所有者定**：~~对外发布的通道~~ **已定＝腾讯云 COS**（所有者已有账号；安装包、更新清单与校验文件放 COS，
公开可下载、不需要登录）。**签名**：所有者定"MVP 阶段先不花钱"——现在接受"Windows 会提示未知发布者、
点'更多信息 → 仍要运行'"，开源后走免费通道（SignPath Foundation 的开源免费计划），
代价是**发布者显示为 SignPath Foundation、每次发布人工审批、不能再做商业双授权**；
托管运行器因账务不可用，打包与发布只能在本机或自托管运行器上跑。
**注意**：大陆地域的 COS 桶绑自定义域名要先做 ICP 备案，地域未定前按非大陆地域规划。

## 2026-12-11 第八轮：真实模型端到端跑通整条业务闭环（15 步、15 屏）（当前；先于下方各段）

**做了什么**：把"权限闸门拦下 → 有权的人给出结论 → 客户提出重做 → 再放行 → 新版本新计划 →
真实执行 → 交付检查 → 客户接受"这后半段也用真实模型在真实后台（开发库）上跑通，
做成可重复脚本 `desktop/real_e2e.cjs`（窗口里真实点击；执行计划这一步客户界面不提供，由放行人身份走后台接口）。

**读数**：**15 步全过、15 屏 15 张不同**（`WB/real-model-screens/`，附 `real-e2e-summary.json`）；
累计花费 **0.434 元**（平台 24 小时额度 200 元）；`desktop` 的 `npm run check` 与 `node --check desktop/real_e2e.cjs` 通过。

**过程中定位并修掉的三个真实缺陷**：
- **动作身份复用**：动作身份按（任务、版本、动作键）认，同一份计划再跑一次会撞上旧动作、闸门不再触发；
  闸门那一跑改用**新的计划身份**（内容不变，换的是这一次执行的来历）。
- **结论引用的产物路径必须真实存在**：否则重做后的第一步读不到文件，动作判成"结果不明"、运行卡在"恢复"态无法恢复。
- **点击要等元素出现**：列表异步加载，在第一帧上点会扑空；点击与行操作改为轮询等待。

**桌面启动器**：新增 `scripts/start_workbench.ps1`，桌面上的 `启动 One Agent 工作台.cmd` 调用它。
复用已健康的后台；谁起后台谁关后台。

**两条待定口径（如实上报，未自行拍板）**：
- 计划要求读一个**不存在的文件**时，动作判成"结果不明"、运行卡在"恢复"态无法恢复——
  要不要改成可判定失败并交人决定下一步，待所有者定。
- **服务商侧的 429 被报成"本租户调用额度已到上限"**（`modelcall.py` 的 `_classify_error` 把上游 429 归为限流，
  `runstate.py` 的 `rate_limited` 条目据此对外措辞），与事实不符：本轮触发的是**服务商套餐额度用满**，
  我们的租户只花了 0.43/200 元。改不改口径待所有者定。

**怎么再跑一次**（同第七轮的命令，把密钥换成机器上仍可用的一把）：
1. 后台带着密钥启动（`.venv\Scripts\python.exe -m uvicorn apcore.api:app --host 127.0.0.1 --port 8000`）；
2. `scripts/prepare_real_e2e.py` 备授权与令牌（密钥写到仓库之外）；
3. `cd desktop; $env:ONE_AGENT_REAL_SECRETS=<密钥文件>; $env:ONE_AGENT_UI_EVIDENCE=<证据目录>; npx electron real_e2e.cjs`。
**每跑一次会在开发库里留下一个项目、一条会话、一个任务和它的运行与交付**——跑之前先想清楚要不要清。

**仍未验收，别当成完成**：真实客户数据联调与人类第三方独立审核至今未发生；
v1.0 定版与客户群 Bot 未开工；未部署、未推送（仓库无远程地址，只做本地提交）。

## 2026-12-11 第七轮：真实模型端到端验收 + 修掉两个真实缺陷（当前；先于下方各段）

**做了什么**：在真实后台（开发库）上把和模型有关的全流程真实走通，并做成**可重复的端到端脚本**——
`desktop/real_e2e.cjs`（窗口里真实点击；执行计划这一步由放行人身份走后台接口），
配 `scripts/prepare_real_e2e.py` 备授权与令牌。

**改完裁剪后重跑真实端到端**：仍是 8 屏 8 张不同，客户视图干净；
默认租户的约束台账没有再出现新的假约束（修复在真实链路上的读数）。

**修掉的两个真实缺陷**：
- 对话页把模型的思考过程原样显示给客户 → 对外视图统一裁剪（`workbench/views.py`）；
- 产品自己拼的"【原话（逐字，不得改写）】"被当成用户立的规矩写进约束台账 →
  约束提升只认用户亲口说的话（`textnorm.owner_words`）。
另修掉放行接口在真实模型下超时的问题（客户端放行请求超时放宽到 5 分钟）。

**回归读数**：逐文件跑，**164 个测试文件、合计 2037 项通过、0 失败**（唯一一次失败是跨进程预算竞态用例在高负载下"子进程没在时限内就位"，已只放宽就位等待时限、不变量断言未放松，同样重负载复现 5 次全过）。

**读数**：真实模型端到端 **8 屏、8 张不同**（`WB/real-model-screens/`，附 `real-e2e-summary.json`）；
新增回归 `tests/test_workbench_message_projection.py` **7 passed**；累计花费 **0.173 元**。

**怎么再跑一次**：
1. 后台带着密钥启动：`$env:MINIMAX_API_KEY = $env:MINIMAX_API_KEY_STARTER` 后
   `.venv\Scripts\python.exe -m uvicorn apcore.api:app --host 127.0.0.1 --port 8000`；
2. 备授权与令牌：`.venv\Scripts\python.exe scripts/prepare_real_e2e.py`（密钥写到仓库之外）；
3. `cd desktop; $env:ONE_AGENT_REAL_SECRETS=<密钥文件>; $env:ONE_AGENT_UI_EVIDENCE=<证据目录>; npx electron real_e2e.cjs`。
**每跑一次会在开发库里留下一个项目、一条会话、一个任务和它的运行与交付**——跑之前先想清楚要不要清。

**契约已升 v10**（新增第十节"对外正文的裁剪"）：客户看到的正文只留用户自己的话与模型的正式回答；
改完这层裁剪后重跑了离线窗口级验收，仍是 46 屏、45 张不同。

**清理口径（所有者 2026-12-11 决定，已执行）**：两个一次性个人令牌留到自然过期；
默认执行授权 PA-07 与默认租户默认授权保留到 2026-12-12 到期；开发库账本保留，
指向一次性临时目录的产物条目不提交。

**仍未验收，别当成完成**：真实客户数据联调与人类第三方独立审核至今未发生；未部署、未推送。

## 2026-12-11 第六轮：客户安全启动与任务级决定已实现（46 屏）（当前；先于下方各段）

**做了什么**：把此前"只有界面、没有写入口"的两条补成契约并实现——客户安全的**启动**
（提出请求 → 等有权的人放行 → 才产生规划作业）与任务级的**人的结论**（结论留档 → 仍需一次显式启动）。
**先契约后代码**：工作台契约升 v9（第九节＝所有者 2026-12-11 定下的四条口径，5.4＝新接口表），再按契约实现。

**四条已定口径**：①默认执行授权来自租户配置里写明的默认授权，没写就明确拒绝、不降级；
②客户点"开始推进"只是提出请求，有权的人放行后才产生规划作业；
③放行与给结论只能由带"人批准"权限的主体作出，留档署名为其主体名；
④结论落档后仍需一次显式启动：客户点"按新要求重做"→ 有权的人再放行 → 才产生新版本与新计划。

**怎么验的**：窗口里真实走通"客户提出请求 → 等放行 → 放行留档 → 给出结论 →
客户提出重做（版本仍是 1）→ 再放行（版本 2，新要求里带上人的结论）"。
客户身份点放行、点记录结论一律 403（服务端按路径形状判，不靠客户端藏按钮）。

**取证口径改了一处**：截图曾拍到"上一屏"的旧帧，长页面还会只拍到页首、关键内容在画面外。
现在抓图前把要证明的那句话滚进窗口，强制整窗重绘，连续两帧一致且不同于上一屏才落盘，否则直接失败。

**读数**：Electron 扩展 smoke **46 屏、45 张不同**（首屏与"切换身份"后那屏同为身份页，不相邻）；
启动与结论新回归 `tests/test_workbench_task_start.py` **8 passed**；客户安全 HTTP 面回归 **6 passed**；
契约回归 `tests/test_workbench_api_contract.py` **5 passed**；`npm run check`、OpenAPI 快照 `--check`（31 路径）、
开发文档清单检查通过；全仓回归 **163 个测试文件全部通过、0 失败**（逐文件跑，合计 2030 项通过）。

**仍未验收，别当成完成**：对话回复页因发送会派发模型请求，仍未取窗口证据；
真实客户数据联调与人类第三方独立审核至今未发生；未运行真实模型、未用真实客户数据、未部署、未推送。

**下一步建议顺序**：①对话回复页的窗口证据（需要不派发模型请求的读回复方式，或另行批准跑一次真实请求）；
②按 `DEVELOPMENT.md` 第 2.6 节继续同步契约/版本/STATUS/HANDOVER；③全仓回归跑完再提交。
**不要**为此运行真实模型、开真实客户数据或自行拍板授权口径。

**运行命令**：先 `PYTHONDONTWRITEBYTECODE=1 .venv/Scripts/python.exe desktop/smoke_backend.py`
（独立终端），再 `ONE_AGENT_WORKBENCH_URL=http://127.0.0.1:8765`、
`ONE_AGENT_UI_EVIDENCE=<本仓 WB/runtime-screens>` 下 `cd desktop; npm run smoke:ui`。
**每轮跑之前要先重启一次性后台**：它复用同一个临时目录，上一轮写入的文件、已撤回的资料与已吊销的令牌会带进下一轮。
抓图编号按流程顺序连续排（现为 01..46）——重跑前先清空 `WB/runtime-screens/`。
仓库无远程地址，只做本地提交不推送。

## 2026-12-11 第五轮：剩余页面的窗口级验收（39 屏）（当前；先于下方各段）

**做了什么**：只补证据，不扩功能面，也不动任何授权口径。此前还有四块只有代码、没有窗口证据：
**上传资料全链路**、**没绑目录的项目文件能力是否真的关着**、
**同一项目里的第二条会话是否独立**、**令牌失效后界面会不会把旧数据留在屏幕上**。

**怎么做的**：
- **上传资料**：选本机文件 → 填同意凭据（谁同意／依据／范围）→ 上传 → 详情里能看到这三样 →
  **调取原文到本机**（读原文留痕）→ 撤回 → 回执显示"附件删除 1"。
- **没绑目录的项目**：文件页写明"文件读取、写入和命令均关闭"；服务端也拒
  （403"项目未绑定本地目录"）——不靠客户端藏按钮。
- **同一项目的第二条会话**：两条会话各自独立、正文不串台；换一个项目，会话列表里没有别处的会话。
- **令牌失效**：后台把令牌吊销后，客户端下一次请求拿到 401，界面回到身份页并提示"身份已失效"，
  上一页的项目、任务、资料**都不再留在屏幕上**。
- 一次性后台加第三个"会被吊销"的本地令牌（主体与客户侧相同，所以失效前看得到同样的数据），
  并加一个**仅本机**的吊销入口：令牌从租户里被摘掉，与管理员吊销走同一条服务端事实。
- 验收脚本里替换原生文件选择框与保存框——**产品代码的对话框路径一行没改**，
  只是由脚本代替人给出"选中的文件"和"保存位置"。

**读数**：Electron 扩展 smoke **39 屏、38 张不同**（首屏与"切换身份"后那屏同为身份页，本就相同）；
工作台定向后端 **192 passed**；客户安全 HTTP 面回归 **6 passed**
（新增两条：没绑目录的项目文件能力在服务端关闭；令牌被吊销后一律 401 且不返回任何旧数据）；
`npm run check`、OpenAPI 快照 `--check`、开发文档清单检查通过；
全仓回归读数见 `DEVELOPMENT.md` 版本变更记录与 `STATUS.md` 顶部。

**仍未验收，别当成完成**：任务级"批准后继续"的安全契约与客户安全的规划/启动入口仍缺；
对话回复页因发送会派发模型请求，仍未取窗口证据；真实客户数据联调与人类第三方独立审核至今未发生；
未运行真实模型、未用真实客户数据、未部署、未推送。

**下一步建议顺序**：①先补"客户安全启动"与"任务级决定"两条契约（先契约后代码，服务端事实源）；
②再补对话回复页的窗口证据（需要不派发模型请求的读回复方式，或另行批准跑一次真实请求）；
③按 `DEVELOPMENT.md` 第 2.6 节同步契约/版本/STATUS/HANDOVER；④全仓门槛满足后再跑全仓回归。
**不要**为此运行真实模型、开真实客户数据或自行拍板授权口径。

**运行命令**：先 `PYTHONDONTWRITEBYTECODE=1 .venv/Scripts/python.exe desktop/smoke_backend.py`
（独立终端），再 `ONE_AGENT_WORKBENCH_URL=http://127.0.0.1:8765`、
`ONE_AGENT_UI_EVIDENCE=<本仓 WB/runtime-screens>` 下 `cd desktop; npm run smoke:ui`。
**每轮跑之前要先重启一次性后台**：它复用同一个临时目录，
上一轮写入的文件与已撤回的资料会带进下一轮（曾表现为"写入核对"等不到）。
抓图编号按流程顺序连续排（第六轮重排后为 01..46），新增段落后旧编号会整体前移——
重跑前先清空 `WB/runtime-screens/`，否则会留下上一轮的旧编号文件。
仓库无远程地址，只做本地提交不推送。

## 2026-12-11 第四轮：人批准留档的窗口级证据 + 修掉两个真实缺陷（先于下方各段）

**做了什么**：只补证据，不扩功能面。知识发布与撤回此前**没有窗口证据**——
这两个入口按设计必须由人批准并留档，客户侧主体驱动不了（服务端按权限直接拒），
所以只能证"客户看不到批准按钮"，证不了"批准留档真的落下并且看得见"。

**怎么做的**：
- 一次性后台里加了一个**带"人批准"权限的本地身份**（`desktop/smoke_backend.py`）；
- 让一条经验候选在**另一个新任务**上验证通过——验证结论由产品从那次运行的
  交付检查算出来，不采信调用方自报"验证通过"；
- 窗口里真实走一遍：**批准发布 → 页面出现"人批准留档"（批准人／批准时间／依据）
  → 撤回 → 撤回留档也在**，并断言"已撤回是终点"的提示在页面上。
- 这段放在整轮流程的**最后**：带批准权限的身份能看到租户内全部东西，不能用它做"跨项目隔离"那段验证。

**读数**：Electron 扩展 smoke **30 屏、29 张不同**；工作台定向后端 46 passed；客户安全 HTTP 面回归 4 passed；
`npm run check`、OpenAPI 快照 `--check`、开发文档清单检查通过；全仓回归 **2019 passed**，1 failed（那 1 条失败是多进程文件锁：Windows 上并发写同一个锁文件被系统拒，**单独重跑与整文件重跑都通过（29 passed）**，属环境偶发，与本轮改动无关——本轮改动只落在客户端与文档，没碰被测的后端读写路径）。

**修掉的两个真实缺陷**：
1. 候选**已撤回**后界面仍给"批准发布"按钮，而后台对已撤回候选拒绝再发布
   （已撤回是终点）——按钮现在按真实状态给，撤回后不再提供发布入口。
2. 渲染层把提示条函数命名为 `alert`，在普通脚本作用域下会**覆盖浏览器原生 `window.alert`**；
   自动化为了压掉原生弹窗把 `window.alert` 置空时，界面自己的提示条会变成 "undefined"
   （此前截图里的提示条因此不可信）——已改名 `notice`。

**仍未验收，别当成完成**：任务级"批准后继续"的安全契约、客户安全的规划/启动入口仍缺；
对话回复页因发送会派发模型请求，仍未取窗口证据；真实客户数据联调与人类第三方独立审核至今未发生。

**下一步建议顺序**：①先补"客户安全启动"与"任务级决定"两条契约（先契约后代码，服务端事实源）；
②再按 UI-DESIGN §6 补齐剩余页面的窗口级验收；③按 `DEVELOPMENT.md` 第 2.6 节同步契约/版本/STATUS/HANDOVER；
④全仓门槛满足后再跑全仓回归。**不要**为此运行真实模型、开真实客户数据或自行拍板授权口径。

**运行命令**：先 `PYTHONDONTWRITEBYTECODE=1 .venv/Scripts/python.exe desktop/smoke_backend.py`
（独立终端），再 `ONE_AGENT_WORKBENCH_URL=http://127.0.0.1:8765`、
`ONE_AGENT_UI_EVIDENCE=<本仓 WB/runtime-screens>` 下 `cd desktop; npm run smoke:ui`。
**每轮跑之前要先重启一次性后台**：它复用同一个临时目录，
上一轮写入的文件与已撤回的资料会带进下一轮（曾表现为"写入核对"等不到）。
仓库无远程地址，只做本地提交不推送。

## 2026-12-10 第二轮：窗口级验收扩到 26 屏（当前；先于下方各段）

**做了什么**：只补证据，不改产品行为。把此前"只有代码、没有窗口证据"的四个页面
做成可复现的界面级验收——任务修订、待决定与受控停止运行、交付核对与人的接受、
知识候选（客户身份看不到批准发布入口）。

**为此补的种子事实**（`desktop/smoke_backend.py`，一次性临时目录，不发模型请求）：
一条已交付的任务（走真实的建任务→建运行→走状态流转→建交付路径，产出真实交付记录与
"literal text check"检查结论）、一条等待人工决定的运行、一条指向该运行的经验候选。
**都走后台写入路径落库，不直接改表**；目录与资料随进程结束销毁。

**读数**：Electron 扩展 smoke **26 屏、25 张不同**（首尾同为身份页，本就相同），
证据在 `WB/runtime-screens/01..26-*.png`；`npm run check`、OpenAPI 快照 `--check`、
开发文档清单检查通过；工作台定向后端测试 42 passed。
**全仓回归读数见 STATUS**。

**新增的自动回归**：`tests/test_workbench_http_surface.py`（4 passed）——客户令牌访问内部流程入口（建规划任务、跑运行、起修复周期、复核自动化、理解尝试、知识发布等）一律 403；客户安全路径（任务级进度、决定投影、项目会话、资料、文件提案）不被误伤；白名单按路径形状判，不靠前缀碰巧相同。

**新发现并修掉的问题**：只等页面标题就开始点行，导致列表尚未加载就找不到目标行
（"row not found"）；另有一次把输入框的"值"当成页面文字来断言（textarea 的值
不在 textContent 里），两处都改成等真实内容出现。

**仍未验收，别当成完成**：任务级"批准后继续"的安全契约、客户安全的规划/启动入口仍缺；
对话回复页因发送会派发模型请求，本轮未取窗口证据；真实客户数据联调与人类第三方独立审核至今未发生。

**下一步建议顺序**：①先补"客户安全启动"与"任务级决定"两条契约（先契约后代码，服务端事实源）；
②再按 UI-DESIGN §6 补齐剩余页面的窗口级验收；③按 `DEVELOPMENT.md` 第 2.6 节同步契约/版本/STATUS/HANDOVER；
④全仓门槛满足后再跑全仓回归。**不要**为此运行真实模型、开真实客户数据或自行拍板授权口径。

**运行命令**：先 `PYTHONDONTWRITEBYTECODE=1 .venv/Scripts/python.exe desktop/smoke_backend.py`
（独立终端），再 `ONE_AGENT_WORKBENCH_URL=http://127.0.0.1:8765`、
`ONE_AGENT_UI_EVIDENCE=<本仓 WB/runtime-screens>` 下 `cd desktop; npm run smoke:ui`。
跑完停掉临时服务。仓库无远程地址，只做本地提交不推送。

## 2026-12-10 OpenCode 接手后的即时交接（当前；先于下方各段）

**基线**：HEAD 仍是 `c5cfd61`，Codex 的第二包增量全部**未提交**（Electron 客户端、
`src/apcore/workbench/{access,project_api,file_api,task_projection}.py`、工作台契约 v7、
UI-DESIGN 0.7、23 屏图集）。本轮改动同样未提交，接手者需先 `git status` 核对。

**本轮做了什么**：只做"证据与验收"，不扩功能面——
1. 修好 Electron 运行截图的证据链：原抓图不等待渲染刷新，多张截图实际是**上一屏旧帧**
   （相邻屏字节完全相同），已改为等待刷新后再抓，并断言相邻两屏截图必须不同；
   顺带修掉四个真实问题（Electron 表达式返回函数导致"对象无法克隆"、模板字符串换行
   造成页面脚本语法错误、文件列表未加载就点击、文件页只等标题不等内容）。
2. 补两条此前没有窗口证据的主流程：**项目文件写入**（预览→修改→差异核对→写入→回执→
   再读确认内容确实变了）与**资料撤回**（详情→撤回确认→回执显示"附件删除 1"），
   另补待决定与知识页空态断言。重跑结果：**16 屏、15 张不同**，截图在
   `WB/runtime-screens/`（01～16）。
3. `desktop/smoke_backend.py` 增加可丢弃的种子数据（一个绑了临时目录的项目、一份已登记资料），
   便于上述两条流程被真实驱动；不发送任何模型请求，临时目录随进程结束销毁。

**读数**：工作台定向后端测试 `42 passed`（`test_workbench_projects`、
`test_workbench_files`、`test_workbench_multi_identity`、`test_workbench_api_contract`）；
`npm run check` 通过；OpenAPI 快照 `--check` 与开发文档清单检查通过；
Electron 扩展 smoke 通过（16 屏）。**全仓回归正在跑**，结果见 STATUS。

**仍需开发，不能标完成**：任务级"批准后继续"没有安全契约（业务歧义必须由人更正范围/
来源并生成新修订、新计划、新运行，不能接成旧运行恢复）；任务创建后没有客户安全的
规划/启动入口（内部 `CreatePlanningJobRequest` 强制 `preauth_id` 与当前修订 ID，
不能把内部旋钮交给客户）；23 屏中仍有页面未做窗口级验收（对话回复、任务修订、
交付验收、停止运行、知识发布）。

**下一步建议顺序**：①等全仓回归读数并写进交付记录；②先补"客户安全启动"与
"任务级决定"两条契约（先契约后代码，保持服务端事实源）；③再按 UI-DESIGN §6 补齐
剩余页面的窗口级验收（对话、修订、交付、停止、知识）；④按 `DEVELOPMENT.md` 第 2.6 节
同步契约/版本/STATUS/HANDOVER；⑤全仓门槛满足后再跑全仓回归。
**不要**为此运行真实模型、开真实客户数据或自行拍板授权口径。

**运行命令**：先 `PYTHONDONTWRITEBYTECODE=1 .venv/Scripts/python.exe desktop/smoke_backend.py`
（独立终端），再 `ONE_AGENT_WORKBENCH_URL=http://127.0.0.1:8765`、
`ONE_AGENT_UI_EVIDENCE=<本仓 WB/runtime-screens>` 下 `cd desktop; npm run smoke:ui`。
跑完停掉临时服务。仓库无远程地址，只做本地提交不推送。

## 2026-12-10 给 OpenCode 的即时交接（最新；先于以下历史段落）

**用户最新指令**：One Agent 第二包代码没有完成就继续开发；因本轮 token 将尽，现要求总结并交接给 OpenCode。接手时先完整读取仓库根目录 `AGENTS.md`、`DEVELOPMENT.md`，依版本清单读源文档，并核对本节与实际 Git 差异。保留全部未提交改动，不重复第一包全仓回归。现行顺序：WB 第一包已完成 → **第二包 Electron 继续编码及验收** → M5；Web 工作台暂缓。当前 HEAD 仍是 `c5cfd61`，本批改动均未提交、未推送。

**本轮可复现结果**：工作台定向后端测试 `42 passed`（`tests/test_workbench_projects.py`、`test_workbench_files.py`、`test_workbench_multi_identity.py`、`test_workbench_api_contract.py`）；OpenAPI 快照 `--check`、开发文档清单检查、`npm run check` 和 `git diff --check` 通过（这些结果在本轮后续分页改动**之前**，分页后仅重新跑了 `npm run check`）。Electron 43 真正启动并通过新建的 `desktop/smoke_ui.cjs` 走通测试令牌登录→无目录项目→项目会话→核对草案→建 Task→切身份；六张运行截图在 `WB/runtime-screens/01-identity.png` 至 `06-switched-identity.png`。这是临时本机服务 `desktop/smoke_backend.py`、租户 smoke、临时数据目录；无模型请求/真实客户数据/生产写入。前一轮 CUA 窗口捕获只得桌面背景，现已由 Electron 自身 `capturePage` 取得实际渲染证据；不能再声称“二进制未下载”或“窗口无法取图”。

**最新未复验改动**：`desktop/main.cjs` 列表路由新增白名单 `after` 查询；`desktop/renderer/app.js` 给项目、会话、任务、待决定、资料列表加“加载更多”；`desktop/smoke_ui.cjs` 扩展到第二项目并断言不显示第一项目任务，新增 `06-isolated-project.png`，切身份截图改名 `07-switched-identity.png`。本轮已跑 `npm run check` 通过，但**扩展后的 Electron smoke 尚未运行**；刚启动的临时后台已停止。下一步先用新临时后台跑扩展 smoke，检查截图与 UI 错误，再补定向回归。截图目录旧 `06-switched-identity.png` 属上一次通过的基线，不要误当新隔离验证。

**关键代码地图**：`desktop/{main.cjs,preload.cjs,renderer/app.js,smoke_backend.py,smoke_ui.cjs}`；`src/apcore/workbench/{project_api.py,file_api.py,task_projection.py,access.py,views.py}`；`src/apcore/api.py`；`src/apcore/tasks/{models.py,api_models.py,service.py,store.py}`；契约 `docs/contracts/workbench-multi-identity.md`、`workbench-openapi.json`，设计 `WB/UI-DESIGN.md` 23 屏。已编码会话来源 Task、任务修订、交付核对与接受、文件提案、资料调取/撤回、知识页。浏览器可见不等于后端权限通过；测试身份须 `auth_required=True`，仅用管理员预签个人令牌，不走本机免鉴权。

**仍需开发，不能标完成**：任务级待决定只有事实、修订和受控停止；“批准后继续”没有安全契约。实际 `BusinessDecision` 只有币种和重复订单两类；`TaskStore._recovery_run` 明确拒绝业务歧义直接续跑。正确路径需人明确更正范围/资料、当前来源摘要和要求，生成新修订、新计划和新运行；`tests/test_business_decisions.py` 给出反例/正常路径。现有任务修订 UI 只编辑原话、目标、验收、限制，服务端会保留未编辑的 `required_checks`/来源引用，遇源文件更换仍可能过期。不要把“修订任务”伪装为已解决决定。另一大缺口是任务创建后没有客户安全的规划/启动入口；内部 `CreatePlanningJobRequest` 强制 `preauth_id`、当前 revision ID，不能把内部旋钮直接给客户或绕过授权。先补任务级安全预览/授权与计划摘要契约，再实现后端和 UI，保持服务端事实源；这是第二包闭环阻断项。

**下一步顺序**：①重跑扩展 Electron smoke 与 42 项定向测试，修复真实失败；②核对 23 屏设计与代码状态，补安全的待决定和任务启动契约/实现，证据与权限先于按钮；③扩展窗口级操作到任务修订、资料、文件写入、交付及失败态，截图和后端记录双重核对；④按 `DEVELOPMENT.md` 同步契约/版本/STATUS/HANDOVER，不能复用本段旧数字；⑤满足全仓门槛才考虑全仓回归。运行命令：先在独立终端用 `PYTHONDONTWRITEBYTECODE=1 .venv/Scripts/python.exe desktop/smoke_backend.py`（PowerShell 按环境变量语法），再以 `ONE_AGENT_WORKBENCH_URL=http://127.0.0.1:8765`、`ONE_AGENT_UI_EVIDENCE=<本仓 WB/runtime-screens>` 运行 `cd desktop; npm run smoke:ui`。服务使用 8765，8000 当时被其他进程占用。测试完成停掉临时服务。没有部署、推送、真实模型调用或 MAEF Harness 源码改动的授权。

## 2026-12-10 第二包现行接续（覆盖下方 1.64 时点）

现行 DEV-ROOT 1.65、工作台契约 v6、UI-DESIGN 0.6、EXEC-ORDER 1.19；第一包完成 → **第二包 Electron 实施中** → M5。本批按所有者“代码先完成一批，再联调测试”顺序完成：`Task.origin_conversation_id` 与跨项目会话校验、工作台 TaskProgress 的原要求/目标/验收、任务修订安全包装（保留未编辑的来源证据）、交付核对/接受包装、Electron 身份/项目切换状态清理、任务草案确认、任务修订/停止、知识详情、资料原文调取/撤回确认和文件差异确认。OpenAPI 快照 28 路径。相关 42 passed，`npm run check`、快照 `--check`、`git diff --check` 通过；这不是全仓或 UI 验收。

测试环境：`desktop/smoke_backend.py` 使用临时目录、个人令牌、`auth_required=True`，默认 loopback 8765（8000 当时被其他进程占用），未发送模型请求。Electron 43 用 `ONE_AGENT_WORKBENCH_URL=http://127.0.0.1:8765` 启动，系统列出 One Agent 工作台窗口，但当前 CUA 窗口捕获是桌面背景且激活失败，无法证明登录及 23 屏实际交互。以前“Electron 二进制未下载”的记载是历史，不再作为现行阻断。

下一步：先解决真实窗口捕获/交互，按 UI-DESIGN §6 用隔离测试身份逐屏核对身份、项目隔离、任务建立、资料与文件操作及失败态。任务级待决定的批准续跑另需安全契约：`TaskStore._recovery_run` 对 business_decision 明确要求修订任务/来源和新计划，不能把单一批准按钮接成旧运行恢复；现有 UI 如实提供查看、修订、停止，第二包不得标为审批闭环。不要为此运行真实模型或重跑第一包 2002 项全仓历史验证。验收时分别报告目标—契约—代码—证据、未测项、独立审核状态。

## 2026-12-10 第二包最新增量（优先于下方 1.63 记录）

现行 DEV-ROOT 1.64、工作台契约 v5、UI-DESIGN 0.5、EXEC-ORDER 1.19。新增 `src/apcore/workbench/task_projection.py` 和 `/v3/workbench/tasks/{task_id}/progress`、`/v3/workbench/decisions` 两条只读投影，桌面端新增资料上传撤回、待决定事实、文件差异确认；OpenAPI 快照现为 25 路径。工作台关联 39 passed，`npm run check`、快照 `--check`、文档清单检查通过。Electron 运行二进制下载无进展，窗口级检查未执行；不能把静态语法检查当 UI 验收。

下一步：补待决定的批准/拒绝服务端动作契约与按钮、任务草案确认链路，核对跨项目迟到响应和上传/文件写入窗口交互，再做 Electron 真实窗口证据。需要继续完善客户端测试与真实操作证据；当前不做全仓回归。首包 2002 passed 是历史基线，非本包结论。

## 2026-12-10 第二包实施接续（最新）

用户已明确按最新 23 屏 UI 开发，覆盖项目、多会话、可选本机目录，并核对后端 API 契约。现行 DEV-ROOT 1.63、EXEC-ORDER 1.19、工作台契约 v4、UI-DESIGN 0.5；第一包完成 → 第二包 Electron 实施中 → M5，M0–M4 结论不变。下面旧“待审核/尚未编码”是历史时点，不是当前状态。

本次基线 HEAD `c5cfd61`，保留已存在的设计文档和 23 屏图集未提交差异；新增 `src/apcore/workbench/{project_api,file_api,access}.py`、项目台账与任务服务修订、新 `/v3/workbench/*` 路由、项目过滤任务列表、`desktop/` Electron 43 初版。已更新 `scripts/export_workbench_openapi.py` 和 23 路径离线快照，测试 10 passed，`npm run check`、快照 `--check`、`git diff --check` 通过。Electron 依赖已在本地安装，`node_modules` 被 `desktop/.gitignore` 排除，尚未完成窗口级操作/截图。

下一步按 UI-DESIGN 页面 ID 对照真实接口：先补任务级进度和决定投影及资料上传撤回、文件差异确认；再验证身份切换、跨项目隔离、失败态与全部关键页面。当前客户端仅有身份、项目、会话、任务、资料清单、文件预览、交付列表的真实数据初版；待决定/知识/草案仍占位。旧项目/线程接口仅给有批准权限主体，个人令牌走新工作台入口。定向测试通过不等于第二包完成；目标效果、真实客户联调、独立审核均未测。当前不启动全仓回归，因最小闭环仍未稳定。

## 2026-12-10 接续核对（第二包准备中，优先于下方交接时点的“下一步”）

**后续同日决定（现行）**：所有者已批准管理员预签个人令牌、桌面端不签发或沿用本机免鉴权身份、客户不调用内部流程入口而看任务级进度、最小界面验收范围；要求**真正开工编码前先审核整套界面设计**，并进一步明确项目内多会话、跨项目上下文隔离、可选本地目录与受控文件读写。现行候选为 [UI-DESIGN.md](UI-DESIGN.md) 0.4、[23 屏总览](ui-overview.png)、[逐屏图](ui-screens/)与[静态原型](ui-gallery.html)，含项目列表／新建／首页／无目录状态、不同项目和同项目会话、项目文件与写入核对、对话到 Task 草案及原决定／资料／交付页面；旧[单张风格参考](electron-ui-concept.png)只作历史。工作台口径契约为 v3（方向明确，**未实现**）。现有代码 Project.root 必填、旧未绑定项目线程回退仓库根、线程读取只按租户授权，不能直接给客户用。当前下一步是审核整套页面与项目/会话/文件/任务级进度/决定 API 缺口，再开产品代码；不按下方历史“先补响应、再开第二包”直接编码。现行 DEV-ROOT 1.62，EXEC-ORDER 1.19 未变；M0–M4 无影响。

接手时入口 DEV-ROOT 1.58、EXEC-ORDER 1.19；已核对 STATUS、第一包 DESIGN/RESULTS、工作台契约 v1 与实际代码。接手时 HEAD 为 `c5cfd61`（比下方第一包 HEAD 多一次仅文档交接提交），工作区干净；本次新增第二包接续核对在 [DESIGN.md](DESIGN.md)，尚未修改产品代码、尚未运行第二包行为验证。第一包的 2002 passed 仅是历史基线，不能算第二包结果。

现行选择仍是 WB 第二包（Electron）。现有 `tenancy.authenticate` 支持 Bearer 与本机默认租户免鉴权，`service.issue_token` 要 `manage_tokens` 且可签可吊销的租户令牌，Electron 客户端尚不存在。内部流程写响应仍返回 `IntakeAttempt`／`PlanningJob`／`RepairCycle`／`SupervisionObservation` 等完整对象；第一包契约已列为缺口，未误写为已修。只读路由模型探针实际发现 `executeIntakeAttempt` 含 `dry/model_key/preauth_id`、`advancePlanningJob` 含 `dry/model_key/plan_id/preauth_id/revision_id`，不能靠 Electron 隐藏字段解决。

本次无真实模型调用、无生产数据、无部署或推送；独立审核与真实客户联调仍未发生。交付前复核开发规约版本、实际差异与新证据。下方的“HEAD 应为 35f3971 / 工作区干净”仅是交接提交前的历史基线。

> 写给接手本仓的下一个开发 Agent（当前是 Codex）。本文只作指针与约束，
> 事实以本文列出的源文档和实际代码为准；本文与代码冲突时以代码与源文档为准，
> 并按 `DEVELOPMENT.md` 第 2.6 节把差异同步回来。
> 记录时间：2026-12-10；对应提交：`35f3971`（本地提交，**仓库无远程地址，未推送**）。

---

## 一、接手前必须做的三件事

1. **完整读根目录 `AGENTS.md` 和 `DEVELOPMENT.md`**（`DEVELOPMENT.md` 是顶层规约兼文档导航，
   现行版本 1.58）。`AGENTS.md` 里写明"先完整读取仓库根目录 AGENTS.md 并依其执行"，
   很多工具默认不读 `AGENTS.md`，**需要在工具的项目指令或初始任务里显式加上这一句**。
2. **按 `DEVELOPMENT.md` 第 2.1 节的现行版本清单打开源文档**，核对文档 ID 与修订号，
   不要凭文件名日期或"待审核"字样判断授权与状态。核心要读：
   - `docs/eval/one-agent-upgrade/M1/CLOSURE.md`（EXEC-ORDER 1.19）：**现行执行顺序**，优先于任何历史建议顺序。
   - `docs/eval/one-agent-upgrade/STATUS.md`：统一进展入口。
   - `docs/contracts/workbench-multi-identity.md`：**本包对外口径契约 v1**（业务语义以此为准）。
   - `docs/eval/one-agent-upgrade/WB/DESIGN.md`（开工记录）与 `WB/RESULTS.md`（交付记录）。
3. **看实际 git 状态**：`git status` 与 `git log --oneline -5`。当前应干净，HEAD=`35f3971`。

## 二、基线与读数（可复现）

| 项 | 读数 |
|---|---|
| HEAD | `35f3971 feat(workbench): 工作台与多身份包第一包（后台多身份口径 + 上传同意凭据）` |
| 工作区 | 干净，无未提交改动，无临时文件残留 |
| 全仓回归 | `.venv\Scripts\python.exe -m pytest -q` → **2002 passed in 972.57s**（一次干净运行，零失败零跳过） |
| 文档检查 | `.venv\Scripts\python.exe scripts\check_development_docs.py` → **PASS** |
| 接口快照防漂移 | `.venv\Scripts\python.exe scripts\export_workbench_openapi.py --check` → **PASS** |
| 本包新增回归 | `tests/test_workbench_multi_identity.py`（23 项）＋ `tests/test_workbench_api_contract.py`（5 项） |
| 模型调用 | 本包**未开跑任何真实模型调用、未消耗额度**、未部署、未推送、未访问生产数据 |

读数写在 `WB/RESULTS.md` 第四节。

## 三、第一包做成了什么（业务口径）

这一包只做**后台多身份口径 + 上传同意凭据**，**不含界面**。面向用户的可感知结果是：

1. **每件事都带归属**：任务、理解会话、上传材料从创建起就记着"哪个租户、哪家企业、哪个群、哪个人"。
2. **可见性只有一处口径**（`ownership.visible_to`）：
   - 带"人批准"权限的主体 → 同租户内**可见全部**；
   - 其他主体 → **只看得见自己创建的**；
   - 历史数据没标归属 → **只有带人批准权限的看得见**（不做猜测式放开）。
   - 显式要内部视图（`view=internal`）**也要人批准权限**，没有就 403；不传 `view` 则按身份自动判定；
     `view=client` 任何身份都能要。
3. **两种视图**：完整视图给内部专家；对外视图（瘦模型）只表达业务口径——**结论档位、执行档位**，
   内部旋钮（模型名、预算档、工具名、落盘路径、内容哈希、来源定位指针）**不进对外视图**。
   档位映射由平台维护（`config/budgets.yaml` 的 `tiers`），匹配不上显示"未标注档位"，**不猜**。
   **读响应和写响应都裁剪**（写响应已覆盖任务、运行、交付物、理解草案四类）。
4. **看不见的东西也动不了**：挂在任务／会话／运行／交付物下的 **56 处入口**都先按归属校验，
   看不见按 403 拒（改任务、起停运行、计划与规划任务、修复周期、接续与启用接续、复核自动化、
   代码检查、复核任务、验收交付物、理解草案的读与确认、会话尝试）。
5. **客户材料上传必须带同意凭据三要素**：谁同意、依据什么、范围多大。**缺一直接拒，文件不落盘、记录不落库**。
   附件在线留存 3 年；**撤回即删**并留删除回执（分别记正文数 0 与附件数；**撤几次留几张，互不覆盖**）；
   同意与撤回记录长期保留；调取原始内容留痕；上传挂任务时校验该任务可见。
6. **没有新增数据库表、没有改 `user_version`、没有改租户隔离模型**；任务与理解会话加了归属字段，
   运行与交付物从任务派生归属。

## 四、代码地图

新增：

- `src/apcore/workbench/ownership.py` — 归属三层（企业/群/人）、**可见性唯一判据** `visible_to`、
  集中裁剪清单 `INTERNAL_ONLY_FIELDS`、视图判定 `resolve_view`、`require_visible`。
- `src/apcore/workbench/views.py` — 双视图与档位（`task_view` / `run_view` / `delivery_view` / `session_view` /
  `draft_view`）。
- `src/apcore/workbench/uploads.py` — 同意凭据、留存、撤回即删与删除回执、调取留痕。
- `src/apcore/workbench/api_models.py` — 上传请求体与视图模型。
- `scripts/export_workbench_openapi.py` + `docs/contracts/workbench-openapi.json`（12 条路径离线快照，`--check` 只核对漂移）。

改动：

- `src/apcore/tasks/{models,store,service,api_models,intake_sessions}.py` — 归属写入、列表服务端过滤、越权 403、56 处写路径校验。
- `src/apcore/api.py` — 既有 8 条只读路径新增 `view` 参数；新增 6 条 `/v3/uploads/*`；写响应裁剪。
- `src/apcore/knowledge/workbench.py` — `visible_to` 转调新单一入口，**对外语义一字未改**。
- `src/apcore/tenancy.py`（`Tenant.company`）、`config/tenants.yaml`、`config/budgets.yaml`（`tiers`）。
- 4 项既有测试**只改读身份的权限范围**（补人批准权限），不改测试要验的那件事——依据见 `WB/RESULTS.md` 5.1。

## 五、必须守住的不变量（接手后别改坏）

- **可见性只有一处判据**。任何新入口的可见/不可见判断都走 `ownership.visible_to`／`require_visible`，
  不要另起一套（例如"同群就可见"这种放宽目前是**未决**，见第七节）。
- **写路径与读路径一样判**：新加的写入口必须先按归属校验，否则"我的事／客户的事"只在读时分开。
- **对外视图不得含内部旋钮**；新增对外字段要先对照 `INTERNAL_ONLY_FIELDS` 核对。
- **档位不猜**：映射不上就是"未标注档位"。
- **上传缺同意凭据 → 直接拒且不落盘不落库**；撤回回执**每张各留各的**，不得覆盖。
- **判定层不采信被测对象自评**；缺测写 `null`／未知，**不写 0**。
- **发布与撤回都要人批准**，批准人／时间／依据留档。
- **M4 边界不变**；冻结件 `M4-CASES.json` 不改。

## 六、环境与命令（含本机坑）

- Python 走仓库内 `.venv`：`F:\projects\oneagent\.venv\Scripts\python.exe`；设 `PYTHONDONTWRITEBYTECODE=1`。
- **凭据只从环境变量取，不落盘**；`.env` 已在仓库（勿提交、勿外传）。
- **PowerShell 下复杂引号（尤其含中文与嵌套引号）容易失败**：本轮多次因引号报错，
  改用**临时 `.py` 脚本文件**执行（放在 `C:\Users\<user>\AppData\Local\Temp\opencode\`），改完即删。
- **PowerShell 控制台显示中文会乱码，但文件内容正常**——用 `python -c` 以 `utf-8` 读文件核对，
  不要凭控制台输出判断文件是否损坏。写文件一律 `encoding="utf-8"`，**不带 BOM**。
- **提交信息**同样建议先用 `open(..., encoding='utf-8')` 写消息文件，再 `git commit -F <file>`。
- 仓库 `.gitattributes` 统一 `eol=lf`，`git status` 里的 CRLF 警告属正常。
- **跑全仓回归前先清掉残留 pytest 进程**（两个并发回归会互相干扰存储与临时目录，读数不可信）：
  `Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -like "*pytest*" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }`
- 全仓回归约 16 分钟，**放后台跑**，不要在前台等待。
- 仓库**无远程地址**：只做本地提交，**不推送**。

## 七、待所有者（用户）决定的事项——不要替用户拍板

按建议处理顺序：

1. **内部流程型写入口的响应裁剪**（规划任务、修复周期、理解尝试、监督观察）——**建议在开第二包前先补掉**，
   这些写响应目前仍带内部旋钮，已在契约里写明是已知缺口。
2. **Electron 客户端（第二包）**：多身份令牌怎么签发、怎么进工作台；界面验收口径。
3. **档位对应**："精细"档到底对应哪个模型与预算档案（现在只有快速／标准两档，无"精细"）。
4. **历史记录归属要不要补录**（现在标"归属未标注"，**没有认领入口**）。
5. **同群是否放宽可见性**（现在默认最紧，群只作归属与筛选维度）。
6. **撤回上传是否也要"批准人／批准时间／依据"三要素**（现在按"上传者本人可撤回"实现）。

用户明确说过：**不要用内部编号和术语回复，要用需求和业务口径回答，先给答案**。
回复与文档都按这个口径写。

## 八、明确没做的（如实登记，别当成已完成）

- Electron 界面本体（属第二包）、登录与身份签发、群与外部聊天平台绑定、派生事实采集。
- "不出境"不是代码能单独保证的：代码只保证不主动把内容发往境外地址，供应商是否留存与用于训练属采购与合同层面。
- **客户视图的真实联调**未做（需真实客户数据与真实人员，**另需授权**）。
- **人类第三方独立审核至今未发生**。
- **独立 Agent 复核**：第一轮（全面逐条对照）在运行途中被**服务商 Token Plan 额度上限**打断、未产出报告；
  第二轮限长复核报出 6 条口径（3 条不通过、1 条部分不通过），**已逐条修并补回归**（处理记录见 `WB/RESULTS.md` 5.2）。
- 目标效果（真实客户场景）**未测**——验收分层如实记为：实现完成／行为验证通过／目标效果未测／独立复核部分。

## 九、下一步的顺序与退出条件

现行顺序（EXEC-ORDER 1.19）：**第一包（已完成）→ Electron 工作台第二包 → M5（位置"丙"）**。

**第二包开工前**：

1. 先补第七节第 1 项（内部流程型写响应裁剪），补完跑相关回归并更新 `WB/RESULTS.md` 与契约的"已知缺口"一节。
2. 在 `WB/DESIGN.md` 追加第二包的**开工记录**（按 `DEVELOPMENT.md` 第 3 节模板：目标、架构归属、契约、
   现状证据、验收、权限；顺序版本与选中的执行项编号也要写）。
3. 开工记录写完再改代码。

**验收纪律（对所有后续包同样适用）**：

- 每包都要有**目标—契约—代码—验收证据**的映射；未验证项明确列出，不合并成"通过"。
- 行为验证只写**离线自建测试**的真实读数；目标效果没测就写"未测"，**不写 0、不写推测值**。
- 判定层不得采信被测对象自评。
- 交付前跑：`pytest -q`（后台）、`scripts\check_development_docs.py`、`scripts\export_workbench_openapi.py --check`
  （改过接口就必须重导快照，否则回归直接失败）。
- 文档同步按 `DEVELOPMENT.md` 第 2.6 节主动完成；**上下文将耗尽或移交前先落盘**（聊天总结只是指针）。

## 十、禁止事项

- **不擅自部署、不推送、不开跑真实模型调用（不消耗额度）、不做真实外部写入。**
- 不改 M0–M4 的目标、契约、验收与判定读数；不改租户隔离模型；不新增数据库表、不改 `user_version`。
- 不删既有测试来让回归变绿；旧测试与新口径冲突时**只改读身份的权限范围并登记依据**。
- 不把"没测"写成"通过"，不把"实现完成"写成"目标达成"。
