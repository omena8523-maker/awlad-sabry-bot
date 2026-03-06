"""
بوت تيليجرام - شركة اولاد صبري للذهب والفضة
=============================================
pip install python-telegram-bot requests beautifulsoup4 lxml gspread google-auth

طريقة رفع الصور (من الأدمن):
  ابعت صورة مع كابشن بالشكل:
    خواتم_21_3.5g      ← منتج + عيار + وزن
    إنسيال_18_5g
    غوايش_21           ← بدون وزن (هتظهر لكل نطاقات الوزن)
"""

import logging
import re
import sys
import io
from datetime import datetime
from pathlib import Path

# ── إصلاح encoding على Windows ──
if sys.platform == "win32":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

import requests
from bs4 import BeautifulSoup
from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup,
    ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove, InputMediaPhoto,
)
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, ConversationHandler, ContextTypes, filters,
)

# ═══════════════════════════════════════════
#  إعدادات
# ═══════════════════════════════════════════
BOT_TOKEN      = "8655101418:AAGl489cwxLurRpT_0r1546XYcqBJYwh7aesz_I"
ADMIN_CHAT_ID  = 1773496062
WHATSAPP_NUM   = "201276169518"
BRANCH_ADDRESS = "البلينا - شارع كنيسة العذراء مريم"
BRANCH_MAP_URL = "https://maps.app.goo.gl/Dwoi7g8CBXAu2eBq9"
LOGO_PATH      = "SABRY_JPG.png"
GOOGLE_CREDS   = "credentials.json"
SHEET_ID       = "1CqEU4NLZIowrqlNWr4sV3TFRKFa35MkMUP1hUrgW7VA"

GOLD_URL   = "https://goldbullioneg.com/%d8%a3%d8%b3%d8%b9%d8%a7%d8%b1-%d8%a7%d9%84%d8%b0%d9%87%d8%a8/"
SILVER_URL = "https://goldbullioneg.com/%d8%a3%d8%b3%d8%b9%d8%a7%d8%b1-%d8%a7%d9%84%d8%b3%d8%a8%d8%a7%d8%a6%d9%83-%d9%88%d8%a7%d9%84%d8%b9%d9%85%d9%84%d8%a7%d8%aa/"

# ═══════════════════════════════════════════
#  مصنعيات
# ═══════════════════════════════════════════
JEWELRY_MAKANYA = 200   # جنيه/جرام

BTC_GOLD_MAKANYA = {
    1.0: 185, 2.5: 110, 5.0: 85,  10.0: 82,
    20.0: 80, 31.1: 79, 50.0: 77, 100.0: 75, 116.65: 65,
}
BTC_SILVER_MAKANYA = 10  # جنيه/جرام

# ═══════════════════════════════════════════
#  أوزان المشغولات
# ═══════════════════════════════════════════
JEWELRY_WEIGHTS = {
    "خواتم":    (1.0,   20.0),
    "إنسيال":   (1.0,   20.0),
    "غوايش":    (5.0,   30.0),
    "معصم":     (12.0,  85.0),
    "دلوعة":    (1.0,   25.0),
    "حلقان":    (1.0,   20.0),
    "طقم كامل": (6.0,  120.0),
    "أساور":    (8.0,   50.0),
    "شرابة":    (7.0,  150.0),
    "توينز":    (2.5,   20.0),
    "دبل":      (1.5,    6.0),
    "محابس":    (1.0,   10.0),
}

BTC_GOLD_WEIGHTS   = sorted(BTC_GOLD_MAKANYA.keys())
BTC_SILVER_WEIGHTS = [1.0, 2.5, 5.0, 10.0, 20.0, 31.1,
                      50.0, 100.0, 250.0, 500.0, 1000.0]

# ═══════════════════════════════════════════
#  قاموس الصور
#  {"خواتم_21": [{"file_id": "...", "weight": 3.5}, ...]}
# ═══════════════════════════════════════════
PHOTOS_DB: dict = {}
PHOTOS_DB_PATH = Path("photos_db.json")

def load_photos_db():
    """يحمّل الصور من الملف عند بدء التشغيل"""
    global PHOTOS_DB
    try:
        if PHOTOS_DB_PATH.exists():
            import json
            with open(PHOTOS_DB_PATH, encoding="utf-8") as f:
                PHOTOS_DB = json.load(f)
            total = sum(len(v) for v in PHOTOS_DB.values())
            logging.info("photos_db loaded: %d صورة في %d منتج", total, len(PHOTOS_DB))
    except Exception as e:
        logging.error("photos_db load error: %s", e)

