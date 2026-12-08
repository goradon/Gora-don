import asyncio
import os
import time
import datetime
from aiohttp import web
from telegram.ext import Application, MessageHandler, filters
from telegram.constants import ChatType, ParseMode
from telegram.error import RetryAfter, TimedOut, NetworkError
import logging
import re
import random
from telegram.request import HTTPXRequest
from telegram.error import Conflict as TelegramConflict

# ═══════════════════════════════════════════════════════════════
#  FONT ENGINE
# ═══════════════════════════════════════════════════════════════
_TGT_LOWER_FROM = "abcdefghijklmnopqrstuvwxyz"
_TGT_LOWER_TO   = "ꫝʙᥴᴅꫀꜰɢʜɪᴊᴋʟꪑꪀꪮᴘǫʀꜱᴛᴜᴠᴡꪛʏᴢ"
_TGT_LOWER_TBL  = str.maketrans(_TGT_LOWER_FROM, _TGT_LOWER_TO)
_TGT_UPPER_MAP  = {chr(ord("A") + i): chr(0x1D400 + i) for i in range(26)}

def to_tgt_font(text: str) -> str:
    if not isinstance(text, str):
        text = str(text)
    converted = [_TGT_UPPER_MAP.get(ch, ch) for ch in text]
    return "".join(converted).translate(_TGT_LOWER_TBL)

from telegram import Message as _TgMsg, Bot as _TgBot

_orig_reply_text   = _TgMsg.reply_text
_orig_send_message = _TgBot.send_message

async def _patched_reply_text(self, text, *args, **kwargs):
    parse_mode = kwargs.get("parse_mode")
    if parse_mode not in (ParseMode.HTML, "HTML", "html"):
        text = to_tgt_font(text)
    return await _orig_reply_text(self, text, *args, **kwargs)

async def _patched_send_message(self, chat_id, text, *args, **kwargs):
    parse_mode = kwargs.get("parse_mode")
    if parse_mode not in (ParseMode.HTML, "HTML", "html"):
        text = to_tgt_font(text)
    return await _orig_send_message(self, chat_id, text, *args, **kwargs)

_TgMsg.reply_text   = _patched_reply_text
_TgBot.send_message = _patched_send_message

logging.basicConfig(
    format="%(asctime)s - %(levelname)s - %(message)s",
    level=logging.WARNING
)

class _SuppressConflict(logging.Filter):
    def filter(self, record):
        msg = record.getMessage()
        if "Conflict" in msg or "terminated by other getUpdates" in msg:
            return False
        if record.exc_info and record.exc_info[1] is not None:
            exc = record.exc_info[1]
            exc_name = type(exc).__name__
            exc_str = str(exc)
            if "Conflict" in exc_name or "Conflict" in exc_str or "terminated by other getUpdates" in exc_str:
                return False
        return True

logging.getLogger("telegram").addFilter(_SuppressConflict())
logging.getLogger("telegram.ext._updater").addFilter(_SuppressConflict())
logging.getLogger("telegram.ext._application").addFilter(_SuppressConflict())
logging.getLogger("httpx").setLevel(logging.CRITICAL)

for _h in logging.root.handlers:
    _h.addFilter(_SuppressConflict())

OWNER_ID = 8779846069
SUDO_IDS = []

BOT_TOKENS = [t.strip() for t in [
"8992139244:AAE7oRfZtUZs_21yyk7DXRWThOpxto0nM44",
"8966695410:AAFkTPYizzKVARrkmN4duiEnoank2KAr9ao",
"8766095303:AAGNsI7Slpdm7qiUT9YfUdy6QtGc3hgm98g",
"8600477657:AAHVDem7pzwriHTvsdXnwJZTf9S3XfV2r50",
"8938275699:AAGHzkrURsKQgK2d2_WO0Yt0ayWKmpLHqOk",
"8903662966:AAHqsh60WcUntmNoODA5o7R_K9lbm5mUPaU",
"8993286878:AAFXaoUy3rhQA9Ty4CT70ZyTIwIMCAQRXIc",
"8633351406:AAHwD-Va2AVUtxntxrrK2fmCVOzO8rgpnSs",
"8732597457:AAFb-i2_1qFJauZUxeE0YUkRnMxtUJWFxfo",
"8464894363:AAHB69rGrqYM1z_jmbgPpWh6P9bBVUQjXnY",
] if t.strip()]

if not BOT_TOKENS:
    print("ERROR: No bot tokens configured.")
    exit(1)

ALL_BOT_IDS = set()
ALL_BOTS = {}
SYSTEM_START_TIME = time.time()
BOT_START_TIMES = {}
KNOWN_CHATS = set()

GLOBAL_STATS = {
    "messages_sent": 0,
    "name_changes": 0,
    "replies_sent": 0,
}

HEART_EMOJIS = ['❤️', '🧡', '💛', '💚', '💙', '💜', '🤎', '🖤', '🤍', '💘', '💝', '💖', '💗', '💓', '💞', '💌', '💕', '💟', '♥️', '❣️', '💔']

NC_FLAG_MESSAGES = [
    "{target} 〘🇰🇵〙", "{target} 〘🇰🇷〙", "{target} 〘🇵🇰〙", "{target} 〘🇳🇬〙",
    "{target} 〘🇲🇰〙", "{target} 〘🇳🇫〙", "{target} 〘🇨🇾〙", "{target} 〘🇮🇳〙",
    "{target} 〘🇧🇩〙", "{target} 〘🇦🇫〙", "{target} 〘🇸🇴〙", "{target} 〘🇸🇾〙",
    "{target} 〘🇱🇾〙", "{target} 〘🇾🇪〙", "{target} 〘🇮🇶〙", "{target} 〘🇷🇺〙",
    "{target} 〘🇨🇳〙", "{target} 〘🇵🇸〙", "{target} 〘🇲🇲〙", "{target} 〘🇭🇹〙",
]

