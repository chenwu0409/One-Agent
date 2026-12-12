文档 ID：RELEASE-PUBLISH｜规约版本：1.2｜更新日期：2026-12-12。

# 桌面发行版发布流程（本地 / GitHub Actions 通用）

这份手册的读者是**任何要发布 One Agent 桌面安装包的 Agent 或人**。
目标：照着做就能得到一个可安装、可运行、不含用户数据与密钥的安装包，
把它发到**腾讯云 COS**（发布通道），并让下载页上的校验值与产物一致。

**最重要的一条**：本地跑和 GitHub Actions 跑的是**同一套脚本、同一套步骤、同一套门禁**——
`npm run release:build`（打包＋体检）与 `npm run publish:release`（上传＋回读校验）。
两条路只是"在哪儿执行"不同，**不会出现"一套流程两种结果"**。

纪律先摆在这里（与 [桌面发行与版本纪律契约](../contracts/desktop-release.md) 一致）：

1. **上传是唯一会写到外部的动作**，所以**默认演练**（`--dry-run`），要真传必须显式加 `--upload`。
2. **不签名**（MVP 阶段所有者定的口径：无签名安装包，下载页写明 Windows 会提示"未知发布者"）。
3. **安装包不含用户数据与密钥**。用户数据在 `%USERPROFILE%\.one-agent`，由后台运行时创建。
4. **桶里只放公开产物**：安装包、校验文件、下载页、更新清单。不放密钥、证书私钥、内部构建产物。
5. **版本号只有一个**：桌面应用版本 = 后台发行版本 = 数据格式契约里的版本。

**当前状态（2026-12-12）**：已用**真实凭证**完成过一次真传（桶 `meetus-1404681563`，
地域 `ap-guangzhou`，前缀 `releases/`）：6 个产物全部上传成功，匿名下载全部可达，
安装包下载后 SHA-256 与本地一致。自定义域名 `file.meetus.top` 的证书已过期（见 7.15），
需所有者续签。GitHub Actions 那条路**尚未**在真实自托管机器上跑过。

---

## 1. 流程总览

| 阶段 | 做什么 | 本机命令 | GitHub Actions |
|---|---|---|---|
| A 打包 | 装配随包后台 → 打 NSIS 安装包 → 产出校验值与下载页 | `npm run release:build` | 同左（同一个脚本） |
| B 验收与门禁 | 装一遍、按清单验收、跑回归与文档清单检查 | 见第 3 节 | `发布前门禁` 那一步 |
| C 上传 | 把产物传到 COS，并回读确认**公开可下载** | `npm run publish:release`（真传加 `--upload`） | 同左（同一个脚本） |
| D 公告 | 下载页写清版本、大小、SHA-256、**未签名**提示 | 人工 | 人工 |

产物清单（都在 `desktop/dist/`）：

| 产物 | 是否上传 | 说明 |
|---|---|---|
| `OneAgent-<版本>-setup.exe` | 是 | 安装包本体 |
| `OneAgent-<版本>-setup.exe.blockmap` | 是 | 增量更新用（阶段三自动升级消费） |
| `latest.yml` | 是 | 更新清单 |
| `SHA256SUMS.txt` | 是 | 校验值，给用户核对完整性 |
| `release-metadata.json` | 是 | 机器可读的版本／大小／校验值 |
| `index.html` | 是 | 下载页（模板 `desktop/release/index.html`，脚本按真值渲染） |
| `build-release-report.json` | 否 | 构建结论（机器可读） |
| `publish-report.json` | 否 | 发布结论（机器可读） |
| `win-unpacked/` | 否 | 解开后的应用目录（调试用） |

---

## 2. 阶段 A：打包

### 2.1 一条命令

```powershell
cd desktop
npm install                # 只需第一次；依赖装在 desktop/node_modules
npm run release:build
```

内部按顺序做五步，**每步都自带检查**，任何一步不过就立刻停：

