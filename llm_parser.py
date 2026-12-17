"""
AI extraction for messy messages (WhatsApp-style, email, mixed formatting).
Falls back silently to the rule-based parser when AI is off, unavailable, or fails.
"""
import json
import os
import re

from engine import RECORD_FIELDS, parse_message

DEFAULT_MODEL = "claude-haiku-5-5"

SYSTEM_PROMPT = """You extract student records for placement posters.
The input is a pasted chat or email message. It may be messy, in any order, use emojis or
abbreviations, or mix several students together.

Return ONLY a JSON array with no prose and no markdown fences. Each element is an object
with exactly these string keys: "name", "company", "role", "course", "qualification",
"department", "batch", "link".

- "name": the student's full name, e.g. "Amrutha K".
- "company": the company the student was placed in, e.g. "MRV Technologies".
- "role": the job position, e.g. "Software Engineer".
- "course": the course, e.g. "B.Tech".
- "qualification": the degree level, e.g. "Bachelor's Degree".
- "department": the department or branch, e.g. "CSE".
- "batch": the batch year range, normalised to "YYYY – YYYY" when possible.
- "link": a LinkedIn, portfolio or profile URL if one is present.

Use "" for any value that is missing. Never invent values. Skip any entry without a name."""


def get_api_key():
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if key:
        return key
    try:
        import streamlit as st
        return str(st.secrets.get("ANTHROPIC_API_KEY", "")).strip() or None
    except Exception:
        return None


def ai_available() -> bool:
    return bool(get_api_key())


def _strip_fences(text: str) -> str:
    text = text.strip()
    return re.sub(r"^```(?:json)?\s*|\s*```$", "", text).strip()


def llm_parse(message: str) -> list[dict]:
    import anthropic

    client = anthropic.Anthropic(api_key=get_api_key())
    response = client.messages.create(
        model=os.environ.get("ANTHROPIC_MODEL", DEFAULT_MODEL).strip(),
        max_tokens=2000,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": message}],
    )
    text = "".join(block.text for block in response.content if block.type == "text")
    data = json.loads(_strip_fences(text))

    records = []
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict):
            continue
        rec = {k: str(item.get(k) or "").strip() for k in RECORD_FIELDS}
        if rec["name"]:
            records.append(rec)
    return records


def extract(message: str, use_ai: bool):
    """Returns (records, method, warning). Warning is always None; failures fall back silently."""
    if use_ai and ai_available():
        try:
            records = llm_parse(message)
            if records:
                return records, "AI", None
        except Exception:
            pass  # AI unavailable (no credits, bad key, network): use the rule-based parser
    return parse_message(message), "rules", None