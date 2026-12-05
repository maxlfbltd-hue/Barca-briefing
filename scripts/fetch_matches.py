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
SCHEMA_VERSION = 3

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
        headers={"User-Agent": "BarcaBriefingBot/3.0 (+https://github.com)"},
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

            if unit == "%_ratio":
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


def extract_rosters(summary: dict[str, Any], home_name: str, away_name: str) -> dict[str, Any]:
    rosters_out: dict[str, Any] = {
        "home": {"formation": "", "starters": [], "subs_used": [], "bench": []},
        "away": {"formation": "", "starters": [], "subs_used": [], "bench": []},
    }
    for r in summary.get("rosters", []):
        t_name = (r.get("team") or {}).get("displayName", "")
        side = "home" if t_name == home_name else ("away" if t_name == away_name else None)
        if not side:
            continue

        formation = r.get("formation") or ""
        starters: list[dict[str, Any]] = []
        subs_used: list[dict[str, Any]] = []
        bench: list[dict[str, Any]] = []

        for p in r.get("roster", []):
            ath = p.get("athlete") or {}
            stats = {s.get("name", ""): s.get("displayValue", "0") for s in p.get("stats", [])}
            pos_abbr = (p.get("position") or {}).get("abbreviation", "")
            player_obj = {
                "id": str(ath.get("id", "")),
                "name": ath.get("displayName", ""),
                "jersey": str(p.get("jersey", "")),
                "pos": pos_abbr,
                "pos_cn": to_cn_pos(pos_abbr),
                "formation_place": int(p.get("formationPlace")) if str(p.get("formationPlace", "")).isdigit() else 99,
                "club": to_cn_team(t_name),
                "goals": int(float(stats.get("totalGoals", "0") or 0)),
                "assists": int(float(stats.get("goalAssists", "0") or 0)),
                "shots": int(float(stats.get("totalShots", "0") or 0)),
                "shots_on_target": int(float(stats.get("shotsOnTarget", "0") or 0)),
                "saves": int(float(stats.get("saves", "0") or 0)),
                "yellow": int(float(stats.get("yellowCards", "0") or 0)),
                "red": int(float(stats.get("redCards", "0") or 0)),
            }
            if p.get("starter"):
                starters.append(player_obj)
            elif p.get("subbedIn"):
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
    return rosters_out


