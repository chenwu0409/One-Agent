import * as React from 'react'

import { useWorkbench } from '@/store/workbench'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { Empty, FormRow, Notice, Panel, Section } from '@/components/common/blocks'

interface ProviderDraft {
  baseUrl: string
  apiKey: string
}

export function SettingsPage() {
  const catalog = useWorkbench((s) => s.catalog)
  const settings = useWorkbench((s) => s.settings)
  const testProvider = useWorkbench((s) => s.testProvider)
  const saveCredential = useWorkbench((s) => s.saveCredential)
  const clearCredential = useWorkbench((s) => s.clearCredential)
  const testModel = useWorkbench((s) => s.testModel)
  const registerModel = useWorkbench((s) => s.registerModel)

  const providers = catalog?.providers || []
  const options = providers.length
    ? providers.map((provider) => ({ key: provider.key, label: provider.label || provider.key }))
    : [{ key: 'custom', label: '自定义（任意 OpenAI 兼容服务）' }]

  const [providerKey, setProviderKey] = React.useState(settings.providerKey || options[0].key)
  const [drafts, setDrafts] = React.useState<Record<string, ProviderDraft>>({})
  const [modelProviderKey, setModelProviderKey] = React.useState(settings.modelProviderKey || options[0].key)
  const [modelName, setModelName] = React.useState(settings.modelName || '')

  React.useEffect(() => {
    if (!options.some((option) => option.key === providerKey)) setProviderKey(options[0].key)
  }, [options, providerKey])

  const provider = providers.find((item) => item.key === providerKey)
  const draft = drafts[providerKey] || { baseUrl: provider?.credential?.base_url || provider?.default_base_url || '', apiKey: '' }
  const setDraft = (patch: Partial<ProviderDraft>) =>
    setDrafts((current) => ({ ...current, [providerKey]: { ...draft, ...patch } }))

  const credential = provider?.credential || {}
  const credentialLine = credential.has_key
    ? `已配置接入信息（${credential.masked_key || '密钥已存'}）· 地址 ${credential.base_url || '未填'}`
    : '还没配置接入信息'

  const modelOptions = options.filter((option) => {
    const found = providers.find((item) => item.key === option.key)
    return found ? found.credential?.has_key || found.local : option.key === 'custom'
  })
  const effectiveModelOptions = modelOptions.length ? modelOptions : options

  return (
    <>
      <Section
        title="设置"
        subtitle="两处分开配：先配好服务来源（地址 + 密钥），再在来源下面添加模型。密钥默认只存在后台内存里。"
      />

      {/* ---------------------------------------------------------- 服务来源位 */}
      <Panel
        title="服务来源"
        description="一个来源 = 一个服务地址 + 一套密钥。配好之后，下面的模型位就只填模型名。"
      >
        <FormRow label="服务来源">
          <Select
            value={providerKey}
            onChange={(event) => {
              setProviderKey(event.target.value)
              useWorkbench.setState({ settings: { ...settings, providerTest: null } })
            }}
          >
            {options.map((option) => (
              <option key={option.key} value={option.key}>
                {option.label}
              </option>
            ))}
          </Select>
        </FormRow>
        <div className="text-[13px] text-muted-foreground">{credentialLine}</div>
        <FormRow label="服务地址">
          <Input
            value={draft.baseUrl}
            placeholder="例如 https://api.example.com/v1"
            onChange={(event) => setDraft({ baseUrl: event.target.value })}
          />
        </FormRow>
        <FormRow label="API Key">
          <Input
            type="password"
            value={draft.apiKey}
            placeholder="留空表示沿用已配置的密钥"
            onChange={(event) => setDraft({ apiKey: event.target.value })}
          />
        </FormRow>
        <div className="flex flex-wrap gap-2">
          <Button
            variant="outline"
            onClick={() =>
              void testProvider({
                provider: providerKey,
                base_url: draft.baseUrl.trim() || null,
                api_key: draft.apiKey.trim() || null,
              })
            }
          >
            测试连通性（不保存）
          </Button>
          <Button
            onClick={() =>
              void saveCredential({
                provider: providerKey,
                base_url: draft.baseUrl.trim() || null,
                api_key: draft.apiKey.trim() || null,
              })
            }
          >
            保存接入信息
          </Button>
          <Button
            variant="outline"
            className="text-destructive"
            onClick={() => void clearCredential(providerKey)}
          >
            清除接入信息
          </Button>
        </div>
        {settings.providerTest ? (
          settings.providerTest.saved ? (
            <Notice message={`接入信息已保存：${settings.providerTest.saved.masked_key || '密钥已存'}`} />
          ) : settings.providerTest.ok ? (
            <Notice
              message={`连通正常（${settings.providerTest.latency_ms || 0} 毫秒）${
                settings.providerTest.models?.length
                  ? `· 这个来源下有 ${settings.providerTest.models.length} 个模型`
                  : ''
              }`}
            />
          ) : (
            <Notice message={settings.providerTest.error || '不通'} bad />
          )
        ) : null}
      </Panel>

      {/* ---------------------------------------------------------- 模型位 */}
      <Panel
        title="添加模型"
        description="在已经配好的来源下面添加模型。这里只填模型名，地址和密钥用上面配好的那份。"
      >
        <FormRow label="挂在哪个来源下">
          <Select
            value={modelProviderKey}
            onChange={(event) => {
              setModelProviderKey(event.target.value)
              useWorkbench.setState({ settings: { ...settings, modelTest: null } })
            }}
          >
            {effectiveModelOptions.map((option) => (
              <option key={option.key} value={option.key}>
                {option.label}
              </option>
            ))}
          </Select>
        </FormRow>
        <FormRow label="模型名">
          <Input
            value={modelName}
            placeholder="例如 gpt-4o-mini"
            onChange={(event) => setModelName(event.target.value)}
          />
        </FormRow>
        <div className="flex flex-wrap gap-2">
          <Button
            variant="outline"
            onClick={() => {
              if (!modelName.trim()) {
                useWorkbench.setState({ error: '请先填模型名' })
                return
              }
              void testModel({ provider: modelProviderKey, model: modelName.trim() })
            }}
          >
            测试这个模型
          </Button>
          <Button
            onClick={() => {
              if (!modelName.trim()) {
                useWorkbench.setState({ error: '请先填模型名' })
                return
              }
              void registerModel({ provider: modelProviderKey, model: modelName.trim() })
            }}
          >
            加入模型列表
          </Button>
        </div>
        {settings.modelTest ? (
          settings.modelTest.ok ? (
            <Notice
              message={
                settings.modelTest.reply
                  ? `${settings.modelTest.reply}（${settings.modelTest.latency_ms || 0} 毫秒）`
                  : '连通'
              }
            />
          ) : (
            <Notice message={settings.modelTest.error || '不通'} bad />
          )
        ) : null}
      </Panel>

      {/* ---------------------------------------------------------- 目录 */}
      <Panel title="可用模型" description="对话输入框下方选的就是这里列出来的模型。">
        {!providers.length ? <Empty message="还没取到模型目录。" /> : null}
        {providers.map((item) => {
          const itemCredential = item.credential || {}
          const models = (item.models || [])
            .map((modelItem) => `${modelItem.name || modelItem.model}（${modelItem.key}）`)
            .join('、')
          return (
            <div key={item.key} className="mb-2.5 rounded-lg border border-border px-4 py-3">
              <strong className="block text-[15px] font-semibold">{item.label || item.key}</strong>
              <div className="text-[13px] text-muted-foreground">
                接入信息：{itemCredential.has_key ? itemCredential.masked_key || '已配置' : '未配置'}
              </div>
              <div className="text-[13px] text-muted-foreground">{models || '暂无模型'}</div>
            </div>
          )
        })}
      </Panel>
      <Notice message="密钥默认只留在后台内存里，后台一退出就没了；界面只显示掩码。" />
    </>
  )
}
