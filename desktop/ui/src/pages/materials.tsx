import * as React from 'react'

import { bridge } from '@/lib/bridge'
import { useWorkbench } from '@/store/workbench'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Empty, FormRow, ListRow, Notice, Panel, Section, SmallText } from '@/components/common/blocks'

export function MaterialsPage() {
  const identity = useWorkbench((s) => s.identity)
  const detail = useWorkbench((s) => s.detail)
  const nextCursor = useWorkbench((s) => s.nextCursor)
  const switchPage = useWorkbench((s) => s.switchPage)
  const more = useWorkbench((s) => s.more)
  const openMaterialDetail = useWorkbench((s) => s.openMaterialDetail)
  const items: any[] = Array.isArray(detail) ? detail : []
  const canRun = (identity?.scopes || []).includes('run')

  return (
    <>
      <Section
        title="资料"
        subtitle="上传与撤回均由后端记录。"
        actions={
          canRun ? (
            <Button onClick={() => void switchPage('upload')}>上传资料</Button>
          ) : undefined
        }
      />
      {!items.length ? <Empty message="没有可见资料。" /> : null}
      {items.map((item: any) => (
        <ListRow
          key={item.upload_id}
          title={item.filename}
          note={`${item.size_bytes} 字节 · ${item.created_at}`}
          actionLabel="详情"
          onAction={() => void openMaterialDetail(item.upload_id)}
        />
      ))}
      {nextCursor ? (
        <Button variant="outline" onClick={() => void more('uploads', nextCursor)}>
          加载更多资料
        </Button>
      ) : null}
    </>
  )
}

export function UploadPage() {
  const uploadFile = useWorkbench((s) => s.uploadFile)
  const chooseUploadFile = useWorkbench((s) => s.chooseUploadFile)
  const createUpload = useWorkbench((s) => s.createUpload)
  const project = useWorkbench((s) => s.project)
  const projects = useWorkbench((s) => s.projects)
  const [person, setPerson] = React.useState('')
  const [basis, setBasis] = React.useState('')
  const [scope, setScope] = React.useState('')
  // 资料挂项目（契约 v24 第 24.3 节）：默认挂当前项目；可以改成个人草稿（不挂）。
  const [projectId, setProjectId] = React.useState(project?.project_id || '')

  return (
    <>
      <Section title="上传资料" subtitle="提交文件时同时记录谁同意、依据和范围。" />
      <Panel title="文件与同意凭据">
        <Button variant="outline" onClick={() => void chooseUploadFile()}>
          选择本机文件
        </Button>
        <div className="text-[13px] text-muted-foreground">
          {uploadFile?.filename || '尚未选择文件'}
        </div>
        <FormRow label="归到哪个项目">
          <select
            value={projectId}
            onChange={(event) => setProjectId(event.target.value)}
            className="h-9 w-full rounded-md border border-border bg-background px-3 text-sm"
          >
            <option value="">不挂项目（个人草稿）</option>
            {projects.map((item) => (
              <option key={item.project_id} value={item.project_id}>
                {item.name}
              </option>
            ))}
          </select>
          <SmallText>
            挂到项目上，这份材料就归在那件事名下；不挂就是个人草稿（只有你看得见）。
          </SmallText>
        </FormRow>
        <FormRow label="同意人">
          <Input
            value={person}
            placeholder="姓名或明确主体"
            onChange={(event) => setPerson(event.target.value)}
          />
        </FormRow>
        <FormRow label="同意依据">
          <Input
            value={basis}
            placeholder="例如书面同意"
            onChange={(event) => setBasis(event.target.value)}
          />
        </FormRow>
        <FormRow label="使用范围">
          <Input
            value={scope}
            placeholder="说明允许怎样使用"
            onChange={(event) => setScope(event.target.value)}
          />
        </FormRow>
        <Button
          onClick={() => {
            if (!uploadFile) {
              useWorkbench.setState({ error: '请先选择文件' })
              return
            }
            void createUpload(uploadFile, {
              consented_by: person.trim(),
              basis: basis.trim(),
              scope: scope.trim(),
            }, projectId)
          }}
        >
          上传并记录同意
        </Button>
      </Panel>
    </>
  )
}

export function MaterialDetailPage() {
  const detail = useWorkbench((s) => s.detail)
  const identity = useWorkbench((s) => s.identity)
  const downloadOriginal = useWorkbench((s) => s.downloadOriginal)
  const switchPage = useWorkbench((s) => s.switchPage)
  const item = detail
  const canRun = (identity?.scopes || []).includes('run')

  if (!item) {
    return (
      <>
        <Section title="资料详情" subtitle="原文调取会留痕；撤回后附件删除、回执保留。" />
        <Empty message="没有取到资料详情。" />
      </>
    )
  }

  return (
    <>
      <Section title={item.filename || '资料详情'} subtitle="原文调取会留痕；撤回后附件删除、回执保留。" />
      <Panel
        title="资料归属"
        description={`上传者：${item.owner} · 归属任务：${item.task_id || '无'} · 留存至：${item.retention_until}`}
      />
      <Panel
        title="同意凭据"
        description={`同意人：${item.consent?.consented_by || ''} · 依据：${item.consent?.basis || ''} · 范围：${item.consent?.scope || ''}`}
      />
      {!item.deletions?.length ? (
        <Button
          variant="outline"
          onClick={() => void downloadOriginal(item.upload_id, item.filename)}
        >
          调取原文到本机
        </Button>
      ) : null}
      {item.savedAs ? (
        <Notice message={`原文已保存为 ${item.savedAs}；后台会记录这次调取。`} />
      ) : null}
      <Button
        variant="outline"
        onClick={() => {
          void (async () => {
            bridge
            const deletions = await bridge().call('deletions', { uploadId: item.upload_id })
            useWorkbench.setState({ detail: { ...item, deletions } })
          })()
        }}
      >
        查看撤回回执
      </Button>
      {canRun ? (
        <Button
          variant="outline"
          className="text-destructive"
          onClick={() => useWorkbench.setState({ detail: item, page: 'revoke-confirm' })}
        >
          撤回并删除附件
        </Button>
      ) : null}
      {(item.deletions || []).map((receipt: any, index: number) => (
        <Panel
          key={index}
          title="撤回回执"
          description={`${receipt.at} · ${receipt.actor} · 附件删除 ${receipt.attachments_deleted} · ${receipt.reason}`}
        />
      ))}
    </>
  )
}

export function RevokeConfirmPage() {
  const detail = useWorkbench((s) => s.detail)
  const revokeUpload = useWorkbench((s) => s.revokeUpload)
  const switchPage = useWorkbench((s) => s.switchPage)
  const [reason, setReason] = React.useState('')
  const item = detail

  return (
    <>
      <Section title="撤回确认" subtitle={item?.filename || ''} />
      <Notice message="撤回会删除原文和附件，同意凭据与每次删除回执保留。已经在途的外部动作需另行对账。" />
      <FormRow label="撤回原因">
        <Input
          value={reason}
          placeholder="写入本次回执"
          onChange={(event) => setReason(event.target.value)}
        />
      </FormRow>
      <div className="flex flex-wrap gap-2">
        <Button variant="destructive" onClick={() => void revokeUpload(item.upload_id, reason)}>
          确认撤回
        </Button>
        <Button
          variant="outline"
          onClick={() => useWorkbench.setState({ detail: item, page: 'material-detail' })}
        >
          返回资料
        </Button>
      </div>
    </>
  )
}
