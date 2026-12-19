<template>
  <footer class="app-footer">
    <span>飞花令 · 以诗会友 · 用户投稿由投稿者维护</span>
    <span>诗词数据来自 chinese-poetry，最近一次扩充题库来源：<a href="https://github.com/xu-520/Poetry-1" target="_blank" rel="noopener noreferrer">xu-520/Poetry-1</a>（GitHub，已去重合并）</span>
  </footer>
</template>

<style scoped>
.app-footer {
  display: flex;
  flex-direction: column;
  gap: 4px;
  line-height: 1.7;
}

.app-footer a {
  color: var(--gold);
  text-decoration: none;
}

.app-footer a:hover {
  text-decoration: underline;
}
</style>
