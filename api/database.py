import os
import sqlite3
import json
from datetime import datetime
from typing import List, Dict, Any, Optional

DB_FILE = os.environ.get("DB_FILE", "bot.db")

# If running on Vercel serverless where root is read-only, fallback to /tmp
if os.environ.get("VERCEL"):
    DB_FILE = "/tmp/bot.db"

# Pre-configured 8 connected Facebook Pages (Permanent Never-Expiring Tokens)
DEFAULT_PAGES = [
    {
        "page_id": "2159494444293875",
        "page_name": "Huree Kino www.huree.site",
        "access_token": "EAAQEwsLb8KUBTCCB15ZAHqfzHwUx470QUTZCgMloTVrKGuQQNPZBjuYwdw39VRiW0a912HSF2oXJ6TyewJ7Y2dVvIt4BwePRaE2aqCJuZA4kiWVbp7HV2ApxveB5nLZAvGMFqu5Irfc71kiSw9lCzcicx0EKZA5MLyigXhYZCrmSwZAHZATaIVbCAaaZBqvtMfglwW8Ww1RVZBBitNmoaGIh4KmX0uM"
    },
    {
        "page_id": "1495236273664035",
        "page_name": "Nice Drama Ai",
        "access_token": "EAAQEwsLb8KUBTPyr1nPxjzDNslpUhowLDvy2Xiz1APwSE4bs0YHhSRSZAfKlPDZCMzZBPZCxsSVyzmHoQkreprTPtzkBeHdCILc7yWfpvmIsJZBzJEsnuwa3m6xMC8I4lLkPKBXXWCfgQCUgRSm58PokhH6LBPxyHipbBmWOZB4eXlZCv4CIKGReM7sxZBslw3tqKtKttsK6ZAVHRNqAu76oQ"
    },
    {
        "page_id": "1352524827955013",
        "page_name": "WOW Mini Drama",
        "access_token": "EAAQEwsLb8KUBTALINux8qkkaIYl5ko8fxIOSTjbvg70jiDP3cQPlznB87jtd5G3n2RsiZBgXgMRanZChVfEhPRiSEJEGWX3CHplYyLF5Gf2wrDjqY7OPEkDFXZALWJuZBEvcgCBUUgSqEEpNNZAUHC3H45dR9wMPAqkAG2iao3ZBAlzxG3EJ7ZBRpidcTzprzTqZBUvgiCOM7ZBfFW2HNiRZBK"
    },
    {
        "page_id": "1508100029049981",
        "page_name": "Tenger Drama mongolia",
        "access_token": "EAAQEwsLb8KUBTKbMXmXmzyAwfXLyg31iYLjMihxIa3XZBLnsP1SivBmG4ZBGJnqErni0NOMyE8b7uNYx4bGmydJB8km4dEShqoU9HGHV8HVbKy6DNCnZA4skMZB9KSZAwXFKY0T4ma1EkCw76JknCciqInFGdb4nxMZCSM90n4IM18Rn0tzAexllO2ZAVZAXkaIH1PU4IZCYHG3MpWtwmMV9w"
    },
    {
        "page_id": "1391701170699267",
        "page_name": "Lolo Drama",
        "access_token": "EAAQEwsLb8KUBTNUJkALe58DSyKd7IvT41q8pUZB4pssAd7CSqdXDe9ZAKK7OeSfyQ9HjBI4ZAR8RfcCBtk0qWVJZAiDPHZAluBiktTRsoVJwxkKfDiIxvdB237BmyFhsr5g1tv3ZChCZAxKpW7F4FSxZBWAJHhHy4ZAtsSp4GSvtpl7MpFncFt461DEgqP1nIlP72PWLulSux5hlWHQidz0gJ"
    },
    {
        "page_id": "121180834405750",
        "page_name": "Dornod Ai",
        "access_token": "EAAQEwsLb8KUBTONNvyW0TDyqyUbXTPk2VWi0DAgKVF6T1JVcZCG8nPASOOJEVo9cxUrRMG04KPpQcLfvFWoxnZCILJitRjNy3FfzJ40K1zzFZBfRt6ZBOqsw9xesOzjoyV2hv7oSp9l9ojXgxJr6XCuC6EGzX3563oaE6F4BTxftQUruEsKkZCnAzZCRu5aLqs7YAl3AHZCdjZC8k6pFM3MQZCp4ZD"
    },
    {
        "page_id": "1473898399148965",
        "page_name": "Huree Kino App II",
        "access_token": "EAAP6TlFxJioBTdOd02vCPqMsGaUztjviIhnMGwdhTGIzBcP0y1TEfxI7bwsfTCJBe88DYBGpsSpd4cfK1SNuXyUBZAxhLztUcuCHPUIGMHQFnpnyTXPEilIGTLZCDDJJbglk19GfqgRqP2KxMZBCc382TZBnMozFStd3JjZAbS0ZA22LMBZCp8fJDbVS41b1gKJB1wgZBbgJjNOZCyMB3yOF1oAZDZD"
    },
    {
        "page_id": "1474574369081553",
        "page_name": "Хүрээ Кино Апп",
        "access_token": "EAAP6TlFxJioBTftrpO4ksNFoNQvuIywAQebt2NIQPr5ZCPIzZAB4GZCm8EZBJZBkAMhnOj9WmUVVKX2T8pXBgvB9LvatfjbyFiUHClvZClCte8KWyRxqBmHYzmwPEGkmcRSLliZComYgZB0vZAWtGMwpirusyUZBZBfenRrd67yxPr4WQk0XXg8ZBQ6FJThRUieyIlib2jjTzYhUAxevKVqRzrVbSQZDZD"
    }
]

