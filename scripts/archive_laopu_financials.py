"""Rebuild the Laopu financial archive from the local HKEX PDFs (requires pypdfium2)."""
from contextlib import closing
import hashlib
import html
import json
from pathlib import Path

import pypdfium2

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "data/companies/06181/financials"
HKEX = "https://www.hkexnews.hk/listedco/listconews/sehk/"
REPORTS = [
    ("2026", "h1", "2026 中报", "2026-09-23", "2026/0923/2026092300467_c.pdf"),
    ("2025", "fy", "2025 年报", "2026-04-16", "2026/0416/2026041600464.pdf"),
    ("2025", "h1", "2025 中报", "2025-09-29", "2025/0929/2025092900586_c.pdf"),
    ("2024", "fy", "2024 年报", "2025-04-28", "2025/0428/2025042801618_c.pdf"),
    ("2024", "h1", "2024 中报", "2024-09-25", "2024/0925/2024092500649_c.pdf"),
]
# Values transcribed from the consolidated statements. Page numbers are PDF indices (1-based).
SUMMARY = {
    ("2026", "h1"): ((19808373, 29), (4267226, 29), (2008237, 34), (19017877, 30)),
    ("2025", "fy"): ((27303184, 108), (4867936, 108), (-6848198, 112), (16044447, 109)),
    ("2025", "h1"): ((12354239, 31), (2267554, 31), (-2215358, 36), (8684720, 32)),
    ("2024", "fy"): ((8505560, 85), (1473106, 85), (-1228472, 89), (4087849, 86)),
    ("2024", "h1"): ((3520185, 28), (587812, 28), (66637, 34), (2108428, 30)),
}
METRICS = {
    "revenue": "营业收入",
    "parent_profit": "归母净利润",
    "operating_cash_flow": "经营活动现金流净额",
    "inventory": "期末存货",
}
STYLE = """body{max-width:1000px;margin:36px auto;padding:0 18px;font:16px/1.65 system-ui;color:#282318;background:#faf8f3}
a{color:#70501a} table{border-collapse:collapse;width:100%;background:white}
th,td{padding:10px;border-bottom:1px solid #e5dfd2;text-align:left} .scroll{overflow:auto}
details{background:white;border:1px solid #e5dfd2;margin:8px 0;padding:10px}
summary{cursor:pointer}pre{white-space:pre-wrap;overflow-wrap:anywhere}input{font:inherit;max-width:90%;padding:6px}"""


def page(title, content):
    return (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{html.escape(title)}</title><style>{STYLE}</style></head>'
        f'<body><h1>{html.escape(title)}</h1>{content}</body></html>'
    )


