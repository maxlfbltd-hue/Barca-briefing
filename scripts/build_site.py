"""将 data/matches.json 与 data/players.json 渲染为静态网页 docs/index.html。"""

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
  <link rel="stylesheet" href="assets/style.css" />
</head>
<body>
  <div class="top-accent"></div>

  <main class="container">
    <header class="masthead">
      <div class="brand">
        <div class="brand-mark">FCB</div>
        <div>
          <h1 class="brand-title">巴塞罗那全场战报</h1>
          <p class="brand-sub">赛后自动归档 · 实时进程回放、技术统计、2D 阵容与比赛片段</p>
        </div>
      </div>
      <div class="masthead-meta" id="updated-pill">最近同步：--</div>
    </header>

    <nav class="match-strip" id="match-strip" aria-label="近期比赛列表"></nav>

    <section class="hero-card" id="hero-card"></section>

    <section class="grid-main">
      <article class="card">
        <div class="card-head">
          <h2 class="card-title">全场复盘</h2>
          <div class="depth-control">
            <span>篇幅</span>
            <input type="range" id="depth-slider" class="depth-slider" min="1" max="3" step="1" value="3" />
            <span id="depth-label">全景</span>
          </div>
        </div>
        <div id="briefing-content"></div>
      </article>

      <article class="card">
        <div class="card-head">
          <h2 class="card-title">关键事件与视频片段</h2>
          <span class="masthead-meta" id="timeline-filter-hint">全部事件</span>
        </div>
        <div id="timeline-content"></div>
      </article>
    </section>

    <section class="card">
      <div class="card-head">
        <h2 class="card-title">技术统计</h2>
        <div class="tabs" id="stat-tabs"></div>
      </div>
      <div id="stats-content"></div>
    </section>

    <!-- 网页下方：两队 2D 阵容球场图 -->
    <section class="card">
      <div class="card-head">
        <h2 class="card-title">双方 2D 首发阵容（点击球员查看档案）</h2>
        <span class="masthead-meta" id="venue-line"></span>
      </div>
      <div id="pitch-section"></div>
    </section>

    <!-- 赛季战报时间线 -->
    <section class="card">
      <div class="card-head season-timeline-head">
        <h2 class="card-title">赛季战报时间线（点击任意场次切换查看）</h2>
        <div class="season-filters" id="season-filters"></div>
      </div>
      <div id="season-timeline"></div>
    </section>

    <footer class="site-footer">
      <span>FC Barcelona Match Briefing Archive</span>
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

    const RESULT_META = {
      win:  { text: "胜", full: "巴萨获胜", cls: "tag-win", dot: "dot-win" },
      draw: { text: "平", full: "双方战平", cls: "tag-draw", dot: "dot-draw" },
      loss: { text: "负", full: "巴萨落败", cls: "tag-loss", dot: "dot-loss" }
    };

    const DEPTH_NAMES = { "1": "速览", "2": "标准", "3": "全景" };

    const ICONS = {
      goal: `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#d4af37" stroke-width="2"><circle cx="12" cy="12" r="9"/><path d="M12 7l3 2.2-1.1 3.5h-3.8L9 9.2 12 7z"/></svg>`,
      miss: `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#94a3b8" stroke-width="2"><circle cx="12" cy="12" r="9"/><path d="M9 9l6 6M15 9l-6 6"/></svg>`,
      yellow: `<svg width="14" height="16" viewBox="0 0 16 20"><rect x="2" y="1" width="12" height="18" rx="2" fill="#eab308"/></svg>`,
      red: `<svg width="14" height="16" viewBox="0 0 16 20"><rect x="2" y="1" width="12" height="18" rx="2" fill="#ef4444"/></svg>`,
      sub: `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#38bdf8" stroke-width="2"><path d="M7 16V4m0 0L3 8m4-4l4 4M17 8v12m0 0l4-4m-4 4l-4-4"/></svg>`,
      play: `<svg width="11" height="11" viewBox="0 0 24 24" fill="currentColor"><path d="M8 5v14l11-7z"/></svg>`
    };

    let currentMatchIdx = 0;
    let currentStatGroup = "all";
    let currentDepth = 3;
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

    function stopAutoPlay() {
      if (playTimer) {
        clearInterval(playTimer);
        playTimer = null;
      }
      const btn = document.getElementById("play-btn");
      if (btn) btn.textContent = "自动回放";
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
          if (offset <= regLen) {
            return { label: `${p.start_base + offset}'`, phase };
          }
          return { label: `${p.end_base}'+${offset - regLen}'`, phase: `${phase}补时` };
        }
      }
      return { label: "终场", phase: "全场比赛结束" };
    }

    function getVideoById(match, vid) {
      if (!vid) return null;
      return (match.videos || []).find(v => v.id === vid) || null;
    }

    function updateTimelineAtPos(match, posVal, maxPos) {
      const slider = document.getElementById("match-slider");
      if (slider) slider.value = posVal;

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

      document.getElementById("live-score").textContent = `${hScore} - ${aScore}`;
      const clk = formatClockFromPos(match, posVal);
      document.getElementById("live-phase").textContent =
        posVal >= maxPos ? "全场比赛结束" : `${clk.phase} · ${clk.label}`;

      // 攻势与节奏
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

      // 提取当前分钟及附近文字直播
      const commentary = match.commentary || [];
      let activeLines = commentary.filter(c => c.pos === posVal && c.cn);
      if (activeLines.length === 0) {
        const recent = commentary.filter(c => c.pos <= posVal && c.cn).slice(-2);
        activeLines = recent;
      }

      // 匹配当前分钟附近是否有关键视频片段
      const nearClip = (match.videos || []).find(
        v => v.pos != null && Math.abs(v.pos - posVal) <= 1
      );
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
          <div class="readout-note">推进与节奏依据双方射门、角球、前场任意球等事件密度推算，供复盘参考。</div>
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

    function renderBriefing(match) {
      const b = match.briefing || {};
      const parts = [
        `<h3 class="report-headline">${esc(b.headline || "")}</h3>`,
        `<div class="report-section"><div class="report-subhead">比赛导语</div><p class="report-p">${esc(b.lead || "")}</p></div>`
      ];
      if (currentDepth >= 2) {
        parts.push(
          `<div class="report-section"><div class="report-subhead">上半场走势</div><p class="report-p">${esc(b.first_half || "")}</p></div>`,
          `<div class="report-section"><div class="report-subhead">下半场与换人</div><p class="report-p">${esc(b.second_half || "")}</p></div>`
        );
      }
      if (currentDepth >= 3 && (b.tactical_points || []).length > 0) {
        parts.push(
          `<div class="report-section"><div class="report-subhead">数据与战术观察</div><ul class="tactical-list">${(b.tactical_points || []).map(p => `<li>${esc(p)}</li>`).join("")}</ul></div>`
        );
      }
      document.getElementById("briefing-content").innerHTML = parts.join("");
    }

    function renderStats(match) {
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
                <span class="stat-num">${esc(s.home_display)}</span>
                <span class="stat-name">${esc(s.label)}</span>
                <span class="stat-num">${esc(s.away_display)}</span>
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
        // 兜底按位置粗分四线
        const gk = starters.filter(p => p.pos === "G" || p.pos === "GK");
        const df = starters.filter(p => ["CD-L","CD-R","CD","CB","LB","RB","LWB","RWB","D","SW"].includes(p.pos));
        const fw = starters.filter(p => ["CF","CF-L","CF-R","F","ST","LW","RW","LF","RF"].includes(p.pos));
        const mf = starters.filter(p => !gk.includes(p) && !df.includes(p) && !fw.includes(p));
        lines = [gk, df, mf, fw].filter(l => l.length > 0);
      }

      const nodes = [];
      const lineCount = lines.length;
      lines.forEach((group, li) => {
        // 主队在左半场 (x: 6% -> 43%)，客队在右半场 (x: 94% -> 57%)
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
          <button type="button" class="pitch-node ${isBarca ? "is-barca" : ""}" style="left:${node.x}%; top:${node.y}%;" data-player-id="${esc(p.id)}" data-side="${isBarca ? 'barca' : 'opp'}">
            <div class="avatar-circle">
              ${renderAvatarInner(p)}
              ${badge ? `<span class="pitch-stat-dot">${esc(badge)}</span>` : ""}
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
            <!-- 左禁区 -->
            <rect x="18" y="138" width="132" height="286" fill="none" stroke="rgba(255,255,255,0.28)" stroke-width="2" />
            <rect x="18" y="206" width="46" height="150" fill="none" stroke="rgba(255,255,255,0.28)" stroke-width="2" />
            <!-- 右禁区 -->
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
            <div class="modal-name">${esc(p.name)}</div>
            <div class="modal-sub">
              ${flagHtml}
              <span>${esc(prof.citizenship_cn || "国籍未收录")}</span>
              <span>·</span>
              <span>#${esc(p.jersey || "-")} ${esc(p.pos_cn)}</span>
            </div>
          </div>
        </div>

        <div class="info-grid">
          <div class="info-cell">
            <div class="info-label">所属俱乐部</div>
            <div class="info-val">${esc(p.club || "未收录")}</div>
          </div>
          <div class="info-cell">
            <div class="info-label">年龄 / 出生日期</div>
            <div class="info-val">${esc(ageText)}</div>
          </div>
          <div class="info-cell">
            <div class="info-label">参考身价</div>
            <div class="info-val">${esc(prof.market_value || "未收录（可手动补充）")}</div>
          </div>
          <div class="info-cell">
            <div class="info-label">身高 / 体重</div>
            <div class="info-val">${esc(bodySpec)}</div>
          </div>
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
      const goals = (m.key_events || []).filter(e => e.kind === "goal");
      const highlights = (m.videos || []).find(v => v.kind === "highlights");
      const highlightsHref = highlights ? (highlights.web || highlights.mp4) : "";

      const penText = (m.home.shootout_score != null && m.away.shootout_score != null)
        ? `点球 ${m.home.shootout_score} - ${m.away.shootout_score}`
        : `半场 ${m.briefing?.halftime_score || "0-0"}`;

      // 生成攻势条（约 45 根采样柱）
      const mom = m.replay?.momentum || [];
      const step = Math.max(1, Math.floor(mom.length / 48));
      const momBars = [];
      for (let i = 0; i < mom.length; i += step) {
        const val = mom[i] || 0;
        const pct = Math.min(100, Math.round((Math.abs(val) / 5) * 100));
        momBars.push(`<div class="mom-bar">${
          val >= 0
            ? `<div class="mom-fill-up" style="height:${Math.max(8, pct)}%"></div>`
            : `<div class="mom-fill-down" style="height:${Math.max(8, pct)}%"></div>`
        }</div>`);
      }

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

        <div class="scrubber-box">
          <div class="scrubber-header">
            <div class="scrubber-title">比赛进程逐分钟回放（蓝色=巴萨攻势 · 红色=对手攻势）</div>
            <div class="scrubber-controls">
              <button type="button" class="pill-btn" data-jump="0">开球</button>
              <button type="button" class="pill-btn" data-jump="${(m.replay?.periods?.[1]?.start_pos) || 45}">半场</button>
              <button type="button" class="pill-btn" data-jump="${maxPos}">终场</button>
              <button type="button" class="pill-btn" id="play-btn">自动回放</button>
            </div>
          </div>
          <div class="momentum-strip">${momBars.join("")}</div>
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
        </div>
      `;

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

      renderBriefing(m);
      renderStats(m);
      document.getElementById("venue-line").textContent = `比赛球场：${m.venue}`;
      renderPitchSection(m);
      updateTimelineAtPos(m, maxPos, maxPos);

      document.querySelectorAll(".strip-btn").forEach((btn, idx) => {
        btn.classList.toggle("active", idx === index);
      });
      document.querySelectorAll(".season-node[data-idx]").forEach((btn) => {
        btn.classList.toggle("active", Number(btn.dataset.idx) === index);
      });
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

      document.getElementById("depth-slider").addEventListener("input", (e) => {
        currentDepth = Number(e.target.value);
        document.getElementById("depth-label").textContent = DEPTH_NAMES[String(currentDepth)] || "全景";
        renderBriefing(DATA.matches[currentMatchIdx]);
      });

      document.getElementById("stat-tabs").addEventListener("click", (e) => {
        const btn = e.target.closest("[data-group]");
        if (!btn) return;
        currentStatGroup = btn.dataset.group;
        renderStats(DATA.matches[currentMatchIdx]);
      });

      document.getElementById("pitch-section").addEventListener("click", (e) => {
        const btn = e.target.closest("[data-player-id]");
        if (!btn) return;
        openPlayerModal(btn.dataset.playerId);
      });

      const modal = document.getElementById("player-modal");
      document.getElementById("modal-close").addEventListener("click", () => modal.classList.remove("open"));
      modal.addEventListener("click", (e) => {
        if (e.target === modal) modal.classList.remove("open");
      });

      renderSeasonTimeline();

      // 支持通过链接 #match=<id> 直接打开指定场次
      const hashMatch = location.hash.match(/match=(\\d+)/);
      const startIdx = hashMatch
        ? Math.max(0, DATA.matches.findIndex(m => m.id === hashMatch[1]))
        : 0;
      renderMatch(startIdx);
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
            <div class="sn-right">
              <span class="result-tag tag-draw">预告</span>
            </div>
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
        window.scrollTo({ top: 0, behavior: "smooth" });
      };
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
