"""抓取巴塞罗那（FC Barcelona）最新已完赛比赛并生成结构化中文战报数据。

仅依赖 Python 标准库，无需安装第三方包，无需 API Key。
数据来源：ESPN 公开足球接口（Team ID 83 = FC Barcelona）。
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from scripts.commentary import build_clock, build_commentary, build_videos, parse_clock
from scripts.i18n import to_cn_league, to_cn_pos, to_cn_team
from scripts.players import ensure_profiles

TEAM_ID = "83"
BASE_URL = "https://site.api.espn.com/apis/site/v2/sports/soccer/all"
SCHEDULE_URL = f"{BASE_URL}/teams/{TEAM_ID}/schedule"
SUMMARY_URL_TMPL = f"{BASE_URL}/summary?event={{event_id}}"

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_FILE = ROOT_DIR / "data" / "matches.json"
MAX_STORED_MATCHES = 50
INITIAL_FETCH_LIMIT = 15
SCHEMA_VERSION = 4

BEIJING_TZ = timezone(timedelta(hours=8))

STAT_GROUPS = [
    (
        "attack",
        "进攻表现",
        [
            ("totalShots", "射门次数", ""),
            ("shotsOnTarget", "射正次数", ""),
            ("shotPct", "射正率", "%_ratio"),
            ("wonCorners", "角球", ""),
            ("offsides", "越位", ""),
        ],
    ),
    (
        "passing",
        "传控组织",
        [
            ("possessionPct", "控球率", "%"),
            ("accuratePasses", "成功传球", ""),
            ("totalPasses", "总传球数", ""),
            ("passPct", "传球成功率", "%_ratio"),
            ("accurateCrosses", "成功传中", ""),
            ("accurateLongBalls", "成功长传", ""),
        ],
    ),
    (
        "defense",
        "防守与纪律",
        [
            ("effectiveTackles", "成功抢断", ""),
            ("interceptions", "拦截", ""),
            ("effectiveClearance", "解围", ""),
            ("saves", "门将扑救", ""),
            ("foulsCommitted", "犯规", ""),
            ("yellowCards", "黄牌", ""),
            ("redCards", "红牌", ""),
        ],
    ),
]


def http_get_json(url: str, timeout: int = 15) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "BarcaBriefingBot/4.0 (+https://github.com)"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def format_beijing_time(iso_utc: str) -> str:
    try:
        dt = datetime.fromisoformat(iso_utc.replace("Z", "+00:00"))
        return dt.astimezone(BEIJING_TZ).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return iso_utc


def parse_score_int(score_obj: Any) -> int:
    if isinstance(score_obj, dict):
        val = score_obj.get("value")
        if val is not None:
            return int(round(float(val)))
        disp = score_obj.get("displayValue", "0")
        return int(disp) if str(disp).isdigit() else 0
    if isinstance(score_obj, (int, float)):
        return int(score_obj)
    if isinstance(score_obj, str) and score_obj.isdigit():
        return int(score_obj)
    return 0


def parse_shootout(score_obj: Any) -> int | None:
    if isinstance(score_obj, dict) and score_obj.get("shootoutScore") is not None:
        return int(round(float(score_obj["shootoutScore"])))
    return None


def extract_key_events(
    summary: dict[str, Any],
    clock: Any,
    home_name: str,
    away_name: str,
) -> list[dict[str, Any]]:
    events_out: list[dict[str, Any]] = []
    cur_period = 1
    for ev in summary.get("keyEvents", []):
        type_text = (ev.get("type") or {}).get("text", "")
        type_lower = type_text.lower()
        minute_disp = (ev.get("clock") or {}).get("displayValue", "")
        detail = ev.get("text") or ""

        if "second half" in detail.lower() or type_lower == "start 2nd half":
            cur_period = 2
            continue

        parsed = parse_clock(minute_disp)
        explicit = (ev.get("period") or {}).get("number")
        if explicit:
            cur_period = max(cur_period, int(explicit))
        if parsed:
            base_min, added_min = parsed
            period = int(explicit) if explicit else (2 if base_min > 45 and cur_period == 2 else (1 if base_min <= 45 and cur_period == 1 else cur_period))
            pos = clock.to_pos(period, base_min, added_min)
        else:
            base_min, added_min, period, pos = 0, 0, cur_period, 0

        team_raw = (ev.get("team") or {}).get("displayName", "")
        team_cn = to_cn_team(team_raw) if team_raw else ""
        participants = [
            (p.get("athlete") or {}).get("displayName", "")
            for p in ev.get("participants", [])
            if (p.get("athlete") or {}).get("displayName")
        ]

        if "goal" in type_lower or "penalty - scored" in type_lower:
            kind = "goal"
            if "penalty" in type_lower:
                label = "点球破门"
            elif "own goal" in type_lower:
                label = "乌龙球"
            elif "header" in type_lower:
                label = "头球破门"
            else:
                label = "破门得分"
            scorer = participants[0] if len(participants) >= 1 else ""
            assister = participants[1] if len(participants) >= 2 else ""
            if scorer and assister:
                cn_desc = f"{scorer} {label}（{assister} 助攻）"
            elif scorer:
                cn_desc = f"{scorer} {label}"
            else:
                cn_desc = f"{team_cn} {label}"
        elif "penalty - missed" in type_lower or "penalty - saved" in type_lower:
            kind = "miss"
            label = "错失点球"
            player = participants[0] if participants else ""
            cn_desc = f"{player} 主罚点球未能命中" if player else f"{team_cn} 错失点球良机"
        elif "red card" in type_lower:
            kind = "red"
            label = "红牌"
            player = participants[0] if participants else ""
            cn_desc = f"{player} 被红牌罚下" if player else f"{team_cn} 吃到红牌"
        elif "yellow card" in type_lower:
            kind = "yellow"
            label = "黄牌"
            player = participants[0] if participants else ""
            cn_desc = f"{player} 领到黄牌" if player else f"{team_cn} 领到黄牌"
        elif "substitution" in type_lower:
            kind = "sub"
            label = "换人"
            sub_in = participants[0] if len(participants) >= 1 else ""
            sub_out = participants[1] if len(participants) >= 2 else ""
            if sub_in and sub_out:
                injury_note = "（因伤替换）" if "injury" in detail.lower() else ""
                cn_desc = f"{sub_in} 替补登场，换下 {sub_out}{injury_note}"
            else:
                cn_desc = f"{team_cn} 进行人员调整"
        else:
            continue

        events_out.append(
            {
                "minute": minute_disp or "-",
                "base_min": base_min,
                "added_min": added_min,
                "pos": pos,
                "half": 1 if period == 1 else 2,
                "kind": kind,
                "label": label,
                "team": team_cn,
                "is_home": team_raw == home_name,
                "is_away": team_raw == away_name,
                "is_barca": team_raw == "Barcelona",
                "players": participants,
                "desc": cn_desc,
                "video_id": "",
            }
        )
    return events_out


def extract_stats(summary: dict[str, Any], home_name: str, away_name: str) -> dict[str, Any]:
    teams = (summary.get("boxscore") or {}).get("teams") or []
    by_team: dict[str, dict[str, str]] = {}
    for t in teams:
        t_name = (t.get("team") or {}).get("displayName", "")
        stat_map = {s.get("name", ""): s.get("displayValue", "") for s in t.get("statistics", [])}
        by_team[t_name] = stat_map

    home_stats = by_team.get(home_name, {})
    away_stats = by_team.get(away_name, {})
    flat_map: dict[str, dict[str, Any]] = {}
    groups_out: list[dict[str, Any]] = []

    if not home_stats and not away_stats:
        return {"groups": [], "flat": {}}

    for group_id, group_title, definitions in STAT_GROUPS:
        rows: list[dict[str, Any]] = []
        for key, cn_label, unit in definitions:
            h_raw = home_stats.get(key)
            a_raw = away_stats.get(key)
            if h_raw is None or a_raw is None:
                continue
            try:
                h_num = float(str(h_raw).replace("%", ""))
                a_num = float(str(a_raw).replace("%", ""))
            except ValueError:
                continue

            if key == "shotPct":
                try:
                    h_sot = float(home_stats.get("shotsOnTarget", 0))
                    h_sh = float(home_stats.get("totalShots", 0))
                    a_sot = float(away_stats.get("shotsOnTarget", 0))
                    a_sh = float(away_stats.get("totalShots", 0))
                    if h_sh > 0:
                        h_num = (h_sot / h_sh) * 100
                    if a_sh > 0:
                        a_num = (a_sot / a_sh) * 100
                    h_disp = f"{h_num:.0f}%"
                    a_disp = f"{a_num:.0f}%"
                except Exception:
                    h_disp = f"{h_num:.0f}%"
                    a_disp = f"{a_num:.0f}%"
            elif unit == "%_ratio":
                if h_num <= 1.0 and a_num <= 1.0:
                    h_num *= 100
                    a_num *= 100
                h_disp = f"{h_num:.0f}%"
                a_disp = f"{a_num:.0f}%"
            elif unit == "%":
                h_disp = f"{h_num:.1f}%"
                a_disp = f"{a_num:.1f}%"
            else:
                h_disp = f"{int(round(h_num))}"
                a_disp = f"{int(round(a_num))}"

            total = h_num + a_num
            h_pct = round((h_num / total) * 100, 1) if total > 0 else 50.0
            a_pct = round(100.0 - h_pct, 1)

            row = {
                "key": key,
                "label": cn_label,
                "home_display": h_disp,
                "away_display": a_disp,
                "home_num": round(h_num, 1),
                "away_num": round(a_num, 1),
                "home_pct": h_pct,
                "away_pct": a_pct,
            }
            rows.append(row)
            flat_map[key] = row

        if rows:
            groups_out.append({"id": group_id, "title": group_title, "rows": rows})

    return {"groups": groups_out, "flat": flat_map}


def compute_player_rating(
    p: dict[str, Any],
    team_result: str,
    team_conceded: int,
    is_starter: bool,
) -> float:
    """基于官方个人数据计算透明评分（0.0-10.0）。"""
    score = 6.4 if is_starter else 6.1
    score += p["goals"] * 1.15
    score += p["assists"] * 0.70
    score += p["shots_on_target"] * 0.20
    score += max(0, p["shots"] - p["shots_on_target"]) * 0.05
    if p["pos"] in ("G", "GK"):
        score += p["saves"] * 0.25
    if team_conceded == 0 and is_starter:
        if p["pos"] in ("G", "GK", "CD-L", "CD-R", "CD", "CB", "LB", "RB", "LWB", "RWB", "D", "SW"):
            score += 0.45
        else:
            score += 0.15
    elif team_conceded >= 3 and p["pos"] in ("G", "GK", "CD-L", "CD-R", "CD", "CB", "LB", "RB"):
        score -= 0.30
    score -= p["yellow"] * 0.30
    score -= p["red"] * 1.50
    if team_result == "win":
        score += 0.20
    elif team_result == "loss":
        score -= 0.15
    return round(max(4.5, min(9.9, score)), 1)


def extract_rosters(
    summary: dict[str, Any],
    home_info: dict[str, Any],
    away_info: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    rosters_out: dict[str, Any] = {
        "home": {"formation": "", "starters": [], "subs_used": [], "bench": []},
        "away": {"formation": "", "starters": [], "subs_used": [], "bench": []},
    }
    h_score = home_info["score"]
    a_score = away_info["score"]
    home_res = "win" if h_score > a_score else ("loss" if h_score < a_score else "draw")
    away_res = "win" if a_score > h_score else ("loss" if a_score < h_score else "draw")

    all_active: list[dict[str, Any]] = []

    for r in summary.get("rosters", []):
        t_name = (r.get("team") or {}).get("displayName", "")
        side = "home" if t_name == home_info["name"] else ("away" if t_name == away_info["name"] else None)
        if not side:
            continue

        team_res = home_res if side == "home" else away_res
        team_conceded = a_score if side == "home" else h_score
        formation = r.get("formation") or ""
        starters: list[dict[str, Any]] = []
        subs_used: list[dict[str, Any]] = []
        bench: list[dict[str, Any]] = []

        for p in r.get("roster", []):
            ath = p.get("athlete") or {}
            stats = {s.get("name", ""): s.get("displayValue", "0") for s in p.get("stats", [])}
            pos_abbr = (p.get("position") or {}).get("abbreviation", "")
            is_starter = bool(p.get("starter"))
            is_sub_in = bool(p.get("subbedIn"))
            player_obj: dict[str, Any] = {
                "id": str(ath.get("id", "")),
                "name": ath.get("displayName", ""),
                "jersey": str(p.get("jersey", "")),
                "pos": pos_abbr,
                "pos_cn": to_cn_pos(pos_abbr),
                "formation_place": int(p.get("formationPlace")) if str(p.get("formationPlace", "")).isdigit() else 99,
                "club": to_cn_team(t_name),
                "side": side,
                "goals": int(float(stats.get("totalGoals", "0") or 0)),
                "assists": int(float(stats.get("goalAssists", "0") or 0)),
                "shots": int(float(stats.get("totalShots", "0") or 0)),
                "shots_on_target": int(float(stats.get("shotsOnTarget", "0") or 0)),
                "saves": int(float(stats.get("saves", "0") or 0)),
                "yellow": int(float(stats.get("yellowCards", "0") or 0)),
                "red": int(float(stats.get("redCards", "0") or 0)),
            }
            if is_starter or is_sub_in:
                player_obj["rating"] = compute_player_rating(player_obj, team_res, team_conceded, is_starter)
                all_active.append(player_obj)
            else:
                player_obj["rating"] = None

            if is_starter:
                starters.append(player_obj)
            elif is_sub_in:
                subs_used.append(player_obj)
            else:
                bench.append(player_obj)

        starters.sort(key=lambda x: x["formation_place"])
        rosters_out[side] = {
            "formation": formation,
            "starters": starters,
            "subs_used": subs_used,
            "bench": bench,
        }

    mvp: dict[str, Any] | None = None
    if all_active:
        best = max(
            all_active,
            key=lambda x: (
                x.get("rating") or 0,
                x["goals"],
                x["assists"],
                1 if x["club"] == "巴塞罗那" else 0,
            ),
        )
        best["is_mvp"] = True
        mvp = {
            "id": best["id"],
            "name": best["name"],
            "jersey": best["jersey"],
            "pos_cn": best["pos_cn"],
            "club": best["club"],
            "rating": best["rating"],
            "goals": best["goals"],
            "assists": best["assists"],
            "shots": best["shots"],
            "shots_on_target": best["shots_on_target"],
            "saves": best["saves"],
        }

    return rosters_out, mvp


def extract_last_five(summary: dict[str, Any], home_name: str, away_name: str) -> dict[str, list[dict[str, str]]]:
    out: dict[str, list[dict[str, str]]] = {"home": [], "away": []}
    for item in summary.get("lastFiveGames", []):
        t_name = (item.get("team") or {}).get("displayName", "")
        side = "home" if t_name == home_name else ("away" if t_name == away_name else None)
        if not side:
            continue
        forms: list[dict[str, str]] = []
        for ev in item.get("events", [])[:5]:
            opp_name = (ev.get("opponent") or {}).get("displayName", "")
            forms.append(
                {
                    "result": (ev.get("gameResult") or "").upper(),
                    "score": ev.get("score") or "",
                    "opponent_cn": to_cn_team(opp_name),
                    "date": (ev.get("gameDate") or "")[:10],
                }
            )
        out[side] = forms
    return out


def extract_standings(summary: dict[str, Any], league_name: str) -> dict[str, Any] | None:
    st = summary.get("standings")
    if not isinstance(st, dict):
        return None
    groups = st.get("groups") or []
    if not groups:
        return None
    g = groups[0]
    entries = (g.get("standings") or {}).get("entries") or []
    if not entries:
        return None

    is_ucl = "champions" in (league_name or "").lower()
    rows: list[dict[str, Any]] = []
    for idx, e in enumerate(entries, 1):
        stat_map = {s.get("name", ""): s.get("displayValue", "") for s in e.get("stats", [])}
        rank_raw = stat_map.get("rank", str(idx))
        rank = int(rank_raw) if str(rank_raw).isdigit() else idx
        team_en = e.get("team") if isinstance(e.get("team"), str) else (e.get("team") or {}).get("displayName", "")
        tid = str(e.get("id", ""))

        zone = ""
        if is_ucl:
            if rank <= 8:
                zone = "ucl"
            elif rank <= 24:
                zone = "playoff"
        else:
            if rank <= 4:
                zone = "ucl"
            elif rank <= 6:
                zone = "uel"
            elif rank >= 18:
                zone = "relegation"

        rows.append(
            {
                "rank": rank,
                "id": tid,
                "team_en": team_en,
                "team_cn": to_cn_team(team_en),
                "gp": stat_map.get("gamesPlayed", "0"),
                "w": stat_map.get("wins", "0"),
                "d": stat_map.get("ties", "0"),
                "l": stat_map.get("losses", "0"),
                "gd": stat_map.get("pointDifferential", "0"),
                "pts": stat_map.get("points", "0"),
                "zone": zone,
            }
        )

    rows.sort(key=lambda r: r["rank"])
    return {
        "title": f"{to_cn_league(league_name)}积分榜",
        "is_ucl": is_ucl,
        "rows": rows,
    }


def generate_editorial_report(match: dict[str, Any]) -> dict[str, Any]:
    """基于真实比分、逐分钟事件、换人、阵型、技术统计、近况与积分榜，生成多段落深度中文战报。"""
    home = match["home"]
    away = match["away"]
    barca_is_home = home["is_barca"]
    barca = home if barca_is_home else away
    opp = away if barca_is_home else home
    venue_role = "主场" if barca_is_home else "客场"
    comp = match["competition_cn"]
    events = match.get("key_events", [])
    commentary = match.get("commentary", [])
    goals = [e for e in events if e["kind"] == "goal"]
    subs = [e for e in events if e["kind"] == "sub"]
    cards = [e for e in events if e["kind"] in ("yellow", "red")]

    ht_home = sum(1 for g in goals if g["half"] == 1 and g["is_home"])
    ht_away = sum(1 for g in goals if g["half"] == 1 and g["is_away"])
    ht_score_str = f"{ht_home}-{ht_away}"

    barca_score_str = f"{barca['score']}-{opp['score']}"
    res = match["barca_result"]

    barca_side = "home" if barca_is_home else "away"
    opp_side = "away" if barca_is_home else "home"
    barca_players = match["rosters"][barca_side]["starters"] + match["rosters"][barca_side]["subs_used"]
    opp_players = match["rosters"][opp_side]["starters"] + match["rosters"][opp_side]["subs_used"]
    scorers = sorted([p for p in barca_players if p["goals"] > 0], key=lambda x: x["goals"], reverse=True)
    opp_scorers = sorted([p for p in opp_players if p["goals"] > 0], key=lambda x: x["goals"], reverse=True)
    assisters = sorted([p for p in barca_players if p["assists"] > 0], key=lambda x: x["assists"], reverse=True)
    keepers = [p for p in barca_players if p["pos"] in ("G", "GK") and p["saves"] > 0]
    opp_keepers = [p for p in opp_players if p["pos"] in ("G", "GK") and p["saves"] > 0]

    # 1. 标题
    if res == "win":
        tag_phrase = "大胜" if barca["score"] - opp["score"] >= 3 else "力克"
        if scorers and scorers[0]["goals"] >= 3:
            headline = f"{scorers[0]['name']} 戴帽，巴塞罗那{venue_role} {barca_score_str} {tag_phrase}{opp['cn_name']}"
        elif scorers and scorers[0]["goals"] == 2:
            headline = f"{scorers[0]['name']} 梅开二度，巴塞罗那{venue_role} {barca_score_str} {tag_phrase}{opp['cn_name']}"
        else:
            headline = f"巴塞罗那{venue_role} {barca_score_str} {tag_phrase}{opp['cn_name']}"
    elif res == "draw":
        headline = f"巴塞罗那{venue_role} {barca_score_str} 战平{opp['cn_name']}，双方各取一分"
    else:
        headline = f"巴塞罗那{venue_role} {barca_score_str} 不敌{opp['cn_name']}"

    # 2. 比赛导语（结合走势判断：逆转 / 绝杀 / 零封 / 对攻）
    late_barca_goals = [g for g in goals if g["is_barca"] and g["base_min"] >= 80]
    barca_ht = ht_home if barca_is_home else ht_away
    opp_ht = ht_away if barca_is_home else ht_home
    narrative_angle = ""
    if res == "win" and barca_ht < opp_ht:
        narrative_angle = "巴萨在半场落后的情况下完成逆转，"
    elif res == "win" and opp["score"] == 0:
        narrative_angle = "巴萨在攻防两端展现出极强统治力，以零封方式拿下胜利，"
    elif res == "win" and late_barca_goals and (barca["score"] - opp["score"] == 1):
        narrative_angle = f"凭借 {late_barca_goals[-1]['minute']} 的关键绝杀，"
    elif len(goals) >= 4:
        narrative_angle = "双方联手献上一场高节奏进球大战，"

    lead_p1 = (
        f"北京时间 {match['date_beijing']}，{comp}迎来焦点交锋，巴塞罗那{venue_role}坐镇"
        f" {match['venue']} 迎战{opp['cn_name']}。{narrative_angle}双方半场战成 {ht_score_str}，"
        f"全场比赛结束后比分定格在 {home['cn_name']} {home['score']}-{away['score']} {away['cn_name']}。"
    )
    if home.get("shootout_score") is not None and away.get("shootout_score") is not None:
        lead_p1 += f"点球大战中双方战成 {home['shootout_score']}-{away['shootout_score']}。"

    lead_parts = [lead_p1]
    scorer_bits: list[str] = []
    if scorers:
        b_txt = "、".join(f"{p['name']}（{p['goals']}球）" if p["goals"] > 1 else p["name"] for p in scorers)
        scorer_bits.append(f"巴塞罗那方面由 {b_txt} 建功")
    if opp_scorers:
        o_txt = "、".join(f"{p['name']}（{p['goals']}球）" if p["goals"] > 1 else p["name"] for p in opp_scorers)
        scorer_bits.append(f"{opp['cn_name']} 则由 {o_txt} 破门")
    if scorer_bits:
        lead_parts.append("本场进球分布方面，" + "，".join(scorer_bits) + "。")

    # 3. 赛前背景与阵型对位
    barca_form = match["rosters"][barca_side].get("formation", "")
    opp_form = match["rosters"][opp_side].get("formation", "")
    form_data = match.get("form") or {}
    b_form_list = form_data.get(barca_side, [])
    o_form_list = form_data.get(opp_side, [])

    def _form_str(items: list[dict[str, str]]) -> str:
        if not items:
            return ""
        w = sum(1 for x in items if x.get("result") == "W")
        d = sum(1 for x in items if x.get("result") == "D")
        l = sum(1 for x in items if x.get("result") == "L")
        return f"近 {len(items)} 场取得 {w} 胜 {d} 平 {l} 负"

    prematch_parts: list[str] = []
    att = match.get("attendance")
    att_txt = f"现场共有 {int(att):,} 名观众入场观战。" if att else ""
    st = match.get("standings") or {}
    st_rows = st.get("rows") or []
    b_rank = next((r for r in st_rows if r.get("id") == "83" or r.get("team_en") == "Barcelona"), None)
    o_rank = next((r for r in st_rows if r.get("id") == opp.get("id") or r.get("team_en") == opp.get("name")), None)

    ctx_bits: list[str] = []
    if b_rank:
        ctx_bits.append(f"巴塞罗那在{comp}积 {b_rank['pts']} 分位列第 {b_rank['rank']} 名")
    if o_rank:
        ctx_bits.append(f"{opp['cn_name']} 积 {o_rank['pts']} 分排在第 {o_rank['rank']} 名")
    if ctx_bits:
        prematch_parts.append("积分形势上，" + "，".join(ctx_bits) + "。" + att_txt)
    elif att_txt:
        prematch_parts.append(att_txt)

    f_bits: list[str] = []
    if b_form_list:
        f_bits.append(f"巴萨{_form_str(b_form_list)}")
    if o_form_list:
        f_bits.append(f"{opp['cn_name']}{_form_str(o_form_list)}")
    lineup_note = ""
    if barca_form or opp_form:
        lineup_note = f"排兵布阵上，巴萨以 {barca_form or '常规阵型'} 首发应战，{opp['cn_name']} 则摆出 {opp_form or '常规阵型'} 迎敌。"
    if f_bits or lineup_note:
        prematch_parts.append(("赛前状态方面，" + "，".join(f_bits) + "。" if f_bits else "") + lineup_note)

    # 4. 上半场深度复盘（借助逐分钟文字直播挖掘险情：门框、扑救、射正、黄牌、进球）
    fh_goals = [g for g in goals if g["half"] == 1]
    fh_cards = [c for c in cards if c["half"] == 1]
    fh_woodwork = [c for c in commentary if c.get("period") == 1 and c.get("kind") == "woodwork" and c.get("cn")]
    fh_saves = [c for c in commentary if c.get("period") == 1 and c.get("kind") == "shot_on" and c.get("cn")]
    fh_shots_barca = sum(1 for c in commentary if c.get("period") == 1 and c.get("side") == barca_side and c.get("kind") in ("goal", "shot_on", "shot_off", "shot_blocked", "woodwork"))
    fh_shots_opp = sum(1 for c in commentary if c.get("period") == 1 and c.get("side") == opp_side and c.get("kind") in ("goal", "shot_on", "shot_off", "shot_blocked", "woodwork"))

    fh_paras: list[str] = []
    if fh_goals:
        first_g = fh_goals[0]
        intro = f"开场后双方很快进入比赛节奏。第 {first_g['minute']} 分钟，场上僵局被打破：{first_g['desc']}。"
        if len(fh_goals) > 1:
            rest = "；".join(f"{g['minute']} {g['desc']}" for g in fh_goals[1:])
            intro += f"随后上半场攻势此起彼伏，双方又相继改写比分：{rest}。"
        fh_paras.append(intro)
    else:
        fh_paras.append("上半场两队在防守端保持了较高专注度，中场争夺激烈但均未能攻破对方城池。")

    fh_detail_bits: list[str] = []
    if fh_shots_barca or fh_shots_opp:
        fh_detail_bits.append(f"据逐分钟进攻统计，前 45 分钟巴萨制造了 {fh_shots_barca} 次攻门尝试，{opp['cn_name']} 则有 {fh_shots_opp} 次射门回应")
    if fh_woodwork:
        fh_detail_bits.append(f"其中第 {fh_woodwork[0]['minute']} 分钟出现门框惊魂（{fh_woodwork[0]['cn'].rstrip('。')}）")
    elif fh_saves:
        fh_detail_bits.append(f"门将表现同样抢眼，例如第 {fh_saves[0]['minute']} 分钟的扑救（{fh_saves[0]['cn'].rstrip('。')}）")
    if fh_cards:
        c_txt = "、".join(f"{c['minute']} {c['desc']}" for c in fh_cards[:3])
        fh_detail_bits.append(f"身体对抗方面，上半场出现牌面判罚：{c_txt}")
    if fh_detail_bits:
        fh_paras.append("；".join(fh_detail_bits) + f"。半场哨响时，场上比分为 {home['cn_name']} {ht_home}-{ht_away} {away['cn_name']}。")
    else:
        fh_paras.append(f"半场结束时，场上比分为 {home['cn_name']} {ht_home}-{ht_away} {away['cn_name']}。")

    # 5. 下半场与临场调整
    sh_goals = [g for g in goals if g["half"] == 2]
    sh_woodwork = [c for c in commentary if c.get("period") == 2 and c.get("kind") == "woodwork" and c.get("cn")]
    sh_saves = [c for c in commentary if c.get("period") == 2 and c.get("kind") == "shot_on" and c.get("cn")]
    barca_subs = [s for s in subs if s["is_barca"]]
    opp_subs = [s for s in subs if not s["is_barca"]]
    sh_cards = [c for c in cards if c["half"] == 2]

    sh_paras: list[str] = []
    if sh_goals:
        sh_lines = "；".join(f"{g['minute']} {g['desc']}" for g in sh_goals)
        sh_paras.append(f"易边再战，比赛悬念与节奏在下半场进一步升级：{sh_lines}。")
    else:
        sh_paras.append("下半场双方在攻防两端继续高压拉锯，防线与门将都顶住了对手的轮番冲击，未能再度改写比分。")

    adj_bits: list[str] = []
    if barca_subs:
        sub_txt = "；".join(f"{s['minute']} {s['desc']}" for s in barca_subs)
        adj_bits.append(f"巴萨教练组先后完成 {len(barca_subs)} 次换人调整，具体为：{sub_txt}")
    if opp_subs:
        opp_sub_txt = "；".join(f"{s['minute']} {s['desc']}" for s in opp_subs[:3])
        adj_bits.append(f"对手{opp['cn_name']}也派出 {len(opp_subs)} 名替补寻找变招（包括 {opp_sub_txt}）")
    if sh_woodwork:
        adj_bits.append(f"下半场第 {sh_woodwork[0]['minute']} 分钟皮球击中门框（{sh_woodwork[0]['cn'].rstrip('。')}）")
    elif sh_saves:
        adj_bits.append(f"末段门前仍有惊险扑救（{sh_saves[-1]['minute']} {sh_saves[-1]['cn'].rstrip('。')}）")
    if sh_cards:
        adj_bits.append(f"下半场共产生 {len(sh_cards)} 次牌面判罚")
    if adj_bits:
        sh_paras.append("；".join(adj_bits) + "。")

    # 6. 关键球员与战术数据观察（区分标准/详尽/全景）
    flat = match["stats_flat"]
    tactical_points: list[str] = []

    mvp = match.get("mvp")
    if mvp:
        mvp_bits = []
        if mvp["goals"] > 0:
            mvp_bits.append(f"{mvp['goals']} 粒进球")
        if mvp["assists"] > 0:
            mvp_bits.append(f"{mvp['assists']} 次助攻")
        if mvp["shots_on_target"] > 0:
            mvp_bits.append(f"{mvp['shots_on_target']} 次射正")
        if mvp["saves"] > 0:
            mvp_bits.append(f"{mvp['saves']} 次扑救")
        detail_str = "、".join(mvp_bits) if mvp_bits else "全场稳定输出"
        tactical_points.append(
            f"全场焦点球员：{mvp['name']}（{mvp['club']}，评分 {mvp['rating']:.1f}）获评本场最佳，贡献 {detail_str}。"
        )

    if "possessionPct" in flat and "passPct" in flat:
        poss = flat["possessionPct"]
        pass_pct = flat["passPct"]
        acc_pass = flat.get("accuratePasses")
        tot_pass = flat.get("totalPasses")
        b_poss = poss["home_display"] if barca_is_home else poss["away_display"]
        o_poss = poss["away_display"] if barca_is_home else poss["home_display"]
        b_pass = pass_pct["home_display"] if barca_is_home else pass_pct["away_display"]
        pass_vol = ""
        if acc_pass and tot_pass:
            b_acc = acc_pass["home_display"] if barca_is_home else acc_pass["away_display"]
            b_tot = tot_pass["home_display"] if barca_is_home else tot_pass["away_display"]
            pass_vol = f"，全场完成 {b_acc}/{b_tot} 次传球"
        tactical_points.append(
            f"传控主导：巴萨控球率 {b_poss}（对手 {o_poss}）{pass_vol}，传球成功率保持在 {b_pass}。"
        )

    if "totalShots" in flat and "shotsOnTarget" in flat:
        sh = flat["totalShots"]
        sot = flat["shotsOnTarget"]
        cor = flat.get("wonCorners")
        b_sh = sh["home_display"] if barca_is_home else sh["away_display"]
        b_sot = sot["home_display"] if barca_is_home else sot["away_display"]
        o_sh = sh["away_display"] if barca_is_home else sh["home_display"]
        o_sot = sot["away_display"] if barca_is_home else sot["home_display"]
        cor_txt = ""
        if cor:
            b_cor_num = cor["home_num"] if barca_is_home else cor["away_num"]
            o_cor_num = cor["away_num"] if barca_is_home else cor["home_num"]
            b_cor = cor["home_display"] if barca_is_home else cor["away_display"]
            o_cor = cor["away_display"] if barca_is_home else cor["home_display"]
            if b_cor_num > o_cor_num:
                cor_txt = f"；角球数方面，巴萨以 {b_cor} 比 {o_cor} 占据定位球主动"
            elif b_cor_num < o_cor_num:
                cor_txt = f"；角球数方面，巴萨 {b_cor} 比 {o_cor} 略少于对手"
            else:
                cor_txt = f"；角球数方面，双方各获 {b_cor} 次机会"
        tactical_points.append(
            f"射门与威胁：巴萨全场 {b_sh} 脚射门（{b_sot} 次射正），对手 {opp['cn_name']} 则有 {o_sh} 脚射门（{o_sot} 次射正）{cor_txt}。"
        )

    tck = flat.get("effectiveTackles")
    itc = flat.get("interceptions")
    clr = flat.get("effectiveClearance")
    if tck or itc or clr:
        def_bits: list[str] = []
        if tck:
            def_bits.append(f"成功抢断 {tck['home_display'] if barca_is_home else tck['away_display']} 次")
        if itc:
            def_bits.append(f"拦截 {itc['home_display'] if barca_is_home else itc['away_display']} 次")
        if clr:
            def_bits.append(f"解围 {clr['home_display'] if barca_is_home else clr['away_display']} 次")
        tactical_points.append("防守强度：巴萨防线全场累计" + "、".join(def_bits) + "。")

    if assisters or keepers or opp_keepers:
        perf_bits: list[str] = []
        if assisters:
            perf_bits.append("、".join(f"{a['name']} 贡献 {a['assists']} 次助攻" for a in assisters[:3]))
        if keepers:
            perf_bits.append(f"巴萨门将 {keepers[0]['name']} 完成 {keepers[0]['saves']} 次扑救")
        if opp_keepers:
            perf_bits.append(f"对手门将 {opp_keepers[0]['name']} 做出 {opp_keepers[0]['saves']} 次扑救")
        tactical_points.append("关键细节：" + "；".join(perf_bits) + "。")

    if cards:
        reds = [c for c in cards if c["kind"] == "red"]
        if reds:
            tactical_points.append(f"纪律尺度：全场共出示 {len(cards)} 张牌，包含 {len(reds)} 张红牌，对阵型平衡造成直接影响。")
        else:
            tactical_points.append(f"纪律尺度：主裁判全场共出示 {len(cards)} 张黄牌，中场对抗强度不低。")

    # 7. 全景专属：比赛攻势波峰拆解 + 球员个人表现深度盘点
    momentum_paras: list[str] = []
    mom = (match.get("replay") or {}).get("momentum") or []
    if len(mom) > 15:
        peak_b_val = max(mom)
        peak_b_min = mom.index(peak_b_val)
        peak_o_val = min(mom)
        peak_o_min = mom.index(peak_o_val)
        b_win_events = [
            f"{c['minute']} {c['cn'].rstrip('。')}"
            for c in commentary
            if abs(c.get("pos", -99) - peak_b_min) <= 4
            and c.get("side") == barca_side
            and c.get("kind") in ("goal", "shot_on", "woodwork", "corner")
            and c.get("cn")
        ][:3]
        o_win_events = [
            f"{c['minute']} {c['cn'].rstrip('。')}"
            for c in commentary
            if abs(c.get("pos", -99) - peak_o_min) <= 4
            and c.get("side") == opp_side
            and c.get("kind") in ("goal", "shot_on", "woodwork", "corner")
            and c.get("cn")
        ][:2]

        if peak_b_val >= 1.5:
            b_ev_txt = "，期间连续打出威胁攻势（" + "；".join(b_win_events) + "）" if b_win_events else ""
            momentum_paras.append(
                f"从全场的攻势推进波形来看，巴塞罗那最具压迫感的进攻波峰出现在第 {max(1, peak_b_min - 4)} 至 {peak_b_min + 2} 分钟区间"
                f"（攻势指数峰值 +{peak_b_val:.1f}）{b_ev_txt}，这一阶段的持续前场压迫直接左右了比赛节奏。"
            )
        if peak_o_val <= -1.5:
            o_ev_txt = "，先后制造了 " + "；".join(o_win_events) if o_win_events else ""
            momentum_paras.append(
                f"对手的反扑高峰则集中在第 {max(1, peak_o_min - 4)} 至 {peak_o_min + 2} 分钟"
                f"（反扑峰值 {peak_o_val:.1f}）{o_ev_txt}，考验了巴萨中后场的回防站位与禁区保护能力。"
            )

    # 球权分配与边路/长传调度
    crs = flat.get("accurateCrosses")
    lng = flat.get("accurateLongBalls")
    fls = flat.get("foulsCommitted")
    ofs = flat.get("offsides")
    dist_bits: list[str] = []
    if crs:
        dist_bits.append(f"巴萨完成 {crs['home_display'] if barca_is_home else crs['away_display']} 次成功传中（对手 {crs['away_display'] if barca_is_home else crs['home_display']} 次）")
    if lng:
        dist_bits.append(f"成功长传转移 {lng['home_display'] if barca_is_home else lng['away_display']} 次（对手 {lng['away_display'] if barca_is_home else lng['home_display']} 次）")
    if fls:
        dist_bits.append(f"双方犯规比 {fls['home_display']} 比 {fls['away_display']}")
    if ofs:
        dist_bits.append(f"越位次数 {ofs['home_display']} 比 {ofs['away_display']}")
    if dist_bits:
        momentum_paras.append("在进攻方式与球权分配维度，" + "，".join(dist_bits) + "，体现出两队在边路推进与防线前提上的不同策略。")

    # 球员个人表现深度盘点（巴萨队内进攻活跃点 + 替补贡献 + 对手核心）
    player_deep_paras: list[str] = []
    barca_attackers = sorted(
        [p for p in barca_players if p["goals"] > 0 or p["assists"] > 0 or p["shots"] >= 2],
        key=lambda x: (x["goals"] * 3 + x["assists"] * 2 + x["shots_on_target"], x["shots"]),
        reverse=True,
    )
    if barca_attackers:
        att_descs: list[str] = []
        for p in barca_attackers[:5]:
            seg = [f"{p['shots']} 脚射门" if p["shots"] > 0 else ""]
            if p["shots_on_target"] > 0:
                seg.append(f"{p['shots_on_target']} 次射正")
            if p["goals"] > 0:
                seg.append(f"攻入 {p['goals']} 球")
            if p["assists"] > 0:
                seg.append(f"送出 {p['assists']} 次助攻")
            seg_clean = "、".join(s for s in seg if s)
            rating_tag = f"（评分 {p['rating']:.1f}）" if p.get("rating") else ""
            att_descs.append(f"{p['name']}{rating_tag}全场贡献 {seg_clean}")
        player_deep_paras.append("巴塞罗那前场重点球员表现方面：" + "；".join(att_descs) + "。")

    barca_used_subs = match["rosters"][barca_side].get("subs_used", [])
    if barca_used_subs:
        sub_names = "、".join(
            f"{p['name']}（{p['pos_cn']}，{p['rating']:.1f}分）" if p.get("rating") else p["name"]
            for p in barca_used_subs
        )
        sub_ga = [
            f"{p['name']}（{p['goals']}球{p['assists']}助）" if (p["goals"] and p["assists"])
            else (f"{p['name']}（{p['goals']}球）" if p["goals"] else f"{p['name']}（{p['assists']}助）")
            for p in barca_used_subs if p["goals"] > 0 or p["assists"] > 0
        ]
        sub_note = f"其中 {'、'.join(sub_ga)} 直接参与了进球。" if sub_ga else "替补席在下半场较好地维持了球队体能与控球强度。"
        player_deep_paras.append(f"轮换阵容方面，巴萨共启用 {len(barca_used_subs)} 名替补：{sub_names}。{sub_note}")

    opp_top = sorted(
        [p for p in opp_players if p["goals"] > 0 or p["assists"] > 0 or p["saves"] >= 3 or p["shots_on_target"] >= 2],
        key=lambda x: (x["goals"] * 3 + x["assists"] * 2 + x["saves"], x["shots_on_target"]),
        reverse=True,
    )
    if opp_top:
        o_descs: list[str] = []
        for p in opp_top[:3]:
            bits = []
            if p["goals"] > 0:
                bits.append(f"打入 {p['goals']} 球")
            if p["assists"] > 0:
                bits.append(f"{p['assists']} 次助攻")
            if p["shots_on_target"] > 0 and p["goals"] == 0:
                bits.append(f"{p['shots_on_target']} 次射正")
            if p["saves"] > 0:
                bits.append(f"做出 {p['saves']} 次扑救")
            o_descs.append(f"{p['name']}（{p['pos_cn']}，{'、'.join(bits)}）")
        player_deep_paras.append(f"对手{opp['cn_name']}阵中最具存在感的球员包括：" + "、".join(o_descs) + "。")

    # 8. 赛后总结与展望
    postmatch = ""
    if b_rank:
        if res == "win":
            postmatch = f"全取三分后，巴塞罗那在{comp}积 {b_rank['pts']} 分（净胜球 {b_rank['gd']}），继续稳居第 {b_rank['rank']} 位，延续了良好的抢分势头。"
        elif res == "draw":
            postmatch = f"战平各取一分后，巴塞罗那在{comp}积 {b_rank['pts']} 分暂列第 {b_rank['rank']} 位，球队需在后续赛程进一步提升机会转化率。"
        else:
            postmatch = f"此役失利后，巴塞罗那在{comp}积 {b_rank['pts']} 分排名第 {b_rank['rank']} 位，球队需要尽快总结防线问题并在下一轮重整旗鼓。"

    return {
        "headline": headline,
        "halftime_score": ht_score_str,
        "lead_paragraphs": lead_parts,
        "prematch_paragraphs": prematch_parts,
        "first_half_paragraphs": fh_paras,
        "second_half_paragraphs": sh_paras,
        "tactical_points": tactical_points,
        "momentum_paragraphs": momentum_paras,
        "player_deep_paragraphs": player_deep_paras,
        "postmatch": postmatch,
        # 兼容旧字段
        "lead": " ".join(lead_parts),
        "first_half": " ".join(fh_paras),
        "second_half": " ".join(sh_paras),
    }


def build_match_record(event: dict[str, Any], summary: dict[str, Any]) -> dict[str, Any]:
    comp = event["competitions"][0]
    competitors = comp["competitors"]
    home_raw = next(c for c in competitors if c.get("homeAway") == "home")
    away_raw = next(c for c in competitors if c.get("homeAway") == "away")

    def parse_side(c: dict[str, Any]) -> dict[str, Any]:
        team = c["team"]
        en_name = team.get("displayName", "Unknown")
        logos = team.get("logos") or []
        logo_url = logos[0].get("href", "") if logos else ""
        return {
            "id": str(team.get("id", "")),
            "name": en_name,
            "cn_name": to_cn_team(en_name),
            "logo": logo_url,
            "score": parse_score_int(c.get("score")),
            "shootout_score": parse_shootout(c.get("score")),
            "is_barca": str(team.get("id", "")) == TEAM_ID or en_name == "Barcelona",
        }

    home = parse_side(home_raw)
    away = parse_side(away_raw)
    barca = home if home["is_barca"] else away
    opp = away if home["is_barca"] else home

    if barca["score"] > opp["score"]:
        barca_result = "win"
    elif barca["score"] < opp["score"]:
        barca_result = "loss"
    else:
        if barca["shootout_score"] is not None and opp["shootout_score"] is not None:
            barca_result = "win" if barca["shootout_score"] > opp["shootout_score"] else "loss"
        else:
            barca_result = "draw"

    league_name = (event.get("league") or {}).get("name", "")
    game_info = summary.get("gameInfo") or {}
    venue_obj = game_info.get("venue") or comp.get("venue") or {}
    venue_name = venue_obj.get("fullName", "")
    city = (venue_obj.get("address") or {}).get("city", "")
    venue_str = f"{venue_name} · {city}" if venue_name and city else (venue_name or "官方球场")
    attendance = game_info.get("attendance")

    clock = build_clock(summary)
    key_events = extract_key_events(summary, clock, home["name"], away["name"])
    videos = build_videos(summary, key_events)
    barca_side = "home" if home["is_barca"] else "away"
    commentary_list, replay = build_commentary(summary, clock, home["name"], away["name"], barca_side)
    stats_bundle = extract_stats(summary, home["name"], away["name"])
    rosters, mvp = extract_rosters(summary, home, away)
    form = extract_last_five(summary, home["name"], away["name"])
    standings = extract_standings(summary, league_name)

    record: dict[str, Any] = {
        "id": str(event["id"]),
        "schema_version": SCHEMA_VERSION,
        "date_utc": event.get("date", ""),
        "date_beijing": format_beijing_time(event.get("date", "")),
        "competition": league_name,
        "competition_cn": to_cn_league(league_name),
        "venue": venue_str,
        "attendance": int(attendance) if attendance else None,
        "status": "终场",
        "home": home,
        "away": away,
        "barca_result": barca_result,
        "key_events": key_events,
        "videos": videos,
        "commentary": commentary_list,
        "replay": replay,
        "stats_groups": stats_bundle["groups"],
        "stats_flat": stats_bundle["flat"],
        "rosters": rosters,
        "mvp": mvp,
        "form": form,
        "standings": standings,
    }
    record["briefing"] = generate_editorial_report(record)
    return record


def load_existing_data() -> dict[str, Any]:
    if DATA_FILE.exists():
        try:
            return json.loads(DATA_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"updated_at": "", "matches": []}


def _collect_player_requests(matches: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_id: dict[str, dict[str, Any]] = {}
    for m in matches:
        for side in ("home", "away"):
            team_en = m[side]["name"]
            roster = m.get("rosters", {}).get(side, {})
            for p in roster.get("starters", []) + roster.get("subs_used", []):
                pid = p.get("id")
                if not pid:
                    continue
                if pid not in by_id:
                    by_id[pid] = {"id": pid, "name": p["name"], "team_names": [team_en]}
                elif team_en not in by_id[pid]["team_names"]:
                    by_id[pid]["team_names"].append(team_en)
    return list(by_id.values())


def fetch_and_update() -> dict[str, Any]:
    existing = load_existing_data()
    existing_by_id = {
        m["id"]: m for m in existing.get("matches", []) if m.get("schema_version", 1) >= SCHEMA_VERSION
    }

    print("正在连接巴塞罗那赛程接口...")
    sched = http_get_json(SCHEDULE_URL)
    all_events = sched.get("events", [])
    completed = [
        e for e in all_events
        if (e.get("competitions") or [{}])[0].get("status", {}).get("type", {}).get("completed")
    ]
    completed.sort(key=lambda e: e.get("date", ""), reverse=True)

    upcoming_raw = [
        e for e in all_events
        if not (e.get("competitions") or [{}])[0].get("status", {}).get("type", {}).get("completed")
    ]
    upcoming_raw.sort(key=lambda e: e.get("date", ""))
    upcoming_list: list[dict[str, Any]] = []
    for ev in upcoming_raw[:3]:
        comp = ev["competitions"][0]
        comps = comp.get("competitors", [])
        h_raw = next((c for c in comps if c.get("homeAway") == "home"), None)
        a_raw = next((c for c in comps if c.get("homeAway") == "away"), None)
        if not h_raw or not a_raw:
            continue
        upcoming_list.append({
            "id": str(ev["id"]),
            "date_beijing": format_beijing_time(ev.get("date", "")),
            "competition_cn": to_cn_league((ev.get("league") or {}).get("name", "")),
            "home_cn": to_cn_team(h_raw["team"].get("displayName", "")),
            "away_cn": to_cn_team(a_raw["team"].get("displayName", "")),
            "venue": ((comp.get("venue") or {}).get("fullName") or "待定"),
        })

    target_events = completed[:INITIAL_FETCH_LIMIT]
    new_count = 0
    merged: list[dict[str, Any]] = []

    for ev in target_events:
        ev_id = str(ev["id"])
        if ev_id in existing_by_id:
            merged.append(existing_by_id[ev_id])
            continue

        print(f"正在抓取比赛详情：{ev.get('name')} ({ev.get('date', '')[:10]})...")
        try:
            summary = http_get_json(SUMMARY_URL_TMPL.format(event_id=ev_id))
        except Exception as err:
            print(f"  获取详情失败（{err}），将仅使用基础比分。")
            summary = {}
        merged.append(build_match_record(ev, summary))
        new_count += 1

    seen_ids = {m["id"] for m in merged}
    for old_m in existing.get("matches", []):
        if old_m["id"] not in seen_ids and old_m.get("schema_version", 1) >= SCHEMA_VERSION:
            merged.append(old_m)

    merged.sort(key=lambda m: m.get("date_utc", ""), reverse=True)
    merged = merged[:MAX_STORED_MATCHES]

    ensure_profiles(_collect_player_requests(merged))

    now_bj = datetime.now(BEIJING_TZ).strftime("%Y-%m-%d %H:%M")
    payload = {
        "updated_at": now_bj,
        "upcoming": upcoming_list,
        "matches": merged,
    }

    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    DATA_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"数据更新完成：新增/升级 {new_count} 场，当前共收录 {len(merged)} 场完整战报。")
    return payload


if __name__ == "__main__":
    try:
        fetch_and_update()
    except urllib.error.URLError as exc:
        print(f"网络请求失败：{exc}")
        raise SystemExit(1)
