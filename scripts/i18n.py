"""中文化映射：赛事、球队、位置、国籍。

找不到对应中文时会保留原文，你可以随时在这里补充。
"""

from __future__ import annotations

import unicodedata

LEAGUE_CN_MAP = {
    "Spanish LALIGA": "西班牙足球甲级联赛",
    "LaLiga": "西班牙足球甲级联赛",
    "UEFA Champions League": "欧洲冠军联赛",
    "Copa del Rey": "西班牙国王杯",
    "Spanish Supercopa": "西班牙超级杯",
    "Club Friendly": "俱乐部友谊赛",
    "UEFA Europa League": "欧足联欧洲联赛",
    "FIFA Club World Cup": "世俱杯",
}

TEAM_CN_MAP = {
    "Barcelona": "巴塞罗那",
    "Real Madrid": "皇家马德里",
    "Atlético Madrid": "马德里竞技",
    "Atletico Madrid": "马德里竞技",
    "Sevilla": "塞维利亚",
    "Real Sociedad": "皇家社会",
    "Athletic Club": "毕尔巴鄂竞技",
    "Villarreal": "比利亚雷亚尔",
    "Real Betis": "皇家贝蒂斯",
    "Valencia": "瓦伦西亚",
    "Girona": "赫罗纳",
    "Celta Vigo": "塞尔塔",
    "Osasuna": "奥萨苏纳",
    "Getafe": "赫塔菲",
    "Mallorca": "马略卡",
    "Rayo Vallecano": "巴列卡诺",
    "Espanyol": "西班牙人",
    "Alavés": "阿拉维斯",
    "Deportivo Alavés": "阿拉维斯",
    "Las Palmas": "拉斯帕尔马斯",
    "Valladolid": "巴拉多利德",
    "Leganés": "莱加内斯",
    "Elche": "埃尔切",
    "Levante": "莱万特",
    "Real Oviedo": "皇家奥维耶多",
    "Racing Santander": "桑坦德竞技",
    "Málaga": "马拉加",
    "Malaga": "马拉加",
    "Almería": "阿尔梅里亚",
    "Cádiz": "加的斯",
    "Granada": "格拉纳达",
    "Deportivo": "拉科鲁尼亚",
    "Deportivo La Coruña": "拉科鲁尼亚",
    "Deportivo de A Coruña": "拉科鲁尼亚",
    "Aston Villa": "阿斯顿维拉",
    "Sabah FK": "萨巴赫",
    "Sabah": "萨巴赫",
    "Birmingham City": "伯明翰",
    "Bayern Munich": "拜仁慕尼黑",
    "Borussia Dortmund": "多特蒙德",
    "Bayer Leverkusen": "勒沃库森",
    "Paris Saint-Germain": "巴黎圣日耳曼",
    "Inter Milan": "国际米兰",
    "Internazionale": "国际米兰",
    "AC Milan": "AC米兰",
    "Juventus": "尤文图斯",
    "Napoli": "那不勒斯",
    "Liverpool": "利物浦",
    "Arsenal": "阿森纳",
    "Manchester City": "曼城",
    "Manchester United": "曼联",
    "Chelsea": "切尔西",
    "Tottenham Hotspur": "托特纳姆热刺",
    "Newcastle United": "纽卡斯尔联",
    "Benfica": "本菲卡",
    "Porto": "波尔图",
    "Sporting CP": "葡萄牙体育",
    "Monaco": "摩纳哥",
    "Atalanta": "亚特兰大",
    "Club Brugge": "布鲁日",
    "PSV Eindhoven": "埃因霍温",
    "Ajax": "阿贾克斯",
    "Feyenoord": "费耶诺德",
    "Celtic": "凯尔特人",
    "Galatasaray": "加拉塔萨雷",
}

POS_CN_MAP = {
    "G": "门将", "GK": "门将",
    "CD-L": "左中卫", "CD-R": "右中卫", "CD": "中后卫", "CB": "中后卫", "SW": "清道夫",
    "LB": "左后卫", "RB": "右后卫", "LWB": "左翼卫", "RWB": "右翼卫", "D": "后卫",
    "DM": "后腰", "CDM": "后腰", "DM-L": "左后腰", "DM-R": "右后腰",
    "CM": "中前卫", "CM-L": "左中前卫", "CM-R": "右中前卫", "M": "中场",
    "LM": "左中场", "RM": "右中场",
    "AM": "前腰", "CAM": "前腰", "AM-L": "左前腰", "AM-R": "右前腰",
    "LW": "左边锋", "RW": "右边锋", "LF": "左边锋", "RF": "右边锋",
    "CF": "中锋", "CF-L": "左中锋", "CF-R": "右中锋", "F": "前锋", "ST": "中锋",
    "SUB": "替补",
}

POSITION_NAME_CN = {
    "Goalkeeper": "门将",
    "Defender": "后卫",
    "Midfielder": "中场",
    "Forward": "前锋",
}

