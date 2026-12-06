import os
import sqlite3
import json
import time
import urllib.request
import urllib.error
from datetime import datetime
from typing import List, Dict, Any, Optional

DB_FILE = os.environ.get("DB_FILE", "bot.db")

# If running on Vercel serverless where root is read-only, fallback to /tmp
if os.environ.get("VERCEL"):
    DB_FILE = "/tmp/bot.db"

DEFAULT_FB_APP_ID = os.environ.get("FB_APP_ID", "1131134446203045")
KV_REST_URL = (os.environ.get("KV_REST_API_URL") or os.environ.get("UPSTASH_REDIS_REST_URL") or "").rstrip("/")
KV_REST_TOKEN = os.environ.get("KV_REST_API_TOKEN") or os.environ.get("UPSTASH_REDIS_REST_TOKEN") or ""
KV_PAGES_KEY = "fb_chatbot:connected_pages_v1"
KV_REMOVED_KEY = "fb_chatbot:removed_pages_v1"
_LAST_KV_SYNC_TS = 0.0
_KV_SYNC_TTL = 15.0

# Pre-configured 6 connected Facebook Pages (Permanent Never-Expiring Tokens)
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
    }
]

WEB_SHORT_URL = "https://huree.site"
ANDROID_APP_FULL_URL = "https://drive.google.com/file/d/1Ydl42GjFsFFkxscaMLhdddFfrD7QqC2M/view"
IOS_APP_FULL_URL = "https://apps.apple.com/us/app/%D1%85%D2%AF%D1%80%D1%8D%D1%8D/id6832608366"
ANDROID_SHORT_URL = "https://fb-comment-chatbot.vercel.app/a"
IOS_SHORT_URL = "https://apps.apple.com/app/id6832608366"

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

def _kv_enabled() -> bool:
    return bool(KV_REST_URL and KV_REST_TOKEN)


def _kv_request(command_args: List[str]) -> Optional[Any]:
    """Minimal Upstash / Vercel KV REST client using stdlib urllib (zero extra dependencies)."""
    if not _kv_enabled():
        return None
    try:
        req = urllib.request.Request(
            KV_REST_URL,
            data=json.dumps(command_args).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {KV_REST_TOKEN}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=4.0) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            return payload.get("result")
    except Exception as e:
        print(f"[KV Sync Warning]: {e}")
        return None


def _kv_load_json(key: str, default: Any) -> Any:
    raw = _kv_request(["GET", key])
    if not raw:
        return default
    try:
        return json.loads(raw) if isinstance(raw, str) else raw
    except Exception:
        return default


def _kv_save_json(key: str, value: Any) -> bool:
    res = _kv_request(["SET", key, json.dumps(value, ensure_ascii=False)])
    return res is not None


