import { clsx, type ClassValue } from 'clsx'
import { twMerge } from 'tailwind-merge'

/** 合并 class 名：后面的 Tailwind 工具类覆盖前面的（跟 Orca 同一套做法）。 */
export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}
