"""Offline China collector checks. No live quotes, credentials or external calls."""
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from report_samples import ROOT
from scripts import cn_calculate as calc, cn_sources as cn
from scripts.validate_report import read_catalogue, SURVEY_METRICS


def table(rows):
    return "<table>" + "".join("<tr>" + "".join(f"<td><p>{v}</p></td>" for v in row)
                                + "</tr>" for row in rows) + "</table>"


def city_table(cities, kind="新建商品住宅"):
    rows = [["城市", "环比", "同比", "年均"]*2,
            ["上月=100", "上年同月=100", "上年同期=100"]*2]
    for a, b in zip(cities[:35], cities[35:]):
        rows.append([a, "100.0", "99.8", "98.0", b, "99.6", "99.0", "97.0"])
    return f"<p>表1：2026年11月70个大中城市{kind}销售价格指数</p>" + table(rows)


class ChinaSources(TestCase):
    def example(self, metric, body, period="2026-11", released=None, url=None):
        if not url:
            url = "https://www.yicai.com/news/1.html" if released else cn.catalog()[metric]["public_pages"][0]
        with TemporaryDirectory() as tmp, patch.object(cn, "fetch", return_value=body.encode()):
            report = cn.collect(metric, period, [url], tmp, released)
            if report["sources"]:
                self.assertTrue(Path(report["sources"][0]["artifact"]).is_file())
            return report

    def test_catalog_and_no_unauthorized_downloads(self):
        self.assertTrue((ROOT/"references/metric.md").exists())
        catalog = cn.catalog()
        self.assertEqual(set(catalog), {key for key in read_catalogue() if key.startswith("CN-")})
        self.assertEqual(len(catalog), 80)
        self.assertFalse({"CN-TSFYTD", "CN-SHIBOR"} & catalog.keys())
        self.assertEqual(set(cn.SURVEYS), {k for k in SURVEY_METRICS if k.startswith("CN-")})
        self.assertEqual(catalog["CN-OMO"]["inputs"], ["CN-OMOIN", "CN-OMOOUT"])
        with TemporaryDirectory() as tmp, patch.object(cn, "fetch") as fetch:
            for removed in ("CN-SHIBOR", "CN-TSFYTD"):
                self.assertNotIn(removed, catalog)
                result = cn.collect(removed, "2026-11", [cn.NBS], tmp)
                self.assertTrue(result["errors"] and result["needs_web_check"])
            for key in ("CN-USDCNH", "CN-PRIVMFG", "CN-OMO", "CN-CGB1", "CN-DR007"):
                report = cn.collect(key, "2026-12-10", catalog[key]["public_pages"], tmp)
                self.assertTrue(report["needs_web_check"])
            for url in ("http://www.stats.gov.cn/x", "https://me@www.stats.gov.cn/file",
                        "https://www.stats.gov.cn.evil.com/", "https://127.0.0.1/",
                        "https://www.stats.gov.cn/announcement?token=private"):
                self.assertTrue(cn.collect("CN-CPI", "2026-11", [url], tmp)["errors"])
            fetch.assert_not_called()

    def test_city_table_layout_duplicates_and_missing_city(self):
        body = '<meta name="PubDate" content="2026/12/15 09:30">' + city_table(calc.CITIES)
        report = self.example("CN-NEW", body+body)
        self.assertFalse(report["needs_web_check"], report["errors"])
        src = report["sources"][0]
        self.assertEqual(src["published"], "2026-12-15T09:30:00+08:00")
        self.assertEqual(str(calc.calculate(src["calculator_inputs"]["mom"])["value"]), "-0.20")
        self.assertEqual(str(calc.calculate(src["calculator_inputs"]["yoy"])["value"]), "-0.60")
        for bad in (body.replace("北京", "天津"), body.replace("上月=100", "上月=1"),
                    body+body.replace("99.6", "99.5"), body.replace("11月", "10月")):
            self.assertTrue(self.example("CN-NEW", bad)["errors"])
        self.assertTrue(self.example("CN-USED", body)["errors"])

    def test_monthly_and_gdp_data(self):
        rows = [["指标","11月","1—11月"], ["绝对量","同比增长（%）"]*2,
                ["规模以上工业增加值","…","5.2","…","4.7"]]
        body = "<title>2026年11月份国民经济情况</title>" + table(rows)
        self.assertEqual(self.example("CN-IP", body)["sources"][0]["observation"]["value"], "5.2")
        self.assertTrue(self.example("CN-IP", body, "2026-01")["errors"])
        self.assertTrue(self.example("CN-IP", body, "2026-10")["errors"])
        gdp = ("<h1>2026年三季度GDP核算数据</h1>" +
               table([["", "绝对额（亿元）", "比上年同期增长（%）"], ["三季度","前三季度"]*2,
                      ["GDP","100","320","2.5","2.1"]]) + "<p>绝对额按现价计算，增长速度按不变价计算。</p>")
        self.assertEqual(self.example("CN-GDP", gdp, "2026Q3")["sources"][0]["observation"]["value"], "2.5")
        self.assertEqual(self.example("CN-NOMGDP", gdp, "2026Q3")["sources"][0]["component"]["value"], "100")
        self.assertTrue(self.example("CN-GDP", gdp, "2026Q2")["errors"])
        for metric in ("CN-GDP", "CN-NOMGDP"):
            stale = gdp + "<p>2025年三季度GDP已修订。</p>"
            self.assertTrue(self.example(metric, stale, "2025Q3")["errors"])

    def test_no_empty_pages_or_overwrite(self):
        url = cn.NBS + "x.html"
        empty = "<script>2026年11月CPI为2%</script><h1>请输入验证码</h1>"
        self.assertTrue(self.example("CN-CPI", empty)["errors"])
        lines = "<p>2026年11月居民消费价格指数同比上涨1.1%</p><style>hidden</style>"
        with TemporaryDirectory() as tmp, patch.object(cn, "fetch", return_value=lines.encode("gb18030")):
            first = cn.collect("CN-CPI", "2026-11", [url], tmp)
            self.assertTrue(first["needs_web_check"])
            self.assertNotIn("hidden", Path(first["sources"][0]["artifact"]).read_text())
            self.assertTrue(cn.collect("CN-CPI", "2026-11", [url], tmp)["errors"])

    def test_pbc_balances_and_monthly_flow_are_separate(self):
        credit = table([["金融机构人民币信贷收支表",""],["单位：亿元",""],["项目","2026.10","2026.11"],
                        ["各项贷款","900","1000"],["住户贷款","1","2"],["（2）中长期贷款","4","10"],
                        ["企（事）业单位贷款","3","4"],["（2）中长期贷款","5","20"]])
        for metric, value in [("CN-LOANBAL", "1000"), ("CN-HHBAL", "10"), ("CN-CORPBAL", "20")]:
            self.assertEqual(self.example(metric, credit)["sources"][0]["observation"]["value"], value)
        self.assertTrue(self.example("CN-HH", credit)["needs_web_check"])
        flow = table([["社会融资规模增量统计表",""],["单位：亿元人民币",""],
                      ["社会融资规模增量","人民币贷款","政府债券"],["2026.11","20","8","5"]])
        self.assertEqual(self.example("CN-GOV", flow)["sources"][0]["observation"]["value"], "5")
        self.assertEqual(self.example("CN-TSF", flow)["sources"][0]["observation"]["value"], "20")
        self.assertTrue(self.example("CN-TSF", flow.replace(">20<", "><"))["errors"])

    def test_operation_mix_does_not_imply_maturity(self):
        body = ("<h1>公开市场业务交易公告</h1><p>2026年9月28日以固定利率开展了100亿元7天期逆回购操作。</p>"
                + table([["期限","操作利率","投标量","中标量"],["7天","1.40%","100亿元","100亿元"]]) +
                "<p>同时开展了300亿元隔夜逆回购和开展了500亿元14天期逆回购。</p>")
        date = "2026-09-28"
        deals = self.example("CN-OMOIN", body, date)["sources"][0]["operations"]
        self.assertEqual([d["value"] for d in deals], ["100","300","500"])
        self.assertTrue(self.example("CN-OMOOUT", body, date)["needs_web_check"])
        self.assertEqual(self.example("CN-REPO7", body, date)["sources"][0]["observation"]["value"], "1.40")
        self.assertTrue(self.example("CN-ON", body, date)["errors"])
        self.assertTrue(self.example("CN-OMOIN", body.replace("7天期", "买断式"), date)["errors"])
        paired = ("<h1>公开市场业务交易公告</h1>"
                  "<p>2026年9月28日中国人民银行开展了100亿元7天期逆回购和300亿元14天期逆回购操作。</p>")
        pair = self.example("CN-OMOIN", paired, date)["sources"][0]["operations"]
        self.assertEqual([v["value"] for v in pair], ["100", "300"])
        for ambiguous in (paired + "<p>2026年9月27日开展了600亿元7天期逆回购操作。</p>",
                          paired.replace("14天期","")):
            result = self.example("CN-OMOIN", ambiguous, date)
            self.assertTrue(result["needs_web_check"])
            self.assertNotIn("operations",result["sources"][0])
            self.assertTrue(result["sources"][0]["evidence"])

    def test_forecast_evidence_kept_separate(self):
        release = datetime.fromisoformat("2026-12-15T10:00:00+08:00")
        body = ('<meta name="PubDate" content="2026-12-11 17:30"><h1>第一财经调查</h1>'
                '<p>13位经济学家，调查截止时间：2026-12-11 12:00</p>'
                '<p>11月社会消费品零售总额同比增速预测均值为1.0%。</p>')
        ok = self.example("CN-RETAIL", body, released=release)
        self.assertEqual(ok["survey_status"], "candidate")
        partial = self.example("CN-RETAIL", body.replace("13位", ""), released=release)
        self.assertEqual(partial["survey_status"], "candidate")
        self.assertEqual(partial["sources"][0]["survey_grade"], "B")
        for bad in (body.replace("11 17:30", "15 10:00"),
                    body.replace("12:00", "19:00"),
                    body.replace("11月", "10月"), body.replace("同比", "环比")):
            self.assertEqual(self.example("CN-RETAIL", bad, released=release)["survey_status"], "暂缺")
        english = ('<meta property="article:published_time" content="2026-12-01T08:00:00Z">'
                   '<p>Reuters poll closed 2026-11-30T10:00:00Z. 15 economists polled.</p>'
                   '<p>November exports in USD were expected to grow 7.5% year-on-year in the median forecast.</p>')
        res = self.example("CN-EXPORT", english, released=release, url="https://www.reuters.com/article")
        self.assertEqual(res["survey_status"], "candidate")

    def test_all_seven_polls_and_their_own_cutoffs(self):
        sentences = {"CN-GDP": "2026年三季度实际GDP同比预测中位数为4.1%",
                     "CN-PMI": "2026年11月官方制造业PMI预测中位数为50.1",
                     "CN-CPI": "11月CPI同比预测中位数为1.2%",
                     "CN-PPI": "11月PPI同比预测中位数为2.2%",
                     "CN-IP": "11月规模以上工业增加值同比预测中位数为4.5%",
                     "CN-RETAIL": "11月社零同比预测中位数为2.1%",
                     "CN-EXPORT": "11月以美元计价的出口同比预测中位数为4.1%"}
        time = datetime.fromisoformat
        for metric, sentence in sentences.items():
            period = "2026Q3" if metric == "CN-GDP" else "2026-11"
            day = {"CN-GDP": "2026-10-15", "CN-PMI": "2026-11-29"}.get(metric, "2026-12-08")
            lines = [f"调查截止时间：{day} 09:00，样本为19名经济学家。",sentence]
            posted = time(day+"T10:00:00+08:00")
            check = cn.survey(lines, metric, period, posted, time(day+"T11:00:00+08:00"))
            self.assertFalse(check["missing"], (metric, check))
            self.assertTrue(cn.survey(lines, metric, period, posted, posted)["missing"])
            self.assertTrue(cn.survey(lines, metric, period, None, posted)["missing"])

    def test_no_total_trade_or_single_february_forecast(self):
        posted = datetime.fromisoformat("2026-03-10T08:00:00+08:00")
        released = datetime.fromisoformat("2026-03-16T10:00:00+08:00")
        for metric, tag in [("CN-IP","工业增加值"), ("CN-RETAIL","社零")]:
            for month in ("1—2月", "1至2月", "2月"):
                text = f"{month}{tag}同比增速预测均值为5.5%"
                found = cn.survey([text], metric, "2026-02", posted, released)["candidates"]
                self.assertEqual(bool(found), month != "2月")
        for tag in ("进出口", "进口", "进、出口"):
            text = f"11月美元计价{tag}同比增长预测中位数为4.8%"
            self.assertFalse(cn.survey([text], "CN-EXPORT", "2026-11", posted, released)["candidates"])

    def test_pmi_table_title_and_january_february(self):
        body = "<h2>表1 中国制造业PMI及构成指数（经季节调整）</h2>" + table([
            ["", "PMI", ""], ["生产","新订单"], ["2025年11月","40","41","42"],
            ["2026年11月","50","51","52"]])
        self.assertEqual(self.example("CN-ORDERS", body)["sources"][0]["observation"]["value"], "52")
        pmi = self.example("CN-PMI",body)["sources"][0]["observation"]
        self.assertEqual((pmi["unit"],pmi["original_unit"],pmi["value"]), ("点","%","50"))
        self.assertTrue(self.example("CN-NONMFG", body)["errors"])
        early = "<title>2026年1—2月</title>" + table([
            ["指标","2月","1—2月"], ["绝对量","同比增长（%）"]*2,
            ["规模以上工业增加值","…","…","…","6.3"]])
        src = self.example("CN-IP", early, "2026-02")["sources"][0]
        self.assertEqual((src["window"],src["observation"]["value"]), ("jan-feb","6.3"))

    def test_monthly_loan_originals_precede_cumulative_components(self):
        article = ("<title>2026年11月金融统计数据报告</title>"
                   "<p>前十一个月人民币贷款增加3万亿元。分部门看，住户贷款增加150亿元，其中，中长期贷款增加90亿元。</p>"
                   "<p>11月份人民币贷款增加150亿元，同比少增30亿元。分部门看，住户贷款增加10亿元，其中，"
                   "中长期贷款减少2亿元；企（事）业单位贷款增加130亿元，其中，中长期贷款增加105亿元。</p>")
        for metric, value in (("CN-LOANS", "150"), ("CN-HH", "-2"), ("CN-CORP", "105")):
            data = self.example(metric, article, url="https://www.ndrc.gov.cn/finance/2026.html")["sources"][0]
            self.assertEqual(data["source"], "secondary")
            self.assertEqual(data["observation"]["value"], value)
            if metric == "CN-CORP":
                self.assertEqual(data["observation"]["sector"], "enterprise-institution")
            for invalid in ("1—11月", "10月份", "11月份对实体经济发放的"):
                res = self.example(metric, article.replace("11月份", invalid))
                self.assertNotIn("observation", res["sources"][0])

    def test_monthly_treasury_cannot_be_replaced_by_an_issue_or_ytd(self):
        article = ("<title>2026年11月份金融市场运行情况</title>"
                   "<p>11月份，债券市场共发行各类债券300亿元。国债发行125.1亿元，地方政府债券发行60亿元。</p>")
        res = self.example("CN-TREASURY", article)
        self.assertEqual(res["sources"][0]["observation"]["value"], "125.1")
        for invalid in ("1—11月", "10月"):
            res = self.example("CN-TREASURY", article.replace("<p>11月份", "<p>"+invalid))
            self.assertTrue(res["needs_web_check"])
        issue = "<p>2026年11月20日发行国债，实际发行金额32亿元。</p>"
        res = self.example("CN-TREASURY", issue, url="https://zwgls.mof.gov.cn/ywgg/202611/issue.htm")
        self.assertEqual(res["sources"][0]["issue_amount"]["value"], "32")
        self.assertNotIn("observation", res["sources"][0])

    def test_government_sources_and_period_guard(self):
        fx = "<p>截至2026年11月末，我国外汇储备规模为33000亿美元，较10月末下降120亿美元。</p>"
        self.assertEqual(self.example("CN-FXRES",fx)["sources"][0]["observation"]["value"], "33000")
        fiscal = "<h1>2026年1-11月财政收支</h1><p>1-11月，全国一般公共预算收入300亿元，同比增长3%。</p>"
        revenue = self.example("CN-REVENUE", fiscal)["sources"][0]["observation"]
        self.assertEqual(revenue,dict(value="300", unit="亿元", basis="年初至今累计"))
        investment = ("<h1>2026年1—11月份全国固定资产投资基本情况</h1><p>基础设施投资同比下降3.5%。</p>"
                      "<p>基础设施投资包括电力、热力、燃气及水行业。</p>")
        self.assertTrue(self.example("CN-INFRAEX", investment)["errors"])
        self.assertEqual(self.example("CN-INFRA",investment)["sources"][0]["observation"]["value"], "-3.5")
        for negative in ("不包括", "不包含", "不含", "未包括"):
            bad = investment.replace("包括",negative)
            self.assertTrue(self.example("CN-INFRA",bad)["errors"])
        target = "<h1>2026年国务院政府工作报告</h1><p>今年发展主要预期目标是：经济增长4.1%—5%，全年。</p>"
        self.assertEqual(self.example("CN-TARGET",target,"2026")["sources"][0]["target_text"], "4.1%—5%")
        wrong = "<title>2026年10月金融统计数据报告</title><p>2026年11月，(M2)余额200万亿元，同比增长7%。</p>"
        self.assertTrue(self.example("CN-M2",wrong)["errors"])

    def test_lpr_month_uses_the_rate_announcement_day_only(self):
        body = ("<h1>2026年11月20日全国银行间同业拆借中心受权公布贷款市场报价利率（LPR）公告</h1>"
                "<p>中国人民银行授权全国银行间同业拆借中心公布，2026年11月20日贷款市场报价利率（LPR）为："
                "1年期LPR为3.10%，5年期以上LPR为3.60%。</p>")
        for key, value in [("CN-LPR1", "3.10"), ("CN-LPR5", "3.60")]:
            result = self.example(key, body)
            self.assertFalse(result["needs_web_check"], result["errors"])
            self.assertEqual(result["sources"][0]["observation"]["value"], value)
            self.assertTrue(self.example(key, body, "2026-01")["needs_web_check"])
            for bad in [body.replace("11月", "10月", 1), body.replace("20日", "31日"),
                        body + body.replace("3.10", "2.80").replace("3.60", "2.90")]:
                self.assertTrue(self.example(key, bad)["needs_web_check"])
        # Publication day alone is still insufficient for monthly macro releases.
        self.assertTrue(self.example("CN-M2", "<p>2026年11月20日(M2)余额2万亿元,同比增长5%。</p>")["errors"])

    def test_youth_age_group_scope_month_and_series_start(self):
        release = ("<title>2023年国民经济回升向好</title><p>12月份，全国城镇调查失业率为5.1%。"
                   "不包含在校生的16—24岁、25—29岁、30—59岁劳动力调查失业率分别为14.3%、6.1%、3.9%。</p>")
        self.assertEqual(self.example("CN-YOUTH", release, "2023-12")["sources"][0]["observation"]["value"], "14.3")
        rows = [["指标", "2026年11月", "2026年10月"], ["全国城镇不包含在校生的16—24岁劳动力失业率(%)", "15.4", "15.7"]]
        self.assertEqual(self.example("CN-YOUTH", table(rows))["sources"][0]["observation"]["value"], "15.4")
        for bad in [release.replace("不包含在校生的", ""), release.replace("16—24岁", "25—29岁"),
                    release.replace("12月份", "11月份")]:
            self.assertTrue(self.example("CN-YOUTH", bad, "2023-12")["needs_web_check"])
        early = self.example("CN-YOUTH", release.replace("12月份", "7月份"), "2023-07")
        self.assertTrue(early["needs_web_check"])
        self.assertIn("在校生", early["fallback"])

    def test_youth_national_month_does_not_carry_to_other_periods_or_places(self):
        scope = "2026年11月全国城镇调查失业率为5%。"
        rate = "不包含在校生的16—24岁劳动力失业率为13.3%。"
        breakdown = ("本地户籍劳动力调查失业率为5.2%；外来户籍劳动力调查失业率为4.7%，"
                     "其中外来农业户籍劳动力调查失业率为4.3%。")
        good = self.example("CN-YOUTH", f"<p>{scope}{breakdown}{rate}</p>")
        self.assertEqual(good["sources"][0]["observation"]["value"], "13.3")
        for changed in ("上月", "去年同期", "北京", "其中，北京", "上月。", "北京。", "2026年10月全国城镇"):
            result = self.example("CN-YOUTH", f"<p>{scope}{changed}{rate}</p>")
            self.assertTrue(result["needs_web_check"], changed)
            self.assertNotIn("observation", result["sources"][0])

    def test_rrr_effective_date_scope_and_change_not_interest_rate(self):
        body = ("<p>2026年11月1日，中国人民银行决定，自2026年11月15日起，"
                "下调金融机构存款准备金率0.5个百分点（不含已执行5%存款准备金率的金融机构）。</p>")
        item = self.example("CN-RRR", body, "2026-11-15")["sources"][0]["observation"]
        self.assertEqual((item["value"], item["unit"], item["effective"]), ("-0.5", "个百分点", "2026-11-15"))
        self.assertIn("不含", item["institutions"])
        self.assertTrue(self.example("CN-RRR", body, "2026-11-01")["needs_web_check"])
        for bad in [body.replace("存款准备金率", "超额存款准备金利率"), body.replace("下调", "下调外汇"),
                    body.replace("0.5个百分点", "至0.5%"), body + body.replace("0.5个百分点", "0.25个百分点")]:
            self.assertTrue(self.example("CN-RRR", bad, "2026-11-15")["needs_web_check"])

    def test_deficit_separates_fiscal_year_stage_ratio_and_sector(self):
        body = ("<h1>关于2025年预算执行情况与2026年预算草案的报告</h1>"
                "<h2>一、2025年中央和地方预算执行情况</h2>"
                "<p>全国一般公共预算收入8亿元。全国一般公共预算支出10亿元。收支总量相抵，赤字2亿元。</p>"
                "<h2>二、2026年中央和地方预算草案</h2>"
                "<p>2026年继续实施积极的财政政策。赤字率按照4%左右安排，全国财政赤字规模3亿元，其中中央财政赤字2亿元。</p>")
        for year, stage, value in [("2025", "预算执行", "2"), ("2026", "预算草案", "3")]:
            item = self.example("CN-DEFICIT", body, year)["sources"][0]["observation"]
            self.assertEqual((item["value"], item["unit"]), (value, "亿元"))
            self.assertIn(stage, item["basis"])
        for bad in [body.replace("全国财政赤字", "中央财政赤字"), body.replace("全国财政赤字规模3亿元", "全国财政赤字率3%")]:
            self.assertTrue(self.example("CN-DEFICIT", bad, "2026")["needs_web_check"])

    def test_trade_repost_requires_named_source_month_currency_and_direction(self):
        url = "https://www.news.cn/finance/20261208/article.htm"
        body = "<p>据海关总署数据，按美元计价，2026年11月，我国出口10亿美元，同比增长2.0%，进口9亿美元，同比下降1.1%。</p>"
        for metric, value in [("CN-IMPORT", "-1.1"), ("CN-EXPORT", "2.0")]:
            src = self.example(metric, body, url=url)["sources"][0]
            self.assertEqual(src["source"], "secondary")
            self.assertEqual(src["observation"]["value"], value)
            for bad in [body.replace("海关总署", "机构"), body.replace("美元", "人民币"),
                        body.replace("11月", "1—11月"), body.replace("同比", "环比"), body.replace("我国", "我国对美国")]:
                self.assertTrue(self.example(metric, bad, url=url)["needs_web_check"])
        self.assertTrue(self.example("CN-EXPORT", body, url="https://www.news.cn.example.com/x")["errors"])
        self.assertTrue(self.example("CN-CPI", body, url=url)["errors"])
        for key, region in [("CN-US", "美国"), ("CN-EU", "欧盟"), ("CN-ASEAN", "东盟")]:
            text = f"<p>海关总署公布，2026年11月，我国对{region}出口100亿美元，同比增长3.2%。</p>"
            result = self.example(key, text, url=url)
            self.assertEqual(result["needs_web_check"], key != "CN-US")
            src = result["sources"][0]
            self.assertEqual(src["component"]["value"], "100")
            self.assertNotIn("observation", src)
            self.assertTrue(self.example(key, text.replace("100亿美元", ""), url=url)["needs_web_check"])

    def test_national_trade_does_not_use_regional_subtotals(self):
        url = "https://www.news.cn/finance/20261208/article.htm"
        for metric, label in [("CN-EXPORT", "出口"), ("CN-IMPORT", "进口")]:
            for subtotal in ("对美国进出口", "欧盟进出口", "对东盟贸易总值"):
                mixed = (f"<p>据海关总署，2026年11月我国进出口总值200亿美元，其中{subtotal}10亿美元，"
                         f"{label}7亿美元，同比下降50%。</p>")
                result = self.example(metric, mixed, url=url)
                self.assertTrue(result["needs_web_check"])
                self.assertNotIn("observation", result["sources"][0])

    def test_trade_amount_not_cumulative_growth(self):
        rows = [["2026年11月进出口商品国别（地区）总值表（美元值）"],["单位：千美元"],
                ["国别","进出口","出口","进口","累计比去年同期±％"],
                ["","11月","1至11月","11月","1至11月","11月","1至11月"],
                ["美国","400","900","300","700","100","200","2.0","3.1","4.5"]]
        src = self.example("CN-US", table(rows))["sources"][0]
        self.assertEqual(src["component"]["value"], "300")
        self.assertNotIn("observation", src)
        self.assertTrue(self.example("CN-US", table(rows).replace("千美元", "亿元"))["errors"])
        swapped = rows[:2]+[["国别","进出口","进口","出口","累计比去年同期±％"], rows[3],
                            ["美国","400","900","100","200","300","700","2.0","4.5","3.1"]]
        reversed_month = rows[:3]+[["","11月","1至11月","1至11月","11月","11月","1至11月"],rows[4]]
        for misplaced in (swapped, reversed_month):
            self.assertTrue(self.example("CN-US", table(misplaced))["errors"])
        member_rows = rows[:-1]+[["东南亚国家联盟"]+rows[-1][1:]]
        self.assertTrue(self.example("CN-ASEAN",table(member_rows))["needs_web_check"])
        def member_result(note):
            return self.example("CN-ASEAN",table(member_rows+[[note]]))["sources"][0]["component"]
        old = member_result("东南亚国家联盟包括：泰国、越南。")
        new = member_result("东南亚国家联盟包括：泰国、越南、东帝汶。")
        self.assertNotEqual(old["basis"], new["basis"])
        self.assertIn("东帝汶",new["basis"])

    def test_trade_repost_month_without_year_needs_next_month_publication(self):
        url = "https://www.yicai.com/news/1.html"
        lines = ("<p>海关总署 2026-12-07 11:09:05</p>"
                 "<p>按美元计价，前11个月我国进出口总值123亿美元。其中，出口90亿美元，同比增长15%。</p>"
                 "<p>按美元计价，11月份我国进出口总值12亿美元，同比增长9%，环比增长8%。"
                 "其中，出口7亿美元，同比增长8%，环比增长4%；进口5亿美元，同比下降7%，环比增长4%。</p>")
        for m, expected in [("CN-IMPORT", "-7"), ("CN-EXPORT", "8")]:
            good = self.example(m, lines, url=url)["sources"][0]
            self.assertEqual(good["observation"]["value"], expected)
            self.assertEqual(good["published"], "2026-12-07T11:09:05+08:00")
            for bad in [lines.replace("2026-12", "2025-12"), lines.replace("11月份", "1—11月份"),
                        lines.replace("2026-12-07 11:09:05", ""), lines.replace("同比", "环比")]:
                self.assertTrue(self.example(m, bad, url=url)["needs_web_check"])

    def test_local_regional_export_pair_keeps_official_urls_and_times(self):
        with TemporaryDirectory() as tmp, patch.object(cn, "fetch") as fetch:
            path = Path(tmp)/"downloaded.xls"
            path.write_bytes(b"mock attachment")
            reports = []
            for year, amount in [(2025, "110"), (2024, "100")]:
                rows = [f"{year}年11月进出口商品国别（地区）总值表（美元值）", "单位：千美元",
                        "国别\t进出口\t出口\t进口\t累计比去年同期±％",
                        "\t11月\t1至11月\t11月\t1至11月\t11月\t1至11月",
                        f"美国\t400\t900\t{amount}\t700\t100\t200\t2.0\t3.1\t4.5"]
                url = f"https://www.customs.gov.cn/customs/{year}/report.xls"
                stamp = datetime.fromisoformat(f"{year}-12-15T12:00:00+08:00")
                with patch.object(cn, "trade_sheet", return_value=rows):
                    reports.append(cn.collect("CN-US", f"{year}-11", [url], tmp, xls_file=path, retrieved=stamp))
            pair = calc.pair(*reports, "reviewed")
            self.assertEqual(str(calc.calculate(pair)["value"]), "10.00")
            self.assertEqual(pair["inputs"][1]["retrieved"], stamp.isoformat())
            self.assertEqual(pair["inputs"][1]["url"], url)
            fetch.assert_not_called()

    def test_local_customs_data_is_not_a_download(self):
        rows = ["进出口商品总值表（美元值）","年月\t进出口\t出口\t进口\t贸易差额\t1至当月累计",
                "2024.02\t10\t6\t4\t2","2024.03\t15\t8\t7\t1",
                "2025.02\t20\t11\t9\t2","\t100.0\t83.3\t125.0","第二行数字为与去年同期比"]
        url = "https://www.customs.gov.cn/customs/attachDir/2025/03/report.xls"
        time = datetime.fromisoformat("2025-03-15T12:00:00+08:00")
        with TemporaryDirectory() as tmp, patch.object(cn,"fetch") as fetch:
            path = Path(tmp)/"sample.xls"
            path.write_bytes(b"<script>fake</script>")
            self.assertTrue(cn.collect("CN-IMPORT","2025-02",[url],tmp,xls_file=path,retrieved=time)["errors"])
            with patch.object(cn,"trade_sheet",return_value=rows):
                def run(metric="CN-IMPORT", period="2025-02", stamp=time, links=(url,)):
                    return cn.collect(metric,period,links,tmp,xls_file=path,retrieved=stamp)
                report = run()
                self.assertFalse(report["needs_web_check"], report["errors"])
                source = report["sources"][0]
                self.assertEqual(source["observation"]["value"], "125.0")
                self.assertTrue(source["local_import"])
                self.assertEqual(source["retrieved"], time.isoformat())
                self.assertIsNone(source["published"])
                self.assertTrue(run(period="2024-02")["errors"])  # next month isn't YoY
                self.assertTrue(run(metric="CN-IP")["errors"])
                self.assertTrue(run(links=[url,url])["errors"])
                self.assertTrue(run(links=["https://www.mofcom.gov.cn/customs/1.xls"])["errors"])
                self.assertTrue(run(stamp=None)["errors"])
                self.assertTrue(run(stamp=time.replace(tzinfo=None))["errors"])
                self.assertTrue(run(stamp=time.replace(year=2099))["errors"])
                with path.open("wb") as stream:
                    stream.truncate(cn.XLS_LIMIT+1)
                self.assertTrue(run(metric="CN-EXPORT")["errors"])
            fetch.assert_not_called()
