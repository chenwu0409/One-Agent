import * as React from 'react'

import { useWorkbench } from '@/store/workbench'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { ConversationList } from '@/components/chat/conversation-list'
import { Empty, FormRow, ListRow, Notice, Panel, Section } from '@/components/common/blocks'

export function ProjectsPage() {
  const identity = useWorkbench((s) => s.identity)
  const projects = useWorkbench((s) => s.projects)
  const projectsCursor = useWorkbench((s) => s.projectsCursor)
  const switchPage = useWorkbench((s) => s.switchPage)
  const setProject = useWorkbench((s) => s.setProject)
  const more = useWorkbench((s) => s.more)
  const canRun = (identity?.scopes || []).includes('run')

  return (
    <>
      <Section
        title="项目"
        subtitle="每个项目有独立会话与可选本机目录。"
        actions={
          canRun ? (
            <Button onClick={() => void switchPage('project-setup')}>新建项目</Button>
          ) : undefined
        }
      />
      {!projects.length ? <Empty message="还没有可见项目，先创建一个项目。" /> : null}
      {projects.map((item) => (
        <ListRow
          key={item.project_id}
          title={item.name}
          note={`${item.folder_bound ? `已绑定 ${item.folder_name}` : '未绑定目录，产物先落在默认目录（随时可迁）'} · ${item.conversation_count} 条会话`}
          actionLabel="进入项目"
          onAction={() => void setProject(item)}
        />
      ))}
      {projectsCursor ? (
        <Button variant="outline" onClick={() => void more('projects', projectsCursor)}>
          加载更多项目
        </Button>
      ) : null}
    </>
  )
}

export function ProjectSetupPage() {
  const [name, setName] = React.useState('')
  const [note, setNote] = React.useState('')
  const [root, setRoot] = React.useState('')
  const createProject = useWorkbench((s) => s.createProject)
  const chooseFolderPath = useWorkbench((s) => s.chooseFolderPath)

  return (
    <>
      <Section title="新建项目与目录" subtitle="未选目录也可以对话；产物先落在默认目录，随时能迁到自己的目录。" />
      <Panel title="项目范围">
        <FormRow label="项目名称">
          <Input value={name} placeholder="例如 客户访谈" onChange={(event) => setName(event.target.value)} />
        </FormRow>
        <FormRow label="说明">
          <Input value={note} placeholder="可选" onChange={(event) => setNote(event.target.value)} />
        </FormRow>
        <FormRow label="本机目录">
          <Input readOnly value={root} placeholder="可选，只支持与后台同机" />
        </FormRow>
        <div className="flex flex-wrap gap-2">
          <Button
            variant="outline"
            onClick={() => {
              void (async () => {
                setRoot(await chooseFolderPath())
              })()
            }}
          >
            选择目录
          </Button>
          <Button onClick={() => void createProject({ name, note, root: root || null })}>创建项目</Button>
        </div>
      </Panel>
      <Notice message="目录绑定只限定边界；写文件仍需逐次核对具体差异。" />
    </>
  )
}

export function ProjectHomePage() {
  const project = useWorkbench((s) => s.project)
  const switchPage = useWorkbench((s) => s.switchPage)
  const chooseFolderPath = useWorkbench((s) => s.chooseFolderPath)
  const bindProjectFolder = useWorkbench((s) => s.bindProjectFolder)
  const [root, setRoot] = React.useState('')

  return (
    <>
      <Section title={project?.name || ''} subtitle="项目首页" />
      <Panel
        title="目录状态"
        description={
          project?.folder_bound ? `已绑定 ${project.folder_name}` : '没绑定目录：产物先落在默认目录，照常干活，随时可以迁到自己的目录。'
        }
      >
        {/* 没绑目录／目录不在了：**告知但不挡路**（裁决二）。 */}
        {project?.workspace_note ? <Notice message={project.workspace_note} /> : null}
        <div className="flex flex-wrap items-center gap-2">
          <Input
            readOnly
            value={root}
            placeholder="选一个本机目录（与后台同机）"
            className="max-w-md"
          />
          <Button
            variant="outline"
            onClick={() => {
              void (async () => {
                setRoot(await chooseFolderPath())
              })()
            }}
          >
            选择目录
          </Button>
          <Button
            disabled={!root || !project}
            onClick={() => {
              if (!project || !root) return
              void bindProjectFolder({ projectId: project.project_id, path: root, migrate: true })
            }}
          >
            绑定并迁过去
          </Button>
        </div>
      </Panel>
      {/* 会话列表搬到这里（契约 v26 第 26.4 节）：会话是项目的一部分，
          该在项目自己的地方看，不该挤在左下角。 */}
      <Panel
        title="本项目的会话"
        description="点一条会话就进去接着说；也可以直接新建一条。"
      >
        <ConversationList />
      </Panel>
      <div className="flex gap-2">
        <Button onClick={() => void switchPage('chat')}>进入会话</Button>
        <Button variant="outline" onClick={() => void switchPage('tasks')}>
          查看项目任务
        </Button>
      </div>
    </>
  )
}
