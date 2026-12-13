import * as React from 'react'

import { useWorkbench } from '@/store/workbench'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Empty, FormRow, Notice, Panel, Section } from '@/components/common/blocks'
import { ConfirmDialog } from '@/components/common/confirm-dialog'

export function DeliveryPage() {
  const detail = useWorkbench((s) => s.detail)
  const openDeliveryReview = useWorkbench((s) => s.openDeliveryReview)
  const deliveries = detail?.deliveries || []

  return (
    <>
      <Section title="交付与检查" subtitle="逐项检查与人的接受分开显示。" />
      {deliveries.map((item: any) => (
        <Panel key={item.delivery_id} title={`交付：${item.state}`} description={`编号 ${item.delivery_id}`}>
          {(item.checks || []).map((check: any, index: number) => (
            <div key={index} className="rounded-lg border border-border px-4 py-2.5 text-sm">
              {check.criterion_id}：{check.verdict} {check.detail || ''}
            </div>
          ))}
          <Button onClick={() => void openDeliveryReview(item.delivery_id)}>核对并验收</Button>
        </Panel>
      ))}
      {!deliveries.length ? <Empty message="尚无交付记录。" /> : null}
    </>
  )
}

export function DeliveryReviewPage() {
  const identity = useWorkbench((s) => s.identity)
  const detail = useWorkbench((s) => s.detail)
  const acceptDelivery = useWorkbench((s) => s.acceptDelivery)
  const [note, setNote] = React.useState('')
  const [confirming, setConfirming] = React.useState<'full' | 'limited' | null>(null)
  const item = detail?.delivery
  const canRun = (identity?.scopes || []).includes('run')
  const hasUnknown = (item?.checks || []).some(
    (check: any) => check.verdict !== '通过' && check.verdict !== 'passed',
  )

  if (!item) {
    return (
      <>
        <Section title="交付验收" subtitle="要求、检查、产物和人的接受分别核对。" />
        <Empty message="没有取到交付内容。" />
      </>
    )
  }

  return (
    <>
      <Section title="交付验收" subtitle="要求、检查、产物和人的接受分别核对。" />
      <Panel title="要求">
        {(item.requirements || []).map((text: string, index: number) => (
          <div key={index} className="rounded-lg border border-border px-4 py-2.5 text-sm">
            {text}
          </div>
        ))}
      </Panel>
      <Panel title="检查结论">
        {(item.checks || []).map((check: any, index: number) => (
          <div key={index} className="rounded-lg border border-border px-4 py-2.5 text-sm">
            {check.criterion_id}：{check.verdict} · {check.detail || ''}
          </div>
        ))}
      </Panel>
      <Panel title="实际产物">
        {(item.artifacts || []).map((artifact: any, index: number) => (
          <div key={index} className="rounded-lg border border-border px-4 py-2.5 text-sm">
            {artifact.name} · {artifact.size_bytes} 字节
          </div>
        ))}
      </Panel>

      {detail.acceptance ? (
        <Panel
          title="人的接受"
          description={`${detail.acceptance.decision} · ${detail.acceptance.actor} · ${detail.acceptance.note || '无附加说明'}`}
        />
      ) : !canRun ? (
        <Notice message="当前身份只有查看权限，不能接受交付。" />
      ) : (
        <>
          {hasUnknown ? (
            <Notice message="存在未通过、未知或过期检查。若仍接受，必须明确限制或理由。" />
          ) : null}
          <FormRow label="限制或理由">
            <Input value={note} onChange={(event) => setNote(event.target.value)} />
          </FormRow>
          <div className="flex flex-wrap gap-2">
            <Button
              onClick={() => {
                if (hasUnknown) {
                  useWorkbench.setState({
                    error: '当前检查未全部通过，只能选择“有限制地接受”并填写说明。',
                  })
                  return
                }
                setConfirming('full')
              }}
            >
              接受交付
            </Button>
            <Button
              variant="outline"
              onClick={() => {
                if (!note.trim()) {
                  useWorkbench.setState({ error: '请填写限制或理由。' })
                  return
                }
                setConfirming('limited')
              }}
            >
              有限制地接受
            </Button>
          </div>
        </>
      )}

      <ConfirmDialog
        open={confirming === 'full'}
        title="确认接受这一版交付？"
        description="后台将再次核对实际产物。"
        confirmLabel="确认接受"
        onCancel={() => setConfirming(null)}
        onConfirm={() => {
          setConfirming(null)
          void acceptDelivery({
            deliveryId: item.delivery_id,
            expectedTaskVersion: detail.task_version,
            acceptWithLimits: false,
            note,
          })
        }}
      />
      <ConfirmDialog
        open={confirming === 'limited'}
        title="确认有限制地接受这一版交付？"
        description="原检查结论不会改变。"
        confirmLabel="确认有限制地接受"
        onCancel={() => setConfirming(null)}
        onConfirm={() => {
          setConfirming(null)
          void acceptDelivery({
            deliveryId: item.delivery_id,
            expectedTaskVersion: detail.task_version,
            acceptWithLimits: true,
            note: note.trim(),
          })
        }}
      />
    </>
  )
}
