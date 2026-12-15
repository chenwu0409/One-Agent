import * as React from 'react'
import { Minimize2 } from 'lucide-react'

import { useWorkbench } from '@/store/workbench'
import { Button } from '@/components/ui/button'

/**
 * 手动压缩与「压过了」看得见（契约 v44 第四十四节）。
 *
 * 为什么要有它：会话的上下文是**有限**的，装满了会自动压缩——
 * 但主人看不见压过没有，也不知道压掉了什么。压完接着问，模型答得不对味，
 * 主人只会觉得「它变傻了」。
 *
 * 口径（后台算好，界面不自己猜）：
 * - **主人喊一声就压一次**，不等水位线；
 * - **压了是有损的，但原文仍在**（模型看不见原文，主人仍然看得见）；
 * - **压不动就如实说**（太短／没收益／压了会丢东西／它还在跑）——
 *   那句话是后台给的，界面直接摆，不自己翻译；
 * - 没压过就是没压过，界面不编一个状态出来。
 */
interface CompactStatus {
  compacted?: boolean
  at?: string
  level?: string
  before_tokens?: number
  after_tokens?: number
  gain?: number
  manual?: boolean
  note?: string
}

// token 数按"万"来说人话：一万以内给整数，再多给一位小数。
function tokenText(value: number): string {
  if (!Number.isFinite(value) || value <= 0) return '0'
  if (value < 10000) return String(Math.round(value))
  return `${(value / 10000).toFixed(1)} 万`
}

export function CompactBar() {
  const status = useWorkbench((s) => s.compactStatus) as CompactStatus | null
  const compacting = useWorkbench((s) => s.compacting)
  const loading = useWorkbench((s) => s.compactLoading)
  const note = useWorkbench((s) => s.compactNote)
  const compactConversation = useWorkbench((s) => s.compactConversation)

  const compacted = Boolean(status?.compacted)
  const gain = Number(status?.gain || 0)
  // 状态还没取回来 → **不说「还没压过」**（那是在替后台下结论）。
  const known = !loading && status !== null

  return (
    <div
      data-testid="compact-bar"
      data-compacted={compacted ? 'true' : 'false'}
      data-loading={loading ? 'true' : 'false'}
      className="flex shrink-0 items-center gap-2 border-b border-border px-6 py-1.5 text-[12px] text-muted-foreground"
    >
      {loading ? (
        <span data-testid="compact-loading">正在看这段压过没有…</span>
      ) : compacted ? (
        <span data-testid="compact-status">
          这段已经压过
          {gain > 0 ? ` · 省下约 ${tokenText(gain)}` : ''}
          {status?.manual ? '（手动）' : ''}
        </span>
      ) : known ? (
        <span data-testid="compact-fresh">这段还没压过</span>
      ) : (
        <span data-testid="compact-unknown">这段的压缩状态取不到</span>
      )}
      <Button
        type="button"
        variant="ghost"
        size="sm"
        data-testid="compact-button"
        disabled={compacting || loading}
        onClick={() => void compactConversation()}
        className="h-6 px-2 text-[12px] text-muted-foreground hover:text-foreground"
      >
        <Minimize2 className="size-3" />
        {compacting ? '正在压…' : compacted ? '再压一次' : '压缩这段'}
      </Button>
      {note ? (
        <span data-testid="compact-note" className="min-w-0 truncate text-muted-foreground">
          {note}
        </span>
      ) : null}
    </div>
  )
}
