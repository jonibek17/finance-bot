import os
import logging
from datetime import datetime
from aiogram import Router, F, Bot
from aiogram.types import Message, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State

import db
from services.ai_service import parse_transaction, transcribe_voice
from services.pdf_service import get_localized_category_name

logger = logging.getLogger(__name__)
router = Router()

class TransactionStates(StatesGroup):
    waiting_for_correction = State()

# Synonyms for error and delete commands in multiple languages
ERROR_COMMANDS = {"ошибка", "xato", "error", "/error"}
DELETE_COMMANDS = {"удалить", "o'chirish", "delete", "/delete"}

def format_confirmation_text(amount: float, transaction_type: str, category: str, description: str, lang: str) -> str:
    curr = "сум" if lang == "ru" else ("so'm" if lang == "uz" else "units")
    type_name = "Расход" if transaction_type == "expense" else "Доход"
    if lang == "uz":
        type_name = "Chiqim" if transaction_type == "expense" else "Kirim"
    elif lang == "en":
        type_name = "Expense" if transaction_type == "expense" else "Income"
        
    cat_name = get_localized_category_name(category, transaction_type, lang)
    formatted_amt = f"{amount:,.0f}".replace(",", ".")
    
    if lang == "ru":
        return f"❓ *{description}* – `{formatted_amt}` {curr} ({type_name}: {cat_name}), верно?"
    elif lang == "uz":
        return f"❓ *{description}* – `{formatted_amt}` {curr} ({type_name}: {cat_name}), to'g'rimi?"
    else:
        return f"❓ *{description}* – `{formatted_amt}` {curr} ({type_name}: {cat_name}), correct?"

def get_confirmation_keyboard(lang: str) -> InlineKeyboardMarkup:
    if lang == "ru":
        yes_text, no_text = "✅ Да, верно", "❌ Нет, отменить"
    elif lang == "uz":
        yes_text, no_text = "✅ Ha, to'g'ri", "❌ Yo'q, bekor qilish"
    else:
        yes_text, no_text = "✅ Yes, correct", "❌ No, cancel"
        
    buttons = [
        [
            InlineKeyboardButton(text=yes_text, callback_data="confirm_yes"),
            InlineKeyboardButton(text=no_text, callback_data="confirm_no")
        ]
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)

# Process text or transcribed speech into a transaction
async def process_raw_transaction(message: Message, text: str, user: dict):
    telegram_id = message.from_user.id
    lang = user["language"]
    
    # Parse with AI
    parsed = parse_transaction(text, lang)
    if not parsed or parsed.get("amount") is None:
        fail_msg = {
            "ru": "⚠️ Не удалось распознать сумму или категорию. Попробуйте написать понятнее, например: *«ужин 15000»*.",
            "uz": "⚠️ Summa yoki kategoriyani aniqlab bo'lmadi. Iltimos, aniqroq yozing, masalan: *«kechki ovqat 15000»*.",
            "en": "⚠️ Could not parse amount or category. Please write more clearly, e.g.: *«dinner 15000»*."
        }
        await message.answer(fail_msg[lang], parse_mode="Markdown")
        return
        
    amount = parsed["amount"]
    tx_type = parsed["transaction_type"]
    category = parsed["category"]
    description = parsed["description"]
    
    # Send confirmation prompt
    prompt = format_confirmation_text(amount, tx_type, category, description, lang)
    keyboard = get_confirmation_keyboard(lang)
    
    sent_msg = await message.answer(prompt, reply_markup=keyboard, parse_mode="Markdown")
    
    # Save to pending confirmations in DB
    db.set_pending_confirmation(telegram_id, amount, tx_type, category, description, sent_msg.message_id)

