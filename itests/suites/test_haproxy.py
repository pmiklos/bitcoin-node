from __future__ import annotations

from itests.framework.test_case import BaseIntegrationTestCase


class HaproxyIntegrationTests(BaseIntegrationTestCase):
    def test_rejects_unknown_host_with_503(self) -> None:
        response = self.http_client.get("/", host_header="unknown.local")
        self.assertEqual(response.status_code, 503)
