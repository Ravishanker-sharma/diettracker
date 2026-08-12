import logging

import requests

from db import get_setting

log = logging.getLogger(__name__)


def run_ai(session, user_message: str) -> str:
    """Call whatever AI endpoint/model/prompt is configured in the settings table."""
    api_base = get_setting(session, "ai_api_base")
    api_key = get_setting(session, "ai_api_key")
    model = get_setting(session, "ai_model")
    prompt_template = get_setting(session, "ai_prompt_template", "{message}")

    prompt = prompt_template.format(message=user_message)

    try:
        resp = requests.post(
            api_base,
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=30,
        )
        resp.raise_for_status()
        data = resp.json()
        return data["choices"][0]["message"]["content"].strip()
    except Exception:
        log.exception("AI call failed")
        return "Sorry, I couldn't process that right now — but it's saved and you can check back later."
