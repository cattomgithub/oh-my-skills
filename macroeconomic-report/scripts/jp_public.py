"""Anonymous Japanese supplemental workbooks and dated release directories.

The statistics portal's published files are independent of its registered API.
Keep each workbook and the entry that identifies its edition together.
"""
from __future__ import annotations

import re
from datetime import date, datetime, time
from decimal import Decimal
from http.client import HTTPException
from urllib.parse import quote

if __package__:
    from . import jp_tables as t, jp_calculate as calc
else:
    import jp_tables as t
    import jp_calculate as calc


CAO = "https://www.esri.cao.go.jp/jp/stat/"
MACH = CAO + "juchu/juchu.html"
CI = CAO + "di/di.html"
WATCH = "https://www5.cao.go.jp/keizai3/watcher.html"
WATCH_LIST = "https://www5.cao.go.jp/keizai3/watcher_index.html"
WATCH_FILE = "https://www5.cao.go.jp/keizai3/watcher/watcher5.xlsx"
MACHINE = re.compile(re.escape(CAO) + r"juchu/(20\d\d)/(\d\d)(0[1-9]|1[0-2])chouki-1\.xlsx")
INDEX = re.compile(re.escape(CAO) + r"di/(\d{4})ci\.xlsx")
WATCH_MONTH = re.compile(r"https://www5\.cao\.go\.jp/keizai3/(20\d\d)/(\d{4})watcher/menu\.html")
PORTAL = "https://www.e-stat.go.jp/stat-search/"
DOWNLOAD = PORTAL + "file-download?statInfId="
FILE = re.compile(re.escape(DOWNLOAD) + r"(\d{12})&fileKind=0")
NATIONAL = PORTAL + "files?page=1&layout=dataset&toukei=00200573&cycle=1"
DETAIL = PORTAL + "files?page=1&layout=dataset&cycle=1&toukei=00200573&stat_infid="
CORP = PORTAL + "files?page=1&layout=dataset&toukei=00350600&cycle=2&query="
TABLES = {
    "JP-PROFIT": ("2", "全産業、規模別資産・負債・純資産及び損益"),
    "JP-ACTCAPEX": ("8", "全産業、規模別固定資産増減"),
}
DIRECTORIES = {
    "JP-MACH": MACH, "JP-LEAD": CI, "JP-COINC": CI, "JP-WATCH": WATCH,
    "JP-SERVICECPI": PORTAL + "files?page=1&layout=dataset&toukei=00200573&cycle=1&query="
                     + quote("財・サービス分類指数 全国 月次"),
    **{m: CORP + quote(title) for m, (_, title) in TABLES.items()},
}


def evidence(metric, urls):
    """An opaque file ID alone cannot identify a statistic."""
    if metric not in DIRECTORIES or len(urls) != 2:
        return False
    file, directory = urls
    if metric == "JP-MACH":
        m = MACHINE.fullmatch(file)
        return bool(m and m[1][2:] == m[2] and directory == file.replace("chouki-1.xlsx", "juchu.html"))
    if metric == "JP-WATCH":
        return file == WATCH_FILE and bool(WATCH_MONTH.fullmatch(directory))
    if directory != DIRECTORIES[metric]:
        return False
    return bool((INDEX if directory == CI else FILE).fullmatch(file))


def _compact(text):
    return "".join(text.split())


def national_time(reader, period, day):
    """Confirm the actual public file time, never infer it from the monthly schedule."""
    year, month = map(int, period.split("-"))
    stamp = f"調査年月{year}年{month}月"
    listing = t.decode(reader.get(NATIONAL))
    ids = []
    for block in re.findall(r'<article class="stat-resource_list-item[^>]*>(.*?)</article>', listing, re.S):
        text = _compact(t.clean(block)).split("ファイル:")[0]
        if (stamp+f"公開(更新)日{day}" in text and "統計表1-1中分類指数(全国)月次" in text):
            ids.append(t.match(r"statInfId=(\d{12})&(?:amp;)?fileKind=0\b", block)[1])
    fid, = ids
    url = DETAIL+fid
    page = _compact(t.page(reader.get(url)))
    if ("政府統計コード00200573" not in page or "表番号1-1表分類統計表統計表名中分類指数(全国)" not in page
            or "表名区分1月次" not in page):
        raise ValueError("wrong CPI publication file")
    clock = t.match(stamp+rf"公開年月日時分{day}(\d\d:\d\d)提供周期月次", page)[1]
    return datetime.fromisoformat(f"{day}T{clock}").replace(tzinfo=reader.end_zone), url


