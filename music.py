import os
import asyncio
import logging
from http.server import BaseHTTPRequestHandler, HTTPServer
import threading

from pyrogram import Client, filters, idle
from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from pytgcalls import PyTgCalls
from pytgcalls.types import MediaStream

# ================= CONFIG (Sab kuch yahan add hai) =================
API_ID = int(os.environ.get("API_ID", 30696661))
API_HASH = os.environ.get("API_HASH", "04b37c9d76c1207246805cf71cb07681")
BOT_TOKEN = os.environ.get("BOT_TOKEN", "8437120440:AAH-xXNQ2b1QMQHuuCgyMQ1z1XiRbzH8lr4")

# ✅ Tumhari session string yahan add hai
USER_SESSION_STRING = os.environ.get(
    "USER_SESSION_STRING",
    "1BVtsOKMBu062xWnW91zxgBHQ2yd5O28hVmDFLerqM3I04Y2loHQPaL-YrtplnZTVwMDHWv1mde0eNh2c2g37DpcQvW5ZnN5KLCnQLKaPVN1m-DmeYxKzHR1IJaNWPZ5j-Jr66YonKcD4c7nmUTgwjFm-Qio8VpTcuo2NKE1q_rvzF-nDzQLdXPAmISC9Z5Om9DSdPZLBNCOX-u_syA2C4RocF7Mw-VV3QvmxCjJGkOjBjRw7BDFyoITqipM7ADoms5c9HRM-Dw_1uK6THB0F3WOGdJ1zlbYRpFPxc3ldBpNJG5IJGSw_6SwjkYRkam4kPlabH-ZawJzKA-D0CxQD_nLEI9wtD9A="
)

RECORDINGS_DIR = "recordings"
os.makedirs(RECORDINGS_DIR, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
log = logging.getLogger("musicbot")

# ================= STATE =================
user_states = {}
user_data = {}

# ================= CLIENTS =================
bot = Client("music_bot", api_id=API_ID, api_hash=API_HASH, bot_token=BOT_TOKEN)

user_client = Client(
    "user_client",
    api_id=API_ID,
    api_hash=API_HASH,
    session_string=USER_SESSION_STRING,
)

call_py = PyTgCalls(user_client)


# ================= DUMMY HTTP SERVER (Render ke liye) =================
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
    log.info(f"Dummy HTTP server started on port {port}")


# ================= MENU =================
def main_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📤 Upload Recording", callback_data="upload")],
        [InlineKeyboardButton("▶️ Play / Stream", callback_data="play")],
        [InlineKeyboardButton("⏸ Pause Stream", callback_data="pause")],
        [InlineKeyboardButton("⏹ Stop Stream", callback_data="stop")],
        [InlineKeyboardButton("ℹ️ Help", callback_data="help")],
    ])


# ================= /start =================
@bot.on_message(filters.command("start") & filters.private)
async def start_cmd(client, message):
    await message.reply_text(
        "🎵 **Music Bot Ready!**\n\n"
        "Account already logged in ✅\n\n"
        "Recording upload karein, phir Play / Stream dabayein.",
        reply_markup=main_menu()
    )


# ================= CALLBACKS =================
@bot.on_callback_query()
async def cb_handler(client, cq):
    data = cq.data
    uid = cq.from_user.id

    if data == "upload":
        user_states[uid] = "waiting_recording"
        await cq.message.edit_text(
            "📤 **Recording Upload**\n\n"
            "Apni audio/video recording file bhejein. Main use save kar lunga."
        )

    elif data == "play":
        user_states[uid] = "waiting_group_id"
        await cq.message.edit_text(
            "▶️ **Live Stream Setup**\n\n"
            "Group ID bhejein jahan stream karni hai (jaise `-1001234567890`):"
        )

    elif data == "pause":
        try:
            chat_id = user_data.get(uid, {}).get("active_chat")
            if not chat_id:
                raise Exception("Koi active stream nahi mila")
            await call_py.pause_stream(chat_id)
            await cq.answer("⏸ Stream Paused!", show_alert=True)
        except Exception as e:
            await cq.answer(f"❌ Error: {e}", show_alert=True)

    elif data == "stop":
        try:
            chat_id = user_data.get(uid, {}).get("active_chat")
            if not chat_id:
                raise Exception("Koi active stream nahi mila")
            await call_py.leave_group_call(chat_id)
            await cq.answer("⏹ Stream Stopped!", show_alert=True)
        except Exception as e:
            await cq.answer(f"❌ Error: {e}", show_alert=True)

    elif data == "help":
        await cq.message.edit_text(
            "ℹ️ **Help**\n\n"
            "1. Upload → recording file bhejo.\n"
            "2. Play → group ID dalo, bot stream shuru karega.\n"
            "3. Pause/Stop → stream control karo.\n\n"
            "⚠️ Bot aur user account dono us group me hone chahiye!",
            reply_markup=main_menu()
        )

    await cq.answer()


# ================= TEXT ROUTER =================
@bot.on_message(filters.private & filters.text & ~filters.command("start"))
async def text_router(client, message):
    uid = message.from_user.id
    state = user_states.get(uid)

    if state == "waiting_group_id":
        try:
            group_id = int(message.text.strip())
        except ValueError:
            await message.reply_text("❌ Valid group ID bhejein (jaise `-1001234567890`).")
            return

        rec_path = user_data.get(uid, {}).get("recording_path")
        if not rec_path or not os.path.exists(rec_path):
            await message.reply_text("❌ Pehle recording upload karein!")
            user_states.pop(uid, None)
            return

        try:
            await call_py.join_group_call(group_id, MediaStream(rec_path))
            user_data.setdefault(uid, {})["active_chat"] = group_id
            await message.reply_text(f"🎥 Live Stream started in group `{group_id}`!")
        except Exception as e:
            await message.reply_text(f"❌ Stream Error: {e}")
        user_states.pop(uid, None)
        return

    await message.reply_text("🤔 Samajh nahi aaya. /start dabayein aur buttons use karein.")


# ================= RECORDING UPLOAD =================
@bot.on_message(filters.private & (filters.audio | filters.video | filters.document))
async def recv_recording(client, message):
    uid = message.from_user.id
    if user_states.get(uid) != "waiting_recording":
        return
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

    try:
        await user_client.start()
        log.info("User client started (session OK)")
    except Exception as e:
        log.error(f"User client start failed: {e}")
        raise

    try:
        await call_py.start()
        log.info("PyTgCalls started")
    except Exception as e:
        log.error(f"PyTgCalls start failed: {e}")
        raise

    print("✅ Bot Started! Telegram par /start bhejein.")
    await idle()

    try:
        await call_py.stop()
        await user_client.stop()
        await bot.stop()
    except Exception:
        pass


if __name__ == "__main__":
    asyncio.run(main())
