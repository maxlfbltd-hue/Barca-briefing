"""将 data/matches.json 与 data/players.json 渲染为 FotMob 级交互静态网页 docs/index.html。"""

from __future__ import annotations

import json
from pathlib import Path

from scripts.players import merged_profiles

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_FILE = ROOT_DIR / "data" / "matches.json"
OUT_HTML = ROOT_DIR / "docs" / "index.html"


HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>FC Barcelona · 赛后全场战报</title>
  <link rel="stylesheet" href="assets/style.css?v=4" />
</head>
<body>
  <div class="top-accent"></div>

  <!-- 滚动后吸顶的紧凑比分导航 -->
  <div class="sticky-bar" id="sticky-bar">
    <div class="sticky-inner">
      <div class="sticky-score" id="sticky-score"></div>
      <div class="sticky-tabs" id="sticky-tabs"></div>
    </div>
  </div>

  <main class="container">
    <header class="masthead">
      <div class="brand">
        <div class="brand-mark">FCB</div>
        <div>
          <h1 class="brand-title">巴塞罗那全场战报</h1>
          <p class="brand-sub">赛后自动归档 · 攻势波形、2D 评分阵容、数据可视化与实时积分榜</p>
        </div>
      </div>
      <div class="masthead-meta" id="updated-pill">最近同步：--</div>
    </header>

    <nav class="match-strip" id="match-strip" aria-label="近期比赛列表"></nav>

    <section class="hero-card" id="hero-card"></section>

    <!-- Tab 1: 总览 Overview -->
    <section class="tab-panel active" id="panel-overview">
      <div class="card" id="momentum-card"></div>

      <div class="grid-2">
        <div style="display:flex; flex-direction:column; gap:20px;">
          <div class="card" id="top-stats-card"></div>
          <div class="card" id="match-info-card"></div>
        </div>
        <div style="display:flex; flex-direction:column; gap:20px;">
          <div class="card" id="mvp-card-wrap"></div>
          <div class="card" id="form-card"></div>
        </div>
      </div>

      <div class="card" id="videos-wall-card"></div>
    </section>

    <!-- Tab 2: 复盘 Report -->
    <section class="tab-panel" id="panel-report">
      <div class="grid-2">
        <article class="card">
          <div class="card-head">
            <h2 class="card-title">全场复盘</h2>
            <div class="depth-control">
              <span>篇幅</span>
              <input type="range" id="depth-slider" class="depth-slider" min="1" max="5" step="1" value="5" />
              <span id="depth-label">全景</span>
            </div>
          </div>
          <div id="briefing-content"></div>
        </article>

        <article class="card">
          <div class="card-head">
            <h2 class="card-title">关键事件时间线</h2>
            <span class="masthead-meta" id="timeline-filter-hint">全部事件</span>
          </div>
          <div id="timeline-content"></div>
        </article>
      </div>
    </section>

    <!-- Tab 3: 阵容 Lineups -->
    <section class="tab-panel" id="panel-lineups">
      <div class="card">
        <div class="card-head">
          <h2 class="card-title">双方 2D 首发阵容与评分（点击球员查看档案）</h2>
          <span class="masthead-meta" id="venue-line"></span>
        </div>
        <div id="pitch-section"></div>
      </div>
    </section>

    <!-- Tab 4: 数据 Stats -->
    <section class="tab-panel" id="panel-stats">
      <div class="grid-equal">
        <div class="card">
          <div class="card-head">
            <h2 class="card-title">控球率与传球概览</h2>
          </div>
          <div id="donut-viz"></div>
        </div>
        <div class="card">
          <div class="card-head">
            <h2 class="card-title">六维攻防对比雷达图</h2>
          </div>
          <div id="radar-viz"></div>
        </div>
      </div>

      <div class="card">
        <div class="card-head">
          <h2 class="card-title">全场技术统计</h2>
          <div class="tabs" id="stat-tabs"></div>
        </div>
        <div id="stats-content"></div>
      </div>
    </section>

    <!-- Tab 5: 积分榜 Table -->
    <section class="tab-panel" id="panel-table">
      <div class="card" id="standings-card"></div>
    </section>

    <!-- Tab 6: 时间线 Season -->
    <section class="tab-panel" id="panel-season">
      <div class="card">
        <div class="card-head">
          <h2 class="card-title">赛季战报时间线（点击任意场次切换查看）</h2>
          <div class="season-filters" id="season-filters"></div>
        </div>
        <div id="season-timeline"></div>
      </div>
    </section>

    <footer class="site-footer">
      <span>FC Barcelona Match Briefing · Blaugrana Edition</span>
      <span>数据来源：ESPN Public Match API · 头像来源：TheSportsDB / Wikipedia</span>
    </footer>
  </main>

  <!-- 球员详情弹窗 -->
  <div class="modal-backdrop" id="player-modal" role="dialog" aria-modal="true">
    <div class="modal-card">
      <button type="button" class="modal-close" id="modal-close" aria-label="关闭">×</button>
      <div id="modal-body"></div>
    </div>
  </div>

  <script>
    const DATA = __MATCHES_JSON__;
    const PLAYERS = __PLAYERS_JSON__;

    const TAB_DEFS = [
      { id: "overview", label: "总览" },
      { id: "report", label: "复盘" },
      { id: "lineups", label: "阵容" },
      { id: "stats", label: "数据" },
      { id: "table", label: "积分榜" },
      { id: "season", label: "时间线" }
    ];

    const RESULT_META = {
      win:  { text: "胜", full: "巴萨获胜", cls: "tag-win", dot: "dot-win" },
      draw: { text: "平", full: "双方战平", cls: "tag-draw", dot: "dot-draw" },
      loss: { text: "负", full: "巴萨落败", cls: "tag-loss", dot: "dot-loss" }
    };

    const DEPTH_NAMES = { "1": "极简", "2": "精读", "3": "标准", "4": "详尽", "5": "全景" };

    const ICONS = {
      goal: `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#e5b82e" stroke-width="2"><circle cx="12" cy="12" r="9"/><path d="M12 7l3 2.2-1.1 3.5h-3.8L9 9.2 12 7z"/></svg>`,
      miss: `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#94a3b8" stroke-width="2"><circle cx="12" cy="12" r="9"/><path d="M9 9l6 6M15 9l-6 6"/></svg>`,
      yellow: `<svg width="14" height="16" viewBox="0 0 16 20"><rect x="2" y="1" width="12" height="18" rx="2" fill="#eab308"/></svg>`,
      red: `<svg width="14" height="16" viewBox="0 0 16 20"><rect x="2" y="1" width="12" height="18" rx="2" fill="#ef4444"/></svg>`,
      sub: `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#38bdf8" stroke-width="2"><path d="M7 16V4m0 0L3 8m4-4l4 4M17 8v12m0 0l4-4m-4 4l-4-4"/></svg>`,
      play: `<svg width="12" height="12" viewBox="0 0 24 24" fill="currentColor"><path d="M8 5v14l11-7z"/></svg>`
    };

    let currentMatchIdx = 0;
    let currentTab = "overview";
    let currentStatGroup = "all";
    let currentDepth = 5;
    let currentCompFilter = "all";
    let playTimer = null;

    function esc(str) {
      return String(str ?? "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
    }

    function renderCrest(team) {
      if (team.logo) {
        return `<img class="team-crest" src="${esc(team.logo)}" alt="${esc(team.cn_name)}" loading="lazy" />`;
      }
      const abbr = (team.name || "FC").slice(0, 3).toUpperCase();
      return `<div class="team-crest-fallback">${esc(abbr)}</div>`;
    }

    function ratingClass(r, isMvp) {
      if (isMvp) return "rating-mvp";
      if (r >= 7.5) return "rating-high";
      if (r >= 6.5) return "rating-mid";
      return "rating-low";
    }

    function renderRatingBadge(r, isMvp, extraCls = "") {
      if (r == null) return "";
      return `<span class="rating-pill ${ratingClass(r, isMvp)} ${extraCls}">${Number(r).toFixed(1)}${isMvp ? " ★" : ""}</span>`;
    }

    function stopAutoPlay() {
      if (playTimer) {
        clearInterval(playTimer);
        playTimer = null;
      }
      const btn = document.getElementById("play-btn");
      if (btn) btn.textContent = "自动回放";
    }

    function switchTab(tabId) {
      currentTab = tabId;
      document.querySelectorAll(".tab-panel").forEach(p => {
        p.classList.toggle("active", p.id === `panel-${tabId}`);
      });
      document.querySelectorAll("[data-tab]").forEach(btn => {
        btn.classList.toggle("active", btn.dataset.tab === tabId);
      });
    }

    function formatClockFromPos(match, pos) {
      const periods = match.replay?.periods || [
        { n: 1, start_pos: 0, start_base: 0, end_base: 45, added: 0 },
        { n: 2, start_pos: 45, start_base: 45, end_base: 90, added: 0 }
      ];
      if (pos <= 0) return { label: "0'", phase: "开球前" };
      for (const p of periods) {
        const len = (p.end_base - p.start_base) + (p.added || 0);
        const endPos = p.start_pos + len;
        if (pos <= endPos) {
          const offset = pos - p.start_pos;
          const regLen = p.end_base - p.start_base;
          const phase = p.n === 1 ? "上半场" : (p.n === 2 ? "下半场" : "加时赛");
          if (offset <= regLen) return { label: `${p.start_base + offset}'`, phase };
          return { label: `${p.end_base}'+${offset - regLen}'`, phase: `${phase}补时` };
        }
      }
      return { label: "终场", phase: "全场比赛结束" };
    }

    function getVideoById(match, vid) {
      if (!vid) return null;
      return (match.videos || []).find(v => v.id === vid) || null;
    }

    /* 平滑 SVG 攻势波形面积图 */
    function buildMomentumSvg(match) {
      const mom = match.replay?.momentum || [0];
      const maxPos = match.replay?.max_pos || Math.max(1, mom.length - 1);
      const W = 800;
      const H = 112;
      const midY = H / 2;
      const maxAmp = Math.max(5.0, ...mom.map(v => Math.abs(v)));

      const pts = mom.map((val, idx) => {
        const x = (idx / Math.max(1, mom.length - 1)) * W;
        const y = midY - (val / maxAmp) * (midY - 12);
        return [x, y];
      });

      const buildAreaPath = (points, clampFn) => {
        const clamped = points.map(([x, y]) => [x, clampFn(y)]);
        let d = `M 0 ${midY} L ${clamped[0][0].toFixed(1)} ${clamped[0][1].toFixed(1)}`;
        for (let i = 1; i < clamped.length; i++) {
          const [px, py] = clamped[i - 1];
          const [cx, cy] = clamped[i];
          const mx = ((px + cx) / 2).toFixed(1);
          d += ` Q ${px.toFixed(1)} ${py.toFixed(1)}, ${mx} ${((py + cy) / 2).toFixed(1)}`;
        }
        const last = clamped[clamped.length - 1];
        d += ` L ${last[0].toFixed(1)} ${last[1].toFixed(1)} L ${W} ${midY} Z`;
        return d;
      };

      const topPath = buildAreaPath(pts, y => Math.min(midY, y));
      const botPath = buildAreaPath(pts, y => Math.max(midY, y));

      const goals = (match.key_events || []).filter(e => e.kind === "goal" || e.kind === "red");
      const markers = goals.map(ev => {
        const x = ((ev.pos || 0) / maxPos) * W;
        const color = ev.kind === "red" ? "#ef4444" : (ev.is_barca ? "#e5b82e" : "#cbd5e1");
        return `
          <line x1="${x.toFixed(1)}" y1="8" x2="${x.toFixed(1)}" y2="${H - 8}" stroke="${color}" stroke-width="1" stroke-dasharray="3 3" opacity="0.65" />
          <circle cx="${x.toFixed(1)}" cy="${ev.is_barca ? 12 : H - 12}" r="4" fill="${color}" />
        `;
      }).join("");

      return `
        <svg class="momentum-svg" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">
          <defs>
            <linearGradient id="gradBarca" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stop-color="#2b7fff" stop-opacity="0.82" />
              <stop offset="100%" stop-color="#004d98" stop-opacity="0.12" />
            </linearGradient>
            <linearGradient id="gradOpp" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stop-color="#a50044" stop-opacity="0.12" />
              <stop offset="100%" stop-color="#db2763" stop-opacity="0.82" />
            </linearGradient>
          </defs>
          <line x1="0" y1="${midY}" x2="${W}" y2="${midY}" stroke="rgba(255,255,255,0.16)" stroke-width="1" />
          <path d="${topPath}" fill="url(#gradBarca)" />
          <path d="${botPath}" fill="url(#gradOpp)" />
          ${markers}
          <line id="mom-cursor-line" x1="${W}" y1="0" x2="${W}" y2="${H}" stroke="#e5b82e" stroke-width="2" />
        </svg>
      `;
    }

    function updateTimelineAtPos(match, posVal, maxPos) {
      const slider = document.getElementById("match-slider");
      if (slider) slider.value = posVal;

      const cursorLine = document.getElementById("mom-cursor-line");
      if (cursorLine) {
        const cx = (posVal / Math.max(1, maxPos)) * 800;
        cursorLine.setAttribute("x1", cx.toFixed(1));
        cursorLine.setAttribute("x2", cx.toFixed(1));
      }

      let hScore = 0;
      let aScore = 0;
      for (const ev of match.key_events || []) {
        if ((ev.pos || 0) <= posVal && ev.kind === "goal") {
          if (ev.is_home) hScore += 1;
          else if (ev.is_away) aScore += 1;
        }
      }
      if (posVal >= maxPos) {
        hScore = match.home.score;
        aScore = match.away.score;
      }

      const scoreStr = `${hScore} - ${aScore}`;
      document.getElementById("live-score").textContent = scoreStr;
      const stickyDigits = document.querySelector("#sticky-score .sticky-digits");
      if (stickyDigits) stickyDigits.textContent = scoreStr;

      const clk = formatClockFromPos(match, posVal);
      document.getElementById("live-phase").textContent =
        posVal >= maxPos ? "全场比赛结束" : `${clk.phase} · ${clk.label}`;

      const momArr = match.replay?.momentum || [];
      const tempoArr = match.replay?.tempo || [];
      const momVal = momArr[posVal] ?? 0;
      const tempoVal = tempoArr[posVal] ?? 1;

      let momText = "中场拉锯均势";
      let momCls = "";
      if (momVal >= 2.5) { momText = "巴萨前场连续施压"; momCls = "barca-push"; }
      else if (momVal >= 0.8) { momText = "巴萨主动推进"; momCls = "barca-push"; }
      else if (momVal <= -2.5) { momText = "对手反扑施压"; momCls = "opp-push"; }
      else if (momVal <= -0.8) { momText = "对手组织推进"; momCls = "opp-push"; }

      const tempoMap = { 0: "节奏：放缓", 1: "节奏：中等", 2: "节奏：高速对抗" };
      const tempoCls = tempoVal === 2 ? "tempo-fast" : "";

      const commentary = match.commentary || [];
      let activeLines = commentary.filter(c => c.pos === posVal && c.cn);
      if (activeLines.length === 0) {
        activeLines = commentary.filter(c => c.pos <= posVal && c.cn).slice(-2);
      }

      const nearClip = (match.videos || []).find(v => v.pos != null && Math.abs(v.pos - posVal) <= 1);
      const highlights = (match.videos || []).find(v => v.kind === "highlights");
      const showClip = nearClip || (posVal >= maxPos ? highlights : null);
      const clipHref = showClip ? (showClip.web || showClip.mp4) : "";

      const readoutEl = document.getElementById("scrubber-readout");
      if (readoutEl) {
        const linesHtml = activeLines.length > 0
          ? activeLines.map(c => `<div><strong>${esc(c.minute || clk.label)}</strong> ${esc(c.cn)}</div>`).join("")
          : `<div>${posVal === 0 ? "双方球员列队准备开球。" : "场上进行常规传递与阵型移动。"}</div>`;

        readoutEl.innerHTML = `
          <div class="readout-top">
            <div class="readout-badges">
              <span class="status-chip">${esc(clk.phase)} ${esc(clk.label)}</span>
              <span class="status-chip ${momCls}">${esc(momText)}</span>
              <span class="status-chip ${tempoCls}">${esc(tempoMap[tempoVal] || "节奏：中等")}</span>
            </div>
            ${clipHref ? `<a class="video-link" href="${esc(clipHref)}" target="_blank" rel="noopener">${ICONS.play} ${esc(showClip.label || "观看视频片段")}</a>` : ""}
          </div>
          <div class="readout-lines">${linesHtml}</div>
        `;
      }

      document.getElementById("timeline-filter-hint").textContent =
        posVal >= maxPos ? "全部事件" : `截至 ${clk.label}`;

      document.querySelectorAll(".tl-item").forEach((el) => {
        const evPos = Number(el.dataset.pos || 0);
        el.classList.toggle("is-future", evPos > posVal);
        el.classList.toggle("is-current", evPos === posVal && posVal > 0 && posVal < maxPos);
      });
    }

    function renderOverviewCards(match) {
      const maxPos = match.replay?.max_pos || 90;
      const goals = (match.key_events || []).filter(e => e.kind === "goal");

      document.getElementById("momentum-card").innerHTML = `
        <div class="scrubber-header">
          <div>
            <h2 class="card-title">攻势波形与逐分钟进程回放</h2>
            <div class="masthead-meta">蓝色波峰=巴萨施压 · 石榴红波谷=对手反扑 · 圆点=进球节点</div>
          </div>
          <div class="scrubber-controls">
            <button type="button" class="pill-btn" data-jump="0">开球</button>
            <button type="button" class="pill-btn" data-jump="${(match.replay?.periods?.[1]?.start_pos) || 45}">半场</button>
            <button type="button" class="pill-btn" data-jump="${maxPos}">终场</button>
            <button type="button" class="pill-btn" id="play-btn">自动回放</button>
          </div>
        </div>
        <div class="momentum-svg-wrap">${buildMomentumSvg(match)}</div>
        <div class="slider-wrap">
          <input type="range" id="match-slider" class="match-slider" min="0" max="${maxPos}" value="${maxPos}" />
          <div class="goal-markers">
            ${goals.map(g => {
              const leftPct = Math.min(98, Math.max(2, ((g.pos || 0) / maxPos) * 100));
              return `
                <div class="goal-pin ${g.is_barca ? "barca" : ""}" style="left:${leftPct}%" data-jump="${g.pos}" title="${esc(g.minute)} ${esc(g.desc)}">
                  <span class="goal-pin-dot"></span>
                  <span>${esc(g.minute)}</span>
                </div>
              `;
            }).join("")}
          </div>
        </div>
        <div class="scrubber-readout" id="scrubber-readout"></div>
      `;

      // Top Stats Card
      const flat = match.stats_flat || {};
      const topKeys = ["possessionPct", "totalShots", "shotsOnTarget", "passPct", "wonCorners"];
      const topRows = topKeys.map(k => flat[k]).filter(Boolean);
      document.getElementById("top-stats-card").innerHTML = `
        <div class="card-head">
          <h2 class="card-title">核心数据速览</h2>
          <button type="button" class="pill-btn" data-tab="stats">查看完整图表 →</button>
        </div>
        ${topRows.length ? `<div class="stats-grid" style="grid-template-columns:1fr; gap:12px;">
          ${topRows.map(s => `
            <div class="stat-row">
              <div class="stat-top">
                <span class="stat-num ${s.home_num > s.away_num ? "is-lead" : ""}">${esc(s.home_display)}</span>
                <span class="stat-name">${esc(s.label)}</span>
                <span class="stat-num ${s.away_num > s.home_num ? "is-lead" : ""}">${esc(s.away_display)}</span>
              </div>
              <div class="stat-track">
                <div class="bar-home" style="width:${s.home_pct}%"></div>
                <div class="bar-away" style="width:${s.away_pct}%"></div>
              </div>
            </div>
          `).join("")}
        </div>` : `<p class="empty-hint">暂无技术统计。</p>`}
      `;

      // Match Info Card
      const attStr = match.attendance ? `${Number(match.attendance).toLocaleString()} 人` : "官方未公布";
      document.getElementById("match-info-card").innerHTML = `
        <div class="card-head"><h2 class="card-title">比赛资讯</h2></div>
        <div class="meta-list">
          <div class="meta-item"><span class="meta-k">比赛赛事</span><span class="meta-v">${esc(match.competition_cn)}</span></div>
          <div class="meta-item"><span class="meta-k">开球时间（北京）</span><span class="meta-v">${esc(match.date_beijing)}</span></div>
          <div class="meta-item"><span class="meta-k">比赛球场</span><span class="meta-v">${esc(match.venue)}</span></div>
          <div class="meta-item"><span class="meta-k">现场观众</span><span class="meta-v">${esc(attStr)}</span></div>
        </div>
      `;

      // MVP Card
      const mvp = match.mvp;
      const mvpWrap = document.getElementById("mvp-card-wrap");
      if (mvp) {
        const prof = PLAYERS[mvp.id] || {};
        const photo = prof.photo_small || "";
        const mvpBits = [];
        if (mvp.goals > 0) mvpBits.push(`进球 ${mvp.goals}`);
        if (mvp.assists > 0) mvpBits.push(`助攻 ${mvp.assists}`);
        if (mvp.shots_on_target > 0) mvpBits.push(`射正 ${mvp.shots_on_target}`);
        if (mvp.saves > 0) mvpBits.push(`扑救 ${mvp.saves}`);
        mvpWrap.innerHTML = `
          <div class="card-head">
            <h2 class="card-title">全场最佳球员</h2>
            ${renderRatingBadge(mvp.rating, true)}
          </div>
          <button type="button" class="mvp-card" data-player-id="${esc(mvp.id)}">
            <div class="mvp-avatar">
              ${photo ? `<img src="${esc(photo)}" alt="${esc(mvp.name)}" />` : esc(mvp.jersey || "-")}
            </div>
            <div class="mvp-meta">
              <div class="mvp-kicker">MAN OF THE MATCH · 点击查看档案</div>
              <div class="mvp-name">${esc(mvp.name)}</div>
              <div class="mvp-stats">${esc(mvp.club)} · #${esc(mvp.jersey || "-")} ${esc(mvp.pos_cn)}${mvpBits.length ? " · " + esc(mvpBits.join(" / ")) : ""}</div>
            </div>
          </button>
        `;
      } else {
        mvpWrap.innerHTML = `<div class="card-head"><h2 class="card-title">全场最佳球员</h2></div><p class="empty-hint">暂无个人数据以评选最佳。</p>`;
      }

      // Form Card (Last 5 Games)
      const form = match.form || {};
      const renderFormRow = (teamMeta, list) => {
        if (!list || list.length === 0) {
          return `<div class="form-row"><span class="form-team">${esc(teamMeta.cn_name)}</span><span class="empty-hint">暂无近况</span></div>`;
        }
        return `
          <div class="form-row">
            <span class="form-team">${esc(teamMeta.cn_name)}</span>
            <div class="form-pills">
              ${list.map(f => {
                const cnRes = f.result === "W" ? "胜" : (f.result === "D" ? "平" : "负");
                return `<span class="form-badge form-${esc(f.result)}" title="${esc(f.date)} ${cnRes} ${esc(f.score)} vs ${esc(f.opponent_cn)}">${cnRes}</span>`;
              }).join("")}
            </div>
          </div>
        `;
      };
      document.getElementById("form-card").innerHTML = `
        <div class="card-head">
          <h2 class="card-title">双方近 5 场状态</h2>
          <span class="masthead-meta">悬停查看比分</span>
        </div>
        ${renderFormRow(match.home, form.home)}
        ${renderFormRow(match.away, form.away)}
      `;

      // Video Thumbnails Wall
      const vids = match.videos || [];
      const vidCard = document.getElementById("videos-wall-card");
      if (vids.length === 0) {
        vidCard.innerHTML = `<div class="card-head"><h2 class="card-title">赛后视频集锦与片段</h2></div><p class="empty-hint">本场暂未收录视频片段。</p>`;
      } else {
        const fmtDur = (sec) => {
          if (!sec) return "";
          const m = Math.floor(sec / 60);
          const s = String(sec % 60).padStart(2, "0");
          return `${m}:${s}`;
        };
        vidCard.innerHTML = `
          <div class="card-head">
            <h2 class="card-title">赛后视频集锦与关键片段</h2>
            <span class="masthead-meta">共 ${vids.length} 段官方视频</span>
          </div>
          <div class="video-grid">
            ${vids.map(v => `
              <a class="video-card" href="${esc(v.web || v.mp4)}" target="_blank" rel="noopener">
                <div class="video-thumb-box">
                  ${v.thumb ? `<img src="${esc(v.thumb)}" alt="${esc(v.label || v.title)}" loading="lazy" />` : ""}
                  <span class="video-play-circle">${ICONS.play}</span>
                  ${v.duration ? `<span class="video-dur">${fmtDur(v.duration)}</span>` : ""}
                </div>
                <div class="video-body">
                  <div class="video-label">${esc(v.label || v.title)}</div>
                  <div class="video-sub">${esc(v.title)}</div>
                </div>
              </a>
            `).join("")}
          </div>
        `;
      }
    }

    function renderBriefing(match) {
      const b = match.briefing || {};
      const renderParas = (arr, fallback) => {
        const list = (arr && arr.length) ? arr : (fallback ? [fallback] : []);
        return list.map(p => `<p class="report-p" style="margin-bottom:8px;">${esc(p)}</p>`).join("");
      };

      const parts = [
        `<h3 class="report-headline">${esc(b.headline || "")}</h3>`
      ];

      // 1 极简：仅首段核心导语
      if (currentDepth === 1) {
        const firstLead = (b.lead_paragraphs && b.lead_paragraphs[0]) ? [b.lead_paragraphs[0]] : [b.lead || ""];
        parts.push(`<div class="report-section"><div class="report-subhead">极简战报</div>${renderParas(firstLead)}</div>`);
      } else {
        parts.push(`<div class="report-section"><div class="report-subhead">比赛导语</div>${renderParas(b.lead_paragraphs, b.lead)}</div>`);
      }

      // 2 精读：导语 + 核心看点前2条（约 300 字）
      if (currentDepth === 2) {
        const top2 = (b.tactical_points || []).slice(0, 2);
        if (top2.length > 0) {
          parts.push(`<div class="report-section"><div class="report-subhead">核心看点</div><ul class="tactical-list">${top2.map(p => `<li>${esc(p)}</li>`).join("")}</ul></div>`);
        }
      }

      // 3 标准：导语 + 赛前背景 + 上下半场主线 + 核心数据前2条（约 700 字）
      if (currentDepth === 3) {
        if ((b.prematch_paragraphs || []).length > 0) {
          parts.push(`<div class="report-section"><div class="report-subhead">赛前背景与对位</div>${renderParas(b.prematch_paragraphs)}</div>`);
        }
        const fhMain = (b.first_half_paragraphs && b.first_half_paragraphs[0]) ? [b.first_half_paragraphs[0]] : [b.first_half || ""];
        const shMain = (b.second_half_paragraphs && b.second_half_paragraphs[0]) ? [b.second_half_paragraphs[0]] : [b.second_half || ""];
        parts.push(
          `<div class="report-section"><div class="report-subhead">上半场走势</div>${renderParas(fhMain)}</div>`,
          `<div class="report-section"><div class="report-subhead">下半场走势</div>${renderParas(shMain)}</div>`
        );
        const top2 = (b.tactical_points || []).slice(0, 2);
        if (top2.length > 0) {
          parts.push(`<div class="report-section"><div class="report-subhead">关键数据提要</div><ul class="tactical-list">${top2.map(p => `<li>${esc(p)}</li>`).join("")}</ul></div>`);
        }
      }

      // 4 详尽：加入完整上下半场细节、换人调整、6维战术数据与赛后积分
      if (currentDepth >= 4) {
        if ((b.prematch_paragraphs || []).length > 0) {
          parts.push(`<div class="report-section"><div class="report-subhead">赛前背景与对位</div>${renderParas(b.prematch_paragraphs)}</div>`);
        }
        parts.push(
          `<div class="report-section"><div class="report-subhead">上半场深度复盘</div>${renderParas(b.first_half_paragraphs, b.first_half)}</div>`,
          `<div class="report-section"><div class="report-subhead">下半场与临场调整</div>${renderParas(b.second_half_paragraphs, b.second_half)}</div>`
        );
        if ((b.tactical_points || []).length > 0) {
          parts.push(
            `<div class="report-section"><div class="report-subhead">关键数据与战术拆解</div><ul class="tactical-list">${(b.tactical_points || []).map(p => `<li>${esc(p)}</li>`).join("")}</ul></div>`
          );
        }
      }

      // 5 全景：额外展开攻势波峰时段分析 + 球员个人表现深度盘点 + 赛后积分趋势
      if (currentDepth >= 5) {
        if ((b.momentum_paragraphs || []).length > 0) {
          parts.push(`<div class="report-section"><div class="report-subhead">攻势波峰与球权分配</div>${renderParas(b.momentum_paragraphs)}</div>`);
        }
        if ((b.player_deep_paragraphs || []).length > 0) {
          parts.push(`<div class="report-section"><div class="report-subhead">球员个人表现深度盘点</div>${renderParas(b.player_deep_paragraphs)}</div>`);
        }
      }

      if (currentDepth >= 4 && b.postmatch) {
        parts.push(`<div class="report-section"><div class="report-subhead">赛后积分与走势</div><p class="report-p">${esc(b.postmatch)}</p></div>`);
      }

      const container = document.getElementById("briefing-content");
      container.innerHTML = parts.join("");

      const charCount = (container.textContent || "").replace(/\\s+/g, "").length;
      const depthLabel = document.getElementById("depth-label");
      if (depthLabel) {
        depthLabel.textContent = `${DEPTH_NAMES[String(currentDepth)] || "全景"} · ${charCount} 字`;
      }
    }

    function renderStatsCharts(match) {
      const flat = match.stats_flat || {};
      const donutEl = document.getElementById("donut-viz");
      const radarEl = document.getElementById("radar-viz");

      // 1. Possession Donut Chart
      const poss = flat.possessionPct;
      const passAcc = flat.passPct;
      const totPass = flat.totalPasses;
      if (poss) {
        const hPct = poss.home_num;
        const aPct = poss.away_num;
        const r = 62;
        const circ = 2 * Math.PI * r;
        const hLen = (hPct / 100) * circ;
        const aLen = circ - hLen;
        donutEl.innerHTML = `
          <div class="viz-box">
            <svg width="170" height="170" viewBox="0 0 170 170">
              <circle cx="85" cy="85" r="${r}" fill="none" stroke="rgba(255,255,255,0.08)" stroke-width="18" />
              <circle cx="85" cy="85" r="${r}" fill="none" stroke="#db2763" stroke-width="18"
                stroke-dasharray="${aLen.toFixed(1)} ${circ.toFixed(1)}"
                stroke-dashoffset="${(-hLen).toFixed(1)}" transform="rotate(-90 85 85)" />
              <circle cx="85" cy="85" r="${r}" fill="none" stroke="#2b7fff" stroke-width="18"
                stroke-dasharray="${hLen.toFixed(1)} ${circ.toFixed(1)}"
                transform="rotate(-90 85 85)" />
              <text x="85" y="79" text-anchor="middle" fill="#f8fafc" font-size="18" font-weight="800">${esc(poss.home_display)}</text>
              <text x="85" y="100" text-anchor="middle" fill="#94a3b8" font-size="11">${esc(match.home.cn_name)} 控球</text>
            </svg>
            <div class="viz-legend">
              <span class="legend-item"><span class="legend-swatch" style="background:#2b7fff"></span>${esc(match.home.cn_name)} ${esc(poss.home_display)}</span>
              <span class="legend-item"><span class="legend-swatch" style="background:#db2763"></span>${esc(match.away.cn_name)} ${esc(poss.away_display)}</span>
            </div>
            ${(totPass || passAcc) ? `<div class="masthead-meta">
              总传球：${esc(totPass?.home_display || "-")} vs ${esc(totPass?.away_display || "-")} · 传球成功率：${esc(passAcc?.home_display || "-")} vs ${esc(passAcc?.away_display || "-")}
            </div>` : ""}
          </div>
        `;
      } else {
        donutEl.innerHTML = `<p class="empty-hint">本场暂无控球率数据。</p>`;
      }

      // 2. 6-Axis Attack & Defense Radar Chart
      const valNum = (k, side) => flat[k] ? (side === "home" ? flat[k].home_num : flat[k].away_num) : 0;
      const axes = [
        { label: "控球主导", h: valNum("possessionPct", "home"), a: valNum("possessionPct", "away"), cap: 100 },
        { label: "射门威胁", h: valNum("totalShots", "home"), a: valNum("totalShots", "away"), cap: Math.max(20, valNum("totalShots", "home"), valNum("totalShots", "away")) },
        { label: "射正效率", h: valNum("shotsOnTarget", "home"), a: valNum("shotsOnTarget", "away"), cap: Math.max(10, valNum("shotsOnTarget", "home"), valNum("shotsOnTarget", "away")) },
        { label: "传球精准", h: valNum("passPct", "home"), a: valNum("passPct", "away"), cap: 100 },
        { label: "前场角球", h: valNum("wonCorners", "home"), a: valNum("wonCorners", "away"), cap: Math.max(10, valNum("wonCorners", "home"), valNum("wonCorners", "away")) },
        { label: "抢断拦截", h: valNum("effectiveTackles", "home") + valNum("interceptions", "home"), a: valNum("effectiveTackles", "away") + valNum("interceptions", "away"), cap: Math.max(25, valNum("effectiveTackles", "home") + valNum("interceptions", "home"), valNum("effectiveTackles", "away") + valNum("interceptions", "away")) }
      ];

      if (Object.keys(flat).length >= 3) {
        const cx = 140, cy = 110, R = 76;
        const pt = (idx, ratio) => {
          const ang = -Math.PI / 2 + (idx * 2 * Math.PI) / 6;
          return [cx + Math.cos(ang) * R * ratio, cy + Math.sin(ang) * R * ratio];
        };
        const rings = [0.33, 0.66, 1.0].map(r => {
          const pts = axes.map((_, i) => pt(i, r).map(n => n.toFixed(1)).join(",")).join(" ");
          return `<polygon points="${pts}" fill="none" stroke="rgba(255,255,255,0.1)" stroke-width="1" />`;
        }).join("");
        const spokes = axes.map((ax, i) => {
          const [lx, ly] = pt(i, 1.0);
          const [tx, ty] = pt(i, 1.24);
          return `
            <line x1="${cx}" y1="${cy}" x2="${lx.toFixed(1)}" y2="${ly.toFixed(1)}" stroke="rgba(255,255,255,0.1)" stroke-width="1" />
            <text x="${tx.toFixed(1)}" y="${(ty + 4).toFixed(1)}" text-anchor="middle" fill="#94a3b8" font-size="11">${esc(ax.label)}</text>
          `;
        }).join("");
        const poly = (side) => axes.map((ax, i) => {
          const ratio = Math.min(1, Math.max(0.12, (side === "home" ? ax.h : ax.a) / (ax.cap || 1)));
          return pt(i, ratio).map(n => n.toFixed(1)).join(",");
        }).join(" ");

        radarEl.innerHTML = `
          <div class="viz-box">
            <svg width="280" height="220" viewBox="0 0 280 220">
              ${rings}${spokes}
              <polygon points="${poly("home")}" fill="rgba(43, 127, 255, 0.28)" stroke="#2b7fff" stroke-width="2" />
              <polygon points="${poly("away")}" fill="rgba(219, 39, 99, 0.24)" stroke="#db2763" stroke-width="2" />
            </svg>
            <div class="viz-legend">
              <span class="legend-item"><span class="legend-swatch" style="background:#2b7fff"></span>${esc(match.home.cn_name)}</span>
              <span class="legend-item"><span class="legend-swatch" style="background:#db2763"></span>${esc(match.away.cn_name)}</span>
            </div>
          </div>
        `;
      } else {
        radarEl.innerHTML = `<p class="empty-hint">数据维度不足，暂无法生成雷达图。</p>`;
      }
    }

    function renderStats(match) {
      renderStatsCharts(match);
      const groups = match.stats_groups || [];
      const tabsEl = document.getElementById("stat-tabs");
      const contentEl = document.getElementById("stats-content");
      if (groups.length === 0) {
        tabsEl.innerHTML = "";
        contentEl.innerHTML = `<p class="empty-hint">该场赛事暂无详细技术统计。</p>`;
        return;
      }

      const tabItems = [{ id: "all", title: "全部" }, ...groups.map(g => ({ id: g.id, title: g.title }))];
      tabsEl.innerHTML = tabItems.map(t => `
        <button type="button" class="pill-btn ${currentStatGroup === t.id ? "active" : ""}" data-group="${t.id}">
          ${esc(t.title)}
        </button>
      `).join("");

      const rows = currentStatGroup === "all"
        ? groups.flatMap(g => g.rows)
        : (groups.find(g => g.id === currentStatGroup)?.rows || []);

      contentEl.innerHTML = `
        <div class="stats-grid">
          ${rows.map(s => `
            <div class="stat-row">
              <div class="stat-top">
                <span class="stat-num ${s.home_num > s.away_num ? "is-lead" : ""}">${esc(s.home_display)}</span>
                <span class="stat-name">${esc(s.label)}</span>
                <span class="stat-num ${s.away_num > s.home_num ? "is-lead" : ""}">${esc(s.away_display)}</span>
              </div>
              <div class="stat-track">
                <div class="bar-home" style="width:${s.home_pct}%"></div>
                <div class="bar-away" style="width:${s.away_pct}%"></div>
              </div>
            </div>
          `).join("")}
        </div>
      `;
    }

    function computeLineupCoords(starters, formationStr, isHomeSide) {
      const nums = (formationStr || "").split("-").map(n => parseInt(n, 10)).filter(n => n > 0);
      let lines = [];
      if (nums.reduce((a, b) => a + b, 0) === 10 && starters.length === 11) {
        lines.push([starters[0]]);
        let idx = 1;
        for (const count of nums) {
          lines.push(starters.slice(idx, idx + count));
          idx += count;
        }
      } else {
        const gk = starters.filter(p => p.pos === "G" || p.pos === "GK");
        const df = starters.filter(p => ["CD-L","CD-R","CD","CB","LB","RB","LWB","RWB","D","SW"].includes(p.pos));
        const fw = starters.filter(p => ["CF","CF-L","CF-R","F","ST","LW","RW","LF","RF"].includes(p.pos));
        const mf = starters.filter(p => !gk.includes(p) && !df.includes(p) && !fw.includes(p));
        lines = [gk, df, mf, fw].filter(l => l.length > 0);
      }

      const nodes = [];
      const lineCount = lines.length;
      lines.forEach((group, li) => {
        const ratioX = lineCount > 1 ? li / (lineCount - 1) : 0;
        const x = isHomeSide ? (6 + ratioX * 37) : (94 - ratioX * 37);
        const count = group.length;
        group.forEach((player, pi) => {
          const y = count === 1 ? 50 : (14 + (pi / (count - 1)) * 72);
          nodes.push({ player, x, y });
        });
      });
      return nodes;
    }

    function renderAvatarInner(player) {
      const prof = PLAYERS[player.id] || {};
      if (prof.photo_small) {
        return `<img src="${esc(prof.photo_small)}" alt="${esc(player.name)}" loading="lazy" onerror="this.remove()" />`;
      }
      return `<span class="avatar-num">${esc(player.jersey || "-")}</span>`;
    }

    function renderPitchSection(match) {
      const el = document.getElementById("pitch-section");
      const homeRoster = match.rosters?.home;
      const awayRoster = match.rosters?.away;
      if (!homeRoster?.starters?.length && !awayRoster?.starters?.length) {
        el.innerHTML = `<p class="empty-hint">该场比赛暂未提供 2D 阵容名单。</p>`;
        return;
      }

      const homeNodes = computeLineupCoords(homeRoster.starters || [], homeRoster.formation, true);
      const awayNodes = computeLineupCoords(awayRoster.starters || [], awayRoster.formation, false);

      const renderNode = (node, isBarca) => {
        const p = node.player;
        const badge = p.goals > 0 ? `G${p.goals}` : (p.assists > 0 ? `A${p.assists}` : "");
        return `
          <button type="button" class="pitch-node ${isBarca ? "is-barca" : ""}" style="left:${node.x}%; top:${node.y}%;" data-player-id="${esc(p.id)}">
            <div class="avatar-wrap">
              <div class="avatar-circle">${renderAvatarInner(p)}</div>
              ${badge ? `<span class="pitch-event-badge">${esc(badge)}</span>` : ""}
              ${renderRatingBadge(p.rating, p.is_mvp, "pitch-rating-badge")}
            </div>
            <span class="pitch-name">${esc(p.jersey ? p.jersey + " " : "")}${esc(p.name)}</span>
          </button>
        `;
      };

      const renderSubs = (teamMeta, roster) => {
        const subs = roster?.subs_used || [];
        if (subs.length === 0) return `<div><div class="sub-group-title">${esc(teamMeta.cn_name)} 替补登场：无</div></div>`;
        return `
          <div>
            <div class="sub-group-title">${esc(teamMeta.cn_name)} 替补登场（点击查看档案）</div>
            <div class="sub-chips">
              ${subs.map(p => `
                <button type="button" class="player-chip" data-player-id="${esc(p.id)}">
                  <span class="chip-avatar">${renderAvatarInner(p)}</span>
                  <span>#${esc(p.jersey || "-")} ${esc(p.name)}</span>
                  ${renderRatingBadge(p.rating, p.is_mvp)}
                </button>
              `).join("")}
            </div>
          </div>
        `;
      };

      el.innerHTML = `
        <div class="pitch-legend">
          <div class="pitch-team-badge">
            <span class="kit-dot ${match.home.is_barca ? "kit-barca" : "kit-opp"}"></span>
            <span>${esc(match.home.cn_name)}（主场 · ${esc(homeRoster.formation || "阵型未知")}）</span>
          </div>
          <div class="pitch-team-badge">
            <span>${esc(match.away.cn_name)}（客场 · ${esc(awayRoster.formation || "阵型未知")}）</span>
            <span class="kit-dot ${match.away.is_barca ? "kit-barca" : "kit-opp"}"></span>
          </div>
        </div>

        <div class="pitch-wrapper">
          <svg class="pitch-lines" viewBox="0 0 1000 562" preserveAspectRatio="none">
            <rect x="18" y="18" width="964" height="526" fill="none" stroke="rgba(255,255,255,0.28)" stroke-width="2" />
            <line x1="500" y1="18" x2="500" y2="544" stroke="rgba(255,255,255,0.28)" stroke-width="2" />
            <circle cx="500" cy="281" r="68" fill="none" stroke="rgba(255,255,255,0.28)" stroke-width="2" />
            <circle cx="500" cy="281" r="4" fill="rgba(255,255,255,0.45)" />
            <rect x="18" y="138" width="132" height="286" fill="none" stroke="rgba(255,255,255,0.28)" stroke-width="2" />
            <rect x="18" y="206" width="46" height="150" fill="none" stroke="rgba(255,255,255,0.28)" stroke-width="2" />
            <rect x="850" y="138" width="132" height="286" fill="none" stroke="rgba(255,255,255,0.28)" stroke-width="2" />
            <rect x="936" y="206" width="46" height="150" fill="none" stroke="rgba(255,255,255,0.28)" stroke-width="2" />
          </svg>
          ${homeNodes.map(n => renderNode(n, match.home.is_barca)).join("")}
          ${awayNodes.map(n => renderNode(n, match.away.is_barca)).join("")}
        </div>

        <div class="subs-grid">
          ${renderSubs(match.home, homeRoster)}
          ${renderSubs(match.away, awayRoster)}
        </div>
        <p class="readout-note" style="margin-top:14px;">评分依据官方赛后个人统计（进球、助攻、射正、扑救、零封及牌面记录）自动计算，满分 10.0，仅供参考。</p>
      `;
    }

    function renderStandings(match) {
      const card = document.getElementById("standings-card");
      const st = match.standings;
      if (!st || !st.rows || st.rows.length === 0) {
        card.innerHTML = `<div class="card-head"><h2 class="card-title">赛事积分榜</h2></div><p class="empty-hint">该场赛事暂无实时积分榜数据。</p>`;
        return;
      }

      const legendHtml = st.is_ucl
        ? `<span><i class="z-dot zone-ucl"></i>1-8 名：直通 16 强</span><span><i class="z-dot zone-playoff"></i>9-24 名：淘汰赛附加赛</span>`
        : `<span><i class="z-dot zone-ucl"></i>1-4 名：欧冠区</span><span><i class="z-dot zone-uel"></i>5-6 名：欧联区</span><span><i class="z-dot zone-relegation"></i>18-20 名：降级区</span>`;

      card.innerHTML = `
        <div class="card-head">
          <h2 class="card-title">${esc(st.title)}</h2>
          <span class="masthead-meta">高亮显示本场对阵双方</span>
        </div>
        <div class="table-scroll">
          <table class="standings-table">
            <thead>
              <tr>
                <th>#</th>
                <th>球队</th>
                <th class="num">赛</th>
                <th class="num">胜</th>
                <th class="num">平</th>
                <th class="num">负</th>
                <th class="num">净胜球</th>
                <th class="num">积分</th>
              </tr>
            </thead>
            <tbody>
              ${st.rows.map(r => {
                const isBarca = r.id === "83" || r.team_en === "Barcelona";
                const isOpponent = r.id === match.home.id || r.id === match.away.id;
                const rowCls = isBarca ? "is-barca-row" : (isOpponent ? "is-match-team" : "");
                const logo = r.id ? `<img class="table-logo" src="https://a.espncdn.com/i/teamlogos/soccer/500/${esc(r.id)}.png" alt="" loading="lazy" onerror="this.remove()" />` : "";
                return `
                  <tr class="${rowCls}">
                    <td class="rank-cell">${r.zone ? `<span class="zone-bar zone-${esc(r.zone)}"></span>` : ""}${r.rank}</td>
                    <td><div class="table-team-cell">${logo}<span>${esc(r.team_cn)}</span></div></td>
                    <td class="num">${esc(r.gp)}</td>
                    <td class="num">${esc(r.w)}</td>
                    <td class="num">${esc(r.d)}</td>
                    <td class="num">${esc(r.l)}</td>
                    <td class="num">${esc(r.gd)}</td>
                    <td class="num">${esc(r.pts)}</td>
                  </tr>
                `;
              }).join("")}
            </tbody>
          </table>
        </div>
        <div class="zone-legend">${legendHtml}</div>
      `;
    }

    function openPlayerModal(playerId) {
      const m = DATA.matches[currentMatchIdx];
      if (!m) return;
      const allPlayers = [
        ...(m.rosters?.home?.starters || []),
        ...(m.rosters?.home?.subs_used || []),
        ...(m.rosters?.away?.starters || []),
        ...(m.rosters?.away?.subs_used || [])
      ];
      const p = allPlayers.find(x => x.id === playerId);
      if (!p) return;

      const prof = PLAYERS[playerId] || {};
      const photoUrl = prof.photo_large || prof.photo_small || "";
      const flagHtml = prof.flag ? `<img class="modal-flag" src="${esc(prof.flag)}" alt="" />` : "";
      const ageText = prof.age ? `${prof.age} 岁${prof.dob ? " (" + prof.dob + ")" : ""}` : "未收录";
      const bodySpec = [
        prof.height_cm ? `${prof.height_cm} cm` : "",
        prof.weight_kg ? `${prof.weight_kg} kg` : ""
      ].filter(Boolean).join(" / ") || "未收录";

      const matchStatPills = [];
      if (p.goals > 0) matchStatPills.push(`进球 ${p.goals}`);
      if (p.assists > 0) matchStatPills.push(`助攻 ${p.assists}`);
      if (p.shots > 0) matchStatPills.push(`射门 ${p.shots}（射正 ${p.shots_on_target}）`);
      if (p.saves > 0) matchStatPills.push(`扑救 ${p.saves}`);
      if (p.yellow > 0) matchStatPills.push(`黄牌 ${p.yellow}`);
      if (p.red > 0) matchStatPills.push(`红牌 ${p.red}`);

      document.getElementById("modal-body").innerHTML = `
        <div class="modal-header">
          <div class="modal-photo">
            ${photoUrl ? `<img src="${esc(photoUrl)}" alt="${esc(p.name)}" />` : esc(p.jersey || "-")}
          </div>
          <div>
            <div class="modal-name">${esc(p.name)} ${renderRatingBadge(p.rating, p.is_mvp)}</div>
            <div class="modal-sub">
              ${flagHtml}
              <span>${esc(prof.citizenship_cn || "国籍未收录")}</span>
              <span>·</span>
              <span>#${esc(p.jersey || "-")} ${esc(p.pos_cn)}</span>
            </div>
          </div>
        </div>

        <div class="info-grid">
          <div class="info-cell"><div class="info-label">所属俱乐部</div><div class="info-val">${esc(p.club || "未收录")}</div></div>
          <div class="info-cell"><div class="info-label">年龄 / 出生日期</div><div class="info-val">${esc(ageText)}</div></div>
          <div class="info-cell"><div class="info-label">参考身价</div><div class="info-val">${esc(prof.market_value || "未收录（可手动补充）")}</div></div>
          <div class="info-cell"><div class="info-label">身高 / 体重</div><div class="info-val">${esc(bodySpec)}</div></div>
        </div>

        <div class="modal-match-stats">
          <span>本场数据：${matchStatPills.length ? esc(matchStatPills.join(" · ")) : "常规出场"}</span>
          ${prof.espn_url ? `<a class="video-link" href="${esc(prof.espn_url)}" target="_blank" rel="noopener">ESPN 档案</a>` : ""}
        </div>
      `;

      document.getElementById("player-modal").classList.add("open");
    }

    function renderMatch(index) {
      stopAutoPlay();
      currentMatchIdx = index;
      const m = DATA.matches[index];
      if (!m) return;

      const res = RESULT_META[m.barca_result] || RESULT_META.draw;
      const maxPos = m.replay?.max_pos || 90;
      const highlights = (m.videos || []).find(v => v.kind === "highlights");
      const highlightsHref = highlights ? (highlights.web || highlights.mp4) : "";
      const penText = (m.home.shootout_score != null && m.away.shootout_score != null)
        ? `点球 ${m.home.shootout_score} - ${m.away.shootout_score}`
        : `半场 ${m.briefing?.halftime_score || "0-0"}`;

      const tabsHtml = TAB_DEFS.map(t => `
        <button type="button" class="nav-tab ${currentTab === t.id ? "active" : ""}" data-tab="${t.id}">${esc(t.label)}</button>
      `).join("");

      document.getElementById("hero-card").innerHTML = `
        <div class="hero-top">
          <span class="comp-label">${esc(m.competition_cn)}</span>
          <span>北京时间 ${esc(m.date_beijing)}</span>
          <div style="display:flex; gap:8px; align-items:center;">
            ${highlightsHref ? `<a class="video-link" href="${esc(highlightsHref)}" target="_blank" rel="noopener">${ICONS.play} 全场集锦</a>` : ""}
            <span class="result-tag ${res.cls}">${res.full}</span>
          </div>
        </div>

        <div class="scoreboard">
          <div class="team-block">
            ${renderCrest(m.home)}
            <div class="team-title">${esc(m.home.cn_name)}</div>
            <div class="team-sub">主场</div>
          </div>
          <div class="score-center">
            <div class="score-main" id="live-score">${m.home.score} - ${m.away.score}</div>
            <div class="score-phase" id="live-phase">全场比赛结束</div>
            <div class="score-ht">${esc(penText)}</div>
          </div>
          <div class="team-block">
            ${renderCrest(m.away)}
            <div class="team-title">${esc(m.away.cn_name)}</div>
            <div class="team-sub">客场</div>
          </div>
        </div>

        <nav class="nav-tabs" aria-label="战报分栏">${tabsHtml}</nav>
      `;

      // 更新吸顶比分栏
      document.getElementById("sticky-score").innerHTML = `
        ${m.home.logo ? `<img src="${esc(m.home.logo)}" alt="" />` : ""}
        <span>${esc(m.home.cn_name)}</span>
        <span class="sticky-digits">${m.home.score} - ${m.away.score}</span>
        <span>${esc(m.away.cn_name)}</span>
        ${m.away.logo ? `<img src="${esc(m.away.logo)}" alt="" />` : ""}
      `;
      document.getElementById("sticky-tabs").innerHTML = tabsHtml;

      renderOverviewCards(m);
      renderBriefing(m);
      renderStats(m);
      renderStandings(m);
      document.getElementById("venue-line").textContent = `比赛球场：${m.venue}`;
      renderPitchSection(m);

      const events = m.key_events || [];
      document.getElementById("timeline-content").innerHTML = events.length === 0
        ? `<p class="empty-hint">暂无关键事件记录。</p>`
        : `<ul class="timeline-list">
            ${events.map(ev => {
              const clip = getVideoById(m, ev.video_id);
              const clipHref = clip ? (clip.web || clip.mp4) : "";
              return `
                <li class="tl-item" data-pos="${ev.pos || 0}">
                  <span class="tl-min">${esc(ev.minute)}</span>
                  <span class="tl-icon">${ICONS[ev.kind] || ""}</span>
                  <div class="tl-body">
                    <div>${esc(ev.desc)}</div>
                    <div class="tl-meta">
                      <span>${esc(ev.team)} · ${esc(ev.label)}</span>
                      ${clipHref ? `<a class="video-link" href="${esc(clipHref)}" target="_blank" rel="noopener">${ICONS.play} 观看片段</a>` : ""}
                    </div>
                  </div>
                </li>
              `;
            }).join("")}
          </ul>`;

      updateTimelineAtPos(m, maxPos, maxPos);

      document.querySelectorAll(".strip-btn").forEach((btn, idx) => btn.classList.toggle("active", idx === index));
      document.querySelectorAll(".season-node[data-idx]").forEach(btn => btn.classList.toggle("active", Number(btn.dataset.idx) === index));
      if (m.id && window.history && history.replaceState) {
        history.replaceState(null, "", `#match=${m.id}`);
      }

      const sliderEl = document.getElementById("match-slider");
      sliderEl.addEventListener("input", (e) => {
        stopAutoPlay();
        updateTimelineAtPos(m, Number(e.target.value), maxPos);
      });

      document.querySelectorAll("[data-jump]").forEach(el => {
        el.addEventListener("click", () => {
          stopAutoPlay();
          updateTimelineAtPos(m, Number(el.dataset.jump), maxPos);
        });
      });

      document.getElementById("play-btn").addEventListener("click", () => {
        if (playTimer) {
          stopAutoPlay();
          return;
        }
        let cur = Number(sliderEl.value);
        if (cur >= maxPos) cur = 0;
        document.getElementById("play-btn").textContent = "暂停";
        updateTimelineAtPos(m, cur, maxPos);
        playTimer = setInterval(() => {
          cur += 1;
          updateTimelineAtPos(m, cur, maxPos);
          if (cur >= maxPos) stopAutoPlay();
        }, 160);
      });
    }

    function renderSeasonTimeline() {
      const filtersEl = document.getElementById("season-filters");
      const listEl = document.getElementById("season-timeline");
      if (!filtersEl || !listEl) return;

      const filterDefs = [
        { id: "all", label: "全部赛事" },
        { id: "league", label: "西甲" },
        { id: "ucl", label: "欧冠" },
        { id: "other", label: "杯赛/其他" }
      ];
      filtersEl.innerHTML = filterDefs.map(f => `
        <button type="button" class="pill-btn ${currentCompFilter === f.id ? "active" : ""}" data-comp-filter="${f.id}">
          ${esc(f.label)}
        </button>
      `).join("");

      const matchFilter = (compCn) => {
        if (currentCompFilter === "all") return true;
        if (currentCompFilter === "league") return (compCn || "").includes("西甲");
        if (currentCompFilter === "ucl") return (compCn || "").includes("欧冠");
        return !(compCn || "").includes("西甲") && !(compCn || "").includes("欧冠");
      };

      const upcomingHtml = (DATA.upcoming || [])
        .filter(u => matchFilter(u.competition_cn))
        .map(u => `
          <div class="season-node is-upcoming">
            <div class="sn-left">
              <div class="sn-meta">待开赛 · 北京时间 ${esc(u.date_beijing)} · ${esc(u.competition_cn)}</div>
              <div class="sn-title">${esc(u.home_cn)} vs ${esc(u.away_cn)}</div>
              <div class="sn-sub">球场：${esc(u.venue)}（赛后将自动生成战报）</div>
            </div>
            <div class="sn-right"><span class="result-tag tag-draw">预告</span></div>
          </div>
        `).join("");

      const completedHtml = DATA.matches
        .map((m, idx) => ({ m, idx }))
        .filter(({ m }) => matchFilter(m.competition_cn))
        .map(({ m, idx }) => {
          const res = RESULT_META[m.barca_result] || RESULT_META.draw;
          return `
            <button type="button" class="season-node res-${esc(m.barca_result)} ${idx === currentMatchIdx ? "active" : ""}" data-idx="${idx}">
              <div class="sn-left">
                <div class="sn-meta">${esc(m.date_beijing)} · ${esc(m.competition_cn)} · ${esc(m.venue)}</div>
                <div class="sn-title">${esc(m.briefing?.headline || `${m.home.cn_name} vs ${m.away.cn_name}`)}</div>
                <div class="sn-sub">${esc(m.home.cn_name)}（主）vs ${esc(m.away.cn_name)}（客） · 半场 ${esc(m.briefing?.halftime_score || "0-0")}</div>
              </div>
              <div class="sn-right">
                <span class="sn-score">${m.home.score} - ${m.away.score}</span>
                <span class="result-tag ${res.cls}">${res.text}</span>
              </div>
            </button>
          `;
        }).join("");

      listEl.innerHTML = `<div class="season-track">${upcomingHtml}${completedHtml || '<p class="empty-hint">该分类下暂无比赛记录。</p>'}</div>`;

      filtersEl.onclick = (e) => {
        const btn = e.target.closest("[data-comp-filter]");
        if (!btn) return;
        currentCompFilter = btn.dataset.compFilter;
        renderSeasonTimeline();
      };
      listEl.onclick = (e) => {
        const btn = e.target.closest(".season-node[data-idx]");
        if (!btn) return;
        renderMatch(Number(btn.dataset.idx));
        switchTab("overview");
        window.scrollTo({ top: 0, behavior: "smooth" });
      };
    }

    function init() {
      document.getElementById("updated-pill").textContent = `最近同步：${DATA.updated_at || "--"} (北京时间)`;
      const strip = document.getElementById("match-strip");
      if (!DATA.matches || DATA.matches.length === 0) {
        document.getElementById("hero-card").innerHTML = `<p class="empty-hint">暂无比赛数据，请先运行 python update.py。</p>`;
        return;
      }

      strip.innerHTML = DATA.matches.map((m, idx) => {
        const res = RESULT_META[m.barca_result] || RESULT_META.draw;
        return `
          <button type="button" class="strip-btn" data-idx="${idx}">
            <div class="strip-top">
              <span>${esc((m.date_beijing || "").slice(5, 10))} · ${esc(m.competition_cn.replace("西班牙足球甲级联赛", "西甲").replace("欧洲冠军联赛", "欧冠"))}</span>
              <span class="strip-dot ${res.dot}" title="${res.full}"></span>
            </div>
            <div class="strip-teams">${esc(m.home.cn_name)} ${m.home.score}-${m.away.score} ${esc(m.away.cn_name)}</div>
          </button>
        `;
      }).join("");

      strip.addEventListener("click", (e) => {
        const btn = e.target.closest(".strip-btn");
        if (!btn) return;
        renderMatch(Number(btn.dataset.idx));
      });

      // 全局事件委托：Tab 切换 & 球员点击 & 数据标签切换
      document.addEventListener("click", (e) => {
        const tabBtn = e.target.closest("[data-tab]");
        if (tabBtn) {
          switchTab(tabBtn.dataset.tab);
          return;
        }
        const playerBtn = e.target.closest("[data-player-id]");
        if (playerBtn) {
          openPlayerModal(playerBtn.dataset.playerId);
          return;
        }
        const statBtn = e.target.closest("[data-group]");
        if (statBtn) {
          currentStatGroup = statBtn.dataset.group;
          renderStats(DATA.matches[currentMatchIdx]);
        }
      });

      document.getElementById("depth-slider").addEventListener("input", (e) => {
        currentDepth = Number(e.target.value);
        renderBriefing(DATA.matches[currentMatchIdx]);
      });

      const modal = document.getElementById("player-modal");
      document.getElementById("modal-close").addEventListener("click", () => modal.classList.remove("open"));
      modal.addEventListener("click", (e) => { if (e.target === modal) modal.classList.remove("open"); });

      // 吸顶导航观察
      const heroEl = document.getElementById("hero-card");
      const stickyBar = document.getElementById("sticky-bar");
      if ("IntersectionObserver" in window) {
        new IntersectionObserver(([entry]) => {
          stickyBar.classList.toggle("visible", !entry.isIntersecting);
        }, { threshold: 0.05 }).observe(heroEl);
      }

      renderSeasonTimeline();
      const hashMatch = location.hash.match(/match=(\\d+)/);
      const startIdx = hashMatch ? Math.max(0, DATA.matches.findIndex(m => m.id === hashMatch[1])) : 0;
      renderMatch(startIdx);
    }

    init();
  </script>
</body>
</html>
"""


def build_site() -> Path:
    if not DATA_FILE.exists():
        raise FileNotFoundError(f"找不到数据文件：{DATA_FILE}，请先运行 scripts/fetch_matches.py")

    data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    players = merged_profiles()

    safe_matches = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    safe_players = json.dumps(players, ensure_ascii=False).replace("</", "<\\/")
    html = (
        HTML_TEMPLATE
        .replace("__MATCHES_JSON__", safe_matches)
        .replace("__PLAYERS_JSON__", safe_players)
    )

    OUT_HTML.parent.mkdir(parents=True, exist_ok=True)
    OUT_HTML.write_text(html, encoding="utf-8")
    print(f"网页已生成：{OUT_HTML}")
    return OUT_HTML


if __name__ == "__main__":
    build_site()
