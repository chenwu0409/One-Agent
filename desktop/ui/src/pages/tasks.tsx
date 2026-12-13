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
  // 列表页拿到的必须是数组：切页瞬间 detail 可能还是详情对象。
  const items: any[] = Array.isArray(detail) ? detail : []
  const canRun = (identity?.scopes || []).includes('run')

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
          onAction={() => {
            void (async () => {
              const loaded = await loadTaskDetail(item.task_id)
              useWorkbench.setState({ detail: loaded, page: 'task-detail' })
            })()
          }}
        />
      ))}
      {nextCursor ? (
        <Button variant="outline" onClick={() => void more('tasks', nextCursor, project?.project_id)}>
          加载更多任务
        </Button>
      ) : null}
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

// 推进面板：提出请求、等放行、放行留档都在这一块，文字用业务说法。
function PushPanel({ detail }: { detail: any }) {
  const identity = useWorkbench((s) => s.identity)
  const taskId = detail.task.task_id
  const starts = detail.starts || []
  const decisions = detail.decisions || []
  const requestStart = useWorkbench((s) => s.requestStart)
  const releaseStart = useWorkbench((s) => s.releaseStart)
  const [basis, setBasis] = React.useState('')
  const canRun = (identity?.scopes || []).includes('run')
  const canApprove = (identity?.scopes || []).includes('approve')
  const waiting = starts.find((item: any) => item.status === 'waiting_release')

  return (
    <Panel title="推进状态">
      {!starts.length ? (
        <SmallText>
          还没有提出过推进请求。提出请求只是请有权的人放行，事情不会自己跑起来。
        </SmallText>
      ) : null}
      {starts.map((item: any) => (
        <div key={item.request_id} className="mb-2 rounded-lg border border-border px-4 py-3">
          <strong className="block text-[15px] font-semibold">
            {item.kind === 'redo' ? '按新要求重做的请求' : '启动请求'}
          </strong>
          <SmallText>
            {item.message || ''}　请求时间 {item.requested_at || ''}
          </SmallText>
          {item.selected_model ? <SmallText>这次用模型：{item.selected_model}</SmallText> : null}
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
      {canRun ? (
        <>
          <ModelPicker label="这次推进用哪个模型" />
          <Button onClick={() => void requestStart(taskId, 'start', useWorkbench.getState().modelKey)}>
            提出启动请求
          </Button>
          {decisions.length ? (
            <Button
              variant="outline"
              onClick={() =>
                void requestStart(taskId, 'redo', useWorkbench.getState().modelKey, decisions[0].decision_id)
              }
            >
              按新要求重做
            </Button>
          ) : null}
        </>
      ) : null}
      {canApprove && waiting ? (
        <>
          <FormRow label="放行依据">
            <Input
              value={basis}
              placeholder="为什么可以放行这次推进"
              onChange={(event) => setBasis(event.target.value)}
            />
          </FormRow>
          <Button onClick={() => void releaseStart(waiting.request_id, basis)}>放行这次推进</Button>
        </>
      ) : null}
      {detail.release ? (
        <div className="mt-3 border-t border-border pt-3">
          <h3 className="mb-1.5 text-base font-semibold">放行留档</h3>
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

export function TaskDetailPage() {
  const identity = useWorkbench((s) => s.identity)
  const detail = useWorkbench((s) => s.detail)
  const project = useWorkbench((s) => s.project)
  const approveWrite = useWorkbench((s) => s.approveWrite)
  const stopRun = useWorkbench((s) => s.stopRun)
  const stopContinuation = useWorkbench((s) => s.stopContinuation)
  const resumeContinuation = useWorkbench((s) => s.resumeContinuation)
  const loadTaskDetail = useWorkbench((s) => s.loadTaskDetail)
  const [stopRunId, setStopRunId] = React.useState('')
  const canRun = (identity?.scopes || []).includes('run')
  // 恢复要绑一次人的结论——结论本身是有"人批准"权限的人给的，所以恢复也归这一层。
  const canApprove = (identity?.scopes || []).includes('approve')
  const task = detail?.task

  if (!task) {
    return (
      <>
        <Section title="任务详情" subtitle="任务状态来自后端记录" />
        <Empty message="没有取到任务详情。" />
      </>
    )
  }

  const stage = task.push_stage_label || detail?.progress?.push_stage_label || ''
  const artifact = task.artifact_path || detail?.progress?.artifact_path || ''
  const where = task.artifact_location || detail?.progress?.artifact_location || ''
  const pendingWrite = detail?.progress?.pending_write_path || ''
  const continuations: any[] = detail?.continuations || []
  const latest = continuations[0]

  return (
    <>
      <Section title={task.title || '任务详情'} subtitle="任务状态来自后端记录" />
      <Panel title="任务" description={`编号 ${task.task_id} · 版本 ${task.version}`} />
      <Panel
        title="任务状态"
        description={`${taskStatusText(task)}　最近变化：${task.updated_at || '暂无'}`}
      />
      <Panel title="原要求" description={detail?.progress?.request_text || '未取得原要求'} />
      <Panel title="目标" description={detail?.progress?.objective || '未取得目标'} />
      {stage ? <Panel title="现在走到哪一步" description={stage} /> : null}
      {artifact ? <Panel title="产物放在哪" description={`${artifact}${where ? `（${where}）` : ''}`} /> : null}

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