NATION_CN_MAP = {
    "Spain": "西班牙", "Portugal": "葡萄牙", "Brazil": "巴西", "Netherlands": "荷兰", "Germany": "德国",
    "France": "法国", "England": "英格兰", "Poland": "波兰", "Uruguay": "乌拉圭", "Argentina": "阿根廷",
    "Denmark": "丹麦", "Italy": "意大利", "Belgium": "比利时", "Croatia": "克罗地亚", "Morocco": "摩洛哥",
    "Cameroon": "喀麦隆", "Senegal": "塞内加尔", "Gabon": "加蓬", "Azerbaijan": "阿塞拜疆", "Colombia": "哥伦比亚",
    "Mexico": "墨西哥", "United States": "美国", "USA": "美国", "Nigeria": "尼日利亚", "Ghana": "加纳",
    "Ivory Coast": "科特迪瓦", "Côte d'Ivoire": "科特迪瓦", "Japan": "日本", "South Korea": "韩国",
    "Korea Republic": "韩国", "Sweden": "瑞典", "Norway": "挪威", "Switzerland": "瑞士", "Austria": "奥地利",
    "Serbia": "塞尔维亚", "Scotland": "苏格兰", "Wales": "威尔士", "Republic of Ireland": "爱尔兰",
    "Ireland": "爱尔兰", "Northern Ireland": "北爱尔兰", "Turkey": "土耳其", "Türkiye": "土耳其",
    "Greece": "希腊", "Ukraine": "乌克兰", "Czechia": "捷克", "Czech Republic": "捷克", "Slovakia": "斯洛伐克",
    "Slovenia": "斯洛文尼亚", "Hungary": "匈牙利", "Romania": "罗马尼亚", "Algeria": "阿尔及利亚",
    "Tunisia": "突尼斯", "Egypt": "埃及", "Mali": "马里", "Guinea": "几内亚", "Congo DR": "刚果（金）",
    "DR Congo": "刚果（金）", "Ecuador": "厄瓜多尔", "Paraguay": "巴拉圭", "Chile": "智利", "Peru": "秘鲁",
    "Venezuela": "委内瑞拉", "Curaçao": "库拉索", "Suriname": "苏里南", "Australia": "澳大利亚",
    "Canada": "加拿大", "Georgia": "格鲁吉亚", "Albania": "阿尔巴尼亚", "Kosovo": "科索沃",
    "North Macedonia": "北马其顿", "Bosnia and Herzegovina": "波黑", "Bosnia-Herzegovina": "波黑",
    "Montenegro": "黑山", "Iceland": "冰岛", "Finland": "芬兰", "Israel": "以色列", "Iran": "伊朗",
    "Cape Verde": "佛得角", "Cape Verde Islands": "佛得角", "Equatorial Guinea": "赤道几内亚",
    "Angola": "安哥拉", "Mozambique": "莫桑比克", "Zambia": "赞比亚", "Burkina Faso": "布基纳法索",
    "Benin": "贝宁", "Togo": "多哥", "Jamaica": "牙买加", "Honduras": "洪都拉斯", "Costa Rica": "哥斯达黎加",
    "Panama": "巴拿马", "Dominican Republic": "多米尼加", "Russia": "俄罗斯", "Belarus": "白俄罗斯",
    "Lithuania": "立陶宛", "Latvia": "拉脱维亚", "Estonia": "爱沙尼亚", "Luxembourg": "卢森堡",
    "Armenia": "亚美尼亚", "Kazakhstan": "哈萨克斯坦", "Uzbekistan": "乌兹别克斯坦", "New Zealand": "新西兰",
    "Bulgaria": "保加利亚", "Cyprus": "塞浦路斯", "Malta": "马耳他", "Moldova": "摩尔多瓦",
    "Haiti": "海地", "Guinea-Bissau": "几内亚比绍", "Sierra Leone": "塞拉利昂", "Kenya": "肯尼亚",
    "South Africa": "南非", "Saudi Arabia": "沙特阿拉伯", "Qatar": "卡塔尔", "China PR": "中国", "China": "中国",
}


def normalize(text: str) -> str:
    """去掉重音符号并转小写，用于模糊匹配名字。"""
    nfkd = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in nfkd if not unicodedata.combining(c)).lower().strip()


def to_cn_team(name: str) -> str:
    if not name:
        return ""
    if name in TEAM_CN_MAP:
        return TEAM_CN_MAP[name]
    n = normalize(name)
    for key, val in TEAM_CN_MAP.items():
        k = normalize(key)
        if len(k) >= 4 and (n.startswith(k) or k.startswith(n)):
            return val
    return name


def to_cn_league(name: str) -> str:
    return LEAGUE_CN_MAP.get(name, name or "足球赛事")


def to_cn_pos(abbr: str) -> str:
    return POS_CN_MAP.get(abbr, abbr or "-")


def to_cn_nation(name: str) -> str:
    return NATION_CN_MAP.get(name, name or "")
