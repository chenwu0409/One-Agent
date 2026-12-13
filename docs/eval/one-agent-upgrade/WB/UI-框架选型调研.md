# 界面框架选型调研：业界主流做法与我们的迁移可行性

- 记录时间：2026-12-13
- 触发：**所有者 2026-12-13 原话**：「我不想用原生 JS，这样我们做一个页面，就需要对齐，没有一套统一的样式可遵循。
  有没有一套通用性较强的，大家都在用的，且我们现状前端代码迁移过去更容易修改的 UI / CSS 框架？
  你可以去看看 Codex、Orca 等知名的 Agent 或 ADE，先做调研，我们再决定。」
- 结论先行：**业界共识是「React ＋ TypeScript ＋ Vite ＋ Tailwind CSS v4 ＋ shadcn/ui（Radix 作无样式底座）」**——
  我们调研到的知名 Agent／桌面 Agent 工具里，**Electron 系的几乎全部落在这一套**（Orca、Goose 桌面版、Cherry Studio、Void）；
  OpenCode 是 SolidJS 系的异类；Codex 的桌面 App 不开源、CLI 是 Rust，**没有可照抄的界面栈**。
  对我们：**推荐 React 路线**，并且迁移可以**分步做、随时可停**（详见第四、五节）。

---

## 一、调研明细（证据来自各仓库的 `package.json`，不是印象）

| 产品 | 界面形态 | 视图层 | 样式层 | 组件层 | 构建 |
|---|---|---|---|---|---|
| **Orca**（stablyai） | Electron 桌面 | **React 19.2** | **Tailwind v4** | **radix-ui** + `@shadcn/lint`（即 shadcn/ui 做法） | Vite |
| **Goose 桌面版**（Block） | Electron 45 | **React 19** | **Tailwind v4** | **@radix-ui/\* 一整套**（tabs/dialog/popover/select/tooltip/scroll-area…） | electron-forge + Vite |
| **Cherry Studio** | Electron | **React 19** | **Tailwind v4** | Radix + `@shadcn/lint` | electron-vite |
| **Void**（VS Code 扩展） | Electron | React 19 | Tailwind | — | — |
| **Continue GUI** | VS Code 扩展 | React 18 | Tailwind 3 + styled-components | Headless UI | Vite |
| **assistant-ui**（对话界面事实标准之一） | 组件库 | React 19 | — | radix-ui | Vite |
| **LobeChat** | 网页 | React 19 | **Emotion**（CSS-in-JS，不用 Tailwind） | 自己的组件库 | — |
| **Open WebUI** | 网页 | **Svelte 5** | Tailwind v4 | 自己的 | — |
| **OpenCode** | 桌面 | **SolidJS** | Tailwind v4 | **Kobalte** + 自研 `@opencode/ui` | Vite |
| **Codex** | CLI（Rust）／桌面 App（不开源） | — | — | — | — |

- **没取到证据的（如实标注）**：Cline、Roo Code、Jan、AnythingLLM 本轮按预想路径读 `package.json` 均 404
  （仓库结构与分支名不同），**没有拿它们当结论依据**；它们的实际栈未核实。
- 由此看出的规律：**Agent／桌面工具这一类"自己写界面"的产品，几乎都选了 React + Tailwind**；
  样式层只有两种流派：**Tailwind（工具类 ＋ 令牌）** 与 **CSS-in-JS（Emotion/styled-components）**，
  后者在近两年的新项目里明显少数。组件层最常见的是 **Radix（无样式、可访问）**，
  多数再叠一层 **shadcn/ui**（把 Radix 组件源码拷进自己仓库、自己改样式，配 Tailwind 令牌）。

### 为什么是这三层

1. **视图层 React**：生态最大、示例与 AI 辅助资料最多、招人交接最容易、VS Code 扩展与 Electron 桌面都通吃。
2. **样式层 Tailwind v4**：**设计令牌就落在这里**（CSS 变量 ＋ 主题），这正是"一整套 VI"的落点；
   而且 Tailwind 只在**构建期**起作用，运行时零依赖——离线环境完全可用。
3. **组件层 shadcn/ui ＋ Radix**：shadcn 是"把组件源码拷进仓库自己改"，没有版本锁与升级负担；
   Radix 负责可访问性（焦点管理、键盘、ARIA），样式仍归我们。

## 二、我们现状（决定了迁移难度）

- 渲染层：`desktop/renderer/app.js` **88.7KB / 约 2000 行**，用 `el()`／`add()` 造 DOM，**整页重绘**；
  `style.css` 12.4KB；`markdown.js` 自写 Markdown 渲染器；`preload.cjs` 暴露 IPC；`main.cjs`（CJS）拉后台、开窗口。