def _months(rows, edition, periods, start, *, watcher=False):
    year, values = None, {}
    for i, r in rows.items():
        if i < start or not r.get("C", "").isdigit():
            continue
        if r.get("B"):
            # Excel shared strings may include the Japanese phonetic guide.
            year = int(t.match(r"^(\d{4})(?:年(?:ネン)?)?$", r["B"])[1])
        elif not watcher:
            raise ValueError("year missing in monthly table")
        p = date(year, int(r["C"]), 1).isoformat()[:7]
        if p in values:
            raise ValueError("duplicate month in Japanese workbook")
        values[p] = r
    if not values or max(values) != edition:
        raise ValueError("workbook month differs from release directory")
    return [(p, values[p]) for p in sorted(values)[-periods:]]


def machinery(raw, edition, periods):
    rows = t.sheet(raw, "季調・月次")
    if (rows[2]["D"] != "主要需要者別受注額(季調系列・月次)" or rows[2]["P"] != "(単位:100万円)"
            or _compact(rows[4]["H"]) != "民需" or rows[5]["J"] + rows[6]["J"] != "(船舶・電力を除く)"):
        raise ValueError("check seasonal private machinery orders, exclusions and scale")
    for p, r in _months(rows, edition, periods, 10):
        value = t.numeric(r["J"])
        # Remove binary Excel noise only at the published five-decimal precision.
        rounded = value.quantize(Decimal("0.00001"))
        if value < 0 or abs(value-rounded) > Decimal("1E-8"):
            raise ValueError("check machinery order precision")
        yield t.obs("JP-MACH", p, rounded, "MACH", "百万日元", role="history",
                    basis="季调民间机械订单，剔除船舶和电力", release_period=edition)


def indexes(raw, edition, periods, metrics):
    rows = t.sheet(raw, "指数 Indexes")
    for m, col, title in (("JP-LEAD", "D", "先行指数"), ("JP-COINC", "E", "一致指数")):
        if m not in metrics:
            continue
        if (rows[1][col], rows[3][col], rows[6][col]) != ("CI指数", title, "2020=100"):
            raise ValueError("check CI column and base year")
        for p, r in _months(rows, edition, periods, 7):
            value = t.one_decimal(r[col])
            if r["A"] != p[:4]+"00"+p[5:]*2 or value < 0:
                raise ValueError("invalid CI month or index")
            yield t.obs(m, p, value, m[3:], "点", role="history", base_year=2020,
                        basis=title+" CI，2020 年为 100", release_period=edition)


def watchers(raw, edition, periods):
    for name, title, series in (("分野別（現状）", "現状", "WATCH"), ("分野別（先行き)", "先行き", "WATCH-OUTLOOK")):
        rows = t.sheet(raw, name)
        if ((series == "WATCH" or 1 in rows) and "全国の分野別DIの推移(季節調整値)" not in rows[1]["B"]
                or f"景気の{title}判断(方向性)DI" not in rows[2]["B"] or rows[4]["D"] != "合計"):
            raise ValueError("check national seasonally adjusted directional DI")
        for p, r in _months(rows, edition, periods, 7, watcher=True):
            v = t.one_decimal(r["D"])
            if not 0 <= v <= 100:
                raise ValueError("DI out of range")
            yield t.obs("JP-WATCH", p, v, series, "点", role="history", release_period=edition,
                        basis="景气观察全国季调" + ("现状" if series == "WATCH" else "前景") + "方向 DI")


def service(raw, edition, periods, base):
    if __package__:
        from .jp_estat import cpi_basis
    else:
        from jp_estat import cpi_basis
    rows = t.sheet(raw, "bm02-1 (3)")
    col, = [k for k, v in rows[9].items() if v == "0220"]
    if (not rows[4]["I"].startswith(f"{base}年基準消費者物価指数")
            or rows[6]["I"] != "財・サービス分類指数(全国)" or rows[7]["H"] != "月次,前年同月比(%)"
            or (rows[10][col], rows[13][col], rows[14][col]) != ("サービス", "前年同月比", "%")):
        raise ValueError("check nationwide service CPI code, geography, change and base")
    values = {}
    for r in rows.values():
        stamp = re.fullmatch(r"((?:19|20)\d\d)00(0[1-9]|1[012])\2", r.get("H", ""))
        if not stamp:
            continue
        p = f"{stamp[1]}-{stamp[2]}"
        if p in values or r["J"] != "00000" or not r["K"].startswith("全国") or r["C"] != "03":
            raise ValueError("ambiguous service CPI observation")
        values[p] = r
    if max(values) != edition:
        raise ValueError("wrong edition for national service CPI")
    for p in sorted(values)[-periods:]:
        yield t.obs("JP-SERVICECPI", p, t.one_decimal(values[p][col]), "SERVICECPI",
                    role="history", basis="全国服务 CPI 同比", release_period=edition, **cpi_basis(p, base))


