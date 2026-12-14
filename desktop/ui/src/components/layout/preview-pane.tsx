import * as React from 'react'
import { ExternalLink, X } from 'lucide-react'

import { bridge } from '@/lib/bridge'
import { mdToHtml } from '@/lib/markdown'
import { useWorkbench } from '@/store/workbench'

// 右侧预览面板：看已落盘的文档、看公开网页（契约 v29 第 29.3 节）。
//
// 只显示内容，不改内容——这里是"看"，不是"改"。
export function PreviewPane() {
  const pane = useWorkbench((s) => s.previewPane)
  const closePreview = useWorkbench((s) => s.closePreview)

  if (!pane) return null

  const isMarkdown = pane.kind === 'file' && /\.(md|markdown)$/i.test(pane.target)

  return (
    <aside
      data-testid="preview-pane"
      className="flex min-h-0 flex-col border-l border-border bg-background"
    >
      <div className="flex items-start gap-2 border-b border-border px-4 py-3">
        <div className="min-w-0 flex-1">
          <div data-testid="preview-title" className="truncate text-[13px] font-bold text-foreground">
            {pane.title}
          </div>
          <div className="truncate text-[12px] text-muted-foreground">{pane.target}</div>
        </div>
        {pane.kind === 'url' ? (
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
        ) : null}
        <button
          type="button"
          title="收起面板"
          aria-label="收起面板"
          data-testid="preview-close"
          onClick={() => closePreview()}
          className="rounded border border-border bg-card p-1.5 text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
        >
          <X className="size-4" />
        </button>
      </div>
      <div className="min-h-0 flex-1 overflow-auto px-4 py-3">
        {pane.loading ? (
          <div className="soft-pulse text-[13px] text-muted-foreground">正在取内容…</div>
        ) : pane.error ? (
          <div data-testid="preview-error" className="text-[13px] text-muted-foreground">
            看不了：{pane.error}
          </div>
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
        {pane.truncated ? (
          <div className="mt-2 text-[12px] text-muted-foreground">（内容太长，只显示前面一部分）</div>
        ) : null}
      </div>
    </aside>
  )
}
