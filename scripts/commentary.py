"""比赛进程回放所需的数据处理：

1. 比赛时钟换算：把 "45'+2'"、"90'+4'" 这类时间换成滑条上连续的位置（补时不会挤在一起）。
2. 文字直播中文化：把 ESPN/Opta 英文文字直播按句式翻译成中文。
3. 攻势与节奏推算：根据每分钟的射门、角球、任意球、越位等事件密度推算哪一方在施压、比赛节奏快慢。
   注意：免费数据源不提供逐秒控球数据，这里是基于事件的推算，不是真实的持球轨迹。
4. 视频片段匹配：把 ESPN 提供的进球视频按进球球员匹配到对应分钟。
"""

from __future__ import annotations

import re
from typing import Any, Callable

from scripts.i18n import normalize, to_cn_team

PERIOD_START_BASE = {1: 0, 2: 45, 3: 90, 4: 105}
PERIOD_END_BASE = {1: 45, 2: 90, 3: 105, 4: 120}


# ---------------------------------------------------------------------------
# 1. 比赛时钟
# ---------------------------------------------------------------------------

def parse_clock(display: str) -> tuple[int, int] | None:
    nums = [int(n) for n in re.findall(r"\d+", display or "")]
    if not nums:
        return None
    return nums[0], (nums[1] if len(nums) > 1 else 0)


def infer_period(base: int, added: int, explicit: int | None, current: int) -> int:
    if explicit:
        return int(explicit)
    if base > 105:
        return 4
    if base > 90:
        return 3
    if base > 45:
        return 2
    if base == 45 and added == 0:
        # 正好 45' 可能是上半场末或下半场开球，沿用当前半场
        return current
    return 1


class MatchClock:
    """管理每个半场的补时，提供 时钟 -> 滑条位置 的换算。"""

    def __init__(self) -> None:
        self.added: dict[int, int] = {1: 0, 2: 0}

    def observe(self, period: int, added: int) -> None:
        if period in (1, 2, 3, 4):
            self.added[period] = max(self.added.get(period, 0), added)

    def periods(self) -> list[int]:
        return sorted(p for p in self.added if p in PERIOD_START_BASE)

    def start_pos(self, period: int) -> int:
        offset = sum(self.added.get(p, 0) for p in self.periods() if p < period)
        return PERIOD_START_BASE[period] + offset

    def to_pos(self, period: int, base: int, added: int) -> int:
        if period not in PERIOD_START_BASE:
            return self.max_pos()
        start_base = PERIOD_START_BASE[period]
        end_base = PERIOD_END_BASE[period]
        base = max(start_base, min(base, end_base))
        return self.start_pos(period) + (base - start_base) + added

    def max_pos(self) -> int:
        last = self.periods()[-1]
        return self.start_pos(last) + (PERIOD_END_BASE[last] - PERIOD_START_BASE[last]) + self.added.get(last, 0)

    def export(self) -> list[dict[str, int]]:
        return [
            {
                "n": p,
                "start_pos": self.start_pos(p),
                "start_base": PERIOD_START_BASE[p],
                "end_base": PERIOD_END_BASE[p],
                "added": self.added.get(p, 0),
            }
            for p in self.periods()
        ]


def build_clock(summary: dict[str, Any]) -> MatchClock:
    clock = MatchClock()
    current = 1
    for c in summary.get("commentary", []):
        play = c.get("play") or {}
        text = c.get("text") or ""
        explicit = (play.get("period") or {}).get("number")
        if text.startswith("Second Half begins"):
            current = 2
        parsed = parse_clock((c.get("time") or {}).get("displayValue", ""))
        announced = re.search(r"announced (\d+) minutes? of added time", text)
        if parsed:
            base, added = parsed
            period = infer_period(base, added, explicit, current)
            current = max(current, period)
            clock.observe(period, added)
        if announced:
            clock.observe(current, int(announced.group(1)))
    for ev in summary.get("keyEvents", []):
        parsed = parse_clock((ev.get("clock") or {}).get("displayValue", ""))
        explicit = (ev.get("period") or {}).get("number")
        if parsed and explicit:
            clock.observe(explicit, parsed[1])
    return clock