# Handler for Voice Messages
@router.message(F.voice)
async def handle_voice_transaction(message: Message):
    telegram_id = message.from_user.id
    user = db.get_user(telegram_id)
    if not user:
        return
        
    lang = user["language"]
    voice = message.voice
    
    # Check limit (e.g. max 30 seconds for speed and size)
    if voice.duration > 30:
        limit_msg = {
            "ru": "⚠️ Голосовое сообщение слишком длинное. Пожалуйста, отправляйте записи короче 30 секунд.",
            "uz": "⚠️ Ovozli xabar juda uzun. Iltimos, 30 soniyadan qisqa xabarlar yuboring.",
            "en": "⚠️ Voice message is too long. Please send recordings shorter than 30 seconds."
        }
        await message.answer(limit_msg[lang])
        return

    # Download voice file
    temp_file_path = f"voice_{telegram_id}_{datetime.now().strftime('%H%M%S')}.ogg"
    try:
        file = await message.bot.get_file(voice.file_id)
        await message.bot.download_file(file.file_path, temp_file_path)
        
        # Transcribe voice to text
        transcribed_text = await transcribe_voice(temp_file_path)
        
        if not transcribed_text:
            fail_msg = {
                "ru": "⚠️ Не удалось распознать речь в голосовом сообщении. Пожалуйста, запишите еще раз или напишите текстом.",
                "uz": "⚠️ Ovozli xabardagi nutqni aniqlab bo'lmadi. Iltimos, qayta yozib ko'ring yoki matn ko'rinishida yuboring.",
                "en": "⚠️ Could not transcribe the voice message. Please try again or type the text."
            }
            await message.answer(fail_msg[lang])
            return
            
        # Inform user what was transcribed
        trans_info = {
            "ru": f"🎤 *Распознано:* «{transcribed_text}»",
            "uz": f"🎤 *Aniqlandi:* «{transcribed_text}»",
            "en": f"🎤 *Transcribed:* «{transcribed_text}»"
        }
        await message.answer(trans_info[lang], parse_mode="Markdown")
        
        # Process the transcribed text as a transaction
        await process_raw_transaction(message, transcribed_text, user)
        
    except Exception as e:
        logger.error(f"Error handling voice message for user {telegram_id}: {e}", exc_info=True)
        await message.answer("Error processing voice message.")
    finally:
        # Clean up voice file
        if os.path.exists(temp_file_path):
            try:
                os.remove(temp_file_path)
            except Exception:
                pass

# Handler for Text Messages (excluding commands/menu items)
@router.message(F.text)
async def handle_text_transaction(message: Message, state: FSMContext):
    telegram_id = message.from_user.id
    user = db.get_user(telegram_id)
    if not user:
        return
        
    lang = user["language"]
    text = message.text.strip()
    text_lower = text.lower()
    
    # Exclude system menu buttons
    menu_buttons = {
        "📊 получить отчёт", "📊 hisobotni olish", "📊 get report",
        "🌐 сменить язык", "🌐 tilni o'zgartirish", "🌐 change language",
        "⏰ настроить время", "⏰ vaqtni sozlash", "⏰ set schedule"
    }
    if text_lower in menu_buttons:
        return
        
    # Check for Correction command
    if text_lower in ERROR_COMMANDS:
        await handle_error_command(message, state, user)
        return
        
    # Check for Delete command
    if text_lower in DELETE_COMMANDS:
        await handle_delete_command(message, user)
        return

    # Process standard transaction text
    await process_raw_transaction(message, text, user)

# Correction commands handler
async def handle_error_command(message: Message, state: FSMContext, user: dict):
    lang = user["language"]
    last_tx = db.get_last_transaction(user["telegram_id"])
    
    if not last_tx:
        no_tx_msg = {
            "ru": "⚠️ У вас ещё нет сохранённых записей.",
            "uz": "⚠️ Sizda hali saqlangan tranzaksiyalar yo'q.",
            "en": "⚠️ You don't have any saved transactions yet."
        }
        await message.answer(no_tx_msg[lang])
        return
        
    # Show last transaction and ask for correction
    cat_name = get_localized_category_name(last_tx["category"], last_tx["transaction_type"], lang)
    curr = "сум" if lang == "ru" else ("so'm" if lang == "uz" else "units")
    formatted_amt = f"{last_tx['amount']:,.0f}".replace(",", ".")
    
    prompt = {
        "ru": f"Последняя запись: *{last_tx['description']}* – `{formatted_amt}` {curr} ({cat_name}).\n"
              f"Пожалуйста, пришлите верное значение для этой записи.",
        "uz": f"Oxirgi tranzaksiya: *{last_tx['description']}* – `{formatted_amt}` {curr} ({cat_name}).\n"
              f"Iltimos, ushbu tranzaksiya uchun to'g'ri qiymatni yuboring.",
        "en": f"Last transaction: *{last_tx['description']}* – `{formatted_amt}` {curr} ({cat_name}).\n"
              f"Please send the correct value for this entry."
    }
    
    await message.answer(prompt[lang], parse_mode="Markdown")
    await state.update_data(correcting_tx_id=last_tx["id"], lang=lang)
    await state.set_state(TransactionStates.waiting_for_correction)

