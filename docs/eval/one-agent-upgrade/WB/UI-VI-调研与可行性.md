# 工作台界面（VI / UX）调研与可行性评估

- 记录时间：2026-12-13
- 触发：所有者提出两点具体意见（会话标签页的关闭按钮应当**悬停才出现**、标签页应当**更宽**、
  当前会话应当是**整块深灰底**而不是下方一条粗线），并要求：
  「能否看到 OpenCode UI / UE 设计是哪一套框架组件」「是否可以套用过来」「针对整套是否有 UX 框架，
  这样后续优化升级也有参考，这是一整套 VI」。
- 结论先行：**OpenCode 的界面不是通用 UI 框架拼出来的，而是它自己的一套（MIT 许可），
  技术底座是 SolidJS + Tailwind v4 + Kobalte + 自研设计令牌与主题。整套照搬不现实也不划算；
  值得搬的是它的**交互规格**与**令牌体系**，落到我们自己的界面上。**

---

## 一、OpenCode 的界面到底是什么

| 层 | OpenCode 的做法 | 位置 |
| --- | --- | --- |
| 框架 | **SolidJS**（不是 React） | `packages/app/package.json` |
| 样式 | **Tailwind CSS v4**（`@tailwindcss/vite` 4.3.3）+ `tw-animate-css` | 同上 |
| 组件底座 | **Kobalte**（无样式的可访问组件：菜单、弹层、选择器等） | `packages/ui/package.json` |
| 组件库 | **自研 `@opencode/ui`**（MIT），目录按动作／表单／数据展示／浮层／导航分族 | `packages/ui/src/**` |
| 设计令牌 | 自研 CSS 变量体系 `--v2-*`（背景、文本、边框、叠加层、图标…） | `packages/ui/src/styles/tokens/theme.css`、`colors.css` |
| 主题 | 令牌之外另有 **JSON 主题**（`src/theme/themes/*.json`），深浅等多套 | `packages/ui/src/theme/index.ts` |
| 动效 | `@kitlangton/solid-motion`（弹簧动效）+ 减弱动效变体 `data-motion="reduce"` | `packages/ui/src/motion` |
| 图标 | 自研图标注册表 + sprite，不是第三方图标包 | `packages/ui/src/icons/**` |
| 正文排版 | `marked` 解析，**在客户端渲染** | `packages/ui` 依赖 |
| 许可 | **MIT**（引用其令牌与规格时可注明出处；名称、Logo 等品牌资产不可搬） | `packages/ui/package.json` |

一句话：**OpenCode ＝ 一套自研的「令牌 + 组件 + 主题」体系**，形态上像 shadcn/ui 的目录结构，
但并不是 shadcn/ui，也没有一个可以直接装进我们项目的现成 npm 包可用（它是 SolidJS 组件，不能直接被原生 JS 页面使用）。

## 二、会话标签页（Tab）的实测规格（源码事实）

读的是 `packages/app/src/shell/titlebar/tab-nav.tsx`、`tab-strip.tsx`、`tab-nav.css`、`titlebar.css`：

1. **关闭按钮默认不可见**，只有标签页被**悬停**、**键盘聚焦**或**正在改名**时才出现；
   触屏设备（`hover: none`）常显。实现是一个自定义工具类 `hover-reveal`：
   `opacity-0 transition-opacity`，`@media (hover:none){opacity:1}`。
2. **关闭按钮自带渐变遮罩**（与标签页底色一致），所以 × 不会压在标题文字上；
   标题另外给右侧留了位置（`me-7` / `padding-inline-end`）。
3. **标签页宽度是定值**：横向标签 `w-56 max-w-56`（224px），最小 `min-w-7`（28px），
   高 `h-7`（28px），圆角 `6px`（四角都圆）。所以 × 与标题之间天然有一段距离，不会误点。
