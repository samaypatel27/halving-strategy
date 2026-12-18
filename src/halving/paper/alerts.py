"""Error alerts through a chat webhook (Discord's format: {"content": text})."""
import logging

import requests

log = logging.getLogger("halving.paper")


def redact(text, secrets):
    for secret in secrets:
        if secret:
            text = text.replace(secret, "***")
    return text


def send_alert(url, text, *, secrets=(), post=requests.post):
    """Post `text` to the webhook. Never raises: a broken alert must not hide the original error."""
    text = redact(text, secrets)
    if not url:
        log.warning("ALERT_WEBHOOK_URL is not set, so no alert was sent")
        return False
    try:
        r = post(url, json={"content": text[:1900]}, timeout=15)
        r.raise_for_status()
        return True
    except Exception as error:
        log.error("could not send the alert: %s", redact(str(error), (*secrets, url)))
        return False