RR_MESSAGES = [
    "Chup rndyk kone mein baith 😂😂😂",
    "Teri Maa Ke भोसड़े में Theater Kholke सैयारा चाला दूंगा 🔈🔈🔥🔥🔥🔥😂😂😂🔈🔈🔈",
    "_✍🏻 𝐘ᴇ 𝐃ᴇᴋʜ ˢᶜʳⁱᵖᵗ ˡⁱᵏʰ ʳᵃʰᵃ ʰᵘ 𝐓ᴇʀɪ 𝐌ᴀᴀ 𝐊ᴇ 𝐁ʜᴏsᴅᴇ 𝐌ᴇɪɴ 😂😂😂",
    "Sᴜᴀʀ Tᴇʀɪ Mᴀᴀ Kɪ Cʜᴜᴛ 😌😌💤💤",
    "𝐓ᴜ 𝐈ᴅ𝐑 𝐂ᴏᴍᴇʙᴀᴄ𝐊 𝐃ᴇᴛ𝐀 𝐑ᴇ𝐇 𝐆ʏ𝐀 𝐔ᴅʜ𝐑 ᶻᵉⁿᵒ 𝐓ᴇʀ𝐈 𝐌ᴀᴀ 𝐂ʜᴏᴅ 𝐆ʏ𝐀 🩷🩶🩵",
    "Choding ho rhi hai teri maa ki 😬👨🏻‍💻🔥",
    "Teri Maa Ki Chut Mein Loda Daluga Beta 🥵💯",
    "🧐 Teri maa ka bh🤪sda dikh rha hai 😎",
    "😉🔥 Cya 😉🔥 re 😉 🔥 sapri 😉🔥 try 😉🔥 maa 😉🔥 tujh 😉🔥 nehlati 😉🔥 ny 😉🔥 ey 😉🔥 Cya 😉🔥",
    "Oye Madarchod Uth 😤😡🥵 Teri Maa Ka Choding Tem 😈👻🦶🏻",
    "Teri Maa Ko Football ⚽ bnake uske 𝗕𝗛😈𝗦𝗗𝗘 pe laat 🦶🏻 marunga 🤩🔥",
    "इस मंगलवार को ᴛᴇʀɪ ᴍᴀᴀ ᴋɪ ᴄʜᴜᴛ ᴋᴀ ʙʜᴀɴᴅᴀʀᴀ ʜᴏɢᴀ 😈😘👌🏻",
    "TᗴᖇI ᗰᗩᗩ Kᗩ ᗷOOᖇ ᗷᗴTᗩ 🤣🤮🔥😏🔥😂💞🌧️",
    "𝙈𝘼𝘼 𝙆𝙀 𝙇OD𝙀 🤮",
    "𝗣ᴇʜʟ𝗘 𝗧ᴇʀ𝗜 𝗕ᴇʜᴇ𝗡 𝗖ʜo𝗗ᴜɢ𝗔 𝗙ɪ𝗥 𝗧ᴇʀ𝗜 𝗠ᴀ𝗔 😆😂😆🔥🤢😂🤍😤",
    "ƇӇƲƤ ƬЄƦƖ Mƛƛ Ƙƛ ƁӇƠƧƊƛ ♻️",
    "𝘚𝘱𝘢𝘮𝘮𝘦𝘳 𝘣𝘢𝘯𝘦𝘨𝘢 𝘳𝘢ndike 🤢🔥",
    "𝐀ᴊ𝐀 𝐌ᴄ 𝐁ᴀɴᴀ𝐔 𝐓ᴜᴊʜ𝐄 𝐒ᴘᴀᴍᴍᴇ𝐑 👻💥🤍😹👑",
    "𝘣𝘰𝘭 #𝙂𝙊𝙍𝘼 𝘿𝘼𝘿 👑",
    "😍 Teri 😡 Randi 🤪 Maa 😤 Ko 😎 Pel 😭 Dunga 😍",
    "Idhar Aa Beta 🤪💔 Teri Maa Chodu 😂😘",
    "Oye bihari kaam pe ja 🔥⛏️🔥⛏️🔥⛏️🔥⛏️💞💞🔥💞⛏️🔥💞⛏️⛏️",
    "Teri Maa Chodne K liye Pura Gc Khada Hai 🥴😁🩷💯",
    "Teri Maa Bio Mein #Proudrandi 💔🥀 likhti hai 🤩🔥🩷",
    "Rndyk lund se utr 😩👏🏻",
    "Arey Yarr Apni Maa Matt Nangi Kar 😩🔥💞😩⛏️🔥🥀🤩💞😩🔥😩🩷💞",
    "Tu hasta reh gya yaaro mein 😁💯💔 Teri maa chudgyi baazaro mein 😂🌹",
    "Teri Maa Chudwa denge re 🪖🔥⛏️🥴🤪💔🩷💯😁😩💞",
    "🩷 Gud ❤️ nyt 🧡 rndyk 💛 kal 🩵 Aaunga 💙 Teri 🖤 Maa 🩶 Chodne 🤍",
    "🥶 Are 😱 Mc 😩 Ye 🤔 Kaise 🤪 Kiya 😏 Teri 😎 Maa 😬 Randi 🙄 Hai 🤮 100% 😂",
    "🩷🩵🤍🩶🖤❤️💚 Ye sare dill teri maa k naam beta 😂😜🔥",
    "Hat peche hat tera baap aya 😂😂🥴😹🤲🏻💪🏻",
    "Leave le rndyk psnd nai aya tu meko 🤢👎🏻",
    "Teri maa chodu 💯 if yes then reply to my message 💀💀💀💪🏻🔥💯👆🏻💔😂😂💔💔💔",
    "#𝙂𝙊𝙍𝘼 𝘿𝘼𝘿 𝐊ᴏ 𝐃ʙᴀ ɴʜɪ 𝐏ᴀʀᴇ ᴄʏᴀ?? 🥶🥱😂",
    "😹 Tᴇʀɪ 🤪 Rᴀɴᴅɪ 😫 Mᴀᴀ 🤗 Kᴇ 🤢 Bᴜʀ 🤣 Pᴇ 😤 Lᴀᴛ 🙄 Mᴀʀ 😆 Kᴇ 😍 Tᴇʀɪ 😍 Bᴇʜᴇɴ 😈 Cʜᴏᴅ 😅 Dᴜɢ🇦 🤩",
    "Gᴀʀᴇᴇʙ Ghar Ke Ladke Baap Log Ke Gc Mein Kya Krr Rha 🤢👞",
    "🔮 𝐘ᴇ 𝐃ᴇᴋʜ 𝐉ᴀᴅᴜ 𝐒ᴇ 𝐓ᴇʀɪ 𝐌ᴀᴀ 𝐂ʜᴏᴅ 𝐃ɪyᴀ 😂🪄😂🪄", 
    "Teri Maa Ko बाहुबली style mein chodunga 🥶💔🤪😹", 
    "Tumhare Pitashree gora 💯🔥🗿🌙"
]

FLOWER_NC_MESSAGES = [
    "{target} ɢᴏʀᴀ ᴋᴀ Lᴜɴᴅ ᴄʜᴜᴍ Dᴜɴɪʏᴀ ɢʜᴜᴍ˚ ˵‿₊ફἳ9પ₊‿˵ ˚₊⊕¥ ",
    "{target} ɢᴏʀ🇦 ᴋᴀ Lᴜɴᴅ ᴄʜᴜᴍ Dᴜɴɪʏᴀ ɢʜᴜᴍ˚ ˵‿₊ફ🏵️પ₊‿˵ ˚₊⊕¥ ",
    "{target} ɢᴏʀᴀ ᴋᴀ Lᴜɴᴅ ᴄʜᴜᴍ Dᴜɴɪʏᴀ ɢʜᴜᴍ˚ ˵‿₊ફ🌸પ₊‿˵ ˚₊⊕¥ ",
    "{target} ɢᴏʀᴀ ᴋᴀ Lᴜɴᴅ ᴄʜᴜᴍ Dᴜɴɪʏᴀ ɢʜᴜᴍ˚ ˵‿₊ફ💐પ₊‿˵ ˚₊⊕¥ ",
    "{target} ɢᴏʀᴀ ᴋᴀ Lᴜɴᴅ ᴄʜᴜᴍ Dᴜɴɪʏᴀ ɢʜᴜᴍ˚ ˵‿₊ફ🌷પ₊‿˵ ˚₊⊕¥",
    "{target} ɢᴏʀᴀ ᴋᴀ Lᴜɴᴅ ᴄʜᴜᴍ Dᴜɴɪʏᴀ ɢʜᴜᴍ˚ ˵‿₊ફ🪳પ₊‿˵ ˚₊⊕¥ ",
    "{target} ɢᴏʀᴀ ᴋᴀ Lᴜɴᴅ ᴄʜᴜᴍ Dᴜɴɪʏᴀ ɢʜᴜᴍ₊˚ ˵‿₊ફ💮પ₊‿˵ ˚₊⊕¥ ",
    "{target} ɢᴏʀᴀ ᴋᴀ Lᴜɴᴅ ᴄʜᴜᴍ Dᴜɴɪʏᴀ ɢʜᴜᴍ˚ ˵‿₊ફ🌼પ₊‿˵ ˚₊⊕¥ ",
    "{target} ɢᴏʀ🇦 ᴋᴀ Lᴜɴᴅ ᴄʜᴜᴍ Dᴜɴɪʏᴀ ɢʜᴜᴍ˚ ˵‿₊ફ🌻પ₊‿˵ ˚₊⊕¥ ",
    "{target} ɢᴏʀᴀ ᴋᴀ Lᴜɴᴅ ᴄʜᴜᴍ Dᴜɴɪʏᴀ ɢʜᴜᴍ˚ ˵‿₊ફ🌹પ₊‿˵ ˚₊⊕¥ ",
    "{target} ɢᴏʀᴀ ᴋᴀ Lᴜɴᴅ ᴄʜᴜᴍ Dᴜɴɪʏᴀ ɢʜᴜᴍ˚ ˵‿₊ફ🪷પ₊‿˵ ˚₊⊕¥ ",
    "{target} ɢᴏʀᴀ ᴋᴀ Lᴜɴᴅ ᴄʜᴜᴍ Dᴜɴɪʏᴀ ɢʜᴜᴍ˚ ˵‿₊ફ🌺પ₊‿˵ ˚₊⊕¥ ",
    "{target} ɢᴏʀᴀ ᴋᴀ Lᴜɴᴅ ᴄʜᴜᴍ Dᴜɴɪʏᴀ ɢʜᴜᴍ˚ ˵‿₊ફ🍀પ₊‿˵ ˚₊⊕¥ ",
    "{target} ɢᴏʀ🇦 ᴋᴀ Lᴜɴᴅ ᴄʜᴜᴍ Dᴜɴɪʏᴀ ɢʜᴜᴍ˚ ˵‿₊ફ🌿પ₊‿˵ ˚₊⊕¥ ",
]

