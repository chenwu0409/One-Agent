import * as React from 'react'
import { ChevronRight, ExternalLink, X } from 'lucide-react'

import { bridge } from '@/lib/bridge'
import { mdToHtml } from '@/lib/markdown'
import { cn } from '@/lib/utils'
import { useWorkbench } from '@/store/workbench'
import { EmbeddedBrowser } from '@/components/layout/embedded-browser'

// 右侧预览面板（契约 v29 第 29.3 节；多格并存与收缩见契约 v33 第 33.4 条）。
//
// 三条口径：
// 1. **可以同时开多个窗口**：点几个文件、几个网址，就开几格，互不顶掉。
// 2. **每一格自己关**：某一格右上角的 × 只关那一格。
// 3. **面板本身是收起／展开**，不是关闭（收起之后窗口都还在，再点一下就回来）。

// 一格窗口：标题栏（名字 + 单独关闭）+ 内容。
function PreviewWindow({ pane }: { pane: any }) {
  const closePreviewPane = useWorkbench((s) => s.closePreviewPane)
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
    <section
      data-testid="preview-window"
      data-preview-id={pane.id}
      className="flex h-full min-h-0 flex-col rounded-lg border border-border bg-background"
    >
      <div className="flex items-start gap-2 border-b border-border px-3 py-2">
        <div className="min-w-0 flex-1">
          <div data-testid="preview-title" className="truncate text-[13px] font-bold text-foreground">
            {pane.title}
          </div>
          <div className="truncate text-[12px] text-muted-foreground">{pane.target}</div>
        </div>
        {pane.kind === 'url' ? (
          <div className="flex shrink-0 items-center gap-1">
            <button
              type="button"
              title={mode === 'page' ? '只看文字' : '用网页打开'}
              aria-label={mode === 'page' ? '只看文字' : '用网页打开'}
              data-testid="preview-mode"
              onClick={() => setMode(mode === 'page' ? 'text' : 'page')}
              className="rounded border border-border bg-card px-2 py-1.5 text-[12px] text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
            >
              {mode === 'page' ? '只看文字' : '用网页打开'}
            </button>
            <button
              type="button"
              title="用浏览器打开"
              aria-label="用浏览器打开"
              data-testid="preview-open-external"
              onClick={() => {
                void bridge().openExternal(pane.target)
              }}
              className="rounded border border-border bg-card p-1.5 text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
            >
              <ExternalLink className="size-4" />
            </button>
          </div>
        ) : null}
        {/* 每一格自己的关闭按钮：只关这一格，别的窗口照旧开着。 */}
        <button
          type="button"
          title="关闭这一格"
          aria-label="关闭这一格"
          data-testid="preview-close-window"
          onClick={() => closePreviewPane(pane.id)}
          className="rounded border border-border bg-card p-1.5 text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
        >
          <X className="size-4" />
        </button>
      </div>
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
            <div className="soft-pulse text-[13px] text-muted-foreground">正在打开网页…</div>
          )
        ) : pane.loading ? (
          <div className="soft-pulse text-[13px] text-muted-foreground">正在取内容…</div>
        ) : pane.error ? (
          <div data-testid="preview-error" className="text-[13px] text-muted-foreground">
            看不了：{pane.error}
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
    </section>
  )
}

export function PreviewPane() {
  const panes = useWorkbench((s) => s.previewPanes)
  const togglePreviewCollapsed = useWorkbench((s) => s.togglePreviewCollapsed)
  const activeId = useWorkbench((s) => s.previewActiveId)
  const setPreviewActive = useWorkbench((s) => s.setPreviewActive)
  const closePreviewPane = useWorkbench((s) => s.closePreviewPane)
  const width = useWorkbench((s) => s.previewWidth)
  const setPreviewWidth = useWorkbench((s) => s.setPreviewWidth)
  if (!panes?.length) return null

  // 当前看的那一格：新开的自动是当前（契约 v37 第 37.1 条第 2 款）；
  // 万一没有当前（老状态），就落到最后一格。
  const active = panes.find((pane: any) => pane.id === activeId) || panes[panes.length - 1]

  // **拖左边框调宽度**（契约 v37 第 37.2 条第 2 款）：按住拖，宽度跟着鼠标实时变。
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
      className="relative flex min-h-0 flex-col gap-3 overflow-hidden border-l border-border bg-background p-3"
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
      {/* 面板顶上：**收起**面板（不是关闭）——图标随状态变，收起后窗口都还在。 */}
      <div className="flex items-center justify-between">
        <div className="text-[13px] font-bold text-foreground">预览（{panes.length}）</div>
        <button
          type="button"
          title="收起右侧面板"
          aria-label="收起右侧面板"
          data-testid="preview-collapse"
          onClick={() => togglePreviewCollapsed()}
          className="rounded border border-border bg-card p-1.5 text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
        >
          <ChevronRight className="size-4" />
        </button>
      </div>
      {/* **一排页签**，一个窗口一个页签；下面只显示当前页签那一格
          （契约 v37 第 37.1 条：不再上下摞着）。 */}
      <div
        data-testid="preview-tabs"
        className="flex shrink-0 items-center gap-1 overflow-x-auto border-b border-border pb-1"
      >
        {panes.map((pane: any) => (
          <div
            key={pane.id}
            className={cn(
              'flex max-w-[240px] items-center gap-1 rounded-t-md border px-2 py-1',
              pane.id === active?.id
                ? 'border-border bg-muted text-foreground'
                : 'border-transparent text-muted-foreground hover:bg-accent/60',
            )}
          >
            <button
              type="button"
              title={pane.title || pane.target}
              data-testid="preview-tab"
              data-preview-id={pane.id}
              data-active={pane.id === active?.id ? 'true' : 'false'}
              onClick={() => setPreviewActive(pane.id)}
              className="min-w-0 truncate text-[12px]"
            >
              {pane.title || pane.target}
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
      <div className="min-h-0 flex-1 overflow-hidden">
        <PreviewWindow pane={active} />
      </div>
    </aside>
  )
}