# Handle text correction
@router.message(TransactionStates.waiting_for_correction)
async def process_transaction_correction(message: Message, state: FSMContext):
    state_data = await state.get_data()
    tx_id = state_data.get("correcting_tx_id")
    lang = state_data.get("lang", "ru")
    
    text = message.text.strip()
    
    # Parse with AI
    parsed = parse_transaction(text, lang)
    if not parsed or parsed.get("amount") is None:
        fail_msg = {
            "ru": "⚠️ Не удалось распознать исправление. Напишите, например: *«ужин 12000»*.",
            "uz": "⚠️ Tuzatishni aniqlab bo'lmadi. Masalan: *«kechki ovqat 12000»* deb yozing.",
            "en": "⚠️ Could not parse the correction. E.g., write: *«dinner 12000»*."
        }
        await message.answer(fail_msg[lang], parse_mode="Markdown")
        return
        
    # Update in DB
    db.update_transaction(
        tx_id, 
        amount=parsed["amount"], 
        category=parsed["category"], 
        description=parsed["description"]
    )
    
    cat_name = get_localized_category_name(parsed["category"], parsed["transaction_type"], lang)
    curr = "сум" if lang == "ru" else ("so'm" if lang == "uz" else "units")
    formatted_amt = f"{parsed['amount']:,.0f}".replace(",", ".")
    
    success_msg = {
        "ru": f"✅ Запись успешно исправлена на: *{parsed['description']}* – `{formatted_amt}` {curr} ({cat_name}).",
        "uz": f"✅ Tranzaksiya muvaffaqiyatli tahrirlandi: *{parsed['description']}* – `{formatted_amt}` {curr} ({cat_name}).",
        "en": f"✅ Transaction successfully updated to: *{parsed['description']}* – `{formatted_amt}` {curr} ({cat_name})."
    }
    
    await message.answer(success_msg[lang], parse_mode="Markdown")
    await state.clear()

# Delete last transaction handler
async def handle_delete_command(message: Message, user: dict):
    lang = user["language"]
    last_tx = db.get_last_transaction(user["telegram_id"])
    
    if not last_tx:
        no_tx_msg = {
            "ru": "⚠️ У вас ещё нет сохранённых записей.",
            "uz": "⚠️ Sizda hali saqlangan tranzaksiyalar yo'q.",
            "en": "⚠️ You don't have any saved transactions yet."
        }
        await message.answer(no_tx_msg[lang])
        return
        
    db.delete_transaction(last_tx["id"])
    
    cat_name = get_localized_category_name(last_tx["category"], last_tx["transaction_type"], lang)
    curr = "сум" if lang == "ru" else ("so'm" if lang == "uz" else "units")
    formatted_amt = f"{last_tx['amount']:,.0f}".replace(",", ".")
    
    deleted_msg = {
        "ru": f"🗑️ Удалена последняя запись: *{last_tx['description']}* – `{formatted_amt}` {curr} ({cat_name}).",
        "uz": f"🗑️ Oxirgi tranzaksiya o'chirildi: *{last_tx['description']}* – `{formatted_amt}` {curr} ({cat_name}).",
        "en": f"🗑️ Deleted last transaction: *{last_tx['description']}* – `{formatted_amt}` {curr} ({cat_name})."
    }
    
    await message.answer(deleted_msg[lang], parse_mode="Markdown")

# Inline Keyboard Callback Handlers (Confirm Yes / No)
@router.callback_query(F.data == "confirm_yes")
async def process_confirm_yes(callback: CallbackQuery):
    telegram_id = callback.from_user.id
    user = db.get_user(telegram_id)
    if not user:
        await callback.answer()
        return
        
    lang = user["language"]
    pending = db.get_pending_confirmation(telegram_id)
    
    if not pending:
        await callback.answer("No pending transaction found.", show_alert=True)
        return
        
    # Save transaction
    db.add_transaction(
        user_id=telegram_id,
        amount=pending["amount"],
        transaction_type=pending["transaction_type"],
        category=pending["category"],
        description=pending["description"]
    )
    
    # Delete pending
    db.delete_pending_confirmation(telegram_id)
    
    # Edit message to confirm success
    cat_name = get_localized_category_name(pending["category"], pending["transaction_type"], lang)
    curr = "сум" if lang == "ru" else ("so'm" if lang == "uz" else "units")
    formatted_amt = f"{pending['amount']:,.0f}".replace(",", ".")
    
    success_text = {
        "ru": f"✅ Запись сохранена: *{pending['description']}* – `{formatted_amt}` {curr} ({cat_name})",
        "uz": f"✅ Tranzaksiya saqlandi: *{pending['description']}* – `{formatted_amt}` {curr} ({cat_name})",
        "en": f"✅ Saved: *{pending['description']}* – `{formatted_amt}` {curr} ({cat_name})"
    }
    
    await callback.message.edit_text(success_text[lang], parse_mode="Markdown")
    await callback.answer()

