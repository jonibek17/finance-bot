import pytest
from unittest.mock import MagicMock

# Set mock API Key before importing
import os
os.environ["GROQ_API_KEY"] = "mock_key"
os.environ["TELEGRAM_BOT_TOKEN"] = "mock_token"

import services.ai_service as ai_service

def test_parse_transaction_success(monkeypatch):
    # Mock Groq client
    mock_client = MagicMock()
    mock_response = MagicMock()
    
    # Mock content of chat completions
    mock_response.choices = [
        MagicMock(message=MagicMock(content='{"amount": 27000.0, "transaction_type": "expense", "category": "food", "description": "Помидоры"}'))
    ]
    mock_client.chat.completions.create.return_value = mock_response
    
    # Patch get_groq_client to return our mock_client
    monkeypatch.setattr(ai_service, "get_groq_client", lambda: mock_client)
    
    result = ai_service.parse_transaction("помидоры 27.000", "ru")
    assert result is not None
    assert result["amount"] == 27000.0
    assert result["transaction_type"] == "expense"
    assert result["category"] == "food"
    assert result["description"] == "Помидоры"

def test_parse_schedule_success(monkeypatch):
    # Mock Groq client
    mock_client = MagicMock()
    mock_response = MagicMock()
    
    # Mock content of chat completions
    mock_response.choices = [
        MagicMock(message=MagicMock(content='{"day": 12, "hour": 14}'))
    ]
    mock_client.chat.completions.create.return_value = mock_response
    
    # Patch get_groq_client to return our mock_client
    monkeypatch.setattr(ai_service, "get_groq_client", lambda: mock_client)
    
    day, hour = ai_service.parse_schedule("каждое 12 число в 2 часа дня")
    assert day == 12
    assert hour == 14

def test_generate_motivational_quote(monkeypatch):
    # Mock Groq client
    mock_client = MagicMock()
    mock_response = MagicMock()
    
    # Mock content
    mock_response.choices = [
        MagicMock(message=MagicMock(content="«Путь в тысячу ли начинается с первого шага» — Лао Цзы"))
    ]
    mock_client.chat.completions.create.return_value = mock_response
    
    # Patch get_groq_client to return our mock_client
    monkeypatch.setattr(ai_service, "get_groq_client", lambda: mock_client)
    
    quote = ai_service.generate_motivational_quote("ru")
    assert "Лао Цзы" in quote
