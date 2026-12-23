"""Tests for safe supplier offer-link fetching into the PWA batch."""
import io
import unittest
from email.message import Message
from unittest.mock import patch

from app import app, _download_vendor_offer


TEHSEEN_URL = 'https://tehseentraders.com/offer-upload/index.php?open=u-dcee47f26c576138-skrmedicos-cash-22'
ANAS_URL = 'https://anassystem.com/dotnetclients/s/4v61x4fEKBJX9q4f'


class FakeResponse:
    def __init__(self, body, status=200, content_type='text/html'):
        self.status = status
        self.headers = Message()
        self.headers['Content-Type'] = content_type
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, _limit=-1):
        return self.body


class FakeConnection:
    def __init__(self, host, timeout=20, response=None):
        self.host = host
        self.timeout = timeout
        self.response = response
        self.request_args = None
        self.closed = False

    def request(self, method, path, headers=None):
        self.request_args = (method, path, headers)

    def getresponse(self):
        return self.response

    def close(self):
        self.closed = True


class VendorLinkImportTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def _fake_fetch(self, url, body):
        connection = FakeConnection(
            'tehseentraders.com' if 'tehseen' in url else 'anassystem.com',
            response=FakeResponse(body),
        )
        return connection

    def test_tehseen_offer_is_downloaded_as_html(self):
        html = b'<html><body><table><tbody id="myTable"><tr class="item"><td>Drug</td></tr></tbody></table></body></html>'
        fake = self._fake_fetch(TEHSEEN_URL, html)
        with patch('http.client.HTTPSConnection', return_value=fake):
            body, filename = _download_vendor_offer(TEHSEEN_URL)
        self.assertEqual(body, html)
        self.assertTrue(filename.startswith('TEHSEEN_'))
        self.assertTrue(filename.endswith('.HTM'))
        self.assertEqual(fake.request_args[0], 'GET')
        self.assertIn('open=u-dcee47f26c576138-skrmedicos-cash-22', fake.request_args[1])
        self.assertTrue(fake.closed)

    def test_anas_offer_is_downloaded_as_html(self):
        html = b'<html><body><table><tbody id="itemsBody"><tr class="item-row"><td>Drug</td></tr></tbody></table></body></html>'
        fake = self._fake_fetch(ANAS_URL, html)
        with patch('http.client.HTTPSConnection', return_value=fake):
            body, filename = _download_vendor_offer(ANAS_URL)
        self.assertEqual(body, html)
        self.assertTrue(filename.startswith('ANAS_'))
        self.assertTrue(filename.endswith('.HTM'))

    def test_rejects_untrusted_hosts_and_malformed_urls_before_network(self):
        bad_urls = [
            'http://tehseentraders.com/offer-upload/index.php?open=u-abcdefgh',
            'https://tehseentraders.com.evil.test/offer-upload/index.php?open=u-abcdefgh',
            'https://user@tehseentraders.com/offer-upload/index.php?open=u-abcdefgh',
            'https://anassystem.com.evil.test/dotnetclients/s/4v61x4fEKBJX9q4f',
            'https://anassystem.com/dotnetclients/s/4v61x4fEKBJX9q4f?next=https://evil.test',
        ]
        with patch('http.client.HTTPSConnection') as connection:
            for url in bad_urls:
                with self.subTest(url=url):
                    with self.assertRaises(ValueError):
                        _download_vendor_offer(url)
            connection.assert_not_called()

    def test_rejects_html_without_expected_offer_rows(self):
        html = b'<html><body><table><tbody id="myTable"><tr><td>Not a medicine row</td></tr></tbody></table></body></html>'
        fake = self._fake_fetch(TEHSEEN_URL, html)
        with patch('http.client.HTTPSConnection', return_value=fake):
            with self.assertRaisesRegex(ValueError, 'No medicine rows'):
                _download_vendor_offer(TEHSEEN_URL)

    def test_pwa_endpoint_returns_downloadable_vendor_html(self):
        html = b'<html><body><table><tbody id="myTable"><tr class="item"><td>Drug</td></tr></tbody></table></body></html>'
        fake = self._fake_fetch(TEHSEEN_URL, html)
        with patch('http.client.HTTPSConnection', return_value=fake):
            response = self.client.post('/fetch-vendor-link', json={'url': TEHSEEN_URL})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, html)
        self.assertEqual(response.mimetype, 'text/html')
        self.assertTrue(response.headers['X-MedList-Filename'].startswith('TEHSEEN_'))
        self.assertEqual(response.headers['Cache-Control'], 'no-store')

    def test_invalid_link_returns_clear_error(self):
        response = self.client.post('/fetch-vendor-link', json={'url': 'https://example.com/offer.htm'})
        self.assertEqual(response.status_code, 400)
        self.assertIn('Only Tehseen Traders and Anas System', response.get_json()['error'])


if __name__ == '__main__':
    unittest.main()
