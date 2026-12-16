import { computed, ref } from 'vue'

// 以服务器时间为准：offset = server_time_ms - client_time_ms
export const serverOffsetMs = ref(0)
export const clientNowMs = ref(Date.now())
let timer = null

export function startServerClock() {
  if (timer) return
  timer = setInterval(() => {
    clientNowMs.value = Date.now()
  }, 200)
}

export function stopServerClock() {
  if (timer) {
    clearInterval(timer)
    timer = null
  }
}

export function syncServerTime(serverTimeMs) {
  if (typeof serverTimeMs === 'number' && serverTimeMs > 0) {
    serverOffsetMs.value = serverTimeMs - Date.now()
    clientNowMs.value = Date.now()
  }
}

export function useCountdown(deadlineMsRef) {
  const remainingMs = computed(() => {
    const deadline = deadlineMsRef.value || 0
    if (!deadline) return 0
    return Math.max(0, deadline - (clientNowMs.value + serverOffsetMs.value))
  })
  const remainingSeconds = computed(() => Math.ceil(remainingMs.value / 1000))
  const isWarning = computed(() => remainingMs.value > 0 && remainingMs.value < 10000)
  const isExpired = computed(() => !!deadlineMsRef.value && remainingMs.value <= 0)
  return { remainingMs, remainingSeconds, isWarning, isExpired }
}
