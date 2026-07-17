import os
from pathlib import Path
from dotenv import load_dotenv

# Load .env file
load_dotenv()

# Base directory of the project
BASE_DIR = Path(__file__).resolve().parent

# API Tokens
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
ADMIN_USER_ID = int(os.getenv("ADMIN_USER_ID", "0"))
# DB Path (defaults to finance_bot.db in the project root)
DB_PATH = os.getenv("DB_PATH", str(BASE_DIR / "finance_bot.db"))

# Logging configurations
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

# Groq LLM Model configuration
GROQ_LLM_MODEL = os.getenv("GROQ_LLM_MODEL", "llama-3.3-70b-versatile")

# Verify critical tokens
if not TELEGRAM_BOT_TOKEN:
    raise ValueError("TELEGRAM_BOT_TOKEN is not set in the environment variables or .env file.")
if not GROQ_API_KEY:
    raise ValueError("GROQ_API_KEY is not set in the environment variables or .env file.")