UNAUTHORIZED_MESSAGE = "YOU CAN'T DO THIS COZ TERY MA RNDY 😈✌"

REPLY_MESSAGES = [
    "{target} 𝘍𝘈𝘜𝘑𝘐 𝘊𝘜𝘛𝘛𝘐𝘕𝘎 𝘞𝘈𝘓𝘌 𝘏𝘐𝘑𝘋𝘌 𝘗𝘌𝘏𝘓𝘌 𝘑𝘈𝘒𝘌 𝘈𝘗𝘕𝘐 𝘔𝘈𝘒𝘌 𝘑𝘏𝘈𝘛 𝘒𝘌 𝘉𝘈𝘈𝘓𝘖𝘕 𝘒𝘖 𝘞𝘖𝘓𝘍 𝘊𝘜𝘛 𝘒𝘙𝘞𝘈 😁🤟🏻💥❤️",
    "{target} 𝘉𝘢𝘤𝘩𝘒𝘦 𝘙𝘦𝘩𝘯𝘢 𝘉𝘦𝘵𝘢𝘞𝘳𝘯𝘢 𝘈𝘣𝘥𝘶𝘭 𝘴𝘢𝘮𝘢𝘥 𝘒𝘐 𝘔𝘜𝘜𝘏 𝘗 𝘊𝘏𝘖𝘖𝘛 𝘙𝘈𝘎𝘈𝘋 𝘋𝘌𝘛𝘐 𝘏 🌈🤢🤮🫰🏻",
    "{target} 𝘊𝘏𝘜𝘋𝘈𝘐 𝘒𝘏𝘈𝘈 𝘔𝘋𝘊 𝘉𝘚𝘚 𝘛𝘜 🍭🍭🍭🍭",
    "{target} 𝘈𝘑𝘈 𝘛𝘙𝘠 𝘔𝘈𝘒𝘈 𝘉𝘏𝘖𝘚𝘋𝘈 𝘔𝘌𝘈𝘚𝘜𝘙𝘌 𝘒𝘙𝘜𝘕𝘎𝘈 😁🖖🏻📐📐",
    "{target} 𝘙𝘕𝘋𝘠𝘒𝘌 𝘊𝘈𝘓𝘓 𝘍𝘠𝘛𝘌𝘙 𝘉𝘈𝘕𝘌𝘎𝘈 𝘌𝘒 𝘙𝘌𝘏𝘗𝘈𝘛 𝘔 𝘙𝘈𝘗𝘌 𝘒𝘙𝘋𝘌𝘕𝘎𝘌 𝘛𝘌𝘙𝘈 ❄️🫰🏻🚓🚨🚓🚨💘😅",
    "{target} تیری مکی چوت ایم عبدل بلیگرام😁👁️👄👁️🫄🏻🍁🪻",
    "{target} 𝘠𝘰 𝘞𝘢𝘯𝘯𝘢 𝘉𝘦 𝘌𝘯𝘨𝘭𝘪𝘴𝘩 𝘚𝘱𝘦𝘢𝘬𝘦𝘳 🔇 𝘵𝘮𝘬𝘤 𝘮 𝘴𝘪𝘳𝘦𝘯 𝘨𝘩𝘶𝘴𝘢 𝘥𝘶𝘯𝘨𝘢 𝘧𝘩𝘪𝘳 𝘫𝘢𝘣 𝘷 𝘵𝘶 𝘦𝘯𝘨𝘭𝘪𝘴𝘩 𝘣𝘰𝘭𝘦𝘨𝘢 𝘵𝘦𝘳𝘪 𝘮𝘢𝘢 𝘳𝘰 𝘥𝘦𝘨𝘪",
    "{target} 𝘚𝘗𝘈𝘔𝘔𝘌𝘙 𝘈𝘎𝘈𝘠𝘈 𝘉𝘊 𝘈𝘉 𝘠𝘌𝘏 𝘊𝘏𝘜𝘋𝘌𝘎𝘈 𝘉𝘏𝘌𝘕𝘊𝘏𝘖𝘋 𝘊𝘏𝘜𝘋𝘕𝘌 𝘞𝘈𝘓𝘈 𝘚𝘗𝘈𝘔𝘔𝘌𝘙 𝘈𝘈𝘎𝘠𝘈 😭😭😭😂😂💔🧑🏻‍🩰🧑🏻‍🏫🧑🏻‍🎨",
    "{target} 𝘒𝘢𝘭𝘪 𝘙𝘯𝘥y𝘬𝘌 𝘉𝘈𝘊𝘊𝘏𝘌 𝘎𝘖𝘙𝘈 𝘒𝘌 𝘚𝘈𝘔𝘕𝘌 𝘈𝘞𝘈𝘑 𝘜𝘛𝘏𝘈𝘠𝘌𝘎𝘈 𝘓𝘌 𝘊𝘏𝘜𝘋 🫯💘🩸💋👣",
    "{target} 𝙏𝙍𝙔𝙈𝘼 𝙅𝙤𝙙𝙝 𝙈 𝙋𝙖𝙙𝙞 𝙝𝙪𝙞 𝙍𝙖nd𝐢 𝙝 🥺♿🌙🫪 ",
    "{target} 𝘛𝘳y𝖒𝘢𝘒𝘰 𝘛𝘢𝘯𝘵𝘳𝘪𝘬 𝘊𝘩𝘰𝘥𝘬𝘦 𝘉𝘩𝘢𝘴𝘢𝘮 کرگیا 😷😂💔✨",
    "{target} 🧑🏻‍🎤💃🏻🌹🌷𝘭𝘶𝘯𝘥 𝘤𝘩𝘶𝘴𝘴𝘦𝘳 𝘮𝘤",
    "{target} 🎯 𝘏𝘪j𝘥𝘦 𝘛𝘦𝘳𝘪 𝘔𝘢𝘬𝘰 𝘊𝘩𝘰𝘥𝘯𝘦 𝘈𝘈𝘛𝘌 𝘏𝘠 𝘎𝘖Ṝ𝘈 𝘙𝘖Ṝ 💋🩸💘",
    "{target} ꪜᴀɢɢᴜ 𝘉𝘢ɢʜⵡⴰɴ 𝘚𝘦 𝘭𝘢𝘥𝘯𝘦 𝘬𝘪 𝘩𝘪𝘮𝘮𝘢𝘵 kes𝘦 𝘢𝘢𝘺𝘪 𝘵𝘦𝘳𝘦𝘮𝘦 𝘳nd𝘢𝘪𝘭 🚵🏻🚵🏻🤺🧚🏻🥷🏻",
    "{target} 𝘛𝘦𝘳𝘪 𝘔𝘢𝘬𝘢 𝘏𝘰𝘳𝘴𝘦𝘗𝘰ⵡ𝙚𝙧 𝘒𝘩𝘢𝘬𝘦 𝘊𝘩𝘰𝘥𝘶𝘯𝘨𝘢 🩺🥼🧑🏻‍⚕️😷💉💉💊",
    "{target} 𝘛𝘶 𝘒𝘩𝘢𝘺𝘦g𝘢 𝘗𝘪𝘻𝘻𝘢 𝘛𝘳yᴍ𝘢𝘊𝘰 𝘊𝘩𝘰𝘥??𝘨𝘢 𝘎𝘖𝘙𝘈 𝘡𝘪𝘻𝘢🪼🐳🦋🫐🍕😁",
    "{target} Ab 𝘔𝘦𝘳𝘢 𝘏𝘌𝘈𝘙𝘛 𝘉𝘙𝘌𝘈𝘒 𝘏𝘎𝘠𝘈 𝘛𝘙𝘠𝘔𝘈𝘉𝘏𝘌𝘕 𝘒𝘖 𝘚𝘈𝘋 𝘚𝘖𝘕𝘎 𝘒𝘐 𝘗𝘓𝘈𝘠𝘓𝘐𝘚𝘛 𝘓𝘈𝘎𝘈 𝘒𝘌 𝘊𝘖𝘋𝘜𝘕𝘎𝘈 😫😵😵‍💫🫨🥴🥵🥶👿🤡💩",
    "{target}✓𝘞𝘩𝘢𝘵 𝘪𝘴 8 ➗ 2 2 2 )=𝘛𝘦𝘳𝘪𝘔𝘢𝘬𝘪𝘤𝘩𝘶𝘵 😂😁🍕🌷?",
    "{target} 𝘛𝘶j𝘩𝘦𝘺 𝘗𝘢𝘵𝘢 𝘏𝘢𝘺 𝘛𝘶 𝘬𝘦𝘴𝘦 𝘢𝘢𝘺𝘢 𝘵𝘩𝘢 𝘪𝘴𝘴 𝘥𝘩𝘢𝘳𝘵𝘪 𝘱? 😁⚡ 𝘔 𝘋𝘩𝘶𝘳𝘢nd𝘢𝘳 2 𝘥𝘦𝘩𝘬 𝘳𝘩𝘢 𝘵𝘩𝘢 𝘢𝘶𝘳 𝘵𝘦𝘳𝘪 𝘮𝘢𝘯𝘦 𝘮𝘦𝘳𝘢 𝘭𝘶𝘯 𝘢𝘱𝘯𝘪 𝘤𝘩𝘶𝘵 𝘮 𝘥𝘢𝘭 𝘭𝘪𝘺𝘢",
    "{target} 𝘛𝘦𝘳𝘔𝘢𝘬o 𝘜𝘯𝘥𝘦𝘳𝘙𝘰𝘰𝘵 2 𝘭𝘦𝘬𝘦 3𝘹y-2 𝘴𝘰𝘭𝘷𝘦 𝘬𝘳𝘬𝘦 𝘭𝘶𝘯𝘥𝘱 𝕓𝕖𝕥𝕙𝕒 𝕕𝕦𝕟𝕘𝕒 ⚡😾💨",
]