def save_photos_db():
    """يحفظ الصور في الملف"""
    try:
        import json
        with open(PHOTOS_DB_PATH, "w", encoding="utf-8") as f:
            json.dump(PHOTOS_DB, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logging.error("photos_db save error: %s", e)

# ═══════════════════════════════════════════
#  عروض رمضان
# ═══════════════════════════════════════════
RAMADAN_OFFERS = [
    {"title": "عروض رمضان 1",
     "url": "https://www.facebook.com/photo?fbid=1359971262814665"},
    {"title": "عروض رمضان 2",
     "url": "https://www.facebook.com/photo?fbid=1361594912652300"},
    {"title": "عروض رمضان 3",
     "url": "https://www.facebook.com/photo?fbid=1369190415226083"},
]
MANUAL_OFFERS: list = []

# ═══════════════════════════════════════════
#  حالات المحادثة
# ═══════════════════════════════════════════
(ST_MAIN, ST_CAT, ST_KARAR, ST_PROD,
 ST_BUDGET, ST_SLAB, ST_CONTACT) = range(7)

# ═══════════════════════════════════════════
#  جلب الأسعار — كاش 60 ثانية
# ═══════════════════════════════════════════
_cache: dict = {"ts": 0, "data": None}

def _now():
    return int(datetime.now().timestamp())

def _fmt(v):
    return f"{v:,}" if v else "---"

def get_prices() -> dict:
    if _cache["data"] and _now() - _cache["ts"] < 60:
        return _cache["data"]

    result  = {}
    headers = {"User-Agent": "Mozilla/5.0"}

    # ── ذهب ──
    try:
        r    = requests.get(GOLD_URL, timeout=15, headers=headers)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "lxml")
        for a in soup.find_all("a", href=True):
            href = a["href"]
            if "buy=" not in href or "sell=" not in href:
                continue
            try:
                buy  = int(re.search(r"buy=(\d+)",  href).group(1))
                sell = int(re.search(r"sell=(\d+)", href).group(1))
                m    = re.search(r"item=([^&]+)", href)
                if not m:
                    continue
                item = requests.utils.unquote(m.group(1))
                for k in ("24", "21", "18"):
                    if f"عيار {k}" in item and k not in result:
                        result[k] = {"buy": buy, "sell": sell}
            except Exception:
                pass
    except Exception as e:
        logging.error("Gold fetch: %s", e)

    # عيار 24 من 21
    if "24" not in result and "21" in result:
        b21 = result["21"]["buy"]
        s21 = result["21"]["sell"]
        result["24"] = {"buy": round(b21 * 24 / 21),
                        "sell": round(s21 * 24 / 21)}

    # ── فضة ──
    try:
        r2    = requests.get(SILVER_URL, timeout=15, headers=headers)
        r2.raise_for_status()
        soup2 = BeautifulSoup(r2.text, "lxml")
        for a in soup2.find_all("a", href=True):
            href = a["href"]
            if "buy=" not in href or "sell=" not in href:
                continue
            try:
                buy  = int(re.search(r"buy=(\d+)",  href).group(1))
                sell = int(re.search(r"sell=(\d+)", href).group(1))
                m    = re.search(r"item=([^&]+)", href)
                if not m:
                    continue
                item = requests.utils.unquote(m.group(1))
                if ("فضة" in item or "silver" in item.lower()) and "silver" not in result:
                    result["silver"] = {"buy": buy, "sell": sell}
            except Exception:
                pass
        # fallback نصي
        if "silver" not in result:
            text2 = soup2.get_text("\n", strip=True)
            for line in text2.split("\n"):
                if "فضة" in line or "الفضة" in line:
                    nums = [int(x) for x in re.findall(r"\d+", line)
                            if 5 <= int(x) <= 500]
                    if len(nums) >= 2:
                        result["silver"] = {"buy": nums[0], "sell": nums[1]}
                        break
                    elif len(nums) == 1:
                        result["silver"] = {"buy": nums[0], "sell": nums[0]}
                        break
    except Exception as e:
        logging.warning("Silver fetch: %s", e)

    # fallback للفضة
    if "silver" not in result and "24" in result:
        g24  = result["24"]["buy"]
        silv = round(g24 * 0.0127)
        result["silver"] = {"buy": silv, "sell": round(silv * 0.97)}

    result["updated"] = datetime.now().strftime("آخر تحديث: %H:%M")

    if result.get("21"):
        _cache["data"] = result
        _cache["ts"]   = _now()
        logging.info("Prices: 21=%s 18=%s 24=%s silver=%s",
                     result.get("21", {}).get("sell"),
                     result.get("18", {}).get("sell"),
                     result.get("24", {}).get("sell"),
                     result.get("silver", {}).get("sell"))
        return result
    return _cache["data"] or {}

# ═══════════════════════════════════════════
#  حساب السبيكة
# ═══════════════════════════════════════════
def calc_slab(weight: float, metal: str) -> dict | None:
    try:
        p = get_prices()
        if metal == "gold":
            gram = p.get("24", {}).get("buy")
            if not gram:
                return None
            mak = next(
                (BTC_GOLD_MAKANYA[w] for w in sorted(BTC_GOLD_MAKANYA) if weight <= w),
                75
            )
        else:
            gram = p.get("silver", {}).get("buy") or 35
            mak  = BTC_SILVER_MAKANYA
        return {
            "gram": gram, "mak": mak, "weight": weight,
            "base":      gram * weight,
            "total_mak": mak  * weight,
            "total":     gram * weight + mak * weight,
        }
    except Exception as e:
        logging.error("calc_slab: %s", e)
        return None

# ═══════════════════════════════════════════
#  نظام الصور
# ═══════════════════════════════════════════
def get_photo_fids(product: str, karar: str, w_min: float, w_max: float) -> list:
    key     = f"{product}_{karar}"
    entries = PHOTOS_DB.get(key, [])
    if not entries:
        return []

    with_w    = [e for e in entries if e.get("weight") is not None]
    without_w = [e for e in entries if e.get("weight") is None]

    if with_w:
        # محاولة 1: النطاق المطلوب
        matched = [e["file_id"] for e in with_w
                   if w_min <= e["weight"] <= w_max]
        if matched:
            return matched

        # محاولة 2: وسّع النطاق 50% تلقائي
        mid    = (w_min + w_max) / 2
        spread = (w_max - w_min) / 2 * 1.5
        matched = [e["file_id"] for e in with_w
                   if (mid - spread) <= e["weight"] <= (mid + spread)]
        if matched:
            return matched

        return []

    # صور بدون وزن — بتظهر دايماً
    return [e["file_id"] for e in without_w]

