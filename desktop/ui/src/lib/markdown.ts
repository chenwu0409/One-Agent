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

function safeUrl(url: string) {
  const trimmed = String(url).trim()
  return /^(https?:\/\/|mailto:)/i.test(trimmed) ? trimmed : ''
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
    return href ? '<a href="' + href + '" target="_blank" rel="noreferrer">' + label + '</a>' : label
  })
  work = work.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
  work = work.replace(/__([^_]+)__/g, '<strong>$1</strong>')
  work = work.replace(/(^|[^*\w])\*([^*\n]+)\*/g, '$1<em>$2</em>')
  work = work.replace(/~~([^~]+)~~/g, '<del>$1</del>')
  work = work.replace(/@@CODE(\d+)@@/g, (_match, index: string) => '<code>' + escapeHtml(codes[Number(index)]) + '</code>')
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