SPAM_MESSAGE_TEMPLATE = """{target} Tᴇʀɪ Mᴀᴀ Cʜᴏᴅ Dᴀʟᴇɴɢᴇ ʀᴇ ─•────➤ ┆ ⤿🌀{target} Tᴇʀɪ Mᴀᴀ Cʜᴏᴅ Dᴀʟᴇɴɢᴇ ʀᴇ ─•────➤ ┆ ⤿🌀{target} Tᴇʀɪ Mᴀᴀ Cʜᴏᴅ Dᴀʟᴇɴɢᴇ ʀᴇ ─•────➤ ┆ ⤿🌀{target} Tᴇʀɪ Mᴀᴀ Cʜᴏᴅ Dᴀʟᴇɴɢᴇ ʀᴇ ─•────➤ ┆ ⤿🌀{target} Tᴇʀɪ Mᴀᴀ Cʜᴏᴅ Dᴀʟᴇɴɢᴇ ʀᴇ ─•────➤ ┆ ⤿🌀{target} Tᴇʀɪ Mᴀᴀ Cʜᴏᴅ Dᴀʟᴇɴɢᴇ ʀᴇ ─•────➤ ┆ ⤿🌀{target} Tᴇʀɪ Mᴀᴀ Cʜᴏᴅ Dᴀʟᴇɴɢᴇ ʀᴇ ─•────➤ ┆ ⤿🌀{target} Tᴇʀɪ Mᴀᴀ Cʜᴏᴅ Dᴀʟᴇɴɢᴇ ʀᴇ ─•────➤ ┆ ⤿🌀{target} Tᴇʀɪ Mᴀᴀ Cʜᴏᴅ Dᴀʟᴇɴɢᴇ ʀᴇ ─•────➤ ┆ ⤿🌀{target} Tᴇʀɪ Mᴀᴀ Cʜᴏᴅ Dᴀʟᴇɴɢᴇ ʀᴇ ─•────➤ ┆ ⤿🌀{target} Tᴇʀɪ Mᴀᴀ Cʜᴏᴅ Dᴀʟᴇɴɢᴇ ʀᴇ ─•────➤ ┆ ⤿🌀{target} Tᴇʀɪ Mᴀᴀ Cʜᴏᴅ Dᴀʟᴇɴɢᴇ ʀᴇ ─•────➤ ┆ ⤿🌀{target} Tᴇʀɪ Mᴀᴀ Cʜᴏᴅ Dᴀʟᴇɴɢᴇ ʀᴇ ─•────➤ ┆ ⤿🌀{target} Tᴇʀɪ Mᴀᴀ Cʜᴏᴅ Dᴀʟᴇɴɢᴇ ʀᴇ ─•────➤ ┆ ⤿🌀{target} Tᴇʀɪ Mᴀᴀ Cʜᴏᴅ Dᴀʟᴇɴɢᴇ ʀᴇ ─•────➤ ┆ ⤿🌀{target} Tᴇʀɪ Mᴀᴀ Cʜᴏᴅ Dᴀʟᴇɴɢᴇ ʀᴇ ─•────➤ ┆ ⤿🌀{target} Tᴇʀɪ Mᴀᴀ Cʜᴏᴅ Dᴀʟᴇɴɢᴇ ʀᴇ ─•────➤ ┆ ⤿🌀{target} Tᴇʀɪ Mᴀᴀ Cʜᴏᴅ Dᴀʟᴇɴɢᴇ ʀᴇ ─•────➤ ┆ ⤿🌀{target} Tᴇʀɪ Mᴀᴀ Cʜᴏᴅ Dᴀʟᴇɴɢᴇ ʀᴇ ─•────➤ ┆ ⤿🌀{target} Tᴇʀɪ Mᴀᴀ Cʜᴏᴅ Dᴀʟᴇɴɢᴇ ʀᴇ ─•────➤ ┆ ⤿🌀{target} Tᴇʀɪ Mᴀᴀ Cʜᴏᴅ Dᴀʟᴇɴɢᴇ ʀᴇ ─•────➤ ┆ ⤿🌀{target} Tᴇʀɪ Mᴀᴀ Cʜᴏᴅ Dᴀʟᴇɴɢᴇ ʀᴇ ─•────➤ ┆ ⤿🌀{target} Tᴇʀɪ Mᴀᴀ Cʜᴏᴅ Dᴀʟᴇɴɢᴇ ʀᴇ ─•────➤ ┆ ⤿🌀{target} Tᴇʀɪ Mᴀᴀ Cʜᴏᴅ Dᴀʟᴇɴɢᴇ ʀᴇ ─•────➤ ┆ ⤿🌀{target} Tᴇʀɪ Mᴀᴀ Cʜᴏᴅ Dᴀʟᴇɴɢᴇ ʀᴇ ─•────➤ ┆ ⤿🌀{target} Tᴇʀɪ Mᴀᴀ Cʜᴏᴅ Dᴀʟᴇɴɢᴇ ʀᴇ ─•────➤ ┆ ⤿🌀{target} Tᴇʀɪ Mᴀᴀ Cʜᴏᴅ Dᴀʟᴇɴɢᴇ ʀᴇ ─•────➤ ┆ ⤿🌀"""

