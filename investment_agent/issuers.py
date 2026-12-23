"""Which disclosed holdings were issued by a named company. Security names use abbreviations, so this is matching by name: it can still miss some, and the report says so."""
import re

# company -> forms used in security names. 上银/重银/... are the forms of convertible bonds.
FORMS = {"国家开发银行": "国开(?!证券)", "国开行": "国开(?!证券)", "中国农业发展银行": "农发", "农发行": "农发", "农业发展银行": "农发", "中国进出口银行": "进出", "进出口行": "进出", "进出口银行": "进出",
         "工商银行": "工商银行|工行", "建设银行": "建设银行|建行", "农业银行": "农业银行|农行", "中国银行": "中国银行|中行", "交通银行": "交通银行|交行", "招商银行": "招商银行|招行", "上海浦东发展银行": "浦发", "浦发银行": "浦发",
         "邮政储蓄银行": "邮储", "民生银行": "民生银行|民生转债", "兴业银行": "兴业银行|兴业转债", "中信银行": "中信银行|中信转债", "光大银行": "光大银行|光大转债", "上海银行": "上海银行|上银转债", "重庆银行": "重庆银行|重银转债",
         "南京银行": "南京银行|南银转债", "杭州银行": "杭州银行|杭银转债", "江苏银行": "江苏银行|苏银转债", "苏州银行": "苏州银行|苏行转债", "成都银行": "成都银行|成银转债", "青岛银行": "青岛银行|青银转债", "宁波银行": "宁波银行|宁行"}
LEGAL = re.compile(r"(集团)?(股份)?有限(责任)?公司$")
TYPE = re.compile(r"(二级|永续|资本|非资本|TLAC|CD|MTN|CP|SCP|转债|绿色|小微|科创|债|清发).*$")


def form(company):
    short = LEGAL.sub("", company); bank = short if short in FORMS else re.sub("^中国", "", short)
    if bank in FORMS: return FORMS[bank]
    return re.escape(re.sub(r"^中国(?=.{4})", "", re.sub(r"^(..)[市省]", r"\1", short)))


def issued_by(company, security):
    """True if the security's name carries the company's name, one of its usual short forms, or is the beginning of the full name (中国神华 -> 中国神华能源股份有限公司)."""
    core = TYPE.sub("", re.sub(r"^\d+", "", security))
    return bool(re.search(form(company), security)) or len(core) >= 3 and company.startswith(core)
