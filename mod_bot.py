import json
import os
import re
from pathlib import Path

from dotenv import load_dotenv
from telegram import Update
from telegram.ext import (
    ApplicationBuilder,
    ContextTypes,
    CommandHandler,
    MessageHandler,
    filters,
)

# === ENV / CONFIG ===
load_dotenv()
TOKEN = os.environ.get("BOT_TOKEN")
if not TOKEN:
    raise RuntimeError("BOT_TOKEN er ikke sat. Sæt den i .env (lokalt) eller i Render Environment.")

DB_FILE = Path("blacklist.json")
MODERATE_ADMINS = False  # True hvis også admins skal modereres (slettet)

# === LOAD BLACKLIST ===
def load_blacklist():
    if not DB_FILE.exists():
        DB_FILE.write_text(json.dumps({"hard_words": []}, ensure_ascii=False, indent=2))
    return json.loads(DB_FILE.read_text())

db = load_blacklist()

# === NORMALISERING ===
LEET = str.maketrans({
    "@": "a", "4": "a",
    "0": "o",
    "1": "i", "!": "i", "|": "i",
    "$": "s", "5": "s",
    "3": "e",
    "7": "t"
})

def normalize(txt: str) -> str:
    if not txt:
        return ""
    t = txt.lower().translate(LEET)
    t = re.sub(r"[^\wæøå]+", " ", t, flags=re.UNICODE)
    t = re.sub(r"\s+", " ", t).strip()
    return t

def tokens_to_pattern(phrase: str):
    toks = [re.escape(t) for t in phrase.split()]
    pattern = r"\b" + r"\W+".join(toks) + r"\b"
    return re.compile(pattern, flags=re.IGNORECASE | re.UNICODE)

def compile_patterns(words):
    singles = [w for w in words if " " not in w]
    phrases = [w for w in words if " " in w]

    rx_single = re.compile(
        r"\b(?:" + "|".join(re.escape(w.lower()) for w in singles) + r")\b",
        flags=re.IGNORECASE
    ) if singles else None
    rx_phrases = [tokens_to_pattern(p.lower()) for p in phrases]
    return rx_single, rx_phrases

rx_single, rx_phrases = compile_patterns(db.get("hard_words", []))

def rebuild_patterns():
    global db, rx_single, rx_phrases
    db = load_blacklist()
    rx_single, rx_phrases = compile_patterns(db.get("hard_words", []))

def matches(text_norm: str) -> bool:
    if rx_single and rx_single.search(text_norm):
        return True
    for prx in rx_phrases:
        if prx.search(text_norm):
            return True
    return False

# === COMMANDS ===
async def reload_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    member = await update.effective_chat.get_member(update.effective_user.id)
    if member.status not in ("administrator", "creator"):
        return
    rebuild_patterns()
    print("Reloaded blacklist.json & patterns")

# === MODERATION (KUN SLET) ===
async def moderate(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.message
    if not msg or not msg.text or msg.from_user.is_bot:
        return

    if not MODERATE_ADMINS:
        member = await update.effective_chat.get_member(msg.from_user.id)
        if member.status in ("administrator", "creator"):
            return

    text_norm = normalize(msg.text)
    if matches(text_norm):
        try:
            await msg.delete()
        except Exception as e:
            print(f"Delete failed: {e}")

if __name__ == "__main__":
    app = ApplicationBuilder().token(TOKEN).build()
    app.add_handler(CommandHandler("reload", reload_cmd))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, moderate))
    print("Bot running …")
    app.run_polling()  # <— synkron, ingen asyncio.run()