1. **前置检查**：Node 版本、依赖、7za 工具集、本地 Electron、仓库 `.env` 是否存在；
2. **装配随包后台**：下载嵌入版 CPython → 按 `requirements.lock.txt` 装依赖 →
   放入后台源码／配置／锁文件 → 重写 `python313._pth` → **真起一次后台并探活**；
3. **打安装包**：electron-builder + NSIS；
4. **产出发布元数据**：SHA-256、下载页；
5. **体检**：产物齐不齐、装目录里有没有夹带 `.env`／凭据文件／真实密钥。

### 2.2 前置条件

| 东西 | 要求 | 没有怎么办 |
|---|---|---|
| Node.js | **20 以上**（实测 24.13.0 / npm 11.6.2） | 装 LTS |
| 仓库虚拟环境 | 仓库根目录的 `.venv`（装配依赖要用它的 pip）；或设 `ONE_AGENT_PYTHON_HOME` | 见根 README 的安装步骤 |
| 7za 工具集 | `desktop/.runtime/toolsets/7zip/bin/7za.exe`（或设 `ONE_AGENT_7ZIP_PATH`） | 见 2.3 |
| 网络 | 能下 Python 嵌入包（约 10MB）与 PyPI 依赖 | 见 2.4 |

### 2.3 7za 工具集（**必须手工放，不要让打包器自己下**）

electron-builder 需要一个 7-Zip 命令行工具来做 NSIS 压缩。本机实测它**自动下载会卡住**，
整条流水线会停在那里（表现是打包命令一直没反应，也不报错）。

放法：下载 7-Zip 的独立命令行版（`7zr.exe`），或完整 7-Zip 里的 `7za.exe`，
复制到 `desktop/.runtime/toolsets/7zip/bin/7za.exe`。

构建脚本用环境变量 `ELECTRON_BUILDER_7ZIP_PATH` 指过去，不会再去下载；
开跑前会检查它在不在，不在就直接告诉你怎么放（而不是让它卡住）。

> GitHub Actions 那条路：工具集要**预先放在自托管机器上**，并用仓库变量指到**仓库外**的固定位置——
> 工作区的 `.runtime/` 每次 checkout 都会被清掉，放在那里等于没放：
>
> | 仓库变量 | 指什么 | 例 |
> |---|---|---|
> | `ONE_AGENT_7ZIP_PATH` | 7za 工具集里 `7za.exe` 的**完整文件路径** | `C:\tools\7zip\7za.exe` |
> | `ONE_AGENT_ELECTRON_DIST` | 已解好的 Electron 目录（里面有 `electron.exe`） | `C:\tools\electron-dist` |
> | `ONE_AGENT_PYTHON_HOME` | 机器上预装好的虚拟环境目录 | `C:\tools\one-agent-venv` |
>
> 工作流里的"检查构建工具集"这一步会在缺的时候直接报错并说明放法。
> 本机开发时这三样可以不放仓库外，默认落在 `desktop/.runtime/` 下（见 2.3、2.4、2.5）。

### 2.4 随包后台的 Python

`desktop/scripts/prepare-backend.cjs` 按 `desktop/packaging.config.json` 里写的版本下载
**嵌入版 CPython**（3.13.17；3.13.18 只发了源码包，没有 embed-amd64，所以不用它）：

- 下载缓存在 `desktop/.runtime/cache/python-3.13.17-embed-amd64.zip`，不会重复下；
- 依赖装进 `desktop/.runtime/backend/Lib/site-packages`，按 `requirements.lock.txt` 锁版本；
  锁文件没变就跳过重装（改了锁文件会自动重装，这一步要几分钟）；
- 后台源码、配置、锁文件放成同级结构：

```
desktop/.runtime/backend/
  python.exe            python313._pth      python313.zip
  Lib/site-packages/    src/apcore/        config/      requirements.lock.txt
```

- `python313._pth` 被重写为（顺序即 `packaging.config.json` 的 `backend.pth`）：

