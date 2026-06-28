"""Core API handlers for standalone UPI payment.

Provides:
- do_checkout_request: Creates the initial checkout session on ChatGPT
- confirm_and_get_upi_qr: Confirms payment as UPI and retrieves QR code
- is_fingerprint_allowed: Client device fingerprint check
"""

import json
import os
import sys
import datetime
import urllib.request
import urllib.error
from urllib.parse import quote, urlencode

CHATGPT_URL = "https://chatgpt.com/backend-api/payments/checkout"

DEFAULT_HEADERS = {
    "Content-Type": "application/json",
    "Accept": "*/*",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/130.0.0.0 Safari/537.36"
    ),
    "Origin": "https://chatgpt.com",
    "Referer": "https://chatgpt.com/",
    "Accept-Language": "en-US,en;q=0.9",
}

try:
    import requests  # type: ignore
    HAS_REQUESTS = True
except ImportError:
    HAS_REQUESTS = False


def normalize_proxy(s: str) -> str:
    """Accept common proxy string formats and return a proper URL."""
    s = (s or "").strip()
    if not s:
        return s
    if "://" in s:
        return s
    if "@" in s:
        return "http://" + s

    parts = s.split(":")
    if len(parts) == 2:
        return "http://" + s
    if len(parts) >= 4:
        host, port, user = parts[0], parts[1], parts[2]
        password = ":".join(parts[3:])
        return "http://{u}:{p}@{h}:{port}".format(
            u=quote(user, safe=""),
            p=quote(password, safe=""),
            h=host,
            port=port,
        )
    return s


def _log_debug(step_name: str, url: str, method: str, req_headers: dict, req_body: any, resp_status: int, resp_body: str):
    log_file = os.path.join(os.path.dirname(__file__), "debug_trace.jsonl")
    
    clean_headers = {}
    if req_headers:
        for k, v in req_headers.items():
            k_lower = k.lower()
            if k_lower == "authorization":
                clean_headers[k] = v[:15] + "..." if len(v) > 15 else "..."
            elif k_lower == "cookie":
                clean_headers[k] = "[obfuscated cookies]"
            else:
                clean_headers[k] = v

    try:
        parsed_body = json.loads(resp_body)
    except Exception:
        parsed_body = resp_body

    log_entry = {
        "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "step": step_name,
        "url": url,
        "method": method,
        "request_headers": clean_headers,
        "request_body": req_body,
        "response_status": resp_status,
        "response_body": parsed_body
    }
    
    try:
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(log_entry, ensure_ascii=False) + "\n")
    except Exception as e:
        sys.stderr.write(f"[DEBUG LOG ERROR] Failed to write to {log_file}: {e}\n")


def _send_http(access_token: str, payload: dict, proxy: str):
    """Low-level POST to the ChatGPT checkout endpoint."""
    headers = dict(DEFAULT_HEADERS)
    headers["Authorization"] = f"Bearer {access_token}"
    body_bytes = json.dumps(payload).encode("utf-8")

    proxy = normalize_proxy(proxy)
    is_socks = proxy.lower().startswith(("socks5://", "socks5h://", "socks4://"))

    status, text = 0, ""
    try:
        if proxy and is_socks:
            if not HAS_REQUESTS:
                raise RuntimeError("SOCKS proxy requires requests[socks] package.")
            proxies = {"http": proxy, "https": proxy}
            resp = requests.post(CHATGPT_URL, data=body_bytes, headers=headers, proxies=proxies, timeout=30)
            status, text = resp.status_code, resp.text
        elif HAS_REQUESTS:
            proxies = {"http": proxy, "https": proxy} if proxy else None
            resp = requests.post(CHATGPT_URL, data=body_bytes, headers=headers, proxies=proxies, timeout=30)
            status, text = resp.status_code, resp.text
        else:
            if proxy:
                handler = urllib.request.ProxyHandler({"http": proxy, "https": proxy})
                opener = urllib.request.build_opener(handler)
            else:
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            req = urllib.request.Request(CHATGPT_URL, data=body_bytes, method="POST", headers=headers)
            with opener.open(req, timeout=30) as resp:
                status, text = resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        status, text = e.code, e.read().decode("utf-8", errors="replace")
    except Exception as e:
        status, text = 599, str(e)

    _log_debug("CHATGPT_CHECKOUT", CHATGPT_URL, "POST", headers, payload, status, text)
    return status, text


