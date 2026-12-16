import * as React from 'react'

import { bridge } from '@/lib/bridge'
import { useWorkbench } from '@/store/workbench'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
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
  const identity = useWorkbench((s) => s.identity)
  const tasks = useWorkbench((s) => s.knowledgeTasks)
  const loadKnowledgeTasks = useWorkbench((s) => s.loadKnowledgeTasks)
  const proposeKnowledge = useWorkbench((s) => s.proposeKnowledge)
  const candidates = detail?.candidates || []
  const experiences = detail?.experiences || []
  const [sourceTask, setSourceTask] = React.useState('')
  const [title, setTitle] = React.useState('')
  const [statement, setStatement] = React.useState('')

  React.useEffect(() => {
    void loadKnowledgeTasks()
  }, [loadKnowledgeTasks])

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
      {(identity?.scopes || []).includes('approve') ? (
        <Panel
          title="提报一条经验"
          description="提报是人工动作：做法要你自己写；来源由产品按这个任务最近一次已做完的运行认定。"
        >
          <FormRow label="来源任务">
            <Select value={sourceTask} onChange={(event) => setSourceTask(event.target.value)}>
              <option value="">选一个已经做完的任务</option>
              {tasks.map((task: any) => (
                <option key={task.task_id} value={task.task_id}>
                  {task.title}
                </option>
              ))}
            </Select>
          </FormRow>
          <FormRow label="经验标题">
            <Input
              value={title}
              onChange={(event) => setTitle(event.target.value)}
              placeholder="例如：先对账再汇总"
            />
          </FormRow>
          <FormRow label="具体做法">
            <Input
              value={statement}
              onChange={(event) => setStatement(event.target.value)}
              placeholder="出报告前先逐笔对账，再汇总。"
            />
          </FormRow>
          <Button
            onClick={() => {
              if (!sourceTask || !title.trim() || !statement.trim()) {
                useWorkbench.setState({ error: '来源任务、标题和做法都要填。' })
                return
              }
              void proposeKnowledge({ taskId: sourceTask, title, statement })
            }}
          >
            提报
          </Button>
        </Panel>
      ) : null}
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
  const tasks = useWorkbench((s) => s.knowledgeTasks)
  const trials = useWorkbench((s) => s.knowledgeTrials)
  const loadKnowledgeTasks = useWorkbench((s) => s.loadKnowledgeTasks)
  const loadKnowledgeTrials = useWorkbench((s) => s.loadKnowledgeTrials)
  const trialKnowledge = useWorkbench((s) => s.trialKnowledge)
  const [basis, setBasis] = React.useState('')
  const [reason, setReason] = React.useState('')
  const [trialTask, setTrialTask] = React.useState('')
  const [trialReason, setTrialReason] = React.useState('')
  const [sourceTaskId, setSourceTaskId] = React.useState('')
  const [confirming, setConfirming] = React.useState(false)
  const item = detail

  React.useEffect(() => {
    void loadKnowledgeTasks()
  }, [loadKnowledgeTasks])

  React.useEffect(() => {
    if (item?.candidate_id) void loadKnowledgeTrials(item.candidate_id)
  }, [item?.candidate_id, loadKnowledgeTrials])

  React.useEffect(() => {
    // 候选自己的任务不能拿来试它（拿提出它的那批材料自己复问没有意义）。
    if (!item?.candidate_id) return
    void bridge()
      .call('knowledgeCandidateInternal', { candidateId: item.candidate_id })
      .then((result: any) => setSourceTaskId(result?.task_id || ''))
      .catch(() => setSourceTaskId(''))
  }, [item?.candidate_id])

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
  // 试用只对**未发布**的候选有意义：已发布的经验本来就能被新任务用上。
  // 试用登记是人的动作——没有「人批准」权限的主体看不到这个入口。
  const canTrial =
    !item.published && !item.revoked && (identity?.scopes || []).includes('approve')

  return (
    <>
      <Section title={item.title || '经验详情'} subtitle={item.scope || ''} />
      <Panel title="内容" description={item.statement} />
      <Panel title="当前状态" description={candidateStateText(item)} />
      <Panel
        title="状态与证据"
        description={`版本 ${item.version} · 验证 ${item.validation_count} 次 · 反例 ${item.rejected_attempts} 次 · 采用 ${item.adoption_count} 次`}
      />
      {canTrial ? (
        <Panel
          title="安排试用"
          description="把这条候选交给另一个任务试试；交给哪个任务由你指派。试用项不带任何权限，用不用还是那个任务自己定。"
        >
          <FormRow label="目标任务">
            <Select value={trialTask} onChange={(event) => setTrialTask(event.target.value)}>
              <option value="">选一个任务去试这条</option>
              {tasks
                .filter((task: any) => task.task_id !== sourceTaskId)
                .map((task: any) => (
                  <option key={task.task_id} value={task.task_id}>
                    {task.title}
                  </option>
                ))}
            </Select>
          </FormRow>
          <FormRow label="为什么试这条">
            <Input
              value={trialReason}
              onChange={(event) => setTrialReason(event.target.value)}
              placeholder="下一个对账任务照这条做，看看行不行"
            />
          </FormRow>
          <Button
            onClick={() => {
              if (!trialTask || !trialReason.trim()) {
                useWorkbench.setState({ error: '目标任务和试用理由都要填。' })
                return
              }
              void trialKnowledge({
                candidateId: item.candidate_id,
                taskId: trialTask,
                reason: trialReason,
              })
            }}
          >
            安排试用
          </Button>
        </Panel>
      ) : null}
      <Panel title="试用记录" description={trials.length ? undefined : '还没有安排过试用。'}>
        {trials.map((row: any) => (
          <div
            key={row.trial_id}
            className="rounded-lg border border-border bg-card px-4 py-3 text-sm"
          >
            <div className="font-semibold text-foreground">{row.reason}</div>
            <div className="mt-0.5 text-[13px] text-muted-foreground">
              {row.scope} · {row.at}
            </div>
          </div>
        ))}
      </Panel>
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