# ---------------------------------------------------------------------------
# 2. 文字直播中文化
# ---------------------------------------------------------------------------

SHOT_CN = {
    "right footed shot": "右脚射门",
    "left footed shot": "左脚射门",
    "header": "头球攻门",
    "shot": "射门",
}

SAVE_ZONE_CN = {
    "centre of the goal": "球门中路",
    "bottom left corner": "左下角",
    "bottom right corner": "右下角",
    "top left corner": "左上角",
    "top right corner": "右上角",
    "top centre of the goal": "球门上沿",
}

MISS_CN = [
    ("is close, but misses to the left", "稍稍偏左"),
    ("is close, but misses to the right", "稍稍偏右"),
    ("is close, but misses the top left corner", "擦着左上角偏出"),
    ("is close, but misses the top right corner", "擦着右上角偏出"),
    ("is high and wide to the left", "高出并偏左"),
    ("is high and wide to the right", "高出并偏右"),
    ("is just a bit too high", "稍稍高出横梁"),
    ("is too high", "高出横梁"),
    ("misses to the left", "偏出左侧门柱"),
    ("misses to the right", "偏出右侧门柱"),
]

GOAL_TARGET_CN = {
    "bottom left corner": "球门左下角",
    "bottom right corner": "球门右下角",
    "top left corner": "球门左上角",
    "top right corner": "球门右上角",
    "centre of the goal": "球门中路",
    "high centre of the goal": "球门上部中路",
}

ASSIST_HOW_CN = {
    "cross": "传中",
    "through ball": "直塞",
    "headed pass": "头球摆渡",
    "pass": "传球",
}

FOLLOW_CN = {
    "corner": "角球",
    "set piece situation": "定位球",
    "fast break": "快速反击",
}

FREE_KICK_AREA_CN = {
    "in the attacking half": "在前场",
    "in the defensive half": "在后场",
    "on the right wing": "在右路",
    "on the left wing": "在左路",
}


def _loc_cn(loc: str) -> str:
    loc = (loc or "").lower()
    if not loc:
        return ""
    parts: list[str] = []
    if "very close range" in loc:
        parts.append("近距离")
    if "difficult angle" in loc:
        parts.append(("右侧" if "right" in loc else "左侧" if "left" in loc else "") + "小角度")
    if "long range" in loc or "more than 35 yards" in loc:
        parts.append(("右路" if "right" in loc else "左路" if "left" in loc else "") + "远距离")
    if not parts:
        side = "右侧" if "right side" in loc else "左侧" if "left side" in loc else ""
        if "outside the box" in loc:
            parts.append("禁区外")
        elif "six yard box" in loc:
            parts.append("小禁区" + side if side else "小禁区内")
        elif "centre of the box" in loc:
            parts.append("禁区中路")
        elif "box" in loc:
            parts.append("禁区" + side)
    if "direct free kick" in loc:
        parts.append("直接任意球")
    return "".join(parts)


def _shot_phrase(clause: str) -> tuple[str, str]:
    """从 'right footed shot from outside the box ...' 中解析出 (位置, 射门方式)。"""
    m = re.match(r"(right footed shot|left footed shot|header|shot)(?: from (.+?))?(?= is | misses| to the |$)", clause.strip())
    if not m:
        return "", "射门"
    return _loc_cn(m.group(2) or ""), SHOT_CN.get(m.group(1), "射门")


def _assist_phrase(text: str) -> str:
    m = re.search(r"Assisted by (.+?)(?: with (?:a |an )?(.+?))?(?: following (?:a |an )?(.+?))?\.\s*$", text)
    if not m:
        m2 = re.search(r"following (?:a |an )?(.+?)\.\s*$", text)
        if m2:
            return f"（{FOLLOW_CN.get(m2.group(1), m2.group(1))}机会）"
        return ""
    who = m.group(1).strip()
    how = ASSIST_HOW_CN.get((m.group(2) or "").strip(), "")
    follow = FOLLOW_CN.get((m.group(3) or "").strip(), "")
    s = f"，{who}{how}助攻" if how else f"，{who}助攻"
    if follow:
        s += f"（{follow}配合）"
    return s


