import * as React from 'react'

import { mdToHtml } from '@/lib/markdown'

/**
 * 最后一条模型回复按节奏铺出来（OpenCode 的做法：服务端推整段快照，客户端自己揭示）。
 * 铺完的那一段换成 Markdown 排版：写的过程是纯文字，写完才是排好版的正文。
 */
export function RevealText({ text, onDone }: { text: string; onDone?: () => void }) {
  const [shown, setShown] = React.useState('')
  const doneRef = React.useRef(onDone)
  doneRef.current = onDone

  React.useEffect(() => {
    const step = Math.max(24, Math.ceil(text.length / 60))
    let shownLength = 0
    let timer: number | undefined
    const tick = () => {
      shownLength = Math.min(text.length, shownLength + step)
      setShown(text.slice(0, shownLength))
      if (shownLength < text.length) {
        timer = window.setTimeout(tick, 16)
      } else {
        doneRef.current?.()
      }
    }
    setShown('')
    tick()
    return () => {
      if (timer) window.clearTimeout(timer)
    }
  }, [text])

  if (shown.length >= text.length) {
    return (
      <div
        data-testid="message-body"
        className="mdbody"
        dangerouslySetInnerHTML={{ __html: mdToHtml(text) }}
      />
    )
  }
  return <div className="whitespace-pre-wrap">{shown}</div>
}