WEB_SHORT_URL = "https://huree.site"
ANDROID_APP_FULL_URL = "https://play.google.com/store/apps/details?id=mn.khuree.mobile&hl=en"
IOS_APP_FULL_URL = "https://apps.apple.com/us/app/%D1%85%D2%AF%D1%80%D1%8D%D1%8D/id6832608366"
ANDROID_SHORT_URL = "https://play.google.com/store/apps/details?id=mn.khuree.mobile"
IOS_SHORT_URL = "https://apps.apple.com/app/id6832608366"
APP_GUIDE_VIDEO_SHARE_URL = "https://www.facebook.com/share/r/1A2Mxdbup7/"
APP_GUIDE_VIDEO_CANONICAL_URL = "https://www.facebook.com/reel/1801136704326969/"

HUREE_PROMO_TEXT = (
    "Сайн байна уу! 🎬🍿 Киногоо шууд үзэхэд ердөө 3 алхам:\n\n"
    "1️⃣ Доорх холбоосоор орох (Вэб эсвэл Апп):\n"
    f"🌐 Вэб: {WEB_SHORT_URL}\n"
    f"🤖 Android: {ANDROID_SHORT_URL}\n"
    f"🍎 iPhone: {IOS_SHORT_URL}\n\n"
    "2️⃣ Бүртгүүлээд үзэх киногоо сонгоно (1000+ Монгол хэлтэй кино)\n"
    "3️⃣ QPay-ээр төлөөд 1 секундэд шууд үзнэ:\n"
    "🔹 1 кино — 3,900₮ | 🔹 Бүх кино (VIP) — 15,900₮\n\n"
    "Орох эсвэл төлөх дээр гацвал энд шууд бичээрэй, тусалъя! ✨"
)

HUREE_COMMENT_REPLY = "Сайн байна уу! Бүтэн үзэх линк болон апп татах холбоосыг чатаар тань шууд илгээлээ. Чатаа шалгаарай 🍿✨"

