"""WhatsApp adapter (Module 1). Every WhatsApp message in or out goes through this file.

Today WhatsApp is simulated: staff type messages in the Channel Simulator and replies are only saved.
When IQSF provides the WhatsApp Business number (Meta Cloud API), fill in these .env values and restart:

    WHATSAPP_TOKEN            permanent access token of the Meta app
    WHATSAPP_PHONE_NUMBER_ID  id of the IQSF business number
    WHATSAPP_VERIFY_TOKEN     any secret string; enter the same one in Meta's webhook settings
    WHATSAPP_APP_SECRET       app secret, used to check that webhook calls really come from Meta

and point Meta's webhook to  https://<server>/api/channels/whatsapp/webhook .
Nothing else in EduGreet changes: incoming messages use the same pipeline as the simulator,
and staff replies are sent from here.

Meta rule to remember: a free-form reply is only allowed within 24 hours of the person's last message.
After that, an approved message template is needed (not built yet; the send is logged as failed).
"""
import hashlib
import hmac
import logging
from collections import OrderedDict

import httpx
from sqlalchemy.orm import Session

from ..config import settings
from ..models import IntegrationLog

log = logging.getLogger("edugreet.whatsapp")
_seen: OrderedDict[str, None] = OrderedDict()  # Meta may deliver the same message twice


def live() -> bool:
    """True when real WhatsApp (Meta) is configured; otherwise everything is simulated."""
    return bool(settings.whatsapp_token and settings.whatsapp_phone_number_id)


def mode() -> str:
    return "meta" if live() else "simulated"


def _mask(number: str) -> str:
    return number[:-7] + "****" + number[-3:] if len(number) > 8 else "****"


def _log(db: Session, operation: str, status: str, detail: str):
    db.add(IntegrationLog(operation=operation, status=status, records=1, detail=detail[:500]))


def send(db: Session, to: str, text: str, simulated: bool) -> dict:
    """Sends a text message. Simulated conversations are never sent to a real phone.
    Returns {"status": "simulated" | "sent" | "failed", "detail": ...}. The caller commits."""
    if simulated or not live():
        _log(db, "whatsapp.send", "simulated", f"to {_mask(to)}: shown in the Channel Simulator")
        return {"status": "simulated", "detail": "Shown in the Channel Simulator (no real WhatsApp message sent)"}
    url = f"https://graph.facebook.com/{settings.whatsapp_graph_version}/{settings.whatsapp_phone_number_id}/messages"
    body = {"messaging_product": "whatsapp", "to": to.lstrip("+"), "type": "text",
            "text": {"preview_url": False, "body": text[:4096]}}
    try:
        r = httpx.post(url, json=body, headers={"Authorization": f"Bearer {settings.whatsapp_token}"}, timeout=10)
        if r.status_code >= 400:
            err = r.json().get("error", {}).get("message", r.text[:200]) if r.content else str(r.status_code)
            _log(db, "whatsapp.send", "failed", f"to {_mask(to)}: {err}")
            return {"status": "failed", "detail": err}
        msg_id = (r.json().get("messages") or [{}])[0].get("id")
        _log(db, "whatsapp.send", "success", f"to {_mask(to)}: {msg_id}")
        return {"status": "sent", "detail": msg_id}
    except httpx.HTTPError as e:
        _log(db, "whatsapp.send", "failed", f"to {_mask(to)}: {e}")
        return {"status": "failed", "detail": "WhatsApp could not be reached"}


def signature_ok(raw_body: bytes, header: str | None) -> bool:
    """Checks Meta's X-Hub-Signature-256 header. Without an app secret, webhook calls are refused."""
    if not settings.whatsapp_app_secret or not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(settings.whatsapp_app_secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header[7:])


def parse_webhook(payload: dict) -> list[dict]:
    """Turns Meta's webhook payload into simple messages: {id, from, name, text}.
    Non-text messages (photos, voice notes) get a placeholder text so staff still see them."""
    out = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            names = {c.get("wa_id"): c.get("profile", {}).get("name") for c in value.get("contacts", [])}
            for m in value.get("messages", []):
                mid = m.get("id", "")
                if mid in _seen:
                    continue
                _seen[mid] = None
                if len(_seen) > 2000:
                    _seen.popitem(last=False)
                if m.get("type") == "text":
                    text = m.get("text", {}).get("body", "")
                else:
                    text = f"[{m.get('type', 'unknown')} message: not supported yet]"
                sender = m.get("from", "")
                out.append({"id": mid, "from": "+" + sender.lstrip("+"), "name": names.get(sender), "text": text})
    return out
