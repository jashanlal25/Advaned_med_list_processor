"""Regression tests for decoding Anas System SHOWCASE offers safely."""
import base64
import importlib.util
import json
import sys
import types
import unittest
from email.message import Message
from unittest.mock import patch

from flask import Blueprint

# This test exercises the supplier parser only. The test branch does not carry
# the optional APK-download and order-PDF blueprints imported by app.py, so
# provide empty blueprints only when those unrelated modules are absent.
for module_name, export_name in (
    ("android_download", "android_download"),
    ("order_pdf", "order_pdf"),
):
    if importlib.util.find_spec(module_name) is None:
        stub = types.ModuleType(module_name)
        setattr(stub, export_name, Blueprint(export_name, module_name))
        sys.modules[module_name] = stub

from app import _download_vendor_offer, process_htm_content, build_import_diagnostics
from supplier_showcase import decode_showcase_html


ANAS_URL = "https://anassystem.com/dotnetclients/s/4v61x4fEKBJX9q4f"
SIGNED_ANAS_URL = (
    "https://anas-system.com/clients/view/1688/"
    "0123456789abcdef0123456789abcdef?expires=1987654321"
)
TEHSEEN_FIXTURE_URL = (
    "https://tehseentraders.com/offer-upload/index.php?"
    "open=u-testfixture-skrmedicos-cash-23"
)
ROWS = (
    '<tr class="item-row"><td>0041</td><td>ACICON 20MG TAB.</td>'
    '<td></td><td>12%</td><td>10+1</td><td>100</td><td>2</td></tr>'
)


