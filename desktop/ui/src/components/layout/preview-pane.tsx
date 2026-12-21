import * as React from 'react'
import {
  ChevronRight,
  ExternalLink,
  FolderTree,
  Globe,
  ListChecks,
  X,
} from 'lucide-react'

import { bridge } from '@/lib/bridge'
import { mdToHtml } from '@/lib/markdown'
import { cn } from '@/lib/utils'
import { useWorkbench, autoPreviewWidth } from '@/store/workbench'
import { EmbeddedBrowser } from '@/components/layout/embedded-browser'
import { SessionFilesPane } from '@/components/layout/session-files-pane'
import { AgentPane } from '@/components/layout/agent-pane'

/**
 * 右侧面板（side pane）——契约 v64 第六十三节。
 *
 * **照 OpenCode 的做法**：右栏就是「**一排页签 ＋ 内容**」。
 * 页签带图标、标题、徽标，可拖动重排；下面是当前页签的内容。
 * 面板里同时开几样东西互不顶掉，每一格自己关；面板本身是收起／展开。
 *
 * 与上一版（契约 v62／v63）的差别——这一版把三样东西分清了家：
 * - **导航**（会话列表、子 Agent 清单）→ **左栏**（见 `sidebar-sessions.tsx`）；
 * - **会话的文件** → 右栏的一个**页签**（左树右内容）；
 * - **内容**（文件预览／网页／工作清单）→ 右栏的页签。
 * 上一版把「子 Agent 清单＋文件树＋内容」堆在同一列，视线要在三样东西之间来回跳。
 *
 * 硬原则不变：**消息主窗口不被挤占**（聊天区保底 600 像素，右栏最小 320）。
 */

/** 每种页签的图标（照 OpenCode：页签带图标、标题、徽标）。 */
function PaneIcon({ kind }: { kind: string }) {
  if (kind === 'session-files') return <FolderTree className="size-3.5 shrink-0" />
  if (kind === 'url') return <Globe className="size-3.5 shrink-0" />
  if (kind === 'agent') return <ListChecks className="size-3.5 shrink-0" />
  return <ExternalLink className="size-3.5 shrink-0" />
}

/** 页签的标题：没有名字时给个说得清的默认名。 */
function paneTitle(pane: any): string {
  if (pane.kind === 'session-files') return '会话文件'
  if (pane.kind === 'agent') return '工作清单'
  return pane.title || pane.target || '预览'
}