async def send_product_photos(msg_obj, product: str, karar: str,
                               w_min: float, w_max: float) -> bool:
    fids = get_photo_fids(product, karar, w_min, w_max)
    if not fids:
        return False
    try:
        # تيليجرام بيسمح بـ 10 صور كحد أقصى في album واحد
        # لو أكتر — نبعتهم على batches
        batch_size = 10
        for i in range(0, len(fids), batch_size):
            batch = fids[i:i + batch_size]
            if len(batch) == 1:
                await msg_obj.reply_photo(
                    batch[0],
                    caption=f"صور {product} عيار {karar}" if i == 0 else "")
            else:
                media = [InputMediaPhoto(
                    fid,
                    caption=f"صور {product} عيار {karar}" if j == 0 and i == 0 else ""
                ) for j, fid in enumerate(batch)]
                await msg_obj.reply_media_group(media=media)
        return True
    except Exception as e:
        logging.error("send_photos: %s", e)
        return False

# ═══════════════════════════════════════════
#  Google Sheets + CSV
# ═══════════════════════════════════════════
HEADERS = ["التوقيت", "User ID", "يوزر", "الاسم", "الهاتف",
           "الفئة", "المنتج", "العيار", "الميزانية",
           "الوزن المقدر", "وزن السبيكة", "ملاحظات"]

CAT_LABELS = {
    "cat_jewelry":     "مشغولات ذهب",
    "cat_gold_slab":   "سبيكة ذهب BTC",
    "cat_silver_slab": "سبيكة فضة BTC",
    "cat_coins":       "عملات ذهبية",
}

def save_order(data: dict):
    uid   = str(data.get("uid",   ""))
    phone = str(data.get("phone", ""))
    # ' قبل الأرقام الطويلة يجبر Sheets/Excel على معاملتها كـ text
    row = [
        data.get("ts", ""),
        "'" + uid,
        data.get("username", ""),
        data.get("name", ""),
        "'" + phone,
        CAT_LABELS.get(data.get("cat", ""), data.get("cat", "")),
        data.get("product", ""),
        data.get("karar", ""),
        data.get("budget", ""),
        data.get("weight", ""),
        data.get("slab_w", ""),
        "",
    ]
    logging.info("save_order uid=%s cat=%s", uid, data.get("cat"))

    # ── Google Sheets ──
    if SHEET_ID and Path(GOOGLE_CREDS).exists():
        try:
            import gspread
            from google.oauth2.service_account import Credentials
            creds = Credentials.from_service_account_file(
                GOOGLE_CREDS,
                scopes=[
                    "https://www.googleapis.com/auth/spreadsheets",
                    "https://www.googleapis.com/auth/drive",
                ])
            sh    = gspread.authorize(creds).open_by_key(SHEET_ID).sheet1
            first = sh.row_values(1) if sh.row_count > 0 else []
            if not first or first[0] != HEADERS[0]:
                sh.insert_row(HEADERS, 1, value_input_option="RAW")
            sh.append_row(row, value_input_option="RAW")
            logging.info("Sheets OK")
        except Exception as e:
            logging.error("Sheets ERROR: %s", e)
    else:
        logging.warning("credentials.json غير موجود - CSV backup")

    # ── CSV ──
    try:
        import csv
        path   = Path("orders_backup.csv")
        is_new = not path.exists()
        csv_row = [c.lstrip("'") for c in row]  # في CSV بدون ' لأنه text أصلاً
        with open(path, "a", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            if is_new:
                w.writerow(HEADERS)
            w.writerow(csv_row)
        logging.info("CSV saved")
    except Exception as e:
        logging.error("CSV ERROR: %s", e)

# ═══════════════════════════════════════════
#  كيبوردات
# ═══════════════════════════════════════════
def kb_main():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("💰 أسعار اليوم",  callback_data="mn_price"),
         InlineKeyboardButton("🎁 العروض",        callback_data="mn_offers")],
        [InlineKeyboardButton("💍 تسوق الآن",     callback_data="mn_order"),
         InlineKeyboardButton("📦 منتجاتنا",      callback_data="mn_products")],
        [InlineKeyboardButton("💬 واتساب",        callback_data="mn_wa"),
         InlineKeyboardButton("📍 موقع الفرع",   callback_data="mn_loc")],
    ])

def kb_cat():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("💍 مشغولات ذهب",   callback_data="cat_jewelry"),
         InlineKeyboardButton("🥇 سبيكة ذهب BTC", callback_data="cat_gold_slab")],
        [InlineKeyboardButton("🥈 سبيكة فضة BTC", callback_data="cat_silver_slab"),
         InlineKeyboardButton("🪙 عملات ذهبية",   callback_data="cat_coins")],
        [InlineKeyboardButton("🔙 رجوع",           callback_data="go_home")],
    ])

def kb_karar():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✨ عيار 21", callback_data="kr_21"),
         InlineKeyboardButton("💛 عيار 18", callback_data="kr_18")],
        [InlineKeyboardButton("🔙 رجوع",    callback_data="back_cat"),
         InlineKeyboardButton("🏠 البداية", callback_data="go_home")],
    ])

def kb_products():
    rows = []
    row  = []
    for p in JEWELRY_WEIGHTS:
        row.append(InlineKeyboardButton(p, callback_data=f"pr_{p}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([InlineKeyboardButton("🔙 رجوع", callback_data="back_karar"),
                  InlineKeyboardButton("🏠 البداية", callback_data="go_home")])
    return InlineKeyboardMarkup(rows)

