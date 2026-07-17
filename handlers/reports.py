import os
import logging
from datetime import datetime, timedelta
from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton, FSInputFile
from aiogram.fsm.context import FSMContext

import db
from services.pdf_service import (
    generate_report_data,
    generate_chart,
    build_pdf_report,
    generate_report_text_summary,
    MONTH_NAMES
)
from services.ai_service import generate_motivational_quote
from handlers.onboarding import OnboardingStates

logger = logging.getLogger(__name__)
router = Router()

def get_main_menu(lang: str) -> ReplyKeyboardMarkup:
    if lang == "ru":
        keyboard = [
            [KeyboardButton(text="📊 Получить отчёт")],
            [KeyboardButton(text="🌐 Сменить язык"), KeyboardButton(text="⏰ Настроить время")]
        ]
    elif lang == "uz":
        keyboard = [
            [KeyboardButton(text="📊 Hisobotni olish")],
            [KeyboardButton(text="🌐 Tilni o'zgartirish"), KeyboardButton(text="⏰ Vaqtni sozlash")]
        ]
    else:  # en
        keyboard = [
            [KeyboardButton(text="📊 Get Report")],
            [KeyboardButton(text="🌐 Change Language"), KeyboardButton(text="⏰ Set Schedule")]
        ]
    return ReplyKeyboardMarkup(keyboard=keyboard, resize_keyboard=True)

async def trigger_report(message: Message, user_id: int, lang: str, currency: str):
    """Helper to generate and send report"""
    today = datetime.now()
    year = today.year
    month = today.month

    data = generate_report_data(user_id, year, month, lang)
    month_name = MONTH_NAMES[lang][month - 1]

    if not data["transactions"]:
        empty_msg = {
            "ru": f"📊 У вас пока нет транзакций за {month_name} {year} г. Начните вводить расходы/доходы!",
            "uz": f"📊 Sizda hali {month_name} {year} y. uchun tranzaksiyalar yo'q. Daromad/xarajatlarni kiritishni boshlang!",
            "en": f"📊 You don't have any transactions for {month_name} {year} yet. Start entering your expenses/income!"
        }
        await message.answer(empty_msg[lang], reply_markup=get_main_menu(lang))
        return

    # Get previous month for comparison
    first_of_this_month = today.replace(day=1)
    prev_month_date = first_of_this_month - timedelta(days=5)
    prev_month_data = generate_report_data(user_id, prev_month_date.year, prev_month_date.month, lang)

    chart_path = f"chart_{user_id}_{year}_{month}.png"
    pdf_path = f"report_{user_id}_{year}_{month}.pdf"

    has_chart = generate_chart(data["category_summary"], lang, chart_path)
    quote = generate_motivational_quote(lang)

    summary_text = generate_report_text_summary(
        data, month_name, year, lang, quote, currency,
        prev_month_data=prev_month_data if prev_month_data["transactions"] else None
    )

    # Inline PDF download button
    pdf_btn_text = {
        "ru": "📥 Скачать PDF-отчёт",
        "uz": "📥 PDF hisobotni yuklab olish",
        "en": "📥 Download PDF Report"
    }
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=pdf_btn_text[lang], callback_data=f"pdf_{year}_{month}")]
    ])

    try:
        if has_chart and os.path.exists(chart_path):
            chart_file = FSInputFile(chart_path)
            # Caption has 1024 char limit, summary_text should normally fit
            caption_text = summary_text
            if len(summary_text) > 1020:
                caption_text = summary_text[:1000] + "..."
                await message.answer_photo(photo=chart_file, caption=caption_text, parse_mode="Markdown")
                await message.answer(summary_text, parse_mode="Markdown", reply_markup=keyboard)
            else:
                await message.answer_photo(photo=chart_file, caption=caption_text, parse_mode="Markdown", reply_markup=keyboard)
        else:
            await message.answer(summary_text, parse_mode="Markdown", reply_markup=keyboard)

    except Exception as e:
        logger.error(f"Error rendering report for user {user_id}: {e}", exc_info=True)
        await message.answer("An error occurred during report generation. Please try again.")
    finally:
        # We don't delete the pdf yet as the user has to request it via callback.
        # But we can clean up the chart image if it is sent.
        if os.path.exists(chart_path):
            try:
                os.remove(chart_path)
            except Exception:
                pass

@router.message(F.text.in_({"📊 Получить отчёт", "📊 Hisobotni olish", "📊 Get Report"}))
@router.message(Command("report"))
async def cmd_report(message: Message):
    user_id = message.from_user.id
    user = db.get_user(user_id)
    if not user:
        return
    await trigger_report(message, user_id, user["language"], user.get("currency", "UZS"))

@router.callback_query(F.data.startswith("pdf_"))
async def callback_download_pdf(callback: CallbackQuery):
    user_id = callback.from_user.id
    user = db.get_user(user_id)
    if not user:
        await callback.answer()
        return

    lang = user["language"]
    currency = user.get("currency", "UZS")
    _, year_str, month_str = callback.data.split("_")
    year, month = int(year_str), int(month_str)

    pdf_path = f"report_{user_id}_{year}_{month}.pdf"
    chart_path = f"chart_{user_id}_{year}_{month}_pdf.png"

    # Check if we need to regenerate
    data = generate_report_data(user_id, year, month, lang)
    if not data["transactions"]:
        await callback.answer("No transactions found.")
        return

    generate_chart(data["category_summary"], lang, chart_path)
    build_pdf_report(user_id, year, month, lang, currency, pdf_path, chart_path if os.path.exists(chart_path) else None)

    if os.path.exists(pdf_path):
        pdf_file = FSInputFile(pdf_path)
        await callback.message.answer_document(
            document=pdf_file,
            caption=f"📄 report_{year}_{month:02d}.pdf"
        )
        await callback.answer()
    else:
        await callback.answer("Error generating PDF.", show_alert=True)

    # Clean up files
    for path in [pdf_path, chart_path]:
        if os.path.exists(path):
            try:
                os.remove(path)
            except Exception:
                pass

@router.message(F.text.in_({"🌐 Сменить язык", "🌐 Tilni o'zgartirish", "🌐 Change Language"}))
async def cmd_change_lang(message: Message):
    from handlers.onboarding import get_lang_keyboard
    await message.answer(
        "🌐 Choose your language / Выберите язык / Tilni tanlang:",
        reply_markup=get_lang_keyboard()
    )

@router.message(F.text.in_({"⏰ Настроить время", "⏰ Vaqtni sozlash", "⏰ Set Schedule"}))
async def cmd_set_schedule(message: Message, state: FSMContext):
    user_id = message.from_user.id
    user = db.get_user(user_id)
    if not user:
        return

    lang = user["language"]
    prompts = {
        "ru": "Введите желаемое время для отчётов, например: *«каждое 5 число в 18:00»* или *«1 число в 9 утра»*.",
        "uz": "Hisobotlar yuboriladigan vaqtni kiriting, masalan: *«har oyning 5-kuni soat 18:00 da»* yoki *«1-kuni soat 9 da»*.",
        "en": "Enter the preferred time for reports, e.g.: *«every 5th day at 6 PM»* or *«1st day at 9 AM»*."
    }

    await message.answer(prompts[lang], parse_mode="Markdown")
    await state.update_data(lang=lang)
    await state.set_state(OnboardingStates.waiting_for_schedule)