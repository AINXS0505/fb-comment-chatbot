import os
import sys
import csv
import io
import json
import random
import httpx
import asyncio
from pathlib import Path
from fastapi import FastAPI, Request, Response, HTTPException, Query
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse, RedirectResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional, Dict, Any, List
from datetime import datetime
import time

# Ensure project root is in sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.append(str(BASE_DIR))

from api import database
from api import ai_service
from api import facebook_service

app = FastAPI(title="Facebook Comment AI Bot & CRM", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize DB on module load
database.init_db()

# Load Dashboard HTML safely
def get_dashboard_html() -> str:
    possible_paths = [
        BASE_DIR / "templates" / "index.html",
        Path("templates/index.html"),
        Path("/var/task/templates/index.html"),
        Path(__file__).parent.parent / "templates" / "index.html"
    ]
    for p in possible_paths:
        if p.exists():
            try:
                with open(p, "r", encoding="utf-8") as f:
                    return f.read()
            except Exception:
                pass
    return "<h1>Admin Dashboard</h1><p>Template loading fallback.</p>"

# --- WEB UI ROUTES ---
@app.get("/", response_class=HTMLResponse)
@app.get("/api", response_class=HTMLResponse)
@app.get("/api/index", response_class=HTMLResponse)
@app.get("/admin", response_class=HTMLResponse)
async def admin_dashboard(request: Request):
    return HTMLResponse(content=get_dashboard_html())

@app.get("/privacy", response_class=HTMLResponse)
@app.get("/terms", response_class=HTMLResponse)
async def privacy_policy():
    possible_paths = [
        BASE_DIR / "templates" / "privacy.html",
        Path("templates/privacy.html"),
        Path("/var/task/templates/privacy.html"),
        Path(__file__).parent.parent / "templates" / "privacy.html"
    ]
    for p in possible_paths:
        if p.exists():
            with open(p, "r", encoding="utf-8") as f:
                return HTMLResponse(content=f.read())
    return HTMLResponse(content="<h1>Privacy Policy</h1><p>https://huree.site</p>")

# --- SHORT LINK REDIRECT ENDPOINTS (Android / iOS / Web) ---
@app.get("/a")
@app.get("/android")
@app.get("/api/a")
async def redirect_android_app():
    settings = database.get_settings()
    target = settings.get("android_app_full_url", database.ANDROID_APP_FULL_URL)
    return RedirectResponse(url=target, status_code=302)

@app.get("/i")
@app.get("/ios")
@app.get("/api/i")
async def redirect_ios_app():
    settings = database.get_settings()
    target = settings.get("ios_app_full_url", database.IOS_APP_FULL_URL)
    return RedirectResponse(url=target, status_code=302)

@app.get("/w")
@app.get("/web")
async def redirect_web_site():
    settings = database.get_settings()
    target = settings.get("web_short_url", database.WEB_SHORT_URL)
    return RedirectResponse(url=target, status_code=302)

# --- FACEBOOK WEBHOOK ENDPOINTS ---
@app.get("/api/webhook")
@app.get("/webhook")
async def verify_fb_webhook(request: Request):
    """
    Facebook Webhook баталгаажуулах GET хүсэлт
    """
    params = request.query_params
    mode = params.get("hub.mode")
    token = params.get("hub.verify_token")
    challenge = params.get("hub.challenge")

    settings = database.get_settings()
    expected_token = settings.get("fb_verify_token")

    if mode == "subscribe" and token == expected_token:
        print(f"[Facebook Webhook] Амжилттай баталгаажлаа! Challenge: {challenge}")
        return Response(content=challenge, media_type="text/plain")

    print(f"[Facebook Webhook] Баталгаажуулалт амжилтгүй. Ирсэн: {token}, Хүлээж буй: {expected_token}")
    return Response(content="Forbidden", status_code=403)


# In-memory TTL cache to eliminate duplicate webhooks and Meta retry bursts
_IN_FLIGHT_EVENT_CACHE: Dict[str, float] = {}

def is_duplicate_or_reserve_event(event_id: str) -> bool:
    """
    Prevents duplicate webhook events, Meta retry bursts, and concurrent runs.
    Uses in-memory TTL cache + atomic database reservation table.
    Returns True if event is duplicate / already reserved.
    Returns False if event is fresh and successfully locked.
    """
    if not event_id:
        return False
    now = time.time()
    # Prune events older than 300s
    expired = [k for k, t in _IN_FLIGHT_EVENT_CACHE.items() if now - t > 300]
    for k in expired:
        _IN_FLIGHT_EVENT_CACHE.pop(k, None)

    # 1. Check in-memory burst cache
    if event_id in _IN_FLIGHT_EVENT_CACHE:
        return True

    # 2. Check & reserve atomically in SQLite
    is_first = database.reserve_comment_id(event_id)
    if not is_first:
        _IN_FLIGHT_EVENT_CACHE[event_id] = now
        return True

    _IN_FLIGHT_EVENT_CACHE[event_id] = now
    return False

def is_spam_comment(text: str) -> bool:
    """
    Check if comment is spam (links, crypto/casino, repetitive spam, telegram bots).
    """
    if not text:
        return False
    t = text.lower().strip()

    # Block foreign spam / scam patterns
    spam_patterns = [
        "t.me/", "telegram", "whatsapp", "wa.me/", "viber",
        "casino", "1xbet", "poker", "betting", "crypto", "usdt", "bitcoin",
        "forex", "binary option", "free money", "mөнгө олох", "мөнгө олох",
        "sex", "porn", "xxx", "накрутка", "заработок", "работа в интернете"
    ]
    for sp in spam_patterns:
        if sp in t:
            return True

    # Block third party links (except huree.site and our official app links)
    if ("http://" in t or "https://" in t or "www." in t) and not any(
        allowed in t for allowed in ["huree.site", "fb-comment-chatbot.vercel.app", "apps.apple.com/app/id6832608366", "play.google.com/store/apps/details?id=mn.khuree.mobile"]
    ):
        return True

    # Block junk repetitive characters (e.g. "aaaaaa", "......")
    if len(t) > 12:
        unique_chars = len(set(t.replace(" ", "")))
        if unique_chars <= 3:
            return True

    return False


@app.post("/api/webhook")
@app.post("/webhook")
async def receive_fb_webhook(request: Request):
    """
    Facebook-ээс коммент болон мессежийн өөрчлөлт ирэх POST хүсэлт.
    Vercel serverless орчинд ажиллахын тулд synchronously await хийж гүйцэтгэнэ.
    """
    raw_body = await request.body()
    settings = database.get_settings()

    try:
        body = await request.json()
        print(f"[Webhook Event Received]: {json.dumps(body)}")
    except Exception:
        return Response(content="Invalid JSON", status_code=400)

    # Serverless дээр background task хөлддөг тул шууд await хийж гүйцэтгэнэ
    try:
        await process_webhook_event(body, settings)
    except Exception as e:
        print(f"[Webhook Process Error]: {e}")

    return Response(content="EVENT_RECEIVED", status_code=200)


async def process_webhook_event(body: Dict[str, Any], settings: Dict[str, str]):
    """
    Ирсэн Facebook үйл явдлыг шалгаж, коммент мөн бол шууд хариулах функц
    """
    if body.get("object") != "page":
        return

    default_public_reply = settings.get("default_public_reply", ai_service.HUREE_COMMENT_REPLY)
    default_private_reply = settings.get("default_private_reply", ai_service.HUREE_PROMO_TEXT)
    all_connected_pages = database.get_connected_pages()
    all_page_ids = {str(p["page_id"]) for p in all_connected_pages}

    for entry in body.get("entry", []):
        page_id = str(entry.get("id"))
        # Тухайн хуудасны Page Access Token-г дуудах
        page_token = database.get_page_token(page_id) or settings.get("fb_page_access_token", "")

        # --- 1. DIRECT MESSENGER CHAT & POSTBACKS (Шууд чат, Ice Breaker болон товч даралт) ---
        for msg_event in entry.get("messaging", []):
            sender_id = str(msg_event.get("sender", {}).get("id") or "")
            if sender_id in all_page_ids or sender_id == page_id or not sender_id:
                continue

            msg_obj = msg_event.get("message") or {}
            postback_obj = msg_event.get("postback") or {}

            if msg_obj.get("is_echo"):
                continue

            postback_payload = str(postback_obj.get("payload") or "").strip()
            postback_title = str(postback_obj.get("title") or "").strip()
            quick_reply_payload = str((msg_obj.get("quick_reply") or {}).get("payload") or "").strip()
            effective_payload = postback_payload or quick_reply_payload

            msg_id = str(msg_obj.get("mid") or postback_obj.get("mid") or "")
            if not msg_id and postback_payload:
                msg_id = f"pb_{page_id}_{sender_id}_{msg_event.get('timestamp', '')}_{postback_payload}"

            msg_text = str(msg_obj.get("text") or postback_title or "").strip()
            if not msg_text and not effective_payload:
                if msg_id and (msg_obj.get("attachments") or msg_obj.get("sticker_id")):
                    msg_text = "Сайн байна уу"
                else:
                    continue
            if not msg_id:
                continue

            # Давхардаж хариу илгээхээс сэргийлэх (Atomic deduplication)
            if is_duplicate_or_reserve_event(msg_id):
                print(f"[Skip duplicate / in-flight Direct Message]: {msg_id}")
                continue

            # Спам шалгах (товч даралтаас бусад энгийн текстэд)
            if not effective_payload and is_spam_comment(msg_text):
                print(f"[Spam Direct Message ignored]: {msg_id}")
                continue

            print(
                f"[Processing Direct Messenger]: Page: {page_id}, Sender: {sender_id}, "
                f"Payload: {effective_payload or '-'}, Text: {msg_text}"
            )
            database.upsert_messenger_subscriber(
                page_id=page_id,
                psid=sender_id,
                sender_name="Чат хэрэглэгч",
                last_message=msg_text or effective_payload
            )

            web_link = settings.get("web_short_url", database.WEB_SHORT_URL)
            android_link = settings.get("android_short_url", database.ANDROID_SHORT_URL)
            ios_link = settings.get("ios_short_url", database.IOS_SHORT_URL)
            app_video_share = settings.get("app_guide_video_url", database.APP_GUIDE_VIDEO_SHARE_URL)
            app_video_canonical = settings.get("app_guide_video_canonical_url", database.APP_GUIDE_VIDEO_CANONICAL_URL)

            lower_txt = msg_text.lower()
            is_app_guide_trigger = (
                effective_payload == "APP_INSTALL_HELP"
                or any(kw in lower_txt for kw in [
                    "апп татах заавар",
                    "app tatah zaawar",
                    "app tatah zaavar",
                    "апп суулгах заавар",
                    "апп татах видео",
                    "app tatah video",
                ])
            )

            # A) '📱 Апп татах заавар' товч / Ice Breaker / Quick Reply / Текст -> Видео заавар илгээх
            if is_app_guide_trigger:
                if page_token:
                    await facebook_service.send_app_guide_video_reply(
                        recipient_id=sender_id,
                        access_token=page_token,
                        video_share_url=app_video_share,
                        video_canonical_url=app_video_canonical,
                        web_link=web_link,
                        android_link=android_link,
                        ios_link=ios_link
                    )
                database.log_comment(
                    comment_id=msg_id,
                    post_id="direct_chat",
                    sender_id=sender_id,
                    sender_name="Чат хэрэглэгч",
                    comment_text=msg_text or "📱 Апп татах заавар",
                    sentiment="positive",
                    intent="app_guide_video",
                    public_reply="[App Guide Video Button]",
                    private_reply=f"[Видео заавар илгээсэн] {app_video_share}",
                    phone=None
                )
                continue

            # B) '🔔 Шинэ кино мэдэгдэл авах' товч даралт
            if effective_payload == "OPTIN_NEW_MOVIES":
                optin_msg = (
                    "Баярлалаа! 🔔✨ Шинэ кино, mini drama ормогц танд чатаар шууд мэдэгдэж байх болно.\n\n"
                    f"🌐 Вэб: {web_link}\n"
                    f"🤖 Android апп: {android_link}\n"
                    f"🍎 iPhone апп: {ios_link}\n\n"
                    "Апп татаж суулгах заавар үзэх бол доорх «📱 Апп татах заавар» товч дээр дараарай! 🎬"
                )
                if page_token:
                    await facebook_service.send_direct_chat_reply(
                        recipient_id=sender_id,
                        message=optin_msg,
                        access_token=page_token,
                        quick_replies=facebook_service.DEFAULT_QUICK_REPLIES
                    )
                database.log_comment(
                    comment_id=msg_id,
                    post_id="direct_chat",
                    sender_id=sender_id,
                    sender_name="Чат хэрэглэгч",
                    comment_text=msg_text or "🔔 Шинэ кино мэдэгдэл авах",
                    sentiment="positive",
                    intent="optin_movies",
                    public_reply="[Messenger Button]",
                    private_reply=optin_msg,
                    phone=None
                )
                continue

            # C) 'GET_STARTED' эсвэл 'HOW_TO_WATCH' товч даралт
            if effective_payload in ("GET_STARTED", "HOW_TO_WATCH"):
                if page_token:
                    await facebook_service.send_direct_chat_reply(
                        recipient_id=sender_id,
                        message=default_private_reply,
                        access_token=page_token,
                        quick_replies=facebook_service.DEFAULT_QUICK_REPLIES
                    )
                database.log_comment(
                    comment_id=msg_id,
                    post_id="direct_chat",
                    sender_id=sender_id,
                    sender_name="Чат хэрэглэгч",
                    comment_text=msg_text or effective_payload,
                    sentiment="positive",
                    intent="how_to_watch",
                    public_reply="[Messenger Starter Button]",
                    private_reply=default_private_reply,
                    phone=None
                )
                continue

            analysis = await ai_service.analyze_and_generate_replies(
                comment_text=msg_text,
                sender_name="Үйлчлүүлэгч",
                post_name="Facebook Messenger Чаат",
                settings=settings,
                custom_public_template=default_public_reply,
                custom_private_template=default_private_reply
            )
            chat_reply_msg = analysis.get("private_reply") or default_private_reply

            if page_token:
                await facebook_service.send_direct_chat_reply(
                    recipient_id=sender_id,
                    message=chat_reply_msg,
                    access_token=page_token,
                    quick_replies=facebook_service.DEFAULT_QUICK_REPLIES
                )

            database.log_comment(
                comment_id=msg_id,
                post_id="direct_chat",
                sender_id=sender_id,
                sender_name="Чат хэрэглэгч",
                comment_text=msg_text,
                sentiment=analysis.get("sentiment", "neutral"),
                intent=analysis.get("intent", "chat_query"),
                public_reply="[Direct Messenger Chat]",
                private_reply=chat_reply_msg,
                phone=analysis.get("phone")
            )

        # --- 2. POST COMMENTS (Постын коммент дээр хариулах) ---
        for change in entry.get("changes", []):
            field = change.get("field")
            val = change.get("value", {})

            # Зөвхөн коммент мөн эсэхийг шалгах (item == comment эсвэл comment_id байгаа эсэх)
            is_comment = (val.get("item") == "comment") or ("comment_id" in val)
            verb = val.get("verb", "add")

            if is_comment and verb in ["add", "edited", None]:
                comment_id = str(val.get("comment_id") or val.get("id") or "")
                post_id = str(val.get("post_id") or "default_all")
                sender = val.get("from", {})
                sender_id = str(sender.get("id") or "")
                sender_name = sender.get("name", "Үйлчлүүлэгч")
                comment_text = str(val.get("message") or "").strip()
                if not comment_text and (val.get("attachment") or val.get("photo") or val.get("sticker_id")):
                    comment_text = "Сайн байна уу"

                if not comment_id:
                    continue

                # Хуудасны өөрийн комментод хариулж loop үүсгэхээс сэргийлэх (Бүх 6 хуудасны ID-г шалгах)
                if sender_id in all_page_ids or sender_id == page_id:
                    continue

                # Ботын өөрийн хариулсан комментод давхар хариулж loop үүсгэхээс сэргийлэх
                if (
                    "huree.site" in comment_text.lower()
                    or "чатаар тань илгээлээ" in comment_text
                    or "чатаар тань шууд илгээлээ" in comment_text
                    or "чатаа шалгаарай" in comment_text
                ):
                    print(f"[Skip self bot reply]: {comment_id}")
                    continue

                # Спам коммент шалгах
                if is_spam_comment(comment_text):
                    print(f"[Spam comment blocked]: {comment_id} - '{comment_text[:40]}'")
                    is_duplicate_or_reserve_event(comment_id)
                    database.log_comment(
                        comment_id=comment_id,
                        post_id=post_id,
                        sender_id=sender_id,
                        sender_name=sender_name,
                        comment_text=comment_text,
                        sentiment="negative",
                        intent="spam",
                        public_reply="[Spam Filtered - No Reply]",
                        private_reply="[Spam Filtered - No Reply]"
                    )
                    continue

                # Давхардаж боловсруулагдахаас сэргийлэх (Atomic early reservation + memory lock)
                if is_duplicate_or_reserve_event(comment_id):
                    print(f"[Skip duplicate / in-flight comment]: {comment_id}")
                    continue

                print(f"[Processing Comment]: Page: {page_id}, CommentID: {comment_id}, User: {sender_name}, Text: {comment_text}")

                # AI шинжилгээ болон утасны дугаар шалгах
                analysis = await ai_service.analyze_and_generate_replies(
                    comment_text=comment_text,
                    sender_name=sender_name,
                    post_name="Хүрээ Кино",
                    settings=settings,
                    custom_public_template=default_public_reply,
                    custom_private_template=default_private_reply
                )

                public_reply_msg = analysis.get("public_reply") or default_public_reply
                private_reply_msg = analysis.get("private_reply") or default_private_reply

                # 1. Нийтийн коммент хариу илгээх (Public Comment Reply)
                if page_token:
                    pub_res = await facebook_service.send_public_comment_reply(
                        comment_id=comment_id,
                        message=public_reply_msg,
                        access_token=page_token
                    )
                    print(f"[Public Reply Result]: {pub_res}")

                # 2. Хувийн чатаар зурвас илгээх (Private Reply)
                if page_token:
                    priv_res = await facebook_service.send_private_messenger_reply(
                        comment_id=comment_id,
                        message=private_reply_msg,
                        access_token=page_token
                    )
                    print(f"[Private Reply Result]: {priv_res}")

                # 3. Өгөгдлийн санд бүртгэх
                database.log_comment(
                    comment_id=comment_id,
                    post_id=post_id,
                    sender_id=sender_id,
                    sender_name=sender_name,
                    comment_text=comment_text,
                    sentiment=analysis.get("sentiment", "neutral"),
                    intent=analysis.get("intent", "movie_link"),
                    public_reply=public_reply_msg,
                    private_reply=private_reply_msg,
                    phone=analysis.get("phone")
                )


# --- REST API ENDPOINTS FOR DASHBOARD ---
@app.get("/api/pages")
@app.get("/pages")
async def get_pages():
    return database.get_connected_pages()

@app.get("/api/stats")
@app.get("/stats")
async def get_stats():
    return database.get_dashboard_stats()

@app.get("/api/comments")
@app.get("/comments")
async def get_comments(limit: int = 50):
    return database.get_recent_comments(limit)

@app.get("/api/rules")
@app.get("/rules")
async def get_rules():
    return database.get_post_rules()

class PostRuleSchema(BaseModel):
    id: Optional[int] = None
    post_id: str
    post_name: str
    keywords: Optional[str] = ""
    public_reply_template: Optional[str] = ""
    private_reply_template: Optional[str] = ""
    use_ai: Optional[int] = 1
    is_active: Optional[int] = 1

@app.post("/api/rules")
@app.post("/rules")
async def save_rule(rule: PostRuleSchema):
    rule_id = database.save_post_rule(rule.dict())
    return {"status": "ok", "rule_id": rule_id}

@app.delete("/api/rules/{rule_id}")
@app.delete("/rules/{rule_id}")
async def delete_rule(rule_id: int):
    database.delete_post_rule(rule_id)
    return {"status": "ok"}

@app.get("/api/leads")
@app.get("/leads")
async def get_leads(limit: int = 50):
    return database.get_leads(limit)

class LeadStatusSchema(BaseModel):
    status: str
    notes: Optional[str] = ""

@app.post("/api/leads/{lead_id}/status")
@app.post("/leads/{lead_id}/status")
async def update_lead(lead_id: int, payload: LeadStatusSchema):
    database.update_lead_status(lead_id, payload.status, payload.notes or "")
    return {"status": "ok"}

@app.get("/api/leads/export-csv")
@app.get("/leads/export-csv")
async def export_leads_csv():
    leads = database.get_leads(limit=1000)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["ID", "Хэрэглэгчийн Нэр", "Утасны Дугаар", "Коммент", "Төлөв", "Тэмдэглэл", "Огноо"])
    for l in leads:
        writer.writerow([l["id"], l["sender_name"], l["phone_number"], l["comment_text"], l["status"], l["notes"], l["created_at"]])
    
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=leads_export.csv"}
    )

