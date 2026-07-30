"""AI provider abstraction with automatic fallback: Gemini -> Groq -> OpenRouter."""
import requests
from .config import Config
from . import console


def call_gemini(prompt: str) -> str:
    from google import genai
    client = genai.Client(api_key=Config.GEMINI_API_KEY)
    response = client.models.generate_content(
        model="gemini-2.0-flash",
        contents=prompt,
    )
    return response.text


def call_groq(prompt: str) -> str:
    from groq import Groq
    client = Groq(api_key=Config.GROQ_API_KEY)
    completion = client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[{"role": "user", "content": prompt}],
    )
    return completion.choices[0].message.content


def call_openrouter(prompt: str) -> str:
    headers = {
        "Authorization": f"Bearer {Config.OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
    }
    data = {
        "model": "anthropic/claude-3.5-sonnet",
        "messages": [{"role": "user", "content": prompt}],
    }
    response = requests.post(
        "https://openrouter.ai/api/v1/chat/completions",
        headers=headers, json=data, timeout=60,
    )
    response.raise_for_status()
    return response.json()["choices"][0]["message"]["content"]


def analyze_with_ai_fallback(prompt: str) -> str:
    providers = []
    if Config.GEMINI_API_KEY:
        providers.append(("Gemini", call_gemini))
    if Config.GROQ_API_KEY:
        providers.append(("Groq", call_groq))
    if Config.OPENROUTER_API_KEY:
        providers.append(("OpenRouter", call_openrouter))

    if not providers:
        raise RuntimeError(
            "No AI provider API keys configured. Set at least one of "
            "GEMINI_API_KEY, GROQ_API_KEY, OPENROUTER_API_KEY in .env"
        )

    last_err = None
    for name, fn in providers:
        try:
            result = fn(prompt)
            console.success(f"{name} responded")
            return result
        except Exception as e:
            console.warn(f"{name} failed: {console.short_error(e)}")
            last_err = e
    raise RuntimeError(f"All AI providers failed. Last error: {console.short_error(last_err)}")
