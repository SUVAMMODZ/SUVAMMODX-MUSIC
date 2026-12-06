import os
import asyncio
import logging
from http.server import BaseHTTPRequestHandler, HTTPServer
import threading

from pyrogram import Client, filters, idle
from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from pyrogram.errors import SessionPasswordNeeded, PhoneCodeInvalid, PhoneCodeExpired
from pytgcalls import PyTgCalls
from pytgcalls.types import MediaStream

# ================= CONFIG =================
API_ID = int(os.environ.get("API_ID", 30696661))
API_HASH = os.environ.get("API_HASH", "04b37c9d76c1207246805cf71cb07681")
BOT_TOKEN = os.environ.get("BOT_TOKEN", "8437120440:AAH-xXNQ2b1QMQHuuCgyMQ1z1XiRbzH8lr4")

# Yahan aapki di hui session string hai. Agar galat hogi to code use ignore kar dega.
USER_SESSION_STRING = os.environ.get(
    "USER_SESSION_STRING",
    "BQHlL4YAB24xb0LjHAeevMlzEgwJISZGMpo0bhxTl8YK7qnr-UltWDKI3aB7XBs_iY1BwYO4_BoXw9fVyKiaMV0BK4e-jRRLBCEwY8k3ZXTsd-6_PEANcAuYu4m_hhk1TEGnsr5ogm5evjPMpfJQZrfERn3AXEzgzx13o40ZJcEyDcPjYd0dVM_ol5qH2rGXoa2R3IvNx13QEPyIYyNQxScg-yjiVxhpsh3Zn9fY_pkB-GinQ4fgf09cx638iEEyKf3Mx7Sl8rmVt_d1klVIMWpjf3AviYPHq8gXd329gWr6FcRIdrEeprPIJmbYdGfGAgxemW7Gi7CMhB3nNlFqggMiIPES6QAAAAIP5BPkAA"
)

RECORDINGS_DIR = "recordings"
os.makedirs(RECORDINGS_DIR, exist_ok=True)

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
log = logging.getLogger("musicbot")

user_states = {}
user_data = {}
login_clients = {}  # OTP login ke liye temporary client save karne ke liye

bot = Client("music_bot", api_id=API_ID, api_hash=API_HASH, bot_token=BOT_TOKEN)

# ================= DUMMY SERVER =================
class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Music Bot is running!")
    def log_message(self, *args, **kwargs):
        pass

def start_dummy_server():
    port = int(os.environ.get("PORT", 8080))
    server = HTTPServer(("0.0.0.0", port), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

# ================= MENU =================
def main_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🔐 Generate New Session (Login)", callback_data="login")],
        [InlineKeyboardButton("📤 Upload Recording", callback_data="upload")],
        [InlineKeyboardButton("▶️ Play / Stream", callback_data="play")],
        [InlineKeyboardButton("⏸ Pause Stream", callback_data="pause")],
        [InlineKeyboardButton("⏹ Stop Stream", callback_data="stop")],
    ])

# ================= START =================
@bot.on_message(filters.command("start") & filters.private)
async def start_cmd(client, message):
    await message.reply_text(
        "🎵 **Music Bot Ready!**\n\n"
        "Agar aapko stream chalane mein error aa raha hai, to pehle **Generate New Session** par click karke naya login karein.",
        reply_markup=main_menu()
    )

# ================= CALLBACKS =================
@bot.on_callback_query()
async def cb_handler(client, cq):
    data = cq.data
    uid = cq.from_user.id

    if data == "login":
        user_states[uid] = "waiting_phone"
        await cq.message.edit_text(
            "📱 **New Login**\n\n"
            "Apna phone number bhejein (with country code, jaise +919876543210):"
        )

    elif data == "upload":
        user_states[uid] = "waiting_recording"
        await cq.message.edit_text("📤 **Recording Upload**\n\nApni audio/video file bhejein:")

    elif data == "play":
        if not user_data.get(uid, {}).get("active_client"):
            await cq.answer("❌ Pehle naya session login karein! (Generate New Session)", show_alert=True)
            return
        user_states[uid] = "waiting_group_id"
        await cq.message.edit_text("▶️ **Live Stream Setup**\n\nGroup ID bhejein (jaise -1001234567890):")

    elif data == "pause":
        try:
            chat_id = user_data.get(uid, {}).get("active_chat")
            if not chat_id: raise Exception("Koi stream nahi chal rahi")
            await user_data[uid]["call_py"].pause_stream(chat_id)
            await cq.answer("⏸ Stream Paused!", show_alert=True)
        except Exception as e:
            await cq.answer(f"❌ Error: {e}", show_alert=True)

    elif data == "stop":
        try:
            chat_id = user_data.get(uid, {}).get("active_chat")
            if not chat_id: raise Exception("Koi stream nahi chal rahi")
            await user_data[uid]["call_py"].leave_group_call(chat_id)
            await cq.answer("⏹ Stream Stopped!", show_alert=True)
        except Exception as e:
            await cq.answer(f"❌ Error: {e}", show_alert=True)

    await cq.answer()