def corporate(raw, edition, metric, file_id):
    num, title = TABLES[metric]
    rows = t.sheet(raw, num+"．"+title.replace("、", "，"))
    if rows[1]["A"] != num+"."+title or _compact(rows[2]["I"]) != "(単位百万円)":
        raise ValueError("wrong corporate coverage or amount unit")
    if metric == "JP-PROFIT":
        if _compact(rows[3]["D"]) != "合計":
            raise ValueError("check all company sizes")
        value, = [r["D"] for r in rows.values() if _compact(r.get("A", "")) == "経常利益"]
        if t.numeric(value) != t.numeric(value).to_integral_value():
            raise ValueError("check ordinary profit precision")
        yield t.obs(metric, edition, value, "PROFIT", "百万日元", role="history", vintage=file_id,
                    basis="非金融保险业全规模法人经常利润，季度原值")
        return
    # Table 8, first size group only. The footnote identifies new intangibles as software.
    year, end = int(edition[:4]), int(edition[-1])*3
    if ([_compact(rows[3][c]) for c in "DEFGI"] != ["土地", "その他の有形固定資産", "建設仮勘定", "無形固定資産", "計"]
            or _compact(rows[4]["A"]) != "合計" or rows[6]["C"] != "新設額"
            or rows[11]["B"] != f"{year-2018}年{end}月末残高"
            or not any("無形固定資産欄の新設額は、ソフトウェア" in r.get("A", "") for r in rows.values())):
        raise ValueError("check corporate quarter, size, software and new investment")
    total, software = (t.numeric(rows[6][k]) for k in "IG")
    if (not 0 <= software <= total or any(v != v.to_integral_value() for v in (total, software))
            or abs(sum(t.numeric(rows[6][k]) for k in "DEFG")-total) > 2):
        raise ValueError("unreconciled investment components")
    for s, v in zip(calc.FORMULAS[metric], (total, software)):
        yield t.obs(metric, edition, v, s, "百万日元", role="input", vintage=file_id,
                    basis="全规模法人新设固定资产" + ("合计" if s == "CAPEX-TOTAL" else "中的软件"))


def _cabinet(reader, url, metrics):
    if url == MACH:
        for file, title, _ in reader.links(MACH):
            m = MACHINE.fullmatch(file)
            if m and "主要需要者別機械受注額" in title and m[1][2:] == m[2]:
                edition = m[1] + "-" + m[3]
                directory = file.replace("chouki-1.xlsx", "juchu.html")
                page = t.page(reader.get(directory))
                if f"令和{int(m[1])-2018}年{int(m[3])}月実績" not in page:
                    raise ValueError("wrong machinery release month")
                day = t.jpdate(page)
                return reader.read(file, lambda b: machinery(b, edition, reader.n), day, directory=directory)
    elif url == CI:
        for file, title, context in reader.links(CI):
            m = INDEX.fullmatch(file)
            if not m or not title.startswith("長期系列(CI指数"):
                continue
            dates = re.findall(r"令和\d+\((20\d\d)\)年(\d+)月(\d+)日", context)
            day = date(*map(int, dates[-1]))
            months = re.findall(r"令和\d+\((20\d\d)\)年(\d+)月分", context)
            year, month = months[-1]
            edition = date(int(year), int(month), 1).isoformat()[:7]
            if day.strftime("%m%d") != m[1] or day.isoformat()[:7] <= edition:
                raise ValueError("CI release date and directory disagree")
            return reader.read(file, lambda b: indexes(b, edition, reader.n, metrics), day, directory=url)
    else:
        if not any(link == WATCH_FILE and "全国の分野・業種別" in label and ctx.endswith("季節調整値")
                   for link, label, ctx in reader.links(WATCH)):
            return []
        # The rolling workbook must match the dated release, including in January.
        directory = max(link for link, _, _ in reader.links(WATCH_LIST) if WATCH_MONTH.fullmatch(link))
        stamp = WATCH_MONTH.fullmatch(directory)
        day = datetime.strptime(stamp[1]+stamp[2], "%Y%m%d").date()
        page = t.page(reader.get(directory))
        m = t.match(r"令和(\d+)年(\d+)月調査\((令和\d+年\d+月\d+日)公表\)", page)
        edition = date(int(m[1])+2018, int(m[2]), 1).isoformat()[:7]
        if t.jpdate(m[3]) != day:
            raise ValueError("watcher release and directory disagree")
        return reader.read(WATCH_FILE, lambda b: watchers(b, edition, reader.n), day, directory=directory)
    return []