```
python313.zip
.
Lib\site-packages
src
import site
```

### 2.5 Electron 发行版（可选，但建议）

electron-builder 默认会自己去下载 150MB 的 Electron 包；网络慢时这一步会停住
（表现同样是"命令没反应"，最后报 `Timeout awaiting 'request'`）。

本机已解好的 Electron 放在 `desktop/.runtime/electron-dist/`（里面有 `electron.exe` 即可），
打包配置会自动用它（`electron-builder.config.cjs` 里的 `electronDist`）。
要指到别处，设环境变量 `ONE_AGENT_ELECTRON_DIST=<目录>`。没有本地副本也能跑，只是要等下载。

### 2.6 单步执行（调试用）

```powershell
cd desktop

npm run backend:prepare            # 只装配随包后台（会真起一次后台并探活）
npm run release:verify             # 只对已有产物做体检（不重新打包）
npm run release:metadata           # 只产出校验值与下载页

# 手工调打包器（注意 --config 必须显式给，理由见第 7 节）
$env:ELECTRON_BUILDER_7ZIP_PATH="<仓库绝对路径>\desktop\.runtime\toolsets\7zip\bin\7za.exe"
npx electron-builder --win nsis --publish never --config electron-builder.config.cjs
```

### 2.7 事实源：改配置改哪里

**唯一事实源是 `desktop/packaging.config.json`**（应用 ID、产品名、随包后台布局与 Python 版本、
NSIS 各项、发布地址）。`desktop/electron-builder.config.cjs` 只是它的翻译层，
`desktop/build/installer.nsh` 是卸载行为。回归测试 `tests/test_desktop_release.py` 会盯着
"改了一边忘了另一边"的情况，改完记得跑：

```powershell
cd <仓库根>
.venv\Scripts\python.exe -m pytest tests/test_desktop_release.py -q
```

---

## 3. 阶段 B：验收清单（装完必做，逐条打勾）

装包：`desktop\dist\OneAgent-<版本>-setup.exe`（静默安装加 `/S`）。

