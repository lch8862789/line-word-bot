import os
import random
from pathlib import Path
from datetime import datetime

from dotenv import load_dotenv
from flask import Flask, request
import subscriptions
from linebot import LineBotApi, WebhookHandler
from linebot.exceptions import InvalidSignatureError
from linebot.models import (
    MessageEvent, TextMessage, TextSendMessage, FlexSendMessage,
    PostbackEvent, AudioSendMessage
)

from word_providers import fetch_words, to_flex_carousel, read_history, write_history
from scheduler_daily import start_daily_scheduler


BASE = Path(__file__).resolve().parent
load_dotenv(BASE / ".env")

CHANNEL_ACCESS_TOKEN = os.getenv("CHANNEL_ACCESS_TOKEN")
CHANNEL_SECRET = os.getenv("CHANNEL_SECRET")
PUSH_HOUR = os.getenv("PUSH_HOUR")
PUSH_MINUTE = os.getenv("PUSH_MINUTE")
TIMEZONE = os.getenv("TIMEZONE")

HISTORY_FILE = BASE / "history.json"
MAX_HISTORY_PER_TOPIC = int(os.getenv("MAX_HISTORY_PER_TOPIC", "200"))

# --- helper: source id (user/group/room) ---
def get_source_id(event):
    return getattr(event.source, "user_id", None) or getattr(event.source, "group_id", None) or getattr(event.source, "room_id", None)

# === Helper: build Flex and RECORD history (shared by webhook/scheduler) ===
def _make_flex_and_record(*, topic: str, dialect: str, source_id: str):
    # Map topic to label
    topic_label = {"travel": "旅遊", "business": "商務", "campus": "校園"}.get(topic, "日常")
    # Load existing history and compute avoid list
    history = read_history(HISTORY_FILE)
    used = set(history.get(topic, []))
    # Fetch cards while avoiding used words
    cards = fetch_words(n=5, topic=topic, dialect=dialect, avoid_words=used)
    # Update history with newly sent words
    words_just_sent = [c.get("word") for c in cards if isinstance(c, dict) and c.get("word")]
    new_list = (history.get(topic, []) + words_just_sent)[-MAX_HISTORY_PER_TOPIC:]
    history[topic] = new_list
    write_history(HISTORY_FILE, history)
    # Build Flex
    dialect_label = "美式" if dialect == "us" else ("英式" if dialect == "uk" else None)
    flex = to_flex_carousel(cards, topic_label=topic_label, dialect_label=dialect_label)
    return FlexSendMessage(alt_text=flex["altText"], contents=flex["contents"])



app = Flask(__name__)
line_bot_api = LineBotApi(CHANNEL_ACCESS_TOKEN)
handler = WebhookHandler(CHANNEL_SECRET)

def parse_topic_and_dialect(text: str):
    topic = "general"
    if "旅遊" in text: topic = "travel"
    elif "商務" in text: topic = "business"
    elif "校園" in text: topic = "campus"
    dialect = "us"
    if "英式" in text: dialect = "uk"
    if "美式" in text: dialect = "us"
    return topic, dialect

@app.get("/")
def health():
    return "LINE Word Bot running.", 200

@app.post("/callback")
def callback():
    signature = request.headers.get("X-Line-Signature", "")
    body = request.get_data(as_text=True)
    try:
        handler.handle(body, signature)
    except InvalidSignatureError:
        return "signature error", 400
    return "OK", 200

