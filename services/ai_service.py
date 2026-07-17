import json
import logging
from typing import Optional, Tuple, Dict, Any
from groq import Groq
from config import GROQ_API_KEY, GROQ_LLM_MODEL

logger = logging.getLogger(__name__)

# Initialize Groq client
# We initialize it lazily to avoid crash if API key is loaded after import
_groq_client = None

def get_groq_client() -> Groq:
    global _groq_client
    if _groq_client is None:
        if not GROQ_API_KEY:
            raise ValueError("GROQ_API_KEY is not set.")
        _groq_client = Groq(api_key=GROQ_API_KEY)
    return _groq_client

# Fixed categories mapping
ALLOWED_EXPENSES = ["food", "transport", "housing", "health", "clothing", "entertainment", "other"]
ALLOWED_INCOME = ["salary", "other_income"]

def parse_transaction(text: str, user_lang: str = "ru") -> Optional[Dict[str, Any]]:
    """
    Parses a user transaction message in RU, UZ, or EN.
    Returns a dict with keys: amount (float), transaction_type ('expense' | 'income'),
    category (str), description (str).
    """
    client = get_groq_client()
    
    prompt = f"""
You are a financial parsing assistant. The user writes a message about a transaction (income or expense) in Russian, Uzbek, or English.
Analyze the text and extract:
1. "amount": standard positive float (e.g. parse '27.000', '27 000', '27k', '27000 сум' to 27000.0).
2. "transaction_type": "expense" (for spending, cost, payment, etc.) or "income" (for salary, gift, cash-in, profit, etc.).
3. "category": a normalized category name string. It MUST be chosen only from this list:
   - If transaction_type is "expense": "food", "transport", "housing", "health", "clothing", "entertainment", "other"
   - If transaction_type is "income": "salary", "other_income"
4. "description": short item/source description in the user's language (e.g., "Помидоры" for "помидоры 27.000", "Metro" for "метро 15000", "Зарплата" for "salary").

Input Text: "{text}"
User preferred language: {user_lang}

Respond strictly in JSON format. Do not add any text before or after the JSON.
Format:
{{
  "amount": float or null,
  "transaction_type": "expense" | "income",
  "category": "category_name",
  "description": "string"
}}
"""
    try:
        response = client.chat.completions.create(
            model=GROQ_LLM_MODEL,
            messages=[
                {"role": "system", "content": "You are a database entry parser. You only output valid, minified JSON."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.0,
            response_format={"type": "json_object"}
        )
        
        result_content = response.choices[0].message.content
        logger.debug(f"Groq parse response: {result_content}")
        data = json.loads(result_content)
        
        # Validation
        amount = data.get("amount")
        if amount is None:
            return None
            
        try:
            data["amount"] = float(amount)
        except (ValueError, TypeError):
            return None
            
        tx_type = data.get("transaction_type")
        if tx_type not in ["expense", "income"]:
            data["transaction_type"] = "expense"  # fallback
            
        category = data.get("category")
        allowed = ALLOWED_INCOME if data["transaction_type"] == "income" else ALLOWED_EXPENSES
        if category not in allowed:
            data["category"] = "other_income" if data["transaction_type"] == "income" else "other"
            
        if not data.get("description"):
            data["description"] = "Transaction"
            
        return data
        
    except Exception as e:
        logger.error(f"Error calling Groq for transaction parsing: {e}", exc_info=True)
        return None

def parse_schedule(text: str) -> Tuple[int, int]:
    """
    Parses a user input schedule string (e.g. "каждое 12 число в 12 дня", "every 15th at 10:00")
    Returns a tuple (day_of_month, hour_of_day).
    Day must be between 1 and 28 (to prevent scheduling bugs on 29/30/31 of short months).
    Hour must be between 0 and 23.
    Defaults to (1, 12) if parsing fails.
    """
    client = get_groq_client()
    prompt = f"""
You are a scheduling parser assistant. The user writes a sentence indicating when they want to receive a monthly report.
Extract the day of the month and the hour of the day.
- "day": integer between 1 and 28. (If the user asks for 29, 30, 31, round down to 28).
- "hour": integer between 0 and 23.

Input Text: "{text}"

Respond strictly in JSON format. Do not add any text before or after the JSON.
Format:
{{
  "day": int,
  "hour": int
}}
"""
    try:
        response = client.chat.completions.create(
            model=GROQ_LLM_MODEL,
            messages=[
                {"role": "system", "content": "You are a database entry parser. You only output valid, minified JSON."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.0,
            response_format={"type": "json_object"}
        )
        
        result_content = response.choices[0].message.content
        data = json.loads(result_content)
        
        day = int(data.get("day", 1))
        hour = int(data.get("hour", 12))
        
        # Clamp bounds
        day = max(1, min(28, day))
        hour = max(0, min(23, hour))
        
        return day, hour
    except Exception as e:
        logger.error(f"Error parsing schedule string with Groq: {e}", exc_info=True)
        return 1, 12

async def transcribe_voice(file_path: str) -> Optional[str]:
    """
    Transcribes an OGG/Opus voice message file using Groq Whisper.
    """
    client = get_groq_client()
    try:
        # Groq client's audio transcription is synchronous, but we can call it in a thread if needed.
        # For simplicity, we just call it directly.
        with open(file_path, "rb") as file:
            transcription = client.audio.transcriptions.create(
                file=(file_path, file.read()),
                model="whisper-large-v3",
                response_format="json"
            )
        return transcription.text
    except Exception as e:
        logger.error(f"Error transcribing audio with Groq Whisper: {e}", exc_info=True)
        return None

def generate_motivational_quote(lang: str = "ru") -> str:
    """
    Generates a motivational financial quote (2-6 lines) from a famous/successful person
    in the specified language.
    """
    client = get_groq_client()
    prompt = f"""
Generate a short, inspiring, motivational quote (2 to 6 lines) about money, financial wisdom, success, or investing from a famous person (e.g. Warren Buffett, Robert Kiyosaki, Steve Jobs, Seneca, etc.).
The output must be in the language: {lang}.
Include the name of the person at the end of the quote.
Do not output anything else but the quote and the name of the author.
"""
    try:
        response = client.chat.completions.create(
            model=GROQ_LLM_MODEL,
            messages=[
                {"role": "user", "content": prompt}
            ],
            temperature=0.7,
            max_tokens=150
        )
        return response.choices[0].message.content.strip()
    except Exception as e:
        logger.error(f"Error generating quote: {e}", exc_info=True)
        # Fallbacks
        quotes = {
            "ru": "«Правило № 1: Никогда не теряйте деньги. Правило № 2: Никогда не забывайте правило № 1». — Уоррен Баффет",
            "uz": "«1-qoida: Hech qachon pulingizni yo'qotmang. 2-qoida: 1-qoidani hech qachon unutmang». — Uorren Baffet",
            "en": "“Rule No. 1: Never lose money. Rule No. 2: Never forget rule No. 1.” — Warren Buffett"
        }
        return quotes.get(lang, quotes["en"])