| # | 做什么 | 期望结果 |
|---|---|---|
| 1 | 静默安装 | 装到 `%LOCALAPPDATA%\Programs\One Agent\`；开始菜单有"One Agent 工作台"；桌面有快捷方式；控制面板有卸载项且显示版本号 |
| 2 | 启动应用 | 窗口自己出来，**不用**先手动起后台 |
| 3 | 看数据目录 | `%USERPROFILE%\.one-agent\runtime\workbench-runtime.json` 出现，里面有随机端口与运行标识；`data-version` 文件写着 `1` |
| 4 | 探活 | 用上一步的端口访问 `/v1/meta`，返回 `release_version` 与 `data_format_version` |
| 5 | 首启引导 | **第一次**打开时停在"模型接入信息"页（提示先填一次接入信息） |
| 6 | 填接入信息 | 填地址＋密钥＋模型名 → 测试连通 → 保存；密钥落在 `%USERPROFILE%\.one-agent\credentials`，**不在安装目录里** |
| 7 | 建项目、跑小任务 | 能建项目并跑通一个小任务 |
| 8 | 卸载（默认） | 控制面板卸载 → 默认**保留** `%USERPROFILE%\.one-agent`；卸载界面写明数据留在何处 |
| 9 | 卸载（删数据） | 明确选择删除时连点两次确认才删；不选则数据还在 |
| 10 | 查包 | 安装目录里没有 `.env`、没有 `credentials`；`resources\backend\python.exe` 在 |

第 5 条曾经不成立过：本地 Ollama 带了个内置占位密钥，首启只看"有没有密钥"，
于是新装的机器永远被当成"已经配好了"，用户就看不到接入信息页。
现在由后台算 `catalog.ready`（见 `src/apcore/catalog.py`），占位值不算配置好。

> 业务功能（第 7 条）由所有者在主干代码改完后验；**打包流程本身**（第 1–6、8–10 条）
> 与主干无关，任何时候都能自己跑一遍。

---

## 4. 阶段 C：上传到腾讯云 COS

### 4.1 凭证从哪来（两条路各取各的）

| 执行环境 | 凭证来源 | 怎么填 |
|---|---|---|
| 本机 | **本地文件** `desktop/release/cos-credentials.local.json`（已 `.gitignore`，**不会进版本库**；仓库里已经放好一份占位版，直接把里面的值改成真实值即可） | 打开 `desktop/release/cos-credentials.local.json`，把 `secret_id`／`secret_key`／`region`／`bucket` 四项的占位文字换成真实值 |
| GitHub Actions | 仓库 **Secrets**：`COS_SECRET_ID`、`COS_SECRET_KEY`；仓库 **Variables**：`COS_REGION`、`COS_BUCKET`、`COS_PREFIX`（可选 `COS_PUBLIC_BASE_URL`） | 在仓库 Settings 里加 |
| 临时手工 | 环境变量 `COS_SECRET_ID` / `COS_SECRET_KEY` / `COS_REGION` / `COS_BUCKET` / `COS_PREFIX` | 临时设 |

优先级：环境变量 > 本地文件。发布脚本**不会**把密钥写进任何文件、日志或报告。

本地凭证文件格式（字段名照抄，不要改）：

```json
{
  "secret_id": "腾讯云 SecretId",
  "secret_key": "腾讯云 SecretKey",
  "region": "ap-shanghai",
  "bucket": "one-agent-releases-1250000000",
  "prefix": "releases/",
  "public_base_url": "https://one-agent-releases-1250000000.cos.ap-shanghai.myqcloud.com/releases/"
}
```

- `bucket` 写**完整桶名，必须带 AppId 后缀**（如 `one-agent-releases-1250000000`）。
  COS SDK 是拿 `桶名 + ".cos." + 地域 + ".myqcloud.com"` 去拼地址的，
  **漏掉 AppId 会直接 404/签名不匹配**；
- `region` 写地域（如 `ap-shanghai`）；**大陆地域的桶绑自定义域名要先做 ICP 备案**，
  所有者未定之前按"非大陆地域"规划；
- `prefix` 是桶内的目录，默认 `releases/`；
- `public_base_url` 是**公开可下载**的地址前缀——发布脚本会用它回读校验；
  留空也行，脚本会按 `bucket` + `region` 拼一个。
  两种写法都支持（脚本自动判断，见 7.14）：**桶根地址**
  （`https://桶.cos.地域.myqcloud.com/`）与**已含前缀**
  （`https://桶.cos.地域.myqcloud.com/releases/`）；自定义域名同理。

> **桶要是公开读的**：回读校验走的是公开地址，桶不开公开读会直接取不到，
> 脚本会判"这次发布不算数"。这正是契约里"更新源对未登录用户可达"那一条。

> 建议给发布用的子账号单独授权（只允许对目标桶的 `PutObject`/`GetObject`），
> 不要用主账号密钥。

#### 两个地址别搞混（2026-12-12 真发布后补记）

| 地址 | 写在哪 | 干什么用 | 能不能是占位值 |
|---|---|---|---|
| **发布基址** `publish.url` | `desktop/packaging.config.json`（事实源） | **写进产物里**：客户端按 `release-metadata.json` 里的 `url` 去下载安装包 | **不能**：占位值一旦发布出去，公开元数据会指向不存在的地址，客户端下载不到 |
| **公开基址** `public_base_url` | 本地凭证文件 / 仓库 Variable `COS_PUBLIC_BASE_URL` | **发布脚本回读校验**用：上传后按它 GET 一次，验证"公开可下载" | 能留空（脚本按桶名＋地域自己拼） |

