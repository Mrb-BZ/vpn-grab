"""节点去重、地区识别与命名。"""
from __future__ import annotations

import re

from .parsers import dedupe_key

# cc -> (中文名, [别名...])
REGIONS = {
    "HK": ("香港", ["香港", "hong kong", "hongkong", "🇭🇰"]),
    "TW": ("台湾", ["台湾", "台北", "taiwan", "taipei"]),
    "MO": ("澳门", ["澳门", "macau", "macao"]),
    "CN": ("中国", ["中国", "回国", "china", "mainland"]),
    "JP": ("日本", ["日本", "东京", "大阪", "japan", "tokyo", "osaka"]),
    "SG": ("新加坡", ["新加坡", "狮城", "singapore"]),
    "US": ("美国", ["美国", "洛杉矶", "硅谷", "西雅图", "纽约", "united states", "america", "usa", "los angeles", "san jose", "seattle", "new york", "dallas", "chicago"]),
    "KR": ("韩国", ["韩国", "首尔", "korea", "seoul"]),
    "GB": ("英国", ["英国", "伦敦", "united kingdom", "britain", "england", "london", "uk"]),
    "DE": ("德国", ["德国", "法兰克福", "germany", "frankfurt"]),
    "FR": ("法国", ["法国", "巴黎", "france", "paris"]),
    "NL": ("荷兰", ["荷兰", "阿姆斯特丹", "netherlands", "holland", "amsterdam"]),
    "CA": ("加拿大", ["加拿大", "多伦多", "温哥华", "canada", "toronto", "vancouver"]),
    "AU": ("澳大利亚", ["澳大利亚", "澳洲", "悉尼", "australia", "sydney"]),
    "RU": ("俄罗斯", ["俄罗斯", "莫斯科", "russia", "moscow"]),
    "IN": ("印度", ["印度", "india", "mumbai"]),
    "TR": ("土耳其", ["土耳其", "turkey", "türkiye", "istanbul"]),
    "MY": ("马来西亚", ["马来西亚", "吉隆坡", "malaysia", "kuala lumpur"]),
    "TH": ("泰国", ["泰国", "曼谷", "thailand", "bangkok"]),
    "VN": ("越南", ["越南", "vietnam", "viet nam"]),
    "PH": ("菲律宾", ["菲律宾", "philippines", "manila"]),
    "ID": ("印度尼西亚", ["印度尼西亚", "印尼", "indonesia", "jakarta"]),
    "BR": ("巴西", ["巴西", "brazil", "sao paulo"]),
    "IT": ("意大利", ["意大利", "italy", "milan"]),
    "ES": ("西班牙", ["西班牙", "spain", "madrid"]),
    "SE": ("瑞典", ["瑞典", "sweden", "stockholm"]),
    "CH": ("瑞士", ["瑞士", "switzerland", "zurich"]),
    "FI": ("芬兰", ["芬兰", "finland", "helsinki"]),
    "PL": ("波兰", ["波兰", "poland", "warsaw"]),
    "UA": ("乌克兰", ["乌克兰", "ukraine", "kyiv"]),
    "AE": ("阿联酋", ["阿联酋", "迪拜", "united arab emirates", "dubai", "uae"]),
    "IL": ("以色列", ["以色列", "israel", "tel aviv"]),
    "IR": ("伊朗", ["伊朗", "iran", "tehran"]),
    "RO": ("罗马尼亚", ["罗马尼亚", "romania", "bucharest"]),
    "CZ": ("捷克", ["捷克", "czech", "czechia", "prague"]),
    "AT": ("奥地利", ["奥地利", "austria", "vienna"]),
    "BE": ("比利时", ["比利时", "belgium", "brussels"]),
    "DK": ("丹麦", ["丹麦", "denmark", "copenhagen"]),
    "NO": ("挪威", ["挪威", "norway", "oslo"]),
    "IE": ("爱尔兰", ["爱尔兰", "ireland", "dublin"]),
    "NZ": ("新西兰", ["新西兰", "new zealand", "auckland"]),
    "AR": ("阿根廷", ["阿根廷", "argentina", "buenos aires"]),
    "MX": ("墨西哥", ["墨西哥", "mexico"]),
    "ZA": ("南非", ["南非", "south africa", "johannesburg"]),
    "EG": ("埃及", ["埃及", "egypt", "cairo"]),
    "SA": ("沙特阿拉伯", ["沙特", "saudi"]),
    "PK": ("巴基斯坦", ["巴基斯坦", "pakistan"]),
    "BD": ("孟加拉国", ["孟加拉", "bangladesh"]),
    "MM": ("缅甸", ["缅甸", "myanmar"]),
    "KH": ("柬埔寨", ["柬埔寨", "cambodia"]),
    "KZ": ("哈萨克斯坦", ["哈萨克", "kazakhstan", "almaty"]),
    "PT": ("葡萄牙", ["葡萄牙", "portugal", "lisbon"]),
    "GR": ("希腊", ["希腊", "greece", "athens"]),
    "HU": ("匈牙利", ["匈牙利", "hungary", "budapest"]),
    "BG": ("保加利亚", ["保加利亚", "bulgaria", "sofia"]),
    "RS": ("塞尔维亚", ["塞尔维亚", "serbia", "belgrade"]),
    "LT": ("立陶宛", ["立陶宛", "lithuania", "vilnius"]),
    "LV": ("拉脱维亚", ["拉脱维亚", "latvia", "riga"]),
    "EE": ("爱沙尼亚", ["爱沙尼亚", "estonia", "tallinn"]),
    "MD": ("摩尔多瓦", ["摩尔多瓦", "moldova", "chisinau"]),
    "GE": ("格鲁吉亚", ["格鲁吉亚", "georgia", "tbilisi"]),
    "AM": ("亚美尼亚", ["亚美尼亚", "armenia", "yerevan"]),
    "AZ": ("阿塞拜疆", ["阿塞拜疆", "azerbaijan", "baku"]),
    "IQ": ("伊拉克", ["伊拉克", "iraq", "baghdad"]),
    "NG": ("尼日利亚", ["尼日利亚", "nigeria", "lagos"]),
    "KE": ("肯尼亚", ["肯尼亚", "kenya", "nairobi"]),
    "CL": ("智利", ["智利", "chile", "santiago"]),
    "CO": ("哥伦比亚", ["哥伦比亚", "colombia", "bogota"]),
    "PE": ("秘鲁", ["秘鲁", "peru", "lima"]),
    "PA": ("巴拿马", ["巴拿马", "panama"]),
    "CR": ("哥斯达黎加", ["哥斯达黎加", "costa rica"]),
    "PR": ("波多黎各", ["波多黎各", "puerto rico"]),
    "HR": ("克罗地亚", ["克罗地亚", "croatia", "zagreb"]),
    "SK": ("斯洛伐克", ["斯洛伐克", "slovakia", "bratislava"]),
    "SI": ("斯洛文尼亚", ["斯洛文尼亚", "slovenia", "ljubljana"]),
    "IS": ("冰岛", ["冰岛", "iceland", "reykjavik"]),
    "LU": ("卢森堡", ["卢森堡", "luxembourg"]),
    "MT": ("马耳他", ["马耳他", "malta"]),
    "CY": ("塞浦路斯", ["塞浦路斯", "cyprus"]),
    "BN": ("文莱", ["文莱", "brunei"]),
    "LA": ("老挝", ["老挝", "laos"]),
    "MN": ("蒙古", ["蒙古", "mongolia"]),
    "NP": ("尼泊尔", ["尼泊尔", "nepal"]),
    "LK": ("斯里兰卡", ["斯里兰卡", "sri lanka"]),
    "QA": ("卡塔尔", ["卡塔尔", "qatar"]),
    "KW": ("科威特", ["科威特", "kuwait"]),
    "BH": ("巴林", ["巴林", "bahrain"]),
    "OM": ("阿曼", ["阿曼", "oman"]),
    "JO": ("约旦", ["约旦", "jordan"]),
    "LB": ("黎巴嫩", ["黎巴嫩", "lebanon"]),
    "UZ": ("乌兹别克斯坦", ["乌兹别克", "uzbekistan"]),
    "BY": ("白俄罗斯", ["白俄罗斯", "belarus"]),
    "AL": ("阿尔巴尼亚", ["阿尔巴尼亚", "albania"]),
    "MK": ("北马其顿", ["北马其顿", "macedonia"]),
    "BA": ("波黑", ["波黑", "bosnia"]),
    "ME": ("黑山", ["黑山", "montenegro"]),
    "GH": ("加纳", ["加纳", "ghana"]),
    "TZ": ("坦桑尼亚", ["坦桑尼亚", "tanzania"]),
    "ET": ("埃塞俄比亚", ["埃塞俄比亚", "ethiopia"]),
    "MA": ("摩洛哥", ["摩洛哥", "morocco"]),
    "TN": ("突尼斯", ["突尼斯", "tunisia"]),
    "DZ": ("阿尔及利亚", ["阿尔及利亚", "algeria"]),
    "EC": ("厄瓜多尔", ["厄瓜多尔", "ecuador"]),
    "UY": ("乌拉圭", ["乌拉圭", "uruguay"]),
    "PY": ("巴拉圭", ["巴拉圭", "paraguay"]),
    "BO": ("玻利维亚", ["玻利维亚", "bolivia"]),
    "VE": ("委内瑞拉", ["委内瑞拉", "venezuela"]),
    "GT": ("危地马拉", ["危地马拉", "guatemala"]),
    "DO": ("多米尼加", ["多米尼加", "dominican republic"]),
    "JM": ("牙买加", ["牙买加", "jamaica"]),
    "TT": ("特立尼达", ["特立尼达", "trinidad"]),
    "BS": ("巴哈马", ["巴哈马", "bahamas"]),
    "BB": ("巴巴多斯", ["巴巴多斯", "barbados"]),
    "FJ": ("斐济", ["斐济", "fiji"]),
    "PG": ("巴布亚新几内亚", ["巴布亚", "papua"]),
    "GU": ("关岛", ["关岛", "guam"]),
    "SC": ("塞舌尔", ["塞舌尔", "seychelles"]),
    "MU": ("毛里求斯", ["毛里求斯", "mauritius"]),
    "SN": ("塞内加尔", ["塞内加尔", "senegal"]),
    "CI": ("科特迪瓦", ["科特迪瓦", "ivory coast"]),
    "CM": ("喀麦隆", ["喀麦隆", "cameroon"]),
    "UG": ("乌干达", ["乌干达", "uganda"]),
    "ZW": ("津巴布韦", ["津巴布韦", "zimbabwe"]),
    "ZM": ("赞比亚", ["赞比亚", "zambia"]),
    "MZ": ("莫桑比克", ["莫桑比克", "mozambique"]),
    "AO": ("安哥拉", ["安哥拉", "angola"]),
    "NA": ("纳米比亚", ["纳米比亚", "namibia"]),
    "BW": ("博茨瓦纳", ["博茨瓦纳", "botswana"]),
}

