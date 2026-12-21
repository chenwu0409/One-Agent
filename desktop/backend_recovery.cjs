// 后台崩溃后的自动拉起（契约 v67 第六十七节）。
//
// 为什么单独拆一个文件：这个逻辑是**纯流程**（重试几次、隔多久、成功/失败怎么报），
// 不依赖 Electron，也就不必为了验它去起一整个窗口。
// 主进程（main.cjs）只负责"怎么把后台拉起来"和"怎么把状态告诉界面"，
// 重试的节奏与上限在这里，单元测试也在这里。

/**
 * 按有界的节奏重试拉起后台。
 *
 * @param {object} options
 * @param {number} options.attempts      最多试几次
 * @param {number[]} options.delays       每次试之前等多久（毫秒）
 * @param {() => Promise<any>} options.start   拉起后台；失败就抛错
 * @param {() => boolean} [options.shouldStop]  该不该停（退出应用时为真）
 * @param {(state: {state: string, attempt: number, error?: any}) => void} [options.onAttempt]
 * @returns {Promise<{ok: boolean, value?: any, error?: any, stopped?: boolean, attempts: number}>}
 */
async function recoverBackend({
  attempts,
  delays,
  start,
  shouldStop,
  onAttempt,
}) {
  let lastError = null
  const total = Math.max(1, Number(attempts) || 1)
  const waits = Array.isArray(delays) && delays.length ? delays : [0]
  for (let attempt = 1; attempt <= total; attempt += 1) {
    const wait = Number(waits[attempt - 1] ?? waits[waits.length - 1]) || 0
    if (wait > 0) await new Promise((resolve) => setTimeout(resolve, wait))
    if (typeof shouldStop === 'function' && shouldStop()) {
      return {ok: false, stopped: true, attempts: attempt - 1}
    }
    try {
      const value = await start()
      if (typeof onAttempt === 'function') onAttempt({state: 'restarted', attempt})
      return {ok: true, value, attempts: attempt}
    } catch (error) {
      lastError = error
      if (typeof onAttempt === 'function') onAttempt({state: 'retry', attempt, error})
    }
  }
  return {ok: false, error: lastError, attempts: total}
}

module.exports = {recoverBackend}
