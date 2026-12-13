import * as React from 'react'

import { bridge } from '@/lib/bridge'
import { useWorkbench } from '@/store/workbench'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'
import { Empty, ListRow, Notice, Panel, Section } from '@/components/common/blocks'
import { ConfirmDialog } from '@/components/common/confirm-dialog'

export function FilesPage() {
  const identity = useWorkbench((s) => s.identity)
  const project = useWorkbench((s) => s.project)
  const detail = useWorkbench((s) => s.detail)
  const canRun = (identity?.scopes || []).includes('run')

  if (!project?.folder_bound) {
    return (
      <>
        <Section title="项目文件" subtitle={project?.name || '请先选择项目'} />
        <Notice message="项目未绑定目录。文件读取、写入和命令均关闭。" />
      </>
    )
  }

  const openPath = async (path: string) => {
    bridge
    const result = await bridge().call('files', { projectId: project.project_id, path })
    useWorkbench.setState({ detail: result })
  }

  return (
    <>
      <Section title="项目文件" subtitle={project?.name || ''} />
      {detail?.relative_path ? (
        <Button
          variant="outline"
          onClick={() => {
            const parts = detail.relative_path.split('/')
            parts.pop()
            void openPath(parts.join('/'))
          }}
        >
          返回上级目录
        </Button>
      ) : null}
      {(detail?.items || []).map((item: any) => (
        <ListRow
          key={item.relative_path}
          title={item.name}
          note={item.kind}
          actionLabel="查看"
          onAction={() => {
            void (async () => {
              bridge
              if (item.kind === 'directory') {
                const result = await bridge().call('files', {
                  projectId: project.project_id,
                  path: item.relative_path,
                })
                useWorkbench.setState({ detail: result })
              } else {
                const preview = await bridge().call('preview', {
                  projectId: project.project_id,
                  path: item.relative_path,
                })
                useWorkbench.setState({ detail: preview, page: 'file-preview' })
              }
            })()
          }}
        />
      ))}
      {!detail?.items?.length ? <Empty message="这个目录里没有文件。" /> : null}
      {!canRun ? <Notice message="当前身份只有查看权限，不能修改文件。" /> : null}
    </>
  )
}

export function FilePreviewPage() {
  const identity = useWorkbench((s) => s.identity)
  const detail = useWorkbench((s) => s.detail)
  const canRun = (identity?.scopes || []).includes('run')

  return (
    <>
      <Section title="文件预览" subtitle={detail?.relative_path || ''} />
      <Panel title="只读内容">
        <pre className="max-h-[520px] overflow-auto rounded-md border border-border bg-muted px-4 py-3 font-mono text-[13px] leading-relaxed">
          {detail?.content || ''}
        </pre>
      </Panel>
      {canRun && detail?.relative_path ? (
        <Button
          onClick={() => useWorkbench.setState({ detail: { preview: detail }, page: 'file-edit' })}
        >
          提出修改
        </Button>
      ) : null}
    </>
  )
}

export function FileEditPage() {
  const detail = useWorkbench((s) => s.detail)
  const project = useWorkbench((s) => s.project)
  const proposeWrite = useWorkbench((s) => s.proposeWrite)
  const original = detail?.preview
  const [content, setContent] = React.useState(original?.content || '')

  if (!original) {
    return (
      <>
        <Section title="修改项目文件" />
        <Empty message="没有取到待改的文件。" />
      </>
    )
  }

  return (
    <>
      <Section title="修改项目文件" subtitle={original.relative_path || ''} />
      <Notice message="请先核对目标路径；下一步只生成差异提案，不会直接写文件。" />
      <Panel title="新内容">
        <Textarea
          value={content}
          onChange={(event) => setContent(event.target.value)}
          className="min-h-[300px] font-mono text-[13px]"
        />
        <Button
          onClick={() =>
            void proposeWrite(
              project?.project_id || '',
              original.relative_path,
              original.digest,
              content,
            )
          }
        >
          生成差异
        </Button>
      </Panel>
    </>
  )
}

export function WriteReviewPage() {
  const detail = useWorkbench((s) => s.detail)
  const applyProposal = useWorkbench((s) => s.applyProposal)
  const switchPage = useWorkbench((s) => s.switchPage)
  const [confirming, setConfirming] = React.useState(false)
  const proposal = detail?.proposal

  if (!proposal) {
    return (
      <>
        <Section title="写入核对" subtitle="只批准这一份文件、这一版内容。" />
        <Empty message="没有取到差异提案。" />
      </>
    )
  }

  return (
    <>
      <Section title="写入核对" subtitle="只批准这一份文件、这一版内容。" />
      <Panel title="目标文件" description={proposal.relative_path} />
      <Panel title="具体差异">
        <pre className="max-h-[520px] overflow-auto rounded-md border border-border bg-muted px-4 py-3 font-mono text-[13px] leading-relaxed">
          {proposal.diff || '内容未变化'}
        </pre>
      </Panel>
      <div className="flex flex-wrap gap-2">
        <Button onClick={() => setConfirming(true)}>确认本次写入</Button>
        <Button variant="outline" onClick={() => void switchPage('files')}>
          放弃
        </Button>
      </div>
      <ConfirmDialog
        open={confirming}
        title={`确认写入 ${proposal.relative_path}？`}
        description="后台会重新核对当前文件版本。"
        confirmLabel="确认写入"
        onCancel={() => setConfirming(false)}
        onConfirm={() => {
          setConfirming(false)
          void applyProposal(proposal.proposal_id)
        }}
      />
    </>
  )
}

export function WriteReceiptPage() {
  const detail = useWorkbench((s) => s.detail)
  const receipt = detail?.receipt

  return (
    <>
      <Section title="本次写入回执" subtitle="文件版本以后台实际核对结果为准。" />
      <Panel
        title="结果"
        description={
          receipt ? `${receipt.relative_path} · ${receipt.status} · ${receipt.digest}` : '无回执'
        }
      />
    </>
  )
}
