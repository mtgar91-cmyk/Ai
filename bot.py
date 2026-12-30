import html
import io
import json
import os
import threading
import time

import requests
import telebot
from telebot.types import InlineKeyboardButton as Button, InlineKeyboardMarkup

# ============ املأ هذني فقط ============
BOT_TOKEN = "8455892747:AAHFnduKeGrlGFQfcWiFRQAOLrkG30Mgvgk"   # من BotFather، وخلي علامات التنصيص
OWNER_ID = 7323316462             # رقم معرفك (دز /id للبوت حتى تعرفه)
# =======================================

OLLAMA = "http://127.0.0.1:11434/api/"  # النموذج يشتغل على نفس الجهاز
MODELS = ["qwen3.5:4b", "qwen3.5:2b", "qwen3.5:9b"]
PROMPTS = {
    "chat": "أنت مساعد ذكي. جاوب بالعربي بوضوح واختصار، وبدون جداول. لا تخترع معلومات.",
    "code": "أنت مبرمج خبير. اشرح بالعربي باختصار، واكتب كوداً كاملاً داخل ``` مع اسم اللغة.",
}
DATA_FILE = "data.json"

bot = telebot.TeleBot(BOT_TOKEN)
lock = threading.Lock()
histories, modes, waiting = {}, {}, {}

data = {"users": [], "banned": [], "messages": 0, "enabled": True,
        "model": MODELS[0], "extra": ""}
if os.path.exists(DATA_FILE):
    with open(DATA_FILE, encoding="utf-8") as f:
        data.update(json.load(f))


def save():
    with lock:
        with open(DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)


def keyboard(*rows):
    markup = InlineKeyboardMarkup()
    for row in rows:
        markup.row(*[Button(text, callback_data=key) for text, key in row])
    return markup


def main_menu(user_id):
    rows = [[("💬 دردشة", "chat"), ("💻 برمجة", "code")],
            [("🗑 محادثة جديدة", "new"), ("ℹ️ مساعدة", "help")]]
    if user_id == OWNER_ID:
        rows.append([("👑 لوحة التحكم", "panel")])
    return keyboard(*rows)


def owner_panel():
    state = "⏸ إيقاف البوت" if data["enabled"] else "▶️ تشغيل البوت"
    return keyboard(
        [("📊 إحصائيات", "stats"), ("📢 إذاعة", "ask:broadcast")],
        [("🧠 تغيير النموذج", "model"), ("📝 التعليمات", "ask:extra")],
        [("🚫 حظر", "ask:ban"), ("✅ فك الحظر", "ask:unban")],
        [(state, "toggle"), ("🔙 رجوع", "home")],
    )


@bot.message_handler(commands=["start"], chat_types=["private"])
def start(message):
    user_id = message.from_user.id
    if user_id not in data["users"]:
        data["users"].append(user_id)
        save()
    waiting.pop(user_id, None)
    bot.send_message(user_id, "هلا بيك 👋 اختار من القائمة أو اكتب سؤالك.",
                     reply_markup=main_menu(user_id))


@bot.message_handler(commands=["id"], chat_types=["private"])
def show_id(message):
    bot.reply_to(message, f"معرفك: {message.from_user.id}")


@bot.callback_query_handler(func=lambda call: True)
def buttons(call):
    user_id, key = call.from_user.id, call.data
    bot.answer_callback_query(call.id)
    say = lambda text, markup=None: bot.send_message(user_id, text, reply_markup=markup)

    if key in PROMPTS:
        modes[user_id] = key
        histories.pop(user_id, None)
        say("وضع البرمجة، اكتب طلبك 💻" if key == "code" else "وضع الدردشة 💬")
    elif key == "new":
        histories.pop(user_id, None)
        say("بدأنا محادثة جديدة.")
    elif key == "help":
        say("اكتب سؤالك مباشرة. للأكواد اختار (برمجة). /start للقائمة.")
    elif key == "home":
        say("القائمة الرئيسية", main_menu(user_id))
    elif user_id != OWNER_ID:
        return
    elif key == "panel":
        say("👑 لوحة التحكم", owner_panel())
    elif key == "stats":
        say(f"المستخدمين: {len(data['users'])}\nالرسائل: {data['messages']}\n"
            f"المحظورين: {len(data['banned'])}\nالنموذج: {data['model']}")
    elif key == "toggle":
        data["enabled"] = not data["enabled"]
        save()
        say("تم ✅", owner_panel())
    elif key == "model":
        say("اختار النموذج", keyboard(*[[(m, f"set:{m}")] for m in MODELS]))
    elif key.startswith("set:"):
        say("جاري تنزيل النموذج، انتظر...")
        try:
            requests.post(OLLAMA + "pull", json={"model": key[4:], "stream": False},
                          timeout=1800).raise_for_status()
        except requests.RequestException:
            return say("ما كدرت أنزله.", owner_panel())
        data["model"] = key[4:]
        save()
        say("تغير النموذج ✅", owner_panel())
    elif key.startswith("ask:"):
        waiting[user_id] = key[4:]
        prompts = {"broadcast": "دز نص الإذاعة", "ban": "دز معرف المستخدم للحظر",
                   "unban": "دز معرف المستخدم لفك الحظر",
                   "extra": "دز التعليمات أو المعلومات الجديدة (أو - للمسح)"}
        say(prompts[key[4:]] + "\nللإلغاء: /cancel")


