import pytest
from investment_agent.issuers import issued_by


@pytest.mark.parametrize("company, security", [("中国建设银行股份有限公司", "25建行二级资本债03BC"), ("上海浦东发展银行股份有限公司", "20浦发银行二级04"), ("国开行", "25国开15"), ("中国农业发展银行", "26农发清发09"), ("上海银行股份有限公司", "上银转债"),
    ("重庆银行股份有限公司", "重银转债"), ("中国神华能源股份有限公司", "中国神华"), ("中国人寿保险股份有限公司", "24中国人寿资本补充债01BC"), ("中国银行股份有限公司", "24中行TLAC非资本债01A"), ("北京市燃气集团有限责任公司", "25北京燃气MTN001"), ("广发银行股份有限公司", "24广发银行二级资本债01A")])
def test_match(company, security): assert issued_by(company, security)


@pytest.mark.parametrize("company, security", [("中国银行股份有限公司", "26农业银行CD069"), ("上海银行股份有限公司", "26上海农商银行CD028"), ("国家开发银行", "26国开证券CP001"), ("招商银行股份有限公司", "招商轮船"), ("广发证券股份有限公司", "25广发银行二级资本债01BC"), ("中国银行股份有限公司", "中国平安"), ("兴业银行股份有限公司", "26国债09")])
def test_no_match(company, security): assert not issued_by(company, security)