@app.get("/api/settings")
@app.get("/settings")
async def get_settings():
    return database.get_settings()

@app.post("/api/settings")
@app.post("/settings")
async def update_settings(payload: Dict[str, Any]):
    database.update_settings(payload)
    return {"status": "ok"}

# --- MOBILE REMOTE COMMAND & AUTO-SYNC ENDPOINTS ---
@app.get("/api/sync-comments")
@app.post("/api/sync-comments")
@app.get("/sync-comments")
@app.post("/sync-comments")
async def sync_recent_comments(limit: int = 1):
    """
    Гар утаснаас эсвэл автомат цагаар сүүлийн постын комментуудыг шалгаж 
    хариулаагүй үлдсэн комментууд руу шууд хариу илгээх функц (Хурдан 5-8 сек-д багтана)
    """
    settings = database.get_settings()
    pages = database.get_connected_pages()
    results = []

    default_pub = settings.get("default_public_reply", ai_service.HUREE_COMMENT_REPLY)
    default_priv = settings.get("default_private_reply", ai_service.HUREE_PROMO_TEXT)

    async with httpx.AsyncClient(timeout=8.0) as client:
        for p in pages:
            page_id = p["page_id"]
            page_token = p["access_token"]
            page_name = p["page_name"]

            try:
                # 1. Сүүлийн нийтлэгдсэн постууд болон видео/reels-г зэрэг авах
                all_target_nodes = []
                posts_res = await client.get(
                    f"https://graph.facebook.com/v21.0/{page_id}/posts",
                    params={"limit": limit, "access_token": page_token}
                )
                if posts_res.status_code == 200:
                    all_target_nodes.extend(posts_res.json().get("data", []))

                vids_res = await client.get(
                    f"https://graph.facebook.com/v21.0/{page_id}/videos",
                    params={"limit": limit, "access_token": page_token}
                )
                if vids_res.status_code == 200:
                    all_target_nodes.extend(vids_res.json().get("data", []))

                for post in all_target_nodes:
                    post_id = post["id"]
                    # 2. Тухайн постын сүүлийн 5 комментыг авах
                    comm_res = await client.get(
                        f"https://graph.facebook.com/v21.0/{post_id}/comments",
                        params={"limit": 5, "access_token": page_token}
                    )
                    comments = comm_res.json().get("data", [])

                    for c in comments:
                        cid = c["id"]
                        msg = c.get("message", "").strip()
                        sender = c.get("from", {})
                        sid = str(sender.get("id") or "")
                        sname = sender.get("name", "Үйлчлүүлэгч")

                        # Өөрийн хуудасны коммент болон өөрийн хариуг алгасах
                        if (
                            sid == page_id
                            or "huree.site" in msg.lower()
                            or "чатаар тань илгээлээ" in msg
                            or "чатаар тань шууд илгээлээ" in msg
                            or "чатаа шалгаарай" in msg
                        ):
                            continue

                        # Хэрэв өмнө нь боловсруулагдаагүй бол шууд хариулах
                        if not database.is_comment_processed(cid):
                            # Нийтийн коммент хариу
                            await facebook_service.send_public_comment_reply(cid, default_pub, page_token)
                            # Messenger чат хариу
                            await facebook_service.send_private_messenger_reply(cid, default_priv, page_token)

                            database.log_comment(
                                comment_id=cid,
                                post_id=post_id,
                                sender_id=sid,
                                sender_name=sname,
                                comment_text=msg,
                                sentiment="positive",
                                intent="movie_link",
                                public_reply=default_pub,
                                private_reply=default_priv,
                                phone=ai_service.extract_phone_number(msg)
                            )
                            results.append({"comment_id": cid, "message": msg, "status": "replied"})
            except Exception as e:
                print(f"Sync error for {page_name}: {e}")

    return {"status": "ok", "new_replies_sent": len(results), "details": results}

