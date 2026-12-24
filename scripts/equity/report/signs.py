"""Numbers in the material and in a report, with their signs. A fall may be printed as "-37.57%" or as "跌了 37.57%"; both are right
when the material says -37.57, and "+37.57%", "涨了 37.57%" or a bare "收益率 37.57%" are not."""
import re

UNIT = {"万亿": 1e12, "千亿": 1e11, "百亿": 1e10, "亿": 1e8, "千万": 1e7, "百万": 1e6, "万": 1e4}
DOWN = "跌|降|亏|负|回撤|下滑|下行|回落|减少|减至|缩水|缩小|萎缩|收窄|流出|赎回|低于|低了|低约|落后|跑输|输给|输了|损失|少了|少赚|倒退|恶化|拖累"
UP = "涨|升|增|赚|盈利|正收益|跑赢|领先|高出|超额|反弹|回升|流入|多赚|多出"
NEUTRAL = "涨跌|升降|增减|盈亏|正负|止跌|止亏|扭亏|没有亏|没有跌|没有下跌|不亏|不跌|抗跌|跌幅较小"
FELL = r"(?:负的?|跌了?|跌幅(?:为|是|达到?)?|下滑|下降|减少|回落|倒退|缩水|损失|跑输|亏损率?|亏了?)(?:了|为|是|约|大约|近|将近|超过)?\s*$"      # right before the number: "下降到 20%" is not a fall of 20%
tidy = lambda t: re.sub("[−－﹣]", "-", t).replace("＋", "+")
MINUS = r"(?<![\d.A-Za-z%％)）-])-"      # not the dash of a date, a range or a code


def numbers(x):
    """Every number in a block, in text too, with its sign."""
    if isinstance(x, bool) or x is None: return []
    if isinstance(x, (int, float)): return [float(x)]
    if isinstance(x, dict): return [n for k, v in x.items() if k != "代码" for n in numbers(v)]
    if isinstance(x, list): return [n for v in x for n in numbers(v)]
    out = []; t = tidy(str(x))
    for m in re.finditer(rf"({MINUS})?(\d[\d,]*(?:\.\d+)?)", t):
        v = float(m[2].replace(",", "") or 0) * (-1 if m[1] else 1); u = re.match(r" ?(万亿|千亿|百亿|亿|千万|百万|万)", t[m.end():]); out += [v] + ([v * UNIT[u[1]]] if u else [])
    return out


def matches(v, digits, unit, pool):
    """Numbers of the pool with this size after rounding to the digits printed. Signs are not compared here."""
    return [n for n in pool if abs(abs(n) / unit - v) <= .5 * 10 ** -digits + 1e-9 * max(1, v)]


def sign_fits(sentence, start, end, same_size):
    """Does the sign, or the wording around the number at sentence[start:end], agree with one of the numbers of the same size?"""
    s = tidy(sentence); neg, pos = any(n < 0 for n in same_size), any(n >= 0 for n in same_size); raw = s[start:end]
    if raw.startswith("-") and re.match(MINUS, s[start:start + 1]) and not (start and s[start - 1] in "%％)）"): return neg or not any(n > 0 for n in same_size)
    if re.match(r" ?个?百分点", s[end:]): return True      # a difference the writer worked out; it only happens to equal a number of the block
    before = re.split("[，；。：（(]", re.sub(NEUTRAL, lambda m: "□" * len(m[0]), s[:start]))[-1]      # this clause only; 、 keeps a list together
    if before.rstrip().endswith("+"): return pos
    if pos: return neg or not re.search(FELL, before)
    words = list(re.finditer(rf"({DOWN})|({UP})", before)); near = re.match(rf"[^，。；！？\d]{{0,12}}?(?:({DOWN})|({UP}))", s[end:])
    return bool(near and near[1]) or bool(words and words[-1][1])
