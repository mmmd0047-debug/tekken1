#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import sqlite3
import time
import random
import asyncio
import asyncpg
import os
import logging
import uvicorn
from datetime import datetime
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response
from starlette.routing import Route

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton
from telegram.ext import ApplicationBuilder, CommandHandler, CallbackQueryHandler, MessageHandler, ContextTypes, filters

# Enable logging
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

# ================= CONFIG =================
TOKEN = "8051858289:AAGAOz82cseWKxy1bASFgMS9qSWcQpZ0yP4"
ADMIN_ID = 6399112355
ATTACK_COOLDOWN = 30  # 30 ثانیه کول‌داون

# ================= RENDER CONFIG =================
URL = os.environ.get("RENDER_EXTERNAL_URL")  # Render URL
PORT = int(os.environ.get("PORT", 8000))

# ================= DATABASE CONFIG =================
DATABASE_URL = os.environ.get('DATABASE_URL')

# تشخیص نوع دیتابیس و محیط
USE_POSTGRESQL = DATABASE_URL and (DATABASE_URL.startswith('postgresql://') or DATABASE_URL.startswith('postgres://'))

# بررسی محیط اجرا
IS_RENDER = os.environ.get('RENDER') is not None
IS_LOCAL = not IS_RENDER

if USE_POSTGRESQL:
    if IS_LOCAL:
        print("⚠️ PostgreSQL در محیط محلی - تبدیل به SQLite")
        USE_POSTGRESQL = False
        print("📁 استفاده از SQLite محلی")
    else:
        print("🐘 استفاده از PostgreSQL")
        # تبدیل postgres:// به postgresql:// اگر لازم باشد
        if DATABASE_URL.startswith('postgres://'):
            DATABASE_URL = DATABASE_URL.replace('postgres://', 'postgresql://', 1)
else:
    print("📁 استفاده از SQLite محلی")

# ================= PERFORMANCE CONFIG =================
MAX_CONCURRENT_USERS = 100  # حداکثر 100 کاربر همزمان
DATABASE_TIMEOUT = 1  # 1 ثانیه timeout
RESPONSE_TIMEOUT = 0.5  # 0.5 ثانیه برای پاسخ

# ================= DATABASE POOL =================
db_pool = None

async def init_db_pool():
    """Initialize database connection pool"""
    global db_pool
    if USE_POSTGRESQL and not db_pool:
        try:
            db_pool = await asyncpg.create_pool(
                DATABASE_URL,
                min_size=1,
                max_size=5,
                command_timeout=DATABASE_TIMEOUT
            )
            print("✅ PostgreSQL pool initialized")
        except Exception as e:
            print(f"❌ PostgreSQL pool error: {e}")
            return False
    return True

async def close_db_pool():
    """Close database connection pool"""
    global db_pool
    if db_pool:
        await db_pool.close()
        print("🔒 PostgreSQL pool closed")

# ================= DATABASE FUNCTIONS =================
async def execute_query(query, params=None, fetch=False, commit=True):
    """Execute database query with connection pooling"""
    if USE_POSTGRESQL:
        if not db_pool:
            await init_db_pool()
        
        try:
            async with db_pool.acquire() as conn:
                if fetch:
                    if params:
                        result = await conn.fetch(query, *params)
                    else:
                        result = await conn.fetch(query)
                    return [dict(row) for row in result]
                else:
                    if params:
                        await conn.execute(query, *params)
                    else:
                        await conn.execute(query)
                    return True
        except Exception as e:
            print(f"❌ Database error: {e}")
            return None if fetch else False
    else:
        # SQLite fallback
        try:
            conn = sqlite3.connect('tekken.db', timeout=DATABASE_TIMEOUT)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            if params:
                cursor.execute(query, params)
            else:
                cursor.execute(query)
            
            if fetch:
                result = [dict(row) for row in cursor.fetchall()]
                conn.close()
                return result
            else:
                if commit:
                    conn.commit()
                conn.close()
                return True
        except Exception as e:
            print(f"❌ SQLite error: {e}")
            return None if fetch else False