def get_connection():
    conn = sqlite3.connect(DB_FILE, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_connection()
    cursor = conn.cursor()

    # 1. Connected Facebook Pages Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS connected_pages (
        page_id TEXT PRIMARY KEY,
        page_name TEXT NOT NULL,
        access_token TEXT NOT NULL,
        is_active INTEGER DEFAULT 1,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """)

    # Populate default pages
    for p in DEFAULT_PAGES:
        cursor.execute("""
        INSERT OR REPLACE INTO connected_pages (page_id, page_name, access_token, is_active)
        VALUES (?, ?, ?, 1)
        """, (p["page_id"], p["page_name"], p["access_token"]))
    # Ensure old obsolete page IDs are pruned
    cursor.execute("DELETE FROM connected_pages WHERE page_id = '849736974891001'")

    # 2. Post Configurations
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS post_rules (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        post_id TEXT UNIQUE,
        post_name TEXT NOT NULL,
        keywords TEXT DEFAULT '',
        public_reply_template TEXT DEFAULT '',
        private_reply_template TEXT DEFAULT '',
        use_ai INTEGER DEFAULT 1,
        is_active INTEGER DEFAULT 1,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """)

    # 3. Comments Log & Analysis
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS comments_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        comment_id TEXT UNIQUE,
        post_id TEXT,
        sender_id TEXT,
        sender_name TEXT,
        comment_text TEXT,
        sentiment TEXT,
        intent TEXT,
        public_reply TEXT,
        private_reply TEXT,
        phone_extracted TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """)

    # 4. Captured Leads & Phone Numbers
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS leads (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sender_id TEXT,
        sender_name TEXT,
        phone_number TEXT,
        comment_text TEXT,
        status TEXT DEFAULT 'new',
        notes TEXT DEFAULT '',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """)

    # 5. Bot & AI Settings
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS system_settings (
        key TEXT PRIMARY KEY,
        value TEXT
    );
    """)

    # Default settings with Huree.site details
    default_settings = {
        "ai_provider": "gemini",
        "gemini_api_key": os.environ.get("GEMINI_API_KEY", "AQ.Ab8RN6LVjzYr-3IkmpO_LYDjaLtvk5DW6Aisl5yzFLdORjWqMw"),
        "gemini_model": "gemini-3.8-flash",
        "system_prompt": (
            "Та 'Хүрээ Кино' (https://huree.site), 'Nice Drama Ai', 'WOW Mini Drama' хуудсуудын найрсаг онлайн туслах юм.\n"
            "Үндсэн мэдээлэл (Бүх линк богино хэлбэрээр):\n"
            f"- Вэбсайт: {WEB_SHORT_URL}\n"
            f"- Android апп: {ANDROID_SHORT_URL}\n"
            f"- iPhone (iOS) апп: {IOS_SHORT_URL}\n"
            "- Нийт кино: 1,000+ Монгол хэлтэй шилдэг кино, mini drama (өдөр бүр шинэ кино нэмэгдэнэ).\n"
            "- Үнэ: 1 кино — 3,900₮ | Бүх 1000+ кино (VIP) — 15,900₮.\n"
            "- Төлбөр: Бүх банкны QPay-ээр төлөөд 1 секундэд шууд нээгдэнэ.\n"
            "Дүрэм:\n"
            "1. Богино, ойлгомжтой, шат дараалсан хариу бичиж, хэрэглэгчийг апп эсвэл сайтад ороод киногоо үзэх хүртэл нь найрсаг чиглүүлнэ.\n"
            "2. Хэрэв хэрэглэгч 2 оронтой тоо (ж: 22, 45) эсвэл 'үзэх', 'линк' гэж бичвэл шууд вэб + Android + iPhone богино линк, 3 алхамт заавар, үнийг явуулна.\n"
            "3. Коммент доор (public_reply): 1 богино өгүүлбэрээр эелдэг хариулаад, линк болон аппыг чатаар илгээсэн тухай бичнэ.\n"
            "4. Хувийн чатаар (private_reply): Нуршихгүй, цэгцтэй, ойлгомжтойгоор Вэб/Android/iPhone богино линкүүд, үнэ, QPay зааврыг өгөөд 'Орох эсвэл төлөх дээр гацвал бичээрэй!' гэж чиглүүлнэ."
        ),
        "web_short_url": WEB_SHORT_URL,
        "android_app_full_url": ANDROID_APP_FULL_URL,
        "ios_app_full_url": IOS_APP_FULL_URL,
        "android_short_url": ANDROID_SHORT_URL,
        "ios_short_url": IOS_SHORT_URL,
        "app_guide_video_url": APP_GUIDE_VIDEO_SHARE_URL,
        "app_guide_video_canonical_url": APP_GUIDE_VIDEO_CANONICAL_URL,
        "fb_page_access_token": DEFAULT_PAGES[0]["access_token"],
        "fb_verify_token": os.environ.get("VERIFY_TOKEN", "fb_chatbot_secret_verify_token"),
        "fb_app_secret": os.environ.get("APP_SECRET", "1125905093581533"),
        "default_public_reply": HUREE_COMMENT_REPLY,
        "default_private_reply": HUREE_PROMO_TEXT
    }

    for k, v in default_settings.items():
        cursor.execute("INSERT OR REPLACE INTO system_settings (key, value) VALUES (?, ?)", (k, v))

    # Add default post rule
    cursor.execute("""
    INSERT OR REPLACE INTO post_rules (id, post_id, post_name, keywords, public_reply_template, private_reply_template, use_ai, is_active)
    VALUES (1, 'default_all', 'Хүрээ Кино (www.huree.site) Автомат хариу', 'үргэлжлэл,хэд,үнэ,үзэх,линк,хаана,кино,үнэтэй,сонирхож,байна', ?, ?, 1, 1)
    """, (HUREE_COMMENT_REPLY, HUREE_PROMO_TEXT))

    # 6. Published Posts History
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS published_posts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        page_id TEXT NOT NULL,
        page_name TEXT NOT NULL,
        post_id TEXT NOT NULL,
        post_url TEXT NOT NULL,
        message TEXT,
        media_type TEXT DEFAULT 'text',
        media_url TEXT,
        boost_command TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """)

    # 7. Facebook Target Groups for Auto/Smart Sharing
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS facebook_groups (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        group_name TEXT NOT NULL,
        group_url TEXT NOT NULL,
        category TEXT DEFAULT 'Кино & Сонирхогчид',
        is_active INTEGER DEFAULT 1,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """)

    # 8. Atomic Processed IDs Table (prevents webhook race conditions and duplicate replies)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS processed_comment_ids (
        comment_id TEXT PRIMARY KEY,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """)

    # 9. Messenger Subscribers (Users who messaged the Page)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS messenger_subscribers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        page_id TEXT NOT NULL,
        psid TEXT NOT NULL,
        sender_name TEXT DEFAULT 'Хэрэглэгч',
        last_message TEXT DEFAULT '',
        last_interaction_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(page_id, psid)
    );
    """)

    # 10. Messenger Broadcast History
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS broadcast_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        page_id TEXT NOT NULL,
        page_name TEXT DEFAULT '',
        post_id TEXT DEFAULT '',
        post_url TEXT DEFAULT '',
        total_targets INTEGER DEFAULT 0,
        sent_count INTEGER DEFAULT 0,
        failed_count INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """)

    # Populate popular default movie groups if empty
    cursor.execute("SELECT COUNT(*) FROM facebook_groups")
    if cursor.fetchone()[0] == 0:
        default_groups = [
            ("Монгол Кино Сонирхогчдын Бүлгэм", "https://www.facebook.com/groups/mongolkinogroup", "Монгол кино"),
            ("Drama Lovers Mongolia (Солонгос, Хятад Драма)", "https://www.facebook.com/groups/dramaloversmn", "Драма сонирхогчид"),
            ("Mini Drama & Short Series Mongolia", "https://www.facebook.com/groups/minidramamn", "Богино драма"),
            ("Шинэ Кино Үзвэр & Кино Шүүмж", "https://www.facebook.com/groups/shinekinomn", "Кино үзвэр"),
            ("Кино Хорхойтнууд (Movie Buffs)", "https://www.facebook.com/groups/kinohorhoitnuud", "Ерөнхий кино")
        ]
        for gname, gurl, gcat in default_groups:
            cursor.execute("INSERT INTO facebook_groups (group_name, group_url, category) VALUES (?, ?, ?)", (gname, gurl, gcat))

    conn.commit()
    conn.close()

