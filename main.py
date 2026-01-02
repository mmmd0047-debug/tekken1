#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import sqlite3
import time
import random
import asyncio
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
ATTACK_COOLDOWN = 30

# ================= RENDER CONFIG =================
URL = os.environ.get("RENDER_EXTERNAL_URL")
PORT = int(os.environ.get("PORT", 8000))

# ================= DATABASE (SQLite for simplicity) =================
def init_database():
    """Initialize SQLite database"""
    conn = sqlite3.connect('tekken.db')
    cursor = conn.cursor()
    
    # Users table
    cursor.execute('''CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY,
        username TEXT,
        first_name TEXT,
        coins INTEGER DEFAULT 1000,
        rank INTEGER DEFAULT 1,
        character_name TEXT DEFAULT 'Jin',
        last_daily TEXT,
        last_attack TEXT,
        wins INTEGER DEFAULT 0,
        losses INTEGER DEFAULT 0,
        total_fights INTEGER DEFAULT 0,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )''')
    
    # Characters table
    cursor.execute('''CREATE TABLE IF NOT EXISTS owned_characters (
        user_id INTEGER,
        character_name TEXT,
        PRIMARY KEY (user_id, character_name)
    )''')
    
    conn.commit()
    conn.close()
    print("✅ Database initialized")

def execute_query(query, params=None, fetch=False):
    """Execute SQLite query"""
    try:
        conn = sqlite3.connect('tekken.db', timeout=5)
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
            conn.commit()
            conn.close()
            return True
    except Exception as e:
        print(f"❌ Database error: {e}")
        return None if fetch else False

# ================= BOT HANDLERS =================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Start command handler"""
    user = update.effective_user
    
    # Register user
    execute_query(
        "INSERT OR IGNORE INTO users (user_id, username, first_name) VALUES (?, ?, ?)",
        (user.id, user.username or '', user.first_name or '')
    )
    
    # Give default character
    execute_query(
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

async def profile(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Profile handler"""
    user = update.effective_user
    
    # Get user data
    user_data = execute_query(
        "SELECT * FROM users WHERE user_id = ?",
        (user.id,), fetch=True
    )
    
    if user_data:
        data = user_data[0]
        profile_text = f"""
👤 <b>پروفایل شما</b>

🆔 نام: {data['first_name']}
💰 سکه: {data['coins']}
🏆 رنک: {data['rank']}
🥊 کاراکتر: {data['character_name']}
✅ برد: {data['wins']}
❌ باخت: {data['losses']}
⚔️ کل مبارزات: {data['total_fights']}
"""
        await update.message.reply_text(profile_text, parse_mode='HTML')
    else:
        await update.message.reply_text("❌ پروفایل یافت نشد!")

async def fight(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Fight handler"""
    user = update.effective_user
    
    # Simple fight logic
    win = random.choice([True, False])
    coins_change = random.randint(50, 200)
    
    if win:
        execute_query(
            "UPDATE users SET coins = coins + ?, wins = wins + 1, total_fights = total_fights + 1 WHERE user_id = ?",
            (coins_change, user.id)
        )
        result = f"🎉 برنده شدید!\n💰 +{coins_change} سکه"
    else:
        execute_query(
            "UPDATE users SET coins = coins - ?, losses = losses + 1, total_fights = total_fights + 1 WHERE user_id = ?",
            (coins_change//2, user.id)
        )
        result = f"😔 باختید!\n💰 -{coins_change//2} سکه"
    
    await update.message.reply_text(result)

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle keyboard buttons"""
    text = update.message.text
    
    if text == "👤 پروفایل":
        await profile(update, context)
    elif text == "⚔️ مبارزه":
        await fight(update, context)
    elif text == "🏆 لیدربورد":
        # Get top users
        users = execute_query(
            "SELECT first_name, coins, wins FROM users ORDER BY coins DESC LIMIT 10",
            fetch=True
        )
        
        leaderboard = "🏆 <b>لیدربورد</b>\n\n"
        for i, user in enumerate(users, 1):
            leaderboard += f"{i}. {user['first_name']} - {user['coins']} سکه\n"
        
        await update.message.reply_text(leaderboard, parse_mode='HTML')
    else:
        await update.message.reply_text(f"شما گفتید: {text}")

# ================= MAIN APPLICATION =================
async def main():
    """Main application with webhook support"""
    
    # Initialize database
    init_database()
    
    # Create application
    application = ApplicationBuilder().token(TOKEN).build()
    
    # Add handlers
    application.add_handler(CommandHandler("start", start))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    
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
            Route("/", health_handler, methods=["GET"]),
        ]
    )
    
    # Create web server
    webserver = uvicorn.Server(
        config=uvicorn.Config(
            app=starlette_app,
            port=PORT,
            host="0.0.0.0",
            use_colors=False,
        )
    )
    
    # Run application and webserver together
    async with application:
        await application.start()
        print(f"🚀 Bot started on port {PORT}")
        await webserver.serve()
        await application.stop()

if __name__ == "__main__":
    asyncio.run(main())