@handler.add(MessageEvent, message=TextMessage)
def handle_message(event: MessageEvent):
    text = (event.message.text or "").strip()
    # 訂閱/退訂 指令處理（加入/移除訂閱清單）
    source_id = get_source_id(event)
    handled, reply = subscriptions.handle_command(text, source_id)
    if handled:
        line_bot_api.reply_message(event.reply_token, TextSendMessage(text=reply))
        return


    if text in ("清空紀錄", "重置紀錄", "reset"):
        write_history(HISTORY_FILE, {})  # wipe all
        line_bot_api.reply_message(event.reply_token, TextSendMessage(text="已清空歷史紀錄 ✅"))
        return

    if text in ("歷史", "history"):
        hist = read_history(HISTORY_FILE)
        counts = {k: len(v) for k, v in hist.items()}
        print(hist)
        line_bot_api.reply_message(event.reply_token, TextSendMessage(text=f"各主題已推播數：{counts}"))
        return

    if text.startswith("單字"):
        topic, dialect = parse_topic_and_dialect(text)
        topic_label = {"travel":"旅遊","business":"商務","campus":"校園","general":"日常"}.get(topic,"日常")

        # 讀取歷史，取得已用過的集合
        history = read_history(HISTORY_FILE)
        used = set(history.get(topic, []))

        # 取新單字（避免重複）
        cards = fetch_words(n=5, topic=topic, dialect=dialect, avoid_words=used)

        # 如果資料源不足，允許適度回收最舊紀錄（確保永不取不到）
        if len(cards) < 5:
            # 回收：抹去最早的若干記錄（最多 20 筆），再補抓
            old_list = history.get(topic, [])
            history[topic] = old_list[-max(0, len(old_list)-20):]  # 保留較新的
            used = set(history.get(topic, []))
            more = fetch_words(n=5-len(cards), topic=topic, dialect=dialect, avoid_words=used)
            cards.extend(more)

        # 寫回歷史（追加本次單字）
        words_just_sent = [c.get("word","") for c in cards if c.get("word")]
        new_list = (history.get(topic, []) + words_just_sent)[-MAX_HISTORY_PER_TOPIC:]
        history[topic] = new_list
        write_history(HISTORY_FILE, history)

        # 回覆 Flex
        flex = to_flex_carousel(cards, topic_label=topic_label, dialect_label=("英式" if dialect=="uk" else "美式"))
        line_bot_api.reply_message(event.reply_token, FlexSendMessage(alt_text=flex["altText"], contents=flex["contents"]))
        return

    help_txt = (
        "可用指令：\n"
        "• 單字 [旅遊/商務/校園] [英式/美式]\n"
        "• 歷史（查看各主題已推播數）\n"
        "• 清空紀錄 / 重置紀錄\n"
        "• 訂閱(啟用推播) / 退訂(關閉推播)\n"
    )
    line_bot_api.reply_message(event.reply_token, TextSendMessage(text=help_txt))

@handler.add(PostbackEvent)
def handle_postback(event: PostbackEvent):
    data = event.postback.data or ""
    if data.startswith("AUDIO::"):
        audio_url = data.replace("AUDIO::", "")
        line_bot_api.reply_message(event.reply_token, AudioSendMessage(original_content_url=audio_url, duration=2500))


# === Scheduler push: greeting + random topic (travel/business/campus), and RECORD history ===
def push_random_topic_with_greeting_record(to_id: str):
    # Greeting first
    line_bot_api.push_message(to_id, TextSendMessage(text="早安！這是每天 9 點的自動推播"))
    # Pick random topic and build message with history recording
    _topic = random.choice(["travel", "business", "campus"])  # 對應「旅遊/商務/校園」
    msg = _make_flex_and_record(topic=_topic, dialect="us", source_id=to_id)
    line_bot_api.push_message(to_id, msg)

# 啟動每天 9:00 的排程（對訂閱者逐一送出的結果）
start_daily_scheduler(
    push_func=lambda sub_id, _text: push_random_topic_with_greeting_record(sub_id),
    timezone=TIMEZONE,
    hour=PUSH_HOUR,
    minute=PUSH_MINUTE,
    job_id="daily_9am_push",
)
# ==


if __name__ == "__main__":
    port = int(os.getenv("PORT", "3000"))
    print(f"[{datetime.now()}] Server listening on {port}")
    app.run(host="0.0.0.0", port=port)

