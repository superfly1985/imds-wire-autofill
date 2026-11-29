/** 状态/进度的展示映射:Tag 类型与文案 key。 */

export type TagType = 'success' | 'error' | 'info' | 'warning' | 'default'

export function statusTagType(statusStd: string): TagType {
  switch (statusStd) {
    case 'accepted':
      return 'success'
    case 'rejected':
      return 'error'
    case 'processing':
      return 'info'
    case 'browsed':
      return 'warning'
    case 'unbrowsed':
    case 'cancelled':
    case 'draft':
    default:
      return 'default'
  }
}

export function statusLabelKey(statusStd: string): string {
  if (!statusStd) return 'status.none'
  return `status.${statusStd}`
}

export function progressTagType(state: string): TagType {
  switch (state) {
    case '已接受':
      return 'success'
    case '被拒':
      return 'error'
    case '进行中':
      return 'info'
    case '待检查':
    case '已提交':
      return 'warning'
    default:
      return 'default'
  }
}

export function progressLabelKey(state: string): string {
  switch (state) {
    case '进行中':
      return 'progress.inProgress'
    case '待检查':
      return 'progress.toCheck'
    case '已提交':
      return 'progress.submitted'
    case '已接受':
      return 'progress.accepted'
    case '被拒':
      return 'progress.rejected'
    default:
      return 'progress.notStarted'
  }
}

export const PROGRESS_STATES = ['未开始', '进行中', '待检查', '已提交', '已接受', '被拒']
export const STATUS_STDS = ['accepted', 'rejected', 'processing', 'unbrowsed', 'browsed', 'cancelled', 'draft']
