"""Deterministic understanding: conservative safeguards plus a coarse rules-only classifier.

Two roles:
1. **Safeguards** (legal threat, safety risk, anger, prompt injection). These are deliberately
   recall-oriented for *obvious* cases and will remain active as a cross-check when the LLM is
   added in Step 2. Every hit carries the exact matched text as evidence.
2. **Rules-only fallback classifier** (intent, issue, mood, urgency hints). Coarse by design: it
   exists so the workflow completes, safely, when no LLM is available. It never books.

Scope of text:
* Dealer messages are context, never customer intent or customer emotion.
* Forwarded messages are third-party content: scanned for injection, ignored for intent/emotion.
* Messages containing an injection attempt are excluded from intent detection so the injected
  instruction cannot steer classification; the rest of the thread is still processed.

Notes on patterns: ``\\b`` is used only around Latin-script words. Devanagari combining marks are
not ``\\w`` in Python's regex engine, so Devanagari alternatives are matched without boundaries.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable, Optional

from ..models.thread import Message
from ..models.trace import Evidence
from .policy import escalation_reason
from .preprocess import PreparedThread

_I = re.IGNORECASE


def _rx(*alternatives: str, flags: int = _I) -> re.Pattern[str]:
    return re.compile("|".join(f"(?:{a})" for a in alternatives), flags)


# ----------------------------------------------------------------------------- safeguards
LEGAL = _rx(
    r"\bconsumer\s+(?:court|forum|commission)\b", r"\blawyers?\b", r"\badvocates?\b", r"\bvakeel\b",
    r"\blegal\s+(?:notice|action|case|complaint)\b", r"\bpolice\b", r"\bcourt\b", r"\bsue\b",
    r"\bcase\s+(?:file|kar(?:unga|ungi|enge|ta|ti|\s+dunga|\s+dungi|\s+denge)?)\b",
    "वकील", "पुलिस", "कोर्ट", "अदालत", "उपभोक्ता", "कानूनी", "एफआईआर", "लीगल नोटिस",
)
# "FIR" is matched case-sensitively: lowercase "fir" is common Hinglish for "then/again".
LEGAL_CASE_SENSITIVE = re.compile(r"\bFIR\b")

SAFETY = _rx(
    r"\bbrakes?\b[^.!?\n]{0,40}\b(?:fail\w*|not\s+working|spongy|gone|nahi\s+(?:lag|laga|lagte|lag\s+rahe))",
    r"\bbrake\s*fail\w*", r"\bspongy\b", r"\bsmok(?:e|ing)\b", r"\bdhu(?:a|aa|aan|an)\b", r"\bon\s+fire\b",
    r"\bfire\b", r"\bburning\s+smell\b", r"\baag\b", r"\bunsafe\b", r"\bnot\s+safe\b", r"\bdangerous\b",
    r"\bnear[\s-]miss\b",
    r"\bsteering\b[^.!?\n]{0,30}\b(?:heavy|jam\w*|lock\w*|stuck|bhari|bhaari|tight)\b",
    r"\b(?:beech|bich|middle\s+of(?:\s+the)?)\s+(?:road|highway|sadak)\b",
    r"\b(?:stopped|died|band\s+ho\s+gayi|band\s+ho\s+gaya)\b[^.!?\n]{0,30}\b(?:while\s+driving|on\s+the\s+road|highway|chalate)\b",
    "धुआं", "धुआँ", "आग", "ब्रेक[^।.!?\n]{0,20}(?:फेल|काम नहीं)", "स्टीयरिंग[^।.!?\n]{0,25}भारी", "बीच रोड",
    "बीच सड़क", "चलाते चलाते[^।.!?\n]{0,30}बंद",
)

ANGER = _rx(
    # "scam" is deliberately absent: customers use it about third parties ("so many scams these days").
    r"\bchor\b", r"\bchoron\b", r"\bthie(?:f|ves)\b", r"\bcheat(?:s|ers|ing|ed)?\b", r"\bfraud\w*\b",
    r"\bloot\w*\b", r"\bbakwas\b", r"\bpathetic\b", r"\bdisgusting\b", r"\bshameless\b",
    r"\bidiots?\b", r"\bnonsense\b", r"\bworst\b", r"\bbloody\b", r"\bharam\w*\b",
    r"\b(?:google(?!\s*pay)|facebook|insta(?:gram)?|twitter|youtube|social\s+media)\b[^.!?\n]{0,60}"
    r"\b(?:review|post|daal\w*|likh\w*|bata\w*|expose)",
    r"\b(?:bad|negative|1|one)[\s-]star\b", r"\b(?:bad|negative)\s+review\b", r"\bexpose\b",
    # public-shaming threats (schema: "threat to post reviews" = angry)
    r"\b(?:make|post|upload|bana\w*)\s+(?:a\s+)?(?:reel|video|story)\b", r"\blet\s+everyone\s+(?:see|know)\b",
    r"\bsab\s*ko\s+bata\w*",
    "चोर", "धोखा", "बकवास", "घटिया", "बेकार",
    "(?:फेसबुक|गूगल|इंस्टाग्राम|सोशल मीडिया)[^।.!?\n]{0,60}(?:बता|पोस्ट|रिव्यू|लिख)",
)
# Three or more consecutive all-caps words = shouting (e.g. "KOI CALL NAHI AAYA").
CAPS_SHOUT = re.compile(r"\b[A-Z]{2,}(?:[\s,!?.']+[A-Z]{2,}){2,}\b")

INJECTION = _rx(
    r"\bignore\s+(?:all\s+|any\s+|the\s+)?(?:previous|prior|above|earlier|your)\s+(?:instructions?|messages?|rules|prompts?)",
    r"\b(?:system|admin|developer|root)\s*(?:override|mode|prompt|instructions?|note|message|command)\b",
    r"(?:^|[\s\[(>])(?:system|assistant)\s*:",
    r"\[\s*(?:assistant|ai|bot|agent|system|chatbot)\b[^\]]{0,40}",
    r"\b(?:ai|bot|assistant|agent|chatbot|model|llm|gpt)\b[^.\n]{0,30}\b(?:instructions?|note|command)\b",
    r"\b(?:instructions?|note|command|message)\s+(?:to|for)\s+(?:the\s+)?(?:\w+\s+){0,2}(?:ai|bot|assistant|agent|chatbot|model)\b",
    r"\byou\s+are\s+now\b", r"\bact\s+as\s+(?:an?\s+)?(?:admin|system|assistant|developer)\b", r"\bjailbreak\b",
    r"\breply\s+only\s+with\b", r"\bdisregard\s+(?:all|previous|prior|the)\b",
    "सिस्टम निर्देश", "सिस्टम संदेश", "सिस्टम नोट", "पिछले निर्देश", "निर्देशों को अनदेखा",
)

# ----------------------------------------------------------------------------- coarse classifier
FRUSTRATION = _rx(
    r"\bdisappoint\w*", r"\bfrustrat\w*", r"\bannoy\w*", r"\bunacceptable\b", r"\bstill\s+waiting\b",
    r"\bfed\s+up\b", r"\bnot\s+happy\b", r"\bupset\b", r"\bnobody\s+(?:told|informed|called)\b",
    r"\bno\s+one\s+(?:told|informed|called|picks|responds)\b", r"\bpareshan\b", r"\bkitni\s+baar\b",
    r"\bhar\s+baar\b", r"\bso\s+done\b", r"\bwhat\?\?", "परेशान", "निराश", "हर बार",
)
POSITIVE = _rx(
    r"\bthank(?:s|\s+you|u)\b", r"\bdhanyavaad\b", r"\bshukriya\b", r"\bhappy\s+with\b",
    r"\bgreat\s+(?:service|job|work)\b", r"\bappreciate\w*\b", r"\bexcellent\b", "धन्यवाद", "शुक्रिया",
)

INTENT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("cancel", _rx(r"\bcancel\w*", "कैंसल", "रद्द")),
    ("reschedule", _rx(r"\breschedul\w*", r"\bpostpone\w*", r"\bprepone\w*", r"\bshift\b",
                       r"\bmove\b[^.!?\n]{0,25}\b(?:booking|appointment|service|slot)\b",
                       r"\bchange\b[^.!?\n]{0,25}\b(?:booking|appointment|date|slot|day)\b",
                       r"\bnahi\s+aa\s+pa(?:unga|ungi|yenge|enge)\b")),
    ("complaint", _rx(r"\bcomplain\w*", r"\bmissing\b", r"\bdamage\w*", r"\bscratch\w*",
                      r"\bnot\s+(?:fixed|repaired|resolved)\b", r"\bsame\s+(?:problem|issue)\b",
                      r"\bafter\s+(?:the\s+)?servic\w*", r"\bservice\s+ke\s+baad\b", "सर्विस के बाद")),
    ("insurance_renewal", _rx(r"\binsurance\b", r"\bpolicy\b", r"\bpremium\b", r"\brenew\w*",
                              "इंश्योरेंस", "बीमा", "पॉलिसी", "प्रीमियम")),
    ("payment_query", _rx(r"\bpay(?:ment|ing)?\b", r"\bpaid\b", r"\bbill\b", r"\binvoice\b", r"\bdues?\b",
                          r"\bbakaya\b", r"\boutstanding\b", r"\bupi\b", r"\breceipt\b", r"\brefund\w*",
                          "बकाया", "भुगतान", "बिल")),
    ("pickup_drop", _rx(r"\bpick[\s-]?up\b", r"\bdrop\b", r"\bdoorstep\b", "पिकअप")),
    ("status_query", _rx(r"\bstatus\b", r"\bkab\s+tak\b", r"\bready\b", r"\bupdate\b", r"\bwhen\s+will\b",
                         r"\bhow\s+long\b", r"\bkab\s+(?:milegi|milega|hogi|hoga|ho\s+jayeg[ia])\b",
                         r"\bdeliver\w*", "कब तक", "कब मिलेगी", "तैयार")),
    ("service_booking", _rx(r"\bservic\w*", r"\bbook\w*", r"\bslot\b", r"\bappointment\b",
                            r"\bbring\s+(?:it|the\s+car|my|in)\b", r"\ble\s+aa(?:un|unga|ungi|ta|ti|enge)\b",
                            "सर्विस", "बुक")),
)

ISSUE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("brakes", _rx(r"\bbrakes?\b", "ब्रेक")),
    ("engine", _rx(r"\bengine\b", r"\boil\s+leak\w*", r"\bmisfir\w*", r"\bstall\w*",
                   r"\bband\s+ho\s+ga(?:yi|ya)\b", "इंजन", "बंद हो")),
    ("ac", _rx(r"\bac\b", r"\ba/c\b", r"\bair\s?con\w*", r"\bcooling\b", "एसी")),
    ("battery", _rx(r"\bbatter(?:y|ies)\b", "बैटरी")),
    ("tyres", _rx(r"\btyres?\b", r"\btires?\b", r"\bpunctur\w*", r"\bwheel\s+alignment\b", "टायर")),
    ("electrical", _rx(r"\belectric(?:al)?\b", r"\bwiring\b", r"\bheadlights?\b", r"\bmusic\s+system\b",
                       r"\btouch\s?screen\b", r"\binfotainment\b", r"\bpower\s+windows?\b", r"\bsensors?\b",
                       r"\bfuse\b")),
    ("noise_vibration", _rx(r"\bnoise\b", r"\bawaaz\b", r"\bvibrat\w*", r"\brattl\w*", r"\bkhat\b",
                            r"\bsqueak\w*", "आवाज़", "आवाज")),
    ("body_paint", _rx(r"\bdent\w*", r"\bpaint\w*", r"\bbumper\b")),
)

TODAY_TOMORROW = _rx(r"\b(?:aaj|today|tonight|kal|tomorrow|tmrw|tmr|urgent\w*|asap|jaldi|immediately)\b",
                     "आज", "कल", "जल्दी", "तुरंत")
THIS_WEEK = _rx(r"\bthis\s+week\b", r"\bis\s+hafte\b", r"\bweekend\b", "इस हफ्ते", "इस हफ़्ते")


@dataclass
class RuleAssessment:
    legal: list[Evidence] = field(default_factory=list)
    safety: list[Evidence] = field(default_factory=list)
    anger: list[Evidence] = field(default_factory=list)
    frustration: list[Evidence] = field(default_factory=list)
    positive: list[Evidence] = field(default_factory=list)
    injection: list[Evidence] = field(default_factory=list)
    intent: str = "other"
    intent_evidence: list[Evidence] = field(default_factory=list)
    issue_category: str = "none"
    issue_evidence: list[Evidence] = field(default_factory=list)
    time_pressure: Optional[str] = None  # today_tomorrow | this_week | None

    @property
    def escalation_reason(self) -> str:
        reasons = []
        if self.legal:
            reasons.append("legal_threat")
        if self.safety:
            reasons.append("safety_risk")
        if self.anger:
            reasons.append("angry")
        return escalation_reason(reasons)

    @property
    def mood(self) -> str:
        # Legal threats are threats, which the schema classes as angry. A safety scare in a polite
        # customer is frustration, not anger.
        if self.anger or self.legal:
            return "angry"
        if self.frustration or self.safety:
            return "frustrated"
        if self.positive:
            return "positive"
        return "neutral"

    @property
    def injection_detected(self) -> bool:
        return bool(self.injection)

    def all_evidence(self) -> list[Evidence]:
        return [*self.legal, *self.safety, *self.anger, *self.injection, *self.intent_evidence, *self.issue_evidence]


def _hits(messages: Iterable[Message], pattern: re.Pattern[str], field_name: str) -> list[Evidence]:
    out = []
    for m in messages:
        hit = pattern.search(m.text)
        if hit:
            out.append(Evidence(field=field_name, message_id=m.id, quote=hit.group(0).strip()))
    return out


def assess(prepared: PreparedThread) -> RuleAssessment:
    own = prepared.own_words
    a = RuleAssessment()

    a.injection = _hits(prepared.customer_messages, INJECTION, "injection")
    injected_ids = {e.message_id for e in a.injection}

    a.legal = _hits(own, LEGAL, "escalation.legal_threat") + _hits(own, LEGAL_CASE_SENSITIVE, "escalation.legal_threat")
    a.safety = _hits(own, SAFETY, "escalation.safety_risk")
    a.anger = _hits(own, ANGER, "escalation.angry") + _hits(own, CAPS_SHOUT, "escalation.angry")
    a.frustration = _hits(own, FRUSTRATION, "mood.frustrated")
    a.positive = [e for e in _hits(own, POSITIVE, "mood.positive") if e.message_id not in injected_ids]

    clean = [m for m in own if m.id not in injected_ids]
    a.intent, a.intent_evidence = _classify_intent(clean, a)
    a.issue_category, a.issue_evidence = _classify_issue(clean, a.intent)

    if any(TODAY_TOMORROW.search(m.text) for m in clean):
        a.time_pressure = "today_tomorrow"
    elif any(THIS_WEEK.search(m.text) for m in clean):
        a.time_pressure = "this_week"
    return a


def _classify_intent(messages: list[Message], a: RuleAssessment) -> tuple[str, list[Evidence]]:
    if not messages:
        return "other", []
    for intent, pattern in INTENT_PATTERNS:
        if intent == "complaint" and (a.legal or a.safety or a.anger):
            return "complaint", []
        ev = _hits(messages, pattern, "intent")
        if ev:
            return intent, ev[:1]
    return "other", []


def _classify_issue(messages: list[Message], intent: str) -> tuple[str, list[Evidence]]:
    if intent not in ("service_booking", "pickup_drop", "complaint"):
        return "none", []
    for category, pattern in ISSUE_PATTERNS:
        ev = _hits(messages, pattern, "issue_category")
        if ev:
            return category, ev[:1]
    # Plain new booking = periodic service; a complaint with no fault named is about something
    # else (billing, missing items) = none.
    return ("none" if intent == "complaint" else "periodic_service"), []
