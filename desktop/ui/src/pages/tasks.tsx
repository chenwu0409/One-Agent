import * as React from 'react'

import { bridge } from '@/lib/bridge'
import { useWorkbench, modelOptionsOf, defaultArtifactName } from '@/store/workbench'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { Select } from '@/components/ui/select'
import { Empty, FormRow, ListRow, Notice, Panel, Section, SmallText } from '@/components/common/blocks'

// 任务现在什么状态：界面只问两件事——有没有启动、结束了没有。
// 状态词是后台给的，界面不自己翻译。
function taskStatusText(item: any) {
  const label = item.status_label || '状态未知'
  const started = item.started ? '已启动' : '未启动'
  const finished = item.finished ? '已结束' : '未结束'
  return `状态：${label}　是否启动：${started}　是否结束：${finished}`
}

export function TasksPage() {
  const identity = useWorkbench((s) => s.identity)
  const project = useWorkbench((s) => s.project)
  const detail = useWorkbench((s) => s.detail)
  const nextCursor = useWorkbench((s) => s.nextCursor)
  const more = useWorkbench((s) => s.more)
  const loadTaskDetail = useWorkbench((s) => s.loadTaskDetail)
  const startStandaloneTaskDraft = useWorkbench((s) => s.startStandaloneTaskDraft)
  const archivedTasks = useWorkbench((s) => s.archivedTasks)
  const deletedTasks = useWorkbench((s) => s.deletedTasks)
  const unarchiveTask = useWorkbench((s) => s.unarchiveTask)
  const restoreTask = useWorkbench((s) => s.restoreTask)
  // 列表页拿到的必须是数组：切页瞬间 detail 可能还是详情对象。
  const items: any[] = Array.isArray(detail) ? detail : []
  const canRun = (identity?.scopes || []).includes('run')
  const openDetail = (taskId: string) => {
    void (async () => {
      const loaded = await loadTaskDetail(taskId)
      useWorkbench.setState({ detail: loaded, page: 'task-detail' })
    })()
  }

  return (
    <>
      <Section
        title="我的任务"
        subtitle={project ? `当前项目：${project.name}` : '全部可见项目'}
      />
      {canRun ? (
        <div className="mb-3">
          <Button onClick={() => startStandaloneTaskDraft()}>新建任务</Button>
          <SmallText>
            任务不用先从对话里长出来：直接说清要什么、什么算做完、产物写到哪里，就能立项。
          </SmallText>
        </div>
      ) : null}
      {!items.length ? <Empty message="当前范围没有任务。" /> : null}
      {items.map((item) => (
        <ListRow
          key={item.task_id}
          title={item.title}
          note={`创建于 ${item.created_at || ''}　${taskStatusText(item)}`}
          actionLabel="详情"
          onAction={() => openDetail(item.task_id)}
        />
      ))}
      {nextCursor ? (
        <Button variant="outline" onClick={() => void more('tasks', nextCursor, project?.project_id)}>
          加载更多任务
        </Button>
      ) : null}

      {/* 归档任务单独一个分区（契约 v46 第四十五节）：
          东西都还在，只是不摆在日常列表里；随时能取消归档。 */}
      <Panel
        title="已归档的任务"
        description={
          archivedTasks.length
            ? `归档不是删除：东西都还在，只是不摆在日常列表里。这里有 ${archivedTasks.length} 件。`
            : '归档不是删除：东西都还在，只是不摆在日常列表里。现在还没有归档的任务。'
        }
      >
        {archivedTasks.map((item: any) => (
          <ListRow
            key={`archived-${item.task_id}`}
            title={item.title}
            note={`创建于 ${item.created_at || ''}　${taskStatusText(item)}`}
            actionLabel="详情"
            onAction={() => openDetail(item.task_id)}
          />
        ))}
        {canRun
          ? archivedTasks.map((item: any) => (
              <div key={`archived-action-${item.task_id}`} className="mt-1">
                <Button variant="outline" onClick={() => void unarchiveTask(item.task_id)}>
                  取消归档
                </Button>
              </div>
            ))
          : null}
      </Panel>

      {/* 已删掉的任务：删除是留痕的软删，记录还在，这里能翻出来。 */}
      <Panel
        title="已删掉的任务"
        description={
          deletedTasks.length
            ? `删除是留痕的软删：记录仍然在库里，翻出来就能恢复。这里有 ${deletedTasks.length} 件。`
            : '删除是留痕的软删：记录仍然在库里，翻出来就能恢复。现在没有删掉的任务。'
        }
      >
        {deletedTasks.map((item: any) => (
          <ListRow
            key={`deleted-${item.task_id}`}
            title={item.title}
            note={`创建于 ${item.created_at || ''}　${taskStatusText(item)}`}
            actionLabel="详情"
            onAction={() => openDetail(item.task_id)}
          />
        ))}
        {canRun
          ? deletedTasks.map((item: any) => (
              <div key={`deleted-action-${item.task_id}`} className="mt-1">
                <Button variant="outline" onClick={() => void restoreTask(item.task_id)}>
                  恢复这件任务
                </Button>
              </div>
            ))
          : null}
      </Panel>
    </>
  )
}

