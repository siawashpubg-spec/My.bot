import logging
import os
import traceback
import asyncio
import sqlite3
import json
from datetime import datetime, timedelta
import pytz
from PIL import Image, ImageDraw, ImageFont
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update, InputMediaPhoto, InputMediaVideo, InputMediaDocument
from telegram.ext import Application, MessageHandler, CallbackQueryHandler, CommandHandler, filters, ContextTypes
from telegram.request import HTTPXRequest

# فریم‌ورک Flask برای مدیریت وب‌هووک در پایتون‌انی‌ویر
from flask import Flask, request

# تنظیمات لاگینگ
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)

TOKEN = "8896668158:AAFwhnD3a_IqjU1gYkw32_Th0FhLWV2Lr3U"
OWNER_ID = 8374493732
# آدرس دامنه شما در پایتون‌انی‌ویر (نام کاربری شما Sorryme است)
WEBHOOK_URL = "https://Sorryme.pythonanywhere.com/webhook" 

CHANNELS = {
    "AnimeLand_a": "@AnimeLand_a",
    "AnimeLand_5": "@AnimeLand_5",
    "AnimeLand_7": "@AnimeLand_7"
}

DB_FILE = "/home/Sorryme/bot_database.db" # مسیر مطلق برای پایتون‌انی‌ویر
TIMEZONE = pytz.timezone("Asia/Kabul")
SEND_LOCK = asyncio.Lock()

# ------------------- بخش دیتابیس SQLite -------------------
def init_db():
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("CREATE TABLE IF NOT EXISTS allowed_users (user_id INTEGER PRIMARY KEY)")
        cursor.execute("CREATE TABLE IF NOT EXISTS banned_users (user_id INTEGER PRIMARY KEY)")
        cursor.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")
        cursor.execute("CREATE TABLE IF NOT EXISTS sent_logs (log_id TEXT PRIMARY KEY, channels_json TEXT)")
        cursor.execute("INSERT OR IGNORE INTO allowed_users (user_id) VALUES (?)", (OWNER_ID,))
        conn.commit()
        conn.close()
    except Exception as e:
        logging.critical(f"Database initialization failed: {e}")

init_db()

def db_get_allowed_users():
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("SELECT user_id FROM allowed_users")
        users = {row[0] for row in cursor.fetchall()}
        conn.close()
        return users
    except:
        return {OWNER_ID}

def db_add_allowed_user(user_id):
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("INSERT OR IGNORE INTO allowed_users (user_id) VALUES (?)", (user_id,))
        cursor.execute("DELETE FROM banned_users WHERE user_id = ?", (user_id,))
        conn.commit()
        conn.close()
    except Exception as e:
        logging.error(f"DB Error adding allowed user: {e}")

def db_remove_allowed_user(user_id):
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("DELETE FROM allowed_users WHERE user_id = ?", (user_id,))
        conn.commit()
        conn.close()
    except Exception as e:
        logging.error(f"DB Error removing allowed user: {e}")

def db_get_banned_users():
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("SELECT user_id FROM banned_users")
        users = {row[0] for row in cursor.fetchall()}
        conn.close()
        return users
    except:
        return set()

def db_ban_user(user_id):
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("INSERT OR IGNORE INTO banned_users (user_id) VALUES (?)", (user_id,))
        cursor.execute("DELETE FROM allowed_users WHERE user_id = ?", (user_id,))
        conn.commit()
        conn.close()
    except Exception as e:
        logging.error(f"DB Error banning user: {e}")

def db_unban_user(user_id):
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("DELETE FROM banned_users WHERE user_id = ?", (user_id,))
        conn.commit()
        conn.close()
    except Exception as e:
        logging.error(f"DB Error unbanning user: {e}")

def db_get_setting(key, default=""):
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("SELECT value FROM settings WHERE key = ?", (key,))
        row = cursor.fetchone()
        conn.close()
        return row[0] if row else default
    except:
        return default

def db_set_setting(key, value):
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, str(value)))
        conn.commit()
        conn.close()
    except Exception as e:
        logging.error(f"DB Error setting key {key}: {e}")

def db_save_sent_log(log_id, channels_dict):
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("INSERT OR REPLACE INTO sent_logs (log_id, channels_json) VALUES (?, ?)", (log_id, json.dumps(channels_dict)))
        conn.commit()
        conn.close()
    except Exception as e:
        logging.error(f"DB Error saving log: {e}")

def db_get_sent_log(log_id):
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("SELECT channels_json FROM sent_logs WHERE log_id = ?", (log_id,))
        row = cursor.fetchone()
        conn.close()
        if row:
            return json.loads(row[0])
        return {}
    except:
        return {}

def db_delete_sent_log(log_id):
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("DELETE FROM sent_logs WHERE log_id = ?", (log_id,))
        conn.commit()
        conn.close()
    except Exception as e:
        logging.error(f"DB Error deleting log: {e}")

def db_get_all_logs_count():
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM sent_logs")
        count = cursor.fetchone()[0]
        conn.close()
        return count
    except:
        return 0

# ----------------------------------------------------------

async def global_error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    logging.error(f"Exception while handling an update: {context.error}")
    try:
        tb_list = traceback.format_exception(None, context.error, context.error.__traceback__)
        tb_string = "".join(tb_list)
        await report_error_to_owner(context.bot, "GLOBAL_ERROR_HANDLER", context.error, tb_string)
    except Exception as ce:
        logging.error(f"Failed to send global error report: {ce}")

async def report_error_to_owner(bot, function_name, error, tb_text=None):
    try:
        error_message = (
            f"⚠️ **گزارش خطای سیستمی ربات:**\n\n"
            f"🔍 **بخش:** `{function_name}`\n"
            f"❌ **خطا:** `{error}`\n"
        )
        if tb_text:
            error_message += f"\n📂 **جزئیات فنی:**\n`{tb_text[:300]}`"
        await bot.send_message(chat_id=OWNER_ID, text=error_message, parse_mode="Markdown")
    except Exception as e:
        logging.error(f"Failed to send error report to owner: {e}")

