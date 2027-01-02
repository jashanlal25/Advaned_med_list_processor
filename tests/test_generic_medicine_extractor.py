"""Tests for conservative generic supplier-table extraction and searcher compatibility."""
import os
import tempfile
import unittest

from search_medicines import MedicineSearcher
from medicine_html_extractor import deduplicate_html_tables, extract_generic_medicine_rows


class GenericMedicineExtractorTests(unittest.TestCase):
    def test_extracts_header_mapped_columns_in_nonstandard_order(self):
        html = """<table><thead><tr><th>Product Code</th><th>Trade Price</th>
        <th>Product Description</th><th>GST</th><th>Bonus Scheme</th><th>Disc %</th></tr></thead>
        <tbody><tr><td>AB-102</td><td>250.00</td><td>AMOXICILLIN 500MG CAPSULE</td>
        <td>18</td><td>10+1</td><td>12%</td></tr></tbody></table>"""
        rows, stats = extract_generic_medicine_rows(html)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["name"], "AMOXICILLIN 500MG CAPSULE")
        self.assertEqual(rows[0]["code"], "AB-102")
        self.assertEqual(rows[0]["discount"], "12%")
        self.assertEqual(rows[0]["tp"], "250.00")
        self.assertEqual(rows[0]["bonus"], "10+1")
        self.assertEqual(rows[0]["tax"], "18")
        self.assertEqual(stats["tables_used"], 1)

    def test_extracts_headerless_three_cell_supplier_rows(self):
        html = """<table><tr><td>001</td><td>CALAMOX 625MG TAB</td><td>15%</td></tr>
        <tr><td>002</td><td>ARINAC FORTE TAB</td><td>10+1</td></tr></table>"""
        rows, _ = extract_generic_medicine_rows(html)
        self.assertEqual([row["name"] for row in rows],
                         ["CALAMOX 625MG TAB", "ARINAC FORTE TAB"])
        self.assertEqual(rows[0]["code"], "001")
        self.assertEqual(rows[0]["discount"], "15%")
        self.assertEqual(rows[1]["code"], "002")
        self.assertEqual(rows[1]["bonus"], "10+1")

    def test_extracts_single_headerless_row_with_offer_marker(self):
        html = """<table><tr><td>001</td><td>CEFSPAN 200MG</td><td>250.00</td>
        <td>8%</td><td>10+1</td><td>18</td></tr></table>"""
        rows, _ = extract_generic_medicine_rows(html)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["name"], "CEFSPAN 200MG")
        self.assertEqual(rows[0]["code"], "001")
        self.assertEqual(rows[0]["discount"], "8%")
        self.assertEqual(rows[0]["tp"], "250.00")
        self.assertEqual(rows[0]["bonus"], "10+1")
        self.assertEqual(rows[0]["tax"], "18")

    def test_headered_quantity_column_is_not_misclassified_as_tax(self):
        html = """<table><tr><th>Code</th><th>Medicine</th><th>Qty</th>
        <th>Trade Price</th><th>Discount</th></tr>
        <tr><td>001</td><td>CEFSPAN 200MG</td><td>10</td><td>250</td><td>8%</td></tr></table>"""
        rows, _ = extract_generic_medicine_rows(html)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["code"], "001")
        self.assertEqual(rows[0]["tp"], "250")
        self.assertEqual(rows[0]["discount"], "8%")
        self.assertEqual(rows[0]["tax"], "")

    def test_headerless_price_with_rs_currency_prefix_is_preserved(self):
        html = """<table><tr><td>001</td><td>CEFSPAN 200MG</td>
        <td>Rs. 250.00</td><td>8%</td></tr></table>"""
        rows, _ = extract_generic_medicine_rows(html)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["tp"], "Rs. 250.00")
        self.assertEqual(rows[0]["discount"], "8%")

    def test_new_format_rows_keep_bonus_and_other_fields_separate(self):
        html = """<table><tr class="item-row" data-name="CALAMOX 625MG"
        data-code="MED-22" data-tp="250.00" data-disc="0" data-bonus="10+1"
        data-tax="18"><td class="cell-name">CALAMOX 625MG</td></tr></table>"""
        with tempfile.NamedTemporaryFile("w", suffix=".htm", delete=False, encoding="utf-8") as handle:
            handle.write(html)
            path = handle.name
        try:
            rows = MedicineSearcher().extract_medicines_from_html(path)
        finally:
            os.unlink(path)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["discount"], "0.00%")
        self.assertEqual(rows[0]["bonus"], "10+1")
        self.assertEqual(rows[0]["code"], "MED-22")
        self.assertEqual(rows[0]["tp"], "250.00")
        self.assertEqual(rows[0]["tax"], "18")

    def test_searcher_normalizes_legacy_item_row_fields(self):
        html = """<table><tr class="item"><td>MED-22</td><td>CALAMOX 625MG</td>
        <td>10</td><td>12%</td><td>10+1</td><td>250.00</td><td>18</td></tr></table>"""
        with tempfile.NamedTemporaryFile("w", suffix=".htm", delete=False, encoding="utf-8") as handle:
            handle.write(html)
            path = handle.name
        try:
            rows = MedicineSearcher().extract_medicines_from_html(path)
        finally:
            os.unlink(path)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["code"], "MED-22")
        self.assertEqual(rows[0]["discount"], "12%")
        self.assertEqual(rows[0]["bonus"], "10+1")
        self.assertEqual(rows[0]["tp"], "250.00")
        self.assertEqual(rows[0]["tax"], "18")

    def test_searcher_scans_generic_tables_beside_new_format_rows(self):
        html = """<table><tr class="item-row" data-name="CALAMOX 625MG"
        data-code="MED-22" data-tp="250.00" data-disc="0" data-bonus="10+1"
        data-tax="18"><td class="cell-name">CALAMOX 625MG</td></tr></table>
        <table><tr><th>Medicine</th><th>Discount</th></tr>
        <tr><td>AZOMAX 250MG</td><td>8%</td></tr></table>"""
        with tempfile.NamedTemporaryFile("w", suffix=".htm", delete=False, encoding="utf-8") as handle:
            handle.write(html)
            path = handle.name
        try:
            rows = MedicineSearcher().extract_medicines_from_html(path)
        finally:
            os.unlink(path)
        self.assertEqual({row["name"] for row in rows},
                         {"Calamox 625Mg", "Azomax 250Mg"})

    def test_native_archive_can_parse_item_and_item_row_classes_flexibly(self):
        html = """<html><body><article class="medlist-document" data-medlist-supplier="supplier.test">
        <div class="medlist-parsed-body"><table>
        <tr><th>Code</th><th>Medicine Name</th><th>Offer</th><th>Trade Price</th></tr>
        <tr class="item"><td>AB-11</td><td>CALAMOX 625MG</td><td>12%</td><td>250.00</td></tr>
        <tr class="item-row"><td>AB-12</td><td>AZOMAX 250MG</td><td>10+1</td><td>180.00</td></tr>
        </table></div></article></body></html>"""
        rows, _ = extract_generic_medicine_rows(html, include_known_row_classes=True)
        self.assertEqual({row["name"] for row in rows},
                         {"CALAMOX 625MG", "AZOMAX 250MG"})
        self.assertEqual({row["code"] for row in rows}, {"AB-11", "AB-12"})

    def test_native_archive_reads_data_attributes_from_item_row(self):
        html = """<article class="medlist-document"><table>
        <tr class="item-row" data-name="CALAMOX 625MG" data-code="MED-22"
        data-tp="250.00" data-disc="0" data-bonus="10+1" data-tax="18">
        <td class="cell-name">CALAMOX 625MG</td></tr>
        </table></article>"""
        rows, _ = extract_generic_medicine_rows(html, include_known_row_classes=True)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["name"], "CALAMOX 625MG")
        self.assertEqual(rows[0]["code"], "MED-22")
        self.assertEqual(rows[0]["discount"], "0")
        self.assertEqual(rows[0]["bonus"], "10+1")
        self.assertEqual(rows[0]["tp"], "250.00")
        self.assertEqual(rows[0]["tax"], "18")

    def test_bonus_only_column_does_not_become_a_discount(self):
        html = """<table><tr><th>Medicine</th><th>Trade Price</th><th>Bonus Scheme</th></tr>
        <tr><td>CALAMOX 625MG</td><td>200</td><td>10+1</td></tr></table>"""
        rows, _ = extract_generic_medicine_rows(html)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["discount"], "")
        self.assertEqual(rows[0]["bonus"], "10+1")

    def test_detects_headers_rendered_as_td_cells(self):
        html = """<table><tr><td>Code</td><td>Name</td><td>Discount</td></tr>
        <tr><td>001</td><td>CEFSPAN 200MG</td><td>10%</td></tr></table>"""
        rows, _ = extract_generic_medicine_rows(html)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["name"], "CEFSPAN 200MG")
        self.assertEqual(rows[0]["discount"], "10%")

    def test_scans_multiple_tables_and_ignores_non_medicine_table(self):
        html = """<table><tr><td>Navigation</td><td>Home</td></tr></table>
        <table><tr><th>Medicine</th><th>Discount</th></tr>
        <tr><td>AZOMAX 250MG</td><td>8%</td></tr></table>
        <table><tr><th>Product</th><th>Price</th></tr>
        <tr><td>BRUFEN 400MG</td><td>120</td></tr></table>"""
        rows, stats = extract_generic_medicine_rows(html)
        self.assertEqual({row["name"] for row in rows}, {"AZOMAX 250MG", "BRUFEN 400MG"})
        self.assertEqual(stats["tables_seen"], 3)
        self.assertEqual(stats["tables_used"], 2)

    def test_skips_exact_duplicate_tables_and_reports_them(self):
        table = """<table><tr><th>Medicine</th><th>Discount</th></tr>
        <tr><td>AZOMAX 250MG</td><td>8%</td></tr></table>"""
        rows, stats = extract_generic_medicine_rows(table + table)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["name"], "AZOMAX 250MG")
        self.assertEqual(stats["duplicate_tables"], 1)
        self.assertEqual(stats["duplicate_rows_skipped"], 2)

    def test_dedupe_preserves_original_html_when_no_duplicates_exist(self):
        html = "<html><body><p>Keep this markup</p></body></html>"
        cleaned, duplicates = deduplicate_html_tables(html)
        self.assertEqual(cleaned, html)
        self.assertEqual(duplicates, 0)

    def test_rejects_totals_and_code_only_rows(self):
        html = """<table><tr><th>Medicine</th><th>Discount</th></tr>
        <tr><td>Grand Total</td><td>100</td></tr><tr><td>AB123</td><td>10%</td></tr>
        <tr><td>CEFIXIME 200MG</td><td>10%</td></tr></table>"""
        rows, stats = extract_generic_medicine_rows(html)
        self.assertEqual([row["name"] for row in rows], ["CEFIXIME 200MG"])
        self.assertEqual(stats["rows_rejected"], 2)
        self.assertEqual(stats["rejected_reasons"]["row_not_medicine"], 2)

    def test_empty_or_unrelated_html_returns_diagnostics(self):
        rows, stats = extract_generic_medicine_rows("<html><body>No tables</body></html>")
        self.assertEqual(rows, [])
        self.assertEqual(stats["tables_seen"], 0)
        self.assertEqual(stats["rows_extracted"], 0)


    def test_native_supplier_rows_extract_live_input_and_select_values(self):
        html = """<article class="medlist-document">
        <table>
          <tr><th>Product Code</th><th>Medicine Name</th><th>Qty</th>
              <th>Discount</th><th>Trade Price</th></tr>
          <tr>
            <td><input value="DOS-001"></td>
            <td><input value="CALAMOX 625MG TAB"></td>
            <td><input value="10"></td>
            <td><input value="12%"></td>
            <td><input value="250.00"></td>
          </tr>
          <tr>
            <td><input value="DOS-002"></td>
            <td><input value="AZOMAX 250MG TAB"></td>
            <td><input value="5"></td>
            <td><input value="8%"></td>
            <td><input value="180.00"></td>
          </tr>
        </table></article>"""
        rows, stats = extract_generic_medicine_rows(html, include_known_row_classes=True)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["name"], "CALAMOX 625MG TAB")
        self.assertEqual(rows[0]["code"], "DOS-001")
        self.assertEqual(rows[0]["discount"], "12%")
        self.assertEqual(rows[0]["tp"], "250.00")
        self.assertEqual(rows[1]["name"], "AZOMAX 250MG TAB")
        self.assertEqual(rows[1]["discount"], "8%")
        self.assertEqual(stats["rows_extracted"], 2)


if __name__ == "__main__":
    unittest.main()
