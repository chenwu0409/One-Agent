import * as React from 'react'
import {
  BookOpen,
  ChevronDown,
  ChevronRight,
  FileText,
  FolderKanban,
  ListChecks,
  MessagesSquare,
  MoreHorizontal,
  Paperclip,
  Scale,
  Settings,
  User,
} from 'lucide-react'

import { cn } from '@/lib/utils'
import { useWorkbench } from '@/store/workbench'

// 菜单项：页面、文案、图标。图标是**收起时唯一看得见的东西**，
// 所以每个入口都得有图标（所有者 2026-12-14 原话："收起时应该显示菜单的小图标"）。
const MAIN_MENU: [string, string, React.ComponentType<{ className?: string }>][] = [
  ['projects', '项目', FolderKanban],
  ['chat', '对话', MessagesSquare],
  ['tasks', '我的任务', ListChecks],
  ['decisions', '待我决定', Scale],
]

// 一般不用的入口（项目文件、资料、知识）收在一个可展开的分组里，默认收起——
// 跟 OpenCode 把 File / Edit / View 那几块藏起来是同一个道理：不是不要，是不占地方。
const MORE_MENU: [string, string, React.ComponentType<{ className?: string }>][] = [
  ['files', '项目文件', FileText],
  ['materials', '资料', Paperclip],
  ['knowledge', '知识', BookOpen],
]

function NavButton({
  active,
  onClick,
  children,
}: {
  active: boolean
  onClick: () => void
  children: React.ReactNode
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        'flex w-full items-center gap-2.5 rounded-md px-3 py-2 text-left text-sm font-semibold transition-colors',
        active ? 'bg-primary text-primary-foreground' : 'text-secondary-foreground hover:bg-accent',
      )}
    >
      {children}
    </button>
  )
}

/**
 * 侧栏。
 *
 * **收起时留一条图标栏**（契约 v27 第 27.1 节）：收起只是为了给右边让地方，
 * 不是把入口藏没了。所以收起后每个入口留一个图标，鼠标停上去有名字，
 * 点一下照样切页面。
 */
export function Sidebar() {
  const page = useWorkbench((s) => s.page)
  const identity = useWorkbench((s) => s.identity)
  const moreOpen = useWorkbench((s) => s.moreOpen)
  const switchPage = useWorkbench((s) => s.switchPage)
  const toggleMore = useWorkbench((s) => s.toggleMore)
  const sideCollapsed = useWorkbench((s) => s.sideCollapsed)

  const go = (target: string) => {
    if (!identity) return switchPage('identity')
    if (['chat', 'files'].includes(target) && !useWorkbench.getState().project) {
      return switchPage('projects')
    }
    return switchPage(target as never)
  }

  if (sideCollapsed) {
    // 收起：只留图标，一列窄窄的。
    return (
      <nav
        data-testid="sidebar-rail"
        className="flex min-h-0 w-full flex-col items-center gap-1 overflow-auto border-r border-border bg-muted px-1.5 py-4"
      >
        {MAIN_MENU.map(([target, label, Icon]) => (
          <button
            key={target}
            type="button"
            title={label}
            aria-label={label}
            data-testid="rail-nav"
            data-active={page === target ? 'true' : 'false'}
            onClick={() => go(target)}
            className={cn(
              'flex size-9 items-center justify-center rounded-md transition-colors',
              page === target
                ? 'bg-primary text-primary-foreground'
                : 'text-secondary-foreground hover:bg-accent',
            )}
          >
            <Icon className="size-4" />
          </button>
        ))}
        <button
          type="button"
          title="更多"
          aria-label="更多"
          data-testid="more-toggle"
          onClick={toggleMore}
          className="mt-1 flex size-9 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-accent"
        >
          <MoreHorizontal className="size-4" />
        </button>
        <div className="mt-auto flex flex-col items-center gap-1 pt-4">
          <button
            type="button"
            title="设置"
            aria-label="设置"
            data-testid="rail-nav"
            data-active={page === 'settings' ? 'true' : 'false'}
            onClick={() => go('settings')}
            className={cn(
              'flex size-9 items-center justify-center rounded-md transition-colors',
              page === 'settings'
                ? 'bg-primary text-primary-foreground'
                : 'text-secondary-foreground hover:bg-accent',
            )}
          >
            <Settings className="size-4" />
          </button>
          <button
            type="button"
            title="身份"
            aria-label="身份"
            data-testid="rail-nav"
            data-active={page === 'identity' ? 'true' : 'false'}
            onClick={() => void switchPage('identity')}
            className={cn(
              'flex size-9 items-center justify-center rounded-md transition-colors',
              page === 'identity'
                ? 'bg-primary text-primary-foreground'
                : 'text-secondary-foreground hover:bg-accent',
            )}
          >
            <User className="size-4" />
          </button>
        </div>
      </nav>
    )
  }

  return (
    <nav className="flex min-h-0 flex-col gap-1 overflow-auto border-r border-border bg-muted px-2.5 py-4">
      {MAIN_MENU.map(([target, label, Icon]) => (
        <NavButton key={target} active={page === target} onClick={() => go(target)}>
          <Icon className="size-4 shrink-0" />
          {label}
        </NavButton>
      ))}

      <button
        type="button"
        onClick={toggleMore}
        data-testid="more-toggle"
        data-open={moreOpen ? 'true' : 'false'}
        className="mt-1 flex w-full items-center gap-2 rounded-md px-3 py-2 text-left text-sm font-semibold text-muted-foreground transition-colors hover:bg-accent"
      >
        {moreOpen ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />}
        更多
      </button>
      {moreOpen ? (
        <div data-testid="more-box" className="flex flex-col gap-1">
          {MORE_MENU.map(([target, label, Icon]) => (
            <NavButton key={target} active={page === target} onClick={() => go(target)}>
              <Icon className="size-4 shrink-0" />
              {label}
            </NavButton>
          ))}
        </div>
      ) : null}

      {/* 会话列表搬走了：不再放左下角，挪到项目页与顶栏（契约 v26 第 26.4 节）。 */}

      <div className="mt-auto flex flex-col gap-1 pt-4">
        <NavButton active={page === 'settings'} onClick={() => go('settings')}>
          <Settings className="size-4" />
          设置
        </NavButton>
        <NavButton active={page === 'identity'} onClick={() => void switchPage('identity')}>
          <User className="size-4" />
          身份
        </NavButton>
        <div className="flex items-start gap-2 px-3 pt-2 text-xs leading-relaxed text-muted-foreground">
          <FolderKanban className="mt-0.5 size-3.5 shrink-0" />
          <span>个人 / OPC 工作台 · 后台保管任务状态与授权事实</span>
        </div>
      </div>
    </nav>
  )
}
