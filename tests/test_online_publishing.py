import json
import os
import unittest
from unittest.mock import patch

import app as med_app


class _FakeResponse:
    status = 201

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return json.dumps({
            'ok': True,
            'url': 'https://med-list-share.vercel.app/s/AbCdEf0123456789_-',
            'expiresAt': 123456789,
            'ttlSeconds': 172800,
        }).encode('utf-8')


class AutomaticPublishingProxyTests(unittest.TestCase):
    def setUp(self):
        self.client = med_app.app.test_client()
        self.env = patch.dict(os.environ, {
            'MED_LIST_SHARE_SECRET': 'test-secret-value-that-is-at-least-32-chars',
            'MED_LIST_SHARE_API_URL': 'https://publisher.example/api/publish',
        })
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def test_requires_server_secret(self):
        with patch.dict(os.environ, {'MED_LIST_SHARE_SECRET': ''}):
            response = self.client.post(
                '/publish-html',
                data=b'<!doctype html><html></html>',
                content_type='text/html',
            )
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('test-secret', response.get_data(as_text=True))

    def test_requires_share_api_url(self):
        with patch.dict(os.environ, {'MED_LIST_SHARE_API_URL': ''}):
            response = self.client.post(
                '/publish-html',
                data=b'<!doctype html><html></html>',
                content_type='text/html',
            )
        self.assertEqual(response.status_code, 503)

    def test_rejects_non_html(self):
        response = self.client.post(
            '/publish-html',
            data=b'not an html document',
            content_type='text/html',
        )
        self.assertEqual(response.status_code, 400)

    @patch('urllib.request.urlopen')
    def test_forwards_html_using_server_side_bearer_secret(self, urlopen):
        urlopen.return_value = _FakeResponse()
        html = b'<!doctype html><html><head></head><body>Offer list</body></html>'
        response = self.client.post(
            '/publish-html',
            data=html,
            content_type='text/html',
            headers={'X-File-Name': 'SSD MEDICOS.htm'},
        )
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.get_json()['ok'])
        outgoing = urlopen.call_args.args[0]
        self.assertEqual(outgoing.full_url, 'https://publisher.example/api/publish')
        self.assertEqual(outgoing.data, html)
        self.assertEqual(outgoing.get_header('Authorization'), 'Bearer test-secret-value-that-is-at-least-32-chars')
        self.assertEqual(outgoing.get_header('X-file-name'), 'SSD_MEDICOS.htm')


if __name__ == '__main__':
    unittest.main()