def kb_gold_slabs():
    rows = []
    row  = []
    for w in BTC_GOLD_WEIGHTS:
        row.append(InlineKeyboardButton(f"{w:g}g", callback_data=f"gs_{w}"))
        if len(row) == 3:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([InlineKeyboardButton("🔙 رجوع", callback_data="back_cat"),
                  InlineKeyboardButton("🏠 البداية", callback_data="go_home")])
    return InlineKeyboardMarkup(rows)

def kb_silver_slabs():
    rows = []
    row  = []
    for w in BTC_SILVER_WEIGHTS:
        row.append(InlineKeyboardButton(f"{w:g}g", callback_data=f"ss_{w}"))
        if len(row) == 3:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([InlineKeyboardButton("🔙 رجوع", callback_data="back_cat"),
                  InlineKeyboardButton("🏠 البداية", callback_data="go_home")])
    return InlineKeyboardMarkup(rows)

def kb_contact():
    return ReplyKeyboardMarkup(
        [[KeyboardButton("ابعت رقمي", request_contact=True)]],
        resize_keyboard=True, one_time_keyboard=True)

def kb_wa(txt=""):
    if not txt:
        txt = "أهلاً، تواصلت من البوت"
    return InlineKeyboardMarkup([[
        InlineKeyboardButton(
            "💬 واتساب",
            url=f"https://wa.me/{WHATSAPP_NUM}?text={requests.utils.quote(txt)}")
    ]])

# ═══════════════════════════════════════════
#  /start  و  /menu
# ═══════════════════════════════════════════
async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data.clear()
    cap = "أهلاً بيك في *شركة اولاد صبري للذهب والفضة*\n\nاختار من المنيو"
    try:
        with open(LOGO_PATH, "rb") as f:
            await update.message.reply_photo(
                f, caption=cap, parse_mode="Markdown", reply_markup=kb_main())
    except FileNotFoundError:
        await update.message.reply_text(cap, parse_mode="Markdown", reply_markup=kb_main())
    return ST_MAIN

async def cmd_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("اختار من المنيو", reply_markup=kb_main())
    return ST_MAIN

# ═══════════════════════════════════════════
#  المنيو الرئيسي
# ═══════════════════════════════════════════
async def cb_main(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    d = q.data

    if d == "go_home":
        ctx.user_data.clear()
        await q.message.reply_text("اختار من المنيو", reply_markup=kb_main())
        return ST_MAIN

    if d == "mn_order":
        await q.message.reply_text("اختار نوع المنتج", reply_markup=kb_cat())
        return ST_CAT

    if d == "mn_price":
        try:
            p    = get_prices()
            g24  = p.get("24",     {})
            g21  = p.get("21",     {})
            g18  = p.get("18",     {})
            silv = p.get("silver", {})
            msg  = (
                "*أسعار اليوم*\n\n"
                f"عيار 24: شراء *{_fmt(g24.get('buy'))}* | بيع *{_fmt(g24.get('sell'))}*\n"
                f"عيار 21: شراء *{_fmt(g21.get('buy'))}* | بيع *{_fmt(g21.get('sell'))}*\n"
                f"عيار 18: شراء *{_fmt(g18.get('buy'))}* | بيع *{_fmt(g18.get('sell'))}*\n"
                f"فضة:     شراء *{_fmt(silv.get('buy'))}* | بيع *{_fmt(silv.get('sell'))}*\n\n"
                f"_{p.get('updated', '')}_\n\n"
                "_الأسعار للاسترشاد فقط_"
            )
        except Exception:
            msg = "مش قادر أجيب الأسعار دلوقتي، جرب بعد شوية"
        await q.message.reply_text(msg, parse_mode="Markdown")
        return ST_MAIN

    if d == "mn_offers":
        all_o = RAMADAN_OFFERS + MANUAL_OFFERS
        if not all_o:
            await q.message.reply_text("مفيش عروض دلوقتي")
            return ST_MAIN
        btns = []
        msg  = "*العروض الحالية*\n\n"
        for o in all_o:
            msg += f"• *{o['title']}*\n"
            if o.get("desc"):
                msg += o["desc"] + "\n"
            if o.get("file_id"):
                try:
                    await q.message.reply_photo(o["file_id"], caption=o["title"])
                except Exception:
                    pass
            elif o.get("url"):
                btns.append([InlineKeyboardButton(
                    f"مشاهدة {o['title']}", url=o["url"])])
        btns.append([InlineKeyboardButton(
            "واتساب للاستفسار",
            url=f"https://wa.me/{WHATSAPP_NUM}?text=عايز+أعرف+العروض")])
        await q.message.reply_text(
            msg, parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(btns))
        return ST_MAIN

    if d == "mn_products":
        await q.message.reply_text(
            "*منتجاتنا*\n\n"
            "*مشغولات ذهب عيار 18 و21:*\n"
            "خواتم | إنسيال | غوايش | معصم | دلوعة | حلقان\n"
            "طقم كامل | أساور | شرابة | توينز | دبل | محابس\n\n"
            "*سبائك BTC ذهب عيار 24:*\n"
            "1g - 2.5g - 5g - 10g - 20g - 31.1g - 50g - 100g\n\n"
            "*سبائك BTC فضة عيار 999:*\n"
            "من 1g الى 1000g\n\n"
            "*عملات ذهبية:*\n"
            "ربع جنيه | نص جنيه | جنيه",
            parse_mode="Markdown", reply_markup=kb_main())
        return ST_MAIN

    if d == "mn_wa":
        await q.message.reply_text(
            "تواصل معنا", reply_markup=kb_wa("أهلاً تواصلت من البوت"))
        return ST_MAIN

    if d == "mn_loc":
        await q.message.reply_text(
            f"*موقع الفرع*\n\n{BRANCH_ADDRESS}",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton("افتح الخريطة", url=BRANCH_MAP_URL)
            ]]))
        return ST_MAIN

    return ST_MAIN