def do_checkout_request(access_token: str, payload: dict, proxy: str) -> dict:
    """High-level wrapper for ChatGPT checkout."""
    status, text = _send_http(access_token, payload, proxy)
    try:
        parsed = json.loads(text)
    except Exception:
        parsed = {"raw": text}

    hosted_url = None
    if isinstance(parsed, dict):
        hosted_url = (
            parsed.get("url")
            or parsed.get("stripe_hosted_url")
            or parsed.get("checkout_url")
        )
        if not hosted_url:
            session_id = parsed.get("checkout_session_id")
            entity = parsed.get("processor_entity")
            if session_id and entity:
                hosted_url = f"https://chatgpt.com/checkout/{entity}/{session_id}"

    return {
        "status": status,
        "paymentLink": hosted_url,
        "response": parsed,
        "proxy_used": bool(proxy),
    }


def _send_stripe_http(method: str, url: str, data: dict = None, proxy: str = ""):
    """Generic helper to send requests to Stripe's payment APIs."""
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/130.0.0.0 Safari/537.36"
        ),
        "Accept": "application/json",
        "Origin": "https://js.stripe.com",
        "Referer": "https://js.stripe.com/"
    }

    proxy = normalize_proxy(proxy)
    is_socks = proxy.lower().startswith(("socks5://", "socks5h://", "socks4://"))

    body_bytes = None
    if data is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        body_bytes = urlencode(data).encode("utf-8")

    status, text = 0, ""
    try:
        if proxy and is_socks:
            if not HAS_REQUESTS:
                raise RuntimeError("SOCKS proxy requires requests[socks] package.")
            proxies = {"http": proxy, "https": proxy}
            if method == "POST":
                resp = requests.post(url, data=body_bytes, headers=headers, proxies=proxies, timeout=30)
            else:
                resp = requests.get(url, headers=headers, proxies=proxies, timeout=30)
            status, text = resp.status_code, resp.text
        elif HAS_REQUESTS:
            proxies = {"http": proxy, "https": proxy} if proxy else None
            if method == "POST":
                resp = requests.post(url, data=body_bytes, headers=headers, proxies=proxies, timeout=30)
            else:
                resp = requests.get(url, headers=headers, proxies=proxies, timeout=30)
            status, text = resp.status_code, resp.text
        else:
            if proxy:
                handler = urllib.request.ProxyHandler({"http": proxy, "https": proxy})
                opener = urllib.request.build_opener(handler)
            else:
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            req = urllib.request.Request(url, data=body_bytes, method=method, headers=headers)
            with opener.open(req, timeout=30) as resp:
                status, text = resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        status, text = e.code, e.read().decode("utf-8", errors="replace")
    except Exception as e:
        status, text = 599, str(e)

    # Determine step name based on URL
    step = "STRIPE_REQUEST"
    if "/confirm" in url:
        step = "STRIPE_CONFIRM"
    elif "/payment_pages/" in url:
        step = "STRIPE_RETRIEVE" if method == "GET" else "STRIPE_TAX_UPDATE"

    _log_debug(step, url, method, headers, data, status, text)
    return status, text


def _send_chatgpt_approve(access_token: str, session_id: str, processor_entity: str, proxy: str, cookies: str = ""):
    url = "https://chatgpt.com/backend-api/payments/checkout/approve"
    headers = dict(DEFAULT_HEADERS)
    headers["Authorization"] = f"Bearer {access_token}"
    if cookies:
        headers["Cookie"] = cookies
    body = {"checkout_session_id": session_id, "processor_entity": processor_entity}
    body_bytes = json.dumps(body).encode("utf-8")

    proxy = normalize_proxy(proxy)
    is_socks = proxy.lower().startswith(("socks5://", "socks5h://", "socks4://"))

    status, text = 0, ""
    try:
        if proxy and is_socks:
            if not HAS_REQUESTS:
                raise RuntimeError("SOCKS proxy requires requests[socks] package.")
            proxies = {"http": proxy, "https": proxy}
            resp = requests.post(url, data=body_bytes, headers=headers, proxies=proxies, timeout=30)
            status, text = resp.status_code, resp.text
        elif HAS_REQUESTS:
            proxies = {"http": proxy, "https": proxy} if proxy else None
            resp = requests.post(url, data=body_bytes, headers=headers, proxies=proxies, timeout=30)
            status, text = resp.status_code, resp.text
        else:
            if proxy:
                handler = urllib.request.ProxyHandler({"http": proxy, "https": proxy})
                opener = urllib.request.build_opener(handler)
            else:
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            req = urllib.request.Request(url, data=body_bytes, method="POST", headers=headers)
            with opener.open(req, timeout=30) as resp:
                status, text = resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        status, text = e.code, e.read().decode("utf-8", errors="replace")
    except Exception as e:
        status, text = 599, str(e)

    _log_debug("CHATGPT_SENTINEL_APPROVE", url, "POST", headers, body, status, text)
    return status, text


