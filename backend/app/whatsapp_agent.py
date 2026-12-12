"""The WhatsApp assistant (Modules 1 and 2). One pipeline for every incoming message,
whether it was typed in the Channel Simulator or arrives from Meta's webhook:

  1. Normalise the message into one format                          (M1 FE-9)
  2. Identify the sender: student, applicant, lead, or new -> lead  (M4)
  3. Read the last 10 messages of the conversation (memory)
  4. Detect intent and route to the right module                    (M2 FE-2)
  5. Validate the action against permissions                        (M2 FE-5, M7 FE-8)
  6. Answer from the knowledge base, or escalate to staff with context (M2 FE-7)
     Low-confidence answers also become knowledge gaps for staff review (M6)
  7. Send the reply through the WhatsApp adapter (simulated until Meta is connected)
"""
import re
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import lifecycle, llm, settings_store
from .audit import audit
from .contacts import ensure_record, normalize_phone, with_course_codes
from .conversations import add_message, open_conversation
from .integrations import whatsapp
from .models import ConversationMessage, Escalation, KnowledgeGap
from .retrieval import engine as rag

HISTORY_MESSAGES = 10  # same memory as the Exam Assistant

INTENTS = {
    "general_info": "Questions about IQSF, courses, fees, instructors, prerequisites, contact, policies",
    "personal_data": "Questions about the sender's own record: my fee status, my result, my enrolment, my payment",
    "exam_study": "A subject or exam study question, for example about an accounting standard or audit concept",
    "human_request": "The sender asks to talk to a person, complains, or the message is unclear",
}
ROUTE = {"general_info": "answer_from_kb", "personal_data": "verify_identity_then_lookup",
         "exam_study": "redirect_to_portal", "human_request": "escalate_to_staff"}
# Which routes a message from an unverified WhatsApp sender may trigger
ALLOWED_UNVERIFIED = {"answer_from_kb", "redirect_to_portal", "escalate_to_staff"}

RULES = [
    ("human_request", r"\b(human|person|staff|agent|call me|complain|complaint)\b"),
    ("personal_data", r"\b(my|mine)\b.*\b(fee|fees|payment|paid|dues|result|enrol+ment|status|challan|record)\b"),
    ("exam_study", r"\b(ias|ifrs|isa)\s?\d+|\b(explain|define|calculate|difference between)\b"),
]
KIND_LABEL = {"student": "IQSF student", "applicant": "applicant", "lead": "lead"}


def department(intent: str, kind: str) -> str:
    """Students' general questions go to Student Support; everyone else's to Admissions."""
    if intent == "personal_data":
        return "Accounts"
    if intent == "exam_study":
        return "Academics"
    return "Student Support" if kind == "student" else "Admissions"


def history_text(db: Session, conv_id: int) -> tuple[str, int]:
    """The last 10 messages of a conversation, oldest first, and how many there are."""
    msgs = db.scalars(select(ConversationMessage).where(ConversationMessage.conversation_id == conv_id,
                                                        ConversationMessage.sender != "system")
                      .order_by(ConversationMessage.id.desc()).limit(HISTORY_MESSAGES)).all()
    who = {"user": "Sender", "ai": "IQSF assistant", "staff": "IQSF staff"}
    return "\n".join(f"{who.get(m.sender, m.sender)}: {m.text[:1000]}" for m in reversed(msgs)), len(msgs)


def detect_intent(text: str, history: str = "") -> tuple[str, str]:
    for intent, pattern in RULES:
        if re.search(pattern, text, re.I):
            return intent, "rule"
    if llm.online():
        convo = f"Conversation so far (for context):\n{history}\n\n" if history else ""
        try:
            out = llm.generate_json(
                "Classify the LATEST WhatsApp message to IQ School of Finance into one intent. "
                "A short follow-up (for example 'and the fee?') has the intent of what it follows up on.\n"
                + "\n".join(f"- {k}: {v}" for k, v in INTENTS.items())
                + f'\nReturn JSON {{"intent": "..."}}.\n\n{convo}LATEST MESSAGE: {text}', temperature=0.0)
            if out.get("intent") in INTENTS:
                return out["intent"], "llm"
        except llm.LLMUnavailable:
            pass
    return "general_info", "default"


