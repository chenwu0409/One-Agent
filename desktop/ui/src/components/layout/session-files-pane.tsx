import * as React from 'react'
import { ChevronDown, ChevronRight, Eye, FileText, Folder, Paperclip, PenLine } from 'lucide-react'

import { bridge } from '@/lib/bridge'
import { mdToHtml } from '@/lib/markdown'
import { useWorkbench } from '@/store/workbench'

/**
 * 「本次会话的文件」——右侧面板里的**一个页签**（契约 v64 第六十三节）。
 *
 * 为什么不再把树挂在抽屉顶上：所有者 2026-12-20 说版面排布不够友好。
 * OpenCode 的做法是——右栏就是「一排页签 + 内容」，会话涉及的文件
 * 做成右栏里的一个页签（左边目录树、右边看内容），
 * 不与别的导航混在一列里。
 *
 * 口径（后台算好，界面不自己猜）：
 * - 清单里只有**项目内相对路径**（后台已经裁过）；
 * - 每个文件带**角色**（上传／读过／写过）；
 * - "读过"是过程明细，客户身份拿不到（后台就不给）。
 */
interface ConversationFileItem {
  relative_path: string
  name: string
  roles: string[]
  exists: boolean
  size_bytes: number
  absolute_path: string
}

/** 树上的一个节点：要么是文件，要么是目录。 */
type FileNode =
  | { kind: 'file'; item: ConversationFileItem }
  | { kind: 'dir'; name: string; path: string; children: FileNode[] }

function buildTree(items: ConversationFileItem[]): FileNode[] {
  const roots: FileNode[] = []
  const dirs = new Map<string, Extract<FileNode, { kind: 'dir' }>>()

  for (const item of items) {
    const parts = String(item.relative_path || '').split('/').filter(Boolean)
    if (!parts.length) continue
    const fileName = parts[parts.length - 1]
    const dirParts = parts.slice(0, -1)
    let siblings = roots
    let prefix = ''
    for (const part of dirParts) {
      prefix = prefix ? `${prefix}/${part}` : part
      let node = dirs.get(prefix)
      if (!node) {
        node = { kind: 'dir', name: part, path: prefix, children: [] }
        dirs.set(prefix, node)
        siblings.push(node)
      }
      siblings = node.children
    }
    siblings.push({ kind: 'file', item })
  }
  return roots
}

// 角色 → 图标（后台给的是角色词，界面照着摆，不自己翻译）。
const ROLE_ICONS: Record<string, React.ReactNode> = {
  上传: <Paperclip className="size-3" />,
  读过: <Eye className="size-3" />,
  写过: <PenLine className="size-3" />,
}

function FileRow({
  item,
  depth,
  selected,
  onSelect,
}: {
  item: ConversationFileItem
  depth: number
  selected: boolean
  onSelect: (item: ConversationFileItem) => void
}) {
  const roles = item.roles || []
  return (
    <button
      type="button"
      data-testid="conversation-file"
      data-path={item.relative_path}
      data-roles={roles.join(',')}
      title={item.absolute_path || item.relative_path}
      onClick={() => onSelect(item)}
      style={{ paddingLeft: `${depth * 12 + 6}px` }}
      className={
        'flex w-full items-center gap-2 rounded py-1 text-left text-[12px] ' +
        (selected
          ? 'bg-accent text-foreground'
          : 'text-foreground hover:bg-accent')
      }
    >
      <FileText className="size-3 shrink-0 text-muted-foreground" />
      <span className="min-w-0 flex-1 truncate">{item.name}</span>
      <span className="flex shrink-0 items-center gap-2 text-[11px] text-muted-foreground">
        {roles.map((role) => (
          <span key={role} className="flex items-center gap-0.5">
            {ROLE_ICONS[role]}
            {role}
          </span>
        ))}
        {item.exists ? null : <span className="text-warning">已删除</span>}
      </span>
    </button>
  )
}

function DirRow({
  node,
  depth,
  selected,
  onSelect,
}: {
  node: Extract<FileNode, { kind: 'dir' }>
  depth: number
  selected: string
  onSelect: (item: ConversationFileItem) => void
}) {
  const [open, setOpen] = React.useState(depth === 0)
  return (
    <div>
      <button
        type="button"
        data-testid="conversation-file-dir"
        data-path={node.path}
        onClick={() => setOpen((value) => !value)}
        style={{ paddingLeft: `${depth * 12 + 6}px` }}
        className="flex w-full items-center gap-1.5 rounded py-1 text-left text-[12px] font-semibold text-foreground hover:bg-accent"
      >
        {open ? <ChevronDown className="size-3" /> : <ChevronRight className="size-3" />}
        <Folder className="size-3 text-muted-foreground" />
        {node.name}
      </button>
      {open ? (
        <div>
          {node.children.map((child, index) =>
            child.kind === 'file' ? (
              <FileRow
                key={child.item.relative_path}
                item={child.item}
                depth={depth + 1}
                selected={selected === child.item.relative_path}
                onSelect={onSelect}
              />
            ) : (
              <DirRow
                key={`${child.path}-${index}`}
                node={child}
                depth={depth + 1}
                selected={selected}
                onSelect={onSelect}
              />
            ),
          )}
        </div>
      ) : null}
    </div>
  )
}

