import zipfile

import pytest

from backend.app.tools import connectors, office, tables
from backend.app.tools.connectors import Place, ToolError
from backend.app.tools.office import OfficeError


def test_sql_over_a_spreadsheet_with_a_title_row(tmp_path):
    file = tmp_path / "ban.xlsx"
    office.excel_write(file, "Doanh số", rows=[["Báo cáo tháng 12"], ["Khu vực", "Sản phẩm", "Doanh thu (đ)"], ["Bắc", "Trà", 100], ["Nam", "Trà", 250.5], ["Bắc", "Sữa", 50], ["Nam", "Sữa", None]])
    about = tables.describe(file)
    assert "table doanh_so: 4 rows" in about and "doanh_thu_d (Doanh thu (đ)): number, 1 empty, 50 to 250.5" in about
    assert "| Bắc | 150 |" in tables.query(file, "SELECT khu_vuc, sum(doanh_thu_d) t FROM doanh_so GROUP BY 1 ORDER BY 1")
    assert "| 100 |" in tables.query(file, "select median(doanh_thu_d) from doanh_so")
    for bad in ("DROP TABLE doanh_so", "SELECT * FROM khong_co", "SELECT 1; SELECT 2", "WITH a AS (SELECT 1) DELETE FROM doanh_so", "SELECT load_extension('x')"):
        with pytest.raises(OfficeError):
            tables.query(file, bad)
    done = tables.query(file, "SELECT * FROM doanh_so", tmp_path / "ra.xlsx")
    assert "4 hàng" in done and "250.5" in office.excel_text(tmp_path / "ra.xlsx")


@pytest.mark.parametrize("column,expected", [
    (["20.000", "1.500", "7"], [20000, 1500, 7]),                 # Vietnamese thousands
    (["20.5", "1.500", "7"], [20.5, 1.5, 7]),                      # a decimal point elsewhere in the column
    (["1.234.567,5", "20.000"], [1234567.5, 20000]),
    (["1,234,567.5", "20,000"], [1234567.5, 20000]),
    (["12,5%", "8%"], [0.125, 0.08]),
    (["1.200.000 đ", "(500.000)", "$3"], [1200000, -500000, 3]),
    (["0901234567", "0912"], ["0901234567", "0912"]),              # phone numbers stay text
    (["12", "abc", "x", "y"], ["12", "abc", "x", "y"]),
])
def test_written_numbers(column, expected):
    assert tables.numbers(column) == expected


def test_csv_in_the_ways_excel_saves_it(tmp_path):
    (tmp_path / "a.csv").write_bytes("\ufeffTên;Giá\nTrà;20.000\nSữa;15.000\n".encode())
    assert "| 35000 |" in tables.query(tmp_path / "a.csv", "SELECT sum(gia) FROM data")
    (tmp_path / "b.csv").write_bytes("Tên\tGiá\nTrà\t1,5\n".encode("utf-16"))
    assert "| 1.5 |" in tables.query(tmp_path / "b.csv", "SELECT gia FROM data")


def test_finance_matches_known_values():
    assert tables.pmt(0.09 / 12, 60, 500e6) == pytest.approx(10379177.61, abs=0.01)
    assert tables.npv(0.1, [300, 420, 680]) == pytest.approx(1130.73, abs=0.01)
    assert tables.irr([-1000, 300, 420, 680]) == pytest.approx(0.1634, abs=0.0001)
    assert tables.payback([-1000, 300, 420, 680]) == pytest.approx(2.41, abs=0.01)
    assert tables.fv(0.05, 10, 0, 1000) == pytest.approx(1628.89, abs=0.01)
    text = tables.calculate("vay = 500e6\npmt(0.09/12, 60, vay)\n\ncagr(100, 200, 5)*100\nbreakeven(10e6, 50000, 30000)")
    assert text.splitlines()[0] == "vay = 500e6 → 500000000.0" and "→ 500.0" in text and "14.86" in text
    for bad in ("__import__('os')", "a.b", "9**9**9", "irr([1, 2])", "1/0", "x", "[1]*3", "open('x')", "", "npv(1)"):
        with pytest.raises(OfficeError):
            tables.calculate(bad)