def standalone(text: str, history: str) -> str:
    """'and the fee for that one?' -> 'What is the fee for CAF-08?' using the conversation."""
    if not history or not llm.online():
        return text
    try:
        out = llm.generate_json(
            "Someone is chatting with IQ School of Finance on WhatsApp. Rewrite their LATEST message as one "
            "stand-alone question that makes sense without the conversation (resolve 'it', 'that one', 'the "
            "same course'). Keep their own words and numbers. If it is already stand-alone, return it unchanged. "
            f'Return JSON {{"question": "..."}}.\n\nCONVERSATION:\n{history}\n\nLATEST MESSAGE: {text}',
            temperature=0.0)
        return str(out.get("question") or "").strip() or text
    except llm.LLMUnavailable:
        return text


def _open_escalation(db: Session, conv_id: int) -> Escalation | None:
    for e in db.scalars(select(Escalation).where(Escalation.channel == "whatsapp", Escalation.status != "resolved")
                        .order_by(Escalation.id.desc())):
        if (e.context or {}).get("conversation_id") == conv_id:
            return e
    return None


def handle_incoming(db: Session, phone: str, text: str, name: str | None = None, simulated: bool = True) -> dict:
    number = normalize_phone(phone)
    text = text.strip()
    normalized = {"channel": "whatsapp", "contact": number, "text": text, "simulated": simulated,
                  "received_at": datetime.now(timezone.utc).isoformat(), "identity_verified": False}
    steps = [f"Normalised WhatsApp message from {number}"]

    # 2. Who is this?
    contact, created = ensure_record(db, number, text, name)
    rec = contact.record
    if created:
        what = f", interested in {rec.course_interest}" if rec.course_interest else ""
        steps.append(f"New number: created lead #{rec.id}{what}")
    else:
        sid = f" ({rec.iqsf_student_id})" if rec.iqsf_student_id else ""
        steps.append(f"Matched by phone number to {KIND_LABEL.get(contact.kind, contact.kind)} {rec.name}{sid}; "
                     "identity not verified")
    first = None if rec.name.startswith("WhatsApp ") else rec.name.split()[0]
    hello = f"Hi {first}, " if first else ""

    # 3. Conversation and memory
    conv = open_conversation(db, "whatsapp", number, department("general_info", contact.kind), text[:120],
                             record=rec, simulated=simulated)
    db.flush()
    history, remembered = history_text(db, conv.id)
    add_message(db, conv, "user", text, name)
    if history:
        steps.append(f"Remembered the last {remembered} message(s) of this conversation")
    steps += lifecycle.on_inbound(db, rec, text, history)

    def finish(reply, intent, route, reason=None, result=None, gap_question=None):
        escalation_id = None
        if reply:
            add_message(db, conv, "ai", reply)
        if reason:
            esc = _open_escalation(db, conv.id)
            if esc:
                esc.context = {**(esc.context or {}), "more": [*(esc.context or {}).get("more", []), text][-10:]}
                if esc.status == "in_progress":
                    esc.status = "open"  # the person wrote again: back to "waiting for staff"
                steps.append(f"Added to the open escalation #{esc.id}")
            else:
                ctx = {"intent": intent, "steps": steps, "conversation_id": conv.id, "contact_kind": contact.kind,
                       "record_id": rec.id}
                if gap_question:
                    gap_id = (result or {}).get("gap_id")
                    if not gap_id:  # low confidence by the escalation threshold: still a gap for staff to fix
                        gap = KnowledgeGap(store="kb", question=gap_question, channel=rag_channel,
                                           confidence=(result or {}).get("confidence", 0.0))
                        db.add(gap)
                        db.flush()
                        gap_id = gap.id
                    ctx["gap_id"] = gap_id
                    steps.append(f"Logged as knowledge gap #{gap_id} for staff review")
                esc = Escalation(channel="whatsapp", contact=number, reason=reason, message=text, context=ctx)
                db.add(esc)
                db.flush()
                add_message(db, conv, "system", f"Escalated to staff: {reason}.")
                steps.append(f"Escalated to staff queue (#{esc.id})")
            conv.status = "escalated" if conv.status != "staff" else conv.status
            escalation_id = esc.id
        delivery = whatsapp.send(db, number, reply, simulated) if reply else None
        if delivery:
            steps.append("Reply shown in the simulator" if delivery["status"] == "simulated"
                         else f"Reply sent on WhatsApp ({delivery['status']})")
        db.commit()
        audit(db, None, "agent_action", route, "allowed", {"intent": intent, "contact": number},
              actor_name=f"agent:{number}")
        return {"conversation_id": conv.id, "normalized": normalized, "intent": intent, "route": route,
                "steps": steps, "reply": reply, "escalation_id": escalation_id, "kb_result": result,
                "contact": {**contact.out(), "created": created}, "delivery": delivery}

    rag_channel = "whatsapp_sim" if simulated else "whatsapp"

    # Staff are already talking to this person: the assistant stays quiet
    if conv.status == "staff":
        steps.append("Staff are handling this conversation, so the AI does not reply")
        return finish(None, "staff_conversation", "forward_to_staff", reason="New message in a staff conversation")

    # 4. Intent and route
    intent, method = detect_intent(text, history)
    route = ROUTE[intent]
    if not history:
        conv.department = department(intent, contact.kind)
    steps += [f"Intent: {intent} (by {method})", f"Proposed action: {route}"]

    # 5. Permissions: personal data needs identity verification first (M7 FE-4, FE-8)
    if route not in ALLOWED_UNVERIFIED:
        audit(db, None, "agent_action", route, "denied", {"reason": "identity not verified", "contact": number},
              actor_name=f"agent:{number}")
        steps.append("Action blocked: sender identity is not verified")
        reply = (f"{hello}to protect your information, I need to verify your identity before sharing personal "
                 "details. Identity verification by one-time code is coming in the next phase, so I have passed "
                 "your request to IQSF staff, who will reply here.")
        who = f" from {KIND_LABEL[contact.kind]} {rec.name}" if contact.kind in KIND_LABEL and not created else ""
        return finish(reply, intent, "escalate_to_staff", f"Personal data request{who} (identity verification pending)")

    if route == "redirect_to_portal":
        if contact.kind == "student":
            reply = (f"{hello}for subject and exam questions, please use the Exam Assistant on the EduGreet student "
                     "portal. Sign in with your IQSF student ID to get answers from your course material, practice "
                     "questions and your study plan.")
        else:
            reply = ("Subject and exam help is part of the EduGreet student portal for enrolled IQSF students. "
                     "If you would like to join a course, ask me about our courses, fees or how to enrol.")
        return finish(reply, intent, route)

    if route == "escalate_to_staff":
        return finish(f"{hello}I have passed your message to IQSF staff. Someone will reply to you here.",
                      intent, route, "Sender asked for a person")

    if not settings_store.get(db, "whatsapp_auto_reply"):
        return finish("Thank you for your message. I have passed it to IQSF staff, who will reply here.",
                      intent, "escalate_to_staff", "AI auto-reply is switched off")

    # 6. Answer from the knowledge base, with the conversation as context
    question = with_course_codes(standalone(text, history))
    if question != text:
        steps.append(f"Follow-up understood as: “{question}”")
    result = rag.answer(db, "kb", question, channel=rag_channel, user=None,
                        store_label="IQSF institutional information", audience="WhatsApp enquiry",
                        history=history or None)
    steps.append(f"Knowledge base answer, confidence {result['confidence']} ({result['level']})")
    low = result["level"] == "low" or result["confidence"] < settings_store.get(db, "escalate_below_confidence")
    if low:
        reply = (f"{hello}I could not find a reliable answer to that. I have passed your question to IQSF staff, "
                 "who will reply here.")
        return finish(reply, intent, route, "Low-confidence answer", result, gap_question=question)
    return finish(result["answer"], intent, route, result=result)
