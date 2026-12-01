import os
import io
import time
import random
import threading

import requests
import qrcode
import telebot
from flask import Flask

# ---------------- Config ----------------
BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
UPI_VPA = "vanshx9@ybl"
UPI_PAYEE_NAME = os.environ.get("UPI_PAYEE_NAME", "Gateway X")
GATEWAY_API_URL = os.environ.get("GATEWAY_API_URL", "https://fk-01.onrender.com")
GATEWAY_API_KEY = os.environ.get("GATEWAY_API_KEY", "gwx_TIUHi8adX4PtbpUFTYRTvtkiX_UwdkaO")
PAY_AMOUNT = float(os.environ.get("PAY_AMOUNT_RUPEES", "1"))
RANDOMIZE_PAISE = os.environ.get("RANDOMIZE_PAISE", "true").lower() == "true"
ORDER_TIMEOUT = int(os.environ.get("ORDER_TIMEOUT_SECONDS", "300"))
PORT = int(os.environ.get("PORT", "10000"))

if not BOT_TOKEN:
    raise SystemExit("Set TELEGRAM_BOT_TOKEN as an environment variable before running.")

bot = telebot.TeleBot(BOT_TOKEN)

# ---- tiny web server, only so Render sees an open port and marks this ----
# ---- "Web Service" as healthy. The bot itself talks to Telegram via    ----
# ---- long-polling below, not through this server.                     ----
app = Flask(__name__)


@app.route("/")
def home():
    return "Gateway X pay bot is running."


@app.route("/health")
def health():
    return {"status": "ok", "time": int(time.time())}


def run_flask():
    app.run(host="0.0.0.0", port=PORT)


def gateway_api(method, path, json_body=None):
    url = GATEWAY_API_URL + path
    headers = {"X-API-Key": GATEWAY_API_KEY, "Content-Type": "application/json"}
    try:
        r = requests.request(method, url, json=json_body, headers=headers, timeout=20)
        try:
            return True, r.json()
        except ValueError:
            return False, {"error": f"Non-JSON response from backend (status {r.status_code})"}
    except Exception as e:
        return False, {"error": str(e)}


def random_amount():
    if not RANDOMIZE_PAISE:
        return round(PAY_AMOUNT, 2)
    paise = random.randint(1, 98)  # avoids collisions between two people paying ₹1 at once
    return round(PAY_AMOUNT + paise / 100, 2)


@bot.message_handler(commands=["start"])
def start(message):
    markup = telebot.types.InlineKeyboardMarkup()
    markup.add(telebot.types.InlineKeyboardButton(f"💳 Pay ₹{int(PAY_AMOUNT)}", callback_data="pay"))
    bot.send_message(message.chat.id, f"👋 Welcome!\n\nTap below to pay ₹{int(PAY_AMOUNT)}.", reply_markup=markup)


@bot.callback_query_handler(func=lambda c: c.data == "pay")
def on_pay(call):
    chat_id = call.message.chat.id
    bot.answer_callback_query(call.id)

    amount = random_amount()

    # 1. Ask the backend to open a pending order for this exact amount.
    ok, data = gateway_api("POST", "/api/create_order", {"amount": amount, "chat_id": chat_id})
    if not ok or "order_id" not in data:
        bot.send_message(
            chat_id,
            f"❌ Could not start a payment right now: {data.get('error', 'backend error')}\n"
            f"(Make sure /api/create_order exists on your backend.)",
        )
        return

    order_id = data["order_id"]

    # 2. Build the UPI deep link and turn it into a QR code image.
    payee_name_encoded = UPI_PAYEE_NAME.replace(" ", "%20")
    upi_link = (
        f"upi://pay?pa={UPI_VPA}&pn={payee_name_encoded}"
        f"&am={amount}&cu=INR&tr={order_id}&tn=Order%20{order_id}"
    )

    img = qrcode.make(upi_link)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)

    bot.send_photo(
        chat_id,
        buf,
        caption=(
            f"📲 Scan & pay ₹{amount} in any UPI app.\n\n"
            f"✅ Payment will verify automatically — no need to send a screenshot.\n\n"
            f"Order: {order_id}"
        ),
    )
    status_msg = bot.send_message(chat_id, "⏳ Waiting for payment...")

    threading.Thread(
        target=poll_order, args=(chat_id, order_id, amount, status_msg.message_id), daemon=True
    ).start()


def poll_order(chat_id, order_id, amount, status_message_id):
    # 3. Poll the backend every 2 seconds until it's marked paid, or time out.
    started = time.time()
    while time.time() - started < ORDER_TIMEOUT:
        time.sleep(2)
        ok, data = gateway_api("GET", f"/api/order/{order_id}")
        if not ok:
            continue  # transient error, just try again in 2s
        if data.get("status") == "paid":
            utr = data.get("utr")
            text = f"✅ Payment verified!\n\nAmount: ₹{amount}\nOrder: {order_id}"
            if utr:
                text += f"\nUTR: {utr}"
            bot.edit_message_text(text, chat_id=chat_id, message_id=status_message_id)
            return

    bot.edit_message_text(
        "⌛ This payment link expired (no payment detected in time). Tap Pay to try again.",
        chat_id=chat_id,
        message_id=status_message_id,
    )


if __name__ == "__main__":
    threading.Thread(target=run_flask, daemon=True).start()
    print("Gateway X pay bot running (polling Telegram + backend every 2s per order)...")
    bot.infinity_polling()