- 发布基址要临时换（例如 CI 用的桶不同），设环境变量 **`ONE_AGENT_PUBLISH_BASE_URL`** 覆盖；
  覆盖值里若带占位文字，产出脚本会**当场报错**（退出码 1），不会把占位地址写进产物。
- 两者**不必一致**：`public_base_url` 可以指向自定义域名（用户看到的地址），
  `publish.url` 指向 COS 原生域名（客户端下载用的地址）。但自定义域名的
  **TLS 证书必须有效**，否则回读校验会失败（见 7.15）。
- **两道闸门**（都已实测）：
  1. 产出脚本 `desktop/scripts/release-metadata.cjs` 的 `resolvePublishBase()`：
     发布基址是空或含占位文字（`REPLACE_`／`占位`／`your-…`）→ **当场报错退出**。
  2. 发布脚本 `desktop/scripts/publish-release.cjs` 的 `assertNoPlaceholder()`：
     要传的文本产物（`release-metadata.json`／`latest.yml`／`index.html`／`SHA256SUMS.txt`）
     里还含占位地址 → **上传前拦截，退出码 1，一个文件都不传**。

> 真实发布过的教训（2026-12-12）：第一轮真传时桶里的 `release-metadata.json`
> 还写着 `https://REPLACE_BUCKET.cos.REGION.myqcloud.com/...`——因为发布基址当时是占位值。
> 用户点下载会 404，而且**要等到用户真去下载才会发现**。所以现在占位值在**产出**和**上传**两处都被拦。

### 4.2 先演练，再真传

```powershell
cd desktop
npm run publish:release -- --dry-run     # 演练：列出要传的文件、大小、SHA-256，不上传（**默认就是演练**）
npm run publish:release -- --upload      # 真传：上传 + 回读校验公开可下载
```

> **默认永远是演练。** 上传是这条流程里唯一会写到外部的动作，所以"真传"必须显式发起：
> 加 `--upload`（或 `--dry-run=false`）。
> GitHub Actions 那条路传的是 `--dry-run=<true|false>`，脚本认这个写法。

- 没有凭证时，脚本**不会报错**，只会告诉你"没找到凭证，先演练"；
- 真传前会打印目标（`cos://桶/前缀`）与每个文件的大小与 SHA-256；
- 传完**自动回读**：用公开地址 GET 一次，比对大小；取不到就判这次发布**不算数**
  （公开可下载是硬门槛）；
- 结论写进 `desktop/dist/publish-report.json`（机器可读，不含密钥）。

### 4.3 上传哪些文件

安装包、`.blockmap`、`latest.yml`、`SHA256SUMS.txt`、`release-metadata.json`、`index.html`。
**不传**：解包目录、缓存、构建报告、任何含本机路径或密钥的东西。

### 4.4 发布前的门禁（两条路都要过）

| 检查 | 本机 | GitHub Actions |
|---|---|---|
| 文档清单 | `python scripts/check_development_docs.py` | 同左（"发布前门禁"那一步） |
| 桌面发行回归 | `python -m pytest tests/test_desktop_release.py -q` | 同左 |
| 安装目录密钥体检 | `npm run release:build` 里的第 5 步 | 同左 |
| 占位地址闸门 | 产出脚本与发布脚本自带（见 4.1） | 同左 |
| 完整门禁（密钥/隐私/静态扫描、全部回归） | `python scripts/gate.py`（推送前跑） | 不在发布流程里，发布前应已在推送前跑过 |

---

## 5. 阶段 D：下载页与发布说明

- 下载页模板 `desktop/release/index.html`，构建时按真值渲染成 `dist/index.html`；
  上传后它就是用户看到的下载页。
- 页面上必须写清：**版本号、文件大小、SHA-256**、**未签名**的提示
  （Windows 会提示"未知发布者"，可点"更多信息 → 仍要运行"）。
- 桶里的 `SHA256SUMS.txt` 与下载页上的校验值必须一致。
- 发布说明写：本次改了什么、兼容的数据格式版本、是否需要用户手动操作。