# ================= TEXT ROUTER (LOGIN + GROUP ID) =================
@bot.on_message(filters.private & filters.text & ~filters.command("start"))
async def text_router(client, message):
    uid = message.from_user.id
    state = user_states.get(uid)
    text = message.text.strip()

    # --- LOGIN FLOW ---
    if state == "waiting_phone":
        user_data.setdefault(uid, {})["phone"] = text
        temp_client = Client(f"temp_{uid}", api_id=API_ID, api_hash=API_HASH, in_memory=True)
        try:
            await temp_client.connect()
            sent_code = await temp_client.send_code(text)
            login_clients[uid] = {"client": temp_client, "hash": sent_code.phone_code_hash}
            user_states[uid] = "waiting_otp"
            await message.reply_text("✅ OTP bhej diya gaya hai.\n\nAb Telegram par aaya hua **OTP** yahan bhejein:")
        except Exception as e:
            await message.reply_text(f"❌ Phone number error: {e}")
            user_states.pop(uid, None)
        return

    if state == "waiting_otp":
        otp = text.replace(" ", "")
        temp_data = login_clients.get(uid)
        if not temp_data:
            await message.reply_text("❌ Session expire ho gaya. Phir se /start dabayein.")
            return
        
        temp_client = temp_data["client"]
        phone_hash = temp_data["hash"]
        phone = user_data[uid]["phone"]

        try:
            await temp_client.sign_in(phone, phone_hash, otp)
            session_string = await temp_client.export_session_string()
            await message.reply_text(
                f"🎉 **Login Successful!**\n\n"
                f"Yeh rahi aapki nayi session string. Ise copy karein:\n\n"
                f"`{session_string}`\n\n"
                f"⚠️ **Zaroori:** Render dashboard mein jayein -> Environment -> `USER_SESSION_STRING` mein ye nayi string paste karein aur bot redeploy karein. Tabhi stream chalegi!"
            )
            await temp_client.disconnect()
            user_states.pop(uid, None)
            login_clients.pop(uid, None)
        except SessionPasswordNeeded:
            user_states[uid] = "waiting_password"
            await message.reply_text("🔐 2FA Password bhejein:")
        except Exception as e:
            await message.reply_text(f"❌ OTP Error: {e}\nPhir se try karein.")
        return

    if state == "waiting_password":
        temp_data = login_clients.get(uid)
        if not temp_data: return
        try:
            await temp_data["client"].check_password(text)
            session_string = await temp_data["client"].export_session_string()
            await message.reply_text(
                f"🎉 **2FA Login Successful!**\n\nNayi Session String:\n`{session_string}`\n\n"
                f"⚠️ Ise Render ke `USER_SESSION_STRING` variable mein daal kar redeploy karein."
            )
            await temp_data["client"].disconnect()
            user_states.pop(uid, None)
            login_clients.pop(uid, None)
        except Exception as e:
            await message.reply_text(f"❌ 2FA Error: {e}")
        return

    # --- STREAM FLOW ---
    if state == "waiting_group_id":
        try:
            group_id = int(text)
        except ValueError:
            await message.reply_text("❌ Valid group ID bhejein (jaise `-1001234567890`).")
            return

        rec_path = user_data.get(uid, {}).get("recording_path")
        if not rec_path or not os.path.exists(rec_path):
            await message.reply_text("❌ Pehle recording upload karein!")
            return

        active_client = user_data[uid].get("active_client")
        active_call = user_data[uid].get("call_py")
        
        if not active_client or not active_call:
            await message.reply_text("❌ User client ready nahi hai. Pehle login karein.")
            return

        try:
            await active_call.join_group_call(group_id, MediaStream(rec_path))
            user_data[uid]["active_chat"] = group_id
            await message.reply_text(f"🎥 Live Stream started in group `{group_id}`!")
        except Exception as e:
            await message.reply_text(f"❌ Stream Error: {e}")
        user_states.pop(uid, None)
        return

    await message.reply_text("🤔 Samajh nahi aaya. /start dabayein.")

# ================= RECORDING UPLOAD =================
@bot.on_message(filters.private & (filters.audio | filters.video | filters.document))
async def recv_recording(client, message):
    uid = message.from_user.id
    if user_states.get(uid) != "waiting_recording": return
    try:
        file_path = await message.download(file_name=os.path.join(RECORDINGS_DIR, ""))
        user_data.setdefault(uid, {})["recording_path"] = os.path.abspath(file_path)
        user_states.pop(uid, None)
        await message.reply_text("✅ Recording saved!\n\nAb 'Play / Stream' button dabayein.")
    except Exception as e:
        await message.reply_text(f"❌ Download Error: {e}")

# ================= MAIN =================
async def main():
    start_dummy_server()
    await bot.start()
    log.info("Bot client started")

    # Session string check karo. Agar error aaye to crash mat karo, bas log karo.
    global user_client, call_py
    user_client = None
    call_py = None
    
    # Check if session string is not empty
    if USER_SESSION_STRING and len(USER_SESSION_STRING) > 50:
        try:
            user_client = Client("user_client", api_id=API_ID, api_hash=API_HASH, session_string=USER_SESSION_STRING)
            await user_client.start()
            call_py = PyTgCalls(user_client)
            await call_py.start()
            log.info("✅ User client + PyTgCalls started successfully!")
        except Exception as e:
            log.error(f"⚠️ Session string invalid/corrupt: {e}")
            log.warning("Bot chalega, par stream ke liye naya login karna padega.")
            user_client = None
            call_py = None
    else:
        log.warning("⚠️ Session string nahi mili. Naya login karein.")

    # Har user ke liye global client set karo (abhi ke liye sab same client use karenge)
    # (Agar multi-user chahiye to har user ka alag client manage karna padega)
    
    print("✅ Bot Started! Telegram par /start bhejein.")
    await idle()

    try:
        if call_py: await call_py.stop()
        if user_client: await user_client.stop()
        await bot.stop()
    except: pass

if __name__ == "__main__":
    asyncio.run(main())
