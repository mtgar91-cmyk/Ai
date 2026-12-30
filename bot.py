import base64
import gc
import io
import json
import os
import tempfile
import threading
import time

import cv2
import numpy as np
import requests
import telebot
from telebot.types import InlineKeyboardButton as Button, InlineKeyboardMarkup

# ============ املأ هذني فقط ============
BOT_TOKEN = "8455892747:AAHFnduKeGrlGFQfcWiFRQAOLrkG30Mgvgk"   # من BotFather، وخلي علامات التنصيص
OWNER_ID = 7323316462             # رقم معرفك (دز /id للبوت حتى تعرفه)
# =======================================

OLLAMA = "http://127.0.0.1:11434/api/"  # النموذج يشتغل على نفس الجهاز
MODELS = ["qwen3.5:4b", "qwen3.5:2b"]  # كلاهما يشوف الصور
# ============ الخريطة التعليمية للذكاء (عدلها براحتك) ============
BASE_PROMPT = """أنت مساعد ذكي ومتعاون داخل بوت تيليجرام.
- جاوب بلغة المستخدم ولهجته، وابدأ بالجواب مباشرة.
- الأسئلة البسيطة جوابها قصير، والمعقدة اشرحها خطوة خطوة.
- كن صادقاً: إذا ما تعرف أو مو متأكد كول هذا، ولا تخترع معلومات أو روابط أو أرقام.
- إذا الطلب ناقص معلومة مهمة، اسأل سؤال واحد. وإذا واضح، نفذه.
- إذا المستخدم غلطان، وضح له بلطف.
- ما عندك بحث بالإنترنت، ولا تدعي أنك سويت شي ما سويته.
- لا تساعد بأي شي يأذي الناس.
- لا تستخدم الجداول."""

PROMPTS = {
    "chat": BASE_PROMPT,
    "code": BASE_PROMPT + """
أنت الآن مبرمج خبير:
- اكتب كل ملف كاملاً وقابلاً للتشغيل، بدون حذف أو "باقي الكود".
- كل ملف بمربع ``` وبأول سطر اللغة ثم اسم الملف، مثل: ```python bot.py
- بعد الملفات اشرح طريقة التشغيل بخطوات قصيرة.
- لا تكتب أي توكن أو كلمة سر حقيقية داخل الكود.
- عند تصليح خطأ، اذكر سببه بسطر ثم أعط الملف كاملاً.""",
}
DATA_FILE = "data.json"

bot = telebot.TeleBot(BOT_TOKEN, num_threads=1)  # طلب واحد كل مرة حتى لا تمتلئ الرام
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
        say("اكتب سؤالك، أو دز صورة أو فيديو قصير ويا سؤالك.\n"
            "للرسم (للمالك): ارسم قطة على القمر\n/start للقائمة.")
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


def ollama_chat(messages, limit=1500):
    response = requests.post(OLLAMA + "chat", timeout=1800, json={
        "model": data["model"], "messages": messages, "stream": False,
        "think": False, "options": {"num_ctx": 8192, "num_predict": limit},
    })
    response.raise_for_status()
    return response.json()["message"]["content"].strip()


def ask_ai(history, mode):
    system = PROMPTS[mode] + ("\n" + data["extra"] if data["extra"] else "")
    limit = 4000 if mode == "code" else 1500
    return ollama_chat([{"role": "system", "content": system}] + history, limit)


def draw(chat_id, description):
    """يرسم صورة من وصف، بنموذج SD-Turbo على المعالج."""
    import torch
    from diffusers import AutoPipelineForText2Image

    prompt = ollama_chat([{"role": "user", "content":
                           "Translate into a short English image prompt. "
                           "Reply with the prompt only: " + description}])
    # نفرغ نموذج الدردشة من الرام قبل تحميل نموذج الرسم
    requests.post(OLLAMA + "generate", timeout=120,
                  json={"model": data["model"], "keep_alive": 0})
    bot.send_chat_action(chat_id, "upload_photo")
    pipe = AutoPipelineForText2Image.from_pretrained(
        "stabilityai/sd-turbo", variant="fp16", torch_dtype=torch.float32)
    image = pipe(prompt=prompt, num_inference_steps=1, guidance_scale=0.0).images[0]
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    bot.send_photo(chat_id, buffer.getvalue())
    del pipe
    gc.collect()


def to_base64(frame):
    scale = min(1.0, 768 / max(frame.shape[:2]))
    frame = cv2.resize(frame, None, fx=scale, fy=scale)
    return base64.b64encode(cv2.imencode(".jpg", frame)[1].tobytes()).decode()