---

## 6. 两条路怎么对起来

| 步骤 | 本机 | GitHub Actions（`.github/workflows/release.yml`） |
|---|---|---|
| 触发 | 手工敲命令 | `gh workflow run release.yml -f dry_run=false`（默认演练） |
| 跑在哪 | 你的机器 | 仓库自登记的**自托管 Windows 机器**（仓库变量 `CI_RUNNER`）；托管运行器在这个账号上因账务不可用 |
| 7za / Electron 缓存 | 本地 `.runtime/` 下 | 机器上预先放好，仓库变量 `ONE_AGENT_7ZIP_PATH`／`ONE_AGENT_ELECTRON_DIST` 指向**仓库外**的路径（工作流会检查，缺就报错） |
| Python | 仓库 `.venv` | 机器上预装，仓库变量 `ONE_AGENT_PYTHON_HOME` 指向它 |
| 打包 | `npm run release:build` | **同一个脚本** |
| 上传 | `npm run publish:release -- --upload` | **同一个脚本**，凭证走仓库 Secrets |
| 结论 | `desktop/dist/*-report.json` | 作业摘要 + `release-report` 产物 |

**这条工作流也是手动触发**（`workflow_dispatch`）：上传是写到外部的动作，必须由人明确发起。

---

## 7. 已知坑（症状 → 原因 → 解法）

以下每一条都是本机真踩过的。

### 7.1 打包出来的东西跟配置对不上（产物目录不对、快捷方式名字不对、没带后端）

**原因**：electron-builder **只自动认** `electron-builder.{yml,yaml,json,json5,toml,js,cjs,ts}`。
本仓库的配置文件叫 `electron-builder.config.cjs`，不在名单里 → **被静默忽略**，
打包器用的是默认配置（日志里会看到 `no custom electronDist provided`、默认的 output 目录）。

**解法**：命令行**必须显式给** `--config electron-builder.config.cjs`。
`npm run dist` / `npm run dist:win` / `npm run release:build` 都已带上了。

### 7.2 打包命令卡住不动，最后报 `Timeout awaiting 'request'`

**原因**：打包器在下载 Electron（150MB），本机网络下会停住。

**解法**：把解好的 Electron 放到 `desktop/.runtime/electron-dist/`（见 2.5），或设
`ONE_AGENT_ELECTRON_DIST`。

> **另有一处同样的下载**：`npm ci` 装 `electron` 这个包时，它的 postinstall 会另外下一份
> Electron 二进制（约 150MB）。装过一次的机器会命中 `%LOCALAPPDATA%\electron\Cache`，
> 不会重复下；**第一次在新机器上跑 `npm ci` 要等这一段**。
> 打包本身用的是 `electronDist` 指向的那份，两者不是同一件事。

### 7.3 NSIS 报 `can't define a macro inside a macro!`

**原因**：自定义宏的结束符写成了 `!endmacro`。NSIS 的正确写法是 **`!macroend`**。

**解法**：`desktop/build/installer.nsh` 里的宏一律以 `!macroend` 收尾。

### 7.4 NSIS 里不能用 `${If}`

**原因**：LogicLib 的条件是靠"在宏体里再定义一个宏"实现的，放在自定义宏里同样撞 7.3 那条规矩。

**解法**：自定义宏里一律用原生 NSIS 语法（`StrCmp`、`IfSilent`、`Goto`、标签）。

### 7.5 NSIS 报 `warning 6000: unknown variable/constant ...` 并让构建失败

两个原因：

1. 提示语里的换行写成了 `$$`。`$$` 在 NSIS 里是"转义美元符"，后面跟非 `n` 字符会被当成未知变量。
   **正确写法是 `$\n`**。
2. `Var` 声明的变量在这次编译里一次也没被引用（安装包本体那次编译用不到卸载专用的变量）。
   NSIS 会警告 "Variable not referenced or never set"，而 **electron-builder 把警告当错误**。

