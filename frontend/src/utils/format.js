export const ROOM_STATUS_LABELS = {
  WAITING: '等待中',
  PLAYING: '进行中',
  FINISHED: '已结束',
  CLOSED: '已关闭',
}

export const END_REASON_LABELS = {
  TIMEOUT: '超时判负',
  RESIGNED: '主动放弃',
  INVALID_POEM: '诗句不存在',
  DUPLICATE_POEM: '重复诗句',
  MISSING_KEYWORD: '不含令字',
  PLAYER_DISCONNECTED: '断线判负',
  NORMAL: '正常结束',
}

export const MISTAKE_TYPE_LABELS = {
  POEM_NOT_FOUND: '诗句不存在',
  KEYWORD_MISSING: '不含令字',
  DUPLICATE: '重复诗句',
}

export const VERIFICATION_LABELS = {
  UNVERIFIED: '未核验',
  VERIFIED: '已核验',
  DISPUTED: '存在争议',
  REJECTED: '不予采用',
}

export const VERIFICATION_TAG_TYPES = {
  UNVERIFIED: 'info',
  VERIFIED: 'success',
  DISPUTED: 'warning',
  REJECTED: 'danger',
}

export const BOT_DIFFICULTY_LABELS = {
  EASY: '简单',
  NORMAL: '普通',
  HARD: '困难',
}

export const ROOM_STATUS_TAG_TYPES = {
  WAITING: 'success',
  PLAYING: 'warning',
  FINISHED: 'info',
  CLOSED: 'danger',
}

export function formatTime(iso) {
  if (!iso) return '-'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  const pad = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
}

export function formatDuration(seconds) {
  if (seconds === null || seconds === undefined) return '-'
  const s = Math.max(0, Math.round(seconds))
  const m = Math.floor(s / 60)
  const rest = s % 60
  if (m > 0) return `${m} 分 ${rest} 秒`
  return `${rest} 秒`
}