@router.callback_query(F.data == "confirm_no")
async def process_confirm_no(callback: CallbackQuery):
    telegram_id = callback.from_user.id
    user = db.get_user(telegram_id)
    if not user:
        await callback.answer()
        return
        
    lang = user["language"]
    
    # Delete pending
    db.delete_pending_confirmation(telegram_id)
    
    cancel_text = {
        "ru": "❌ Запись отменена.",
        "uz": "❌ Tranzaksiya bekor qilindi.",
        "en": "❌ Transaction cancelled."
    }
    
    await callback.message.edit_text(cancel_text[lang], parse_mode="Markdown")
    await callback.answer()

# Periodic checking function for pending confirmations (run by APScheduler)
async def check_pending_confirmations(bot: Bot):
    logger.debug("Checking pending confirmations...")
    now = datetime.now()
    pending_list = db.get_all_pending_confirmations()
    
    for pending in pending_list:
        telegram_id = pending["telegram_id"]
        user = db.get_user(telegram_id)
        if not user:
            continue
            
        lang = user["language"]
        last_prompt = datetime.fromisoformat(pending["last_prompt_at"])
        elapsed_seconds = (now - last_prompt).total_seconds()
        
        # 10 minutes (600 seconds)
        if elapsed_seconds >= 600:
            reminder_count = pending["reminder_count"]
            
            if reminder_count < 2:
                # Send reminder
                new_reminder_count = reminder_count + 1
                prompt = format_confirmation_text(
                    pending["amount"], 
                    pending["transaction_type"], 
                    pending["category"], 
                    pending["description"], 
                    lang
                )
                
                reminder_prefix = {
                    "ru": f"⚠️ *Напоминание {new_reminder_count}/2:*\n",
                    "uz": f"⚠️ *Eslatma {new_reminder_count}/2:*\n",
                    "en": f"⚠️ *Reminder {new_reminder_count}/2:*\n"
                }
                
                keyboard = get_confirmation_keyboard(lang)
                
                try:
                    # Clean up old message by removing its keyboard or trying to delete it
                    try:
                        await bot.edit_message_reply_markup(
                            chat_id=telegram_id,
                            message_id=pending["message_id"],
                            reply_markup=None
                        )
                    except Exception:
                        pass
                        
                    sent_msg = await bot.send_message(
                        chat_id=telegram_id,
                        text=reminder_prefix[lang] + prompt,
                        reply_markup=keyboard,
                        parse_mode="Markdown"
                    )
                    
                    # Update pending status in DB
                    db.update_pending_reminder(telegram_id, new_reminder_count, now.isoformat())
                    # Update message_id to the new one
                    db.set_pending_confirmation(
                        telegram_id, 
                        pending["amount"], 
                        pending["transaction_type"], 
                        pending["category"], 
                        pending["description"], 
                        sent_msg.message_id
                    )
                    # We override last_prompt_at and incremented count
                    db.update_pending_reminder(telegram_id, new_reminder_count, now.isoformat())
                    
                except Exception as e:
                    logger.error(f"Failed to send reminder to {telegram_id}: {e}")
            else:
                # 30 minutes expired overall -> Autocommit!
                db.add_transaction(
                    user_id=telegram_id,
                    amount=pending["amount"],
                    transaction_type=pending["transaction_type"],
                    category=pending["category"],
                    description=pending["description"]
                )
                db.delete_pending_confirmation(telegram_id)
                
                cat_name = get_localized_category_name(pending["category"], pending["transaction_type"], lang)
                curr = "сум" if lang == "ru" else ("so'm" if lang == "uz" else "units")
                formatted_amt = f"{pending['amount']:,.0f}".replace(",", ".")
                
                autocommit_msg = {
                    "ru": f"✅ Запись автоматически сохранена: *{pending['description']}* – `{formatted_amt}` {curr} ({cat_name})",
                    "uz": f"✅ Tranzaksiya avtomatik saqlandi: *{pending['description']}* – `{formatted_amt}` {curr} ({cat_name})",
                    "en": f"✅ Transaction automatically saved: *{pending['description']}* – `{formatted_amt}` {curr} ({cat_name})"
                }
                
                try:
                    # Clean up old keyboard
                    try:
                        await bot.edit_message_reply_markup(
                            chat_id=telegram_id,
                            message_id=pending["message_id"],
                            reply_markup=None
                        )
                    except Exception:
                        pass
                        
                    await bot.send_message(
                        chat_id=telegram_id,
                        text=autocommit_msg[lang],
                        parse_mode="Markdown"
                    )
                except Exception as e:
                    logger.error(f"Failed to send autocommit message to {telegram_id}: {e}")
