// 把模型回复里的 Markdown 渲染成看得懂的排版（粗体、表格、列表、代码块）。
//
// 规矩（不能破）：先把原文当**纯文本**转义，再按我们自己认得的记号拼 HTML。
// 原文里任何 HTML 一律当文字显示，不会被执行；链接只认 http/https/mailto。
//
// 为什么自己写而不引第三方库：桌面工作台的页面安全策略只允许同目录脚本，
// 离线环境也不该依赖网络；模型回复里用到的记号就这几种，够用就行。

const ESCAPES: Record<string, string> = {
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#39;',
}

function escapeHtml(text: string) {
  return String(text).replace(/[&<>"']/g, (ch) => ESCAPES[ch])
}

// 链接只认 http/https/mailto。
function safeUrl(url: string) {
  const trimmed = String(url).trim()
  return /^(https?:\/\/|mailto:)/i.test(trimmed) ? trimmed : ''
}

// --------------------------------------------------------------------------
// 链接与路径：点了能在**右侧面板**里看内容（契约 v29 第 29.3 节）
// --------------------------------------------------------------------------

// 能当"文件"看的后缀：这些才做成可点的路径。
const FILE_EXTENSIONS = 'md|txt|py|js|ts|tsx|jsx|json|ya?ml|toml|ini|cfg|csv|html?|docx?|pptx?|xlsx?|pdf|log|sql|sh|bat|ps1'

// 是不是一个能打开的本地文件路径（相对路径或绝对路径都行）。
function isFilePath(value: string) {
  const text = String(value || '')
  if (!text) return false
  return new RegExp(`\\.(?:${FILE_EXTENSIONS})$`, 'i').test(text)
}

// 已经是链接的那一段不再处理（免得套两层链接）。
function outsideAnchors(html: string, fn: (part: string) => string): string {
  return html
    .split(/(<a [^>]*>[\s\S]*?<\/a>)/)
    .map((part) => (part.startsWith('<a ') ? part : fn(part)))
    .join('')
}

// 正文里裸写的网址：做成可点的链接，点开在右侧面板里看。
function linkifyUrls(part: string): string {
  return part.replace(/https?:\/\/[^\s"'<>，。；、！？：）】\]]+/g, (raw) => {
    const url = raw.replace(/[.,;:!?，。；：！？、]+$/, '')
    if (!url) return raw
    return `<a href="${url}" data-preview-url="${url}" rel="noreferrer">${url}</a>`
  })
}

// 正文里提到的文件路径：做成可点的路径，点开在右侧面板里看。
function linkifyPaths(part: string): string {
  const pattern = new RegExp(
    `[A-Za-z]:[\\\\/][^\\s"'<>，。；、！？：）】\\]]*?\\.(?:${FILE_EXTENSIONS})(?![\\w])`
    + `|(?:[\\w\\u4e00-\\u9fff.-]+[\\\\/])+[\\w\\u4e00-\\u9fff.-]*\\.(?:${FILE_EXTENSIONS})(?![\\w])`
    + `|[\\w\\u4e00-\\u9fff.-]+\\.(?:${FILE_EXTENSIONS})(?![\\w])`,
    'g',
  )
  return part.replace(pattern, (raw) => {
    const target = raw.replace(/[.,;:，。；：、]+$/, '')
    if (!target) return raw
    return `<a data-preview-path="${target}">${target}</a>`
  })
}

// 行内记号：代码片段 → 链接 → 粗体 → 斜体 → 删除线。
// 代码片段先摘出来占位，避免里面的星号被当成强调。
function inline(text: string) {
  const codes: string[] = []
  let work = String(text).replace(/`([^`]+)`/g, (_match, code: string) => {
    codes.push(code)
    return '@@CODE' + (codes.length - 1) + '@@'
  })
  work = escapeHtml(work)
  work = work.replace(/\[([^\]]*)\]\(([^)\s]+)\)/g, (_match, label: string, url: string) => {
    const href = safeUrl(url)
    // 只有 http/https 才进右侧面板；mailto 之类照旧交给系统。
    if (href) {
      const preview = /^https?:\/\//i.test(href) ? ` data-preview-url="${href}"` : ''
      return `<a href="${href}"${preview} rel="noreferrer">${label}</a>`
    }
    // 链接指向**本机的文件**（例如 Agent 回的 PDF 附件路径）：
    // 以前这里把它当普通文字丢掉，主人在正文里点不动——这就是
    // "点正文的 pdf 链接，右侧打不开"（契约 v33 第 33.5 条）。
    const local = escapeHtml(url)
    if (isFilePath(local)) return `<a data-preview-path="${local}">${label}</a>`
    return label
  })
  // 网址与路径做成可点的（点开在右侧面板里看）。
  work = outsideAnchors(work, linkifyUrls)
  work = outsideAnchors(work, linkifyPaths)
  work = work.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
  work = work.replace(/__([^_]+)__/g, '<strong>$1</strong>')
  work = work.replace(/(^|[^*\w])\*([^*\n]+)\*/g, '$1<em>$2</em>')
  work = work.replace(/~~([^~]+)~~/g, '<del>$1</del>')
  work = work.replace(/@@CODE(\d+)@@/g, (_match, index: string) => {
    const code = escapeHtml(codes[Number(index)])
    // 代码块里的**文件路径**也做成可点的：Agent 回路径时习惯加反引号，
    // 主人点不动就等于没给（契约 v33 第 33.5 条）。
    if (isFilePath(codes[Number(index)])) {
      return `<a data-preview-path="${code}"><code>${code}</code></a>`
    }
    return `<code>${code}</code>`
  })
  return work
}

function isTableDivider(line: string) {
  return /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(line) && line.includes('-')
}

function splitRow(line: string) {
  return line
    .replace(/^\s*\|/, '')
    .replace(/\|\s*$/, '')
    .split('|')
    .map((cell) => cell.trim())
}

function renderBlocks(text: string) {
  const lines = String(text).replace(/\r\n/g, '\n').split('\n')
  const out: string[] = []
  let index = 0
  while (index < lines.length) {
    const line = lines[index]
    // 代码块：原样保留，不解释里面的记号。
    if (/^\s*```/.test(line)) {
      const fence = line.trim()
      const buffer: string[] = []
      index += 1
      while (index < lines.length && !/^\s*```/.test(lines[index])) {
        buffer.push(lines[index])
        index += 1
      }
      index += 1
      const language = fence.slice(3).trim()
      out.push(
        '<pre class="mdcode"' +
          (language ? ' data-lang="' + escapeHtml(language) + '"' : '') +
          '><code>' +
          escapeHtml(buffer.join('\n')) +
          '</code></pre>',
      )
      continue
    }
    // 表格：上面是表头、下面是分隔行，才算表格。
    if (line.includes('|') && index + 1 < lines.length && isTableDivider(lines[index + 1])) {
      const header = splitRow(line)
      index += 2
      const rows: string[][] = []
      while (index < lines.length && lines[index].includes('|') && lines[index].trim()) {
        rows.push(splitRow(lines[index]))
        index += 1
      }
      let html = '<table class="mdtable"><thead><tr>'
      for (const cell of header) html += '<th>' + inline(cell) + '</th>'
      html += '</tr></thead><tbody>'
      for (const row of rows) {
        html += '<tr>'
        for (let cell = 0; cell < header.length; cell += 1) html += '<td>' + inline(row[cell] || '') + '</td>'
        html += '</tr>'
      }
      html += '</tbody></table>'
      out.push(html)
      continue
    }
    // 标题
    const heading = /^\s*(#{1,6})\s+(.*)$/.exec(line)
    if (heading) {
      const level = Math.min(6, heading[1].length + 2)
      out.push('<h' + level + ' class="mdh">' + inline(heading[2].trim()) + '</h' + level + '>')
      index += 1
      continue
    }
    // 分隔线
    if (/^\s*([-*_])\s*\1\s*\1[\s\-*_]*$/.test(line)) {
      out.push('<hr class="mdhr">')
      index += 1
      continue
    }
    // 引用
    if (/^\s*>\s?/.test(line)) {
      const buffer: string[] = []
      while (index < lines.length && /^\s*>\s?/.test(lines[index])) {
        buffer.push(lines[index].replace(/^\s*>\s?/, ''))
        index += 1
      }
      out.push('<blockquote class="mdquote">' + inline(buffer.join(' ')) + '</blockquote>')
      continue
    }
    // 列表：无序与有序都收成一块。
    const bullet = /^\s*([-*+])\s+(.*)$/.exec(line)
    const ordered = /^\s*(\d+)[.)]\s+(.*)$/.exec(line)
    if (bullet || ordered) {
      const tag = bullet ? 'ul' : 'ol'
      const items: string[] = []
      while (index < lines.length) {
        const item =
          tag === 'ul'
            ? /^\s*([-*+])\s+(.*)$/.exec(lines[index])
            : /^\s*(\d+)[.)]\s+(.*)$/.exec(lines[index])
        if (!item) break
        items.push('<li>' + inline(item[2]) + '</li>')
        index += 1
      }
      out.push('<' + tag + ' class="mdlist">' + items.join('') + '</' + tag + '>')
      continue
    }
    // 空行：段落结束
    if (!line.trim()) {
      index += 1
      continue
    }
    // 段落：连续几行并成一段，行内换行保留。
    const buffer: string[] = []
    while (
      index < lines.length &&
      lines[index].trim() &&
      !/^\s*(#{1,6})\s+/.test(lines[index]) &&
      !/^\s*```/.test(lines[index]) &&
      !/^\s*>\s?/.test(lines[index]) &&
      !/^\s*([-*+])\s+/.test(lines[index]) &&
      !/^\s*(\d+)[.)]\s+/.test(lines[index])
    ) {
      buffer.push(lines[index])
      index += 1
    }
    out.push('<p class="mdp">' + buffer.map(inline).join('<br>') + '</p>')
  }
  return out.join('\n')
}

export function mdToHtml(text: string | null | undefined) {
  if (text === null || text === undefined) return ''
  return renderBlocks(text)
}