SPAM_MESSAGE_2 = """ < {target} > ●───────────────────₎Sᴏғᴛ Sᴘᴀᴍ sᴇ Tᴇʀɪ ᴍᴀ ᴄᴏᴅᴜ ?¿?_-_-_-_----__-----__⚡ ➤──────────Yᴀ - Hᴀʀᴅ Sᴘᴀᴍ Sᴇ ?¿!___------_-_-< {target} > ●───────────────────₎Sᴏғᴛ Sᴘᴀᴍ sᴇ Tᴇʀɪ ᴍᴀ ᴄᴏᴅᴜ ?¿?_-_-_-_----__-----__⚡ ➤──────────Yᴀ - Hᴀʀᴅ Sᴘᴀᴍ Sᴇ ?¿!___------_-_-< {target} > ●───────────────────₎Sᴏғᴛ Sᴘᴀᴍ sᴇ Tᴇʀɪ ᴍᴀ ᴄᴏᴅᴜ ?¿?_-_-_-_----__-----__⚡ ➤──────────Yᴀ - Hᴀʀᴅ Sᴘᴀᴍ Sᴇ ?¿!___------_-_-< {target} > ●───────────────────₎Sᴏғᴛ Sᴘᴀᴍ sᴇ Tᴇʀɪ ᴍᴀ ᴄᴏᴅᴜ ?¿?_-_-_-_----__-----__⚡ ➤──────────Yᴀ - Hᴀʀᴅ Sᴘᴀᴍ Sᴇ ?¿!___------_-_-< {target} > ●───────────────────₎Sᴏғᴛ Sᴘᴀᴍ sᴇ Tᴇʀɪ ᴍᴀ ᴄᴏᴅᴜ ?¿?_-_-_-_----__-----__⚡ ➤──────────Yᴀ - Hᴀʀᴅ Sᴘᴀᴍ Sᴇ ?¿!___------_-_-< {target} > ●───────────────────₎Sᴏғᴛ Sᴘᴀᴍ sᴇ Tᴇʀɪ ᴍᴀ ᴄᴏᴅᴜ ?¿?_-_-_-_----__-----__⚡ ➤──────────Yᴀ - Hᴀʀᴅ Sᴘᴀᴍ Sᴇ ?¿!___------_-_-< {target} > ●───────────────────₎Sᴏғᴛ Sᴘᴀᴍ sᴇ Tᴇʀɪ ᴍᴀ ᴄᴏᴅᴜ ?¿?_-_-_-_----__-----__⚡ ➤──────────Yᴀ - Hᴀʀᴅ Sᴘᴀᴍ Sᴇ ?¿!___------_-_-< {target} > ●───────────────────₎Sᴏғᴛ Sᴘᴀᴍ sᴇ Tᴇʀɪ ᴍᴀ ᴄᴏᴅᴜ ?¿?_-_-_-_----__-----__⚡ ࣪»"""

SETDESC_MESSAGES = [
    "< {target} > ᥴʜꪊᴅꫝɪ ᛕꫀ 𝑩ꫝᴋʀᴇ ❄️ ",
    "< {target} > ᥴʜꪊᴅꫝɪ ᛕꫀ 𝑩ꫝᴋʀᴇ 🫧",
    "< {target} > ᥴʜꪊᴅꫝɪ ᛕꫀ 𝑩ꫝᴋʀᴇ 🦈",
    "< {target} > ᥴʜꪊᴅꫝɪ ᛕꫀ 𝑩ꫝᴋʀᴇ 🌊",
    "< {target} > ᥴʜꪊᴅꫝɪ ᛕꫀ 𝑩ꫝᴋʀᴇ 🌙",
    "< {target} > ᥴʜꪊᴅꫝɪ ᛕꫀ 𝑩ꫝᴋʀᴇ 🔥",
    "< {target} > ᥴʜꪊᴅꫝɪ ᛕꫀ 𝑩ꫝᴋʀᴇ 🔆",
    "< {target} > ᥴʜꪊᴅꫝɪ ᛕꫀ 𝑩ꫝᴋʀᴇ 👑",
    "< {target} > ᥴʜꪊᴅꫝɪ ᛕꫀ 𝑩ꫝᴋʀᴇ 🪷",
    "< {target} > ᥴʜꪊᴅꫝɪ ᛕꫀ 𝑩ꫝᴋʀᴇ 👾",
]

def extract_retry_after(error_str):
    match = re.search(r'retry after (\d+)', error_str.lower())
    if match:
        return int(match.group(1))
    return None