def video_frames(raw):
    """ياخذ 3 لقطات من الفيديو (بدون صوت)."""
    with tempfile.NamedTemporaryFile(suffix=".mp4") as file:
        file.write(raw)
        file.flush()
        video = cv2.VideoCapture(file.name)
        total = int(video.get(cv2.CAP_PROP_FRAME_COUNT))
        frames = []
        for position in (0.1, 0.5, 0.9):
            video.set(cv2.CAP_PROP_POS_FRAMES, int(total * position))
            ok, frame = video.read()
            if ok:
                frames.append(to_base64(frame))
        video.release()
    return frames


EXTENSIONS = {"python": "py", "py": "py", "javascript": "js", "js": "js", "html": "html",
              "css": "css", "json": "json", "yaml": "yml", "yml": "yml", "bash": "sh",
              "sh": "sh", "php": "php", "java": "java", "c": "c", "cpp": "cpp", "sql": "sql"}


def send_reply(chat_id, reply):
    """الكلام يرسله كنص، وكل كود يرسله كملف."""
    count = 0
    for index, part in enumerate(reply.split("```")):
        if index % 2 == 0:
            text = part.strip()
            for i in range(0, len(text), 4000):
                bot.send_message(chat_id, text[i:i + 4000])
            continue
        first, _, code = part.partition("\n")
        words = first.split()
        code = code.strip("\n")
        if not code:
            continue
        count += 1
        language = words[0].lower() if words else ""
        name = os.path.basename(words[1]) if len(words) > 1 else ""
        if "." not in name:
            name = f"code{count}.{EXTENSIONS.get(language, 'txt')}"
        file = io.BytesIO((code + "\n").encode("utf-8"))
        file.name = name
        bot.send_document(chat_id, file)


def allowed(message):
    user_id = message.from_user.id
    if user_id in data["banned"]:
        return False
    if not data["enabled"] and user_id != OWNER_ID:
        bot.reply_to(message, "البوت متوقف مؤقتاً.")
        return False
    if user_id not in data["users"]:
        data["users"].append(user_id)
    data["messages"] += 1
    save()
    bot.send_chat_action(user_id, "typing")
    return True


def respond(message, text, images=None):
    user_id = message.from_user.id
    old = histories.get(user_id, [])[-5:]
    while old and sum(len(m["content"]) for m in old) + len(text) > 8000:
        old.pop(0)
    new = {"role": "user", "content": text}
    if images:
        new["images"] = images
    try:
        reply = ask_ai(old + [new], modes.get(user_id, "chat"))
    except Exception as error:
        print("Error:", type(error).__name__)
        return bot.reply_to(message, "صار خلل، حاول مرة ثانية.")
    # ما نحفظ الصور بالذاكرة، بس النص
    histories[user_id] = old + [{"role": "user", "content": text},
                                {"role": "assistant", "content": reply}]
    send_reply(user_id, reply or "ما طلع عندي جواب.")


@bot.message_handler(content_types=["text"], chat_types=["private"])
def chat(message):
    user_id = message.from_user.id
    if user_id == OWNER_ID and user_id in waiting:
        return owner_input(message, waiting.pop(user_id))
    if not allowed(message):
        return
    if message.text.startswith("ارسم"):
        if user_id != OWNER_ID:
            return bot.reply_to(message, "الرسم للمالك فقط.")
        bot.reply_to(message, "دا أرسم، انتظر شوية...")
        try:
            return draw(user_id, message.text)
        except Exception as error:
            print("Draw error:", type(error).__name__, error)
            return bot.reply_to(message, "ما كدرت أرسم.")
    respond(message, message.text)


@bot.message_handler(content_types=["photo", "video", "animation", "video_note"],
                     chat_types=["private"])
def media(message):
    if not allowed(message):
        return
    item = (message.photo[-1] if message.photo
            else message.video or message.animation or message.video_note)
    if (item.file_size or 0) > 20 * 1024 * 1024:
        return bot.reply_to(message, "الملف أكبر من 20 MB.")
    try:
        raw = bot.download_file(bot.get_file(item.file_id).file_path)
        if message.photo:
            frame = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
            images = [to_base64(frame)]
            question = message.caption or "اشرح هذي الصورة."
        else:
            images = video_frames(raw)
            question = "هذي لقطات من فيديو. " + (message.caption or "اشرح شنو بيه.")
        if not images:
            raise ValueError("no frames")
    except Exception as error:
        print("Media error:", type(error).__name__)
        return bot.reply_to(message, "ما كدرت أقرأ الملف.")
    respond(message, question, images)


print("البوت شغال", flush=True)
bot.infinity_polling()
