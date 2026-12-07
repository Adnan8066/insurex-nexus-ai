from django.test import TestCase


class ClaimSubmitCorsTests(TestCase):
    def test_browser_may_send_idempotency_key_when_filing_a_claim(self):
        # The claim form sends Idempotency-Key; without it in the CORS preflight answer the browser
        # blocks the request and the form shows "Could not reach the claims service".
        response = self.client.options(
            '/api/v1/claims/',
            HTTP_ORIGIN='http://localhost:3000',
            HTTP_ACCESS_CONTROL_REQUEST_METHOD='POST',
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS='authorization,content-type,idempotency-key',
        )
        allowed = response.headers.get('access-control-allow-headers', '').lower()
        self.assertIn('idempotency-key', allowed)
        self.assertIn('authorization', allowed)
