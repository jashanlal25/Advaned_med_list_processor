"""Conservative, layout-tolerant medicine row extraction for supplier HTML.

Known supplier formats remain handled by their existing specialized parsers. This
module is a fallback for unfamiliar table layouts and never executes page scripts.
"""
import re
from bs4 import BeautifulSoup

NAME_HEADERS = ("medicine", "product", "item", "item name", "drug", "description", "particular", "product description", "product name", "medicine name", "medicine description", "item description", "drug name", "brand name", "name")
CODE_HEADERS = ("code", "item code", "product code", "product id", "item id", "item no", "product no", "sku", "stock code", "ref no", "sr no", "sr#", "serial")
DISCOUNT_HEADERS = ("discount", "discount %", "discount%", "discount percent", "disc", "disc %", "disc%", "off %", "percentage")
TP_HEADERS = ("tp", "trade price", "trade rate", "price", "rate", "unit price", "purchase price", "cost price")
BONUS_HEADERS = ("bonus", "scheme", "offer", "offer qty", "free", "free qty", "bonus qty", "quantity offer")
TAX_HEADERS = ("tax", "gst", "sales tax", "tax %", "gst %")
_NUMERIC = re.compile(r"^(?:\s*(?:rs\.?|pkr|inr|usd|aed)\s*)?[\s₹$€£]*-?\d[\d,]*(?:\.\d+)?\s*%?\s*$", re.IGNORECASE)
_CODE = re.compile(r"^[A-Za-z]{0,3}[-/]?\d{2,}[A-Za-z0-9/-]*$")


def _text(cell):
    """Read visible text plus live form-control values from supplier cells."""
    values = list(cell.stripped_strings)
    for field in cell.find_all(["input", "textarea"]):
        value = (field.get("value") or field.get_text(" ", strip=True) or "").strip()
        if value and value not in values:
            values.append(value)
    for select in cell.find_all("select"):
        option = select.find("option", selected=True) or select.find("option")
        if option:
            value = (option.get("value") or option.get_text(" ", strip=True) or "").strip()
            if value and value not in values:
                values.append(value)
    for attribute in ("data-name", "data-value", "data-code", "data-disc",
                      "data-tp", "data-bonus", "data-tax", "value"):
        value = str(cell.get(attribute) or "").strip()
        if value and value not in values:
            values.append(value)
    return " ".join(values).strip()


def _header_kind(value):
    value = re.sub(r"[^a-z0-9#%]", " ", value.lower())
    value = " ".join(value.split())
    groups = (
        ("name", NAME_HEADERS), ("code", CODE_HEADERS),
        ("discount", DISCOUNT_HEADERS), ("tp", TP_HEADERS),
        ("bonus", BONUS_HEADERS), ("tax", TAX_HEADERS),
    )
    # Exact header matches must win before prefix matches: otherwise the
    # generic "product" synonym could misclassify "Product Code" as a name.
    for kind, words in groups:
        if value in words:
            return kind
    for kind, words in groups:
        if any(value.startswith(word + " ") for word in words
               if word not in ("product", "medicine", "name", "code")):
            return kind
    return None


def _looks_like_name(value):
    value = " ".join(value.split())
    if len(value) < 3 or len(value) > 160 or not any(ch.isalpha() for ch in value):
        return False
    if _NUMERIC.fullmatch(value) or _CODE.fullmatch(value):
        return False
    if value.lower() in {"total", "subtotal", "grand total", "net total", "description", "medicine", "product"}:
        return False
    return True


def _value(cells, indexes, kind):
    index = indexes.get(kind)
    return _text(cells[index]) if index is not None and index < len(cells) else ""