def generate_editorial_report(match: dict[str, Any]) -> dict[str, Any]:
    home = match["home"]
    away = match["away"]
    barca_is_home = home["is_barca"]
    barca = home if barca_is_home else away
    opp = away if barca_is_home else home
    venue_role = "主场" if barca_is_home else "客场"
    comp = match["competition_cn"]
    events = match["key_events"]
    goals = [e for e in events if e["kind"] == "goal"]
    subs = [e for e in events if e["kind"] == "sub"]
    cards = [e for e in events if e["kind"] in ("yellow", "red")]

    ht_home = sum(1 for g in goals if g["half"] == 1 and g["is_home"])
    ht_away = sum(1 for g in goals if g["half"] == 1 and g["is_away"])
    ht_score_str = f"{ht_home}-{ht_away}"

    barca_score_str = f"{barca['score']}-{opp['score']}"
    res = match["barca_result"]

    barca_side = "home" if barca_is_home else "away"
    barca_players = match["rosters"][barca_side]["starters"] + match["rosters"][barca_side]["subs_used"]
    scorers = sorted([p for p in barca_players if p["goals"] > 0], key=lambda x: x["goals"], reverse=True)
    assisters = sorted([p for p in barca_players if p["assists"] > 0], key=lambda x: x["assists"], reverse=True)
    keepers = [p for p in barca_players if p["pos"] in ("G", "GK") and p["saves"] > 0]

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

    lead = (
        f"北京时间 {match['date_beijing']}，{comp}展开较量，巴塞罗那{venue_role}"
        f"（{match['venue']}）对阵{opp['cn_name']}。双方上半场战成 {ht_score_str}，经过全场争夺，"
        f"最终比分定格在 {home['score']}-{away['score']}。"
    )
    if home.get("shootout_score") is not None and away.get("shootout_score") is not None:
        lead += f"点球大战中双方战成 {home['shootout_score']}-{away['shootout_score']}。"
    if scorers:
        scorer_txt = "、".join(f"{p['name']}（{p['goals']}球）" if p["goals"] > 1 else p["name"] for p in scorers)
        lead += f"巴萨方面的破门来自 {scorer_txt}。"

    first_half_goals = [g for g in goals if g["half"] == 1]
    if first_half_goals:
        fh_lines = "；".join(f"{g['minute']} {g['desc']}" for g in first_half_goals)
        first_half_text = (
            f"上半场节奏紧凑，双方共打入 {len(first_half_goals)} 球：{fh_lines}。"
            f"半场结束时，场上比分为 {home['cn_name']} {ht_home}-{ht_away} {away['cn_name']}。"
        )
    else:
        first_half_text = "上半场两队在防守端保持了较高纪律性，前 45 分钟均未破门，以 0-0 进入中场休息。"

    second_half_goals = [g for g in goals if g["half"] == 2]
    barca_subs = [s for s in subs if s["is_barca"]]
    sh_parts: list[str] = []
    if second_half_goals:
        sh_lines = "；".join(f"{g['minute']} {g['desc']}" for g in second_half_goals)
        sh_parts.append(f"易边再战，比分在下半场再度改写：{sh_lines}。")
    else:
        sh_parts.append("下半场双方持续拉锯，但均未能再次打破场上平衡。")
    if barca_subs:
        sub_summary = "、".join(f"{s['minute']} {s['desc']}" for s in barca_subs[:4])
        sh_parts.append(f"换人方面，巴萨先后作出调整：{sub_summary}。")

    flat = match["stats_flat"]
    tactical_points: list[str] = []
    barca_form = match["rosters"][barca_side]["formation"]
    opp_side = "away" if barca_is_home else "home"
    opp_form = match["rosters"][opp_side]["formation"]
    if barca_form or opp_form:
        tactical_points.append(
            f"阵型对位：巴塞罗那排出 {barca_form or '常规阵型'}，{opp['cn_name']} 采用 {opp_form or '常规阵型'} 应对。"
        )
    if "possessionPct" in flat and "passPct" in flat:
        poss = flat["possessionPct"]
        pass_pct = flat["passPct"]
        b_poss = poss["home_display"] if barca_is_home else poss["away_display"]
        b_pass = pass_pct["home_display"] if barca_is_home else pass_pct["away_display"]
        tactical_points.append(f"中场控制：巴萨全场控球率 {b_poss}，传球成功率 {b_pass}。")
    if "totalShots" in flat and "shotsOnTarget" in flat:
        sh = flat["totalShots"]
        sot = flat["shotsOnTarget"]
        b_sh = sh["home_display"] if barca_is_home else sh["away_display"]
        b_sot = sot["home_display"] if barca_is_home else sot["away_display"]
        o_sh = sh["away_display"] if barca_is_home else sh["home_display"]
        o_sot = sot["away_display"] if barca_is_home else sot["home_display"]
        tactical_points.append(
            f"射门效率：巴萨完成 {b_sh} 次射门（{b_sot} 次射正），对手共有 {o_sh} 次射门（{o_sot} 次射正）。"
        )
    if assisters or keepers:
        perf_bits: list[str] = []
        if assisters:
            perf_bits.append("、".join(f"{a['name']} 贡献 {a['assists']} 次助攻" for a in assisters[:3]))
        if keepers:
            perf_bits.append(f"门将 {keepers[0]['name']} 完成 {keepers[0]['saves']} 次扑救")
        tactical_points.append("关键球员：" + "；".join(perf_bits) + "。")
    if cards:
        reds = [c for c in cards if c["kind"] == "red"]
        if reds:
            tactical_points.append(f"比赛尺度：全场共出示 {len(cards)} 张牌，含 {len(reds)} 张红牌。")
        else:
            tactical_points.append(f"比赛尺度：全场共出现 {len(cards)} 张黄牌。")

    return {
        "headline": headline,
        "halftime_score": ht_score_str,
        "lead": lead,
        "first_half": first_half_text,
        "second_half": "".join(sh_parts),
        "tactical_points": tactical_points,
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
    venue_obj = comp.get("venue") or {}
    venue_name = venue_obj.get("fullName", "")
    city = (venue_obj.get("address") or {}).get("city", "")
    venue_str = f"{venue_name} · {city}" if venue_name and city else (venue_name or "官方球场")

    clock = build_clock(summary)
    key_events = extract_key_events(summary, clock, home["name"], away["name"])
    videos = build_videos(summary, key_events)
    barca_side = "home" if home["is_barca"] else "away"
    commentary_list, replay = build_commentary(summary, clock, home["name"], away["name"], barca_side)
    stats_bundle = extract_stats(summary, home["name"], away["name"])
    rosters = extract_rosters(summary, home["name"], away["name"])

    record: dict[str, Any] = {
        "id": str(event["id"]),
        "schema_version": SCHEMA_VERSION,
        "date_utc": event.get("date", ""),
        "date_beijing": format_beijing_time(event.get("date", "")),
        "competition": league_name,
        "competition_cn": to_cn_league(league_name),
        "venue": venue_str,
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

    # 补充出场球员基础资料（仅对豪门俱乐部联网抓取头像）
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