class BotInstance:
    def __init__(self, bot_number, owner_id):
        self.bot_number = bot_number
        self.owner_id = owner_id
        self.sudo_users = set(SUDO_IDS)
        self.active_spam_tasks = {}
        self.active_name_change_tasks = {}
        self.active_ncflag_tasks = {}
        self.active_reply_tasks = {}
        self.active_reply_targets = {}
        self.active_react_chats = {}
        self.pending_replies = {}
        self.active_rr_tasks = {}
        self.active_rr_targets = {}
        self.pending_rr_replies = {}
        self.active_rrspam_tasks = {}
        self.active_rrspam_targets = {}
        self.active_imagespam_tasks = {}
        self.imagespam_file_ids = {}
        self.active_setdesc_tasks = {}

        self.chat_delays = {}
        self.chat_threads = {}
        self.locks = {}

    def get_lock(self, chat_id):
        if chat_id not in self.locks:
            self.locks[chat_id] = asyncio.Lock()
        return self.locks[chat_id]

    def is_owner(self, user_id):
        return user_id == self.owner_id or user_id in self.sudo_users

    async def check_owner(self, update):
        user_id = update.effective_user.id
        if not self.is_owner(user_id):
            try:
                await update.message.reply_text(UNAUTHORIZED_MESSAGE)
            except Exception:
                pass
            return False
        if update.effective_chat:
            KNOWN_CHATS.add(update.effective_chat.id)
        return True

    async def start(self, update, context):
        if not await self.check_owner(update):
            return

        help_text = """
╭━━━〔 𝐆𝐎𝐑𝐀 𝐕𝟔 〕━━━╮
┃ ✦ 𝐂𝐎𝐍𝐓𝐑𝐎𝐋 𝐂𝐄𝐍𝐓𝐄𝐑 ✦ ┃
╰━━━━━━━━━━━━━━━━━━━╯

◈ 𝐍𝐀𝐌𝐄 𝐂𝐇𝐀𝐍𝐆𝐄𝐑 ◈
  ├─ !ncflag ‹name›  Country Flags
  ├─ !flowernc ‹name› Flower Theme
  └─ !ncemo ‹name›   Emoji Rotate

◈ 𝐀𝐓𝐓𝐀𝐂𝐊 𝐄𝐍𝐆𝐈𝐍𝐄 ◈
  ├─ !spam ‹name›    Multi-Thread Flood
  ├─ !reply ‹name›   Auto Target Reply
  ├─ !rr             Quote Auto Reply
  ├─ !rrspam         Aggressive Reply
  └─ !imagespam      Picture Stream

◈ 𝐀𝐃𝐌𝐈𝐍 & 𝐆𝐑𝐎𝐔𝐏 ◈
  ├─ !admins         Promote Bot Fleet
  ├─ !setdesc ‹text› Description Loop
  ├─ !lock           Restrict All Chat
  ├─ !unlock         Release Chat Lock
  ├─ !leaveall       Fleet Exit Group
  └─ !broadcast ‹msg› Broadcast to Chats

◈ 𝐒𝐘𝐒𝐓𝐄𝐌 𝐂𝐎𝐍𝐅𝐈𝐆 ◈
  ├─ !delay ‹sec›    Custom Loop Gap
  ├─ !threads ‹1-50› Worker Threads
  ├─ !sudo ‹id/rp›   Grant Privileges
  ├─ !unsudo ‹id/rp› Revoke Privileges
  ├─ !ping           Network Latency
  └─ !stats          Global Statistics

◈ 𝐓𝐄𝐑𝐌𝐈𝐍𝐀𝐓𝐈𝐎𝐍 ◈
  ├─ !dnc            Stop NC Loops
  ├─ !dspam          Stop Spam Loops
  ├─ !drr            Stop RR Loops
  ├─ !dsetdesc       Stop Desc Loop
  └─ !dall           Emergency Stop All

─────────────────────
✦ ᴅᴇғᴀᴜʟᴛ ᴅᴇʟᴀʏ: 0.4s
─────────────────────
"""
        await update.message.reply_text(help_text, parse_mode=ParseMode.HTML)

    async def ping_command(self, update, context):
        if not await self.check_owner(update):
            return
        start_time = time.time()
        sent_message = await update.message.reply_text("Pinging...")
        end_time = time.time()
        latency = (end_time - start_time) * 1000
        await sent_message.edit_text(f"Bot {self.bot_number} Ping: {latency:.2f}ms")

    async def uptime_command(self, update, context):
        if not await self.check_owner(update):
            return
        def fmt_duration(seconds):
            seconds = int(seconds)
            d, rem = divmod(seconds, 86400)
            h, rem = divmod(rem, 3600)
            m, s = divmod(rem, 60)
            parts = []
            if d: parts.append(f"{d}d")
            if h: parts.append(f"{h}h")
            if m: parts.append(f"{m}m")
            parts.append(f"{s}s")
            return " ".join(parts)
        now = time.time()
        system_uptime = fmt_duration(now - SYSTEM_START_TIME)
        started_at = datetime.datetime.fromtimestamp(SYSTEM_START_TIME).strftime("%Y-%m-%d %H:%M:%S")
        lines = [
            f"System Uptime: {system_uptime}",
            f"Started At: {started_at}",
            f"",
            f"Bot Status:",
        ]
        for bot_num in sorted(BOT_START_TIMES.keys()):
            bot_up = fmt_duration(now - BOT_START_TIMES[bot_num])
            bot_time = datetime.datetime.fromtimestamp(BOT_START_TIMES[bot_num]).strftime("%H:%M:%S")
            lines.append(f"  Bot {bot_num} — up {bot_up} (since {bot_time})")
        await update.message.reply_text("\n".join(lines))

    async def spam_loop(self, chat_id, target_name, context, worker_id):
        success_count = 0
        templates = [SPAM_MESSAGE_TEMPLATE, SPAM_MESSAGE_2]
        print(f"[Bot {self.bot_number}] Spam LOOP #{worker_id} started for chat {chat_id}")
        try:
            while True:
                delay = self.chat_delays.get(chat_id, 0.4)
                try:
                    template = templates[success_count % len(templates)]
                    spam_msg = template.format(target=target_name)
                    await context.bot.send_message(chat_id=chat_id, text=spam_msg)
                    success_count += 1
                    GLOBAL_STATS["messages_sent"] += 1
                    await asyncio.sleep(delay)
                except asyncio.CancelledError:
                    raise
                except RetryAfter as e:
                    wait_time = e.retry_after.total_seconds() if hasattr(e.retry_after, 'total_seconds') else float(e.retry_after)
                    await asyncio.sleep(wait_time + 0.5)
                except Exception as e:
                    retry_after = extract_retry_after(str(e).lower())
                    await asyncio.sleep(retry_after if retry_after else 0.5)
        except asyncio.CancelledError:
            pass

    async def flower_nc_loop(self, chat_id, base_name, context):
        msg_index = 0
        num_messages = len(FLOWER_NC_MESSAGES)
        try:
            while True:
                delay = self.chat_delays.get(chat_id, 0.4)
                try:
                    current_msg = FLOWER_NC_MESSAGES[msg_index % num_messages]
                    display_name = current_msg.format(target=base_name)
                    await context.bot.set_chat_title(chat_id=chat_id, title=display_name)
                    msg_index += 1
                    GLOBAL_STATS["name_changes"] += 1
                    await asyncio.sleep(delay)
                except asyncio.CancelledError:
                    raise
                except RetryAfter as e:
                    await asyncio.sleep(e.retry_after + 0.5)
                except Exception:
                    await asyncio.sleep(1.0)
        except asyncio.CancelledError:
            pass

    async def nc_emo_loop(self, chat_id, base_name, context):
        try:
            while True:
                delay = self.chat_delays.get(chat_id, 0.4)
                try:
                    emoji = random.choice(HEART_EMOJIS)
                    display_name = f"{emoji} {base_name} {emoji}"
                    await context.bot.set_chat_title(chat_id=chat_id, title=display_name)
                    GLOBAL_STATS["name_changes"] += 1
                    await asyncio.sleep(delay)
                except asyncio.CancelledError:
                    raise
                except RetryAfter as e:
                    await asyncio.sleep(e.retry_after + 0.5)
                except Exception:
                    await asyncio.sleep(1.0)
        except asyncio.CancelledError:
            pass

    async def nc_flag_loop(self, chat_id, base_name, context, worker_id=1):
        msg_index = 0
        num_messages = len(NC_FLAG_MESSAGES)
        try:
            while True:
                delay = self.chat_delays.get(chat_id, 0.4)
                try:
                    current_msg = NC_FLAG_MESSAGES[msg_index % num_messages]
                    display_name = current_msg.format(target=base_name)
                    await context.bot.set_chat_title(chat_id=chat_id, title=display_name)
                    msg_index += 1
                    GLOBAL_STATS["name_changes"] += 1
                    await asyncio.sleep(delay)
                except asyncio.CancelledError:
                    raise
                except RetryAfter as e:
                    await asyncio.sleep(e.retry_after + 0.5)
                except Exception:
                    await asyncio.sleep(1.0)
        except asyncio.CancelledError:
            pass

    async def reply_loop(self, chat_id, target_name, context):
        try:
            while True:
                delay = self.chat_delays.get(chat_id, 0.4)
                if chat_id in self.pending_replies and self.pending_replies[chat_id]:
                    async with self.get_lock(chat_id):
                        messages_to_reply = self.pending_replies[chat_id].copy()
                        self.pending_replies[chat_id] = []

                    for msg_id in messages_to_reply:
                        try:
                            reply_msg = random.choice(REPLY_MESSAGES).format(target=target_name)
                            await context.bot.send_message(
                                chat_id=chat_id, 
                                text=reply_msg,
                                reply_to_message_id=msg_id
                            )
                            GLOBAL_STATS["replies_sent"] += 1
                            await asyncio.sleep(delay)
                        except asyncio.CancelledError:
                            raise
                        except RetryAfter as e:
                            await asyncio.sleep(e.retry_after)
                        except Exception:
                            await asyncio.sleep(0.5)
                else:
                    await asyncio.sleep(0.2)
        except asyncio.CancelledError:
            pass

    async def rr_loop(self, chat_id, context):
        try:
            while True:
                delay = self.chat_delays.get(chat_id, 0.4)
                if chat_id in self.pending_rr_replies and self.pending_rr_replies[chat_id]:
                    async with self.get_lock(chat_id):
                        messages_to_reply = self.pending_rr_replies[chat_id].copy()
                        self.pending_rr_replies[chat_id] = []
                    for msg_id in messages_to_reply:
                        try:
                            text = random.choice(RR_MESSAGES)
                            await context.bot.send_message(
                                chat_id=chat_id,
                                text=text,
                                reply_to_message_id=msg_id
                            )
                            await asyncio.sleep(delay)
                        except asyncio.CancelledError:
                            raise
                        except RetryAfter as e:
                            await asyncio.sleep(e.retry_after)
                        except Exception:
                            await asyncio.sleep(0.5)
                else:
                    await asyncio.sleep(0.2)
        except asyncio.CancelledError:
            pass

    async def rrspam_loop(self, chat_id, msg_id, context):
        success_count = 0
        try:
            while True:
                delay = self.chat_delays.get(chat_id, 0.4)
                try:
                    text = random.choice(RR_MESSAGES)
                    await context.bot.send_message(chat_id=chat_id, text=text, reply_to_message_id=msg_id)
                    success_count += 1
                    GLOBAL_STATS["messages_sent"] += 1
                    await asyncio.sleep(delay)
                except asyncio.CancelledError:
                    raise
                except RetryAfter as e:
                    await asyncio.sleep(e.retry_after)
                except Exception:
                    await asyncio.sleep(0.5)
        except asyncio.CancelledError:
            pass

    async def imagespam_loop(self, chat_id, file_id, context):
        try:
            while True:
                delay = self.chat_delays.get(chat_id, 0.4)
                try:
                    await context.bot.send_photo(chat_id=chat_id, photo=file_id)
                    await asyncio.sleep(delay)
                except asyncio.CancelledError:
                    raise
                except RetryAfter as e:
                    await asyncio.sleep(e.retry_after)
                except Exception:
                    await asyncio.sleep(1.0)
        except asyncio.CancelledError:
            pass

    async def setdesc_loop(self, chat_id, descriptions, context, target_name=""):
        index = 0
        try:
            while True:
                delay = self.chat_delays.get(chat_id, 3.0)
                raw_desc = descriptions[index % len(descriptions)]
                desc = raw_desc.format(target=target_name) if target_name else raw_desc
                for bot_obj in ALL_BOTS.values():
                    try:
                        await bot_obj.set_chat_description(chat_id=chat_id, description=desc)
                        await asyncio.sleep(0.5)
                    except asyncio.CancelledError:
                        raise
                    except RetryAfter as e:
                        await asyncio.sleep(e.retry_after)
                    except Exception:
                        await asyncio.sleep(2.0)
                index += 1
                await asyncio.sleep(max(delay, 1.0))
        except asyncio.CancelledError:
            pass

    async def message_collector(self, update, context):
        msg = update.message or update.channel_post
        if not msg:
            return
            
        chat_id = update.effective_chat.id
        
        if chat_id in self.active_react_chats:
            try:
                await msg.react(reaction="🤣")
            except Exception:
                pass

        if not msg.text:
            return

        chat_id = update.effective_chat.id

        if chat_id in self.active_reply_targets:
            msg_id = update.message.message_id
            async with self.get_lock(chat_id):
                if chat_id not in self.pending_replies:
                    self.pending_replies[chat_id] = []
                self.pending_replies[chat_id].append(msg_id)

        if chat_id in self.active_rr_targets:
            sender_id = msg.from_user.id if msg.from_user else None
            if sender_id and sender_id == self.active_rr_targets[chat_id]:
                msg_id = msg.message_id
                async with self.get_lock(chat_id):
                    if chat_id not in self.pending_rr_replies:
                        self.pending_rr_replies[chat_id] = []
                    self.pending_rr_replies[chat_id].append(msg_id)

    async def spam_command(self, update, context):
        if not await self.check_owner(update):
            return
        chat = update.effective_chat
        if chat.type not in [ChatType.GROUP, ChatType.SUPERGROUP]:
            await update.message.reply_text("This command only works in groups!")
            return
        if not context.args:
            await update.message.reply_text("Usage: !spam <target>")
            return
        target_name = " ".join(context.args)
        chat_id = chat.id

        if chat_id in self.active_spam_tasks:
            for t in self.active_spam_tasks[chat_id]:
                t.cancel()
            del self.active_spam_tasks[chat_id]

        num_threads = self.chat_threads.get(chat_id, 1)
        tasks = [asyncio.create_task(self.spam_loop(chat_id, target_name, context, i+1)) for i in range(num_threads)]
        self.active_spam_tasks[chat_id] = tasks
        await update.message.reply_text(f"[Bot {self.bot_number}] Spam started with {num_threads} threads (0.4s delay)!")

    async def dspam_command(self, update, context):
        if not await self.check_owner(update):
            return
        chat_id = update.effective_chat.id
        if chat_id in self.active_spam_tasks:
            for t in self.active_spam_tasks[chat_id]:
                t.cancel()
            del self.active_spam_tasks[chat_id]
            await update.message.reply_text("Spam loop deactivated!")
        else:
            await update.message.reply_text("No active spam loop.")

    async def flower_nc_command(self, update, context):
        if not await self.check_owner(update):
            return
        chat = update.effective_chat
        if chat.type not in [ChatType.GROUP, ChatType.SUPERGROUP]:
            return
        if not context.args:
            return
        base_name = " ".join(context.args)
        task = asyncio.create_task(self.flower_nc_loop(chat.id, base_name, context))
        self.active_name_change_tasks[chat.id] = [task]
        await update.message.reply_text(f"[Bot {self.bot_number}] Flower NC started!")

    async def nc_emo_command(self, update, context):
        if not await self.check_owner(update):
            return
        chat = update.effective_chat
        if chat.type not in [ChatType.GROUP, ChatType.SUPERGROUP]:
            return
        if not context.args:
            return
        base_name = " ".join(context.args)
        task = asyncio.create_task(self.nc_emo_loop(chat.id, base_name, context))
        self.active_name_change_tasks[chat.id] = [task]
        await update.message.reply_text(f"[Bot {self.bot_number}] NC Emo started!")

    async def ncflag_command(self, update, context):
        if not await self.check_owner(update):
            return
        chat = update.effective_chat
        if chat.type not in [ChatType.GROUP, ChatType.SUPERGROUP]:
            return
        if not context.args:
            return
        base_name = " ".join(context.args)
        task = asyncio.create_task(self.nc_flag_loop(chat.id, base_name, context))
        self.active_name_change_tasks[chat.id] = [task]
        await update.message.reply_text(f"[Bot {self.bot_number}] NC Flag started!")

    async def dnc_command(self, update, context):
        if not await self.check_owner(update):
            return
        chat_id = update.effective_chat.id
        if chat_id in self.active_name_change_tasks:
            for t in self.active_name_change_tasks[chat_id]:
                t.cancel()
            del self.active_name_change_tasks[chat_id]
            await update.message.reply_text("Name change loop deactivated!")
        else:
            await update.message.reply_text("No active name change loop.")

    async def reply_command(self, update, context):
        if not await self.check_owner(update):
            return
        chat = update.effective_chat
        if chat.type not in [ChatType.GROUP, ChatType.SUPERGROUP]:
            return
        if not context.args:
            return
        target_name = " ".join(context.args)
        self.active_reply_targets[chat.id] = target_name
        self.pending_replies[chat.id] = []
        task = asyncio.create_task(self.reply_loop(chat.id, target_name, context))
        self.active_reply_tasks[chat.id] = task
        await update.message.reply_text(f"[Bot {self.bot_number}] Reply loop active for {target_name}!")

    async def dreply_command(self, update, context):
        if not await self.check_owner(update):
            return
        chat_id = update.effective_chat.id
        if chat_id in self.active_reply_tasks:
            self.active_reply_tasks[chat_id].cancel()
            del self.active_reply_tasks[chat_id]
        self.active_reply_targets.pop(chat_id, None)
        self.pending_replies.pop(chat_id, None)
        await update.message.reply_text("Reply loop deactivated!")

    async def rr_command(self, update, context):
        if not await self.check_owner(update):
            return
        reply_to = update.message.reply_to_message
        if not reply_to or not reply_to.from_user:
            await update.message.reply_text("Reply to a user message with !rr")
            return
        chat_id = update.effective_chat.id
        self.active_rr_targets[chat_id] = reply_to.from_user.id
        self.pending_rr_replies[chat_id] = []
        task = asyncio.create_task(self.rr_loop(chat_id, context))
        self.active_rr_tasks[chat_id] = task
        await update.message.reply_text(f"[Bot {self.bot_number}] Auto-RR active!")

    async def stoprr_command(self, update, context):
        if not await self.check_owner(update):
            return
        chat_id = update.effective_chat.id
        if chat_id in self.active_rr_tasks:
            self.active_rr_tasks[chat_id].cancel()
            del self.active_rr_tasks[chat_id]
        self.active_rr_targets.pop(chat_id, None)
        self.pending_rr_replies.pop(chat_id, None)
        await update.message.reply_text("RR deactivated!")

    async def rrspam_command(self, update, context):
        if not await self.check_owner(update):
            return
        reply_to = update.message.reply_to_message
        if not reply_to:
            return
        chat_id = update.effective_chat.id
        task = asyncio.create_task(self.rrspam_loop(chat_id, reply_to.message_id, context))
        self.active_rrspam_tasks[chat_id] = task
        await update.message.reply_text("RRSpam active!")

    async def imagespam_command(self, update, context):
        if not await self.check_owner(update):
            return
        msg = update.message
        if not msg or not msg.reply_to_message or not msg.reply_to_message.photo:
            await msg.reply_text("Reply to a photo with !imagespam")
            return
        file_id = msg.reply_to_message.photo[-1].file_id
        task = asyncio.create_task(self.imagespam_loop(msg.chat.id, file_id, context))
        self.active_imagespam_tasks[msg.chat.id] = task
        await msg.reply_text("ImageSpam active!")

    async def setdesc_command(self, update, context):
        if not await self.check_owner(update):
            return
        if not context.args:
            return
        target_name = " ".join(context.args)
        task = asyncio.create_task(self.setdesc_loop(update.effective_chat.id, SETDESC_MESSAGES, context, target_name))
        self.active_setdesc_tasks[update.effective_chat.id] = task
        await update.message.reply_text("SetDesc loop active!")

    async def dsetdesc_command(self, update, context):
        if not await self.check_owner(update):
            return
        chat_id = update.effective_chat.id
        if chat_id in self.active_setdesc_tasks:
            self.active_setdesc_tasks[chat_id].cancel()
            del self.active_setdesc_tasks[chat_id]
            await update.message.reply_text("SetDesc deactivated!")

    async def delay_command(self, update, context):
        if not await self.check_owner(update):
            return
        if not context.args:
            await update.message.reply_text("Usage: !delay <seconds>")
            return
        try:
            delay = float(context.args[0])
            chat_id = update.effective_chat.id
            self.chat_delays[chat_id] = delay
            await update.message.reply_text(f"Delay set to {delay}s")
        except ValueError:
            await update.message.reply_text("Invalid value!")

    async def threads_command(self, update, context):
        if not await self.check_owner(update):
            return
        if not context.args:
            await update.message.reply_text("Usage: !threads <number>")
            return
        try:
            threads = int(context.args[0])
            chat_id = update.effective_chat.id
            self.chat_threads[chat_id] = threads
            await update.message.reply_text(f"Threads set to {threads}")
        except ValueError:
            await update.message.reply_text("Invalid value!")

    async def dall_command(self, update, context):
        if not await self.check_owner(update):
            return
        chat_id = update.effective_chat.id
        all_dicts = [
            self.active_name_change_tasks, self.active_spam_tasks,
            self.active_ncflag_tasks, self.active_reply_tasks,
            self.active_rr_tasks, self.active_rrspam_tasks, self.active_imagespam_tasks,
            self.active_setdesc_tasks
        ]
        for d in all_dicts:
            if chat_id in d:
                val = d[chat_id]
                if isinstance(val, list):
                    for t in val:
                        t.cancel()
                else:
                    val.cancel()
                del d[chat_id]
        self.active_reply_targets.pop(chat_id, None)
        self.pending_replies.pop(chat_id, None)
        self.active_rr_targets.pop(chat_id, None)
        self.pending_rr_replies.pop(chat_id, None)
        await update.message.reply_text("All loops deactivated!")

    async def sudo_command(self, update, context):
        if update.effective_user.id != self.owner_id:
            return
        if update.message.reply_to_message:
            uid = update.message.reply_to_message.from_user.id
            self.sudo_users.add(uid)
            await update.message.reply_text(f"User {uid} granted SUDO!")

    async def unsudo_command(self, update, context):
        if update.effective_user.id != self.owner_id:
            return
        if update.message.reply_to_message:
            uid = update.message.reply_to_message.from_user.id
            if uid in self.sudo_users:
                self.sudo_users.remove(uid)
                await update.message.reply_text(f"User {uid} removed from SUDO!")

    async def lock_command(self, update, context):
        if not await self.check_owner(update):
            return
        from telegram import ChatPermissions
        perms = ChatPermissions(can_send_messages=False)
        for bot_obj in ALL_BOTS.values():
            try:
                await bot_obj.set_chat_permissions(chat_id=update.effective_chat.id, permissions=perms)
                break
            except Exception:
                pass
        await update.message.reply_text("Chat locked!")

    async def unlock_command(self, update, context):
        if not await self.check_owner(update):
            return
        from telegram import ChatPermissions
        perms = ChatPermissions(can_send_messages=True, can_send_polls=True, can_send_other_messages=True)
        for bot_obj in ALL_BOTS.values():
            try:
                await bot_obj.set_chat_permissions(chat_id=update.effective_chat.id, permissions=perms)
                break
            except Exception:
                pass
        await update.message.reply_text("Chat unlocked!")

    async def admins_command(self, update, context):
        if not await self.check_owner(update):
            return
        chat = update.effective_chat
        if chat.type not in [ChatType.GROUP, ChatType.SUPERGROUP]:
            return
        promoted = 0
        for bot_id in ALL_BOT_IDS:
            try:
                await context.bot.promote_chat_member(chat_id=chat.id, user_id=bot_id, can_change_info=True, can_delete_messages=True, can_invite_users=True)
                promoted += 1
            except Exception:
                pass
        await update.message.reply_text(f"Promoted {promoted} bots to admin!")

    async def leaveall_command(self, update, context):
        if not await self.check_owner(update):
            return
        chat_id = update.effective_chat.id
        for bot_obj in ALL_BOTS.values():
            try:
                await bot_obj.leave_chat(chat_id)
            except Exception:
                pass

    async def broadcast_command(self, update, context):
        if not await self.check_owner(update):
            return
        if not context.args:
            return
        text = " ".join(context.args)
        for chat_id in KNOWN_CHATS:
            for bot_obj in ALL_BOTS.values():
                try:
                    await bot_obj.send_message(chat_id=chat_id, text=text)
                    await asyncio.sleep(0.05)
                except Exception:
                    pass
        await update.message.reply_text("Broadcast complete!")

    async def stats_command(self, update, context):
        if not await self.check_owner(update):
            return
        msg = f"Stats:\n- Messages: {GLOBAL_STATS['messages_sent']}\n- Name Changes: {GLOBAL_STATS['name_changes']}"
        await update.message.reply_text(msg)