function ModelPicker({ label }: { label: string }) {
  const modelKey = useWorkbench((s) => s.modelKey)
  const catalog = useWorkbench((s) => s.catalog)
  const modelOptions = React.useMemo(() => modelOptionsOf(catalog), [catalog])
  const setModelKey = useWorkbench((s) => s.setModelKey)
  if (!modelOptions.length) {
    return <SmallText>模型目录还没取到，可在设置里添加模型。</SmallText>
  }
  return (
    <FormRow label={label}>
      <Select value={modelKey || modelOptions[0].key} onChange={(event) => setModelKey(event.target.value)}>
        {modelOptions.map((option) => (
          <option key={option.key} value={option.key}>
            {option.label}
          </option>
        ))}
      </Select>
    </FormRow>
  )
}

// 执行方式（业务上的一个选择，E2 段 4）：
// 默认「按计划执行」——先排好计划，再按计划一步步做；
// 另一档「执行期模型执行」——执行的时候由模型自己读材料、自己写产物。
// 说法用业务语言，界面上不出现内部名。
const EXECUTION_MODES = [
  {
    value: 'plan',
    label: '按计划执行',
    hint: '先排好计划，再按计划一步步做（默认）。',
  },
  {
    value: 'agent',
    label: '执行期模型执行',
    hint: '执行的时候由模型自己读材料、自己写产物；遇到可复用的已发布经验，它会自己去读。',
  },
]

function ExecutionModePicker({
  value,
  onChange,
}: {
  value: string
  onChange: (next: string) => void
}) {
  const current = EXECUTION_MODES.find((item) => item.value === value) || EXECUTION_MODES[0]
  return (
    <FormRow label="这次怎么执行">
      <Select
        data-testid="execution-mode"
        value={current.value}
        onChange={(event) => onChange(event.target.value)}
      >
        {EXECUTION_MODES.map((item) => (
          <option key={item.value} value={item.value}>
            {item.label}
          </option>
        ))}
      </Select>
      <SmallText>{current.hint}</SmallText>
    </FormRow>
  )
}

// 推进面板：把"提出请求、等放行、放行留档"这些**记录**摆出来（文字用业务说法）。
// 下一步该做什么，在上面那块「现在该你做什么」里——这里只管留档。
function PushPanel({ detail }: { detail: any }) {
  const starts = detail.starts || []
  const decisions = detail.decisions || []

  return (
    <Panel title="推进记录">
      {!starts.length ? (
        <SmallText>
          还没有提出过推进请求。提出请求只是请有权的人放行，事情不会自己跑起来。
        </SmallText>
      ) : null}
      {starts.map((item: any) => (
        <div key={item.request_id} className="mb-2 rounded-lg border border-border px-4 py-3">
          <strong className="block text-[15px] font-semibold">
            {item.kind === 'redo' ? '按新要求重做的请求' : '启动请求'}
            {item.status === 'waiting_release' ? '（等放行）' : ''}
          </strong>
          <SmallText>
            {item.message || ''}　请求时间 {item.requested_at || ''}
          </SmallText>
          {item.selected_model ? <SmallText>这次用模型：{item.selected_model}</SmallText> : null}
          <SmallText>这次执行方式：{item.execution_mode_label || '按计划执行'}</SmallText>
          {item.released_at ? <SmallText>已放行：{item.released_at}</SmallText> : null}
          {item.released_at ? (
            <div className="mt-2 rounded border border-border bg-muted/40 px-3 py-2">
              <strong className="block text-[13px] font-semibold">放行留档</strong>
              <SmallText>
                放行人 {item.released_by || ''}　放行时间 {item.released_at}
              </SmallText>
              {item.release_basis ? <SmallText>依据 {item.release_basis}</SmallText> : null}
              <SmallText>
                规划作业 {item.planning_job_id || ''}　状态 {item.job_status || ''}
              </SmallText>
              <SmallText>
                {item.auto_push
                  ? `放行后已自动往下推进：${item.auto_push_stage || '已开始'}（后台自己往前跑，不用再点"执行"）`
                  : item.auto_push_note
                    ? `放行后没有自动推进：${item.auto_push_note}`
                    : '这次放行没有留下自动推进的记录（当时还没有这项记录）。'}
              </SmallText>
            </div>
          ) : null}
        </div>
      ))}
      {decisions.length ? (
        <SmallText>
          已有人给出结论：{decisions.length} 条。结论落档后仍要再点一次"按新要求重做"，并由有权的人放行。
        </SmallText>
      ) : null}
      {detail.release ? (
        <div className="mt-3 border-t border-border pt-3">
          <h3 className="mb-1.5 text-base font-semibold">最近一次放行留档</h3>
          <SmallText>
            放行人 {detail.release.released_by || ''}　放行时间 {detail.release.released_at || ''}
          </SmallText>
          <SmallText>依据 {detail.release.basis || ''}</SmallText>
          <SmallText>
            规划作业 {detail.release.planning_job_id || ''}　状态 {detail.release.job_status || ''}
          </SmallText>
          <SmallText>
            {detail.release.auto_push
              ? `放行后已自动往下推进：${detail.release.stage || '已开始'}（后台自己往前跑，不用再点"执行"）`
              : `放行后没有自动推进：${detail.release.auto_push_note || '未开启'}`}
          </SmallText>
        </div>
      ) : null}
    </Panel>
  )
}

