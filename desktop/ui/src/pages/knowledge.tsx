import * as React from 'react'

import { bridge } from '@/lib/bridge'
import { useWorkbench } from '@/store/workbench'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Empty, FormRow, ListRow, Notice, Panel, Section } from '@/components/common/blocks'
import { ConfirmDialog } from '@/components/common/confirm-dialog'

// 候选状态的业务说法：内部状态词不直接摆给客户看。
function candidateStateText(item: any) {
  if (item.revoked) return '已撤回'
  if (item.published) return '已发布'
  if (item.state === 'evaluated') return '已验证，未发布'
  if (item.state === 'published') return '已发布'
  if (item.state === 'withdrawn') return '已撤回'
  return '待验证'
}

export function KnowledgePage() {
  const detail = useWorkbench((s) => s.detail)
  const candidates = detail?.candidates || []
  const experiences = detail?.experiences || []

  const open = async (candidateId: string) => {
    bridge
    const result = await bridge().call('knowledgeCandidate', { candidateId })
    useWorkbench.setState({ detail: result, page: 'knowledge-detail' })
  }

  return (
    <>
      <Section
        title="知识与经验"
        subtitle="候选、验证、发布和撤回是不同状态；未发布候选不自动成为能力。"
      />
      <Panel title="经验候选">
        {candidates.map((item: any) => (
          <ListRow
            key={item.candidate_id}
            title={item.title}
            note={`${candidateStateText(item)} · 验证 ${item.validation_count} 次`}
            actionLabel="详情"
            onAction={() => void open(item.candidate_id)}
          />
        ))}
        {!candidates.length ? <Empty message="没有可见候选。" /> : null}
      </Panel>
      <Panel title="已发布经验">
        {experiences.map((item: any) => (
          <ListRow
            key={item.candidate_id}
            title={item.title}
            note={`${item.scope} · ${item.available ? '可用' : '不可用'}`}
            actionLabel="详情"
            onAction={() => void open(item.candidate_id)}
          />
        ))}
        {!experiences.length ? <Empty message="没有可用经验。" /> : null}
      </Panel>
    </>
  )
}

export function KnowledgeDetailPage() {
  const identity = useWorkbench((s) => s.identity)
  const detail = useWorkbench((s) => s.detail)
  const publishKnowledge = useWorkbench((s) => s.publishKnowledge)
  const revokeKnowledge = useWorkbench((s) => s.revokeKnowledge)
  const [basis, setBasis] = React.useState('')
  const [reason, setReason] = React.useState('')
  const [confirming, setConfirming] = React.useState(false)
  const item = detail

  if (!item) {
    return (
      <>
        <Section title="经验详情" />
        <Empty message="没有取到经验详情。" />
      </>
    )
  }

  const action = item.published ? 'revokeKnowledge' : 'publishKnowledge'
  const label = action === 'revokeKnowledge' ? '撤回经验' : '批准发布'

  return (
    <>
      <Section title={item.title || '经验详情'} subtitle={item.scope || ''} />
      <Panel title="内容" description={item.statement} />
      <Panel title="当前状态" description={candidateStateText(item)} />
      <Panel
        title="状态与证据"
        description={`版本 ${item.version} · 验证 ${item.validation_count} 次 · 反例 ${item.rejected_attempts} 次 · 采用 ${item.adoption_count} 次`}
      />
      {item.approval ? (
        <Panel
          title="人批准留档"
          description={`批准人 ${item.approval.approver} · 批准时间 ${item.approval.approved_at} · 依据 ${item.approval.basis}`}
        />
      ) : null}
      {!(identity?.scopes || []).includes('approve') ? null : item.revoked ? (
        <Notice message="这条经验已撤回，不能再发布或撤回。撤回记录已留存。" />
      ) : (
        <>
          <FormRow label="批准依据">
            <Input value={basis} onChange={(event) => setBasis(event.target.value)} />
          </FormRow>
          <FormRow label="发布/撤回原因">
            <Input value={reason} onChange={(event) => setReason(event.target.value)} />
          </FormRow>
          <Button
            variant={action === 'revokeKnowledge' ? 'destructive' : 'default'}
            onClick={() => {
              if (!basis.trim() || !reason.trim()) {
                useWorkbench.setState({ error: '批准依据和原因必须填写。' })
                return
              }
              setConfirming(true)
            }}
          >
            {label}
          </Button>
        </>
      )}
      <ConfirmDialog
        open={confirming}
        title={`确认${label}“${item.title}”？`}
        description="此操作会留下人批准记录。"
        confirmLabel={label}
        destructive={action === 'revokeKnowledge'}
        onCancel={() => setConfirming(false)}
        onConfirm={() => {
          setConfirming(false)
          if (action === 'revokeKnowledge') void revokeKnowledge(item.candidate_id, basis, reason)
          else void publishKnowledge(item.candidate_id, basis, reason)
        }}
      />
    </>
  )
}