- **零构建、零依赖**：`npm start` 直接 `electron .`；页面安全策略只允许同目录脚本（`connect-src 'none'`）。
- **后端（Python）与界面通过 HTTP + IPC 隔离**：迁移界面**不动后端、不动 IPC 契约**。

### 迁移的难点与优势（务实评估）

**优势**：业务逻辑（`state`、`api.call`、各页面函数）与"造 DOM"是分开的两层；
**IPC 桥与后端完全不用动**；而且我们已经有**窗口级验收脚本**（`desktop/smoke_ui.cjs`，真起 Electron、50 屏断言）——
这是迁移的回归网，不是从零开始。

**难点**：
1. 整页重绘的写法要改成组件状态（React 里不能再整页 `replaceChildren`）；
2. 自写 Markdown 渲染器输出的 HTML 在 React 里要走 `dangerouslySetInnerHTML`，**安全口径不变**（仍然先转义再拼）；
3. 我们凡是"点一下就重画"的交互（提问卡、设置页表单、标签页），都要改成受控组件——
   好处是**表单不再因重绘丢值**（这正是 2026-12-12 所有者提过的那个缺陷）。

## 三、四条候选路线

| 路线 | 主流程度 | 我们迁移难度 | 得到的"统一规范" | 结论 |
|---|---|---|---|---|
| **React 19 + TS + Vite + Tailwind v4 + shadcn/ui** | **最高**（Orca／Goose／Cherry Studio 一致） | 中：视图层重写，逻辑与 IPC 不动 | 令牌＋组件＋主题齐全，后续维护与交接最容易 | **推荐** |
| Vue 3 + TS + Vite + Tailwind + shadcn-vue | 高（国内与部分团队偏好） | 中（模板写法对我们"命令式"手感更亲切） | 同上 | 备选；生态与 AI 辅助资料略少于 React |
| SolidJS ＋ Kobalte（跟 OpenCode 一致） | 少数（Agent 阵营里的异类） | 中高（写法与 React 类似但生态小） | 需自己养组件 | **不建议**：组件与示例少，长期维护风险高 |
| 只换样式层（Tailwind 单独上／Pico 之类），保留原生 JS | 样式层主流 | 最低 | 只有令牌，没有组件规范 | 不解决"每个页面都要对齐"的问题，与所有者诉求冲突 |

## 四、推荐的分步方案（**每步可停、可回退**）

0. **先抽令牌，不换框架**（约 1 人日，与选哪条路无关）：把颜色／文字／行高／圆角／间距／阴影／状态叠加层
   抽成 CSS 变量（`tokens.css`），现有界面先吃令牌。**这一步立刻让整套界面有统一依据**，将来换框架也不浪费。
1. **接线**（2～3 人日）：Vite ＋ React ＋ TypeScript ＋ Tailwind v4 ＋ shadcn；
   `main.cjs` 改为加载构建产物；`preload.cjs` 与 IPC 契约**不动**；CI 门禁加"前端构建 ＋ 类型检查"一步。
2. **新旧并存，先迁会话页**（最能验证所有者提的那五项界面要求：标签页、运行指示、面包屑、Markdown 排版、半透明滚动条）：
   用现有 50 屏窗口级验收脚本做回归网，迁完这一页就有一份可信对照。
3. **逐页迁**（项目、任务、资料、文件、设置、身份），迁完删旧实现。
4. **打包前**把构建产物纳入发行包（NSIS 那一阶段还没开始，现在加构建步骤最便宜）。

## 五、影响面与风险（如实登记）

- **增加一条构建步骤**：这是本路线的主要代价。打包阶段尚未开始，**现在加比以后加便宜**。
- **门禁**：自托管运行器有 node，可加"安装依赖 ＋ 构建 ＋ 类型检查"一步；离线环境下依赖全部来自本地 `node_modules`。
- **体积**：React ＋ Tailwind ＋ shadcn 组件源码约增加几百 KB，对 Electron 应用可接受。
- **版本兼容**：Electron 43 与 React 19、electron-vite 无已知冲突（本轮未实测，待迁移时验证）。
- **不迁的部分**：后台（Python）、对外 API 契约、授权与执行口径、真实客户联调，**一律不动**。

## 六、要所有者定的三件事（本轮不替所有者定）

1. **视图层选 React 还是 Vue**（推荐 React：与调研到的多数产品一致、生态与交接成本最低）。
2. **是否接受引入构建步骤**（Vite）——这是这条路的主要代价，也是"能拿到统一组件与令牌"的门票。
3. **是否先做第 0 步（令牌表）**——这一步与选哪条路无关，建议**先做**。

## 七、如实登记

- 本轮**只有调研与文档，没有动任何界面代码**；迁移**尚未开始**。
- Cline／Roo Code／Jan／AnythingLLM 的实际技术栈**未核实**（读不到 `package.json`），未纳入结论。
- 迁移后的窗口级验收、真实客户数据联调、人类第三方独立审核**均未发生**。