# Page token lookup
def get_page_token(page_id: str) -> Optional[str]:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT access_token FROM connected_pages WHERE page_id = ? AND is_active = 1", (page_id,))
    row = cursor.fetchone()
    conn.close()
    if row:
        return row["access_token"]
    for p in DEFAULT_PAGES:
        if p["page_id"] == page_id:
            return p["access_token"]
    return get_settings().get("fb_page_access_token", "")

def get_connected_pages() -> List[Dict[str, Any]]:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM connected_pages ORDER BY created_at ASC")
    rows = cursor.fetchall()
    conn.close()
    if not rows:
        return DEFAULT_PAGES
    return [dict(row) for row in rows]

# Helper queries
def get_settings() -> Dict[str, str]:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT key, value FROM system_settings")
    rows = cursor.fetchall()
    conn.close()
    return {row["key"]: row["value"] for row in rows}

def update_settings(settings: Dict[str, str]):
    conn = get_connection()
    cursor = conn.cursor()
    for k, v in settings.items():
        cursor.execute("INSERT OR REPLACE INTO system_settings (key, value) VALUES (?, ?)", (k, str(v)))
    conn.commit()
    conn.close()

def get_post_rules() -> List[Dict[str, Any]]:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM post_rules ORDER BY id DESC")
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

