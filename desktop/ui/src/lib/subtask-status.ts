/**
 * 子 Agent 的**状态口径**（契约 v65 第六十四节）。
 *
 * 后台给的状态只有两大类：
 * - **还在跑**：running（进行中）、timeout（还在跑）；
 * - **收工了**：done（已完成）、blocked（已卡住）、failed（失败）、merged（已并入）。
 *
 * - **没有回音**：`abandoned`（契约 v66 第六十五节）——派出去过，
 *   但查不到它还在跑（服务重启后后台执行就没了），也算**没干完**，
 *   但它是终态，不再显示「进行中」。
 *
 * 所有者 2026-12-20 的要求：
 * 「已完成的子Agent 不应该还停留在用户输入框左上角」
 * → 收工了的那一类，**不进输入框左上角**；
 * 它们的去向是左栏会话清单里的子项（契约 v64 第六十三节），不是消失。
 */
export const LIVE_SUBTASK_STATUSES = new Set([
  'running',
  'timeout',
  'starting',
  'pending',
  'queued',
  'in_progress',
])

/** 这个子 Agent 还有没有干完（还在跑 = 没干完）。 */
export function isLiveSubtaskStatus(status: unknown): boolean {
  return LIVE_SUBTASK_STATUSES.has(String(status || '').trim().toLowerCase())
}