def _load_extra_pages_from_env() -> List[Dict[str, Any]]:
    raw = os.environ.get("EXTRA_PAGES_JSON", "").strip()
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            parsed = [parsed]
        if isinstance(parsed, list):
            valid = []
            for item in parsed:
                if isinstance(item, dict) and item.get("page_id") and item.get("access_token"):
                    valid.append({
                        "page_id": str(item["page_id"]).strip(),
                        "page_name": str(item.get("page_name") or f"Page {item['page_id']}").strip(),
                        "access_token": str(item["access_token"]).strip(),
                        "source": str(item.get("source") or "env"),
                    })
            return valid
    except Exception as e:
        print(f"[EXTRA_PAGES_JSON Parse Warning]: {e}")
    return []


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
        source TEXT DEFAULT 'default',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """)

    # Migrate existing table if 'source' column does not exist yet
    cursor.execute("PRAGMA table_info(connected_pages)")
    cols = {row[1] for row in cursor.fetchall()}
    if "source" not in cols:
        cursor.execute("ALTER TABLE connected_pages ADD COLUMN source TEXT DEFAULT 'default'")

    # Populate default pages (preserve dynamically refreshed tokens if already updated)
    for p in DEFAULT_PAGES:
        cursor.execute("""
        INSERT OR IGNORE INTO connected_pages (page_id, page_name, access_token, is_active, source)
        VALUES (?, ?, ?, 1, 'default')
        """, (p["page_id"], p["page_name"], p["access_token"]))

    # Load any extra pages provided via EXTRA_PAGES_JSON env var
    for ep in _load_extra_pages_from_env():
        cursor.execute("""
        INSERT OR REPLACE INTO connected_pages (page_id, page_name, access_token, is_active, source)
        VALUES (?, ?, ?, 1, ?)
        """, (ep["page_id"], ep["page_name"], ep["access_token"], ep.get("source", "env")))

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
        "fb_app_id": DEFAULT_FB_APP_ID,
        "fb_page_access_token": DEFAULT_PAGES[0]["access_token"],
        "fb_verify_token": os.environ.get("VERIFY_TOKEN", "fb_chatbot_secret_verify_token"),
        "fb_app_secret": os.environ.get("FB_APP_SECRET") or os.environ.get("APP_SECRET", ""),
        "default_public_reply": HUREE_COMMENT_REPLY,
        "default_private_reply": HUREE_PROMO_TEXT
    }

    for k, v in default_settings.items():
        if k in ("fb_app_id", "fb_app_secret", "gemini_api_key") and not os.environ.get(
            {"fb_app_id": "FB_APP_ID", "fb_app_secret": "FB_APP_SECRET", "gemini_api_key": "GEMINI_API_KEY"}[k]
        ):
            cursor.execute("INSERT OR IGNORE INTO system_settings (key, value) VALUES (?, ?)", (k, v))
        else:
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
    sync_pages_from_remote(force=True)


def sync_pages_from_remote(force: bool = False):
    """Sync dynamically connected/removed pages from Vercel KV / Upstash Redis if configured."""
    global _LAST_KV_SYNC_TS
    if not _kv_enabled():
        return
    now = time.time()
    if not force and (now - _LAST_KV_SYNC_TS) < _KV_SYNC_TTL:
        return
    _LAST_KV_SYNC_TS = now

    remote_pages = _kv_load_json(KV_PAGES_KEY, {})
    removed_ids = set(_kv_load_json(KV_REMOVED_KEY, []))

    conn = get_connection()
    cursor = conn.cursor()
    if isinstance(remote_pages, dict):
        for pid, pdata in remote_pages.items():
            if not isinstance(pdata, dict) or not pdata.get("access_token"):
                continue
            cursor.execute("""
            INSERT OR REPLACE INTO connected_pages (page_id, page_name, access_token, is_active, source)
            VALUES (?, ?, ?, 1, ?)
            """, (
                str(pdata.get("page_id") or pid),
                str(pdata.get("page_name") or f"Page {pid}"),
                str(pdata["access_token"]),
                str(pdata.get("source") or "oauth"),
            ))
    for rid in removed_ids:
        cursor.execute("DELETE FROM connected_pages WHERE page_id = ?", (str(rid),))
    conn.commit()
    conn.close()


def add_or_update_page(page_id: str, page_name: str, access_token: str, source: str = "manual") -> Dict[str, Any]:
    """Connect or update a Facebook Page from ANY account (local SQLite + optional Vercel KV/Redis)."""
    clean_pid = str(page_id).strip()
    clean_name = str(page_name or f"Page {clean_pid}").strip()
    clean_token = str(access_token).strip()
    clean_source = str(source or "manual").strip()

    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
    INSERT OR REPLACE INTO connected_pages (page_id, page_name, access_token, is_active, source)
    VALUES (?, ?, ?, 1, ?)
    """, (clean_pid, clean_name, clean_token, clean_source))
    conn.commit()
    conn.close()

    persisted_remote = False
    if _kv_enabled():
        remote_pages = _kv_load_json(KV_PAGES_KEY, {})
        if not isinstance(remote_pages, dict):
            remote_pages = {}
        remote_pages[clean_pid] = {
            "page_id": clean_pid,
            "page_name": clean_name,
            "access_token": clean_token,
            "source": clean_source,
            "updated_at": datetime.utcnow().isoformat() + "Z",
        }
        persisted_remote = _kv_save_json(KV_PAGES_KEY, remote_pages)

        removed_ids = _kv_load_json(KV_REMOVED_KEY, [])
        if isinstance(removed_ids, list) and clean_pid in removed_ids:
            removed_ids = [x for x in removed_ids if str(x) != clean_pid]
            _kv_save_json(KV_REMOVED_KEY, removed_ids)

    return {
        "page_id": clean_pid,
        "page_name": clean_name,
        "source": clean_source,
        "persisted_remote": persisted_remote,
    }