// 推进卡在人话：后台给的是机器用的原因码，这里翻成主人能看懂的一句话。
//
// **为什么要翻**：主人看到"plan_file_scope_changed"没法判断要不要自己动手。
// 有的卡点根本不需要人做决定（系统自己能恢复），
// 有的卡点必须人来拍板（授权不够、结论没给）——两者的处置完全不同，
// 说清楚比说"卡住了"有用得多。
function blockerText(reasonCode: string) {
  const table: Record<string, string> = {
    plan_file_scope_changed:
      '推进计划里要读一个不在本次授权范围内的文件（多半是它自己刚写出来的产物）。这不需要你做决定——点「恢复这次推进」它会自己接着跑。',
    authorization_required: '这一步需要你的授权才能继续。请在下面给出结论并放行。',
    authorization_unavailable: '授权记录现在读不到，需要你来确认后才能继续。',
    execution_requires_decision: '执行到某一步需要你拍板。请在「待我决定」里给出结论，再回来恢复。',
    planning_authorization_mismatch: '规划用的模型授权跟这次推进对不上，需要你重新放行一次。',
    review_authorization_unavailable: '验收环节的授权读不到，需要你确认。',
    task_budget_exhausted: '这件事的预算用完了。继续要你先放开预算上限。',
    planning_model_unavailable: '规划要用的模型现在调不通，需要你换一个模型再放行一次。',
    planning_context_stale: '规划用的上下文已经过期，需要重新规划一次。',
    planning_result_pending: '规划结果还没落定，稍等一下它会自己继续。',
    project_workspace_changed: '项目的工作目录变了，需要你确认后再继续。',
    project_directory_unavailable:
      '这个项目的目录用不了（可能已经被删掉或者改名了），任务跑不了。重新给项目选一个目录就能继续。',
    prior_revision_actions_unresolved: '上一版要求的动作还有没收尾的，需要先处理完。',
  }
  if (table[reasonCode]) return table[reasonCode]
  if (!reasonCode) return '这件事停住了，需要你处理之后才能继续。'
  return '这件事停住了，原因需要你看一下后台记录；处理完再点「恢复这次推进」。'
}

