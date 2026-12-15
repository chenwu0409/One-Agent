import * as React from 'react'
import { ChevronDown, ChevronRight, FileText, Folder, Paperclip, PenLine, Eye } from 'lucide-react'

import { useWorkbench } from '@/store/workbench'

/**
 * 这条会话碰过的文件（契约 v40 第四十节）。
 *
 * 为什么要有它：**交付物散在三个地方**——气泡里的附件、任务页的产物、
 * 右侧预览里临时打开过的文件。没有一个地方能一眼看完
 * "这次会话到底动了哪些文件"。这里把它们聚成**一棵树**。
 *
 * 口径（后台算好，界面不自己猜）：
 * - 清单里只有**项目内相对路径**（后台已经裁过）；
 * - 每个文件带**角色**（上传／读过／写过）；
 * - "读过"是过程明细，客户身份拿不到（后台就不给）。
 *
 * 点文件 → **走现有的右侧预览**（不新造一个预览器）。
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
  // 目录节点按路径缓存（同一个目录只建一次）。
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

function FileRow({ item, depth }: { item: ConversationFileItem; depth: number }) {
  const openPreviewPath = useWorkbench((s) => s.openPreviewPath)
  const roles = item.roles || []
  return (
    <button
      type="button"
      data-testid="conversation-file"
      data-path={item.relative_path}
      data-roles={roles.join(',')}
      title={item.absolute_path || item.relative_path}
      onClick={() => void openPreviewPath(item.relative_path)}
      style={{ paddingLeft: `${depth * 12 + 6}px` }}
      className="flex w-full items-center gap-2 rounded py-1 text-left text-[12px] text-foreground hover:bg-accent"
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

function DirRow({ node, depth }: { node: Extract<FileNode, { kind: 'dir' }>; depth: number }) {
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
              <FileRow key={child.item.relative_path} item={child.item} depth={depth + 1} />
            ) : (
              <DirRow key={`${child.path}-${index}`} node={child} depth={depth + 1} />
            ),
          )}
        </div>
      ) : null}
    </div>
  )
}

export function ConversationFiles() {
  const files = useWorkbench((s) => s.conversationFiles)
  const [open, setOpen] = React.useState(false)
  const items = React.useMemo(() => (files || []) as ConversationFileItem[], [files])
  const tree = React.useMemo(() => buildTree(items), [items])
  if (!items.length) return null
  return (
    <div data-testid="conversation-files" className="shrink-0 border-b border-border bg-muted/40">
      <button
        type="button"
        data-testid="conversation-files-toggle"
        onClick={() => setOpen((value) => !value)}
        className="flex w-full items-center gap-2 px-6 py-1.5 text-[12px] text-muted-foreground hover:text-foreground"
      >
        {open ? <ChevronDown className="size-3" /> : <ChevronRight className="size-3" />}
        <span>本次会话的文件</span>
        <span>{items.length}</span>
      </button>
      {open ? (
        <div data-testid="conversation-files-tree" className="max-h-[220px] overflow-auto px-6 pb-2">
          {tree.map((node, index) =>
            node.kind === 'file' ? (
              <FileRow key={node.item.relative_path} item={node.item} depth={0} />
            ) : (
              <DirRow key={`${node.path}-${index}`} node={node} depth={0} />
            ),
          )}
        </div>
      ) : null}
    </div>
  )
}
