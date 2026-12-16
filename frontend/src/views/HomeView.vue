<template>
  <div class="page">
    <section class="hero panel">
      <div>
        <h2 class="hero-title poem-text">你好，{{ auth.username }}</h2>
        <p class="hero-sub">飞花令，源自古人行酒令时的诗词雅戏。系统随机定令字与先手，双方轮流吟出含令字的真实古诗词句——一句既出，满座皆惊。</p>
      </div>
      <div class="hero-seal keyword-seal">令</div>
    </section>

    <div class="entry-grid">
      <router-link to="/rooms/create?mode=bot" class="entry-card panel bot-entry">
        <div class="entry-icon">🤖</div>
        <h3>人机对战</h3>
        <p class="muted">创建房间后自动邀请一位风雅名号的机器人入座，随时开战</p>
      </router-link>
      <router-link to="/lobby" class="entry-card panel">
        <div class="entry-icon">🏮</div>
        <h3>游戏大厅</h3>
        <p class="muted">查看等待中的房间，加入一场对局</p>
      </router-link>
      <router-link to="/rooms/create" class="entry-card panel">
        <div class="entry-icon">🪷</div>
        <h3>创建房间</h3>
        <p class="muted">设定房间名、令字模式与回合时限</p>
      </router-link>
      <router-link to="/poems" class="entry-card panel">
        <div class="entry-icon">📜</div>
        <h3>诗词库</h3>
        <p class="muted">九万余首诗词，按题名、作者、令字检索</p>
      </router-link>
      <router-link to="/mistakes" class="entry-card panel">
        <div class="entry-icon">✍️</div>
        <h3>错题本</h3>
        <p class="muted">回顾答错的诗句，温故而知新</p>
      </router-link>
      <router-link to="/history" class="entry-card panel">
        <div class="entry-icon">📖</div>
        <h3>游戏记录</h3>
        <p class="muted">查看过往对局的胜负与完整记录</p>
      </router-link>
      <router-link to="/profile" class="entry-card panel">
        <div class="entry-icon">🎋</div>
        <h3>个人中心</h3>
        <p class="muted">胜率统计、有效提交与账户设置</p>
      </router-link>
    </div>

    <section class="rules panel">
      <h3 class="section-title">玩法要点</h3>
      <ul class="rule-list">
        <li>每局由系统随机确定令字与先手（或由房主自定义令字）。</li>
        <li>想独自练习？点击「人机对战」创建房间，系统会自动邀请一位机器人入座陪你过招。</li>
        <li>轮到你在时限内提交任意一首真实古诗词中的句子：须包含本局令字、须真实存在于诗词库、本局内未使用过。</li>
        <li>可自由接诗，无需按上下句或固定答案接龙；可提交单句或同一作品中连续的几句（如"床前明月光，疑是地上霜。"）。</li>
        <li>提交不存在的诗句、不含令字、重复诗句、回合超时或主动放弃，均判负，对手获胜。</li>
        <li>所有判定与倒计时以服务器为准，每回合成功作答后倒计时完整重置。</li>
      </ul>
    </section>
  </div>
</template>

<script setup>
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
</script>

<style scoped>
.hero {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 24px;
  margin-bottom: 20px;
}

.hero-title {
  font-size: 26px;
  margin: 0 0 10px;
  letter-spacing: 0.08em;
}

.hero-sub {
  margin: 0;
  color: var(--ink-soft);
  line-height: 1.8;
  max-width: 760px;
}

.hero-seal {
  width: 72px;
  height: 72px;
  font-size: 40px;
  flex-shrink: 0;
}

.entry-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
  gap: 16px;
  margin-bottom: 20px;
}

.entry-card {
  display: block;
  color: inherit;
  transition: transform 0.15s ease, box-shadow 0.15s ease, border-color 0.15s ease;
  padding: 18px;
}

.entry-card:hover {
  transform: translateY(-2px);
  border-color: var(--gold);
  box-shadow: 0 6px 18px rgba(90, 60, 20, 0.12);
}

.bot-entry {
  border-color: rgba(162, 59, 42, 0.45);
  background: linear-gradient(160deg, #fffdf6, #fbf1e6);
}

.entry-icon {
  font-size: 26px;
  margin-bottom: 8px;
}

.entry-card h3 {
  margin: 0 0 6px;
  font-family: var(--serif);
  letter-spacing: 0.06em;
}

.entry-card p {
  margin: 0;
  font-size: 13px;
}

.rule-list {
  margin: 0;
  padding-left: 20px;
  line-height: 2;
  color: var(--ink-soft);
}
</style>