**解法**：换行用 `$\n`；卸载专用的 `Var` 放在 `!ifdef BUILD_UNINSTALLER` 里声明。

### 7.6 NSIS 报 `Bad text encoding`

**原因**：NSIS 的 include 文件必须是 **UTF-8 带 BOM**（无 BOM 会按 ACP 解释，中文直接崩）。

**解法**：`desktop/build/installer.nsh` 存成 UTF-8 with BOM。

### 7.7 打包日志里一串 `no code signing certificate configured, signing is skipped`

**原因**：本阶段**不签名**（所有者定的口径）。

**解法**：不用管。开源以后走 SignPath Foundation 的免费通道，届时再谈签名。

### 7.8 控制台中文乱码

**原因**：PowerShell 默认按 GBK 解码子进程输出，而 Node 输出的是 UTF-8。

**解法**：`[Console]::OutputEncoding = [System.Text.Encoding]::UTF8`，或直接读机器可读的
`desktop/dist/build-release-report.json` 与 `desktop/dist/publish-report.json`（推荐给 Agent 用）。

### 7.9 `npm run release:build` 报"缺少 7za 工具集"

**解法**：见 2.3。**不要**加 `--allow-download-toolsets` 硬下（会卡住）。

### 7.10 上传报"凭证不全"或 403

- 凭证不全 → 按 4.1 填本地文件或环境变量；
- 报"还是占位值" → 凭证文件复制了模板但没填真实值；把占位文字改成真实值；
- 403 → 密钥没有该桶的写权限，或地域填错；先确认地域对不对。

### 7.11 上传报"桶名看起来不完整"

**原因**：桶名漏了 **AppId 后缀**。COS SDK 拿 `桶名 + ".cos." + 地域 + ".myqcloud.com"`
拼地址，桶名不带 AppId 就会 404 或签名不匹配。

**解法**：`bucket` 填**完整桶名**（如 `one-agent-releases-1250000000`）——
控制台里显示的桶名就是带后缀那个。发布脚本会在传之前检查这一条并直接报错。

### 7.12 自托管机器上"工具集明明在机器上，却说找不到"

**原因**：工具集放在了**工作区的 `.runtime/` 下**，而 `actions/checkout` 每次都会把工作区
清干净（`.runtime/` 在 `.gitignore` 里）——等于每次跑都重新"没装"。

**解法**：把工具集放在**仓库外**的固定位置，用仓库变量指过去：
`ONE_AGENT_7ZIP_PATH`（指到 `7za.exe` 文件）、`ONE_AGENT_ELECTRON_DIST`（指到目录）、
`ONE_AGENT_PYTHON_HOME`（指到虚拟环境）。本机开发不受影响，默认仍用 `desktop/.runtime/`。

### 7.13 打包出来的后台起不来

**原因**：`python313._pth` 没写对，或者依赖没装全。

**解法**：`npm run backend:prepare` 会重写 `_pth` 并**真起一次后台探活**（这一步失败会直接报错）。

### 7.14 回读时公开地址取不到（地址变成 `.../releases/releases/xxx`）

**症状**：传完了，但脚本报"公开地址取不到"，打印出来的地址里 `releases` 出现了两次。

**原因**：`public_base_url` 有两种合法写法——**桶根地址**（`https://桶.cos.地域.myqcloud.com/`）
和**已含前缀**（`https://桶.cos.地域.myqcloud.com/releases/`）。若按同一种方式拼，
已含前缀的写法就会多拼一次前缀。（2026-12-12 已修：脚本改成先看 base 里有没有前缀再决定拼不拼。）

**解法**：两种写法**都行**（脚本会自动判断），但同一份配置里保持一种写法更省心；
自定义域名同理（`https://dl.example.com/one-agent/` 后面照样会补 `releases/`）。
这条规则由 `tests/test_desktop_release.py::test_publish_public_url_is_built_correctly` 锁住，
改动脚本后请跑一遍该回归。