_ALIAS_SORTED = None


def flag(cc: str) -> str:
    if not cc or len(cc) != 2 or not cc.isalpha():
        return ""
    return "".join(chr(0x1F1E6 + ord(c) - 65) for c in cc.upper())


def region_label(cc: str) -> str:
    """组名：🇯🇵 日本；未知直接用代码。"""
    cc = (cc or "").upper()
    zh = REGIONS.get(cc, (cc or "其他", []))[0]
    return ("%s %s" % (flag(cc), zh)).strip()


def guess_cc(text: str):
    if not text:
        return None
    # 1) 国旗 emoji
    m = re.search(r"[\U0001F1E6-\U0001F1FF]{2}", text)
    if m:
        cc = "".join(chr(ord(ch) - 0x1F1E6 + 65) for ch in m.group(0))
        if cc in REGIONS:
            return cc
    low = text.lower()
    # 2) 中文名 / 英文别名（长的优先）
    global _ALIAS_SORTED
    if _ALIAS_SORTED is None:
        pairs = []
        for cc, (_zh, aliases) in REGIONS.items():
            for a in aliases:
                if a and not a.startswith("🇦"):
                    pairs.append((len(a), a.lower(), cc))
        pairs.sort(reverse=True)
        _ALIAS_SORTED = pairs
    for _l, a, cc in _ALIAS_SORTED:
        if a.isascii() and len(a) <= 3:
            # 短英文别名（uk/usa…）必须整词匹配，避免 "uk" 命中 "ukraine"
            if re.search(r"(?<![a-z])" + re.escape(a) + r"(?![a-z])", low):
                return cc
        elif a in low:
            return cc
    # 3) 独立两位国家代码
    for cc in REGIONS:
        if len(cc) == 2 and re.search(r"(?<![A-Za-z])" + cc + r"(?![A-Za-z])", text):
            return cc
    return None