def test_charts_survive_later_edits_but_not_silently_after_excel(tmp_path):
    file = tmp_path / "a.xlsx"
    office.excel_write(file, "Bán", rows=[["Tháng", "Thu", "Chi"], ["1", 10, 5], ["2", 12, 6]])
    office.excel_chart(file, "Bán", "A1:C3", "column", "Thu chi")
    office.excel_chart(file, "Bán", "A1:B3", "pie")
    office.excel_write(file, "Bán", cells={"B2": 11})
    charts = [n for n in zipfile.ZipFile(file).namelist() if n.startswith("xl/charts/chart")]
    assert len(charts) == 2 and "B=11" in office.excel_text(file) and b"Thu chi" in zipfile.ZipFile(file).read(charts[0])
    for bad in (("A1:A9", "bar"), ("lung tung", "bar"), ("A1:B3", "donut")):
        with pytest.raises(OfficeError):
            office.excel_chart(file, "Bán", *bad)
    other = tmp_path / "b.xlsx"
    with zipfile.ZipFile(file) as old, zipfile.ZipFile(other, "w") as new:  # as Excel saves it
        for n in old.namelist():
            new.writestr(n, old.read(n) + (b"<!-- mc:AlternateContent -->" if n == charts[0] else b""))
    with pytest.raises(OfficeError, match="biểu đồ"):
        office.excel_write(other, "Bán", cells={"B2": 1})


def test_slides_with_figures_and_word_with_a_picture(tmp_path):
    office.slides_write(tmp_path / "a.pptx", [
        {"title": "Kết quả"}, {"title": "Bảng", "table": [["Tên", "Giá"], ["Trà", 20000]]},
        {"title": "Biểu đồ", "bullets": ["Tăng đều"], "chart": {"type": "line", "labels": ["Q1", "Q2"], "series": {"Thu": [10, 12.5]}}}])
    text = office.slides_text(tmp_path / "a.pptx")
    assert "| Trà | 20.000 |" in text and "Thu: Q1=10.0, Q2=12.5" in text and "Tăng đều" in text
    for bad in ({"type": "line", "labels": ["Q1"], "series": {"a": [1, 2]}}, {"type": "x"}, "x"):
        with pytest.raises(OfficeError):
            office.slides_write(tmp_path / "b.pptx", [{"title": "x", "chart": bad}])
    png = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010802000000907753de0000000c4944415408d763f8cfc000000301010018dd8db00000000049454e44ae426082")
    (tmp_path / "h.png").write_bytes(png)
    office.word_write(tmp_path / "a.docx", "# A\n\n![Hình một](h.png)", Place(tmp_path).path)
    assert "Hình một" in office.word_text(tmp_path / "a.docx")
    with pytest.raises((OfficeError, ToolError)):
        office.word_write(tmp_path / "c.docx", "![x](../khong.png)", Place(tmp_path).path)


async def test_the_tools_are_offered_and_confined(tmp_path):
    (tmp_path / "a.csv").write_text("ten,gia\na,1\n")
    assert "| 1 |" in await connectors.call("table_query", {"path": "a.csv", "sql": "select gia from data"}, Place(tmp_path))
    assert "→ 3" in await connectors.call("calculate", {"steps": "1+2"}, Place())
    with pytest.raises(ToolError):
        await connectors.call("table_export", {"path": "a.csv", "sql": "select 1", "to": "x.xlsx"}, Place(tmp_path))


def test_templates_are_complete():
    import json
    import re
    from pathlib import Path

    from backend.app.chat import project
    from backend.app.chat.runs import squads

    fields = json.loads(Path(project.__file__).with_name("templates.json").read_text(encoding="utf-8"))["fields"]
    assert len(fields) >= 8 and all(f["squad"] in squads() for f in fields)
    for task in (t for f in fields for t in f["tasks"]):
        assert {a[0] for a in task["ask"]} == set(re.findall(r"\{(\w+)\}", task["text"])), task["title"]