4. **当前会话不是下方一条线，而是整块底色**：
   `--tab-overlay: var(--v2-overlay-simple-overlay-pressed)` 叠在 `--tab-base: var(--v2-background-bg-deep)` 上，
   形成一块**深灰**；未选中的标签在悬停时叠 `--v2-overlay-simple-overlay-hover`（浅一档的深灰）。
   文字：未选中 `--v2-text-text-faint`，选中 `--v2-text-text-base`，字号 13px / medium。
5. 键盘可达：`:focus-visible` 时描 2px 焦点环（`--v2-border-border-focus`），偏移 -2px（画在框内）。

对照我们现在的实现（`desktop/renderer/style.css`、`.tab` / `.tabclose`）：
关闭按钮**一直可见**；标签页宽度随内容变化（`max-width:280px`）；当前会话是**白底 + 底部 2px 蓝色粗线**。
→ 所有者指出的三点与 OpenCode 的差距已核实，确实存在。

## 三、整套 VI 框架：三条路线与可行性

我们的现状：渲染层是**原生 JS**（`desktop/renderer/app.js` 约 88KB 单文件）＋ 手写 CSS（约 12KB），
**零构建、零依赖**（`npm start` 直接 `electron .`），页面安全策略只允许同目录脚本。

| 路线 | 做法 | 成本 | 风险 | 结论 |
| --- | --- | --- | --- | --- |
| **A. 只仿交互** | 按上面五条规格重做标签页（纯 CSS ＋ 少量 JS，不引依赖） | 0.5～1 人日 | 极低 | **建议先做这一条**（所有者已明确要的） |
| **B. VI 令牌体系（自研）** | 新增一份 `tokens.css`：颜色／文字／行高／圆角／间距／阴影／状态叠加层；现有样式逐步改用 `var(--ap-*)`；再加深浅两套主题 | 3～5 人日 | 低 | **建议做**，这是"一整套 VI"的落点：以后每次改界面都有统一依据 |
| **B'. 同上但改用 Tailwind v4** | 引入 `@tailwindcss/cli` 离线生成 CSS（运行时仍是零依赖），把样式改成工具类 | B ＋ 2～4 人日 | 中（要重写现有样式、加构建步骤、类名散落难维护） | 暂不建议；除非后续界面改动非常频繁 |
| **C. 直接搬 `@opencode/ui`** | 把界面层换成 SolidJS 组件 | 6～10 周（含全部页面与回归） | 很高 | **不推荐**：语言不通，等于把整个渲染层重写；只为几个标签页交互不值得 |
| **D. 第三方 Web Component 库**（Open Props / Shoelace / Spectrum 等） | 换成原生 JS 可用的组件库 | 2～4 人日 | 中 | 不作主框架：风格与 OpenCode 不一致，且与已有手写组件重复；个别组件（如选择器、弹层）可作候选，需先做风格对齐评估 |

## 四、建议的落地顺序

1. **这一轮**：按 OpenCode 规格重做会话标签页（A）——关闭按钮悬停才出现、标签固定宽 224px、
   当前会话整块深灰底（四角圆角）、未选中悬停浅灰、焦点环可见。
2. **紧接**：把上面这些取值抽成 `tokens.css`（B 的第一步），标签页先吃令牌，其余界面随后逐块收敛。
3. **再往后**：左栏、按钮、输入框、菜单、弹层按同一套令牌与规格统一；补深浅主题。
4. 全程保持：**不引运行时第三方 UI 依赖、渲染层零构建**这一条不变。

## 五、如实登记（未做／未定）

- 本文件只是**调研与评估**：上述路线 B、C、D **都还没有实施**，工作台当前仍是手写 CSS。
- OpenCode 的 MIT 许可允许我们参照其令牌取值与交互规格（须注明出处）；品牌名称与 Logo 不搬。
- "整套 VI"最终要包含哪些层（令牌／组件／主题／图标／无障碍／动效）尚未由所有者确认，本文先按 OpenCode 的分层给出建议。
- 标签页的改造（路线 A）**尚未动手**，等所有者确认后再改代码。