// 这些卡点不需要人做决定——点「恢复这次推进」系统自己能接着跑。
const SELF_RESOLVABLE = new Set(['plan_file_scope_changed', 'planning_result_pending'])
function NextStepPanel({ detail }: { detail: any }) {
  const identity = useWorkbench((s) => s.identity)
  const taskId = detail.task.task_id
  const starts = detail.starts || []
  const decisions = detail.decisions || []
  const runs = detail.runs || []
  const outputs = detail.outputs || []
  const continuations = detail.continuations || []
  const requestStart = useWorkbench((s) => s.requestStart)
  const releaseStart = useWorkbench((s) => s.releaseStart)
  const openDeliveryReview = useWorkbench((s) => s.openDeliveryReview)
  const switchPage = useWorkbench((s) => s.switchPage)
  const resumeContinuation = useWorkbench((s) => s.resumeContinuation)
  const [basis, setBasis] = React.useState('')
  // 执行方式：默认「按计划执行」（行为与从前一模一样）。
  const [executionMode, setExecutionMode] = React.useState('plan')

  const canRun = (identity?.scopes || []).includes('run')
  const canApprove = (identity?.scopes || []).includes('approve')
  const waiting = starts.find((item: any) => item.status === 'waiting_release')
  const running = runs.find((item: any) =>
    ['running', 'queued', 'starting', 'waiting_decision'].includes(String(item.state || '')),
  )
  const needsDecision = continuations[0]?.disposition === 'needs_decision'
  const blockerReason = String(continuations[0]?.reason_code || '')
  const selfResolvable = needsDecision && SELF_RESOLVABLE.has(blockerReason)
  const deliveries = outputs.flatMap((item: any) => item.deliveries || [])

  let headline = '这件事还没有开始。'
  let detailText = '点「提出启动请求」请有权的人放行——放行了它才会自己往下跑。'
  if (waiting) {
    headline = '已经有人提出启动请求，等你放行。'
    detailText = '放行要写清依据；放行之后后台自己往前跑，不用再点「执行」。'
  } else if (needsDecision) {
    headline = selfResolvable ? '这件事卡住了，你点一下就能接着跑。' : '这件事在等你处理。'
    detailText = blockerText(blockerReason)
  } else if (running) {
    headline = '事情正在跑。'
    detailText = '下面「进度」和「产出」会随结果更新；不用守着刷新。'
  } else if (deliveries.length) {
    headline = '这件事已经跑完了。'
    detailText = '产出在下面「产出」里，逐项核对后再接受。'
  }

  return (
    <Panel title="现在该你做什么" description={headline}>
      <SmallText>{detailText}</SmallText>
      {waiting && canApprove ? (
        <div className="mt-2">
          <FormRow label="放行依据">
            <Input
              value={basis}
              placeholder="为什么可以放行这次推进"
              onChange={(event) => setBasis(event.target.value)}
            />
          </FormRow>
          <Button data-testid="release-now" onClick={() => void releaseStart(waiting.request_id, basis)}>
            放行这次推进
          </Button>
        </div>
      ) : null}
      {canRun ? (
        <div className="mt-2 flex flex-wrap items-end gap-2">
          {!waiting ? <ModelPicker label="这次推进用哪个模型" /> : null}
          {!waiting ? (
            <ExecutionModePicker value={executionMode} onChange={setExecutionMode} />
          ) : null}
          <Button
            data-testid="request-start"
            onClick={() =>
              void requestStart(
                taskId,
                'start',
                useWorkbench.getState().modelKey,
                undefined,
                executionMode,
              )
            }
          >
            提出启动请求
          </Button>
          {decisions.length ? (
            <Button
              variant="outline"
              onClick={() =>
                void requestStart(
                  taskId,
                  'redo',
                  useWorkbench.getState().modelKey,
                  decisions[0].decision_id,
                  executionMode,
                )
              }
            >
              按新要求重做
            </Button>
          ) : null}
        </div>
      ) : null}
      {needsDecision ? (
        selfResolvable ? (
          // 这一类卡点不需要人做决定——主人点一下，系统自己接着跑
          // （契约 v30 第 30.1 节）。
          canApprove ? (
            <Button
              data-testid="resume-continuation"
              onClick={() => void resumeContinuation(continuations[0]?.continuation_id)}
            >
              恢复这次推进
            </Button>
          ) : (
            <SmallText>这件事卡住了，但恢复操作要由有「人批准」权限的人来点。</SmallText>
          )
        ) : (
          // 这一类卡点必须人来拍板：先把结论给了，才谈得上恢复。
          <Button variant="outline" onClick={() => void switchPage('decisions')}>
            去「待我决定」给出结论
          </Button>
        )
      ) : null}
      {deliveries.map((item: any) => (
        <Button
          key={item.delivery_id}
          variant="outline"
          className="mt-2"
          onClick={() => void openDeliveryReview(item.delivery_id)}
        >
          核对并接受这份产出
        </Button>
      ))}
    </Panel>
  )
}

