import logging
from aiogram import Router, F
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State

import db
from services.ai_service import parse_schedule
from services.scheduler import schedule_user_report

logger = logging.getLogger(__name__)
router = Router()

class OnboardingStates(StatesGroup):
    waiting_for_schedule = State()

def get_lang_keyboard() -> InlineKeyboardMarkup:
    keyboard = [
        [
            InlineKeyboardButton(text="🇷🇺 Русский", callback_data="lang_ru"),
            InlineKeyboardButton(text="🇺🇿 O'zbekcha", callback_data="lang_uz"),
            InlineKeyboardButton(text="🇬🇧 English", callback_data="lang_en")
        ]
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)

def get_currency_keyboard() -> InlineKeyboardMarkup:
    keyboard = [
        [
            InlineKeyboardButton(text="🇺🇿 UZS (сум)", callback_data="curr_UZS"),
            InlineKeyboardButton(text="🇺🇸 USD ($)", callback_data="curr_USD"),
            InlineKeyboardButton(text="🇷🇺 RUB (₽)", callback_data="curr_RUB")
        ]
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)

HELP_TEXTS = {
    "ru": (
        "🔥 *Добро пожаловать в вашего финансового помощника!*\n\n"
        "Через бота можно:\n\n"
        "• Записывать траты и доходы — текстом или голосом\n"
        "• Получать отчёт за месяц в любой момент\n"
        "• Скачивать отчёт в PDF с графиками\n"
        "• Менять язык и время автоотчёта\n\n"
        "*Команды:*\n"
        "• «ошибка» — исправить последнюю запись\n"
        "• «удалить» — удалить последнюю запись\n"
        "• /report — получить отчёт сейчас\n"
        "• /help — показать это сообщение\n\n"
        "🚀 Просто напишите или наговорите: «_помидоры 27.000_» или «_зарплата 500000_»!"
    ),
    "uz": (
        "🔥 *Moliyaviy yordamchingizga xush kelibsiz!*\n\n"
        "Bot orqali quyidagilarni qilish mumkin:\n\n"
        "• Xarajat va daromadni matn yoki ovoz orqali yozish\n"
        "• Istalgan vaqtda oylik hisobotni olish\n"
        "• Hisobotni grafikalar bilan PDF qilib yuklab olish\n"
        "• Tilni va avtomatik hisobot vaqtini o'zgartirish\n\n"
        "*Buyruqlar:*\n"
        "• «xato» — oxirgi yozuvni tuzatish\n"
        "• «o'chirish» — oxirgi yozuvni o'chirish\n"
        "• /report — hozir hisobot olish\n"
        "• /help — shu xabarni qayta ko'rsatish\n\n"
        "🚀 Shunchaki yozing yoki ayting: «_pomidor 27.000_» yoki «_oylik 500000_»!"
    ),
    "en": (
        "🔥 *Welcome to your finance assistant!*\n\n"
        "With this bot you can:\n\n"
        "• Log expenses and income — via text or voice\n"
        "• Get a monthly report anytime\n"
        "• Download the report as PDF with charts\n"
        "• Change the language and automatic report time\n\n"
        "*Commands:*\n"
        "• «error» — fix the last entry\n"
        "• «delete» — remove the last entry\n"
        "• /report — get a report right now\n"
        "• /help — show this message again\n\n"
        "🚀 Just type or say: «_tomatoes 27.000_» or «_salary 500000_»!"
    ),
}

@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    telegram_id = message.from_user.id
    user = db.get_user(telegram_id)

    if user:
        # User already registered — show the same clean welcome/help message
        lang = user["language"]
        from handlers.reports import get_main_menu
        await message.answer(
            HELP_TEXTS.get(lang, HELP_TEXTS["en"]),
            parse_mode="Markdown",
            reply_markup=get_main_menu(lang)
        )
    else:
        # New user: language selection
        await message.answer(
            "👋 Welcome! Choose your language:\n"
            "👋 Добро пожаловать! Выберите язык:\n"
            "👋 Xush kelibsiz! Tilni tanlang:",
            reply_markup=get_lang_keyboard()
        )