@app.get("/api/command")
@app.post("/api/command")
@app.get("/command")
@app.post("/command")
async def execute_mobile_command(
    set_price_single: Optional[str] = None,
    set_price_all: Optional[str] = None,
    set_link: Optional[str] = None,
    set_public_reply: Optional[str] = None,
    bot_enabled: Optional[str] = None
):
    """
    Гар утаснаас URL эсвэл параметрээр комманд өгч тохиргоог шууд өөрчлөх
    """
    settings = database.get_settings()
    updates = {}

    if bot_enabled is not None:
        updates["bot_enabled"] = "true" if bot_enabled.lower() in ["true", "1", "on"] else "false"

    if set_public_reply:
        updates["default_public_reply"] = set_public_reply

    if set_price_single or set_price_all or set_link:
        link = set_link or settings.get("web_short_url", database.WEB_SHORT_URL)
        android_link = settings.get("android_short_url", database.ANDROID_SHORT_URL)
        ios_link = settings.get("ios_short_url", database.IOS_SHORT_URL)
        p_single = set_price_single or "3,900₮"
        p_all = set_price_all or "15,900₮"

        updates["default_private_reply"] = (
            "Сайн байна уу! 🎬🍿 Киногоо шууд үзэхэд ердөө 3 алхам:\n\n"
            "1️⃣ Доорх холбоосоор орох (Вэб эсвэл Апп):\n"
            f"🌐 Вэб: {link}\n"
            f"🤖 Android: {android_link}\n"
            f"🍎 iPhone: {ios_link}\n\n"
            "2️⃣ Бүртгүүлээд үзэх киногоо сонгоно (1000+ Монгол хэлтэй кино)\n"
            "3️⃣ QPay-ээр төлөөд 1 секундэд шууд үзнэ:\n"
            f"🔹 1 кино — {p_single} | 🔹 Бүх кино (VIP) — {p_all}\n\n"
            "Орох эсвэл төлөх дээр гацвал энд шууд бичээрэй, тусалъя! ✨"
        )

    if updates:
        database.update_settings(updates)

    return {"status": "ok", "applied_commands": updates, "current_settings": database.get_settings()}