def owner_input(message, action):
    text = message.text.strip()
    if text == "/cancel":
        result = "تم الإلغاء."
    elif action == "broadcast":
        sent = 0
        for user_id in data["users"]:
            try:
                bot.send_message(user_id, text)
                sent += 1
            except Exception:
                pass
            time.sleep(0.05)
        result = f"وصلت إلى {sent} مستخدم."
    elif action == "extra":
        data["extra"] = "" if text == "-" else text[:3000]
        result = "انحفظت ✅"
    elif not text.isdigit():
        result = "المعرف لازم يكون أرقام."
    else:
        target = int(text)
        if action == "ban" and target != OWNER_ID and target not in data["banned"]:
            data["banned"].append(target)
        elif action == "unban" and target in data["banned"]:
            data["banned"].remove(target)
        result = "تم ✅"
    save()
    bot.send_message(message.chat.id, result, reply_markup=owner_panel())


def ask_ai(history, mode):
    system = PROMPTS[mode] + ("\n" + data["extra"] if data["extra"] else "")
    response = requests.post(OLLAMA + "chat", timeout=900, json={
        "model": data["model"],
        "messages": [{"role": "system", "content": system}] + history,
        "stream": False,
        "think": False,
        "options": {"num_ctx": 8192, "num_predict": 1500},
    })
    response.raise_for_status()
    return response.json()["message"]["content"].strip()


def send_reply(chat_id, reply):
    """يرسل الكلام كنص، والأكواد بمربع قابل للنسخ (أو كملف إذا طويلة)."""
    for index, part in enumerate(reply.split("```")):
        if index % 2 == 0:
            for i in range(0, len(part.strip()), 4000):
                bot.send_message(chat_id, part.strip()[i:i + 4000])
            continue
        language, _, code = part.partition("\n")
        code = code.strip("\n") or language
        if len(code) > 3500:
            ext = {"python": "py", "javascript": "js", "html": "html"}.get(language.strip(), "txt")
            file = io.BytesIO(code.encode("utf-8"))
            file.name = f"code.{ext}"
            bot.send_document(chat_id, file)
        else:
            bot.send_message(chat_id, f"<pre>{html.escape(code)}</pre>", parse_mode="HTML")


@bot.message_handler(content_types=["text"], chat_types=["private"])
def chat(message):
    user_id = message.from_user.id
    if user_id == OWNER_ID and user_id in waiting:
        return owner_input(message, waiting.pop(user_id))
    if user_id in data["banned"]:
        return
    if not data["enabled"] and user_id != OWNER_ID:
        return bot.reply_to(message, "البوت متوقف مؤقتاً.")

    if user_id not in data["users"]:
        data["users"].append(user_id)
    data["messages"] += 1
    save()
    bot.send_chat_action(user_id, "typing")

    history = histories.get(user_id, []) + [{"role": "user", "content": message.text}]
    history = history[-6:]
    while len(history) > 1 and sum(len(m["content"]) for m in history) > 8000:
        history.pop(0)
    try:
        reply = ask_ai(history, modes.get(user_id, "chat"))
    except Exception as error:
        print("Error:", type(error).__name__)
        return bot.reply_to(message, "صار خلل، حاول مرة ثانية.")

    histories[user_id] = history + [{"role": "assistant", "content": reply}]
    send_reply(user_id, reply or "ما طلع عندي جواب.")


print("البوت شغال", flush=True)
bot.infinity_polling()
