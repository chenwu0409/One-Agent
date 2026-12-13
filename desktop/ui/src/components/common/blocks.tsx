import * as React from 'react'

import { cn } from '@/lib/utils'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'

/** 页面标题区：标题 + 一句副题 + 右侧动作。 */
export function Section({
  title,
  subtitle,
  actions,
}: {
  title: string
  subtitle?: string
  actions?: React.ReactNode
}) {
  return (
    <div className="mb-6 flex items-start justify-between gap-5">
      <div>
        <h1 data-testid="page-title" className="text-2xl font-bold tracking-tight text-foreground">{title}</h1>
        {subtitle ? <p className="mt-1.5 text-sm text-muted-foreground">{subtitle}</p> : null}
      </div>
      {actions ? <div className="flex shrink-0 items-center gap-2">{actions}</div> : null}
    </div>
  )
}

/** 一块内容卡片：标题 + 说明 + 内容。 */
export function Panel({
  title,
  description,
  children,
  className,
  contentClassName,
}: {
  title: string
  description?: string
  children?: React.ReactNode
  className?: string
  contentClassName?: string
}) {
  return (
    <Card data-testid="panel" className={cn('mb-4', className)}>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        {description ? <CardDescription>{description}</CardDescription> : null}
      </CardHeader>
      <CardContent className={cn('space-y-3', contentClassName)}>{children}</CardContent>
    </Card>
  )
}

/** 提示条：普通提示与错误提示两种。 */
export function Notice({ message, bad = false }: { message: string; bad?: boolean }) {
  if (!message) return null
  return (
    <div
      data-testid="notice"
      data-variant={bad ? 'error' : 'info'}
      role={bad ? 'alert' : 'status'}
      className={cn(
        'mb-4 rounded-lg border px-4 py-3 text-sm',
        bad
          ? 'border-destructive/30 bg-destructive/10 text-destructive'
          : 'border-border bg-muted text-muted-foreground',
      )}
    >
      {message}
    </div>
  )
}

/** 空态：没有内容时给一句说明，不留空白。 */
export function Empty({ message }: { message: string }) {
  return (
    <div className="rounded-lg border border-dashed border-border bg-muted/60 px-4 py-8 text-center text-sm text-muted-foreground">
      {message}
    </div>
  )
}

/** 表单一行：标题 + 控件（受控组件，填过的东西不会因为重绘丢掉）。 */
export function FormRow({
  label,
  children,
  className,
}: {
  label: string
  children: React.ReactNode
  className?: string
}) {
  return (
    <label data-testid="form-row" className={cn('block my-4', className)}>
      <span data-testid="form-label" className="mb-1.5 block text-sm font-bold text-foreground">{label}</span>
      {children}
    </label>
  )
}

/** 列表里的一行：左边标题与说明，右边一个动作键。 */
export function ListRow({
  title,
  note,
  actionLabel = '查看',
  onAction,
  extra,
  badge,
}: {
  title: string
  note?: string
  actionLabel?: string
  onAction: () => void
  extra?: React.ReactNode
  badge?: React.ReactNode
}) {
  return (
    <div data-testid="list-row" className="mb-2.5 flex items-center justify-between gap-4 rounded-lg border border-border bg-card px-4 py-3.5">
      <div className="min-w-0">
        <strong className="block truncate text-[15px] font-semibold text-foreground">{title}</strong>
        {note ? <div className="mt-0.5 text-[13px] leading-relaxed text-muted-foreground">{note}</div> : null}
        {badge ? <div className="mt-1.5">{badge}</div> : null}
      </div>
      <div className="flex shrink-0 items-center gap-2">
        {extra}
        <Button variant="outline" size="sm" onClick={onAction}>
          {actionLabel}
        </Button>
      </div>
    </div>
  )
}

/** 次要说明文字。 */
export function SmallText({ children, className }: { children: React.ReactNode; className?: string }) {
  return <div className={cn('text-[13px] leading-relaxed text-muted-foreground', className)}>{children}</div>
}