def add_watermark(image_path):
    try:
        img = Image.open(image_path).convert("RGBA")
        txt_layer = Image.new("RGBA", img.size, (255, 255, 255, 0))
        draw = ImageDraw.Draw(txt_layer)
        text = "📢 @AnimeLand_a\n🎙️ @AnimeLand_5\n⭐️ @AnimeLand_7"
        
        font = None
        font_paths = ["/system/fonts/DroidSansArabic.ttf", "/system/fonts/NotoNaskhArabic-Regular.ttf", "arial.ttf"]
        for path in font_paths:
            if os.path.exists(path):
                try:
                    font = ImageFont.truetype(path, size=max(int(img.height * 0.025), 12))
                    break
                except:
                    continue
        if font is None:
            font = ImageFont.load_default()
            
        width, height = img.size
        text_box = draw.textbbox((0, 0), "📢 @AnimeLand_a", font=font)
        text_w = text_box[2] - text_box[0]
        text_h = (text_box[3] - text_box[1]) * 3.5
        
        x = max(10, int(width - text_w - 30))
        y = max(10, int(height - text_h - 30))
        
        draw.rectangle([x - 10, y - 10, x + text_w + 10, y + text_h + 10], fill=(0, 0, 0, 180))
        draw.text((x, y), text, fill=(255, 255, 255, 255), font=font, spacing=6)
        
        combined = Image.alpha_composite(img, txt_layer).convert("RGB")
        watermarked_path = "/home/Sorryme/watermarked_" + os.path.basename(image_path)
        combined.save(watermarked_path, "JPEG")
        return watermarked_path
    except Exception as e:
        logging.error(f"Error adding watermark: {e}")
        return image_path

async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or update.effective_user.id not in db_get_allowed_users():
        return
    queue_len = len(context.user_data.get("media_queue", [])) if context.user_data else 0
    admins_count = len(db_get_allowed_users())
    banned_count = len(db_get_banned_users())
    total_sent = db_get_setting("total_sent_count", "0")
    default_caption = db_get_setting("default_caption", "تنظیم نشده")
    stats_text = (
        f"📊 **آمار دقیق و فوق پیشرفته ربات:**\n\n"
        f"👥 تعداد کل ادمین‌های فعال: `{admins_count}`\n"
        f"🚫 تعداد کاربران مسدود شده: `{banned_count}`\n"
        f"📝 تعداد پست‌های در صف انتظار: `{queue_len}`\n"
        f"📤 کل پست‌های موجود در لاگ دیتابیس: `{db_get_all_logs_count()}`\n"
        f"🔥 کل ارسال‌های موفق کل تاریخ: `{total_sent}`\n"
        f"✍️ کپشن خودکار پیش‌فرض: `{default_caption}`"
    )
    await update.message.reply_text(stats_text, parse_mode="Markdown")

async def cancel_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or update.effective_user.id not in db_get_allowed_users():
        return
    if context.user_data:
        context.user_data.clear()
    await update.message.reply_text("🔄 عملیات جاری لغو شد. صف موقت ریست و ربات آماده به کار است.")

async def inline_cancel_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or query.from_user.id not in db_get_allowed_users():
        return
    await query.answer()
    if context.user_data:
        context.user_data.clear()
    try:
        await query.message.delete()
    except:
        pass
    await query.message.reply_text("❌ عملیات با موفقیت لغو و وضعیت بات بازنشانی شد.")

