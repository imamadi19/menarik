"""Standalone dev server for UPI payment flow.

- Serves index.html at /
- POST /api/checkout  { accessToken, payload, proxy }
- POST /api/upi-qr    { session_id, public_key, billing_details, expected_amount, proxy }
"""

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from chatgpt_checkout import (
    do_checkout_request,
    confirm_and_get_upi_qr,
    is_fingerprint_allowed,
    HAS_REQUESTS,
)

ROOT = Path(__file__).parent
PORT = 5174


class Handler(BaseHTTPRequestHandler):
    server_version = "UPILinkGen/1.0"

    def _send(self, status, body, content_type="application/json"):
        if isinstance(body, str):
            data = body.encode("utf-8")
        else:
            data = body
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header(
            "Access-Control-Allow-Headers",
            "Content-Type, X-Client-Fingerprint",
        )
        self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
        self.end_headers()
        self.wfile.write(data)

    def _client_fp(self) -> str:
        return (self.headers.get("X-Client-Fingerprint") or "").strip()

    def do_OPTIONS(self):
        self._send(204, b"")

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            html_path = ROOT / "index.html"
            if not html_path.exists():
                return self._send(500, json.dumps({"error": "index.html missing"}))
            return self._send(
                200, html_path.read_bytes(), "text/html; charset=utf-8"
            )
        if self.path == "/healthz":
            return self._send(
                200,
                json.dumps({"ok": True, "requests": HAS_REQUESTS}),
            )
        return self._send(404, json.dumps({"error": "not found"}))

    def do_POST(self):
        if self.path == "/api/checkout":
            return self._handle_checkout()
        
        if self.path == "/api/upi-qr":
            return self._handle_upi_qr()

        return self._send(404, json.dumps({"error": "not found"}))

    def _handle_checkout(self):
        if not is_fingerprint_allowed(self._client_fp()):
            return self._send(
                403,
                json.dumps(
                    {
                        "error": "device fingerprint not whitelisted",
                        "hint": "Add this device's hash to the ALLOWED_FINGERPRINTS env var.",
                    }
                ),
            )

        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length else b"{}"
            body = json.loads(raw.decode("utf-8") or "{}")
        except Exception as e:
            return self._send(
                400, json.dumps({"error": f"invalid JSON body: {e}"})
            )

        access_token = (body.get("accessToken") or "").strip()
        payload = body.get("payload")
        proxy = (body.get("proxy") or "").strip()

        if not access_token:
            return self._send(
                400, json.dumps({"error": "accessToken is required"})
            )
        if not isinstance(payload, dict):
            return self._send(
                400, json.dumps({"error": "payload must be an object"})
            )

        try:
            result = do_checkout_request(access_token, payload, proxy)
        except Exception as e:
            return self._send(
                502,
                json.dumps(
                    {
                        "error": f"upstream request failed: {e.__class__.__name__}: {e}",
                        "proxy_used": bool(proxy),
                    }
                ),
            )

        return self._send(200, json.dumps(result))

    def _handle_upi_qr(self):
        if not is_fingerprint_allowed(self._client_fp()):
            return self._send(
                403,
                json.dumps(
                    {
                        "error": "device fingerprint not whitelisted",
                        "hint": "Add this device's hash to the ALLOWED_FINGERPRINTS env var.",
                    }
                ),
            )

        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length else b"{}"
            body = json.loads(raw.decode("utf-8") or "{}")
        except Exception as e:
            return self._send(
                400, json.dumps({"error": f"invalid JSON body: {e}"})
            )

        session_id = (body.get("session_id") or "").strip()
        public_key = (body.get("public_key") or "").strip()
        billing_details = body.get("billing_details") or {}
        expected_amount = str(body.get("expected_amount") or "").strip()
        proxy = (body.get("proxy") or "").strip()
        access_token = (body.get("accessToken") or "").strip()
        processor_entity = (body.get("processor_entity") or "openai_llc").strip()
        cookies = (body.get("cookies") or "").strip()

        if not session_id:
            return self._send(400, json.dumps({"error": "session_id is required"}))
        if not public_key:
            return self._send(400, json.dumps({"error": "public_key is required"}))
        if not isinstance(billing_details, dict):
            return self._send(400, json.dumps({"error": "billing_details must be an object"}))
        if not access_token:
            return self._send(400, json.dumps({"error": "accessToken is required"}))

        try:
            result = confirm_and_get_upi_qr(
                session_id, public_key, billing_details, expected_amount, proxy, access_token, processor_entity, cookies
            )
        except Exception as e:
            return self._send(
                502,
                json.dumps(
                    {
                        "error": f"upstream request failed: {e.__class__.__name__}: {e}",
                        "proxy_used": bool(proxy),
                    }
                ),
            )

        return self._send(200, json.dumps(result))

    def log_message(self, fmt, *args):
        sys.stderr.write(
            "[%s] %s - %s\n"
            % (self.log_date_time_string(), self.address_string(), fmt % args)
        )


def main():
    port = PORT
    if len(sys.argv) > 1:
        try:
            port = int(sys.argv[1])
        except ValueError:
            pass
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"UPI Payment Server running at http://localhost:{port}")
    print(
        f"  requests library: "
        f"{'available' if HAS_REQUESTS else 'not installed (SOCKS proxies disabled)'}"
    )
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
        httpd.shutdown()


if __name__ == "__main__":
    main()
