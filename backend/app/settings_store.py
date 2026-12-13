"""System configuration set by the System Administrator (Module 11 FR11.5)."""
from sqlalchemy.orm import Session

from .models import SystemSetting, now

# key: (default, type, label, help)
DEFINITIONS: dict[str, tuple] = {
    "institute_name": ("IQ School of Finance", "text", "Institute name", "Shown in replies and reports."),
    "whatsapp_auto_reply": (True, "bool", "WhatsApp: AI replies automatically",
                            "When off, every WhatsApp message goes straight to the staff queue."),
    "voice_enabled": (True, "bool", "Voice calls handled by the AI agent", "When off, calls go straight to staff."),
    "escalate_below_confidence": (0.4, "number", "Escalate answers below this confidence",
                                  "WhatsApp answers under this confidence (0 to 1) are passed to staff."),
    "followups_enabled": (True, "bool", "Leads: send automatic WhatsApp follow-ups",
                          "Leads who stop replying get up to 2 follow-ups, then are marked lost."),
    "followup_after_hours": (24, "number", "Leads: first follow-up after (hours of silence)",
                             "Time since the lead's last message before the first follow-up."),
    "second_followup_after_hours": (48, "number", "Leads: second follow-up after (hours)",
                                    "Time after the first follow-up before the second one."),
    "lost_after_hours": (72, "number", "Leads: mark lost after (hours)",
                         "Time after the second follow-up with no reply before the lead is marked lost."),
    "mock_max_violations": (3, "number", "Mock exams: submit automatically after this many integrity warnings",
                            "Leaving the exam tab or full screen, copy/paste, right-click or blocked shortcuts each "
                            "count once. The first is a warning; from the second the attempt is flagged for staff."),
    "mock_flagged_need_accept": (True, "bool", "Mock exams: flagged attempts count only after staff accept them",
                                 "When on, a flagged attempt does not change the chapter's status until a staff "
                                 "member accepts it on the Mock Exams page."),
    "failed_login_alert": (5, "number", "Alert after this many failed sign-ins in 24 hours", "Monitoring alert."),
    "denied_access_alert": (10, "number", "Alert after this many denied actions in 24 hours", "Monitoring alert."),
    "recon_tolerance_pkr": (0, "number", "Reconciliation tolerance (PKR)",
                            "Amount differences up to this value are not flagged."),
    "data_retention_days": (365, "number", "Keep conversation transcripts for (days)", "Data retention policy."),
}


def get(db: Session, key: str):
    row = db.get(SystemSetting, key)
    return row.value.get("v") if row else DEFINITIONS[key][0]


def all_settings(db: Session) -> list[dict]:
    return [{"key": k, "value": get(db, k), "type": t, "label": label, "help": h}
            for k, (_, t, label, h) in DEFINITIONS.items()]


def put(db: Session, key: str, value, actor: str) -> tuple:
    if key not in DEFINITIONS:
        raise ValueError(f"Unknown setting {key}")
    kind = DEFINITIONS[key][1]
    if kind == "bool":
        value = bool(value)
    elif kind == "number":
        value = float(value)
        if value < 0:
            raise ValueError("Value cannot be negative")
        value = int(value) if value.is_integer() else value
    else:
        value = str(value).strip()[:200]
    old = get(db, key)
    row = db.get(SystemSetting, key)
    if not row:
        row = SystemSetting(key=key, value={"v": value})
        db.add(row)
    row.value, row.updated_by, row.updated_at = {"v": value}, actor, now()
    db.commit()
    return old, value
