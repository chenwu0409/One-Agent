import * as React from 'react'

import { FileDiff } from 'lucide-react'

/**
 * 改文件前的差异预览（契约 v41 第四十一节）。
 *
 * 为什么要有它：写文件本来就要人点头，但只摆一句「写入文件：报告.md」，
 * 主人点头时**看不见到底要改什么**。这里把改哪个文件、改成什么样摆出来。
 *
 * 口径（后台算好，界面只照着摆）：
 * - 只有写文件那一类动作才有（跑命令动了什么文件**不猜**）；
 * - 路径是**项目内相对路径**（后台已经裁过）；
 * - 差异是逐行的：新增行与删除行分开着色。
 */
export interface FileChange {
  path: string
  kind?: string
  diff?: string
  added?: number
  removed?: number
  truncated?: boolean
  note?: string
}

/** 一行差异该上什么色。 */
function lineTone(line: string): string {
  if (line.startsWith('+') && !line.startsWith('+++')) return 'text-success'
  if (line.startsWith('-') && !line.startsWith('---')) return 'text-destructive'
  if (line.startsWith('@@') || line.startsWith('---') || line.startsWith('+++')) {
    return 'text-muted-foreground'
  }
  return 'text-foreground'
}

export function ApprovalDiff({ change }: { change: FileChange | null | undefined }) {
  if (!change || !change.path) return null

  const lines = (change.diff || '').split('\n')
  const hasBody = lines.some((line) => line.length > 0)

  return (
    <div
      data-testid="approval-diff"
      className="mb-3 overflow-hidden rounded-lg border border-border bg-muted/40"
    >
      <div className="flex flex-wrap items-center gap-2 border-b border-border px-3 py-1.5">
        <FileDiff className="h-3.5 w-3.5 text-muted-foreground" />
        <span data-testid="approval-diff-path" className="font-mono text-[12px] text-foreground">
          {change.path}
        </span>
        {change.kind ? (
          <span data-testid="approval-diff-kind" className="text-[12px] text-muted-foreground">
            {change.kind}
          </span>
        ) : null}
        <span data-testid="approval-diff-count" className="ml-auto text-[12px] text-muted-foreground">
          {`新增 ${change.added || 0} 行 · 删除 ${change.removed || 0} 行`}
        </span>
      </div>
      {change.note ? (
        <div data-testid="approval-diff-note" className="px-3 py-2 text-[12px] text-muted-foreground">
          {change.note}
        </div>
      ) : null}
      {hasBody ? (
        <pre
          data-testid="approval-diff-body"
          className="max-h-[240px] overflow-auto px-3 py-2 font-mono text-[12px] leading-relaxed"
        >
          {lines.map((line, index) => (
            <div key={`${index}-${line.slice(0, 12)}`} className={lineTone(line)}>
              {line || ' '}
            </div>
          ))}
        </pre>
      ) : null}
    </div>
  )
}
