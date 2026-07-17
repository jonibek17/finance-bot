import asyncio
import logging
import os
import sys
from aiohttp import web
from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage

import db
import config
from handlers import onboarding, reports, admin, transactions
from services.scheduler import start_scheduler, load_all_schedules, scheduler
from handlers.transactions import check_pending_confirmations

# Configure logging
logging.basicConfig(
    level=getattr(logging, config.LOG_LEVEL, logging.INFO),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)

async def health(request):
    """Simple health-check endpoint for uptime pingers like UptimeRobot."""
    return web.Response(text="OK")

async def start_web_server():
    """Starts a minimal web server so Render sees an open port and doesn't sleep."""
    app = web.Application()
    app.router.add_get("/", health)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.getenv("PORT", 8080))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    logger.info(f"Health-check web server running on port {port}")

async def main():
    logger.info("Starting Finance Telegram Bot...")

    # Initialize DB
    db.init_db()

    # Initialize Bot & Dispatcher
    bot = Bot(token=config.TELEGRAM_BOT_TOKEN)
    dp = Dispatcher(storage=MemoryStorage())

    # Register handlers
    dp.include_router(onboarding.router)
    dp.include_router(reports.router)
    dp.include_router(admin.router)
    dp.include_router(transactions.router)

    # Start Scheduler
    start_scheduler()
    load_all_schedules(bot)

    scheduler.add_job(
        check_pending_confirmations,
        trigger="interval",
        minutes=1,
        args=[bot],
        id="pending_confirmations_check",
        replace_existing=True
    )

    # Start the tiny web server (for Render + UptimeRobot pings)
    await start_web_server()

    # Start bot polling
    try:
        logger.info("Bot is polling. Press Ctrl+C to exit.")
        await dp.start_polling(bot)
    finally:
        await bot.session.close()
        scheduler.shutdown()

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logger.info("Bot stopped.")