async def set_default_caption(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or update.effective_user.id != OWNER_ID:
        return
    text = update.message.text.replace("/setcaption", "").strip()
    if not text:
        await update.message.reply_text("✍️ لطفاً متن کپشن خودکار را بعد از دستور بنویسید.\nمثال: `/setcaption عضو شوید`")
        return
    db_set_setting("default_caption", text)
    await update.message.reply_text(f"✅ کپشن خودکار با موفقیت در دیتابیس ذخیره شد:\n`{text}`", parse_mode="Markdown")

async def ban_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or update.effective_user.id != OWNER_ID:
        return
    if not context.args:
        await update.message.reply_text("❌ لطفاً آیدی عددی کاربر را وارد کنید. مثال: `/ban 1234567`")
        return
    try:
        target_id = int(context.args[0])
        db_ban_user(target_id)
        await update.message.reply_text(f"🚫 کاربر `{target_id}` با موفقیت مسدود شد.")
    except ValueError:
        await update.message.reply_text("❌ آیدی عددی وارد شده معتبر نیست!")

async def unban_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or update.effective_user.id != OWNER_ID:
        return
    if not context.args:
        await update.message.reply_text("❌ لطفاً آیدی عددی کاربر را وارد کنید. مثال: `/unban 1234567`")
        return
    try:
        target_id = int(context.args[0])
        db_unban_user(target_id)
        await update.message.reply_text(f"🟢 کاربر `{target_id}` با موفقیت از لیست مسدودیت خارج شد.")
    except ValueError:
        await update.message.reply_text("❌ آیدی عددی وارد شده معتبر نیست!")

def build_destination_keyboard(queue):
    buttons = [
        [InlineKeyboardButton("کانال AnimeLand_a (اصلی) 📢", callback_data="sendall_AnimeLand_a")],
        [InlineKeyboardButton("کانال AnimeLand_5 (دوبله) 🎙️", callback_data="sendall_AnimeLand_5")],
        [InlineKeyboardButton("کانال AnimeLand_7 (زیرنویس) ⭐️", callback_data="sendall_AnimeLand_7")],
        [InlineKeyboardButton("ارسال همه به هر ۳ کانال 🔥", callback_data="sendall_both_channels")],
        [InlineKeyboardButton("ارسال همه به خودِ بات 🤖", callback_data="sendall_self_bot")],
        [InlineKeyboardButton("🔍 مشاهده پیش‌نمایش کل صف (صفحه‌بندی)", callback_data="preview_page_0")],
        [InlineKeyboardButton("----------------------------------------", callback_data="none")]
    ]
    for idx, item in enumerate(queue, 1):
        if isinstance(item, list):
            type_emoji = f"📦 آلبوم ({len(item)} فایل)"
        else:
            type_map = {"photo": "📸 عکس", "video": "🎥 ویدیو", "document": "📂 فایل", "voice": "🎙️ ویس", "animation": "🎞️ گیف", "text": "📝 متن"}
            type_emoji = type_map.get(item["type"], "📦 رسانه")
        buttons.append([
            InlineKeyboardButton(f"📨 ارسال فایل {idx} ({type_emoji})", callback_data=f"target_single_{idx-1}"),
            InlineKeyboardButton(f"❌ حذف {idx}", callback_data=f"del_{idx-1}")
        ])
    buttons.append([InlineKeyboardButton("----------------- مدیریت حذف از کانال‌ها -----------------", callback_data="none")])
    buttons.append([
        InlineKeyboardButton("🗑️ کانال اول", callback_data="remallchan_AnimeLand_a"),
        InlineKeyboardButton("🗑️ کانال دوم", callback_data="remallchan_AnimeLand_5"),
        InlineKeyboardButton("🗑️ کانال سوم", callback_data="remallchan_AnimeLand_7")
    ])
    buttons.append([InlineKeyboardButton("🔥 حذف همه پست‌ها از هر ۳ کانال", callback_data="remallchan_both")])
    buttons.append([InlineKeyboardButton("----------------------------------------", callback_data="none")])
    buttons.append([InlineKeyboardButton("🗑️ پاک کردن کل صف انتظار", callback_data="clear_queue")])
    buttons.append([InlineKeyboardButton("❌ انصراف و لغو عملیات", callback_data="inline_cancel")])
    return InlineKeyboardMarkup(buttons)

def get_autodelete_keyboard():
    buttons = [
        [
            InlineKeyboardButton("⏱️ ۱ ساعت بعد", callback_data="autodel_3600"),
            InlineKeyboardButton("⏱️ ۳ ساعت بعد", callback_data="autodel_10800")
        ],
        [
            InlineKeyboardButton("⏱️ ۱۲ ساعت بعد", callback_data="autodel_43200"),
            InlineKeyboardButton("⏱️ ۲۴ ساعت بعد", callback_data="autodel_86400")
        ],
        [InlineKeyboardButton("❌ خیر (پست دائمی باشد)", callback_data="autodel_none")],
        [InlineKeyboardButton("🔙 بازگشت به منو", callback_data="back_to_menu")]
    ]
    return InlineKeyboardMarkup(buttons)

async def ask_channel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or user.id in db_get_banned_users():
        return
        
    cancel_keyboard = InlineKeyboardMarkup([[InlineKeyboardButton("❌ انصراف", callback_data="inline_cancel")]])

    if context.user_data is None:
        return

    if context.user_data.get("state") == "waiting_for_btn_text":
        context.user_data["custom_btn_text"] = update.message.text if update.message else ""
        context.user_data["state"] = "waiting_for_btn_url"
        if update.message:
            await update.message.reply_text("🔗 آدرس کامل لینک دکمه را ارسال کنید:", reply_markup=cancel_keyboard)
        return

    if context.user_data.get("state") == "waiting_for_btn_url":
        if not update.message or not update.message.text or not update.message.text.startswith(("http://", "https://")):
            if update.message:
                await update.message.reply_text("❌ آدرس نامعتبر است! مجدداً ارسال کنید:", reply_markup=cancel_keyboard)
            return
        context.user_data["custom_btn_url"] = update.message.text
        context.user_data["state"] = None
        await ask_autodelete_preference(update, context)
        return

    if context.user_data.get("state") == "waiting_for_schedule_time":
        if not update.message or not update.message.text:
            return
        try:
            minutes = int(update.message.text.strip())
            context.user_data["state"] = None
            await update.message.reply_text(f"⏰ فرآیند ارسال برای {minutes} دقیقه دیگر زمان‌بندی شد.")
            if tg_app.job_queue:
                tg_app.job_queue.run_once(
                    scheduled_sending_callback,
                    when=timedelta(minutes=minutes),
                    data={"chat_id": update.message.chat_id, "user_data_copy": context.user_data.copy()}
                )
            context.user_data.clear()
            return
        except ValueError:
            await update.message.reply_text("❌ لطفا عدد دقیقه را به صورت صحیح وارد کنید:", reply_markup=cancel_keyboard)
            return

    if not update.message:
        return

    if user.id not in db_get_allowed_users():
        admin_buttons = [[InlineKeyboardButton("✅ تایید دسترسی", callback_data=f"auth_accept_{user.id}"), InlineKeyboardButton("❌ رد درخواست", callback_data=f"auth_deny_{user.id}")]]
        await context.bot.send_message(chat_id=OWNER_ID, text=f"👤 **درخواست کاربر جدید:**\n\nنام: {user.full_name}\nآیدی: `{user.id}`", reply_markup=InlineKeyboardMarkup(admin_buttons), parse_mode="Markdown")
        await update.message.reply_text("⏳ درخواست شما برای ادمین ارسال شد...")
        return

    if "media_queue" not in context.user_data:
        context.user_data["media_queue"] = []

    file_id = None
    content_type = "text"
    
    if update.message.photo:
        file_id = update.message.photo[-1].file_id
        content_type = "photo"
    elif update.message.video:
        file_id = update.message.video.file_id
        content_type = "video"
    elif update.message.document:
        file_id = update.message.document.file_id
        content_type = "document"
    elif update.message.voice:
        file_id = update.message.voice.file_id
        content_type = "voice"
    elif update.message.animation:
        file_id = update.message.animation.file_id
        content_type = "animation"

    caption = update.message.caption or update.message.text or ""
    default_cap = db_get_setting("default_caption", "")
    if default_cap:
        caption = f"{caption}\n\n{default_cap}" if caption else default_cap

    entities = update.message.caption_entities or update.message.entities

    current_item = {
        "file_id": file_id,
        "caption": caption,
        "entities": entities,
        "type": content_type,
        "media_group_id": update.message.media_group_id
    }

    if update.message.media_group_id:
        queue = context.user_data["media_queue"]
        found_album = False
        for item in queue:
            if isinstance(item, list) and item[0]["media_group_id"] == update.message.media_group_id:
                item.append(current_item)
                found_album = True
                break
        if not found_album:
            context.user_data["media_queue"].append([current_item])
    else:
        context.user_data["media_queue"].append(current_item)

    total_files = len(context.user_data["media_queue"])
    buttons = [
        [InlineKeyboardButton("⚙️ مدیریت، مقصد و ارسال صف", callback_data="ask_destination")],
        [InlineKeyboardButton("🗑️ پاک کردن کل لیست موقت", callback_data="clear_queue")]
    ]
    await update.message.reply_text(f"📥 فایل با موفقیت در صف قرار گرفت. تعداد آیتم‌های صف: {total_files}", reply_markup=InlineKeyboardMarkup(buttons))

async def show_preview_page(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not context.user_data:
        return
    await query.answer()
    page = int(query.data.split("_")[2])
    queue = context.user_data.get("media_queue", [])
    
    if not queue:
        await query.message.reply_text("❌ لیست فایل‌ها خالی است!")
        return

    if page < 0 or page >= len(queue):
        return

    item = queue[page]
    text_info = f"🔍 **پیش‌نمایش آیتم شماره {page + 1} از {len(queue)} در صف**\n\n"
    
    nav_buttons = []
    if page > 0:
        nav_buttons.append(InlineKeyboardButton("⬅️ قبلی", callback_data=f"preview_page_{page - 1}"))
    if page < len(queue) - 1:
        nav_buttons.append(InlineKeyboardButton("بعدی ➡️", callback_data=f"preview_page_{page + 1}"))
    
    keyboard = [nav_buttons, [InlineKeyboardButton("🔙 بازگشت به منو", callback_data="back_to_menu")]]
    reply_markup = InlineKeyboardMarkup(keyboard)

    try:
        await query.message.delete()
    except:
        pass

    if isinstance(item, list):
        await query.message.reply_text(f"{text_info}📦 این آیتم یک آلبوم حاوی {len(item)} فایل است. (پیش‌نمایش متنی کپشن اول): \n\n{item[0]['caption']}", reply_markup=reply_markup)
    else:
        if item["type"] == "text":
            await context.bot.send_message(chat_id=query.message.chat_id, text=text_info + (item['caption'] or ''), reply_markup=reply_markup, entities=item.get("entities"))
        elif item["type"] == "photo":
            await context.bot.send_photo(chat_id=query.message.chat_id, photo=item["file_id"], caption=text_info + (item['caption'] or ''), reply_markup=reply_markup, caption_entities=item.get("entities"))
        elif item["type"] == "video":
            await context.bot.send_video(chat_id=query.message.chat_id, video=item["file_id"], caption=text_info + (item['caption'] or ''), reply_markup=reply_markup, caption_entities=item.get("entities"))
        elif item["type"] == "document":
            await context.bot.send_document(chat_id=query.message.chat_id, document=item["file_id"], caption=text_info + (item['caption'] or ''), reply_markup=reply_markup, caption_entities=item.get("entities"))
        elif item["type"] == "voice":
            await context.bot.send_voice(chat_id=query.message.chat_id, voice=item["file_id"], caption=text_info + (item['caption'] or ''), reply_markup=reply_markup, caption_entities=item.get("entities"))
        elif item["type"] == "animation":
            await context.bot.send_animation(chat_id=query.message.chat_id, animation=item["file_id"], caption=text_info + (item['caption'] or ''), reply_markup=reply_markup, caption_entities=item.get("entities"))

async def ask_autodelete_preference(update_or_query, context: ContextTypes.DEFAULT_TYPE):
    msg_text = "🗑️ **تنظیم تایمر حذف خودکار پست:**\n\nآیا دوست دارید این پست پس از ارسال حذف شود؟"
    keyboard = get_autodelete_keyboard()
    try:
        if hasattr(update_or_query, "message") and update_or_query.message:
            await update_or_query.message.reply_text(msg_text, reply_markup=keyboard)
        else:
            await update_or_query.reply_text(msg_text, reply_markup=keyboard)
    except:
        pass

async def handle_autodelete_choice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not context.user_data:
        return
    await query.answer()
    data = query.data
    context.user_data["autodelete_seconds"] = None if data == "autodel_none" else int(data.split("_")[1])
    try:
        await query.message.delete()
    except:
        pass
    
    buttons = [
        [InlineKeyboardButton("🚀 ارسال فوری همین الان", callback_data="confirm_direct_send")],
        [InlineKeyboardButton("⏰ زمان‌بندی ارسال (بر حسب دقیقه)", callback_data="schedule_send")],
        [InlineKeyboardButton("🔙 بازگشت به منو", callback_data="back_to_menu")]
    ]
    await query.message.reply_text("⏱️ نوع زمان‌بندی ارسال را انتخاب کنید:", reply_markup=InlineKeyboardMarkup(buttons))

async def handle_schedule_trigger(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not context.user_data:
        return
    await query.answer()
    context.user_data["state"] = "waiting_for_schedule_time"
    await query.message.reply_text("⏱️ لطفا مشخص کنید چند دقیقه دیگر ارسال انجام شود؟ (یک عدد به انگلیسی بفرستید):", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت به منو", callback_data="back_to_menu")]]))

async def confirm_direct_send(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not context.user_data:
        return
    await query.answer()
    try:
        await query.message.delete()
    except:
        pass
    await query.message.reply_text("🚀 فرآیند ارسال مستقیم با سیستم آنتی‌فلود آغاز شد...")
    await execute_actual_sending(context.bot, context.user_data, query.message.chat_id)
    context.user_data.clear()

async def scheduled_sending_callback(context: ContextTypes.DEFAULT_TYPE):
    job = context.job
    if not job or not job.data:
        return
    chat_id = job.data["chat_id"]
    user_data_copy = job.data["user_data_copy"]
    
    try:
        await context.bot.send_message(chat_id=chat_id, text="⏰ زمان‌بندی فرا رسید؛ فرآیند ارسال آنتی‌فلود آغاز شد...")
        await execute_actual_sending(context.bot, user_data_copy, chat_id)
    except Exception as e:
        logging.error(f"Error in scheduled sending execution: {e}")

async def handle_auth_buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or query.from_user.id != OWNER_ID:
        return
    await query.answer()
    action, _, target_id = query.data.split("_")[1:4]
    target_id = int(target_id)

    if action == "accept":
        db_add_allowed_user(target_id)
        await query.edit_message_text(f"✅ دسترسی کاربر `{target_id}` تایید شد.")
        try:
            await context.bot.send_message(chat_id=target_id, text="🎉 دسترسی شما تایید شد.")
        except:
            pass
    elif action == "deny":
        db_ban_user(target_id)
        await query.edit_message_text(f"❌ کاربر `{target_id}` مسدود شد.")

async def manage_admins(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or update.effective_user.id != OWNER_ID:
        return
    other_admins = [uid for uid in db_get_allowed_users() if uid != OWNER_ID]
    if not other_admins:
        await update.message.reply_text("👤 ادمین دیگری وجود ندارد.")
        return
    buttons = []
    for admin_id in other_admins:
        buttons.append([
            InlineKeyboardButton(f"👤 ادمین: {admin_id}", callback_data="none"),
            InlineKeyboardButton("❌ لغو دسترسی", callback_data=f"removeadmin_{admin_id}")
        ])
    await update.message.reply_text("👥 لیست ادمین‌ها:", reply_markup=InlineKeyboardMarkup(buttons))

async def handle_remove_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or query.from_user.id != OWNER_ID:
        return
    await query.answer()
    admin_id = int(query.data.split("_")[1])
    db_remove_allowed_user(admin_id)
    await query.edit_message_text(f"🗑️ دسترسی ادمین `{admin_id}` لغو شد.")

async def ask_destination(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in db_get_allowed_users():
        return
    query = update.callback_query
    if not query or not context.user_data:
        return
    await query.answer()
    queue = context.user_data.get("media_queue", [])
    if not queue:
        await query.message.reply_text("❌ لیست فایل‌ها خالی است!")
        return
    try:
        await query.message.delete()
    except:
        pass
    await query.message.reply_text(f"🎯 تعداد {len(queue)} رسانه/آلبوم در صف قرار دارد. مقصد:", reply_markup=build_destination_keyboard(queue))

async def handle_selection(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not context.user_data or update.effective_user.id not in db_get_allowed_users():
        return
    await query.answer()
    context.user_data["send_action"] = query.data
    buttons = [
        [InlineKeyboardButton("📢 کانال AnimeLand_a", callback_data="channel_AnimeLand_a")],
        [InlineKeyboardButton("🎙️ کانال AnimeLand_5", callback_data="channel_AnimeLand_5")],
        [InlineKeyboardButton("⭐ کانال AnimeLand_7", callback_data="channel_AnimeLand_7")],
        [InlineKeyboardButton("🔥 ارسال به هر ۳ کانال", callback_data="channel_both_channels")],
        [InlineKeyboardButton("🤖 خودِ بات", callback_data="channel_self_bot")],
        [InlineKeyboardButton("🔙 بازگشت به منو", callback_data="back_to_menu")]
    ]
    await query.message.reply_text("کانال مقصد را انتخاب کنید:", reply_markup=InlineKeyboardMarkup(buttons))

async def process_and_send(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not context.user_data or update.effective_user.id not in db_get_allowed_users():
        return
    await query.answer()
    context.user_data["final_target_choice"] = query.data.replace("channel_", "").replace("sendall_", "")
    context.user_data["sendall_trigger"] = query.data.startswith("sendall_")

    buttons = [
        [InlineKeyboardButton("✅ بله، اضافه شود", callback_data="add_custom_btn_yes")],
        [InlineKeyboardButton("❌ خیر، بدون دکمه اضافه", callback_data="add_custom_btn_no")],
        [InlineKeyboardButton("⚡ بفرست مستقیم", callback_data="direct_send_now")],
        [InlineKeyboardButton("🔙 بازگشت به منو", callback_data="back_to_menu")]
    ]
    await query.message.reply_text("🔗 آیا مایل به افزودن دکمه شیشه‌ای دلخواه هستید؟", reply_markup=InlineKeyboardMarkup(buttons))

async def handle_direct_send(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not context.user_data:
        return
    await query.answer()
    context.user_data["custom_btn_text"] = None
    context.user_data["custom_btn_url"] = None
    context.user_data["state"] = None
    try:
        await query.message.delete()
    except:
        pass
    await ask_autodelete_preference(query, context)

async def handle_custom_btn_decision(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not context.user_data:
        return
    await query.answer()
    if query.data == "add_custom_btn_yes":
        context.user_data["state"] = "waiting_for_btn_text"
        cancel_keyboard = InlineKeyboardMarkup([[InlineKeyboardButton("❌ انصراف", callback_data="inline_cancel")]])
        await query.message.reply_text("📝 متن روی دکمه را ارسال کنید:", reply_markup=cancel_keyboard)
    else:
        context.user_data["custom_btn_text"] = None
        context.user_data["custom_btn_url"] = None
        await ask_autodelete_preference(query, context)

async def back_to_menu_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not context.user_data:
        return
    await query.answer()
    context.user_data["state"] = None
    queue = context.user_data.get("media_queue", [])
    try:
        await query.message.delete()
    except:
        pass
    await query.message.reply_text(f"🎯 مدیریت صف انتظار (تعداد آیتم موجود: {len(queue)}):", reply_markup=build_destination_keyboard(queue))

async def execute_actual_sending(bot, data_source: dict, report_chat_id):
    if not data_source:
        return
    await SEND_LOCK.acquire()
    try:
        choice = data_source.get("final_target_choice")
        sendall_trigger = data_source.get("sendall_trigger")
        action = data_source.get("send_action", "")
        btn_text = data_source.get("custom_btn_text")
        btn_url = data_source.get("custom_btn_url")
        autodelete_seconds = data_source.get("autodelete_seconds")

        targets = []
        if choice == "self_bot":
            targets = [report_chat_id]
        elif choice == "both_channels":
            targets = [CHANNELS["AnimeLand_a"], CHANNELS["AnimeLand_5"], CHANNELS["AnimeLand_7"]]
        else:
            targets = [CHANNELS.get(choice)] if CHANNELS.get(choice) else []

        if not targets:
            return

        if sendall_trigger:
            action = "target_all"

        queue = data_source.get("media_queue", [])
        if not queue:
            try:
                await bot.send_message(chat_id=report_chat_id, text="❌ لیست صف انتظار خالی است!")
            except:
                pass
            return

        files_to_send = []
        if action == "target_all":
            files_to_send = list(queue)
        elif action.startswith("target_single_"):
            try:
                idx = int(action.split("_")[2])
                if idx < len(queue):
                    files_to_send = [queue[idx]]
            except:
                pass

        INSTA_YT_BUTTONS = [
            [InlineKeyboardButton("Instagram", url="https://www.instagram.com/za609025?igsh=cDR5azlvNnB0NDg4")],
            [InlineKeyboardButton("YouTube", url="https://youtube.com/@anime_823-k3f?si=8OwJ8zVhP95xUWVa")]
        ]
        current_buttons = [row.copy() for row in INSTA_YT_BUTTONS]
        if btn_text and btn_url:
            current_buttons.insert(0, [InlineKeyboardButton(btn_text, url=btn_url)])
        reply_markup = InlineKeyboardMarkup(current_buttons)

        success_count = 0
        failed_count = 0
        try:
            total_history_sent = int(db_get_setting("total_sent_count", "0"))
        except:
            total_history_sent = 0

        for idx, item in enumerate(files_to_send):
            if idx > 0:
                await asyncio.sleep(3)

            log_id = f"f_{int(datetime.now().timestamp())}_{success_count}"
            current_log_dict = {}

            if isinstance(item, list):
                for chat_target in targets:
                    media_group = []
                    temp_paths = []
                    watermarked_paths = []
                    try:
                        for sub_idx, sub_item in enumerate(item):
                            caption_field = sub_item["caption"] if sub_idx == 0 else ""
                            entities_field = sub_item["entities"] if sub_idx == 0 else None
                            
                            if sub_item["type"] == "photo":
                                file_obj = await bot.get_file(sub_item["file_id"])
                                t_path = f"/home/Sorryme/temp_{sub_idx}_{sub_item['file_id']}.jpg"
                                await file_obj.download_to_drive(t_path)
                                temp_paths.append(t_path)
                                w_file = add_watermark(t_path)
                                watermarked_paths.append(w_file)
                                media_group.append(InputMediaPhoto(media=open(w_file, "rb"), caption=caption_field, caption_entities=entities_field))
                            elif sub_item["type"] == "video":
                                media_group.append(InputMediaVideo(media=sub_item["file_id"], caption=caption_field, caption_entities=entities_field))
                            elif sub_item["type"] == "document":
                                media_group.append(InputMediaDocument(media=sub_item["file_id"], caption=caption_field, caption_entities=entities_field))

                        if media_group:
                            media_group[0].reply_markup = reply_markup
                            sent_msgs = await bot.send_media_group(chat_id=chat_target, media=media_group)
                            success_count += 1
                            total_history_sent += 1
                            
                            is_channel = isinstance(chat_target, str) and chat_target.startswith("@")
                            if is_channel and sent_msgs:
                                chan_key = "AnimeLand_a" if chat_target == "@AnimeLand_a" else "AnimeLand_5" if chat_target == "@AnimeLand_5" else "AnimeLand_7"
                                current_log_dict[chan_key] = sent_msgs[0].message_id
                                
                                if autodelete_seconds is not None and tg_app.job_queue:
                                    for sm in sent_msgs:
                                        tg_app.job_queue.run_once(auto_delete_post_callback, when=autodelete_seconds, data={"chat_id": chat_target, "message_id": sm.message_id, "log_id": log_id, "chan_key": chan_key})
                    except Exception as e:
                        failed_count += 1
                        await report_error_to_owner(bot, "execute_actual_sending_album", e, traceback.format_exc())
                    finally:
                        for p in temp_paths:
                            if os.path.exists(p): 
                                try: os.remove(p)
                                except: pass
                        for p in watermarked_paths:
                            if os.path.exists(p): 
                                try: os.remove(p)
                                except: pass
            else:
                for chat_target in targets:
                    is_channel = isinstance(chat_target, str) and chat_target.startswith("@")
                    final_caption = item["caption"]
                    msg_entities = item.get("entities")
                    try:
                        sent_msg = None
                        if item["type"] == "text":
                            sent_msg = await bot.send_message(chat_id=chat_target, text=final_caption or "", reply_markup=reply_markup, entities=msg_entities)
                        elif item["type"] == "photo":
                            file_obj = await bot.get_file(item["file_id"])
                            temp_path = f"/home/Sorryme/temp_{item['file_id']}.jpg"
                            await file_obj.download_to_drive(temp_path)
                            watermarked_file = add_watermark(temp_path)
                            with open(watermarked_file, "rb") as photo_file:
                                sent_msg = await bot.send_photo(chat_id=chat_target, photo=photo_file, caption=final_caption, reply_markup=reply_markup, caption_entities=msg_entities)
                            if os.path.exists(temp_path): 
                                try: os.remove(temp_path)
                                except: pass
                            if os.path.exists(watermarked_file): 
                                try: os.remove(watermarked_file)
                                except: pass
                        elif item["type"] == "video":
                            sent_msg = await bot.send_video(chat_id=chat_target, video=item["file_id"], caption=final_caption, reply_markup=reply_markup, caption_entities=msg_entities)
                        elif item["type"] == "document":
                            sent_msg = await bot.send_document(chat_id=chat_target, document=item["file_id"], caption=final_caption, reply_markup=reply_markup, caption_entities=msg_entities)
                        elif item["type"] == "voice":
                            sent_msg = await bot.send_voice(chat_id=chat_target, voice=item["file_id"], caption=final_caption, reply_markup=reply_markup, caption_entities=msg_entities)
                        elif item["type"] == "animation":
                            sent_msg = await bot.send_animation(chat_id=chat_target, animation=item["file_id"], caption=final_caption, reply_markup=reply_markup, caption_entities=msg_entities)

                        success_count += 1
                        total_history_sent += 1

                        if is_channel and sent_msg:
                            chan_key = "AnimeLand_a" if chat_target == "@AnimeLand_a" else "AnimeLand_5" if chat_target == "@AnimeLand_5" else "AnimeLand_7"
                            current_log_dict[chan_key] = sent_msg.message_id

                            if autodelete_seconds is not None and tg_app.job_queue:
                                tg_app.job_queue.run_once(auto_delete_post_callback, when=autodelete_seconds, data={"chat_id": chat_target, "message_id": sent_msg.message_id, "log_id": log_id, "chan_key": chan_key})
                    except Exception as e:
                        failed_count += 1
                        await report_error_to_owner(bot, f"execute_actual_sending_{item['type']}", e, traceback.format_exc())

            if current_log_dict:
                db_save_sent_log(log_id, current_log_dict)
                view_buttons = []
                view_row = [InlineKeyboardButton(f"👁️ {k}", url=f"https://t.me/{k}/{v}") for k, v in current_log_dict.items()]
                if view_row: view_buttons.append(view_row)
                
                delete_row = [InlineKeyboardButton(f"🗑️ حذف {k.split('_')[1]}", callback_data=f"rempost:{k}:{log_id}") for k in current_log_dict.keys()]
                if delete_row: view_buttons.append(delete_row)
                if len(current_log_dict) > 1:
                    view_buttons.append([InlineKeyboardButton("🔥 حذف از هر ۳ کانال", callback_data=f"rempost:both:{log_id}")])

                try:
                    await bot.send_message(chat_id=report_chat_id, text="📥 **پست جدید با موفقیت ارسال شد:**", reply_markup=InlineKeyboardMarkup(view_buttons))
                except:
                    pass

        db_set_setting("total_sent_count", total_history_sent)
        report = f"📊 **گزارش نهایی ارسال گروهی:**\n\n✅ موفق: {success_count} پست\n" + (f"❌ ناموفق: {failed_count} پست" if failed_count > 0 else "")
        try:
            await bot.send_message(chat_id=report_chat_id, text=report, parse_mode="Markdown")
        except:
            pass
        
    finally:
        SEND_LOCK.release()

async def auto_delete_post_callback(context: ContextTypes.DEFAULT_TYPE):
    if not context.job or not context.job.data:
        return
    data = context.job.data
    try:
        await context.bot.delete_message(chat_id=data["chat_id"], message_id=data["message_id"])
        current_logs = db_get_sent_log(data["log_id"])
        if data["chan_key"] in current_logs:
            del current_logs[data["chan_key"]]
        if current_logs:
            db_save_sent_log(data["log_id"], current_logs)
        else:
            db_delete_sent_log(data["log_id"])
    except Exception as e:
        logging.error(f"Failed to auto delete message: {e}")

async def handle_remove_single_post(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or update.effective_user.id not in db_get_allowed_users():
        return
    await query.answer()
    _, target_chan, log_id = query.data.split(":")

    current_logs = db_get_sent_log(log_id)
    if not current_logs:
        await query.edit_message_text("❌ اطلاعات این پست در دیتابیس یافت نشد.")
        return

    channels_to_delete = ["AnimeLand_a", "AnimeLand_5", "AnimeLand_7"] if target_chan == "both" else [target_chan]
    success_any = False

    for chan in channels_to_delete:
        if chan in current_logs:
            msg_id = current_logs[chan]
            try:
                await context.bot.delete_message(chat_id=CHANNELS[chan], message_id=msg_id)
                del current_logs[chan]
                success_any = True
            except:
                pass

    if success_any:
        if current_logs:
            db_save_sent_log(log_id, current_logs)
        else:
            db_delete_sent_log(log_id)
        await query.edit_message_text("🗑️ پست مورد نظر حذف شد.")
    else:
        await query.edit_message_text("❌ خطا در حذف پست یا پیام قبلاً حذف شده است.")

async def handle_remove_all_posts(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or update.effective_user.id not in db_get_allowed_users():
        return
    await query.answer()
    target_chan = query.data.replace("remallchan_", "")

    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("SELECT log_id, channels_json FROM sent_logs")
        all_logs = cursor.fetchall()
        conn.close()
    except:
        all_logs = []

    if not all_logs:
        await query.message.reply_text("❌ هیچ پستی در دیتابیس یافت نشد!")
        return

    channels_to_delete = ["AnimeLand_a", "AnimeLand_5", "AnimeLand_7"] if target_chan == "both" else [target_chan]
    deleted_count = 0

    for log_id, channels_json in all_logs:
        current_logs = json.loads(channels_json)
        for chan in list(current_logs.keys()):
            if chan in channels_to_delete:
                msg_id = current_logs[chan]
                try:
                    await context.bot.delete_message(chat_id=CHANNELS[chan], message_id=msg_id)
                    del current_logs[chan]
                    deleted_count += 1
                except:
                    pass
        if current_logs:
            db_save_sent_log(log_id, current_logs)
        else:
            db_delete_sent_log(log_id)

    await query.message.reply_text(f"🧹 تعداد {deleted_count} پیام از کانال‌ها حذف گردید.")

async def handle_inline_deletion(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not context.user_data or update.effective_user.id not in db_get_allowed_users():
        return
    idx = int(query.data.split("_")[1])
    if "media_queue" in context.user_data and len(context.user_data["media_queue"]) > idx:
        context.user_data["media_queue"].pop(idx)
        await query.answer("رسانه از صف موقت حذف شد.")
        queue = context.user_data.get("media_queue", [])
        if not queue:
            await query.edit_text("🗑️ تمام رسانه‌های صف پاک شدند.")
            return
        await query.edit_text(f"❌ فایل حذف شد. صف فعلی شامل {len(queue)} فایل:", reply_markup=build_destination_keyboard(queue))

async def clear_queue(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not context.user_data or update.effective_user.id not in db_get_allowed_users():
        return
    await query.answer()
    context.user_data.clear()
    await query.message.reply_text("🗑️ لیست صف موقت کاملاً پاک شد.")

# --- پیاده‌سازی بخش لوپ اصلی و پروکسی و فریم‌ورک Flask برای پایتون‌انی‌ویر ---

# ۱. ساخت ریکوئست با پروکسی اجباری برای کاربران رایگان سایت (اصلاح کلمه کلیدی proxy_url به proxy)
request_configuration = HTTPXRequest(
    proxy="http://proxy.server:3128",  
    connect_timeout=30.0,
    read_timeout=30.0
)

# ۲. بیلد کردن اپلیکیشن تلگرام بدون متدهای استارتاپ مزاحم لانگ‌پولینگ
tg_app = Application.builder().token(TOKEN).request(request_configuration).build()

tg_app.add_handler(CommandHandler("admins", manage_admins))
tg_app.add_handler(CommandHandler("stats", stats_command))
tg_app.add_handler(CommandHandler("cancel", cancel_command))
tg_app.add_handler(CommandHandler("ban", ban_command))
tg_app.add_handler(CommandHandler("unban", unban_command))
tg_app.add_handler(CommandHandler("setcaption", set_default_caption))
tg_app.add_handler(CallbackQueryHandler(clear_queue, pattern="^clear_queue$"))
tg_app.add_handler(CallbackQueryHandler(handle_inline_deletion, pattern="^del_"))
tg_app.add_handler(CallbackQueryHandler(ask_destination, pattern="^ask_destination$"))
tg_app.add_handler(CallbackQueryHandler(show_preview_page, pattern="^preview_page_"))
tg_app.add_handler(CallbackQueryHandler(handle_selection, pattern="^(target_all|target_single_)"))
tg_app.add_handler(CallbackQueryHandler(handle_auth_buttons, pattern="^auth_"))
tg_app.add_handler(CallbackQueryHandler(handle_remove_admin, pattern="^removeadmin_"))
tg_app.add_handler(CallbackQueryHandler(handle_remove_single_post, pattern="^rempost:"))
tg_app.add_handler(CallbackQueryHandler(handle_remove_all_posts, pattern="^remallchan_"))
tg_app.add_handler(CallbackQueryHandler(handle_custom_btn_decision, pattern="^add_custom_btn_"))
tg_app.add_handler(CallbackQueryHandler(handle_direct_send, pattern="^direct_send_now$"))
tg_app.add_handler(CallbackQueryHandler(handle_autodelete_choice, pattern="^autodel_"))
tg_app.add_handler(CallbackQueryHandler(inline_cancel_callback, pattern="^inline_cancel$"))
tg_app.add_handler(CallbackQueryHandler(back_to_menu_callback, pattern="^back_to_menu$"))
tg_app.add_handler(CallbackQueryHandler(handle_schedule_trigger, pattern="^schedule_send$"))
tg_app.add_handler(CallbackQueryHandler(confirm_direct_send, pattern="^confirm_direct_send$"))
tg_app.add_handler(CallbackQueryHandler(process_and_send, pattern="^(channel_|sendall_)"))
tg_app.add_handler(MessageHandler(filters.ALL & ~filters.COMMAND, ask_channel))
tg_app.add_error_handler(global_error_handler)

# ۳. راه‌اندازی سرور Flask برای دریافت آپدیت‌ها
flask_web_app = Flask(__name__)

@flask_web_app.route('/webhook', methods=['POST'])
def webhook_handler():
    """ این تابع درخواست‌های ارسالی تلگرام را می‌گیرد و داخل ساختار ربات پردازش می‌کند """
    try:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        
        # مقداردهی اولیه ربات اگر بار اول باشد
        if not tg_app.updater:
            loop.run_until_complete(tg_app.initialize())
            loop.run_until_complete(tg_app.bot.set_webhook(url=WEBHOOK_URL))
            
        update_data = request.get_json(force=True)
        tg_update = Update.de_json(update_data, tg_app.bot)
        
        loop.run_until_complete(tg_app.process_update(tg_update))
        return "OK", 200
    except Exception as e:
        logging.error(f"Error inside Flask Webhook route: {e}")
        return "ERROR", 500

if __name__ == "__main__":
    # روی خودِ هاست اصلی پایتون‌انی‌ویر نباید متد run() لوکال اجرا شود.
    