class SimulateRequest(BaseModel):
    sender_name: str
    post_name: str
    comment_text: str

@app.post("/api/simulate")
@app.post("/simulate")
async def test_simulate(payload: SimulateRequest):
    settings = database.get_settings()
    analysis = await ai_service.analyze_and_generate_replies(
        comment_text=payload.comment_text,
        sender_name=payload.sender_name,
        post_name=payload.post_name,
        settings=settings
    )

    mock_comment_id = f"sim_{int(os.times().system * 1000)}"
    database.log_comment(
        comment_id=mock_comment_id,
        post_id="simulator_test",
        sender_id="mock_user_1",
        sender_name=payload.sender_name,
        comment_text=payload.comment_text,
        sentiment=analysis.get("sentiment", "neutral"),
        intent=analysis.get("intent", "movie_link"),
        public_reply=analysis.get("public_reply", ""),
        private_reply=analysis.get("private_reply", ""),
        phone=analysis.get("phone")
    )

    return analysis

# --- MULTI-PAGE PUBLISHING & SMART VIRAL DISTRIBUTION ENDPOINTS ---

async def _auto_broadcast_for_page(
    page_id: str,
    page_name: str,
    access_token: str,
    post_id: str,
    post_url: str,
    caption: str,
    settings: Dict[str, str]
) -> Dict[str, Any]:
    """
    Тухайн хуудас руу өмнө нь мессеж бичиж байсан хэрэглэгчид рүү
    шинэ пост/видеог Messenger-ээр автоматаар илгээж бүртгэх.
    """
    try:
        db_subs = database.get_messenger_subscribers(page_id=page_id, limit=100)
        extra_psids = [s["psid"] for s in db_subs if s.get("psid")]
        res = await facebook_service.broadcast_new_post_to_messenger(
            page_id=page_id,
            page_name=page_name,
            access_token=access_token,
            post_url=post_url,
            caption=caption,
            extra_psids=extra_psids,
            max_recipients=100,
            web_link=settings.get("web_short_url", database.WEB_SHORT_URL),
            android_link=settings.get("android_short_url", database.ANDROID_SHORT_URL),
            ios_link=settings.get("ios_short_url", database.IOS_SHORT_URL)
        )
        database.log_broadcast(
            page_id=page_id,
            page_name=page_name,
            post_id=post_id,
            post_url=post_url,
            total_targets=res.get("total_targets", 0),
            sent_count=res.get("sent_count", 0),
            failed_count=res.get("failed_count", 0)
        )
        return res
    except Exception as e:
        print(f"[Auto Broadcast Exception] Page {page_id}: {e}")
        return {"page_id": page_id, "page_name": page_name, "total_targets": 0, "sent_count": 0, "failed_count": 0, "error": str(e)}


class MultiPublishRequest(BaseModel):
    page_ids: List[str]  # List of page IDs, or ["all"]
    message: str
    media_type: Optional[str] = "text"  # "text", "image", "video"
    media_url: Optional[str] = None
    link_url: Optional[str] = "https://www.huree.site"
    boost_preset: Optional[str] = "standard"  # "standard", "vip", "chat_cta", "qpay_fast", "custom"
    auto_create_rule: Optional[bool] = True
    is_ai_generated: Optional[bool] = True
    auto_broadcast_messenger: Optional[bool] = True
    custom_public_reply: Optional[str] = None
    custom_private_reply: Optional[str] = None

@app.post("/api/publish-multi")
@app.post("/publish-multi")
async def publish_multi_pages(payload: MultiPublishRequest):
    """
    Сонгосон бүх Facebook хуудсуудад нэг зэрэг зураг/постер, видео, текст нийтлэх,
    тус бүрд нь комманд өгч тохируулах ба группын автомат share линкүүд үүсгэх.
    """
    settings = database.get_settings()
    all_pages = database.get_connected_pages()

    # Сонгогдсон хуудсуудыг шүүх
    if "all" in payload.page_ids or len(payload.page_ids) == 0:
        target_pages = all_pages
    else:
        target_ids = [str(x) for x in payload.page_ids]
        target_pages = [p for p in all_pages if str(p["page_id"]) in target_ids]

    if not target_pages:
        raise HTTPException(status_code=400, detail="Нийтлэх хуудас сонгогдоогүй байна.")

    # Message formatting by boost preset (shortened Web + Android + iOS links)
    web_link = settings.get("web_short_url", database.WEB_SHORT_URL)
    android_link = settings.get("android_short_url", database.ANDROID_SHORT_URL)
    ios_link = settings.get("ios_short_url", database.IOS_SHORT_URL)
    links_footer = f"🌐 Вэб: {web_link}\n🤖 Android апп: {android_link}\n🍎 iPhone апп: {ios_link}"

    final_message = payload.message.strip()
    if payload.boost_preset == "standard":
        if "huree.site" not in final_message.lower():
            final_message += f"\n\n{links_footer}\n🔹 1 кино — 3,900₮ | 🔹 Бүх 1000+ кино — 15,900₮ (QPay шууд)"
    elif payload.boost_preset == "vip":
        if "huree.site" not in final_message.lower():
            final_message += f"\n\n🔥 VIP 1000+ киног хязгааргүй үзэх эрх (15,900₮ QPay):\n{links_footer}"
    elif payload.boost_preset == "chat_cta":
        code = random.randint(11, 99)
        final_message += f"\n\n👇 БҮТЭН ҮЗЭХ БОЛ доор \"{code}\" гэж коммент бичээрэй — үзэх линк болон апп чатаар шууд очно! ⚡\n{links_footer}"
    elif payload.boost_preset == "qpay_fast":
        final_message += f"\n\n⚡ QPay-ээр 1 секундэд нээгээд үзээрэй (1 кино 3,900₮ | Бүх кино 15,900₮):\n{links_footer}"

    # Auto-reply templates to bind to this post
    pub_reply = payload.custom_public_reply or database.HUREE_COMMENT_REPLY
    if payload.boost_preset == "vip":
        priv_reply = (
            "Сайн байна уу! 🔥 VIP 1000+ кино үзэхэд ердөө 3 алхам:\n\n"
            f"1️⃣ Холбоосоор орох:\n{links_footer}\n"
            "2️⃣ Бүртгүүлээд киногоо сонгох\n"
            "3️⃣ QPay-ээр төлөх (1 кино 3,900₮ | Бүх кино 15,900₮) -> 1 секундэд нээгдэнэ!\n\n"
            "Гацсан зүйл байвал энд бичээрэй, тусалъя! ✨"
        )
    else:
        priv_reply = payload.custom_private_reply or settings.get("default_private_reply", database.HUREE_PROMO_TEXT)

    results = []
    first_post_url = ""

    for page in target_pages:
        pid = str(page["page_id"])
        pname = page["page_name"]
        token = page["access_token"]

        pub_res = await facebook_service.publish_post_to_page(
            page_id=pid,
            access_token=token,
            message=final_message,
            media_type=payload.media_type or "text",
            media_url=payload.media_url,
            link_url=payload.link_url,
            is_ai_generated=True if payload.is_ai_generated is None else bool(payload.is_ai_generated)
        )

        if pub_res.get("success"):
            post_id = pub_res["post_id"]
            post_url = pub_res["post_url"]
            if not first_post_url:
                first_post_url = post_url

            # Record into published_posts database
            database.save_published_post(
                page_id=pid,
                page_name=pname,
                post_id=post_id,
                post_url=post_url,
                message=final_message,
                media_type=payload.media_type or "text",
                media_url=payload.media_url,
                boost_command=payload.boost_preset
            )

            # Auto create rule for this post ID so comments are auto-replied!
            if payload.auto_create_rule:
                database.save_post_rule({
                    "post_id": post_id,
                    "post_name": f"{pname} - Шинэ пост ({datetime.now().strftime('%m/%d %H:%M')})",
                    "keywords": "үргэлжлэл,хэд,үнэ,үзэх,линк,хаана,кино,сонирхож,байна,багц,qpay",
                    "public_reply_template": pub_reply,
                    "private_reply_template": priv_reply,
                    "use_ai": 1,
                    "is_active": 1
                })

            bc_res = None
            if payload.auto_broadcast_messenger is None or payload.auto_broadcast_messenger:
                bc_res = await _auto_broadcast_for_page(
                    page_id=pid,
                    page_name=pname,
                    access_token=token,
                    post_id=post_id,
                    post_url=post_url,
                    caption=final_message,
                    settings=settings
                )

            results.append({
                "success": True,
                "page_id": pid,
                "page_name": pname,
                "post_id": post_id,
                "post_url": post_url,
                "messenger_broadcast": bc_res
            })
        else:
            results.append({
                "success": False,
                "page_id": pid,
                "page_name": pname,
                "error": pub_res.get("error", "Failed to publish")
            })

    # Group Share Links for viral group distribution
    groups = database.get_facebook_groups()
    share_url_target = first_post_url or (results[0].get("post_url") if results and results[0].get("success") else "https://huree.site")
    group_shares = facebook_service.build_group_share_links(share_url_target, final_message, groups)
    total_bc_sent = sum((r.get("messenger_broadcast") or {}).get("sent_count", 0) for r in results)

    return {
        "status": "ok",
        "published_count": sum(1 for r in results if r.get("success")),
        "total_targets": len(target_pages),
        "messenger_sent_total": total_bc_sent,
        "results": results,
        "first_post_url": share_url_target,
        "group_shares": group_shares
    }