def _listings(raw, metric):
    """Use the survey period in the file directory, not a query or download date."""
    for block in re.findall(r'<article class="stat-resource_list-item[^>]*>(.*?)</article>', t.decode(raw), re.S):
        text = _compact(t.clean(block)).split("ファイル:")[0]
        file = re.search(r'/stat-search/file-download\?statInfId=(\d{12})&(?:amp;)?fileKind=0\b', block)
        if not file:
            continue
        if metric in TABLES:
            num, title = TABLES[metric]
            m = re.search(r"法人企業統計調査/四半期別調査調査年月(20\d\d)年度(\d+)~(\d+)月期"
                          r"公開\(更新\)日(\d{4}-\d\d-\d\d)EXCEL統計表" + num + re.escape(title), text)
            if not m or int(m[3]) not in (3, 6, 9, 12) or int(m[2])+2 != int(m[3]):
                continue
            # The January–March release belongs to the previous Japanese fiscal year.
            period = f"{int(m[1]) + (int(m[3]) == 3)}Q{int(m[3])//3}"
            day = date.fromisoformat(m[4])
            base = None
        else:
            m = re.search(r"(20\d\d)年基準消費者物価指数/月報調査年月(20\d\d)年(\d+)月"
                          r"公開\(更新\)日(\d{4}-\d\d-\d\d)EXCEL.*?統計表2-1財・サービス分類指数\(全国\)月次", text)
            if not m:
                continue
            period = date(int(m[2]), int(m[3]), 1).isoformat()[:7]
            day, base = date.fromisoformat(m[4]), int(m[1])
        yield period, day, file[1], base


def _portal(reader, metric):
    directory = DIRECTORIES[metric]
    entries = sorted(set(_listings(reader.get(directory), metric)), reverse=True)
    rows, seen = [], set()
    for p, day, fid, base in entries:
        if p in seen or day > reader.end:
            continue
        if day == reader.end and datetime.combine(day, time(23, 59, 59), reader.end_zone) > reader.args.as_of:
            reader.issues[metric+"/"+p] = "当日版本需确认公开时刻，较早版仅作历史"
            continue
        if p >= (f"{day.year}Q{(day.month+2)//3}" if "Q" in p else day.isoformat()[:7]):
            raise ValueError("supplement published before reference period ended")
        if sum(e[:2] == (p, day) for e in entries) != 1:
            raise ValueError("ambiguous Japanese public file edition")
        seen.add(p)
        file = DOWNLOAD+fid+"&fileKind=0"
        if metric in TABLES:
            batch = reader.read(file, lambda b: corporate(b, p, metric, fid), day, directory=directory)
        else:
            batch = reader.read(file, lambda b: service(b, p, reader.n, base), day, directory=directory)
        if not batch:
            reader.issues[metric+"/"+p] = "该期公开原表未核到，保留可用历史，核查版本及发布时间"
        rows.extend(batch)
        if (base and batch) or len(seen) >= reader.n:
            break
    return rows


def collect(reader):
    """Fetch only selected series. Failure of one workbook must not discard another."""
    selected = set(reader.args.supplements) & DIRECTORIES.keys()
    result = []
    for url in sorted({DIRECTORIES[m] for m in selected}):
        group = {m for m in selected if DIRECTORIES[m] == url}
        try:
            if url.startswith(PORTAL):
                rows = _portal(reader, next(iter(group)))
            else:
                rows = _cabinet(reader, url, group)
            for r in rows:
                if r["publication_day"][:7] <= r.get("release_period", ""):
                    raise ValueError("invalid Japanese publication month")
            result.extend(rows)
        except (ValueError, OSError, HTTPException, ArithmeticError, LookupError, TypeError) as exc:
            reader.fail(url, exc)
    return result


def identify(rows):
    """Assign stable original IDs before linking each non-software capex result."""
    groups = {}
    for i, row in enumerate(rows, 1):
        row["id"] = f"JS{i}"
        if row["metric"] == "JP-ACTCAPEX":
            groups.setdefault((row["period"], row["vintage"]), []).append(row)
    for pair in groups.values():
        result = calc.calculate("JP-ACTCAPEX", pair)
        rows.append(dict(result, id=f"JS{len(rows)+1}", retrieved=pair[0]["retrieved"],
                         status="verified", precision="day", publication_day=pair[0]["publication_day"]))
