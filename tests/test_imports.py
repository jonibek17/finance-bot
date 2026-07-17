import pytest

def test_imports():
    import config
    import db
    import bot
    from services import ai_service, pdf_service, scheduler
    from handlers import onboarding, reports, transactions
    
    assert True