def make_showcase(rows):
    key = [146, 152, 3, 234]
    seed = 246
    digest = 2166136261
    packed = bytearray()
    for j, value in enumerate(rows.encode()):
        byte = value ^ ((key[j % len(key)] + (j % 256) * 31 + seed) & 255)
        packed.append(byte)
        seed = byte
        digest = ((digest ^ value) * 16777619) & 0xffffffff
    encoded = base64.b64encode(packed).decode()
    chunks = [encoded[:len(encoded)//2], encoded[len(encoded)//2:]]
    return (
        '<html><div>List No: 000099</div><table><tbody id="itemsBody"></tbody></table>'
        '<script>var target=document.getElementById("itemsBody");'
        'target.innerHTML=(function(){var a=' + json.dumps(chunks[::-1]) +
        ',b=[1,0],c=' + json.dumps(key) + ",d=246,t='';" +
        'n^((c[j%c.length]+((j%256)*31)+d)&255);'
        + 'if(f!==' + str(digest) + ')throw 0;})()</script></html>'
    )


def make_viewer(inner):
    script = 'let html=' + json.dumps(inner) + ';frame.srcdoc=html;'
    packed = base64.b64encode(bytes(n ^ 37 for n in script.encode())).decode()
    return (
        '<html><iframe id="showcase"></iframe><script>var p=' + json.dumps([packed]) +
        ',m=[0],k=[37];a.charCodeAt(i)^k[i%k.length]</script></html>'
    )


class FakeResponse:
    status = 200

    def __init__(self, body):
        self.body = body
        self.headers = Message()
        self.headers["Content-Type"] = "text/html; charset=utf-8"

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, _limit=-1):
        return self.body


class FakeConnection:
    def __init__(self, response):
        self.response = response
        self.closed = False
        self.request_args = None

    def request(self, method, path, headers=None):
        self.request_args = (method, path, headers)

    def getresponse(self):
        return self.response

    def close(self):
        self.closed = True


class AnasShowcaseImportTests(unittest.TestCase):
    def test_generic_supplier_table_flows_through_existing_processor(self):
        html = """<table><thead><tr><th>Product Code</th><th>Trade Price</th>
        <th>Product Description</th><th>GST</th><th>Bonus Scheme</th><th>Disc %</th></tr></thead>
        <tbody><tr><td>AB-102</td><td>250.00</td><td>AMOXICILLIN 500MG CAPSULE</td>
        <td>18</td><td>10+1</td><td>12%</td></tr></tbody></table>"""
        results = process_htm_content(html, decrease_value=1)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["name"], "Amoxicillin 500Mg Capsule")
        self.assertEqual(results[0]["discount"], "11.00%")
        self.assertEqual(results[0]["code"], "AB-102")
        self.assertEqual(results[0]["tp"], "250.00")
        self.assertEqual(results[0]["bonus"], "10+1")
        diagnostics = build_import_diagnostics(html, results)
        self.assertEqual(diagnostics["tables_seen"], 1)
        self.assertEqual(diagnostics["generic_rows_detected"], 1)
        self.assertEqual(diagnostics["rows_extracted"], 1)

    def test_bonus_only_generic_import_keeps_zero_discount(self):
        html = """<table><tr><th>Medicine</th><th>Trade Price</th><th>Bonus Scheme</th></tr>
        <tr><td>CALAMOX 625MG</td><td>200</td><td>10+1</td></tr></table>"""
        results = process_htm_content(html, decrease_value=1)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["discount"], "0.00%")
        self.assertEqual(results[0]["bonus"], "10+1")

    def test_existing_item_rows_are_not_duplicated_from_repeated_tables(self):
        table = """<table><tr class="item"><td>001</td><td>AMOXICILLIN 500MG</td>
        <td>1</td><td>10%</td><td></td><td>250</td></tr></table>"""
        results = process_htm_content(table + table, decrease_value=1)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["name"], "Amoxicillin 500Mg")

    def test_decodes_legacy_showcase_rows(self):
        decoded = decode_showcase_html(make_showcase(ROWS))
        self.assertIn(ROWS, decoded)
        self.assertIn('id="itemsBody"', decoded)

    def test_decodes_hosted_viewer_containing_showcase(self):
        decoded = decode_showcase_html(make_viewer(make_showcase(ROWS)))
        self.assertIn(ROWS, decoded)

    def test_plain_tehseen_or_html_is_unchanged(self):
        html = '<html><table><tbody id="myTable"><tr class="item"><td>Drug</td></tr></tbody></table></html>'
        self.assertEqual(decode_showcase_html(html), html)

    def test_corrupt_showcase_is_rejected_without_running_javascript(self):
        broken = make_showcase(ROWS).replace("if(f!==", "if(f!==9")
        with self.assertRaisesRegex(ValueError, "Could not decode"):
            decode_showcase_html(broken)

    def test_anassystem_link_returns_decoded_rows_for_existing_process_flow(self):
        html = make_viewer(make_showcase(ROWS)).encode()
        fake = FakeConnection(FakeResponse(html))
        with patch("http.client.HTTPSConnection", return_value=fake):
            saved, filename = _download_vendor_offer(ANAS_URL)
        self.assertIn(ROWS.encode(), saved)
        self.assertTrue(filename.startswith("ANAS_"))
        self.assertTrue(filename.endswith(".HTM"))
        self.assertTrue(fake.closed)

    def test_tehseen_cash_23_link_fixture_passes_through_unchanged(self):
        html = b'<html><table><tbody id="myTable"><tr class="item"><td>Drug</td></tr></tbody></table></html>'
        fake = FakeConnection(FakeResponse(html))
        with patch("http.client.HTTPSConnection", return_value=fake):
            saved, filename = _download_vendor_offer(TEHSEEN_FIXTURE_URL)
        self.assertEqual(saved, html)
        self.assertTrue(filename.startswith("TEHSEEN_"))
        self.assertEqual(
            fake.request_args[1],
            "/offer-upload/index.php?open=u-testfixture-skrmedicos-cash-23",
        )

    def test_new_signed_anas_system_link_fixture_decodes_showcase_rows(self):
        html = make_viewer(make_showcase(ROWS)).encode()
        fake = FakeConnection(FakeResponse(html))
        with patch("http.client.HTTPSConnection", return_value=fake):
            saved, filename = _download_vendor_offer(SIGNED_ANAS_URL)
        self.assertIn(ROWS.encode(), saved)
        self.assertTrue(filename.startswith("ANAS_"))
        self.assertTrue(filename.endswith(".HTM"))
        self.assertEqual(fake.request_args[0], "GET")
        self.assertEqual(
            fake.request_args[1],
            "/clients/view/1688/0123456789abcdef0123456789abcdef?expires=1987654321",
        )
        self.assertTrue(fake.closed)

    def test_anas_offer_with_rows_but_missing_final_html_tag_is_accepted(self):
        html = (
            '<html><body><table><tbody id="itemsBody">'
            + ROWS
            + '</tbody></table></body>'
        ).encode()
        fake = FakeConnection(FakeResponse(html))
        with patch("http.client.HTTPSConnection", return_value=fake):
            saved, filename = _download_vendor_offer(ANAS_URL)
        self.assertEqual(saved, html)
        self.assertTrue(filename.startswith("ANAS_"))
        self.assertTrue(filename.endswith(".HTM"))
        self.assertTrue(fake.closed)


if __name__ == "__main__":
    unittest.main()