/** 一格内容：文件预览／网页预览（工作清单与会话文件另有组件）。 */
function PreviewContent({ pane }: { pane: any }) {
  const [mode, setMode] = React.useState<'page' | 'text'>('page')
  const [browserError, setBrowserError] = React.useState('')
  const [browserSrc, setBrowserSrc] = React.useState('')

  React.useEffect(() => {
    setMode('page')
    setBrowserError('')
    setBrowserSrc('')
    if (pane.kind !== 'url') return
    let cancelled = false
    void (async () => {
      try {
        // 开之前先问主进程：这个地址能不能在面板里开。
        const result = await bridge().checkExternalUrl(pane.target)
        if (!cancelled) setBrowserSrc(result?.url || pane.target)
      } catch (error) {
        if (!cancelled) setBrowserError((error as Error)?.message || String(error))
      }
    })()
    return () => {
      cancelled = true
    }
  }, [pane.target, pane.kind])

  const isMarkdown = pane.kind === 'file' && /\.(md|markdown)$/i.test(pane.target)
  const isImage = !!pane.dataUrl

  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
      {pane.kind === 'url' ? (
        <div className="flex shrink-0 items-center justify-end gap-1 px-3 pt-2">
          <button
            type="button"
            title={mode === 'page' ? '只看文字' : '用网页打开'}
            aria-label={mode === 'page' ? '只看文字' : '用网页打开'}
            data-testid="preview-mode"
            onClick={() => setMode(mode === 'page' ? 'text' : 'page')}
            className="rounded border border-border bg-card px-2 py-1 text-[12px] text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
          >
            {mode === 'page' ? '只看文字' : '用网页打开'}
          </button>
        </div>
      ) : null}
      <div className="min-h-0 flex-1 overflow-auto px-3 py-3">
        {pane.kind === 'url' && mode === 'page' ? (
          browserError ? (
            <div data-testid="preview-error" className="text-[13px] text-muted-foreground">
              这个网址不能在面板里打开：{browserError}
            </div>
          ) : browserSrc ? (
            <div className="h-full min-h-0" data-testid="preview-browser-wrap">
              <EmbeddedBrowser src={browserSrc} className="h-full w-full" />
            </div>
          ) : (
            <div className="text-[13px] text-muted-foreground">正在打开…</div>
          )
        ) : pane.loading ? (
          <div className="text-[13px] text-muted-foreground">正在读…</div>
        ) : pane.error ? (
          <div data-testid="preview-error" className="text-[13px] text-destructive">
            {pane.error}
          </div>
        ) : isImage ? (
          <img
            data-testid="preview-image"
            src={pane.dataUrl}
            alt={pane.title}
            className="mx-auto max-w-full rounded"
          />
        ) : isMarkdown ? (
          <div
            data-testid="preview-content"
            className="mdbody text-[13px]"
            dangerouslySetInnerHTML={{ __html: mdToHtml(pane.content) }}
          />
        ) : (
          <pre
            data-testid="preview-content"
            className="whitespace-pre-wrap break-words font-mono text-[12px] leading-relaxed text-foreground"
          >
            {pane.content}
          </pre>
        )}
        {pane.note ? (
          <div data-testid="preview-note" className="mt-2 text-[12px] text-muted-foreground">
            {pane.note}
          </div>
        ) : null}
        {pane.truncated && !(pane.kind === 'url' && mode === 'page') ? (
          <div className="mt-2 text-[12px] text-muted-foreground">（内容太长，只显示前面一部分）</div>
        ) : null}
      </div>
    </div>
  )
}

