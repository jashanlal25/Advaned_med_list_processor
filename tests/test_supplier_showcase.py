"""Regression tests for decoding Anas System SHOWCASE offers safely."""
import base64
import json
import unittest
from email.message import Message
from unittest.mock import patch

from app import _download_vendor_offer
from supplier_showcase import decode_showcase_html


ANAS_URL = "https://anassystem.com/dotnetclients/s/4v61x4fEKBJX9q4f"
SIGNED_ANAS_URL = (
    "https://anas-system.com/clients/view/1688/"
    "01cf5ccce2472a89fb563619de8f4775?expires=1798207703"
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

    def test_signed_anas_link_accepts_complete_showcase_payload_without_closing_html_tag(self):
        # Anas's signed viewer response may be complete but omit the final
        # outer </html>. The decoded medicine tbody remains the authority.
        html = make_viewer(make_showcase(ROWS)).replace('</html>', '').encode()
        fake = FakeConnection(FakeResponse(html))
        with patch("http.client.HTTPSConnection", return_value=fake):
            saved, filename = _download_vendor_offer(SIGNED_ANAS_URL)
        self.assertIn(ROWS.encode(), saved)
        self.assertTrue(filename.startswith("ANAS_"))
        self.assertTrue(filename.endswith(".HTM"))
        self.assertEqual(
            fake.request_args[1],
            "/clients/view/1688/01cf5ccce2472a89fb563619de8f4775?expires=1798207703",
        )

    def test_signed_anas_link_without_decoded_rows_is_rejected_as_no_rows(self):
        html = b'<html><body>OFFER LIST</body>'
        fake = FakeConnection(FakeResponse(html))
        with patch("http.client.HTTPSConnection", return_value=fake):
            with self.assertRaisesRegex(ValueError, "No medicine rows"):
                _download_vendor_offer(SIGNED_ANAS_URL)

    def test_tehseen_rows_still_pass_through_unchanged(self):
        html = b'<html><table><tbody id="myTable"><tr class="item"><td>Drug</td></tr></tbody></table></html>'
        url = "https://tehseentraders.com/offer-upload/index.php?open=u-dcee47f26c576138-skrmedicos-cash-22"
        fake = FakeConnection(FakeResponse(html))
        with patch("http.client.HTTPSConnection", return_value=fake):
            saved, filename = _download_vendor_offer(url)
        self.assertEqual(saved, html)
        self.assertTrue(filename.startswith("TEHSEEN_"))


if __name__ == "__main__":
    unittest.main()
