from invoice_cleaner.classifier import (
    DUPLICATE_BATCH,
    DUPLICATE_FILE,
    DUPLICATE_HISTORY,
    FILTER_BUYER,
    FILTER_SELLER,
    classify_invoices,
)
from invoice_cleaner.models import ParsedLine


def line(row: int, invoice: str, seller: str = "供应商", buyer: str = "购买方") -> ParsedLine:
    return ParsedLine(row, {"数电发票号码": invoice, "销方名称": seller, "购买方名称": buyer})


def test_file_duplicate_precedes_filtering_and_invoice_duplicates() -> None:
    lines = [line(2, "A", seller="未知供应商"), line(3, "B")]
    result, counts = classify_invoices(
        lines,
        buyer_names=frozenset({"购买方"}),
        supplier_names=frozenset({"供应商"}),
        historical_invoice_numbers={"A", "B"},
        batch_invoice_numbers=set(),
        duplicate_file=True,
        missing_prefix="batch#1",
    )
    assert result[0].reason == DUPLICATE_FILE
    assert result[1].reason == DUPLICATE_FILE
    assert (counts.invoice_filtered, counts.invoice_duplicate) == (0, 2)


def test_all_invoice_filter_reasons_are_preserved() -> None:
    result, _ = classify_invoices(
        [line(2, "A")],
        buyer_names=frozenset(),
        supplier_names=frozenset(),
        historical_invoice_numbers={"A"},
        batch_invoice_numbers=set(),
        duplicate_file=False,
        missing_prefix="batch#1",
    )
    assert result[0].reason == FILTER_BUYER + "\n" + FILTER_SELLER


def test_each_invoice_is_filtered_by_its_own_buyer() -> None:
    result, counts = classify_invoices(
        [line(2, "A", buyer="购买方"), line(3, "B", buyer="其他购买方")],
        buyer_names=frozenset({"购买方"}),
        supplier_names=frozenset({"供应商"}),
        historical_invoice_numbers=set(),
        batch_invoice_numbers=set(),
        duplicate_file=False,
        missing_prefix="batch#1",
    )
    assert [item.category for item in result] == ["new", "filtered"]
    assert result[1].reason == FILTER_BUYER
    assert (counts.invoice_new, counts.invoice_filtered) == (1, 1)


def test_history_and_batch_duplicate_reasons() -> None:
    batch_numbers = {"B"}
    result, counts = classify_invoices(
        [line(2, "A"), line(3, "B"), line(4, "C")],
        buyer_names=frozenset({"购买方"}),
        supplier_names=frozenset({"供应商"}),
        historical_invoice_numbers={"A"},
        batch_invoice_numbers=batch_numbers,
        duplicate_file=False,
        missing_prefix="batch#1",
    )
    assert [item.reason for item in result] == [DUPLICATE_HISTORY, DUPLICATE_BATCH, None]
    assert (counts.invoice_total, counts.invoice_new, counts.invoice_duplicate) == (3, 1, 2)
    assert "C" in batch_numbers


def test_same_invoice_multiple_lines_is_one_invoice() -> None:
    _, counts = classify_invoices(
        [line(2, "A"), line(3, "A")],
        buyer_names=frozenset({"购买方"}),
        supplier_names=frozenset({"供应商"}),
        historical_invoice_numbers=set(),
        batch_invoice_numbers=set(),
        duplicate_file=False,
        missing_prefix="batch#1",
    )
    assert counts.invoice_total == 1
    assert counts.line_total == 2
    assert counts.invoice_new == 1
    assert counts.line_new == 2


def classify_products(names, *, history=set(), duplicate=False, sellers=frozenset()):
    lines = [line(i + 2, "A") for i in range(len(names))]
    for item, name in zip(lines, names):
        item.values["货物或应税劳务名称"] = name
    return classify_invoices(
        lines, buyer_names=frozenset({"购买方"}), supplier_names=frozenset({"供应商"}),
        historical_invoice_numbers=history, batch_invoice_numbers=set(), duplicate_file=duplicate,
        missing_prefix="batch#1", excluded_product_names=frozenset({"运费"}), excluded_seller_names=sellers,
    )


def test_mixed_invoice_filters_only_matching_lines_and_counts_invoice_once():
    result, counts = classify_products(["*运输服务*运费", "*机械*调速器"])
    assert [item.category for item in result] == ["filtered", "new"]
    assert [item.lines[0].excel_row for item in result] == [2, 3]
    assert (counts.invoice_total, counts.invoice_new, counts.invoice_filtered) == (1, 1, 0)
    assert (counts.line_total, counts.line_new, counts.line_filtered) == (2, 1, 1)


def test_fully_product_filtered_invoice_counts_once():
    result, counts = classify_products(["*运输*运费", "*变动大类*运费"])
    assert all(item.category == "filtered" for item in result)
    assert (counts.invoice_total, counts.invoice_filtered, counts.line_filtered) == (1, 1, 2)


def test_product_filter_precedes_invoice_number_duplicate():
    result, counts = classify_products(["*运输*运费", "*机械*调速器"], history={"A"})
    assert [item.category for item in result] == ["filtered", "duplicate"]
    assert (counts.invoice_duplicate, counts.invoice_filtered, counts.line_duplicate, counts.line_filtered) == (1, 0, 1, 1)