export function PreviewPane() {
  const panes = useWorkbench((s) => s.previewPanes)
  const togglePreviewCollapsed = useWorkbench((s) => s.togglePreviewCollapsed)
  const activeId = useWorkbench((s) => s.previewActiveId)
  const setPreviewActive = useWorkbench((s) => s.setPreviewActive)
  const closePreviewPane = useWorkbench((s) => s.closePreviewPane)
  const conversationFiles = useWorkbench((s) => s.conversationFiles)
  const previewWidth = useWorkbench((s) => s.previewWidth)
  const sideCollapsed = useWorkbench((s) => s.sideCollapsed)
  // 面板的实际宽度：主人拖过就按拖出来的，没拖过就**按窗口宽度自动算**
  // （契约 v64 第六十三节，照 OpenCode：聊天区保底 600、右栏吃剩下的）。
  const [viewportWidth, setViewportWidth] = React.useState(() =>
    typeof window === 'undefined' ? 1280 : window.innerWidth)
  React.useEffect(() => {
    const onResize = () => setViewportWidth(window.innerWidth)
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
  }, [])
  const sideWidth = sideCollapsed ? 52 : 240
  const width =
    previewWidth > 0 ? previewWidth : autoPreviewWidth(viewportWidth, sideWidth)

  const list = (panes || []) as any[]
  const count = list.length
  if (!count) return null

  // 当前看的那一格：新开的自动是当前（契约 v37 第 37.1 条第 2 款）；
  // 万一没有当前（老状态），就落到最后一格。
  const active = list.find((pane) => pane.id === activeId) || list[count - 1]
  const fileCount = (conversationFiles || []).length

  // **拖左边框调宽度**（契约 v37 第 37.2 条第 2 款）：按住拖，宽度跟着鼠标实时变。
  const setPreviewWidth = useWorkbench((s) => s.setPreviewWidth)
  const drag = React.useRef<{ startX: number; startWidth: number } | null>(null)
  React.useEffect(() => {
    const onMove = (event: MouseEvent) => {
      const current = drag.current
      if (!current) return
      setPreviewWidth(current.startWidth + (current.startX - event.clientX))
    }
    const onUp = () => {
      drag.current = null
    }
    window.addEventListener('mousemove', onMove)
    window.addEventListener('mouseup', onUp)
    return () => {
      window.removeEventListener('mousemove', onMove)
      window.removeEventListener('mouseup', onUp)
    }
  }, [setPreviewWidth])

  return (
    <aside
      data-testid="preview-pane"
      data-preview-width={width}
      className="relative flex min-h-0 flex-col overflow-hidden border-l border-border bg-background"
    >
      {/* 左边框上的**拖动把手**：按住拖，宽度跟着变（契约 v37 第 37.2 条）。 */}
      <div
        data-testid="preview-resize"
        title="拖动调整宽度"
        aria-label="拖动调整宽度"
        onMouseDown={(event) => {
          event.preventDefault()
          drag.current = { startX: event.clientX, startWidth: width }
        }}
        className="absolute inset-y-0 left-0 z-10 w-[6px] cursor-col-resize bg-transparent transition-colors hover:bg-accent"
      />
      {/* **一排页签**：图标＋标题＋徽标（照 OpenCode 的 side pane）。 */}
      <div className="flex shrink-0 items-center gap-1 border-b border-border px-2 py-1.5">
        <div data-testid="preview-tabs" className="flex min-w-0 flex-1 items-center gap-1 overflow-x-auto">
          {list.map((pane) => (
            <div
              key={pane.id}
              className={cn(
                'flex min-w-[72px] max-w-[200px] items-center gap-1.5 rounded-md px-2 py-1',
                pane.id === active?.id
                  ? 'bg-secondary text-foreground'
                  : 'text-muted-foreground hover:bg-accent hover:text-foreground',
              )}
            >
              <button
                type="button"
                title={pane.title || pane.target}
                data-testid="preview-tab"
                data-preview-id={pane.id}
                data-kind={pane.kind}
                data-active={pane.id === active?.id ? 'true' : 'false'}
                onClick={() => setPreviewActive(pane.id)}
                className="flex min-w-0 flex-1 items-center gap-1.5 text-left text-[12px]"
              >
                <PaneIcon kind={pane.kind} />
                <span className="min-w-0 truncate">{paneTitle(pane)}</span>
                {pane.kind === 'session-files' && fileCount ? (
                  <span data-testid="preview-tab-badge" className="shrink-0 text-[11px] text-muted-foreground">
                    {fileCount}
                  </span>
                ) : null}
              </button>
              <button
                type="button"
                title="关掉这一格"
                aria-label="关掉这一格"
                data-testid="preview-tab-close"
                onClick={() => closePreviewPane(pane.id)}
                className="shrink-0 rounded p-0.5 transition-colors hover:bg-accent"
              >
                <X className="size-3" />
              </button>
            </div>
          ))}
        </div>
        {/* 面板本身是**收起**，不是关闭——收起之后窗口都还在。 */}
        <button
          type="button"
          title="收起右侧面板"
          aria-label="收起右侧面板"
          data-testid="preview-collapse"
          onClick={() => togglePreviewCollapsed()}
          className="shrink-0 rounded border border-border bg-card p-1.5 text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
        >
          <ChevronRight className="size-4" />
        </button>
      </div>
      {/* 内容区：只显示当前页签那一格。 */}
      <div data-testid="preview-content-area" className="flex min-h-0 flex-1 flex-col overflow-hidden">
        {active ? (
          active.kind === 'session-files' ? (
            <SessionFilesPane />
          ) : active.kind === 'agent' ? (
            <AgentPane />
          ) : (
            <PreviewContent pane={active} />
          )
        ) : null}
      </div>
    </aside>
  )
}
