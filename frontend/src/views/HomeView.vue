<template>
  <div class="page home-page">
    <section class="hero panel">
      <div class="hero-main">
        <p class="hero-eyebrow">飞花雅令 · 以诗会友</p>
        <h2 class="hero-title poem-text">你好，{{ auth.username }}</h2>
        <p class="hero-sub">
          飞花令，古人行酒令的诗词雅戏。系统定令字与先手，双方轮流吟出含令字的真实诗句。
        </p>
        <p class="hero-quote poem-text">“春城无处不飞花，寒食东风御柳斜。”</p>
      </div>
      <div class="hero-side" aria-hidden="true">
        <div class="seal-stack">
          <span class="keyword-seal hero-seal">飞</span>
          <span class="keyword-seal hero-seal ghost">花</span>
          <span class="keyword-seal hero-seal ghost">令</span>
        </div>
      </div>
    </section>

    <section aria-labelledby="entries-title">
      <h3 id="entries-title" class="section-title">功能入口</h3>
      <div class="entry-grid">
        <router-link to="/rooms/create?mode=bot" class="entry-card panel bot-entry">
          <span class="entry-icon"><el-icon><Cpu /></el-icon></span>
          <h3>人机对战</h3>
          <el-icon class="entry-arrow"><ArrowRight /></el-icon>
        </router-link>
        <router-link to="/rooms/create" class="entry-card panel create-entry">
          <span class="entry-icon"><el-icon><Plus /></el-icon></span>
          <h3>创建房间</h3>
          <el-icon class="entry-arrow"><ArrowRight /></el-icon>
        </router-link>
        <router-link to="/poems/mine" class="entry-card panel my-poems-entry">
          <span class="entry-icon"><el-icon><DocumentAdd /></el-icon></span>
          <h3>添加诗词</h3>
          <el-icon class="entry-arrow"><ArrowRight /></el-icon>
        </router-link>
      </div>
    </section>

    <section class="rules panel">
      <h3 class="section-title">玩法要点</h3>
      <ul class="rule-list">
        <li>每局随机确定令字与先手，也可自定义令字。</li>
        <li>提交须为诗词库中的真实诗句，包含令字且本局未用过。</li>
        <li>可提交单句或同一作品中的连续几句，标点、空格自动规范化。</li>
        <li>错句、不含令字、重复、超时或放弃均判负。</li>
        <li>判定与倒计时以服务器为准，每回合重新计时。</li>
      </ul>
    </section>
  </div>
</template>

<script setup>
import { ArrowRight, Cpu, DocumentAdd, Plus } from '@element-plus/icons-vue'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
</script>

<style scoped>
.home-page {
  max-width: 1140px;
}

.hero {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 24px;
  margin-bottom: 26px;
  padding: 32px 34px;
  overflow: hidden;
  background:
    radial-gradient(circle at 88% 18%, rgba(159, 58, 43, 0.08), transparent 42%),
    linear-gradient(140deg, #fffdf6 0%, #faf4e5 100%);
  border-color: var(--line-strong);
}

.hero::after {
  content: "";
  position: absolute;
  inset: auto 0 0 0;
  height: 3px;
  background: linear-gradient(90deg, var(--accent), var(--gold-soft), transparent 78%);
  opacity: 0.75;
}

.hero-main {
  position: relative;
  z-index: 1;
  min-width: 0;
  max-width: 700px;
}

.hero-eyebrow {
  margin: 0 0 8px;
  color: var(--gold);
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.22em;
}

.hero-title {
  font-size: clamp(25px, 3vw, 32px);
  margin: 0 0 12px;
  letter-spacing: 0.08em;
  color: var(--ink);
}

.hero-sub {
  margin: 0;
  color: var(--ink-soft);
  line-height: 1.85;
  font-size: 14.5px;
}

.hero-quote {
  margin: 18px 0 0;
  color: var(--ink-faint);
  font-size: 13px;
  letter-spacing: 0.12em;
}

.hero-side {
  flex-shrink: 0;
  padding-right: 8px;
}

.seal-stack {
  display: flex;
  align-items: center;
  gap: 0;
}

.hero-seal {
  width: 68px;
  height: 68px;
  font-size: 36px;
  border-radius: 13px;
  transform: rotate(-4deg);
  box-shadow: 0 6px 16px rgba(90, 40, 20, 0.2);
}

.hero-seal.ghost {
  margin-left: -14px;
  background: var(--card);
  color: var(--accent);
  border: 1.5px solid rgba(159, 58, 43, 0.4);
  box-shadow: 0 4px 10px rgba(90, 40, 20, 0.1);
  transform: rotate(3deg) translateY(6px);
}

.entry-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
  margin-bottom: 24px;
}

