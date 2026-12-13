import * as React from 'react'

import { bridge } from '@/lib/bridge'
import { useWorkbench } from '@/store/workbench'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { FormRow, Notice, Panel, Section } from '@/components/common/blocks'

export function IdentityPage() {
  const identity = useWorkbench((s) => s.identity)
  const error = useWorkbench((s) => s.error)
  const [tenant, setTenant] = React.useState('default')
  const [token, setToken] = React.useState('')

  const connect = async () => {
    await useWorkbench.getState().work(async () => {
      const epoch = useWorkbench.getState().epoch
      const profile = await bridge().connect({ tenant, token })
      if (epoch !== useWorkbench.getState().epoch) {
        await bridge().disconnect()
        return
      }
      useWorkbench.setState({ identity: profile, page: 'projects' })
      setToken('')
      const result = await bridge().call('projects')
      useWorkbench.setState({ projects: result.items, projectsCursor: result.next_cursor })
      // 模型目录先取回来：任务侧的模型选择器也要用它（建任务、提启动请求）。
      await useWorkbench.getState().loadModels()
    })
  }

  if (identity) {
    return (
      <>
        <Section title="身份与连接" subtitle="个人令牌由管理员预先签发，只在本次运行的内存中使用。" />
        <Panel title="当前身份">
          <div className="text-sm text-muted-foreground">
            租户：{identity.tenant || ''} · 主体：{identity.principal || ''} · 权限：
            {(identity.scopes || []).join('、')}
          </div>
          <Button
            variant="outline"
            onClick={() => {
              useWorkbench.getState().clearIdentity()
              void bridge().disconnect()
            }}
          >
            切换身份
          </Button>
        </Panel>
      </>
    )
  }

  return (
    <>
      <Section title="身份与连接" subtitle="个人令牌由管理员预先签发，只在本次运行的内存中使用。" />
      {error ? <Notice message={error} bad /> : null}
      <Panel title="连接本机 One Agent" description="后台地址由桌面启动环境配置；这里不签发令牌。">
        <FormRow label="租户 ID">
          <Input value={tenant} placeholder="例如 default" onChange={(event) => setTenant(event.target.value)} />
        </FormRow>
        <FormRow label="个人令牌">
          <Input
            type="password"
            value={token}
            placeholder="粘贴管理员签发的令牌"
            onChange={(event) => setToken(event.target.value)}
          />
        </FormRow>
        <Button onClick={() => void connect()}>验证并进入</Button>
      </Panel>
    </>
  )
}
