import logging
from datetime import datetime, timedelta
import os
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from aiogram import Bot
from aiogram.types import FSInputFile

import db
from services.pdf_service import (
    generate_report_data,
    generate_chart,
    build_pdf_report,
    generate_report_text_summary,
    MONTH_NAMES
)
from services.ai_service import generate_motivational_quote

logger = logging.getLogger(__name__)

# Global scheduler instance
scheduler = AsyncIOScheduler()

async def send_monthly_report(bot: Bot, user_id: int):
    """
    Job that runs automatically to send the monthly financial report to the user.
    Reports the previous calendar month.
    """
    logger.info(f"Running scheduled report for user {user_id}")
    user = db.get_user(user_id)
    if not user:
        logger.warning(f"User {user_id} not found in database for scheduled report.")
        return

    lang = user["language"]
    currency = user.get("currency", "UZS")

    # Calculate previous calendar month
    today = datetime.now()
    # Go back 15 days from the 1st of this month to get to the previous month
    first_of_this_month = today.replace(day=1)
    prev_month_date = first_of_this_month - timedelta(days=5)

    year = prev_month_date.year
    month = prev_month_date.month

    # Generate report data
    data = generate_report_data(user_id, year, month, lang)
    month_name = MONTH_NAMES[lang][month - 1]

    # If there are no transactions, inform the user
    if not data["transactions"]:
        msg = {
            "ru": f"📊 У вас нет записанных транзакций за {month_name} {year} г., поэтому автоматический отчёт не может быть создан.",
            "uz": f"📊 Sizda {month_name} {year} y. uchun yozilgan tranzaksiyalar yo'q, shuning uchun avtomatik hisobotni yaratib bo'lmadi.",
            "en": f"📊 You have no recorded transactions for {month_name} {year}, so the automated report could not be generated."
        }
        try:
            await bot.send_message(user_id, msg[lang])
        except Exception as e:
            logger.error(f"Failed to send empty report notice to {user_id}: {e}")
        return

    # Previous previous month data for comparison
    prev_prev_date = prev_month_date.replace(day=1) - timedelta(days=5)
    prev_month_comparison_data = generate_report_data(user_id, prev_prev_date.year, prev_prev_date.month, lang)

    # Generate chart
    chart_path = f"chart_{user_id}_{year}_{month}.png"
    pdf_path = f"report_{user_id}_{year}_{month}.pdf"

    has_chart = generate_chart(data["category_summary"], lang, chart_path)

    # Generate quote
    quote = generate_motivational_quote(lang)

    # Text summary
    summary_text = generate_report_text_summary(
        data, month_name, year, lang, quote, currency,
        prev_month_data=prev_month_comparison_data if prev_month_comparison_data["transactions"] else None
    )

    try:
        # Build PDF
        build_pdf_report(user_id, year, month, lang, currency, pdf_path, chart_path if has_chart else None)

        # Send text summary and chart (if exists) or PDF
        if has_chart and os.path.exists(chart_path):
            chart_file = FSInputFile(chart_path)
            await bot.send_photo(user_id, photo=chart_file, caption=summary_text[:1024], parse_mode="Markdown")
        else:
            await bot.send_message(user_id, summary_text, parse_mode="Markdown")

        # Send PDF Document
        if os.path.exists(pdf_path):
            pdf_file = FSInputFile(pdf_path)
            await bot.send_document(user_id, document=pdf_file, caption="📄 PDF Report")

    except Exception as e:
        logger.error(f"Error sending scheduled report to {user_id}: {e}", exc_info=True)
    finally:
        # Cleanup temporary files
        if os.path.exists(chart_path):
            try:
                os.remove(chart_path)
            except Exception:
                pass
        if os.path.exists(pdf_path):
            try:
                os.remove(pdf_path)
            except Exception:
                pass

def schedule_user_report(bot: Bot, user_id: int, day: int, hour: int):
    """
    Schedules or reschedules the monthly report for a user.
    """
    job_id = f"report_{user_id}"

    # Remove existing job if it exists
    if scheduler.get_job(job_id):
        scheduler.remove_job(job_id)

    # Schedule cron trigger: runs every month on `day` at `hour:00`
    trigger = CronTrigger(day=day, hour=hour, minute=0)
    scheduler.add_job(
        send_monthly_report,
        trigger=trigger,
        id=job_id,
        args=[bot, user_id],
        replace_existing=True
    )
    logger.info(f"Scheduled report for user {user_id} on day {day} at {hour}:00")

def load_all_schedules(bot: Bot):
    """
    Loads all users from DB and schedules their reports.
    """
    users = db.get_all_users()
    for user in users:
        schedule_user_report(bot, user["telegram_id"], user["report_day"], user["report_hour"])
    logger.info(f"Loaded schedules for {len(users)} users.")

def start_scheduler():
    if not scheduler.running:
        scheduler.start()
        logger.info("Scheduler started.")