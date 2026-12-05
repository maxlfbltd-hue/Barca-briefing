"""球员档案：年龄、出生日期、国籍、身高体重、头像。

数据来源（全部免费、无需 API Key）：
- 基本资料：ESPN 公开球员接口
- 头像：TheSportsDB（优先）-> 维基百科（备用）-> ESPN 头像（最后尝试）
- 身价：没有可合法免费调用的身价接口，请在 data/player_overrides.json 中手动维护

所有结果缓存在 data/players.json，下次运行只会抓取新出现的球员。
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from scripts.i18n import POSITION_NAME_CN, normalize, to_cn_nation

ROOT_DIR = Path(__file__).resolve().parent.parent
PLAYERS_FILE = ROOT_DIR / "data" / "players.json"
OVERRIDES_FILE = ROOT_DIR / "data" / "player_overrides.json"

ESPN_ATHLETE_URL = "https://site.web.api.espn.com/apis/common/v3/sports/soccer/athletes/{aid}"
ESPN_HEADSHOT_URL = "https://a.espncdn.com/i/headshots/soccer/players/full/{aid}.png"
TSDB_SEARCH_URL = "https://www.thesportsdb.com/api/v1/json/123/searchplayers.php?p={q}"
WIKI_SUMMARY_URL = "https://en.wikipedia.org/api/rest_v1/page/summary/{title}"

USER_AGENT = "BarcaBriefing/3.0 (personal fan project; github pages)"
PROFILE_REFRESH_DAYS = 30
PHOTO_RETRY_DAYS = 14
TSDB_INTERVAL_SEC = 1.6  # 免费版限流保护

# 仅对巴塞罗那及常见豪门俱乐部球员联网查找真实头像，其余球员使用球衣号码徽章
FAMOUS_CLUBS = {
    "barcelona", "real madrid", "atletico madrid", "athletic club", "sevilla", "real sociedad", "villarreal",
    "bayern munich", "borussia dortmund", "bayer leverkusen",
    "paris saint-germain", "monaco",
    "inter milan", "internazionale", "ac milan", "juventus", "napoli", "atalanta",
    "liverpool", "arsenal", "manchester city", "manchester united", "chelsea", "tottenham hotspur", "aston villa",
    "benfica", "porto", "sporting cp", "ajax", "psv eindhoven",
}

_last_tsdb_call = 0.0


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _get_json(url: str, timeout: int = 15) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _url_exists(url: str) -> bool:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT}, method="HEAD")
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status == 200
    except Exception:
        return False


def _parse_height_cm(display: str | None) -> int | None:
    if not display:
        return None
    m = re.match(r"(\d+)'\s*(\d+)", display)
    if m:
        return round((int(m.group(1)) * 12 + int(m.group(2))) * 2.54)
    m = re.match(r"([\d.]+)\s*m", display)
    if m:
        return round(float(m.group(1)) * 100)
    return None


def _parse_weight_kg(display: str | None) -> int | None:
    if not display:
        return None
    m = re.match(r"([\d.]+)\s*lbs", display)
    if m:
        return round(float(m.group(1)) * 0.4536)
    m = re.match(r"([\d.]+)\s*kg", display)
    if m:
        return round(float(m.group(1)))
    return None


def _parse_dob(display: str | None) -> str:
    # ESPN 足球接口格式为 "13/7/2007"（日/月/年）
    if not display:
        return ""
    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", display)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if mo > 12 >= d:
            d, mo = mo, d
        return f"{y}-{mo:02d}-{d:02d}"
    return ""


def _team_matches(candidate_team: str, team_names: list[str]) -> bool:
    c = normalize(candidate_team)
    if not c:
        return False
    for t in team_names:
        n = normalize(t)
        if len(n) >= 4 and (n in c or c in n):
            return True
    return False


def fetch_espn_profile(aid: str) -> dict[str, Any]:
    data = _get_json(ESPN_ATHLETE_URL.format(aid=aid))
    a = data.get("athlete") or {}
    pos = a.get("position") or {}
    flag = (a.get("flag") or {}).get("href", "")
    citizenship = a.get("citizenship") or ""
    if not citizenship and isinstance(a.get("citizenshipCountry"), dict):
        citizenship = a["citizenshipCountry"].get("name", "") or ""
    links = a.get("links") or []
    espn_url = next((l.get("href") for l in links if "playercard" in (l.get("rel") or [])), "")
    if not espn_url:
        espn_url = next((l.get("href") for l in links if l.get("href", "").startswith("https://www.espn.com")), "")
    return {
        "dob": _parse_dob(a.get("displayDOB")),
        "age": a.get("age"),
        "citizenship": citizenship or "",
        "citizenship_cn": to_cn_nation(citizenship or ""),
        "flag": flag,
        "height_cm": _parse_height_cm(a.get("displayHeight")),
        "weight_kg": _parse_weight_kg(a.get("displayWeight")),
        "position_en": pos.get("displayName", ""),
        "position_cn": POSITION_NAME_CN.get(pos.get("displayName", ""), pos.get("displayName", "")),
        "espn_url": espn_url,
    }


def _tsdb_search(name: str) -> list[dict[str, Any]]:
    global _last_tsdb_call
    wait = TSDB_INTERVAL_SEC - (time.time() - _last_tsdb_call)
    if wait > 0:
        time.sleep(wait)
    _last_tsdb_call = time.time()
    try:
        data = _get_json(TSDB_SEARCH_URL.format(q=urllib.parse.quote(name)))
    except urllib.error.HTTPError as err:
        if err.code == 429:
            time.sleep(30)
            _last_tsdb_call = time.time()
            data = _get_json(TSDB_SEARCH_URL.format(q=urllib.parse.quote(name)))
        else:
            raise
    return [p for p in (data.get("player") or []) if p.get("strSport") == "Soccer"]


def find_photo_tsdb(name: str, team_names: list[str]) -> dict[str, str] | None:
    candidates = _tsdb_search(name)
    # 只接受“所属球队对得上”的结果；同名不同人时宁可不用，避免张冠李戴
    chosen = next((p for p in candidates if _team_matches(p.get("strTeam", ""), team_names)), None)
    if not chosen:
        return None
    img = chosen.get("strCutout") or chosen.get("strThumb") or chosen.get("strRender") or ""
    if not img:
        return None
    return {
        "photo_small": f"{img}/small",
        "photo_large": f"{img}/medium",
        "photo_source": "TheSportsDB",
        "tsdb_dob": chosen.get("dateBorn") or "",
        "tsdb_nationality": chosen.get("strNationality") or "",
    }


def find_photo_wikipedia(name: str, team_names: list[str], birth_year: str) -> dict[str, str] | None:
    titles = [name, f"{name} (footballer)"]
    if birth_year:
        titles.append(f"{name} (footballer, born {birth_year})")
    for title in titles:
        try:
            d = _get_json(WIKI_SUMMARY_URL.format(title=urllib.parse.quote(title.replace(" ", "_"))))
        except Exception:
            continue
        if d.get("type") != "standard":
            continue
        desc = (d.get("description") or "").lower()
        extract = d.get("extract") or ""
        if "footballer" not in desc:
            continue
        team_ok = any(len(normalize(t)) >= 4 and normalize(t) in normalize(extract) for t in team_names)
        year_ok = bool(birth_year) and birth_year in desc
        if not (team_ok or year_ok):
            continue
        thumb = (d.get("thumbnail") or {}).get("source", "")
        if not thumb:
            return None
        large = (d.get("originalimage") or {}).get("source", "") or thumb
        return {
            "photo_small": thumb,
            "photo_large": large if large.lower().endswith((".jpg", ".jpeg", ".png", ".webp")) else thumb,
            "photo_source": "Wikipedia",
        }
    return None


def load_cache() -> dict[str, Any]:
    if PLAYERS_FILE.exists():
        try:
            return json.loads(PLAYERS_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def save_cache(cache: dict[str, Any]) -> None:
    PLAYERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    PLAYERS_FILE.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")


def _is_stale(ts: str | None, days: int) -> bool:
    if not ts:
        return True
    try:
        return _now() - datetime.fromisoformat(ts) > timedelta(days=days)
    except Exception:
        return True


def _is_famous_club(team_names: list[str]) -> bool:
    return any(normalize(t) in FAMOUS_CLUBS for t in team_names)


def ensure_profiles(requests: list[dict[str, Any]]) -> dict[str, Any]:
    """requests: [{"id", "name", "team_names": [...]}]，返回完整缓存。"""
    cache = load_cache()
    todo = []
    for r in requests:
        entry = cache.get(r["id"])
        is_famous = _is_famous_club(r.get("team_names", []))
        need_profile = not entry or _is_stale(entry.get("fetched_at"), PROFILE_REFRESH_DAYS)
        need_photo = is_famous and (
            not entry or (not entry.get("photo_small") and _is_stale(entry.get("photo_checked_at"), PHOTO_RETRY_DAYS))
        )
        if need_profile or need_photo:
            todo.append((r, need_profile, need_photo))

    if todo:
        print(f"正在补充 {len(todo)} 名出场球员的基础资料与豪门头像（首次运行需几秒，之后走本地缓存）...")

    for i, (r, need_profile, need_photo) in enumerate(todo, 1):
        aid, name = r["id"], r["name"]
        entry = cache.get(aid, {"id": aid})
        entry["name"] = name

        if need_profile:
            try:
                entry.update(fetch_espn_profile(aid))
                entry["fetched_at"] = _now().isoformat()
            except Exception as err:
                print(f"  [{i}/{len(todo)}] {name} 基本资料获取失败：{err}")

        if need_photo:
            photo = None
            try:
                photo = find_photo_tsdb(name, r["team_names"])
            except Exception as err:
                print(f"  [{i}/{len(todo)}] {name} TheSportsDB 查询失败：{err}")
            if not photo:
                photo = find_photo_wikipedia(name, r["team_names"], (entry.get("dob") or "")[:4])
            if not photo and _url_exists(ESPN_HEADSHOT_URL.format(aid=aid)):
                url = ESPN_HEADSHOT_URL.format(aid=aid)
                photo = {"photo_small": url, "photo_large": url, "photo_source": "ESPN"}
            if photo:
                entry.update(photo)
            entry["photo_checked_at"] = _now().isoformat()

        cache[aid] = entry
        if i % 10 == 0:
            save_cache(cache)
            print(f"  已处理 {i}/{len(todo)}")

    save_cache(cache)
    return cache


def load_overrides() -> dict[str, Any]:
    if not OVERRIDES_FILE.exists():
        return {}
    try:
        data = json.loads(OVERRIDES_FILE.read_text(encoding="utf-8"))
    except Exception as err:
        print(f"警告：player_overrides.json 格式有误，已忽略（{err}）")
        return {}
    return {k: v for k, v in (data.get("players") or {}).items() if not k.startswith("_")}


def merged_profiles() -> dict[str, Any]:
    """读取缓存并合并手动维护的身价/头像，供网页使用。"""
    cache = load_cache()
    overrides = load_overrides()
    by_name = {normalize(k): v for k, v in overrides.items()}
    out: dict[str, Any] = {}
    for aid, p in cache.items():
        merged = dict(p)
        ov = overrides.get(aid) or by_name.get(normalize(p.get("name", "")))
        if ov:
            for key in ("market_value", "market_value_date", "photo"):
                if ov.get(key):
                    merged[key] = ov[key]
            if ov.get("photo"):
                merged["photo_small"] = ov["photo"]
                merged["photo_large"] = ov["photo"]
                merged["photo_source"] = "手动指定"
        for drop in ("fetched_at", "photo_checked_at", "tsdb_dob", "tsdb_nationality"):
            merged.pop(drop, None)
        out[aid] = merged
    return out
