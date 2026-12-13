import * as React from 'react'

import { bridge } from '@/lib/bridge'
import { useWorkbench } from '@/store/workbench'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { Empty, FormRow, ListRow, Notice, Panel, Section } from '@/components/common/blocks'

export function DecisionsPage() {
  const project = useWorkbench((s) => s.project)
  const detail = useWorkbench((s) => s.detail)
  const nextCursor = useWorkbench((s) => s.nextCursor)
  const more = useWorkbench((s) => s.more)
  const items: any[] = Array.isArray(detail) ? detail : []

  return (
    <>
      <Section title="待我决定" subtitle={project ? `当前项目：${project.name}` : '全部可见任务'} />
      {!items.length ? <Empty message="当前范围没有等待决定的运行。" /> : null}
      {items.map((item: any) => (
        <ListRow
          key={item.task_id + (item.run_id || '')}
          title={item.title}
          note={item.question}
          actionLabel="查看依据"
          onAction={() => useWorkbench.setState({ detail: item, page: 'decision-detail' })}
        />
      ))}
      {nextCursor ? (
        <Button variant="outline" onClick={() => void more('decisions', nextCursor, project?.project_id)}>
          加载更多待决定
        </Button>
      ) : null}
    </>
  )
}

export function DecisionDetailPage() {
  const identity = useWorkbench((s) => s.identity)
  const detail = useWorkbench((s) => s.detail)
  const approveWrite = useWorkbench((s) => s.approveWrite)
  const recordDecision = useWorkbench((s) => s.recordDecision)
  const loadTaskDetail = useWorkbench((s) => s.loadTaskDetail)
  const [question, setQuestion] = React.useState(detail?.question || '')
  const [conclusion, setConclusion] = React.useState('')
  const [basis, setBasis] = React.useState('')
  const canApprove = (identity?.scopes || []).includes('approve')
  const canRun = (identity?.scopes || []).includes('run')
  const item = detail

  if (item?.kind === 'write_approval' && item?.approvable) {
    return (
      <>
        <Section title="决定详情" subtitle={item?.title || ''} />
        <Panel title="待回答的问题" description={item?.question || ''} />
        <Panel title="要改文件了，先看一眼" description={item?.detail || '这次要写入的文件见上。'}>
          <Button
            onClick={() => {
              void (async () => {
                await approveWrite(item.task_id)
                const loaded = await loadTaskDetail(item.task_id)
                useWorkbench.setState({ detail: loaded, page: 'task-detail' })
              })()
            }}
          >
            批准这次写入
          </Button>
        </Panel>
        <Notice message="批准只对这一条任务的这一版有效，不是长期放行；批完任务会自己接着往下跑。" />
      </>
    )
  }

  return (
    <>
      <Section title="决定详情" subtitle={item?.title || ''} />
      <Panel title="待回答的问题" description={item?.question || ''} />
      <Panel
        title="处理边界"
        description="此运行正在等待业务决定。若原任务要求有误，可修订任务；原运行不会自动恢复，仍需有权处理的人核对后续计划。"
      />
      {canApprove ? (
        <Panel title="给出结论">
          <SmallBlock>
            结论会留档（谁、何时、结论、依据）。结论落档不等于事情跑起来：客户还要再提出一次重做，并等有权的人放行。
          </SmallBlock>
          <FormRow label="待回答的问题">
            <Textarea value={question} onChange={(event) => setQuestion(event.target.value)} />
          </FormRow>
          <FormRow label="结论">
            <Input
              value={conclusion}
              placeholder="你给出的答案"
              onChange={(event) => setConclusion(event.target.value)}
            />
          </FormRow>
          <FormRow label="依据">
            <Input
              value={basis}
              placeholder="为什么是这个结论"
              onChange={(event) => setBasis(event.target.value)}
            />
          </FormRow>
          <Button
            onClick={() => {
              if (!conclusion.trim() || !basis.trim()) {
                useWorkbench.setState({ error: '结论与依据都必须填写。' })
                return
              }
              void recordDecision({
                taskId: item.task_id,
                runId: item.run_id,
                question,
                conclusion,
                basis,
              })
            }}
          >
            记录结论
          </Button>
        </Panel>
      ) : null}
      {canRun ? (
        <Button
          variant="outline"
          onClick={() => {
            void (async () => {
              bridge
              const progress = await bridge().call('progress', { taskId: item.task_id })
              useWorkbench.setState({ detail: { taskId: item.task_id, progress }, page: 'task-revise' })
            })()
          }}
        >
          核对并修订任务要求
        </Button>
      ) : null}
      {canRun ? (
        <Button variant="outline" className="text-destructive" onClick={() => useWorkbench.setState({ detail: item, page: 'decision-confirm' })}>
          停止此运行后续派发
        </Button>
      ) : null}
      <Notice message="给出结论只留档，不会恢复旧运行；结论落档后还需要客户提出重做、并由有权的人放行。" />
    </>
  )
}

function SmallBlock({ children }: { children: React.ReactNode }) {
  return <div className="text-sm leading-relaxed text-muted-foreground">{children}</div>
}

export function DecisionConfirmPage() {
  const detail = useWorkbench((s) => s.detail)
  const stopRun = useWorkbench((s) => s.stopRun)
  const project = useWorkbench((s) => s.project)
  const item = detail

  return (
    <>
      <Section title="停止运行确认" subtitle={item?.title || ''} />
      <Panel
        title="影响范围"
        description={`只请求停止运行 ${item?.run_id || ''} 的后续派发。已经在途的动作需核对实际结果。`}
      />
      <Panel title="原问题" description={item?.question || ''} />
      <div className="flex flex-wrap gap-2">
        <Button
          variant="destructive"
          onClick={() => {
            void (async () => {
              await stopRun(item.run_id)
              bridge
              const result = await bridge().call(
                'decisions',
                project ? { project_id: project.project_id } : {},
              )
              useWorkbench.setState({ detail: result.items, page: 'decisions' })
            })()
          }}
        >
          确认请求停止
        </Button>
        <Button variant="outline" onClick={() => useWorkbench.setState({ detail: item, page: 'decision-detail' })}>
          返回详情
        </Button>
      </div>
    </>
  )
}