# ================= INITIALIZATION =================
async def init_database():
    """Initialize database tables"""
    tables = [
        """CREATE TABLE IF NOT EXISTS users (
            user_id BIGINT PRIMARY KEY,
            username TEXT,
            first_name TEXT,
            coins INTEGER DEFAULT 1000,
            rank INTEGER DEFAULT 1,
            character_name TEXT DEFAULT 'Jin',
            last_daily TIMESTAMP,
            last_attack TIMESTAMP,
            wins INTEGER DEFAULT 0,
            losses INTEGER DEFAULT 0,
            total_fights INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""",
        
        """CREATE TABLE IF NOT EXISTS owned_characters (
            user_id BIGINT,
            character_name TEXT,
            PRIMARY KEY (user_id, character_name)
        )""",
        
        """CREATE TABLE IF NOT EXISTS special_attacks (
            user_id BIGINT,
            attack_name TEXT,
            PRIMARY KEY (user_id, attack_name)
        )""",
        
        """CREATE TABLE IF NOT EXISTS groups (
            group_id BIGINT PRIMARY KEY,
            group_name TEXT,
            total_members INTEGER DEFAULT 0,
            total_fights INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""",
        
        """CREATE TABLE IF NOT EXISTS group_members (
            group_id BIGINT,
            user_id BIGINT,
            username TEXT,
            rank INTEGER DEFAULT 1,
            coins INTEGER DEFAULT 0,
            wins INTEGER DEFAULT 0,
            losses INTEGER DEFAULT 0,
            joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (group_id, user_id)
        )""",
        
        """CREATE TABLE IF NOT EXISTS golden_tickets (
            user_id BIGINT PRIMARY KEY,
            tickets INTEGER DEFAULT 0,
            last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )"""
    ]
    
    for table in tables:
        await execute_query(table)
    
    print("✅ Database tables initialized")

# ================= BOT HANDLERS =================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Start command handler"""
    user = update.effective_user
    
    # Register user
    await execute_query(
        "INSERT OR IGNORE INTO users (user_id, username, first_name) VALUES (?, ?, ?)",
        (user.id, user.username or '', user.first_name or '')
    )
    
    # Give default character
    await execute_query(
        "INSERT OR IGNORE INTO owned_characters (user_id, character_name) VALUES (?, ?)",
        (user.id, 'Jin')
    )
    
    # Welcome message
    keyboard = [
        [KeyboardButton("⚔️ مبارزه"), KeyboardButton("👤 پروفایل")],
        [KeyboardButton("🏪 فروشگاه"), KeyboardButton("🏆 لیدربورد")],
        [KeyboardButton("🎁 جایزه روزانه"), KeyboardButton("🌐 مبارزه جهانی")],
        [KeyboardButton("👥 دعوت دوستان"), KeyboardButton("📊 آمار")]
    ]
    reply_markup = ReplyKeyboardMarkup(keyboard, resize_keyboard=True)
    
    await update.message.reply_text(
        f"🎮 سلام {user.first_name}!\n\n"
        "به بازی مبارزه تکن خوش آمدید!\n"
        "برای شروع از دکمه‌های زیر استفاده کنید.",
        reply_markup=reply_markup
    )

async def echo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Echo handler for testing"""
    await update.message.reply_text(f"شما گفتید: {update.message.text}")

# ================= MAIN APPLICATION =================
async def main():
    """Main application with webhook support"""
    
    # Initialize database
    await init_database()
    
    # Create application
    application = ApplicationBuilder().token(TOKEN).build()
    
    # Add handlers
    application.add_handler(CommandHandler("start", start))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, echo))
    
    # Set webhook
    if URL:
        await application.bot.set_webhook(url=f"{URL}/telegram", allowed_updates=Update.ALL_TYPES)
        print(f"✅ Webhook set to: {URL}/telegram")
    
    # Web server handlers
    async def telegram_handler(request: Request) -> Response:
        """Handle incoming Telegram updates"""
        try:
            update_data = await request.json()
            update = Update.de_json(data=update_data, bot=application.bot)
            await application.update_queue.put(update)
            return Response()
        except Exception as e:
            logger.error(f"Webhook error: {e}")
            return Response(status_code=500)
    
    async def health_handler(_: Request) -> PlainTextResponse:
        """Health check endpoint"""
        return PlainTextResponse(content="🤖 Tekken Bot is running!")
    
    # Create Starlette app
    starlette_app = Starlette(
        routes=[
            Route("/telegram", telegram_handler, methods=["POST"]),
            Route("/health", health_handler, methods=["GET"]),
            Route("/", health_handler, methods=["GET"]),  # Root endpoint
        ]
    )
    
    # Create web server
    webserver = uvicorn.Server(
        config=uvicorn.Config(
            app=starlette_app,
            port=PORT,
            host="0.0.0.0",  # Render requires binding to 0.0.0.0
            use_colors=False,
        )
    )
    
    # Run application and webserver together
    async with application:
        await application.start()
        print(f"🚀 Bot started on port {PORT}")
        await webserver.serve()
        await application.stop()
        await close_db_pool()

if __name__ == "__main__":
    asyncio.run(main())