# --- DIRECT BROWSER-TO-FACEBOOK RESUMABLE CHUNKED UPLOAD (500MB+ SUPPORT) ---

class VideoUploadStartRequest(BaseModel):
    file_size: int
    page_id: Optional[str] = "2159494444293875" # Default to Huree Kino

@app.post("/api/video-upload/start")
@app.post("/video-upload/start")
async def start_video_upload_endpoint(payload: VideoUploadStartRequest):
    """
    Хөтчөөс Facebook рүү шууд 500MB+ видео хэсэгчлэн (Chunked) хуулах сесс эхлүүлэх
    """
    all_pages = database.get_connected_pages()
    primary = next((p for p in all_pages if str(p["page_id"]) == str(payload.page_id)), None)
    if not primary:
        primary = all_pages[0] if all_pages else None
    if not primary:
        raise HTTPException(status_code=400, detail="Холбогдсон хуудас олдсонгүй")

    pid = str(primary["page_id"])
    tok = primary["access_token"]

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            f"https://graph-video.facebook.com/v21.0/{pid}/videos",
            data={
                "upload_phase": "start",
                "file_size": payload.file_size,
                "access_token": tok
            }
        )
        data = resp.json()
        if "upload_session_id" in data:
            return {
                "success": True,
                "page_id": pid,
                "access_token": tok,
                "video_id": data.get("video_id"),
                "upload_session_id": data["upload_session_id"],
                "start_offset": int(data.get("start_offset", 0)),
                "end_offset": int(data.get("end_offset", 10485760))
            }
        else:
            raise HTTPException(status_code=400, detail=data.get("error", {}).get("message", str(data)))

class VideoUploadFinishRequest(BaseModel):
    primary_page_id: str
    upload_session_id: str
    video_id: str
    target_page_ids: List[str]
    message: str
    boost_preset: Optional[str] = "standard"
    auto_create_rule: Optional[bool] = True
    is_ai_generated: Optional[bool] = True
    auto_broadcast_messenger: Optional[bool] = True
    custom_public_reply: Optional[str] = None
    custom_private_reply: Optional[str] = None