def test_duplicate_file_still_precedes_product_and_special_seller_filters():
    result, counts = classify_products(["*运输*运费"], duplicate=True, sellers=frozenset({"供应商"}))
    assert result[0].reason == DUPLICATE_FILE
    assert (counts.invoice_duplicate, counts.line_filtered) == (1, 0)


def test_special_seller_filters_whole_invoice():
    result, counts = classify_products(["*包装*木箱", "*机械*调速器"], sellers=frozenset({"供应商"}))
    assert result[0].category == "filtered"
    assert "特例过滤名单" in result[0].reason
    assert (counts.invoice_filtered, counts.line_filtered) == (1, 2)


def test_product_names_are_exact_and_not_category_matches():
    result, counts = classify_products(["*运费*调速器", "*运输服务*运费附加项"])
    assert all(item.category == "new" for item in result)
    assert counts.line_filtered == 0


def test_full_source_keyword_matches_preserve_internal_stars_and_all_reasons():
    item = line(2, "A", seller="内部公司", buyer="范围外购买方")
    item.values["货物或应税劳务名称"] = "*经纪代理服务*代理报关费*规格"
    result, counts = classify_invoices(
        [item], buyer_names=frozenset(), supplier_names=frozenset(),
        historical_invoice_numbers={"A"}, batch_invoice_numbers=set(),
        duplicate_file=False, missing_prefix="b#1", internal_company_names=frozenset({"内部公司"}),
        excluded_seller_names=frozenset({"内部公司"}), excluded_product_names=frozenset({"规格"}),
        excluded_product_keywords=frozenset({"代理", "报关", "费"}),
    )
    reasons = result[0].reason.splitlines()
    assert len(reasons) == 8
    assert reasons[:2] == [FILTER_BUYER, FILTER_SELLER]
    assert any("4.7公司基础表" in r for r in reasons)
    assert any("特例过滤名单" in r for r in reasons)
    assert any("商品中文名" in r for r in reasons)
    assert all(any(r.endswith(k) for r in reasons) for k in ["代理", "报关", "费"])
    assert (counts.invoice_filtered, counts.line_filtered, counts.invoice_duplicate) == (1, 1, 0)


def test_internal_company_filters_entire_invoice_but_product_reasons_are_per_line():
    items = [line(2, "A", seller="内部公司"), line(3, "A", seller="内部公司")]
    items[0].values["货物或应税劳务名称"] = "*发动机*服务组件"
    items[1].values["货物或应税劳务名称"] = "*运输*运输费"
    result, counts = classify_invoices(
        items, buyer_names=frozenset({"购买方"}), supplier_names=frozenset({"内部公司"}),
        historical_invoice_numbers=set(), batch_invoice_numbers=set(), duplicate_file=False,
        missing_prefix="b#1", internal_company_names=frozenset({"内部公司"}),
        excluded_product_keywords=frozenset({"费"}),
    )
    assert all(x.category == "filtered" for x in result)
    assert "模糊关键词" not in result[0].reason
    assert result[1].reason.count("\n") == 1
    assert (counts.invoice_filtered, counts.line_filtered) == (1, 2)


def test_published_keywords_protect_parts_and_only_filter_matching_lines():
    from pathlib import Path
    from invoice_cleaner.settings import Settings

    settings = Settings("a", "b", "c", "https://self", None, None, Path(__file__).parents[1] / "config")
    names = ["*发动机*服务组件", "*发动机*服务维修包", "*配电控制设备*保险丝", "*现代服务*咨询服务"]
    items = [line(i+2, "A") for i in range(len(names))]
    for item, name in zip(items, names):
        item.values["货物或应税劳务名称"] = name
    result, counts = classify_invoices(
        items, buyer_names=frozenset({"购买方"}), supplier_names=frozenset({"供应商"}),
        historical_invoice_numbers=set(), batch_invoice_numbers=set(), duplicate_file=False,
        missing_prefix="b#1", excluded_product_names=settings.load_name_set("excluded_product_names.json"),
        excluded_product_keywords=settings.load_name_set("excluded_product_keywords.json"),
    )
    assert [x.category for x in result] == ["filtered", "new"]
    assert [x.excel_row for x in result[1].lines] == [2,3,4]
    assert (counts.line_filtered, counts.line_new, counts.invoice_filtered, counts.invoice_new) == (1,3,0,1)


def test_duplicate_file_bypasses_internal_and_keyword_filters():
    item = line(2,"A",seller="内部公司")
    item.values["货物或应税劳务名称"] = "*运输*运费"
    result, counts = classify_invoices(
        [item], buyer_names=frozenset(), supplier_names=frozenset(),
        historical_invoice_numbers=set(), batch_invoice_numbers=set(), duplicate_file=True,
        missing_prefix="b#1", internal_company_names=frozenset({"内部公司"}),
        excluded_product_keywords=frozenset({"费"}),
    )
    assert result[0].reason == DUPLICATE_FILE
    assert (counts.line_duplicate, counts.line_filtered) == (1,0)