def save_post_rule(rule: Dict[str, Any]) -> int:
    conn = get_connection()
    cursor = conn.cursor()
    if rule.get("id"):
        cursor.execute("""
        UPDATE post_rules
        SET post_id = ?, post_name = ?, keywords = ?, public_reply_template = ?,
            private_reply_template = ?, use_ai = ?, is_active = ?
        WHERE id = ?
        """, (
            rule.get("post_id"), rule.get("post_name"), rule.get("keywords", ""),
            rule.get("public_reply_template", ""), rule.get("private_reply_template", ""),
            1 if rule.get("use_ai") else 0, 1 if rule.get("is_active") else 0, rule["id"]
        ))
        rule_id = rule["id"]
    else:
        cursor.execute("""
        INSERT INTO post_rules (post_id, post_name, keywords, public_reply_template, private_reply_template, use_ai, is_active)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            rule.get("post_id"), rule.get("post_name"), rule.get("keywords", ""),
            rule.get("public_reply_template", ""), rule.get("private_reply_template", ""),
            1 if rule.get("use_ai") else 0, 1 if rule.get("is_active") else 0
        ))
        rule_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return rule_id

def delete_post_rule(rule_id: int):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM post_rules WHERE id = ?", (rule_id,))
    conn.commit()
    conn.close()

def log_comment(comment_id: str, post_id: str, sender_id: str, sender_name: str,
                comment_text: str, sentiment: str, intent: str,
                public_reply: str, private_reply: str, phone: Optional[str] = None):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
    INSERT OR REPLACE INTO comments_log
    (comment_id, post_id, sender_id, sender_name, comment_text, sentiment, intent, public_reply, private_reply, phone_extracted)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (comment_id, post_id, sender_id, sender_name, comment_text, sentiment, intent, public_reply, private_reply, phone))

    if phone:
        cursor.execute("""
        INSERT INTO leads (sender_id, sender_name, phone_number, comment_text, status)
        VALUES (?, ?, ?, ?, 'new')
        """, (sender_id, sender_name, phone, comment_text))

    conn.commit()
    conn.close()

def reserve_comment_id(comment_id: str) -> bool:
    """
    Atomically records comment_id or message_id in processed_comment_ids.
    Returns True if successfully recorded (first time).
    Returns False if already exists (duplicate webhook or retry).
    """
    if not comment_id:
        return False
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "INSERT INTO processed_comment_ids (comment_id, created_at) VALUES (?, CURRENT_TIMESTAMP)",
            (str(comment_id),)
        )
        conn.commit()
        return True
    except sqlite3.IntegrityError:
        return False
    except Exception as e:
        print(f"[reserve_comment_id exception]: {e}")
        return True
    finally:
        conn.close()

def is_comment_processed(comment_id: str) -> bool:
    if not comment_id:
        return False
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM comments_log WHERE comment_id = ?", (str(comment_id),))
    res = cursor.fetchone()
    if res is not None:
        conn.close()
        return True
    cursor.execute("SELECT comment_id FROM processed_comment_ids WHERE comment_id = ?", (str(comment_id),))
    res2 = cursor.fetchone()
    conn.close()
    return res2 is not None

def get_recent_comments(limit: int = 50) -> List[Dict[str, Any]]:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM comments_log ORDER BY id DESC LIMIT ?", (limit,))
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

def get_leads(limit: int = 50) -> List[Dict[str, Any]]:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM leads ORDER BY id DESC LIMIT ?", (limit,))
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

def update_lead_status(lead_id: int, status: str, notes: str = ""):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE leads SET status = ?, notes = ? WHERE id = ?", (status, notes, lead_id))
    conn.commit()
    conn.close()

def get_dashboard_stats() -> Dict[str, Any]:
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT COUNT(*) FROM comments_log")
    total_comments = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM leads")
    total_leads = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM comments_log WHERE private_reply IS NOT NULL AND private_reply != ''")
    replies_sent = cursor.fetchone()[0]

    cursor.execute("SELECT sentiment, COUNT(*) as cnt FROM comments_log GROUP BY sentiment")
    sentiment_rows = cursor.fetchall()
    sentiments = {row["sentiment"] or "unknown": row["cnt"] for row in sentiment_rows}

    cursor.execute("SELECT COUNT(*) FROM published_posts")
    published_count = cursor.fetchone()[0]

    conn.close()
    return {
        "total_comments": total_comments,
        "total_leads": total_leads,
        "replies_sent": replies_sent,
        "sentiments": sentiments,
        "connected_pages_count": len(DEFAULT_PAGES),
        "published_posts_count": published_count
    }

# --- Published Posts Queries ---
def save_published_post(page_id: str, page_name: str, post_id: str, post_url: str,
                        message: str, media_type: str = "text", media_url: Optional[str] = None,
                        boost_command: Optional[str] = None) -> int:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
    INSERT INTO published_posts (page_id, page_name, post_id, post_url, message, media_type, media_url, boost_command)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (page_id, page_name, post_id, post_url, message, media_type, media_url, boost_command))
    post_row_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return post_row_id

def get_published_posts(limit: int = 30) -> List[Dict[str, Any]]:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM published_posts ORDER BY id DESC LIMIT ?", (limit,))
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

def delete_published_post(id: int):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM published_posts WHERE id = ?", (id,))
    conn.commit()
    conn.close()

# --- Facebook Groups Queries ---
def get_facebook_groups() -> List[Dict[str, Any]]:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM facebook_groups ORDER BY id ASC")
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

def save_facebook_group(name: str, url: str, category: str = "Кино") -> int:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("INSERT INTO facebook_groups (group_name, group_url, category) VALUES (?, ?, ?)", (name, url, category))
    gid = cursor.lastrowid
    conn.commit()
    conn.close()
    return gid

def delete_facebook_group(group_id: int):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM facebook_groups WHERE id = ?", (group_id,))
    conn.commit()
    conn.close()

# --- Messenger Subscribers & Auto-Broadcast Queries ---
def upsert_messenger_subscriber(page_id: str, psid: str, sender_name: str = "Хэрэглэгч", last_message: str = ""):
    if not page_id or not psid:
        return
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
    INSERT INTO messenger_subscribers (page_id, psid, sender_name, last_message, last_interaction_at)
    VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
    ON CONFLICT(page_id, psid) DO UPDATE SET
        sender_name = CASE WHEN excluded.sender_name != '' AND excluded.sender_name != 'Чат хэрэглэгч' THEN excluded.sender_name ELSE messenger_subscribers.sender_name END,
        last_message = excluded.last_message,
        last_interaction_at = CURRENT_TIMESTAMP
    """, (str(page_id), str(psid), sender_name or "Хэрэглэгч", (last_message or "")[:200]))
    conn.commit()
    conn.close()

def get_messenger_subscribers(page_id: Optional[str] = None, limit: int = 100) -> List[Dict[str, Any]]:
    conn = get_connection()
    cursor = conn.cursor()
    if page_id:
        cursor.execute(
            "SELECT * FROM messenger_subscribers WHERE page_id = ? ORDER BY last_interaction_at DESC LIMIT ?",
            (str(page_id), limit)
        )
    else:
        cursor.execute(
            "SELECT * FROM messenger_subscribers ORDER BY last_interaction_at DESC LIMIT ?",
            (limit,)
        )
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

def log_broadcast(page_id: str, page_name: str, post_id: str, post_url: str, total_targets: int, sent_count: int, failed_count: int):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
    INSERT INTO broadcast_logs (page_id, page_name, post_id, post_url, total_targets, sent_count, failed_count)
    VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (str(page_id), page_name, str(post_id), post_url, total_targets, sent_count, failed_count))
    conn.commit()
    conn.close()

def get_broadcast_logs(limit: int = 30) -> List[Dict[str, Any]]:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM broadcast_logs ORDER BY id DESC LIMIT ?", (limit,))
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