def _row_record(row, cells, indexes, name_index):
    name = (row.get("data-name") or
            (_text(cells[name_index]) if name_index < len(cells) else ""))
    if not _looks_like_name(name):
        return None
    values = {kind: _value(cells, indexes, kind)
              for kind in ("code", "discount", "tp", "bonus", "tax")}
    # Some supplier grids expose the values as row attributes rather than cells.
    # Treat explicit zero values as present, and use cell values only as fallback.
    for kind, attr in (("code", "data-code"), ("discount", "data-disc"),
                       ("tp", "data-tp"), ("bonus", "data-bonus"),
                       ("tax", "data-tax")):
        if row.has_attr(attr) and str(row.get(attr, "")).strip() != "":
            values[kind] = str(row.get(attr)).strip()
    numeric_after_name = []
    for index, cell in enumerate(cells):
        if index == name_index:
            continue
        value = _text(cell)
        if not value:
            continue
        if "%" in value:
            if index not in (indexes.get("discount"), indexes.get("tax")):
                if not values["discount"]:
                    values["discount"] = value
                elif not values["tax"]:
                    values["tax"] = value
            continue
        if not values["bonus"] and re.search(r"\b\d+\s*\+\s*\d+\b", value):
            values["bonus"] = value
            continue
        if not values["code"] and index < name_index and len(value) <= 24:
            values["code"] = value
            continue
        if (not values["code"] and _CODE.fullmatch(value)) or (
            not values["code"] and re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{2,19}", value)
            and any(ch.isdigit() for ch in value)
        ):
            values["code"] = value
            continue
        if index > name_index and _NUMERIC.fullmatch(value):
            numeric_after_name.append(value)
    # When headers are absent, the first numeric value after the medicine name
    # is the most likely trade price; a following numeric value is retained as tax.
    if not values["tp"] and numeric_after_name:
        values["tp"] = numeric_after_name[0]
        if not values["tax"] and len(numeric_after_name) > 1:
            values["tax"] = numeric_after_name[-1]
    # A code alone is not enough to accept a row as a medicine offer.
    if not any(values[kind] for kind in ("discount", "tp", "bonus", "tax")):
        return None
    article = row.find_parent("article", class_="medlist-document")
    source_supplier = article.get("data-medlist-supplier", "") if article else ""
    source_url = article.get("data-medlist-source-url", "") if article else ""
    raw_values = {
        "name": name, "code": values["code"], "discount": values["discount"],
        "tp": values["tp"], "bonus": values["bonus"], "tax": values["tax"],
    }
    normalized = {
        "name": " ".join(name.split()).upper(),
        "code": " ".join(values["code"].split()),
        "discount": " ".join(values["discount"].split()),
        "tp": " ".join(values["tp"].split()),
        "bonus": " ".join(values["bonus"].split()),
        "tax": " ".join(values["tax"].split()),
    }
    return {
        **normalized, "raw_values": raw_values, "supplier": source_supplier,
        "source_url": source_url, "raw_data": str(row),
    }

def deduplicate_html_tables(html):
    """Remove byte-for-byte duplicate table markup before any row parser runs."""
    soup = BeautifulSoup(html or "", "html.parser")
    seen = set()
    duplicates = 0
    for table in soup.find_all("table"):
        signature = str(table)
        if signature in seen:
            table.decompose()
            duplicates += 1
        else:
            seen.add(signature)
    return (str(soup) if duplicates else (html or "")), duplicates