@app.post("/api/video-upload/finish-and-replicate")
@app.post("/video-upload/finish-and-replicate")
async def finish_and_replicate_video_endpoint(payload: VideoUploadFinishRequest):
    """
    Үндсэн хуудсанд бүрэн хуулагдсан 500MB видеог баталгаажуулж,
    Facebook-ийн дотоод өндөр хурдны CDN-ээр бусад хуудсуудад 2 секундэд түгээх
    """
    all_pages = database.get_connected_pages()
    primary = next((p for p in all_pages if str(p["page_id"]) == str(payload.primary_page_id)), None)
    if not primary:
        primary = all_pages[0]
    pid = str(primary["page_id"])
    pname = primary["page_name"]
    tok = primary["access_token"]

    # Message formatting (shortened Web + Android + iOS links)
    settings = database.get_settings()
    web_link = settings.get("web_short_url", database.WEB_SHORT_URL)
    android_link = settings.get("android_short_url", database.ANDROID_SHORT_URL)
    ios_link = settings.get("ios_short_url", database.IOS_SHORT_URL)
    links_footer = f"🌐 Вэб: {web_link}\n🤖 Android апп: {android_link}\n🍎 iPhone апп: {ios_link}"

    final_message = payload.message.strip()
    if payload.boost_preset == "standard" and "huree.site" not in final_message.lower():
        final_message += f"\n\n{links_footer}\n🔹 1 кино — 3,900₮ | 🔹 Бүх 1000+ кино — 15,900₮ (QPay шууд)"
    elif payload.boost_preset == "vip" and "huree.site" not in final_message.lower():
        final_message += f"\n\n🔥 VIP 1000+ киног хязгааргүй үзэх эрх (15,900₮ QPay):\n{links_footer}"
    elif payload.boost_preset == "chat_cta":
        code = random.randint(11, 99)
        final_message += f"\n\n👇 БҮТЭН ҮЗЭХ БОЛ доор \"{code}\" гэж коммент бичээрэй — үзэх линк болон апп чатаар шууд очно! ⚡\n{links_footer}"
    elif payload.boost_preset == "qpay_fast":
        final_message += f"\n\n⚡ QPay-ээр 1 секундэд нээгээд үзээрэй (1 кино 3,900₮ | Бүх кино 15,900₮):\n{links_footer}"

    use_ai_label = True if payload.is_ai_generated is None else bool(payload.is_ai_generated)

    # Finish upload on primary page via graph-video endpoint (v27.0 supports is_ai_generated)
    finish_data = {
        "upload_phase": "finish",
        "upload_session_id": payload.upload_session_id,
        "description": final_message,
        "access_token": tok
    }
    if use_ai_label:
        finish_data["is_ai_generated"] = "true"

    async with httpx.AsyncClient(timeout=30.0) as client:
        fin_res = await client.post(
            f"https://graph-video.facebook.com/v27.0/{pid}/videos",
            data=finish_data
        )
        if fin_res.status_code != 200 and use_ai_label and "is_ai_generated" in fin_res.text:
            finish_data.pop("is_ai_generated", None)
            await client.post(
                f"https://graph-video.facebook.com/v21.0/{pid}/videos",
                data=finish_data
            )

    if use_ai_label:
        await facebook_service.apply_ai_generated_label(payload.video_id, pid, tok, True)

    primary_post_url = f"https://www.facebook.com/reel/{payload.video_id}/"
    database.save_published_post(
        page_id=pid,
        page_name=pname,
        post_id=payload.video_id,
        post_url=primary_post_url,
        message=final_message,
        media_type="video",
        boost_command=payload.boost_preset or "standard"
    )

    # Auto-create rule for primary post
    settings = database.get_settings()
    if payload.auto_create_rule:
        pub_reply = payload.custom_public_reply or settings.get("default_public_reply", "Сайн байна уу! Чатаар дэлгэрэнгүй мэдээлэл болон үзэх линк илгээлээ.")
        priv_reply = payload.custom_private_reply or settings.get("default_private_reply", database.HUREE_PROMO_TEXT)
        database.save_post_rule({
            "post_id": payload.video_id,
            "post_name": f"{pname} - Шинэ видео ({datetime.now().strftime('%m/%d %H:%M')})",
            "keywords": "үргэлжлэл,хэд,үнэ,үзэх,линк,хаана,кино,сонирхож,байна,багц,qpay",
            "public_reply_template": pub_reply,
            "private_reply_template": priv_reply,
            "use_ai": 1,
            "is_active": 1
        })

    use_broadcast = True if payload.auto_broadcast_messenger is None else bool(payload.auto_broadcast_messenger)
    primary_bc = None
    if use_broadcast:
        primary_bc = await _auto_broadcast_for_page(
            page_id=pid,
            page_name=pname,
            access_token=tok,
            post_id=payload.video_id,
            post_url=primary_post_url,
            caption=final_message,
            settings=settings
        )

    results = [{
        "success": True,
        "page_id": pid,
        "page_name": pname,
        "post_id": payload.video_id,
        "post_url": primary_post_url,
        "messenger_broadcast": primary_bc
    }]

    # Target pages filter
    target_ids = [str(x) for x in payload.target_page_ids]
    if "all" in target_ids:
        remaining_pages = [p for p in all_pages if str(p["page_id"]) != pid]
    else:
        remaining_pages = [p for p in all_pages if str(p["page_id"]) in target_ids and str(p["page_id"]) != pid]

    # Step 1: Wait for video to be fully processed before crossposting (max 90s)
    video_ready = False
    for wait_attempt in range(18):  # 18 x 5s = 90 seconds max
        try:
            async with httpx.AsyncClient(timeout=10.0) as check_client:
                vcheck = await check_client.get(
                    f"https://graph.facebook.com/v21.0/{payload.video_id}",
                    params={"fields": "status", "access_token": tok}
                )
                vdata = vcheck.json()
                vstatus = vdata.get("status", {}).get("video_status", "")
                if vstatus == "ready":
                    video_ready = True
                    break
                elif vstatus == "error":
                    break
        except Exception:
            pass
        await asyncio.sleep(5)

    # Step 2: Explicitly whitelist all target pages on Meta for crossposting
    if video_ready:
        try:
            allow_payload = [{"page_id": str(p["page_id"]), "allow": True} for p in (remaining_pages or all_pages)]
            async with httpx.AsyncClient(timeout=10.0) as client:
                await client.post(
                    f"https://graph.facebook.com/v21.0/{payload.video_id}",
                    data={
                        "allow_crossposting_for_pages": json.dumps(allow_payload),
                        "access_token": tok
                    }
                )
        except Exception as allow_err:
            print(f"[Allow Crossposting Warning]: {allow_err}")

    # Step 3: Replicate to all selected pages
    # Strategy: Try crosspost first; if "No permission to reuse" => fallback to direct URL upload
    primary_video_url = f"https://www.facebook.com/video/{payload.video_id}/"

    async with httpx.AsyncClient(timeout=60.0) as client:
        for p in remaining_pages:
            r_pid = str(p["page_id"])
            r_name = p["page_name"]
            r_tok = p["access_token"]

            r_post_id = None
            err_msg = None

            # Try crosspost first (only if video is ready)
            crosspost_tried = False
            if video_ready:
                try:
                    crosspost_tried = True
                    cp_payload = {
                        "crossposted_video_id": payload.video_id,
                        "description": final_message,
                        "access_token": r_tok
                    }
                    if use_ai_label:
                        cp_payload["is_ai_generated"] = "true"
                    cp_res = await client.post(
                        f"https://graph-video.facebook.com/v27.0/{r_pid}/videos",
                        data=cp_payload
                    )
                    if cp_res.status_code != 200 and use_ai_label and "is_ai_generated" in cp_res.text:
                        cp_payload.pop("is_ai_generated", None)
                        cp_res = await client.post(
                            f"https://graph-video.facebook.com/v21.0/{r_pid}/videos",
                            data=cp_payload
                        )
                    cp_data = cp_res.json()
                    if cp_res.status_code == 200 and ("id" in cp_data or "post_id" in cp_data):
                        r_post_id = str(cp_data.get("post_id") or cp_data.get("id"))
                    else:
                        raw_err = cp_data.get("error", {}).get("message", "")
                        if "music rights" in raw_err.lower():
                            err_msg = "Meta дууны эрх илрүүлсэн — зөвхөн Facebook сайт дээрээс Share хийж болно"
                            crosspost_tried = False  # Don't retry, music rights won't change
                        else:
                            # Crosspost failed for other reason (not ready / no permission)
                            err_msg = raw_err
                            crosspost_tried = True  # Will try fallback below
                except Exception as e:
                    err_msg = str(e)
                    crosspost_tried = True

            # Fallback: upload video by file_url using this page's own token
            if crosspost_tried and not r_post_id and "music rights" not in (err_msg or ""):
                try:
                    fb_payload = {
                        "file_url": primary_video_url,
                        "description": final_message,
                        "access_token": r_tok
                    }
                    if use_ai_label:
                        fb_payload["is_ai_generated"] = "true"
                    fb_res = await client.post(
                        f"https://graph-video.facebook.com/v27.0/{r_pid}/videos",
                        data=fb_payload,
                        timeout=60.0
                    )
                    if fb_res.status_code != 200 and use_ai_label and "is_ai_generated" in fb_res.text:
                        fb_payload.pop("is_ai_generated", None)
                        fb_res = await client.post(
                            f"https://graph-video.facebook.com/v21.0/{r_pid}/videos",
                            data=fb_payload,
                            timeout=60.0
                        )
                    fb_data = fb_res.json()
                    if fb_res.status_code == 200 and ("id" in fb_data or "post_id" in fb_data):
                        r_post_id = str(fb_data.get("post_id") or fb_data.get("id"))
                        err_msg = None
                    else:
                        err_msg = fb_data.get("error", {}).get("message", err_msg or "Upload fallback failed")
                except Exception as fe:
                    err_msg = err_msg or str(fe)

            if r_post_id:
                if use_ai_label:
                    await facebook_service.apply_ai_generated_label(r_post_id, r_pid, r_tok, True)
                r_post_url = f"https://www.facebook.com/reel/{r_post_id}/"
                database.save_published_post(
                    page_id=r_pid,
                    page_name=r_name,
                    post_id=r_post_id,
                    post_url=r_post_url,
                    message=final_message,
                    media_type="video",
                    boost_command=payload.boost_preset or "standard"
                )
                if payload.auto_create_rule:
                    database.save_post_rule({
                        "post_id": r_post_id,
                        "post_name": f"{r_name} - Шинэ видео ({datetime.now().strftime('%m/%d %H:%M')})",
                        "keywords": "үргэлжлэл,хэд,үнэ,үзэх,линк,хаана,кино,сонирхож,байна,багц,qpay",
                        "public_reply_template": pub_reply,
                        "private_reply_template": priv_reply,
                        "use_ai": 1,
                        "is_active": 1
                    })
                r_bc = None
                if use_broadcast:
                    r_bc = await _auto_broadcast_for_page(
                        page_id=r_pid,
                        page_name=r_name,
                        access_token=r_tok,
                        post_id=r_post_id,
                        post_url=r_post_url,
                        caption=final_message,
                        settings=settings
                    )
                results.append({
                    "success": True,
                    "page_id": r_pid,
                    "page_name": r_name,
                    "post_id": r_post_id,
                    "post_url": r_post_url,
                    "messenger_broadcast": r_bc
                })
            else:
                results.append({
                    "success": False,
                    "page_id": r_pid,
                    "page_name": r_name,
                    "error": err_msg or "Failed to replicate"
                })

    groups = database.get_facebook_groups()
    group_shares = facebook_service.build_group_share_links(primary_post_url, final_message, groups)
    total_bc_sent = sum((r.get("messenger_broadcast") or {}).get("sent_count", 0) for r in results)

    return {
        "status": "ok",
        "published_count": sum(1 for r in results if r.get("success")),
        "total_targets": len(results),
        "messenger_sent_total": total_bc_sent,
        "results": results,
        "first_post_url": primary_post_url,
        "group_shares": group_shares
    }


@app.get("/api/post-metrics/{post_id}")
@app.get("/post-metrics/{post_id}")
async def get_post_metrics_endpoint(post_id: str, page_id: Optional[str] = None):
    """
    Facebook Graph API-аас постын бодит үзэлт (views), лайк (likes),
    сэтгэгдэл (comments), видео төлвийг шууд татаж авах
    """
    all_pages = database.get_connected_pages()
    tok = None
    if page_id:
        p = next((x for x in all_pages if str(x["page_id"]) == str(page_id)), None)
        if p:
            tok = p["access_token"]
    if not tok:
        tok = all_pages[0]["access_token"]

    clean_post_id = post_id.split("_")[-1] if "_" in post_id else post_id

    async with httpx.AsyncClient(timeout=10.0) as client:
        try:
            url = f"https://graph.facebook.com/v21.0/{clean_post_id}"
            params = {
                "fields": "id,views,likes.summary(true),comments.summary(true),status",
                "access_token": tok
            }
            res = await client.get(url, params=params)
            if res.status_code == 200:
                data = res.json()
                views = data.get("views", 0)
                likes = data.get("likes", {}).get("summary", {}).get("total_count", 0)
                comments = data.get("comments", {}).get("summary", {}).get("total_count", 0)
                v_status = data.get("status", {}).get("video_status", "ready")
                return {
                    "success": True,
                    "post_id": clean_post_id,
                    "views": views,
                    "likes": likes,
                    "comments": comments,
                    "video_status": v_status
                }
            else:
                return {"success": False, "error": res.text, "views": 0, "likes": 0, "comments": 0}
        except Exception as e:
            return {"success": False, "error": str(e), "views": 0, "likes": 0, "comments": 0}


