import logging

import requests

from db import get_setting

log = logging.getLogger(__name__)


def run_ai(session, user_message: str) -> str:
    """Call Gemini AI endpoint configured in the settings table."""
    api_key = get_setting(session, "ai_api_key")
    model = get_setting(session, "ai_model", "gemini-1.5-flash")
    prompt_template = get_setting(session, "ai_prompt_template", "{message}")

    prompt = prompt_template.format(message=user_message)
    api_url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"

    try:
        resp = requests.post(
            api_url,
            headers={"Content-Type": "application/json"},
            json={
                "contents": [
                    {
                        "parts": [{"text": prompt}]
                    }
                ]
            },
            timeout=30,
        )
        resp.raise_for_status()
        data = resp.json()
        return data["candidates"][0]["content"]["parts"][0]["text"].strip()
    except Exception:
        log.exception("AI call failed")
        return "Sorry, I couldn't process that right now — but it's saved and you can check back later."