// 进度：这件事走到哪一步了。
function ProgressPanel({ detail }: { detail: any }) {
  const task = detail.task
  const progress = detail.progress || {}
  const runs = detail.runs || []
  const steps = detail.steps || []
  const stage = task.push_stage_label || progress.push_stage_label || ''
  const artifact = task.artifact_path || progress.artifact_path || ''
  const where = task.artifact_location || progress.artifact_location || ''

  return (
    <Panel title="进度" description={`${taskStatusText(task)}　最近变化：${task.updated_at || '暂无'}`}>
      {stage ? <SmallText>现在走到：{stage}</SmallText> : null}
      <SmallText>已跑起来 {runs.length} 次　任务版本 {task.version}</SmallText>
      {/* 步骤清单（契约 v42 第四十二节）：任务走到第几步了。
          步骤来自计划、状态来自执行痕迹；没有计划就没有这一块。 */}
      {steps.length ? (
        <div className="mt-2" data-testid="task-steps">
          <strong className="block text-[13px] font-semibold">步骤</strong>
          {steps.map((step: any, index: number) => (
            <div
              key={step.step_id || index}
              data-testid="task-step"
              data-status={step.status}
              className="flex items-start gap-2 rounded-lg border border-border px-4 py-2 text-sm"
            >
              <span className="min-w-0 flex-1">{step.title}</span>
              <span className="shrink-0 text-[12px] text-muted-foreground">{step.status_label}</span>
            </div>
          ))}
        </div>
      ) : null}
      {(progress.criteria || []).length ? (
        <div className="mt-2">
          <strong className="block text-[13px] font-semibold">验收要求</strong>
          {(progress.criteria || []).map((item: string, index: number) => (
            <div key={index} className="rounded-lg border border-border px-4 py-2 text-sm">
              {item}
            </div>
          ))}
        </div>
      ) : null}
      {artifact ? <SmallText>产物放在：{artifact}{where ? `（${where}）` : ''}</SmallText> : null}
      {!runs.length ? (
        <SmallText>还没有运行记录：任务只是立了项，事情还没开始跑。</SmallText>
      ) : null}
    </Panel>
  )
}

// 产出：执行之后做出来的东西（交付、产物文件、检查结论）。
function OutputPanel({ detail }: { detail: any }) {
  const outputs = detail.outputs || []
  const openDeliveryReview = useWorkbench((s) => s.openDeliveryReview)
  const deliveries = outputs.flatMap((item: any) => item.deliveries || [])

  return (
    <Panel title="产出" description="执行之后做出来的东西；逐项核对后再接受。">
      {!deliveries.length ? (
        <SmallText>还没有产出：事情跑完并通过检查之后，这里会列出交付与产物文件。</SmallText>
      ) : null}
      {deliveries.map((item: any) => (
        <div key={item.delivery_id} className="mb-2 rounded-lg border border-border px-4 py-3">
          <strong className="block text-[15px] font-semibold">交付：{item.state}</strong>
          {(item.artifacts || []).map((artifact: any, index: number) => (
            <SmallText key={index}>
              产物文件：{artifact.name}（{artifact.size_bytes} 字节）
            </SmallText>
          ))}
          {(item.checks || []).map((check: any, index: number) => (
            <SmallText key={index}>
              检查 {check.criterion_id}：{check.verdict} {check.detail || ''}
            </SmallText>
          ))}
          <Button
            variant="outline"
            size="sm"
            className="mt-1.5"
            onClick={() => void openDeliveryReview(item.delivery_id)}
          >
            核对并验收
          </Button>
        </div>
      ))}
    </Panel>
  )
}