class ReCrosspostRequest(BaseModel):
    video_id: str
    target_page_ids: List[str]
    message: Optional[str] = ""
    boost_preset: Optional[str] = "standard"
    auto_create_rule: Optional[bool] = True
    is_ai_generated: Optional[bool] = True
    auto_broadcast_messenger: Optional[bool] = True

@app.post("/api/crosspost-existing")
@app.post("/crosspost-existing")
async def crosspost_existing_endpoint(payload: ReCrosspostRequest):
    """
    Өмнө нийтлэгдсэн бичлэгийг дахин татаж хуулахгүйгээр Facebook Crossposting API-аар
    сонгосон бусад хуудсуудад 0.5 секундэд шууд нийтлэх
    """
    all_pages = database.get_connected_pages()
    clean_vid_id = payload.video_id.split("_")[-1] if "_" in payload.video_id else payload.video_id

    msg = (payload.message or "").strip()
    if not msg:
        p_tok = all_pages[0]["access_token"]
        async with httpx.AsyncClient(timeout=10.0) as client:
            try:
                g_res = await client.get(f"https://graph.facebook.com/v21.0/{clean_vid_id}", params={"fields": "description", "access_token": p_tok})
                if g_res.status_code == 200:
                    msg = g_res.json().get("description", "")
            except Exception:
                pass
    if not msg:
        code = random.randint(11, 99)
        msg = (
            f"🎬✨ ШИНЭ КИНО бүрэн эхээрээ орлоо!\n"
            f"👇 БҮТЭН ҮЗЭХ БОЛ доор \"{code}\" гэж коммент бичээрэй (чатаар шууд очно ⚡)\n"
            f"🌐 Вэб: {database.WEB_SHORT_URL}\n"
            f"🤖 Android: {database.ANDROID_SHORT_URL}\n"
            f"🍎 iPhone: {database.IOS_SHORT_URL}\n"
            f"🔹 1 кино — 3,900₮ | Бүх 1000+ кино — 15,900₮ (QPay)"
        )

    target_ids = [str(x) for x in payload.target_page_ids]
    if "all" in target_ids:
        pages_to_post = all_pages
    else:
        pages_to_post = [p for p in all_pages if str(p["page_id"]) in target_ids]

    results = []
    settings = database.get_settings()
    pub_reply = settings.get("default_public_reply", "Сайн байна уу! Чатаар дэлгэрэнгүй мэдээлэл болон үзэх линк илгээлээ.")
    priv_reply = settings.get("default_private_reply", database.HUREE_PROMO_TEXT)

    # Whitelist pages on Meta before crossposting
    try:
        allow_payload = [{"page_id": str(p["page_id"]), "allow": True} for p in pages_to_post]
        async with httpx.AsyncClient(timeout=10.0) as client:
            for p in all_pages:
                wh_res = await client.post(
                    f"https://graph.facebook.com/v21.0/{clean_vid_id}",
                    data={
                        "allow_crossposting_for_pages": json.dumps(allow_payload),
                        "access_token": p["access_token"]
                    }
                )
                if wh_res.status_code == 200:
                    break
    except Exception as allow_err:
        print(f"[Allow Crossposting Warning]: {allow_err}")

    use_ai_label = True if payload.is_ai_generated is None else bool(payload.is_ai_generated)
    async with httpx.AsyncClient(timeout=30.0) as client:
        for p in pages_to_post:
            r_pid = str(p["page_id"])
            r_name = p["page_name"]
            r_tok = p["access_token"]

            try:
                cp_payload = {
                    "crossposted_video_id": clean_vid_id,
                    "description": msg,
                    "access_token": r_tok
                }
                if use_ai_label:
                    cp_payload["is_ai_generated"] = "true"
                cp_res = await client.post(
                    f"https://graph-video.facebook.com/v27.0/{r_pid}/videos",
                    data=cp_payload
                )
                if cp_res.status_code != 200 and use_ai_label and "is_ai_generated" in cp_res.text:
                    cp_payload.pop("is_ai_generated", None)
                    cp_res = await client.post(
                        f"https://graph-video.facebook.com/v21.0/{r_pid}/videos",
                        data=cp_payload
                    )
                cp_data = cp_res.json()
                if cp_res.status_code == 200 and ("id" in cp_data or "post_id" in cp_data):
                    r_post_id = str(cp_data.get("post_id") or cp_data.get("id"))
                    if use_ai_label:
                        await facebook_service.apply_ai_generated_label(r_post_id, r_pid, r_tok, True)
                    r_post_url = f"https://www.facebook.com/reel/{r_post_id}/"
                    database.save_published_post(
                        page_id=r_pid,
                        page_name=r_name,
                        post_id=r_post_id,
                        post_url=r_post_url,
                        message=msg,
                        media_type="video",
                        boost_command=payload.boost_preset or "standard"
                    )
                    if payload.auto_create_rule:
                        database.save_post_rule({
                            "post_id": r_post_id,
                            "post_name": f"{r_name} - Crosspost ({datetime.now().strftime('%m/%d %H:%M')})",
                            "keywords": "үргэлжлэл,хэд,үнэ,үзэх,линк,хаана,кино,сонирхож,байна,багц,qpay",
                            "public_reply_template": pub_reply,
                            "private_reply_template": priv_reply,
                            "use_ai": 1,
                            "is_active": 1
                        })
                    r_bc = None
                    if payload.auto_broadcast_messenger is None or payload.auto_broadcast_messenger:
                        r_bc = await _auto_broadcast_for_page(
                            page_id=r_pid,
                            page_name=r_name,
                            access_token=r_tok,
                            post_id=r_post_id,
                            post_url=r_post_url,
                            caption=msg,
                            settings=settings
                        )
                    results.append({"success": True, "page_name": r_name, "page_id": r_pid, "post_id": r_post_id, "post_url": r_post_url, "messenger_broadcast": r_bc})
                else:
                    raw_err = cp_data.get("error", {}).get("message", "Crosspost failed")
                    if "No permission due to music rights" in raw_err:
                        err_msg = "Meta дууны эрх илрүүлсэн тул зөвхөн Facebook сайт дээрээс Share хийж болно"
                    elif "No permission to reuse video" in raw_err:
                        err_msg = "Facebook видеог боловсруулж байна. Түр хүлээгээд 'Дахин нийтлэх' дарна уу"
                    else:
                        err_msg = raw_err
                    results.append({"success": False, "page_name": r_name, "page_id": r_pid, "error": err_msg})
            except Exception as e:
                results.append({"success": False, "page_name": r_name, "page_id": r_pid, "error": str(e)})

    return {
        "status": "ok",
        "published_count": sum(1 for r in results if r.get("success")),
        "total_targets": len(results),
        "results": results
    }

@app.get("/api/video-status/{video_id}")
@app.get("/video-status/{video_id}")
async def get_video_status_endpoint(video_id: str):
    """Facebook дээрх видеоны боловсруулалтын төлөв шалгах (ready / processing)"""
    clean_vid_id = video_id.split("_")[-1] if "_" in video_id else video_id
    all_pages = database.get_connected_pages()
    tok = all_pages[0]["access_token"]
    async with httpx.AsyncClient(timeout=10.0) as client:
        try:
            r = await client.get(
                f"https://graph.facebook.com/v21.0/{clean_vid_id}",
                params={"fields": "id,status,description", "access_token": tok}
            )
            if r.status_code == 200:
                d = r.json()
                st = d.get("status", {})
                video_status = st.get("video_status", "ready")
                return {
                    "success": True,
                    "video_id": clean_vid_id,
                    "video_status": video_status,
                    "is_ready": video_status == "ready",
                    "description": d.get("description", "")
                }
            else:
                return {
                    "success": False,
                    "video_id": clean_vid_id,
                    "video_status": "unknown",
                    "is_ready": False,
                    "error": r.json().get("error", {}).get("message", "Video not found")
                }
        except Exception as e:
            return {
                "success": False,
                "video_id": clean_vid_id,
                "video_status": "unknown",
                "is_ready": False,
                "error": str(e)
            }