### 7.15 回读报 `fetch failed` / `certificate has expired`（上传其实成功了）

**症状**：6 个文件都显示"已上传"，但回读那一步全部失败，脚本判"这次发布不算数"（退出码 1）。
`curl -k` 能取到 200 且内容正确。

**原因**：**自定义域名的 TLS 证书过期**，不是上传的问题，也不是桶的问题。
（2026-12-12 实例：`file.meetus.top` 的证书有效期到 2026-11-02，已过期；
证书由 `TrustAsia DV TLS RSA CA 2024` 签发。）

**解法**：证书由所有者续签——**这不是脚本能绕过去的**，续签前每次真传都会判失败。
临时改用 COS 原生域名做回读（产物里的地址不受影响）：

```powershell
$env:COS_PUBLIC_BASE_URL="https://<桶名>.cos.<地域>.myqcloud.com"
npm run publish:release -- --upload
```

> 判断是"证书问题"还是"上传问题"的办法：上传那一步若显示"已上传"，说明**东西已经在桶里**；
> 只查公开地址能不能取到。另可用
> `curl -k -s -o NUL -w "%{http_code}" https://自定义域名/文件` 与不带 `-k` 的版本对比：
> 前者 200、后者失败，就是证书问题。

### 7.16 发布出去的元数据里写着占位地址（`REPLACE_BUCKET`）

**症状**：桶里的 `release-metadata.json` 里 `url` 是
`https://REPLACE_BUCKET.cos.REGION.myqcloud.com/releases/xxx`。用户点下载会 404，
而且**要等到用户真去下载才会发现**。

**原因**：发布基址还是占位值——多半是"桶还没定"时就打了包，
而发布脚本照传不误（它只管把文件传上去，不管地址对不对）。

**解法**：**两道闸门**（2026-12-12 已加并实测）：
产出脚本 `release-metadata.cjs` 的 `resolvePublishBase()` 遇到占位值**当场报错**；
发布脚本 `publish-release.cjs` 的 `assertNoPlaceholder()` 在**上传前**拦住含占位地址的产物。
改完 `publish.url` 后要**重新产出**再重传（`npm run release:metadata`，或整套 `npm run release:build`）。

---

## 8. 这条流程**不做**什么（边界）

- **不签名**、**不自动升级**（阶段三才有；本阶段只产出更新清单文件）。
- **不碰用户数据**：安装包不含 `.env`；卸载默认保留 `%USERPROFILE%\.one-agent`，
  删数据是单独一个选项且要二次确认。
- **不改业务代码**：主干代码还在改时，重建安装包即可，不要为了打包去动业务逻辑。
- **不替代验收**：构建成功不等于功能验收；功能验收按第 3 节的清单走。
- **不把密钥写进仓库**：本地凭证文件已被 `.gitignore` 忽略；GitHub Actions 走仓库 Secrets。

---

## 9. 相关文档

| 文档 | 讲什么 |
|---|---|
| [桌面发行与版本纪律契约](../contracts/desktop-release.md) | 版本号规则、版本握手、数据目录、打包形态、发布门槛、更新口径 |
| [契约索引](../contracts/README.md) | 全部契约的现行版本 |
| [顶层开发规约](../../DEVELOPMENT.md) | 开发流程、版本清单与变更记录 |
| [执行状态](../eval/one-agent-upgrade/STATUS.md) | 这一条线当前做到哪、还差什么 |
| `desktop/packaging.config.json` | 打包事实源（机器可读） |
| `desktop/scripts/build-release.cjs` | 阶段 A：打包流水线（一条命令） |
| `desktop/scripts/publish-release.cjs` | 阶段 C：上传与回读校验 |
| `scripts/scan_package_secrets.py` | 安装目录的密钥体检（复用门禁规则） |
| `.github/workflows/release.yml` | GitHub Actions 那条路（同一个脚本） |