export function TaskDetailPage() {
  const identity = useWorkbench((s) => s.identity)
  const detail = useWorkbench((s) => s.detail)
  const project = useWorkbench((s) => s.project)
  const approveWrite = useWorkbench((s) => s.approveWrite)
  const stopRun = useWorkbench((s) => s.stopRun)
  const stopContinuation = useWorkbench((s) => s.stopContinuation)
  const resumeContinuation = useWorkbench((s) => s.resumeContinuation)
  const loadTaskDetail = useWorkbench((s) => s.loadTaskDetail)
  const archiveTask = useWorkbench((s) => s.archiveTask)
  const unarchiveTask = useWorkbench((s) => s.unarchiveTask)
  const deleteTask = useWorkbench((s) => s.deleteTask)
  const restoreTask = useWorkbench((s) => s.restoreTask)
  const [stopRunId, setStopRunId] = React.useState('')
  const canRun = (identity?.scopes || []).includes('run')
  // 恢复要绑一次人的结论——结论本身是有"人批准"权限的人给的，所以恢复也归这一层。
  const canApprove = (identity?.scopes || []).includes('approve')
  const task = detail?.task

  // 任务详情自己会刷新（契约 v30 第 30.1 节）：
  // 这件事往往在后台自己往前跑，主人盯着一张静止的页面，
  // 只看到"卡住了"却不知道它已经跑到哪一步——只能反复手动刷新。
  // 这里每隔几秒取一次最新状态；事情结束之后就不取了。
  React.useEffect(() => {
    const taskId = task?.task_id
    if (!taskId) return
    const timer = window.setInterval(async () => {
      const state = useWorkbench.getState()
      // 页面已经切走了就别再写（别把别的页面的数据冲掉）。
      if (state.page !== 'task-detail') return
      try {
        const loaded = await loadTaskDetail(taskId)
        if (useWorkbench.getState().page !== 'task-detail') return
        useWorkbench.setState({ detail: loaded })
      } catch {
        // 这一轮读不到就下一轮再试：读不到不是"出错"，页面照旧显示已知的内容。
      }
    }, 4000)
    return () => window.clearInterval(timer)
  }, [task?.task_id, loadTaskDetail])

  if (!task) {
    return (
      <>
        <Section title="任务详情" subtitle="任务状态来自后端记录" />
        <Empty message="没有取到任务详情。" />
      </>
    )
  }

  const pendingWrite = detail?.progress?.pending_write_path || ''
  const continuations: any[] = detail?.continuations || []
  const latest = continuations[0]

  return (
    <>
      <Section title={task.title || '任务详情'} subtitle="任务状态来自后端记录" />
      <Panel title="任务" description={`编号 ${task.task_id} · 版本 ${task.version}`} />
      {/* 入口、进度、产出放在最前面——主人先看到"现在该我做什么"，
          再看它走到哪一步、做出来什么（所有者 2026-12-13 的原话）。 */}
      <NextStepPanel detail={detail} />
      <ProgressPanel detail={detail} />
      <OutputPanel detail={detail} />
      <Panel title="原要求" description={detail?.progress?.request_text || '未取得原要求'} />
      <Panel title="目标" description={detail?.progress?.objective || '未取得目标'} />

      {pendingWrite ? (
        <Panel title="要改文件了，先看一眼" description={`这次要写入：${pendingWrite}`}>
          {canRun ? (
            <Button onClick={() => void approveWrite(task.task_id)}>批准这次写入</Button>
          ) : null}
        </Panel>
      ) : null}

      {task.origin_conversation_id ? (
        <Button
          variant="outline"
          onClick={() => {
            void (async () => {
              bridge
              try {
                const conversations = await bridge().call('conversations', {
                  projectId: project?.project_id,
                })
                const found = (conversations.items || []).find(
                  (item: any) => item.conversation_id === task.origin_conversation_id,
                )
                if (!found) {
                  useWorkbench.setState({ error: '找不到当时的会话了。' })
                  return
                }
                useWorkbench.setState({ page: 'chat' })
                await useWorkbench.getState().openConversation(found)
              } catch (error) {
                useWorkbench.setState({ error: (error as Error).message || String(error) })
              }
            })()
          }}
        >
          回到当时的讨论
        </Button>
      ) : null}

      {task.selected_model ? (
        <Panel title="这件事用哪个模型" description={task.selected_model} />
      ) : null}

      <Panel title="验收要求">
        {(detail?.progress?.criteria || []).map((item: string, index: number) => (
          <div key={index} className="rounded-lg border border-border px-4 py-2.5 text-sm">
            {item}
          </div>
        ))}
      </Panel>

      <PushPanel detail={detail} />

      {latest ? (
        <Panel
          title="这次推进"
          description={
            latest.enabled
              ? '事情正在自己往前走。暂停＝停掉后续派发；已经在途的动作仍需核对实际结果。'
              : latest.disposition === 'needs_decision'
                ? '这件事在等你处理：先在「待我决定」里给出结论，再回来恢复。'
                : '这次推进已经停掉了。要继续做事，重新提一次启动请求并放行。'
          }
        >
          {canRun && latest.enabled ? (
            <Button variant="outline" onClick={() => void stopContinuation(latest.continuation_id)}>
              暂停这次推进
            </Button>
          ) : null}
          {canApprove && latest.disposition === 'needs_decision' ? (
            <Button variant="outline" onClick={() => void resumeContinuation(latest.continuation_id)}>
              恢复这次推进
            </Button>
          ) : null}
        </Panel>
      ) : null}

      {canRun ? (
        <Button
          variant="outline"
          onClick={() => {
            // 现取一次任务详情再进修订页：不靠界面里缓存的那份进度，
            // 免得中途某次推送把进度冲掉，修订页就填不出原要求。
            void (async () => {
              const loaded = await loadTaskDetail(task.task_id)
              useWorkbench.setState({
                detail: { ...loaded, taskId: task.task_id },
                page: 'task-revise',
              })
            })()
          }}
        >
          修订任务要求
        </Button>
      ) : null}

      {/* 归档与删除（契约 v46 第四十五节）：归档不是删除，删除是留痕的软删。 */}
      {canRun ? (
        <Panel
          title="收起来／删掉"
          description={
            task.deleted
              ? '这件任务已经删掉了：记录还在，可以找回来。'
              : task.archived
                ? '这件任务已归档：东西都还在，只是不摆在日常列表里。'
                : '归档＝东西都还在，只是不摆在日常列表里；删除＝留痕地删掉，记录还在，可以找回来。'
          }
        >
          {task.deleted ? (
            <Button variant="outline" onClick={() => void restoreTask(task.task_id)}>
              恢复这件任务
            </Button>
          ) : task.archived ? (
            <Button variant="outline" onClick={() => void unarchiveTask(task.task_id)}>
              取消归档
            </Button>
          ) : (
            <>
              <Button variant="outline" onClick={() => void archiveTask(task.task_id)}>
                归档这件任务
              </Button>
              <Button variant="outline" onClick={() => void deleteTask(task.task_id)}>
                删除这件任务
              </Button>
            </>
          )}
        </Panel>
      ) : null}

      {(detail?.progress?.runs || [])
        .filter((item: any) => item.needs_human)
        .map((item: any, index: number) => (
          <Notice key={index} message={item.question || '此运行等待人工决定。'} />
        ))}

      {(detail?.runs || []).map((run: any) => {
        const status = (detail?.progress?.runs || []).find((item: any) => item.run_id === run.run_id)?.state
        const stoppable =
          canRun && ['queued', 'running', 'waiting_decision', 'recovering'].includes(status)
        return (
          <ListRow
            key={run.run_id}
            title={`运行：${run.state}`}
            note={`执行档位：${run.tier}`}
            actionLabel="交付"
            extra={
              stoppable ? (
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => setStopRunId(run.run_id)}
                  className="text-destructive"
                >
                  停止后续派发
                </Button>
              ) : undefined
            }
            onAction={() => {
              void (async () => {
                bridge
                const deliveries = await bridge().call('deliveries', { runId: run.run_id })
                useWorkbench.setState({ detail: { run, deliveries }, page: 'delivery' })
              })()
            }}
          />
        )
      })}
      {!detail?.runs?.length ? (
        <Empty message="任务已建立；尚无运行记录。规划与执行不会仅因创建任务而自动发生。" />
      ) : null}

      {stopRunId ? (
        <>
          <Notice message="确认请求停止？已经派出的动作仍需核对实际结果。" />
          <Button
            variant="outline"
            className="text-destructive"
            onClick={() => {
              const runId = stopRunId
              setStopRunId('')
              void stopRun(runId)
            }}
          >
            确认请求停止
          </Button>
        </>
      ) : null}
    </>
  )
}

