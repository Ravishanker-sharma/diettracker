import logging

from google import genai
from google.genai.errors import APIError
import requests

from db import get_setting

log = logging.getLogger(__name__)


def run_ai(session, user_message: str, raise_error: bool = False, user=None) -> str:
    """Call Gemini AI endpoint configured in the settings table."""
    api_key = get_setting(session, "ai_api_key")
    model = get_setting(session, "ai_model", "gemini-3.5-flash")
    prompt_template = get_setting(session, "ai_prompt_template", "You are a nutrition and fitness coach.")

    prompt = prompt_template
    if user:
        metrics = []
        if user.age:
            metrics.append(f"Age: {user.age}")
        if user.weight:
            metrics.append(f"Weight: {user.weight}kg")
        if user.height:
            metrics.append(f"Height: {user.height}ft")
        if metrics:
            prompt += f"\n\nUser Profile - {', '.join(metrics)}"
            
    prompt += f"\n\nMessage from user : {user_message}"

    try:
        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model=model,
            contents=prompt,
        )
        return response.text.strip()
    except Exception as e:
        log.exception("AI call failed")
        if raise_error:
            if isinstance(e, APIError):
                raise Exception(f"Gemini API Error: {e.message}") from e
            if isinstance(e, requests.exceptions.HTTPError) and e.response is not None:
                raise Exception(f"{e} - Details: {e.response.text}") from e
            raise e
        return "Sorry, I couldn't process that right now — but it's saved and you can check back later."
