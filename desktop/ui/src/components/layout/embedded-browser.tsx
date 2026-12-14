import * as React from 'react'

/**
 * 内置浏览器：Electron 的 `<webview>` 标签（契约 v30 第 30.5 节）。
 *
 * **为什么要有它**：回复里点一个公开网址，主人想看的多半是"这页长什么样"，
 * 而不是一坨抽出来的纯文字。纯文字那版还在（切到「文字」那一页），
 * 但默认给的是真的网页。
 *
 * **安全口径**：
 * 1. 开之前先问主进程"这个网址能不能开"（只 http/https、只公开地址，
 *    本机与内网不放进来）——主进程那道闸在 `main.cjs` 里。
 * 2. webview 自己**不带 preload、不带 node 权限**：它只是渲染网页，
 *    碰不到工作台的任何能力。
 * 3. 不允许它开新窗口（`allowpopups=false`）。
 */
export function EmbeddedBrowser({ src, className }: { src: string; className?: string }) {
  return React.createElement('webview' as any, {
    src,
    className,
    'data-testid': 'embedded-browser',
    webpreferences: 'nodeIntegration=false, contextIsolation=true, sandbox=true',
    allowpopups: 'false',
  })
}