def archive_report(year, period, title, published, source):
    url = HKEX + source
    year_dir = DEST / year
    pdf_name = f"raw/{period}.pdf"
    pdf_path = year_dir / pdf_name
    pages = []
    with pypdfium2.PdfDocument(pdf_path) as pdf:
        for number, pdf_page in enumerate(pdf, start=1):
            with closing(pdf_page), closing(pdf_page.get_textpage()) as text_page:
                pages.append({"pdf_page": number, "text": text_page.get_text_bounded().replace("\r\n", "\n")})
    if not pages or sum(len(item["text"].strip()) for item in pages) < 100:
        raise ValueError(f"No searchable content in {pdf_path}")
    metadata = dict(title=title, published_at=published, source_url=url, pdf=f"{year}/{pdf_name}",
                    sha256=hashlib.sha256(pdf_path.read_bytes()).hexdigest(), page_count=len(pages),
                    extracted=f"{year}/{period}-pages.json", report=f"{year}/{period}-source.html")
    metrics = {}
    for metric, (value, number) in zip(METRICS, SUMMARY[year, period]):
        token = f"({-value:,})" if value < 0 else f"{value:,}"
        if token not in pages[number - 1]["text"]:
            raise ValueError(f"Missing {metric} on PDF page {number} of {pdf_path}")
        metrics[metric] = {"value": value, "pdf_page": number}
    metadata["metrics_cny_thousands"] = metrics
    (DEST / metadata["extracted"]).write_text(
        json.dumps(dict(metadata, pages=pages), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    content = (
        f'<p><a href="../index.html">返回历年财报</a> · <a href="{pdf_name}">本地 PDF</a>'
        f' · <a href="{url}">港交所披露</a></p>'
        '<p>逐页文本保留原报告内容。复杂表格的列顺序及金额单位请对照原 PDF。</p>'
        '<label>搜索页内文字 <input id="query" type="search"></label>'
    )
    for item in pages:
        number = item["pdf_page"]
        display_text = "\n".join(line.rstrip() for line in item["text"].split("\n"))
        content += (
            f'<details><summary>PDF 第 {number} 页</summary><a href="{pdf_name}#page={number}">'
            f'打开原页</a><pre>{html.escape(display_text)}</pre></details>'
        )
    content += """<script>
document.querySelector('#query').addEventListener('input', event => {
  const query = event.target.value.trim().toLowerCase();
  for (const detail of document.querySelectorAll('details')) {
    detail.hidden = !detail.textContent.toLowerCase().includes(query);
    detail.open = Boolean(query) && !detail.hidden;
  }
});
</script>"""
    (DEST / metadata["report"]).write_text(page("老铺黄金 · " + title, content), encoding="utf-8")
    return metadata


def annual_comparison():
    data = json.loads((DEST / "annual-tables.json").read_text(encoding="utf-8"))
    pdf = data["source_pdf"]
    links = []
    sections = []
    for number, table in enumerate(data["tables"], 1):
        title = html.escape(table["title"])
        links.append(f'<a href="#annual-{number}">{title}</a>')
        headings = "".join(f'<th scope="col">{year} 年</th>' for year in data["columns"])
        rows = []
        for row in table["rows"]:
            cells = "".join(
                f'<td>{value:,.2f}</td>' if isinstance(value, float) else f'<td>{value:,}</td>'
                for value in row["values"]
            )
            rows.append(f'<tr><th scope="row">{html.escape(row["label"])}</th>{cells}</tr>')
        sources = " · ".join(f'<a href="{pdf}#page={p}">PDF 第 {p} 页</a>' for p in table["pdf_pages"])
        sections.append(
            f'<section id="annual-{number}"><h2>{title}</h2><p>{sources}</p>'
            f'<div class="scroll"><table><thead><tr><th scope="col">项目</th>{headings}'
            f'</tr></thead><tbody>{"".join(rows)}</tbody></table></div></section>'
        )
    return (
        '<nav aria-label="年报表格"> ' + " · ".join(links) + '</nav>'
        '<p>2024 与 2025 两列均取自 2025 年报合并报表及比较数据。金额为人民币千元，每股盈利为人民币元。'
        '收入拆分的渠道、地区、产品三组分别对应同一总营收。</p>'
        '<p><a href="annual-tables.json">下载年报对比数据 JSON</a></p>'
        + "".join(sections)
    )


def main():
    documents = [archive_report(*report) for report in REPORTS]
    (DEST / "manifest.json").write_text(json.dumps(
        dict(symbol="06181.HK", listing_date="2024-06-28", as_of="2026-12-09", documents=documents),
        ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    rows = "".join(
        f'<tr><th scope="row">{doc["title"]}</th><td>{doc["published_at"]}</td>'
        f'<td><a href="{doc["pdf"]}">PDF</a></td>'
        f'<td><a href="{doc["report"]}">逐页浏览</a> · <a href="{doc["extracted"]}">JSON</a></td>'
        f'<td>{doc["page_count"]}</td></tr>' for doc in documents
    )
    content = (
        '<p>06181.HK · 2024 年 6 月 28 日上市 · 收录截至 2026 年 12 月 9 日的正式年报与中报。</p>'
        '<p>2024 中报覆盖上市当年上半年。2026 全年尚未结束。</p>'
        '<p><a href="2026/report.html">2026 中报结构化财务表</a> · <a href="manifest.json">来源与校验清单</a></p>'
        + annual_comparison() +
        '<h2>报告原件与可搜索数据</h2>'
        '<div class="scroll"><table><thead><tr><th>报告期</th><th>刊发日</th><th>原件</th>'
        '<th>可搜索数据</th><th>PDF 页数</th></tr></thead><tbody>'
        + rows + '</tbody></table></div>'
    )
    (DEST / "index.html").write_text(page("老铺黄金上市以来财报", content), encoding="utf-8")


if __name__ == "__main__":
    main()