def dedupe_nodes(items):
    """唯一键去重；同键优先保留带 URI 的条目，否则保留先到的。"""
    chosen = {}
    for it in items:
        k = dedupe_key(it["proxy"])
        old = chosen.get(k)
        if old is None:
            chosen[k] = it
        elif old.get("uri") is None and it.get("uri") is not None:
            chosen[k] = it
    return list(chosen.values())


def assign_names(items):
    """原地写入 cc / region / name。cc 来自 hint，其次 server 字面（不查 GeoIP）。"""
    counters = {}
    used = set()
    for it in items:
        proxy = it["proxy"]
        hint = it.get("hint") or ""
        cc = guess_cc(hint)
        if not cc:
            cc = guess_cc(str(proxy.get("server", "")))
        it["cc"] = cc
        it["region"] = REGIONS.get(cc, (cc, []))[0] if cc else "其他"
        if cc:
            counters[cc] = counters.get(cc, 0) + 1
            name = "%s %s-%02d" % (flag(cc), cc, counters[cc])
        else:
            name = "%s-%s:%s" % (proxy.get("type", "node"), proxy.get("server", "?"), proxy.get("port", "?"))
        base = name
        n = 2
        while name in used:
            name = "%s (%d)" % (base, n)
            n += 1
        used.add(name)
        it["name"] = name
    return items