@app.get("/api/published-posts")
@app.get("/published-posts")
async def get_published_posts_endpoint(limit: int = 50):
    """Сүүлд нийтлэгдсэн постуудын түүх авах"""
    return database.get_published_posts(limit)

@app.delete("/api/published-posts/{row_id}")
@app.delete("/published-posts/{row_id}")
async def delete_published_post_endpoint(row_id: int):
    database.delete_published_post(row_id)
    return {"status": "ok"}

@app.get("/api/groups")
@app.get("/groups")
async def get_groups_endpoint():
    """Холбогдсон зорилтот Facebook группүүдийг авах"""
    return database.get_facebook_groups()

class GroupCreateRequest(BaseModel):
    group_name: str
    group_url: str
    category: Optional[str] = "Кино & Сонирхогчид"

@app.post("/api/groups")
@app.post("/groups")
async def add_group_endpoint(payload: GroupCreateRequest):
    """Шинэ зорилтот Facebook групп нэмэх"""
    gid = database.save_facebook_group(payload.group_name, payload.group_url, payload.category or "Кино")
    return {"status": "ok", "id": gid}

@app.delete("/api/groups/{group_id}")
@app.delete("/groups/{group_id}")
async def delete_group_endpoint(group_id: int):
    database.delete_facebook_group(group_id)
    return {"status": "ok"}

class CaptionCraftRequest(BaseModel):
    movie_title: str
    genre: Optional[str] = "Драма, Кино"
    extra_details: Optional[str] = ""

@app.post("/api/ai-craft-caption")
@app.post("/ai-craft-caption")
async def ai_craft_caption_endpoint(payload: CaptionCraftRequest):
    """
    Gemini 3.5 AI-аар Facebook постын татах хүчтэй, үнэ & линктэй монгол текст үүсгэх
    """
    settings = database.get_settings()
    res = await ai_service.craft_post_caption(
        movie_title=payload.movie_title,
        genre=payload.genre or "Драма",
        extra_details=payload.extra_details or "",
        settings=settings
    )
    return res


# --- MANUAL & LOG ENDPOINTS FOR MESSENGER BROADCAST ---

@app.get("/api/page-posts")
@app.get("/page-posts")
async def get_live_page_posts(page_id: Optional[str] = None, limit: int = 12):
    """
    Сонгосон Facebook хуудас дээр одоо байгаа бодит пост болон видео/reels-үүдийг
    Graph API-аас шууд татаж, сонгоод Messenger-ээр илгээхэд бэлдэх.
    """
    all_pages = database.get_connected_pages()
    if page_id and page_id != "all":
        target_pages = [p for p in all_pages if str(p["page_id"]) == str(page_id)]
    else:
        target_pages = all_pages[:1] if all_pages else []

    items: List[Dict[str, Any]] = []
    seen_ids = set()

    async with httpx.AsyncClient(timeout=12.0) as client:
        for p in target_pages:
            pid = str(p["page_id"])
            pname = p["page_name"]
            tok = p["access_token"]

            # 1. Fetch Page Videos / Reels
            try:
                vres = await client.get(
                    f"https://graph.facebook.com/v21.0/{pid}/videos",
                    params={
                        "fields": "id,description,title,permalink_url,created_time,thumbnails",
                        "limit": limit,
                        "access_token": tok
                    }
                )
                if vres.status_code == 200:
                    for v in vres.json().get("data", []):
                        vid = str(v.get("id") or "")
                        if not vid or vid in seen_ids:
                            continue
                        seen_ids.add(vid)
                        plink = v.get("permalink_url") or f"https://www.facebook.com/reel/{vid}/"
                        if plink.startswith("/"):
                            plink = f"https://www.facebook.com{plink}"
                        thumbs = v.get("thumbnails", {}).get("data", [])
                        thumb = thumbs[0].get("uri", "") if thumbs else ""
                        items.append({
                            "id": vid,
                            "page_id": pid,
                            "page_name": pname,
                            "media_type": "video",
                            "message": (v.get("description") or v.get("title") or "").strip(),
                            "post_url": plink,
                            "thumbnail": thumb,
                            "created_time": v.get("created_time", "")
                        })
            except Exception as e:
                print(f"[get_live_page_posts videos error] {pname}: {e}")

            # 2. Fetch Page Feed Posts
            try:
                pres = await client.get(
                    f"https://graph.facebook.com/v21.0/{pid}/posts",
                    params={
                        "fields": "id,message,permalink_url,created_time,full_picture",
                        "limit": limit,
                        "access_token": tok
                    }
                )
                if pres.status_code == 200:
                    for post in pres.json().get("data", []):
                        post_id = str(post.get("id") or "")
                        short_id = post_id.split("_")[-1] if "_" in post_id else post_id
                        if not post_id or post_id in seen_ids or short_id in seen_ids:
                            continue
                        seen_ids.add(post_id)
                        seen_ids.add(short_id)
                        plink = post.get("permalink_url") or f"https://www.facebook.com/{post_id}"
                        items.append({
                            "id": post_id,
                            "page_id": pid,
                            "page_name": pname,
                            "media_type": "post",
                            "message": (post.get("message") or "").strip(),
                            "post_url": plink,
                            "thumbnail": post.get("full_picture") or "",
                            "created_time": post.get("created_time", "")
                        })
            except Exception as e:
                print(f"[get_live_page_posts posts error] {pname}: {e}")

    items.sort(key=lambda x: x.get("created_time", ""), reverse=True)
    return {"status": "ok", "count": len(items), "posts": items[:limit * 2]}


class BroadcastPostRequest(BaseModel):
    page_ids: List[str] = ["all"]
    post_url: str
    caption: Optional[str] = ""
    post_id: Optional[str] = ""

@app.post("/api/broadcast-post")
@app.post("/broadcast-post")
async def broadcast_post_endpoint(payload: BroadcastPostRequest):
    """
    Өмнө нь мессеж бичиж байсан хэрэглэгчид рүү дурын пост/видео линкийг
    Messenger-ээр шууд түгээх.
    """
    settings = database.get_settings()
    all_pages = database.get_connected_pages()
    if "all" in payload.page_ids or len(payload.page_ids) == 0:
        target_pages = all_pages
    else:
        tids = [str(x) for x in payload.page_ids]
        target_pages = [p for p in all_pages if str(p["page_id"]) in tids]

    results = []
    for p in target_pages:
        r = await _auto_broadcast_for_page(
            page_id=str(p["page_id"]),
            page_name=p["page_name"],
            access_token=p["access_token"],
            post_id=payload.post_id or "",
            post_url=payload.post_url,
            caption=payload.caption or "",
            settings=settings
        )
        results.append(r)

    return {
        "status": "ok",
        "total_sent": sum(r.get("sent_count", 0) for r in results),
        "total_targets": sum(r.get("total_targets", 0) for r in results),
        "total_skipped_24h": sum(r.get("skipped_window_count", 0) for r in results),
        "results": results
    }

@app.get("/api/broadcast-logs")
@app.get("/broadcast-logs")
async def get_broadcast_logs_endpoint(limit: int = 30):
    return database.get_broadcast_logs(limit)


@app.post("/api/setup-messenger-menu")
@app.get("/api/setup-messenger-menu")
@app.post("/setup-messenger-menu")
@app.get("/setup-messenger-menu")
async def setup_messenger_menu_endpoint(page_id: Optional[str] = None):
    """
    Бүх холбогдсон Facebook Page-үүдийн Messenger чатын эхэнд харагдах
    '📱 Апп татах заавар' Ice Breaker товч, Persistent Menu болон
    messaging_postbacks webhook-ийг нэг дор идэвхжүүлэх.
    """
    settings = database.get_settings()
    web_link = settings.get("web_short_url", database.WEB_SHORT_URL)
    all_pages = database.get_connected_pages()
    if page_id and page_id != "all":
        target_pages = [p for p in all_pages if str(p["page_id"]) == str(page_id)]
    else:
        target_pages = all_pages

    results = []
    for p in target_pages:
        res = await facebook_service.setup_messenger_profile(
            page_id=str(p["page_id"]),
            page_name=p["page_name"],
            access_token=p["access_token"],
            web_link=web_link
        )
        results.append(res)

    return {
        "status": "ok",
        "total_pages": len(results),
        "success_count": sum(1 for r in results if r.get("success")),
        "app_guide_video_url": settings.get("app_guide_video_url", database.APP_GUIDE_VIDEO_SHARE_URL),
        "results": results
    }