def confirm_and_get_upi_qr(
    session_id: str,
    public_key: str,
    billing_details: dict,
    expected_amount: str,
    proxy: str,
    access_token: str,
    processor_entity: str,
    cookies: str = ""
) -> dict:
    """Confirms the Stripe Checkout session with UPI details and retrieves the generated QR code."""
    session_params = {
        "elements_session_client[client_betas][0]": "custom_checkout_server_updates_1",
        "elements_session_client[client_betas][1]": "custom_checkout_manual_approval_1",
        "elements_session_client[elements_init_source]": "custom_checkout",
        "elements_session_client[referrer_host]": "chatgpt.com",
        "elements_session_client[session_id]": "elements_session_1V1BYkovyoU",
        "elements_session_client[stripe_js_id]": "d4df9bfb-2951-4d0c-874d-3cdfe9717d87",
        "elements_session_client[locale]": "en",
        "elements_session_client[is_aggregation_expected]": "false",
        "elements_options_client[saved_payment_method][enable_save]": "auto",
        "elements_options_client[saved_payment_method][enable_redisplay]": "auto",
        "key": public_key,
        "_stripe_version": "2025-03-31.basil; checkout_server_update_beta=v1; checkout_manual_approval_preview=v1"
    }

    # Step 1: Update Stripe tax region and billing country to India (IN)
    update_url = f"https://api.stripe.com/v1/payment_pages/{session_id}"
    update_payload = dict(session_params)
    update_payload.update({
        "tax_region[country]": "IN",
        "tax_region[line1]": billing_details.get("line1", "Kachhawa Road"),
        "tax_region[city]": billing_details.get("city", "Varanasi"),
        "tax_region[state]": billing_details.get("state", "Uttar Pradesh"),
        "tax_region[postal_code]": billing_details.get("postal_code", "221313")
    })

    try:
        status, text = _send_stripe_http("POST", update_url, update_payload, proxy)
        if status != 200:
            return {
                "status": status,
                "error": f"Failed to set Stripe tax region to India (IN): {text}",
                "proxy_used": bool(proxy)
            }
        
        parsed = json.loads(text)
        due = parsed.get("total_summary", {}).get("due")
        if due is None:
            due = parsed.get("total")
            
        if due is not None:
            expected_amount = str(due)
        else:
            expected_amount = str(expected_amount or "")
    except Exception as e:
        return {
            "status": 502,
            "error": f"Stripe tax region update transport failure: {e}",
            "proxy_used": bool(proxy)
        }

    if expected_amount == "":
        return {
            "status": 400,
            "error": "Expected amount is missing and could not be resolved from Stripe session update.",
            "proxy_used": bool(proxy)
        }

    confirm_url = f"https://api.stripe.com/v1/payment_pages/{session_id}/confirm"
    
    payload = {
        "payment_method_data[billing_details][name]": billing_details.get("name", "Md Faisal"),
        "payment_method_data[billing_details][email]": billing_details.get("email", "hardyboyfaisal26@gmail.com"),
        "payment_method_data[billing_details][address][line1]": billing_details.get("line1", "Kachhawa Road"),
        "payment_method_data[billing_details][address][city]": billing_details.get("city", "Varanasi"),
        "payment_method_data[billing_details][address][state]": billing_details.get("state", "Uttar Pradesh"),
        "payment_method_data[billing_details][address][postal_code]": billing_details.get("postal_code", "221313"),
        "payment_method_data[billing_details][address][country]": "IN",
        "payment_method_data[type]": "upi",
        "expected_amount": expected_amount,
        "key": public_key,
        "_stripe_version": "2025-03-31.basil; checkout_server_update_beta=v1; checkout_manual_approval_preview=v1"
    }

    try:
        status, text = _send_stripe_http("POST", confirm_url, payload, proxy)
        if status != 200:
            return {
                "status": status,
                "error": f"Confirm payment method failed: {text}",
                "proxy_used": bool(proxy)
            }
    except Exception as e:
        return {
            "status": 502,
            "error": f"Confirm transport failure: {e}",
            "proxy_used": bool(proxy)
        }

    # Step 1.8: Approve session on ChatGPT backend (Sentinel approve)
    try:
        app_status, app_text = _send_chatgpt_approve(access_token, session_id, processor_entity, proxy, cookies)
        print(f"\n=== [DEBUG] ChatGPT Sentinel Approve Response ===", file=sys.stderr)
        print(f"Status: {app_status}", file=sys.stderr)
        print(f"Body: {app_text}", file=sys.stderr)
        print(f"==================================================\n", file=sys.stderr)
        if app_status != 200:
            return {
                "status": app_status,
                "error": f"ChatGPT session Sentinel approval failed: {app_text}",
                "proxy_used": bool(proxy)
            }
    except Exception as e:
        return {
            "status": 502,
            "error": f"ChatGPT Sentinel approval transport failure: {e}",
            "proxy_used": bool(proxy)
        }

    # Step 2: Retrieve session with payment intent next action
    session_params = {
        "elements_session_client[client_betas][0]": "custom_checkout_server_updates_1",
        "elements_session_client[client_betas][1]": "custom_checkout_manual_approval_1",
        "elements_session_client[elements_init_source]": "custom_checkout",
        "elements_session_client[referrer_host]": "chatgpt.com",
        "elements_session_client[session_id]": "elements_session_1V1BYkovyoU",
        "elements_session_client[stripe_js_id]": "d4df9bfb-2951-4d0c-874d-3cdfe9717d87",
        "elements_session_client[locale]": "en",
        "elements_session_client[is_aggregation_expected]": "false",
        "elements_options_client[saved_payment_method][enable_save]": "auto",
        "elements_options_client[saved_payment_method][enable_redisplay]": "auto",
        "key": public_key,
        "_stripe_version": "2025-03-31.basil; checkout_server_update_beta=v1; checkout_manual_approval_preview=v1"
    }
    
    query_string = urlencode(session_params)
    retrieve_url = f"https://api.stripe.com/v1/payment_pages/{session_id}?{query_string}"
    
    parsed = None
    pi = None
    last_error_text = None
    
    import time
    for attempt in range(5):
        try:
            status, text = _send_stripe_http("GET", retrieve_url, None, proxy)
            if status == 200:
                parsed = json.loads(text)
                pi = parsed.get("payment_intent")
                if pi and pi.get("next_action"):
                    break
                else:
                    last_error_text = f"Payment intent exists but has no next action yet (status: {pi.get('status') if pi else 'null'})."
            else:
                last_error_text = f"HTTP {status}: {text}"
        except Exception as e:
            last_error_text = str(e)
            
        time.sleep(1.0)
        
    if not pi:
        print(f"\n=== [DEBUG] Final Stripe Session State ===", file=sys.stderr)
        print(f"PI: None", file=sys.stderr)
        if parsed:
            print(f"Sub attempt state: {parsed.get('submission_attempt', {}).get('state')}", file=sys.stderr)
        print(f"==========================================\n", file=sys.stderr)
        return {
            "status": 200,
            "error": f"Retrieve session failed (payment intent is null). Details: {last_error_text}",
            "response": parsed,
            "proxy_used": bool(proxy)
        }
        
    next_action = pi.get("next_action") or {}
    if next_action.get("type") == "upi_handle_redirect_or_display_qr_code":
        upi_action = next_action.get("upi_handle_redirect_or_display_qr_code") or {}
        qr_code = upi_action.get("qr_code") or {}
        return {
            "status": 200,
            "qr_code": {
                "image_url_png": qr_code.get("image_url_png"),
                "image_url_svg": qr_code.get("image_url_svg"),
                "expires_at": qr_code.get("expires_at"),
                "hosted_instructions_url": upi_action.get("hosted_instructions_url")
            },
            "payment_intent_status": pi.get("status"),
            "proxy_used": bool(proxy)
        }
    else:
        return {
            "status": 200,
            "error": f"No UPI next action found on payment intent. Status: {pi.get('status')}. Details: {last_error_text}",
            "payment_intent_status": pi.get("status"),
            "response": parsed,
            "proxy_used": bool(proxy)
        }


def get_allowed_fingerprints() -> set:
    raw = os.environ.get("ALLOWED_FINGERPRINTS", "").strip()
    if not raw:
        return set()
    return {x.strip().lower() for x in raw.split(",") if x.strip()}


def is_fingerprint_allowed(fingerprint: str) -> bool:
    allowed = get_allowed_fingerprints()
    if not allowed:
        return True
    fp = (fingerprint or "").strip().lower()
    return bool(fp) and fp in allowed