def _score_cn(score_text: str) -> str:
    # "Deportivo de A Coruña 1, Barcelona 2" -> "拉科鲁尼亚 1-2 巴塞罗那"
    m = re.match(r"(.+?) (\d+), (.+?) (\d+)\.?$", score_text.strip())
    if not m:
        return score_text
    return f"{to_cn_team(m.group(1))} {m.group(2)}-{m.group(4)} {to_cn_team(m.group(3))}"


PT = r"(?P<p>.+?) \((?P<t>[^)]+)\)"


def translate_commentary(text: str) -> str | None:
    t = (text or "").strip()
    if not t:
        return None

    simple = {
        "Lineups are announced and players are warming up.": "双方首发名单公布，球员正在热身。",
        "First Half begins.": "上半场比赛开始。",
        "Delay over. They are ready to continue.": "比赛恢复进行。",
    }
    if t in simple:
        return simple[t]

    m = re.match(r"Second Half begins (.+)$", t)
    if m:
        return f"下半场比赛开始，当前比分 {_score_cn(m.group(1))}。"
    m = re.match(r"First Half ends, (.+)$", t)
    if m:
        return f"上半场结束，比分 {_score_cn(m.group(1))}。"
    m = re.match(r"Second Half ends, (.+)$", t)
    if m:
        return f"下半场结束，比分 {_score_cn(m.group(1))}。"
    m = re.match(r"Match ends, (.+)$", t)
    if m:
        return f"全场比赛结束，最终比分 {_score_cn(m.group(1))}。"
    m = re.match(r"Fourth official has announced (\d+) minutes? of added time\.", t)
    if m:
        return f"第四官员示意补时 {m.group(1)} 分钟。"
    m = re.match(r"Delay in match because of an injury (.+?) \(([^)]+)\)\.", t)
    if m:
        return f"{m.group(1)}（{to_cn_team(m.group(2))}）受伤倒地，比赛暂停。"
    m = re.match(r"Delay in match \(([^)]+)\)\.", t)
    if m:
        return f"比赛暂停（{to_cn_team(m.group(1))}）。"

    m = re.match(r"Goal!\s+(.+?)\.\s+" + PT + r" (.+?)(?:\.|$)", t)
    if m:
        clause = m.group(4)
        loc, shot = _shot_phrase(clause)
        tgt = re.search(r"to the (.+?)$", clause)
        target = GOAL_TARGET_CN.get(tgt.group(1), "") if tgt else ""
        where = f"在{loc}" if loc else ""
        into = f"，皮球钻入{target}" if target else ""
        return f"进球！{m.group('p')}（{to_cn_team(m.group('t'))}）{where}{shot}破门{into}{_assist_phrase(t)}。比分变为 {_score_cn(m.group(1))}。"

    m = re.match(r"Own Goal by " + PT + r", (.+?)\.\s+(.+?)\.?$", t)
    if m:
        return f"乌龙球！{m.group('p')}（{to_cn_team(m.group('t'))}）不慎将球打进自家球门，比分变为 {_score_cn(m.group(4))}。"

    m = re.match(r"Attempt saved\.\s+" + PT + r" (.+?) is saved in the (.+?)(?: by (.+?) \(([^)]+)\))?\.", t)
    if m:
        loc, shot = _shot_phrase(m.group(3))
        zone = SAVE_ZONE_CN.get(m.group(4), m.group(4))
        keeper = f"，被 {m.group(5)} 在{zone}扑出" if m.group(5) else f"，被门将在{zone}扑出"
        where = f"在{loc}" if loc else ""
        return f"{m.group('p')}（{to_cn_team(m.group('t'))}）{where}{shot}{keeper}{_assist_phrase(t)}。"

    m = re.match(r"Attempt missed\.\s+" + PT + r" (.+?)\.", t)
    if m:
        clause = m.group(3)
        loc, shot = _shot_phrase(clause)
        miss = next((cn for en, cn in MISS_CN if en in clause), "偏出")
        where = f"在{loc}" if loc else ""
        return f"{m.group('p')}（{to_cn_team(m.group('t'))}）{where}{shot}，{miss}{_assist_phrase(t)}。"

    m = re.match(r"Attempt blocked\.\s+" + PT + r" (.+?) is blocked\.", t)
    if m:
        loc, shot = _shot_phrase(m.group(3))
        where = f"在{loc}" if loc else ""
        return f"{m.group('p')}（{to_cn_team(m.group('t'))}）{where}{shot}，被防守球员封堵{_assist_phrase(t)}。"

    m = re.match(PT + r" hits the (bar|left post|right post|crossbar) with (?:a |an )?(.+?)\.", t)
    if m:
        wood = {"bar": "横梁", "crossbar": "横梁", "left post": "左门柱", "right post": "右门柱"}[m.group(3)]
        loc, shot = _shot_phrase(m.group(4))
        where = f"在{loc}" if loc else ""
        return f"{m.group('p')}（{to_cn_team(m.group('t'))}）{where}{shot}击中{wood}{_assist_phrase(t)}。"

    m = re.match(r"Corner,\s+(.+?)\.\s+Conceded by (.+?)\.", t)
    if m:
        return f"{to_cn_team(m.group(1))}获得角球，{m.group(2)} 将球碰出底线。"

    m = re.match(r"Foul by " + PT + r"\.", t)
    if m:
        return f"{m.group('p')}（{to_cn_team(m.group('t'))}）犯规。"

    m = re.match(PT + r" wins a free kick (in the attacking half|in the defensive half|on the right wing|on the left wing)\.", t)
    if m:
        return f"{m.group('p')}（{to_cn_team(m.group('t'))}）{FREE_KICK_AREA_CN[m.group(3)]}制造任意球。"

    m = re.match(r"Offside,\s+(.+?)\.\s+(.+?) tries a through ball, but (.+?) is caught offside\.", t)
    if m:
        return f"{to_cn_team(m.group(1))}进攻中 {m.group(2)} 送出直塞，{m.group(3)} 越位在先。"
    m = re.match(r"Offside,\s+(.+?)\.\s+(.+?) is caught offside\.", t)
    if m:
        return f"{to_cn_team(m.group(1))}的 {m.group(2)} 越位。"

    m = re.match(r"Substitution,\s+(.+?)\.\s+(.+?) replaces (.+?)(?: because of an injury)?\.", t)
    if m:
        injury = "（伤退）" if "injury" in t else ""
        return f"{to_cn_team(m.group(1))}换人：{m.group(2)} 替换 {m.group(3)}{injury}。"

    m = re.match(PT + r" is shown the yellow card(?: for (.+?))?\.", t)
    if m:
        reason = {"a bad foul": "（恶意犯规）", "hand ball": "（手球）", "handball": "（手球）"}.get(m.group(3) or "", "")
        return f"{m.group('p')}（{to_cn_team(m.group('t'))}）吃到黄牌{reason}。"
    m = re.match(PT + r" is shown the red card(?: for (.+?))?\.", t)
    if m:
        return f"{m.group('p')}（{to_cn_team(m.group('t'))}）被直接红牌罚下。"
    m = re.match(r"Second yellow card to " + PT, t)
    if m:
        return f"{m.group('p')}（{to_cn_team(m.group('t'))}）两黄变一红被罚下。"

    m = re.match(r"Hand ?ball by " + PT + r"\.", t)
    if m:
        return f"{m.group('p')}（{to_cn_team(m.group('t'))}）手球犯规。"
    m = re.match(r"Dangerous play by " + PT + r"\.", t)
    if m:
        return f"{m.group('p')}（{to_cn_team(m.group('t'))}）危险动作。"
    m = re.match(r"Penalty conceded by " + PT, t)
    if m:
        return f"{m.group('p')}（{to_cn_team(m.group('t'))}）在禁区内犯规，送出点球。"
    m = re.match(r"Penalty (.+?)\.\s+(.+?) draws a foul in the penalty area\.", t)
    if m:
        return f"{m.group(2)} 在禁区内被侵犯，{to_cn_team(m.group(1))}获得点球！"
    m = re.match(r"Penalty saved!\s+" + PT, t)
    if m:
        return f"点球被扑出！{m.group('p')}（{to_cn_team(m.group('t'))}）主罚未能命中。"
    m = re.match(r"Penalty missed!\s+" + PT, t)
    if m:
        return f"点球罚失！{m.group('p')}（{to_cn_team(m.group('t'))}）将球罚偏。"
    m = re.match(r"VAR Decision: (.+?)\.?$", t)
    if m:
        return f"VAR 判罚：{m.group(1)}。"

    return None