def remove_connected_page(page_id: str) -> Dict[str, Any]:
    """Disconnect/remove a Facebook Page."""
    clean_pid = str(page_id).strip()
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM connected_pages WHERE page_id = ?", (clean_pid,))
    deleted = cursor.rowcount > 0
    conn.commit()
    conn.close()

    persisted_remote = False
    if _kv_enabled():
        remote_pages = _kv_load_json(KV_PAGES_KEY, {})
        if isinstance(remote_pages, dict) and clean_pid in remote_pages:
            remote_pages.pop(clean_pid, None)
            _kv_save_json(KV_PAGES_KEY, remote_pages)
        removed_ids = _kv_load_json(KV_REMOVED_KEY, [])
        if not isinstance(removed_ids, list):
            removed_ids = []
        if clean_pid not in removed_ids:
            removed_ids.append(clean_pid)
        persisted_remote = _kv_save_json(KV_REMOVED_KEY, removed_ids)

    return {"deleted": deleted, "page_id": clean_pid, "persisted_remote": persisted_remote}


def get_persistence_status() -> Dict[str, Any]:
    is_vercel = bool(os.environ.get("VERCEL"))
    kv_active = _kv_enabled()
    has_extra_env = bool(os.environ.get("EXTRA_PAGES_JSON", "").strip())
    if kv_active:
        mode = "kv_redis"
        permanent = True
        note = "Upstash Redis / Vercel KV холбогдсон — шинэ хуудас бүрмөсөн хадгалагдана."
    elif not is_vercel:
        mode = "local_sqlite"
        permanent = True
        note = "Local SQLite дээр бүрмөсөн хадгалагдана."
    else:
        mode = "vercel_tmp"
        permanent = False
        note = "Vercel /tmp дээр түр хадгалагдана. Бүрмөсөн хадгалахын тулд Vercel дээр Upstash Redis (KV) холбох эсвэл EXTRA_PAGES_JSON env нэмнэ үү."
    return {
        "mode": mode,
        "permanent": permanent,
        "is_vercel": is_vercel,
        "kv_configured": kv_active,
        "has_extra_pages_env": has_extra_env,
        "note": note,
    }


def export_extra_pages_json() -> str:
    default_ids = {str(p["page_id"]) for p in DEFAULT_PAGES}
    extras = [
        {
            "page_id": str(p["page_id"]),
            "page_name": p["page_name"],
            "access_token": p["access_token"],
            "source": p.get("source", "manual"),
        }
        for p in get_connected_pages()
        if str(p["page_id"]) not in default_ids
    ]
    return json.dumps(extras, ensure_ascii=False)


# Page token lookup
def get_page_token(page_id: str) -> Optional[str]:
    sync_pages_from_remote()
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT access_token FROM connected_pages WHERE page_id = ? AND is_active = 1", (str(page_id),))
    row = cursor.fetchone()
    conn.close()
    if row:
        return row["access_token"]
    for p in DEFAULT_PAGES:
        if p["page_id"] == str(page_id):
            return p["access_token"]
    return get_settings().get("fb_page_access_token", "")


def get_connected_pages() -> List[Dict[str, Any]]:
    sync_pages_from_remote()
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM connected_pages WHERE is_active = 1 ORDER BY created_at ASC")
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

    cursor.execute("SELECT COUNT(*) FROM connected_pages WHERE is_active = 1")
    connected_pages_count = cursor.fetchone()[0] or len(DEFAULT_PAGES)

    conn.close()
    return {
        "total_comments": total_comments,
        "total_leads": total_leads,
        "replies_sent": replies_sent,
        "sentiments": sentiments,
        "connected_pages_count": connected_pages_count,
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

