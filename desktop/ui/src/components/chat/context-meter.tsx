import * as React from 'react'

import { cn } from '@/lib/utils'

/**
 * 上下文占用（契约 v39 第三十九节）。
 *
 * 一条会话的上下文是**有限**的：装满了就得压缩，压不动就装不下。
 * 主人看不见这件事，就只能等它突然变慢或突然停下——
 * 所以在会话窗口顶上摆一条水位线：**现在装了多少、离压缩还有多远**。
 *
 * 口径（后台算好，界面不自己猜）：
 * - 分母是**真正用得上去的天花板**（预算档案里的 `effective`），
 *   不是模型标称的窗口——标称值只作参考。
 * - 分子是**上一次真正送进模型的那份载荷**的 token 估算；
 *   模型看不见的东西（被遮蔽的旧工具结果、被摘要换掉的历史）不算占窗口。
 * - 量不到就**不显示这一块**（不拿别的数凑一条水位线）。
 */
export interface ContextUsage {
  available?: boolean
  used_tokens?: number
  context_window?: number
  effective?: number
  soft?: number
  hard?: number
  percent?: number
  to_soft?: number
  to_hard?: number
  over_soft?: boolean
  over_hard?: boolean
  profile?: string
}

// token 数按"万"来说人话：一万以内给整数，再多给一位小数。
function tokenText(value: number): string {
  if (!Number.isFinite(value) || value <= 0) return '0'
  if (value < 10000) return String(Math.round(value))
  return `${(value / 10000).toFixed(1)} 万`
}

export function ContextMeter({ context }: { context?: ContextUsage | null }) {
  if (!context || !context.available) return null
  const used = Number(context.used_tokens || 0)
  const effective = Number(context.effective || 0)
  if (used <= 0 || effective <= 0) return null

  const percent = Math.max(0, Math.min(1, Number(context.percent || 0)))
  const shown = Math.round(percent * 100)
  const overSoft = Boolean(context.over_soft) || used > Number(context.soft || 0)
  const overHard = Boolean(context.over_hard) || used > Number(context.hard || 0)

  // 悬停给全貌：现在多少、离两条压缩线各还有多远。
  const toSoft = Number(context.to_soft || 0)
  const toHard = Number(context.to_hard || 0)
  const title = [
    `已用 ${tokenText(used)} / ${tokenText(effective)} token（${shown}%）`,
    `离软线（${tokenText(Number(context.soft || 0))}）${toSoft >= 0 ? `还有 ${tokenText(toSoft)}` : `已过 ${tokenText(-toSoft)}`}`,
    `离硬线（${tokenText(Number(context.hard || 0))}）${toHard >= 0 ? `还有 ${tokenText(toHard)}` : `已过 ${tokenText(-toHard)}`}`,
  ].join('\n')

  const label = overHard
    ? '上下文已满，正在压缩'
    : overSoft
      ? '上下文偏满，已开始压缩'
      : '上下文'

  return (
    <div
      data-testid="context-meter"
      data-over-soft={overSoft ? 'true' : 'false'}
      data-over-hard={overHard ? 'true' : 'false'}
      title={title}
      className="flex shrink-0 items-center justify-end gap-2 border-b border-border px-6 py-1.5 text-[12px] text-muted-foreground"
    >
      <span>{label}</span>
      <span className="h-1 w-20 overflow-hidden rounded-full bg-border">
        <span
          className={cn(
            'block h-full rounded-full transition-[width]',
            overHard ? 'bg-destructive' : overSoft ? 'bg-warning' : 'bg-accent-foreground/70',
          )}
          style={{ width: `${Math.max(2, shown)}%` }}
        />
      </span>
      <span data-testid="context-percent">{shown}%</span>
      <span className="hidden sm:inline">
        {tokenText(used)} / {tokenText(effective)}
      </span>
    </div>
  )
}
