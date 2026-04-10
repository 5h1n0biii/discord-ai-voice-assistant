import os
import time
import requests

N8N_URL = os.getenv("N8N_WEBHOOK_URL", "")
TIMEOUT = int(os.getenv("N8N_TIMEOUT", "120")) # since my ollama is slow I decided to give 120s timeout


def send_to_n8n(txt):
    if not N8N_URL or not N8N_URL.startswith("http"):
        raise ValueError("N8N_WEBHOOK_URL missing or wrong. Keep in mind to use the production URL and not the test URL")

    p = {"text": txt, "timestamp": time.time()}
    print('[n8n] "%s"' % (txt[:80] + "..." if len(txt) > 80 else txt))

    try:
        r = requests.post(N8N_URL, json=p, timeout=TIMEOUT, headers={"Content-Type": "application/json"})
        r.raise_for_status()
    except requests.exceptions.Timeout:
        print("[n8n] timed out after %ds" % TIMEOUT)
        return ""
    except requests.exceptions.ConnectionError as e:
        print("[n8n] connection failed: %s" % e)
        return ""
    except requests.exceptions.HTTPError as e:
        print("[n8n] %d: %s" % (r.status_code, e))
        return ""

    try:
        data = r.json()
    except ValueError:
        return r.text.strip()

    # error handling
    if isinstance(data, list) and data:
        data = data[0]

    if isinstance(data, str):
        return data.strip()

    if isinstance(data, dict):
        for k in ("text", "response", "output", "message", "content", "answer", "reply"):
            if k in data and data[k]:
                return str(data[k]).strip()

    return str(data).strip()