export function SessionFilesPane() {
  const files = useWorkbench((s) => s.conversationFiles)
  const project = useWorkbench((s) => s.project)
  const items = React.useMemo(() => (files || []) as ConversationFileItem[], [files])
  const tree = React.useMemo(() => buildTree(items), [items])
  const [selected, setSelected] = React.useState('')
  const [content, setContent] = React.useState('')
  const [dataUrl, setDataUrl] = React.useState('')
  const [note, setNote] = React.useState('')
  const [loading, setLoading] = React.useState(false)
  const [error, setError] = React.useState('')

  // 选了哪个文件 → 右边摆它的内容（读文件走后台，跟预览窗口同一条路）。
  const select = React.useCallback(
    async (item: ConversationFileItem) => {
      setSelected(item.relative_path)
      setLoading(true)
      setError('')
      setContent('')
      setDataUrl('')
      setNote('')
      try {
        const projectId = project?.project_id
        if (!projectId) throw new Error('没有项目，看不了文件')
        const result = await bridge().call('preview', {
          projectId,
          path: item.relative_path,
        })
        setContent(result.content || '')
        setDataUrl(result.data_url || '')
        setNote(result.note || '')
      } catch (err) {
        setError((err as Error)?.message || String(err))
      } finally {
        setLoading(false)
      }
    },
    [project?.project_id],
  )

  if (!items.length) {
    return (
      <div
        data-testid="session-files-pane"
        className="flex min-h-0 flex-1 items-center justify-center px-6 text-[13px] text-muted-foreground"
      >
        这条会话还没有碰过文件。
      </div>
    )
  }

  const isMarkdown = /\.(md|markdown)$/i.test(selected)

  return (
    <div data-testid="session-files-pane" className="flex min-h-0 flex-1">
      {/* 左：目录树（OpenCode 的 Files 页签就是「左树右内容」）。 */}
      <div className="flex w-[42%] min-w-[180px] shrink-0 flex-col border-r border-border">
        <div className="shrink-0 px-3 py-2 text-[12px] font-semibold text-foreground">
          <span data-testid="session-files-title">本次会话的文件</span>
          <span className="ml-1 text-muted-foreground">{items.length}</span>
        </div>
        <div data-testid="conversation-files-tree" className="min-h-0 flex-1 overflow-auto px-1 pb-2">
          {tree.map((node, index) =>
            node.kind === 'file' ? (
              <FileRow
                key={node.item.relative_path}
                item={node.item}
                depth={0}
                selected={selected === node.item.relative_path}
                onSelect={(item) => void select(item)}
              />
            ) : (
              <DirRow
                key={`${node.path}-${index}`}
                node={node}
                depth={0}
                selected={selected}
                onSelect={(item) => void select(item)}
              />
            ),
          )}
        </div>
      </div>
      {/* 右：选中文件的内容。 */}
      <div className="min-h-0 flex-1 overflow-auto px-3 py-3">
        {!selected ? (
          <div className="text-[13px] text-muted-foreground">左边点一个文件，这里看它的内容。</div>
        ) : loading ? (
          <div className="text-[13px] text-muted-foreground">正在读…</div>
        ) : error ? (
          <div data-testid="session-files-error" className="text-[13px] text-destructive">
            {error}
          </div>
        ) : dataUrl ? (
          <img src={dataUrl} alt={selected} className="mx-auto max-w-full rounded" />
        ) : isMarkdown ? (
          <div
            data-testid="session-files-content"
            className="mdbody text-[13px]"
            dangerouslySetInnerHTML={{ __html: mdToHtml(content) }}
          />
        ) : (
          <pre
            data-testid="session-files-content"
            className="whitespace-pre-wrap break-words font-mono text-[12px] leading-relaxed text-foreground"
          >
            {content}
          </pre>
        )}
        {note ? <div className="mt-2 text-[12px] text-muted-foreground">{note}</div> : null}
      </div>
    </div>
  )
}