# ---------------------------------------------------------------------------
# 3. 文字直播 + 攻势 / 节奏
# ---------------------------------------------------------------------------

def classify_play(type_text: str) -> str:
    t = (type_text or "").lower()
    if t.startswith("own goal"):
        return "own_goal"
    if t.startswith("goal") or "penalty - scored" in t:
        return "goal"
    if "shot on target" in t:
        return "shot_on"
    if "woodwork" in t:
        return "woodwork"
    if "shot off target" in t:
        return "shot_off"
    if "shot blocked" in t:
        return "shot_blocked"
    if "corner" in t:
        return "corner"
    if "offside" in t:
        return "offside"
    if "yellow" in t:
        return "yellow"
    if "red card" in t:
        return "red"
    if "substitution" in t:
        return "sub"
    if "foul" in t or "handball" in t:
        return "foul"
    if "penalty" in t:
        return "penalty"
    if "delay" in t:
        return "delay_start" if "start" in t else "delay_end"
    return "info"


ATTACK_WEIGHT = {
    "goal": 5.0,
    "shot_on": 3.0,
    "woodwork": 3.0,
    "penalty": 3.0,
    "shot_off": 2.0,
    "shot_blocked": 2.0,
    "corner": 2.0,
    "offside": 1.0,
}


def build_commentary(
    summary: dict[str, Any],
    clock: MatchClock,
    home_name: str,
    away_name: str,
    barca_side: str,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    current_period = 1
    last_pos = 0
    max_pos = clock.max_pos()

    for c in summary.get("commentary", []):
        text = c.get("text") or ""
        play = c.get("play") or {}
        explicit = (play.get("period") or {}).get("number")
        if text.startswith("Second Half begins"):
            current_period = 2
        display = (c.get("time") or {}).get("displayValue", "")
        parsed = parse_clock(display)

        if text.startswith("Match ends") or text.startswith("Second Half ends"):
            pos = max_pos
        elif parsed:
            base, added = parsed
            period = infer_period(base, added, explicit, current_period)
            current_period = max(current_period, period)
            pos = clock.to_pos(period, base, added)
        elif text.startswith("Second Half begins"):
            pos = clock.start_pos(2)
        else:
            pos = last_pos
        pos = max(0, min(pos, max_pos))
        last_pos = pos

        team_name = (play.get("team") or {}).get("displayName", "")
        side = "home" if team_name == home_name else ("away" if team_name == away_name else "")
        kind = classify_play((play.get("type") or {}).get("text", ""))
        players = [
            (p.get("athlete") or {}).get("displayName", "")
            for p in play.get("participants", [])
            if (p.get("athlete") or {}).get("displayName")
        ]

        cn = translate_commentary(text)
        entries.append(
            {
                "pos": pos,
                "minute": display or "",
                "period": current_period,
                "side": side,
                "kind": kind,
                "play_id": str(play.get("id", "")),
                "players": players[:3],
                "cn": cn or "",
                "en": text,
            }
        )

    # 同一个 play 可能对应两条文字（例如“某某犯规”+“某某赢得任意球”），推算时只计一次
    seen_play: set[str] = set()
    unique_plays: list[dict[str, Any]] = []
    for e in entries:
        if not e["play_id"]:
            continue
        if e["play_id"] in seen_play:
            continue
        seen_play.add(e["play_id"])
        unique_plays.append(e)

    def barca_sign(side: str) -> int:
        if not side:
            return 0
        return 1 if side == barca_side else -1

    attack_events: list[tuple[int, float]] = []  # (pos, 带符号权重，正数=巴萨)
    activity_pos: list[int] = []
    delays: list[list[int]] = []
    open_delay: int | None = None

    for e in unique_plays:
        kind = e["kind"]
        if kind == "delay_start":
            open_delay = e["pos"] if open_delay is None else open_delay
            continue
        if kind == "delay_end":
            if open_delay is not None:
                delays.append([open_delay, e["pos"]])
                open_delay = None
            continue
        if kind not in ("info", "sub"):
            activity_pos.append(e["pos"])

        sign = barca_sign(e["side"])
        if kind in ATTACK_WEIGHT and sign:
            attack_events.append((e["pos"], ATTACK_WEIGHT[kind] * sign))
        elif kind == "foul" and sign:
            # play 的 team 是犯规方；赢得任意球的是另一方
            all_text = " ".join(x["en"] for x in entries if x["play_id"] == e["play_id"])
            if "attacking half" in all_text or "wing" in all_text:
                attack_events.append((e["pos"], -1.0 * sign))
            elif "defensive half" in all_text:
                attack_events.append((e["pos"], 0.5 * sign))

    window = 6
    momentum: list[float] = []
    raw_tempo: list[int] = []
    for m in range(max_pos + 1):
        v = 0.0
        for pos, w in attack_events:
            if m - window < pos <= m:
                v += w * (1 - (m - pos) / window)
        momentum.append(round(v, 2))
        raw_tempo.append(sum(1 for p in activity_pos if m - 5 < p <= m))

    sample = raw_tempo[5:] or raw_tempo or [0]
    mean = sum(sample) / len(sample)
    var = sum((x - mean) ** 2 for x in sample) / len(sample)
    std = var ** 0.5
    tempo: list[int] = []
    for x in raw_tempo:
        if x >= mean + 0.5 * std:
            tempo.append(2)
        elif x <= max(0.0, mean - 0.5 * std):
            tempo.append(0)
        else:
            tempo.append(1)

    replay = {
        "max_pos": max_pos,
        "periods": clock.export(),
        "momentum": momentum,
        "tempo": tempo,
        "delays": delays,
    }
    return entries, replay


# ---------------------------------------------------------------------------
# 4. 视频片段
# ---------------------------------------------------------------------------

def _name_in_title(name: str, title_norm: str) -> bool:
    n = normalize(name)
    if not n:
        return False
    if n in title_norm:
        return True
    tokens = [tok for tok in re.split(r"[\s\-]+", n) if len(tok) >= 4]
    return any(tok in title_norm for tok in tokens[-1:])


def build_videos(summary: dict[str, Any], key_events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    clips: list[dict[str, Any]] = []
    for v in sorted(summary.get("videos", []), key=lambda x: x.get("originalPublishDate") or ""):
        links = v.get("links") or {}
        source = links.get("source") or {}
        mp4 = (source.get("HD") or {}).get("href") or source.get("href") or ((links.get("mobile") or {}).get("source") or {}).get("href") or ""
        web = (links.get("web") or {}).get("href") or ""
        if not (mp4 or web):
            continue
        clips.append(
            {
                "id": str(v.get("id", "")),
                "title": v.get("headline", ""),
                "duration": int(v.get("duration") or 0),
                "thumb": v.get("thumbnail", ""),
                "mp4": mp4,
                "web": web,
                "kind": "other",
                "pos": None,
                "minute": "",
                "label": "",
            }
        )

    goal_idx = [i for i, e in enumerate(key_events) if e["kind"] == "goal"]
    used: set[int] = set()
    for clip in clips:
        title_norm = normalize(clip["title"])
        if "highlights" in title_norm:
            clip["kind"] = "highlights"
            clip["label"] = "全场集锦"
            continue
        for gi in goal_idx:
            if gi in used:
                continue
            ev = key_events[gi]
            scorer = ev["players"][0] if ev["players"] else ""
            if scorer and _name_in_title(scorer, title_norm):
                used.add(gi)
                clip["kind"] = "goal"
                clip["pos"] = ev["pos"]
                clip["minute"] = ev["minute"]
                clip["label"] = f"{ev['minute']} {scorer} 进球"
                ev["video_id"] = clip["id"]
                break
        if clip["kind"] == "other":
            clip["label"] = "赛后视频"

    order = {"highlights": 0, "goal": 1, "other": 2}
    clips.sort(key=lambda c: (order[c["kind"]], c["pos"] if c["pos"] is not None else 999))
    return clips
