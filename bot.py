# -*- coding: utf-8 -*-
import logging
import os
import threading
import asyncio
import requests
from fastapi import FastAPI
import uvicorn
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    ContextTypes
)

# ================== CONFIG ==================
BOT_TOKEN = os.getenv("BOT_TOKEN", "YOUR_BOT_TOKEN_HERE")
UPI_ID = "vanshx9@ybl"  # Yahan apni UPI ID daalein
PAYMENT_API_KEY = "gwx_TIUHi8adX4PtbpUFTYRTvtkiX_UwdkaO"

# Aapke server ka sahi endpoint yahan daalein
# Abhi ke liye maine example daala hai, aapko apne server ka sahi URL dalna hoga
PAYMENT_CHECK_URL = "https://fk-01.onrender.com/api/check-payment" 

logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)
logger = logging.getLogger(__name__)

# ================== FASTAPI (Render Port) ==================
web_app = FastAPI()

@web_app.get("/")
def read_root():
    return {"status": "Alive"}

def run_web():
    port = int(os.environ.get("PORT", 8080))
    uvicorn.run(web_app, host="0.0.0.0", port=port)

# ================== PAYMENT POLLING LOGIC ==================
async def check_payment_status(user_id: int, amount: float, message_obj):
    """Ye function har 2 second me aapke server ko ping karega"""
    attempts = 0
    max_attempts = 30  # 30 * 2 sec = 60 seconds tak check karega
    
    while attempts < max_attempts:
        try:
            # Server ko request bhej rahe hain
            response = requests.get(
                PAYMENT_CHECK_URL,
                params={
                    "user_id": user_id,
                    "amount": amount,
                    "api_key": PAYMENT_API_KEY
                },
                timeout=5
            )
            
            if response.status_code == 200:
                data = response.json()
                # YAHAN AAPKO APNE SERVER KA RESPONSE FORMAT CHECK KARNA HAI
                # Agar server success bhejta hai
                if data.get("status") == "success" or data.get("paid") is True or data.get("success") is True:
                    return True
                    
        except Exception as e:
            logger.error(f"Payment check error: {e}")
            
        attempts += 1
        await asyncio.sleep(2)  # 2 second ka gap
    
    return False

# ================== BOT HANDLERS ==================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (
        "👋 <b>Welcome to Payment Bot</b>\n\n"
        "Niche <b>Pay ₹1</b> button dabayein aur QR scan karke payment karein.\n"
        "Payment automatically verify ho jayegi."
    )
    kb = [[InlineKeyboardButton("💳 Pay ₹1", callback_data="pay_1", style="success")]]
    await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="HTML")

async def pay_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    amount = 1.0  # ₹1
    
    # UPI QR Link generate karein
    # UPI URI format: upi://pay?pa=UPI_ID&pn=Name&am=Amount&cu=INR
    upi_url = f"upi://pay?pa={UPI_ID}&pn=PaymentBot&am={amount}&cu=INR"
    
    # QR image API se generate karein
    qr_image_url = f"https://api.qrserver.com/v1/create-qr-code/?size=300x300&data={upi_url}"
    
    text = (
        f"<b>Scan this QR to pay ₹{amount}</b>\n\n"
        f"UPI ID: <code>{UPI_ID}</code>\n\n"
        f"⏳ <i>Payment will be verified automatically. Please wait...</i>"
    )
    
    # Pehle QR bhejo
    await query.message.reply_photo(
        photo=qr_image_url,
        caption=text,
        parse_mode="HTML"
    )
    
    status_msg = await query.message.reply_text("🔄 Checking payment status... Please wait.")
    
    # Background me polling start karo
    asyncio.create_task(poll_payment(user_id, amount, status_msg))

async def poll_payment(user_id: int, amount: float, status_msg):
    paid = await check_payment_status(user_id, amount, status_msg)
    
    if paid:
        await status_msg.edit_text(
            f"✅ <b>Payment of ₹{amount} verified successfully!</b>\n"
            f"Thank you for your payment.",
            parse_mode="HTML"
        )
    else:
        await status_msg.edit_text(
            f"❌ <b>Payment not verified.</b>\n"
            f"Agar aapne pay kiya hai toh thodi der baad check karein ya support se contact karein.",
            parse_mode="HTML"
        )

# ================== MAIN ==================
def main():
    # FastAPI server start karein (Render ke liye)
    threading.Thread(target=run_web, daemon=True).start()
    
    app_bot = Application.builder().token(BOT_TOKEN).build()
    
    app_bot.add_handler(CommandHandler("start", start))
    app_bot.add_handler(CallbackQueryHandler(pay_callback, pattern="^pay_1$"))
    
    logger.info("Bot started (Polling Mode)")
    # Yahan se close_polling hata diya gaya hai
    app_bot.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