# ═══════════════════════════════════════════
#  اختيار الفئة
# ═══════════════════════════════════════════
async def cb_cat(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    d = q.data

    if d == "go_home":
        ctx.user_data.clear()
        await q.message.reply_text("اختار من المنيو", reply_markup=kb_main())
        return ST_MAIN

    ctx.user_data["cat"] = d

    if d == "cat_jewelry":
        await q.message.reply_text("اختار العيار", reply_markup=kb_karar())
        return ST_KARAR

    if d == "cat_gold_slab":
        p   = get_prices()
        g24 = p.get("24", {}).get("buy")
        note = f"سعر الجرام عيار 24 (شراء): *{_fmt(g24)}* جنيه\n\n" if g24 else ""
        await q.message.reply_text(
            f"{note}اختار وزن السبيكة",
            parse_mode="Markdown", reply_markup=kb_gold_slabs())
        return ST_SLAB

    if d == "cat_silver_slab":
        p    = get_prices()
        silv = p.get("silver", {}).get("buy")
        note = f"سعر الجرام فضة (شراء): *{_fmt(silv)}* جنيه\n\n" if silv else ""
        await q.message.reply_text(
            f"{note}اختار وزن سبيكة الفضة",
            parse_mode="Markdown", reply_markup=kb_silver_slabs())
        return ST_SLAB

    if d == "cat_coins":
        try:
            p   = get_prices()
            g21 = p.get("21", {}).get("buy")
            coins = [("ربع جنيه", 1.995), ("نص جنيه", 3.990), ("جنيه", 7.980)]
            msg = "*عملات الجنيه الذهبي - عيار 21*\n\n"
            if g21:
                for name, w in coins:
                    msg += f"• *{name}* (~{w}g) = *{_fmt(round(g21 * w))}* جنيه تقريبا\n"
                msg += "\n_الأسعار تقديرية للاسترشاد فقط_\n"
            else:
                msg += "ربع جنيه | نص جنيه | جنيه\n"
            msg += "_للسعر الفعلي والمخزون تواصل معنا_"
        except Exception:
            msg = "*عملات الجنيه الذهبي*\n\nربع جنيه | نص جنيه | جنيه\n\nتواصل معنا"
        await q.message.reply_text(
            msg, parse_mode="Markdown",
            reply_markup=kb_wa("أهلاً، عايز أعرف عن العملات الذهبية"))
        return ST_MAIN

    return ST_MAIN

# ═══════════════════════════════════════════
#  عيار
# ═══════════════════════════════════════════
async def cb_karar(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    d = q.data

    if d == "back_cat":
        await q.message.reply_text("اختار نوع المنتج", reply_markup=kb_cat())
        return ST_CAT

    karar = d.replace("kr_", "")
    ctx.user_data["karar"] = karar
    await q.message.reply_text(
        f"عيار *{karar}* - اختار نوع القطعة",
        parse_mode="Markdown", reply_markup=kb_products())
    return ST_PROD

# ═══════════════════════════════════════════
#  المنتج
# ═══════════════════════════════════════════
async def cb_product(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    d = q.data

    if d == "back_karar":
        await q.message.reply_text("اختار العيار", reply_markup=kb_karar())
        return ST_KARAR

    product = d.replace("pr_", "")
    karar   = ctx.user_data.get("karar", "21")
    ctx.user_data["product"] = product
    w_min, w_max = JEWELRY_WEIGHTS[product]

    try:
        p          = get_prices()
        gram_price = p.get(karar, {}).get("buy")
        if not gram_price:
            raise ValueError("no price")

        cost      = gram_price + JEWELRY_MAKANYA
        price_min = round(w_min * cost)
        price_max = round(w_max * cost)

        ctx.user_data.update({
            "gram_price": gram_price, "cost": cost,
            "w_min": w_min, "w_max": w_max, "price_min": price_min,
        })
        msg = (
            f"*{product}* | عيار *{karar}*\n\n"
            f"سعر الجرام: *{_fmt(gram_price)}* + مصنعية *{JEWELRY_MAKANYA}* = *{_fmt(cost)}* ج/ج\n\n"
            f"الأوزان المتاحة عندنا:\n"
            f"من *{w_min:g}g* = *{_fmt(price_min)}* جنيه\n"
            f"الى *{w_max:g}g* = *{_fmt(price_max)}* جنيه\n\n"
            f"اكتب ميزانيتك بالجنيه\n_مثال: 20000_\n\n"
            f"_الأسعار تقديرية للاسترشاد فقط_"
        )
    except Exception as e:
        logging.error("cb_product: %s", e)
        ctx.user_data.update({
            "gram_price": None, "cost": None,
            "w_min": w_min, "w_max": w_max, "price_min": 0,
        })
        msg = (
            f"*{product}* | عيار *{karar}*\n\n"
            f"الأوزان: *{w_min:g}g - {w_max:g}g*\n\n"
            f"اكتب ميزانيتك بالجنيه\n_مثال: 20000_"
        )

    await q.message.reply_text(msg, parse_mode="Markdown")
    return ST_BUDGET

# ═══════════════════════════════════════════
#  الميزانية
# ═══════════════════════════════════════════
async def handle_budget(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    # زر رجوع
    if update.callback_query:
        q = update.callback_query
        await q.answer()
        if q.data == "back_prod":
            await q.message.reply_text("اختار نوع القطعة", reply_markup=kb_products())
            return ST_PROD
        if q.data == "go_home":
            ctx.user_data.clear()
            await q.message.reply_text("اختار من المنيو", reply_markup=kb_main())
            return ST_MAIN
        return ST_BUDGET

    raw = re.sub(r"[,،\s]", "", update.message.text or "")
    try:
        budget = int(raw)
    except ValueError:
        await update.message.reply_text(
            "اكتب رقم بس، مثال: 20000",
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton("🔙 رجوع", callback_data="back_prod"),
                InlineKeyboardButton("🏠 البداية", callback_data="go_home"),
            ]]))
        return ST_BUDGET

    product   = ctx.user_data.get("product", "")
    karar     = ctx.user_data.get("karar", "21")
    cost      = ctx.user_data.get("cost")
    w_min     = ctx.user_data.get("w_min", 0)
    w_max     = ctx.user_data.get("w_max", 999)
    price_min = ctx.user_data.get("price_min", 0)
    g_price   = ctx.user_data.get("gram_price")

    ctx.user_data["budget"] = f"{budget:,} جنيه"

    if not cost:
        try:
            p       = get_prices()
            g_price = p.get(karar, {}).get("buy")
            if g_price:
                cost      = g_price + JEWELRY_MAKANYA
                price_min = round(w_min * cost)
                ctx.user_data.update({
                    "gram_price": g_price, "cost": cost, "price_min": price_min
                })
        except Exception:
            pass

    if cost and budget < price_min:
        await update.message.reply_text(
            f"الميزانية أقل من أصغر قطعة عندنا\n\n"
            f"أصغر {product} عيار {karar}: *{w_min:g}g*\n"
            f"سعرها تقريبا: *{_fmt(price_min)}* جنيه\n\n"
            f"اكتب ميزانية تانية أو تواصل معنا",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("💬 واتساب", url=f"https://wa.me/{WHATSAPP_NUM}?text=أهلاً+عايز+{product}+عيار+{karar}")],
                [InlineKeyboardButton("🔙 رجوع", callback_data="back_prod"),
                 InlineKeyboardButton("🏠 البداية", callback_data="go_home")],
            ]))
        return ST_BUDGET

    if cost:
        w_actual = min(round(budget / cost, 2), w_max)
        ctx.user_data["weight"] = f"{w_actual:.2f}g"
        extra = f"\n_أكبر قطعة عندنا {w_max:g}g_" if budget / cost > w_max else ""
        result = (
            f"*تحليل طلبك*\n\n"
            f"المنتج: *{product}* | عيار *{karar}*\n"
            f"ميزانيتك: *{_fmt(budget)}* جنيه\n"
            f"سعر الجرام: *{_fmt(g_price)}* + مصنعية *{JEWELRY_MAKANYA}* = *{_fmt(cost)}*\n"
            f"الوزن المقدر: *{w_actual:.1f}g*{extra}\n\n"
            f"_الأسعار تقديرية وغير ملزمة_"
        )
    else:
        w_actual = None
        ctx.user_data["weight"] = ""
        result = f"ميزانيتك: *{_fmt(budget)}* جنيه\n_مش قادر أحسب دلوقتي_"

    await update.message.reply_text(result, parse_mode="Markdown")

    # بعت الصور في نطاق ±10% مع حد أدنى ±0.5g
    if w_actual and product:
        margin = max(w_actual * 0.10, 0.5)
        await send_product_photos(
            update.message, product, karar,
            max(w_actual - margin, w_min),
            min(w_actual + margin, w_max))

    await _ask_contact(update.message)
    return ST_CONTACT