.entry-card {
  position: relative;
  display: flex;
  align-items: center;
  gap: 15px;
  min-height: 104px;
  padding: 22px 22px;
  color: inherit;
  border-radius: var(--radius-md);
  overflow: hidden;
  transition: transform 0.18s ease, box-shadow 0.18s ease, border-color 0.18s ease;
}

.entry-card::before {
  content: "";
  position: absolute;
  inset: auto -24px -34px auto;
  width: 120px;
  height: 120px;
  border-radius: 50%;
  background: radial-gradient(circle, rgba(199, 168, 109, 0.14), transparent 68%);
  pointer-events: none;
}

.entry-card::after {
  content: "";
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  height: 3px;
  background: linear-gradient(90deg, var(--accent-soft), var(--gold-soft), transparent);
  opacity: 0;
  transition: opacity 0.18s ease;
}

.entry-card:hover {
  transform: translateY(-3px);
  border-color: var(--gold-soft);
  box-shadow: var(--shadow-md);
}

.entry-card:hover::after {
  opacity: 0.9;
}

.entry-card:hover .entry-arrow {
  opacity: 1;
  transform: translateX(3px);
}

.entry-icon {
  width: 48px;
  height: 48px;
  border-radius: 13px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 23px;
  flex-shrink: 0;
  background: var(--gold-wash);
  color: var(--gold);
  border: 1px solid rgba(150, 117, 59, 0.18);
}

.create-entry .entry-icon {
  background: #f5ede0;
  color: #995c2c;
}

.my-poems-entry .entry-icon {
  background: var(--accent-wash);
  color: var(--accent);
}

.bot-entry {
  border-color: rgba(159, 58, 43, 0.38);
  background: linear-gradient(155deg, #fffdf7 0%, #fbf1e8 100%);
}

.bot-entry .entry-icon {
  background: linear-gradient(150deg, #b9543f, var(--accent));
  color: #fff;
  border-color: transparent;
  box-shadow: 0 4px 10px rgba(159, 58, 43, 0.25);
}

.entry-arrow {
  margin-left: auto;
  font-size: 16px;
  color: var(--ink-faint);
  opacity: 0.5;
  flex-shrink: 0;
  transition: opacity 0.18s ease, transform 0.18s ease;
}

.entry-card h3 {
  margin: 0;
  flex: 1;
  min-width: 0;
  font-family: var(--serif);
  font-size: 20px;
  letter-spacing: 0.08em;
  color: var(--ink);
}

.rules {
  padding: 22px 26px;
}

.rule-list {
  margin: 0;
  padding: 0;
  list-style: none;
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px 26px;
  color: var(--ink-soft);
  font-size: 14px;
  line-height: 1.8;
}

.rule-list li {
  position: relative;
  padding-left: 16px;
}

.rule-list li::before {
  content: "";
  position: absolute;
  left: 1px;
  top: 0.72em;
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--gold-soft);
}

@media (max-width: 760px) {
  .hero {
    padding: 22px 20px;
    flex-direction: column;
    align-items: flex-start;
  }

  .hero-side {
    display: none;
  }

  .entry-grid {
    grid-template-columns: 1fr;
    gap: 12px;
  }

  .entry-card {
    min-height: 88px;
    padding: 16px 18px;
  }

  .entry-icon {
    width: 42px;
    height: 42px;
    font-size: 20px;
  }

  .rule-list {
    grid-template-columns: 1fr;
  }
}
</style>