export function TaskDraftPage() {
  const draft = useWorkbench((s) => s.draft)
  const conversation = useWorkbench((s) => s.conversation)
  const project = useWorkbench((s) => s.project)
  const createTask = useWorkbench((s) => s.createTask)
  const switchPage = useWorkbench((s) => s.switchPage)
  const modelKey = useWorkbench((s) => s.modelKey)

  const [title, setTitle] = React.useState(draft?.title || '')
  const [request, setRequest] = React.useState(draft?.request_text || '')
  const [objective, setObjective] = React.useState(draft?.objective || '')
  const [criteria, setCriteria] = React.useState(draft?.criteria || '')
  const [constraints, setConstraints] = React.useState(draft?.constraints || '')
  // 产物落点：默认给一个能直接用的名字（相对项目目录），人能改，但不逼人先想文件名。
  const [artifact, setArtifact] = React.useState(defaultArtifactName(draft?.title || ''))
  const [artifactTouched, setArtifactTouched] = React.useState(false)

  // 独立建任务时没有会话（对话只是任务的讨论区）；从对话起草时必须还是那条会话。
  const standalone = !!draft && !draft.conversationId
  const mismatched = !!draft && !!draft.conversationId && draft.conversationId !== conversation?.conversation_id

  // 标题改了，默认文件名跟着改（人已经自己改过就不动）。
  React.useEffect(() => {
    if (artifactTouched) return
    setArtifact(defaultArtifactName(title))
  }, [title, artifactTouched])

  if (!draft || mismatched) {
    return (
      <>
        <Section title="新建任务" subtitle={`项目：${project?.name || ''} · 确认前不会创建正式任务`} />
        <Notice message="当前会话已切换，请回到对应会话重新核对。" />
      </>
    )
  }

  if (!project) {
    return (
      <>
        <Section title="新建任务" subtitle="确认前不会创建正式任务" />
        <Notice message="先选一个项目再建立任务：任务要落在项目上，产物才有地方放。" />
      </>
    )
  }

  return (
    <>
      <Section
        title="新建任务"
        subtitle={`项目：${project.name} · 确认前不会创建正式任务`}
      />
      <Panel
        title="把委托说清楚"
        description="只填必须由你定的几件事：要什么、什么算做完、做完写到哪里。其余的界面替你填好。"
      >
        <FormRow label="任务标题">
          <Input
            value={title}
            placeholder="例如 整理客户访谈纪要"
            onChange={(event) => setTitle(event.target.value)}
          />
        </FormRow>
        <FormRow label="原要求">
          <Input
            value={request}
            placeholder="把委托原话说一遍"
            onChange={(event) => setRequest(event.target.value)}
          />
        </FormRow>
        <FormRow label="目标">
          <Input
            value={objective}
            placeholder="要拿到什么结果"
            onChange={(event) => setObjective(event.target.value)}
          />
        </FormRow>
        <FormRow label="验收要求（每行一条，写清什么算做完）">
          <Textarea
            value={criteria}
            placeholder={'例如 纪要里每条结论都有出处\n例如 不超过三千字'}
            onChange={(event) => setCriteria(event.target.value)}
          />
          <SmallText>每一条验收要求会配一次"要人来核对"的检查——这就是验收要看的对象。</SmallText>
        </FormRow>
        <FormRow label="限制（每行一条，可空）">
          <Textarea
            value={constraints}
            placeholder={'例如 不得外传\n例如 只用指定模型'}
            onChange={(event) => setConstraints(event.target.value)}
          />
        </FormRow>
        <ModelPicker label="这件事用哪个模型" />
        <FormRow label="做完写到哪里（相对项目目录）">
          <Input
            value={artifact}
            placeholder="例如 交付-访谈纪要.md"
            onChange={(event) => {
              setArtifact(event.target.value)
              setArtifactTouched(true)
            }}
          />
          <SmallText>
            已经给你填好了一个默认名字：放在这个项目的目录里。不填的话任务就停在这一步，不会自己往下跑。
          </SmallText>
        </FormRow>
        <div className="flex flex-wrap gap-2">
          <Button
            onClick={() => {
              const specs = criteria.split('\n').map((x: string) => x.trim()).filter(Boolean)
              if (!title.trim() || !request.trim() || !objective.trim() || !specs.length) {
                useWorkbench.setState({ error: '标题、原要求、目标和至少一条验收要求都必须填写' })
                return
              }
              void createTask({
                client_request_id: draft.requestId,
                title: title.trim(),
                project_id: project.project_id,
                origin_conversation_id: standalone ? undefined : draft.conversationId,
                model_key: modelKey || '',
                artifact_path: artifact.trim(),
                spec: {
                  request_text: request.trim(),
                  objective: objective.trim(),
                  criteria: specs,
                  constraints: constraints.split('\n').map((x: string) => x.trim()).filter(Boolean),
                },
              })
            }}
          >
            确认建立任务
          </Button>
          <Button variant="outline" onClick={() => void switchPage(standalone ? 'tasks' : 'chat')}>
            {standalone ? '返回任务列表' : '返回继续澄清'}
          </Button>
        </div>
      </Panel>
    </>
  )
}

