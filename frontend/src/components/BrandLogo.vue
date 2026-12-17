<template>
  <span class="brand-lockup">
    <img :src="logoUrl" alt="" class="brand-mark" aria-hidden="true" />
    <span class="brand-wordmark poem-text">飞花令</span>
  </span>
</template>

<script setup>
import logoUrl from '@/assets/logo.svg'
</script>

<style scoped>
.brand-lockup {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  line-height: 1;
}

.brand-mark {
  width: 38px;
  height: 38px;
  display: block;
  flex-shrink: 0;
  filter: drop-shadow(0 2px 4px rgba(0, 0, 0, 0.28));
}

.brand-wordmark {
  font-family: var(--serif);
  font-size: 25px;
  font-weight: 700;
  letter-spacing: 0.16em;
  color: #f7edd5;
}

@media (max-width: 900px) {
  .brand-mark {
    width: 33px;
    height: 33px;
  }

  .brand-wordmark {
    font-size: 21px;
  }
}

@media (max-width: 480px) {
  .brand-lockup {
    gap: 8px;
  }

  .brand-mark {
    width: 30px;
    height: 30px;
  }

  .brand-wordmark {
    font-size: 19px;
    letter-spacing: 0.12em;
  }
}
</style>