@router.message(Command("help"))
async def cmd_help(message: Message):
    telegram_id = message.from_user.id
    user = db.get_user(telegram_id)
    lang = user["language"] if user else "ru"
    await message.answer(HELP_TEXTS.get(lang, HELP_TEXTS["en"]), parse_mode="Markdown")

@router.callback_query(F.data.startswith("lang_"))
async def process_language(callback: CallbackQuery, state: FSMContext):
    lang = callback.data.split("_")[1]

    # Store language temporarily
    await state.update_data(lang=lang)

    # Step 1: show functionality overview in the chosen language
    await callback.message.edit_text(HELP_TEXTS.get(lang, HELP_TEXTS["en"]), parse_mode="Markdown")

    # Step 2: ask for currency
    currency_prompts = {
        "ru": "В какой валюте вы будете вести учёт?",
        "uz": "Qaysi valyutada hisob yuritasiz?",
        "en": "Which currency will you track?"
    }
    await callback.message.answer(currency_prompts[lang], reply_markup=get_currency_keyboard())
    await callback.answer()

@router.callback_query(F.data.startswith("curr_"))
async def process_currency(callback: CallbackQuery, state: FSMContext):
    telegram_id = callback.from_user.id
    currency = callback.data.split("_")[1]
    state_data = await state.get_data()
    lang = state_data.get("lang", "ru")

    # Save user with language + currency, default schedule for now
    db.create_or_update_user(telegram_id, lang, report_day=1, report_hour=12, currency=currency)
    await state.update_data(lang=lang, currency=currency)

    # Step 3: ask for report schedule
    prompts = {
        "ru": "Пожалуйста, укажите время для автоматической отправки ежемесячного отчёта.\nНапример: *«каждое 12 число в 12 дня»* или *«1 число в 10 утра»*.",
        "uz": "Iltimos, har oylik hisobotni avtomatik yuborish vaqtini kiriting.\nMasalan: *«har oyning 12-kuni soat 12 da»* yoki *«1-kuni soat 10 da»*.",
        "en": "Please specify the date and time for the automatic monthly report.\nFor example: *«every 12th day at 12 PM»* or *«1st day at 10 AM»*.",
    }
    await callback.message.edit_text(prompts[lang], parse_mode="Markdown")

    await state.set_state(OnboardingStates.waiting_for_schedule)
    await callback.answer()

@router.message(OnboardingStates.waiting_for_schedule)
async def process_schedule(message: Message, state: FSMContext):
    telegram_id = message.from_user.id
    state_data = await state.get_data()
    lang = state_data.get("lang", "ru")

    text = message.text
    # Parse day & hour using AI
    day, hour = parse_schedule(text)

    # Update DB
    db.update_user_schedule(telegram_id, day, hour)

    # Schedule inside APScheduler
    schedule_user_report(message.bot, telegram_id, day, hour)

    success_msg = {
        "ru": f"✅ Отлично! Автоматический отчёт будет приходить каждые 30 дней (каждого *{day}-го числа* в *{hour}:00*).\n\n"
              f"Вы полностью готовы к работе! Теперь пишите свои расходы или доходы (текстом или голосовым), например: "
              f"«_купил кофе за 25.000 сум_» или «_получил зп 500000_».",
        "uz": f"✅ Ajoyib! Avtomatik hisobot har 30 kunda (har oyning *{day}-kunida* soat *{hour}:00* da) yuboriladi.\n\n"
              f"Siz to'liq tayyorsiz! Endi daromad yoki xarajatlaringizni yozing (matn yoki ovoz orqali), masalan: "
              f"«_25.000 so'mga kofe sotib oldim_» yoki «_oylik 500000 oldim_».",
        "en": f"✅ Awesome! The automatic report will be sent every 30 days (on day *{day}* of the month at *{hour}:00*).\n\n"
              f"You are all set! Now start writing your expenses or income (via text or voice), for example: "
              f"«_spent 25000 on coffee_» or «_got salary 500000_»."
    }

    from handlers.reports import get_main_menu
    await message.answer(success_msg[lang], parse_mode="Markdown", reply_markup=get_main_menu(lang))
    await state.clear()