async def run_bot(token, bot_number, owner_id):
    while True:
        bot_instance = BotInstance(bot_number, owner_id)
        builder = Application.builder().token(token)
        application = builder.build()

        async def prefix_handler(update, context):
            if not update.message or not update.message.text:
                return
            text = update.message.text
            if text.startswith('!'):
                parts = text[1:].split()
                if not parts:
                    return
                command = parts[0].lower()
                context.args = parts[1:]
                
                cmd_map = {
                    "start": bot_instance.start,
                    "menu": bot_instance.start,
                    "flowernc": bot_instance.flower_nc_command,
                    "ncemo": bot_instance.nc_emo_command,
                    "ncflag": bot_instance.ncflag_command,
                    "dnc": bot_instance.dnc_command,
                    "spam": bot_instance.spam_command,
                    "dspam": bot_instance.dspam_command,
                    "reply": bot_instance.reply_command,
                    "dreply": bot_instance.dreply_command,
                    "rr": bot_instance.rr_command,
                    "drr": bot_instance.stoprr_command,
                    "rrspam": bot_instance.rrspam_command,
                    "imagespam": bot_instance.imagespam_command,
                    "setdesc": bot_instance.setdesc_command,
                    "dsetdesc": bot_instance.dsetdesc_command,
                    "lock": bot_instance.lock_command,
                    "unlock": bot_instance.unlock_command,
                    "delay": bot_instance.delay_command,
                    "threads": bot_instance.threads_command,
                    "target": bot_instance.spam_command,
                    "dall": bot_instance.dall_command,
                    "ping": bot_instance.ping_command,
                    "uptime": bot_instance.uptime_command,
                    "sudo": bot_instance.sudo_command,
                    "unsudo": bot_instance.unsudo_command,
                    "admins": bot_instance.admins_command,
                    "leaveall": bot_instance.leaveall_command,
                    "stats": bot_instance.stats_command,
                    "broadcast": bot_instance.broadcast_command,
                }
                
                if command in cmd_map:
                    await cmd_map[command](update, context)
            else:
                await bot_instance.message_collector(update, context)

        application.add_handler(MessageHandler(filters.ALL & (~filters.COMMAND), prefix_handler))

        try:
            await application.initialize()
            await application.start()
            me = await application.bot.get_me()
            ALL_BOT_IDS.add(me.id)
            ALL_BOTS[me.id] = application.bot
            print(f"Bot {bot_number} started successfully as @{me.username}!")
            BOT_START_TIMES[bot_number] = time.time()
            if application.updater:
                await application.updater.start_polling(drop_pending_updates=True)

            while True:
                await asyncio.sleep(3600)
        except Exception as e:
            print(f"Bot {bot_number} error: {e}")
            await asyncio.sleep(5)
            continue
        finally:
            try:
                if application.updater:
                    await application.updater.stop()
                await application.stop()
                await application.shutdown()
            except Exception:
                pass
        break

async def keepalive_server():
    async def handle(request):
        return web.Response(text="OK")
    app = web.Application()
    app.router.add_get("/", handle)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.getenv("BOT_PORT", 3000))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    print(f"Keepalive server running on port {port}")

async def main():
    print(f"Starting {len(BOT_TOKENS)} bots for owner ID: {OWNER_ID}")
    asyncio.create_task(keepalive_server())
    tasks = [asyncio.create_task(run_bot(token, i, OWNER_ID)) for i, token in enumerate(BOT_TOKENS, 1)]
    await asyncio.gather(*tasks)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Goodbye!")