# ═══════════════════════════════════════════
#  السبائك
# ═══════════════════════════════════════════
async def cb_slab(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    d = q.data

    if d == "back_cat":
        await q.message.reply_text("اختار نوع المنتج", reply_markup=kb_cat())
        return ST_CAT

    metal  = "gold" if d.startswith("gs_") else "silver"
    weight = float(d.replace("gs_", "").replace("ss_", ""))
    label  = "ذهب BTC عيار 24" if metal == "gold" else "فضة BTC عيار 999"
    ctx.user_data["slab_w"] = f"{weight:g}g"

    c = calc_slab(weight, metal)
    if c:
        msg = (
            f"*تسعير السبيكة*\n\n"
            f"سبيكة {label} - {weight:g}g\n"
            f"---\n"
            f"سعر الجرام (شراء): *{_fmt(c['gram'])}* جنيه\n"
            f"مصنعية BTC/جرام: *+{c['mak']}*\n"
            f"---\n"
            f"قيمة المعدن: *{c['base']:,.0f}* جنيه\n"
            f"اجمالي المصنعية: *{c['total_mak']:,.0f}* جنيه\n"
            f"---\n"
            f"*السعر التقريبي: {c['total']:,.0f} جنيه*\n\n"
            f"_للاسترشاد فقط - السعر الفعلي عند الشراء_"
        )
    else:
        msg = (
            f"سبيكة {label} - {weight:g}g\n\n"
            f"مش قادر احسب السعر دلوقتي\n"
            f"تواصل معنا على واتساب"
        )

    await q.message.reply_text(msg, parse_mode="Markdown")
    await _ask_contact(q.message)
    return ST_CONTACT

# ═══════════════════════════════════════════
#  التواصل وإتمام الطلب
# ═══════════════════════════════════════════
async def _ask_contact(msg_obj):
    await msg_obj.reply_text(
        "ابعت رقمك عشان نتواصل معاك",
        reply_markup=kb_contact())

async def handle_contact(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if update.message.contact:
        phone = update.message.contact.phone_number
    else:
        phone = (update.message.text or "").strip()

    ctx.user_data.update({
        "phone":    phone,
        "uid":      update.effective_user.id,
        "username": update.effective_user.username or "",
        "name":     update.effective_user.full_name or "",
        "ts":       datetime.now().strftime("%Y-%m-%d %H:%M"),
    })
    await update.message.reply_text("شكرا", reply_markup=ReplyKeyboardRemove())
    await _finalize(update.message, ctx)
    return ConversationHandler.END

async def _finalize(msg, ctx: ContextTypes.DEFAULT_TYPE):
    d   = ctx.user_data
    cat = CAT_LABELS.get(d.get("cat", ""), "")

    cm = f"*تم استلام طلبك!*\n\n{cat}\n"
    if d.get("product"): cm += f"المنتج: *{d['product']}*\n"
    if d.get("karar"):   cm += f"العيار: *{d['karar']}*\n"
    if d.get("slab_w"):  cm += f"الوزن: *{d['slab_w']}*\n"
    if d.get("budget"):  cm += f"الميزانية: *{d['budget']}*\n"
    if d.get("weight"):  cm += f"الوزن المقدر: *{d['weight']}*\n"
    cm += "\nهنكلمك في اقرب وقت"

    await msg.reply_text(
        cm, parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("واتساب",
                url=f"https://wa.me/{WHATSAPP_NUM}?text=أهلاً+طلبت+من+البوت")],
            [InlineKeyboardButton("الرئيسية", callback_data="go_home")],
        ]))

    am = (
        f"*طلب جديد!*\n"
        f"---\n"
        f"{d.get('name', '')} | @{d.get('username', '') or 'بدون'}\n"
        f"هاتف: {d.get('phone', '')}\n"
        f"---\n"
        f"*{cat}*\n"
    )
    if d.get("product"): am += f"المنتج: {d['product']}\n"
    if d.get("karar"):   am += f"العيار: {d['karar']}\n"
    if d.get("slab_w"):  am += f"وزن السبيكة: {d['slab_w']}\n"
    if d.get("budget"):  am += f"الميزانية: {d['budget']}\n"
    if d.get("weight"):  am += f"الوزن المقدر: {d['weight']}\n"
    am += f"---\n{d.get('ts', '')}"

    try:
        await ctx.bot.send_message(ADMIN_CHAT_ID, am, parse_mode="Markdown")
    except Exception as e:
        logging.error("admin msg: %s", e)

    save_order(d)

