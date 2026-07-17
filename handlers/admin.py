import logging
from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

import db
import config

logger = logging.getLogger(__name__)
router = Router()

@router.message(Command("stats"))
async def cmd_stats(message: Message):
    if message.from_user.id != config.ADMIN_USER_ID:
        return  # Silently ignore for non-admins

    admin_id = config.ADMIN_USER_ID

    total_users = db.count_users(exclude_id=admin_id)
    today_count = db.count_transactions_today(exclude_id=admin_id)
    month_count = db.count_transactions_this_month(exclude_id=admin_id)

    top_category = db.get_top_category_this_month(exclude_id=admin_id)
    avg_per_user = db.get_avg_transactions_per_user_this_month(exclude_id=admin_id)
    new_users_7d = db.get_new_users_last_7_days(exclude_id=admin_id)

    if top_category:
        cat_key = top_category["category"]
        cat_name = db.CATEGORIES["expenses"].get(cat_key, {}).get("ru", cat_key)
        top_category_line = f"🏷 Топ категория месяца: `{cat_name}` ({top_category['cnt']} записей)"
    else:
        top_category_line = "🏷 Топ категория месяца: нет данных"

    text = (
        f"📈 *Статистика бота* _(без учёта твоих тестовых действий)_\n\n"
        f"👤 Всего пользователей: `{total_users}`\n"
        f"🆕 Новых пользователей за 7 дней: `{new_users_7d}`\n"
        f"🧾 Записей сегодня: `{today_count}`\n"
        f"🧾 Записей за текущий месяц: `{month_count}`\n"
        f"📊 Среднее записей на пользователя (месяц): `{avg_per_user:.1f}`\n"
        f"{top_category_line}"
    )
    await message.answer(text, parse_mode="Markdown")