def extract_generic_medicine_rows(html, include_known_row_classes=False):
    """Return medicine records and import diagnostics from generic HTML tables.

    The default leaves established Tehseen/Anas row classes to their specialized
    parser. Native rendered-page archives opt in so unfamiliar suppliers using
    the same CSS classes still receive layout-tolerant extraction.
    """
    soup = BeautifulSoup(html or "", "html.parser")
    records = []
    diagnostics = {
        "tables_seen": len(soup.find_all("table")), "tables_used": 0,
        "duplicate_tables": 0, "duplicate_rows_skipped": 0,
        "rows_seen": 0, "rows_extracted": 0, "valid_rows": 0, "rows_rejected": 0,
        "duplicate_rows_skipped": 0,
        "rejected_reasons": {"no_medicine_name_column": 0, "row_not_medicine": 0, "duplicate_row": 0},
        "strategy": "generic-table-fallback",
    }
    seen_tables = set()
    seen_records = set()
    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        if not rows:
            continue
        diagnostics["rows_seen"] += len(rows)
        signature = str(table)
        if signature in seen_tables:
            diagnostics["duplicate_tables"] += 1
            diagnostics["duplicate_rows_skipped"] += len(rows)
            continue
        seen_tables.add(signature)
        def is_header_row(row):
            cells = row.find_all(["th", "td"], recursive=False)
            recognized = sum(1 for cell in cells if _header_kind(_text(cell)))
            return bool(row.find("th") or row.find_parent("thead") or recognized >= 2)
        header_row = next((row for row in rows if is_header_row(row)), None)
        header_cells = header_row.find_all(["th", "td"], recursive=False) if header_row else []
        indexes = {}
        for i, cell in enumerate(header_cells):
            kind = _header_kind(_text(cell))
            if kind and kind not in indexes:
                indexes[kind] = i
        name_index = indexes.get("name")
        data_rows = [row for row in rows if row is not header_row and
                     not row.find_parent("thead") and
                     (include_known_row_classes or
                      ("item" not in (row.get("class") or []) and
                       "item-row" not in (row.get("class") or [])))]
        if name_index is None and data_rows:
            # Explicit data-name rows can be compact (even a single visible cell).
            if any(row.has_attr("data-name") for row in data_rows):
                name_index = 0
            width = max((len(row.find_all(["td", "th"], recursive=False))
                         for row in data_rows), default=0) if name_index is None else 0
            scores = []
            for col in range(width):
                good = total = 0
                for row in data_rows[:30]:
                    cells = row.find_all(["td", "th"], recursive=False)
                    if col < len(cells):
                        total += 1
                        if _looks_like_name(_text(cells[col])):
                            good += 1
                scores.append((good / total if total else 0, good, col))
            if scores:
                score, good, name_index = max(scores)
                if score < 0.6 or good < 2:
                    # Permit a single headerless medicine row only when its
                    # shape includes a discount/bonus marker or a code + price.
                    sample_cells = data_rows[0].find_all(["td", "th"], recursive=False) if data_rows else []
                    sample_values = [_text(cell) for cell in sample_cells]
                    has_offer_marker = any("%" in value or re.search(r"\b\d+\s*\+\s*\d+\b", value)
                                            for value in sample_values)
                    has_code_and_price = (name_index > 0 and
                        any(_NUMERIC.fullmatch(value) for value in sample_values[name_index + 1:]))
                    if not (width >= 3 and (has_offer_marker or has_code_and_price)):
                        name_index = None
        if name_index is None:
            diagnostics["rows_rejected"] += len(data_rows)
            diagnostics["rejected_reasons"]["no_medicine_name_column"] += len(data_rows)
            continue
        used = False
        for row in data_rows:
            cells = row.find_all(["td", "th"], recursive=False)
            record = _row_record(row, cells, indexes, name_index) if len(cells) > name_index else None
            if record is None:
                diagnostics["rows_rejected"] += 1
                diagnostics["rejected_reasons"]["row_not_medicine"] += 1
                continue
            record_key = (record["name"].casefold(), record["code"].casefold())
            if record_key in seen_records:
                diagnostics["duplicate_rows_skipped"] += 1
                diagnostics["rejected_reasons"]["duplicate_row"] += 1
                continue
            seen_records.add(record_key)
            records.append(record)
            diagnostics["valid_rows"] += 1
            used = True
        if used:
            diagnostics["tables_used"] += 1
    diagnostics["rows_extracted"] = len(records)
    return records, diagnostics


def collect_import_diagnostics(html, results=None):
    """Combine native archive, known-format and generic-parser diagnostics."""
    soup = BeautifulSoup(html or "", "html.parser")
    generic_rows, generic = extract_generic_medicine_rows(html)
    documents = soup.find_all("article", class_="medlist-document")
    if not documents:
        document_count = 1 if (html or "").strip() else 0
        iframe_documents = 0
    else:
        document_count = len(documents)
        iframe_documents = sum(
            1 for item in documents
            if item.get("data-medlist-main-frame", "false").lower() != "true"
        )
    known_rows = soup.find_all("tr", class_="item") + soup.find_all("tr", class_="item-row")
    all_rows = soup.find_all("tr")
    parsed_count = len(results) if results is not None else len(known_rows) + len(generic_rows)
    diagnostics = {
        "documents": document_count,
        "iframe_documents": iframe_documents,
        "tables_seen": len(soup.find_all("table")),
        "tables_used": generic.get("tables_used", 0),
        "rows_seen": len(all_rows),
        "known_format_rows": len(known_rows),
        "generic_rows": len(generic_rows),
        "valid_rows": parsed_count,
        "duplicate_rows_skipped": generic.get("duplicate_rows_skipped", 0),
        "duplicate_tables": generic.get("duplicate_tables", 0),
        "rows_rejected": generic.get("rows_rejected", 0),
        "rejected_reasons": generic.get("rejected_reasons", {}),
        "suppliers": sorted({
            item.get("data-medlist-supplier", "")
            for item in documents if item.get("data-medlist-supplier")
        }),
    }
    return diagnostics