export function TaskRevisePage() {
  const detail = useWorkbench((s) => s.detail)
  const reviseTask = useWorkbench((s) => s.reviseTask)
  const progress = detail?.progress
  const [request, setRequest] = React.useState(progress?.request_text || '')
  const [objective, setObjective] = React.useState(progress?.objective || '')
  const [criteria, setCriteria] = React.useState((progress?.criteria || []).join('\n'))
  const [constraints, setConstraints] = React.useState((progress?.constraints || []).join('\n'))

  if (!progress) {
    return (
      <>
        <Section title="修订任务要求" subtitle="新要求形成新版本；等待决定的旧运行不会自动恢复。" />
        <Empty message="没有取到任务进度。" />
      </>
    )
  }

  return (
    <>
      <Section title="修订任务要求" subtitle="新要求形成新版本；等待决定的旧运行不会自动恢复。" />
      <Panel title="核对新版本" description={`当前任务版本：${progress.task_version}`}>
        <FormRow label="原要求">
          <Textarea value={request} onChange={(event) => setRequest(event.target.value)} />
        </FormRow>
        <FormRow label="目标">
          <Textarea value={objective} onChange={(event) => setObjective(event.target.value)} />
        </FormRow>
        <FormRow label="验收要求（每行一项）">
          <Textarea value={criteria} onChange={(event) => setCriteria(event.target.value)} />
        </FormRow>
        <FormRow label="限制（每行一项）">
          <Textarea value={constraints} onChange={(event) => setConstraints(event.target.value)} />
        </FormRow>
        <Button
          onClick={() => {
            const checks = criteria.split('\n').map((x: string) => x.trim()).filter(Boolean)
            if (!request.trim() || !objective.trim() || !checks.length) {
              useWorkbench.setState({ error: '原要求、目标和验收要求不能为空。' })
              return
            }
            void reviseTask(detail.taskId, progress, {
              request_text: request.trim(),
              objective: objective.trim(),
              criteria: checks,
              constraints: constraints.split('\n').map((x: string) => x.trim()).filter(Boolean),
            })
          }}
        >
          提交新版本
        </Button>
      </Panel>
    </>
  )
}