# ═══════════════════════════════════════════
#  أوامر الأدمن - الصور
# ═══════════════════════════════════════════
async def cmd_addphoto(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """
    ابعت صورة مع كابشن:
      خواتم_21_3.5g
      إنسيال_18_5g
      غوايش_21          (بدون وزن)
    """
    if update.effective_user.id != ADMIN_CHAT_ID:
        return

    if not update.message.photo:
        await update.message.reply_text(
            "ابعت صورة مع كابشن بالشكل:\n"
            "خواتم_21_3.5g\n\n"
            "الأصناف:\n" + " | ".join(JEWELRY_WEIGHTS.keys()))
        return

    caption = (update.message.caption or "").strip()
    if not caption:
        await update.message.reply_text("لازم كابشن! مثال: خواتم_21_3.5g")
        return

    parts     = caption.replace(" ", "_").split("_")
    karar     = None
    karar_idx = None
    for i, p in enumerate(parts):
        if p in ("18", "21"):
            karar     = p
            karar_idx = i
            break

    if not karar:
        await update.message.reply_text(
            "لازم تكتب العيار 18 أو 21\nمثال: خواتم_21_3.5g")
        return

    product     = "_".join(parts[:karar_idx])
    weight_part = "_".join(parts[karar_idx + 1:]) if karar_idx + 1 < len(parts) else ""
    key         = f"{product}_{karar}"

    weight = None
    if weight_part:
        try:
            weight = float(weight_part.replace("g", "").replace("G", ""))
        except Exception:
            pass

    file_id = update.message.photo[-1].file_id
    if key not in PHOTOS_DB:
        PHOTOS_DB[key] = []
    PHOTOS_DB[key].append({"file_id": file_id, "weight": weight})
    save_photos_db()

    count = len(PHOTOS_DB[key])
    w_txt = f"{weight:g}g" if weight else "بدون وزن محدد"
    await update.message.reply_text(
        f"*تم حفظ الصورة!*\n\n"
        f"المنتج: *{product}* | عيار *{karar}*\n"
        f"الوزن: *{w_txt}*\n"
        f"اجمالي صور هذا المنتج: *{count}*\n\n"
        f"مفتاح الحفظ: `{key}`",
        parse_mode="Markdown")

async def cmd_listphotos(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_CHAT_ID:
        return
    if not PHOTOS_DB:
        await update.message.reply_text("مفيش صور محفوظة")
        return
    msg   = "*الصور المحفوظة:*\n\n"
    total = 0
    for key, photos in sorted(PHOTOS_DB.items()):
        n      = len(photos)
        total += n
        with_w = sum(1 for p in photos if p.get("weight") is not None)
        msg   += f"• *{key}*: {n} صورة"
        if with_w:
            msg += f" ({with_w} بوزن)"
        msg += "\n"
    msg += f"\nالاجمالي: *{total}* صورة"
    await update.message.reply_text(msg, parse_mode="Markdown")

async def cmd_clearphotos(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_CHAT_ID:
        return
    key    = " ".join(ctx.args or []).strip()
    to_del = [k for k in PHOTOS_DB if key in k] if key else list(PHOTOS_DB.keys())
    for k in to_del:
        del PHOTOS_DB[k]
    save_photos_db()
    msg = f"تم مسح صور: {key}" if key else "تم مسح كل الصور"
    await update.message.reply_text(msg)

# ═══════════════════════════════════════════
#  أوامر الأدمن - العروض
# ═══════════════════════════════════════════
async def cmd_addoffer(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_CHAT_ID:
        return
    text = " ".join(ctx.args or [])
    if "|" not in text:
        await update.message.reply_text("الشكل: /addoffer عنوان | تفاصيل")
        return
    title, desc = text.split("|", 1)
    MANUAL_OFFERS.append({"title": title.strip(), "desc": desc.strip()})
    await update.message.reply_text(f"تمت الاضافة: {title.strip()}")

async def cmd_uploadoffer(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_CHAT_ID:
        return
    if not update.message.photo:
        await update.message.reply_text("ابعت صورة مع كابشن: /uploadoffer اسم العرض")
        return
    cap = (update.message.caption or "").replace("/uploadoffer", "").strip() or "عرض جديد"
    MANUAL_OFFERS.append({"title": cap, "file_id": update.message.photo[-1].file_id, "desc": ""})
    await update.message.reply_text(f"تم حفظ العرض: {cap}")

async def cmd_listoffers(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_CHAT_ID:
        return
    all_o = RAMADAN_OFFERS + MANUAL_OFFERS
    msg   = f"العروض ({len(all_o)}):\n\n"
    for i, o in enumerate(all_o, 1):
        icon = "صورة" if o.get("file_id") else ("رابط" if o.get("url") else "نص")
        msg += f"{i}. [{icon}] {o['title']}\n"
    await update.message.reply_text(msg)

async def cmd_clearoffers(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_CHAT_ID:
        return
    MANUAL_OFFERS.clear()
    await update.message.reply_text("تم مسح العروض المضافة (عروض رمضان لسه موجودة)")

# ═══════════════════════════════════════════
#  كلمات مفتاحية
# ═══════════════════════════════════════════
KEYWORDS = [
    (["سعر", "بكام", "كام", "ثمن"],
     "اضغط *أسعار اليوم* من المنيو"),
    (["عنوان", "فين", "مكان", "موقع"],
     f"موقعنا: {BRANCH_ADDRESS}\n{BRANCH_MAP_URL}"),
    (["واتساب", "رقم"],
     "اضغط زر *واتساب* من المنيو"),
    (["تقسيط", "قسط"],
     "التقسيط متاح - تواصل على واتساب"),
    (["ضمان", "اصالة", "أصالة"],
     "كل قطعة معاها شهادة أصالة وضمان"),
    (["سبيكة", "btc"],
     "اضغط *تسوق الآن* ثم *سبيكة ذهب BTC*"),
]

async def handle_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    text = (update.message.text or "").lower()
    for keys, reply in KEYWORDS:
        if any(k in text for k in keys):
            await update.message.reply_text(reply, parse_mode="Markdown", reply_markup=kb_main())
            return ST_MAIN
    await update.message.reply_text("اختار من المنيو", reply_markup=kb_main())
    return ST_MAIN

async def cmd_cancel(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data.clear()
    await update.message.reply_text("تم الالغاء - /start للبداية",
                                    reply_markup=ReplyKeyboardRemove())
    return ConversationHandler.END

# ═══════════════════════════════════════════
#  تشغيل
# ═══════════════════════════════════════════
def main():
    logging.basicConfig(
        format="%(asctime)s %(levelname)s %(message)s",
        level=logging.INFO)

    load_photos_db()

    app = Application.builder().token(BOT_TOKEN).build()

    conv = ConversationHandler(
        entry_points=[
            CommandHandler("start", cmd_start),
            CommandHandler("menu",  cmd_menu),
        ],
        states={
            ST_MAIN: [
                CallbackQueryHandler(cb_main, pattern="^(mn_|go_home)"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text),
            ],
            ST_CAT: [
                CallbackQueryHandler(cb_cat, pattern="^(cat_|go_home)"),
            ],
            ST_KARAR: [
                CallbackQueryHandler(cb_karar, pattern="^(kr_|back_cat)"),
            ],
            ST_PROD: [
                CallbackQueryHandler(cb_product, pattern="^(pr_|back_karar)"),
            ],
            ST_BUDGET: [
                CallbackQueryHandler(handle_budget, pattern="^(back_prod|go_home)$"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, handle_budget),
            ],
            ST_SLAB: [
                CallbackQueryHandler(cb_slab, pattern="^(gs_|ss_|back_cat)"),
            ],
            ST_CONTACT: [
                MessageHandler(
                    filters.CONTACT | (filters.TEXT & ~filters.COMMAND),
                    handle_contact),
            ],
        },
        fallbacks=[CommandHandler("cancel", cmd_cancel)],
        allow_reentry=True,
        per_message=False,
    )

    app.add_handler(conv)

    # أوامر الأدمن
    app.add_handler(CommandHandler("addphoto",    cmd_addphoto))
    app.add_handler(CommandHandler("listphotos",  cmd_listphotos))
    app.add_handler(CommandHandler("clearphotos", cmd_clearphotos))
    app.add_handler(CommandHandler("addoffer",    cmd_addoffer))
    app.add_handler(CommandHandler("listoffers",  cmd_listoffers))
    app.add_handler(CommandHandler("clearoffers", cmd_clearoffers))
    app.add_handler(CommandHandler("uploadoffer", cmd_uploadoffer))

    # أي صورة من الأدمن = إضافة صورة منتج
    app.add_handler(MessageHandler(
        filters.PHOTO & filters.User(ADMIN_CHAT_ID),
        cmd_addphoto))

    print("البوت شغال - شركة اولاد صبري للذهب والفضة")
    app.run_polling()


if __name__ == "__main__":
    main()
