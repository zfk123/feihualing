<template>
  <span
    class="user-avatar"
    :class="{ custom: showImage }"
    :style="rootStyle"
    :title="label"
    :aria-label="label"
    role="img"
  >
    <img v-if="showImage" :src="user.avatar_url" alt="" class="avatar-img" @error="onImageError" />
    <span v-else class="avatar-initial poem-text" aria-hidden="true">{{ initial }}</span>
  </span>
</template>

<script setup>
import { computed, ref, watch } from 'vue'

const props = defineProps({
  user: { type: Object, default: null },
  size: { type: Number, default: 36 },
})

// 默认头像：用户名首字 + 按用户名稳定生成的古典色。
// 不上传自定义头像（或点击「恢复默认头像」）时使用。
const PALETTE = [
  ['#b9543f', '#8f2f20'],
  ['#5b7c5a', '#3f5d45'],
  ['#a07a3d', '#7d5c29'],
  ['#5a6f8a', '#3f536b'],
  ['#7c5d86', '#5c4365'],
  ['#9c6b4b', '#75492f'],
]

const imageFailed = ref(false)
watch(
  () => props.user?.avatar_url,
  () => {
    imageFailed.value = false
  },
)

const username = computed(() => String(props.user?.username || '诗').trim() || '诗')
const showImage = computed(() => !!props.user?.avatar_url && !imageFailed.value)
const initial = computed(() => username.value.charAt(0).toUpperCase())
const label = computed(() => `${username.value}的头像`)
const background = computed(() => {
  let hash = 0
  for (const ch of username.value) {
    hash = (hash * 31 + ch.codePointAt(0)) | 0
  }
  const pair = PALETTE[Math.abs(hash) % PALETTE.length]
  return `linear-gradient(155deg, ${pair[0]}, ${pair[1]})`
})
const rootStyle = computed(() => ({
  width: `${props.size}px`,
  height: `${props.size}px`,
  fontSize: `${Math.max(11, Math.round(props.size * 0.42))}px`,
  background: showImage.value ? '#f1e9d8' : background.value,
}))

function onImageError() {
  imageFailed.value = true
}
</script>

<style scoped>
.user-avatar {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  border-radius: 50%;
  overflow: hidden;
  color: #fff;
  font-weight: 700;
  line-height: 1;
  box-shadow: 0 0 0 1px rgba(60, 45, 20, 0.12), 0 2px 6px rgba(60, 45, 20, 0.12);
  user-select: none;
}

.user-avatar.custom {
  background: var(--paper-deep);
}

.avatar-img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}

.avatar-initial {
  letter-spacing: 0;
}
</style>
