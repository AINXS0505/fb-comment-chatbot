import hmac
import hashlib
import asyncio
import urllib.parse
from datetime import datetime, timezone, timedelta
import httpx
from typing import Dict, Any, Optional, List

GRAPH_API_VERSION = "v21.0"
GRAPH_API_URL = f"https://graph.facebook.com/{GRAPH_API_VERSION}"
GRAPH_API_AI_VERSION = "v27.0"
GRAPH_API_AI_URL = f"https://graph.facebook.com/{GRAPH_API_AI_VERSION}"

def verify_signature(raw_body: bytes, signature_header: str, app_secret: str) -> bool:
    """
    Facebook Webhook-оос ирсэн хүсэлтийн X-Hub-Signature-256-г шалгах
    """
    if not app_secret or not signature_header:
        return True

    try:
        if not signature_header.startswith("sha256="):
            return False
        received_hash = signature_header.split("sha256=")[1]
        expected_hash = hmac.new(
            app_secret.encode('utf-8'),
            msg=raw_body,
            digestmod=hashlib.sha256
        ).hexdigest()

        return hmac.compare_digest(received_hash, expected_hash)
    except Exception as e:
        print(f"Signature verification error: {e}")
        return False

async def send_public_comment_reply(comment_id: str, message: str, access_token: str) -> Dict[str, Any]:
    """
    Постын коммент доор нийтэд харагдах хариулт үлдээх
    POST /{comment-id}/comments
    """
    if not access_token:
        print(f"[Error] Access token байхгүй байна.")
        return {"error": "Missing access token"}

    url = f"{GRAPH_API_URL}/{comment_id}/comments"
    params = {"access_token": access_token}
    data = {"message": message}

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(url, params=params, data=data)
            res_data = resp.json()
            print(f"[Public Reply] Status: {resp.status_code}, CommentID: {comment_id}, Response: {res_data}")
            return res_data
    except Exception as e:
        print(f"[Public Reply Exception]: {e}")
        return {"error": str(e)}

async def send_private_messenger_reply(comment_id: str, message: str, access_token: str) -> Dict[str, Any]:
    """
    Хэрэглэгчийн Messenger чат руу Private Reply илгээх
    POST /me/messages
    Quick Reply товч хавсаргаснаар хэрэглэгч 1 дараад 24 цагийн чат цонхыг нээж,
    дараагийн шинэ видео/пост мэдэгдлийг авах боломжтой болно.
    """
    if not access_token:
        print(f"[Error] Access token байхгүй байна.")
        return {"error": "Missing access token"}

    url = f"{GRAPH_API_URL}/me/messages"
    params = {"access_token": access_token}
    payload = {
        "recipient": {"comment_id": comment_id},
        "message": {
            "text": message,
            "quick_replies": [
                {
                    "content_type": "text",
                    "title": "🔔 Шинэ кино мэдэгдэл авах",
                    "payload": "OPTIN_NEW_MOVIES"
                },
                {
                    "content_type": "text",
                    "title": "📱 Апп татах заавар",
                    "payload": "APP_INSTALL_HELP"
                }
            ]
        }
    }

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(url, params=params, json=payload)
            res_data = resp.json()
            # If Meta rejects quick_replies on a specific comment private reply, fallback to plain text
            if resp.status_code != 200 and "quick_replies" in str(res_data).lower():
                fallback_payload = {
                    "recipient": {"comment_id": comment_id},
                    "message": {"text": message}
                }
                resp = await client.post(url, params=params, json=fallback_payload)
                res_data = resp.json()
            print(f"[Private Reply] Status: {resp.status_code}, CommentID: {comment_id}, Response: {res_data}")
            return res_data
    except Exception as e:
        print(f"[Private Reply Exception]: {e}")
        return {"error": str(e)}

async def send_direct_chat_reply(recipient_id: str, message: str, access_token: str) -> Dict[str, Any]:
    """
    Хэрэглэгчийн Messenger чат руу шууд хариулах (Direct Messenger Reply)
    POST /me/messages
    """
    if not access_token:
        print(f"[Error] Access token байхгүй байна.")
        return {"error": "Missing access token"}

    url = f"{GRAPH_API_URL}/me/messages"
    params = {"access_token": access_token}
    payload = {
        "recipient": {"id": recipient_id},
        "message": {"text": message}
    }

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(url, params=params, json=payload)
            res_data = resp.json()
            print(f"[Direct Chat Reply] Status: {resp.status_code}, Recipient: {recipient_id}, Response: {res_data}")
            return res_data
    except Exception as e:
        print(f"[Direct Chat Reply Exception]: {e}")
        return {"error": str(e)}

# --- NEW MULTI-PAGE PUBLISHING & DISTRIBUTION LOGIC ---

async def apply_ai_generated_label(
    post_or_video_id: str,
    page_id: str,
    access_token: str,
    is_ai_generated: bool = True
) -> Dict[str, Any]:
    """
    Meta Graph API v27.0 ашиглан Facebook видео/постод 'AI info / Made with AI'
    (is_ai_generated=true) тэмдэглэгээг идэвхжүүлэх.
    """
    if not access_token or not post_or_video_id or not is_ai_generated:
        return {"success": False, "skipped": True}

    candidate_ids = [str(post_or_video_id)]
    if page_id and "_" not in str(post_or_video_id):
        candidate_ids.append(f"{page_id}_{post_or_video_id}")

    last_resp = {}
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            # First check if video node exposes a linked post_id
            try:
                info_res = await client.get(
                    f"{GRAPH_API_AI_URL}/{post_or_video_id}",
                    params={"fields": "id,post_id", "access_token": access_token}
                )
                if info_res.status_code == 200:
                    linked_post_id = info_res.json().get("post_id")
                    if linked_post_id and str(linked_post_id) not in candidate_ids:
                        candidate_ids.insert(0, str(linked_post_id))
            except Exception:
                pass

            for cid in candidate_ids:
                try:
                    resp = await client.post(
                        f"{GRAPH_API_AI_URL}/{cid}",
                        data={
                            "is_ai_generated": "true",
                            "access_token": access_token
                        }
                    )
                    data = resp.json()
                    last_resp = data
                    if resp.status_code == 200 and not data.get("error"):
                        print(f"[AI Label Applied] Target: {cid}, Response: {data}")
                        return {"success": True, "target_id": cid, "response": data}
                except Exception as inner_e:
                    last_resp = {"error": str(inner_e)}
    except Exception as e:
        print(f"[AI Label Exception] {post_or_video_id}: {e}")
        return {"success": False, "error": str(e)}

    print(f"[AI Label Notice] Target: {post_or_video_id}, LastResp: {last_resp}")
    return {"success": False, "response": last_resp}


async def publish_post_to_page(
    page_id: str,
    access_token: str,
    message: str,
    media_type: str = "text",
    media_url: Optional[str] = None,
    link_url: Optional[str] = None,
    is_ai_generated: bool = True
) -> Dict[str, Any]:
    """
    Facebook Page дээр зураг/постер, видео, эсвэл текст пост нийтлэх.
    - Image: POST /{page_id}/photos (url, caption)
    - Video: POST /{page_id}/videos (file_url, description, is_ai_generated)
    - Text/Link: POST /{page_id}/feed (message, link)
    """
    if not access_token:
        return {"success": False, "error": f"Page {page_id} access token missing"}

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            if media_type == "image" and media_url:
                url = f"{GRAPH_API_URL}/{page_id}/photos"
                payload = {
                    "url": media_url,
                    "caption": message,
                    "access_token": access_token
                }
                resp = await client.post(url, data=payload)
            elif media_type == "video" and media_url:
                url = f"{GRAPH_API_AI_URL}/{page_id}/videos"
                payload = {
                    "file_url": media_url,
                    "description": message,
                    "access_token": access_token
                }
                if is_ai_generated:
                    payload["is_ai_generated"] = "true"
                resp = await client.post(url, data=payload)
                if resp.status_code != 200 and is_ai_generated and "is_ai_generated" in resp.text:
                    payload.pop("is_ai_generated", None)
                    resp = await client.post(f"{GRAPH_API_URL}/{page_id}/videos", data=payload)
            else:
                url = f"{GRAPH_API_URL}/{page_id}/feed"
                payload = {
                    "message": message,
                    "access_token": access_token
                }
                if link_url:
                    payload["link"] = link_url
                resp = await client.post(url, data=payload)

            data = resp.json()
            if resp.status_code == 200 and ("id" in data or "post_id" in data):
                raw_post_id = data.get("post_id") or data.get("id")
                clean_post_id = str(raw_post_id)
                ai_label_result = None
                if media_type == "video" and is_ai_generated:
                    ai_label_result = await apply_ai_generated_label(clean_post_id, page_id, access_token, True)
                if media_type == "video":
                    post_url = f"https://www.facebook.com/reel/{clean_post_id}/"
                elif media_type == "image":
                    post_url = f"https://www.facebook.com/photo.php?fbid={clean_post_id}" if "_" not in clean_post_id else f"https://www.facebook.com/{clean_post_id}"
                else:
                    post_url = f"https://www.facebook.com/{clean_post_id}" if "_" in clean_post_id else f"https://www.facebook.com/{page_id}/posts/{clean_post_id}"

                return {
                    "success": True,
                    "page_id": page_id,
                    "post_id": clean_post_id,
                    "post_url": post_url,
                    "is_ai_generated": bool(is_ai_generated and media_type == "video"),
                    "ai_label_result": ai_label_result,
                    "raw_response": data
                }
            else:
                err_msg = data.get("error", {}).get("message", str(data))
                print(f"[Publish Error] Page {page_id}: {err_msg}")
                return {
                    "success": False,
                    "page_id": page_id,
                    "error": err_msg,
                    "status_code": resp.status_code
                }
    except Exception as e:
        print(f"[Publish Exception] Page {page_id}: {e}")
        return {"success": False, "page_id": page_id, "error": str(e)}

async def delete_facebook_post(post_id: str, access_token: str) -> Dict[str, Any]:
    """
    Нийтлэгдсэн постыг устгах
    DELETE /{post_id}
    """
    if not access_token:
        return {"success": False, "error": "Missing token"}
    url = f"{GRAPH_API_URL}/{post_id}"
    params = {"access_token": access_token}
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.delete(url, params=params)
            return resp.json()
    except Exception as e:
        return {"success": False, "error": str(e)}

async def post_to_facebook_group(group_id: str, access_token: str, message: str, link_url: Optional[str] = None) -> Dict[str, Any]:
    """
    Facebook Group рүү Graph API-аар пост нийтлэх (Хэрэв тухайн группт апп холбогдсон эсвэл эрх олгогдсон бол)
    POST /{group_id}/feed
    """
    if not access_token:
        return {"success": False, "error": "Missing token"}
    url = f"{GRAPH_API_URL}/{group_id}/feed"
    payload = {
        "message": message,
        "access_token": access_token
    }
    if link_url:
        payload["link"] = link_url
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(url, data=payload)
            data = resp.json()
            if resp.status_code == 200 and "id" in data:
                return {"success": True, "post_id": data["id"]}
            return {"success": False, "error": data.get("error", {}).get("message", str(data))}
    except Exception as e:
        return {"success": False, "error": str(e)}

def build_group_share_links(post_url: str, caption: str, groups: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Смарт 1-товшилтын групп хуваалцах линкүүд үүсгэх
    """
    encoded_url = urllib.parse.quote(post_url)
    encoded_quote = urllib.parse.quote(caption[:300] if caption else "")
    general_share_url = f"https://www.facebook.com/sharer/sharer.php?u={encoded_url}&quote={encoded_quote}"

    results = []
    for g in groups:
        gid_or_url = g.get("group_url") or g.get("group_id") or ""
        group_web_url = gid_or_url if gid_or_url.startswith("http") else f"https://www.facebook.com/groups/{gid_or_url}"
        results.append({
            "id": g.get("id"),
            "name": g.get("group_name", "Facebook Group"),
            "group_url": group_web_url,
            "direct_share_url": general_share_url,
            "category": g.get("category", "Кино / Драма")
        })
    return results


# --- AUTO-BROADCAST NEW POST / VIDEO TO PAST MESSENGER CHAT USERS ---

async def fetch_page_messenger_users(
    page_id: str,
    access_token: str,
    limit: int = 50,
    only_within_24h: bool = True
) -> List[Dict[str, Any]]:
    """
    Facebook Graph API-аас тухайн хуудас руу өмнө нь мессеж бичиж байсан
    хэрэглэгчдийн (PSID) жагсаалтыг шууд татаж авах.
    Meta-ийн 24 цагийн бодлогын дагуу сүүлийн 24 цагт харилцсан хэрэглэгчдийг эхэнд эрэмбэлнэ.
    """
    if not access_token or not page_id:
        return []

    url = f"{GRAPH_API_URL}/{page_id}/conversations"
    params = {
        "fields": "participants,updated_time",
        "limit": min(limit, 100),
        "access_token": access_token
    }
    users: List[Dict[str, Any]] = []
    seen = set()
    now_utc = datetime.now(timezone.utc)
    cutoff_24h = now_utc - timedelta(hours=24)

    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.get(url, params=params)
            if resp.status_code != 200:
                print(f"[Fetch Conversations Warning] Page {page_id}: {resp.status_code} - {resp.text[:200]}")
                return []
            data = resp.json().get("data", [])
            for conv in data:
                updated_str = conv.get("updated_time", "")
                within_24h = True
                if updated_str:
                    try:
                        # Meta format: 2026-12-06T18:10:00+0000
                        norm = updated_str.replace("+0000", "+00:00")
                        dt = datetime.fromisoformat(norm)
                        if dt.tzinfo is None:
                            dt = dt.replace(tzinfo=timezone.utc)
                        within_24h = dt >= cutoff_24h
                    except Exception:
                        within_24h = True

                if only_within_24h and not within_24h:
                    continue

                participants = conv.get("participants", {}).get("data", [])
                for part in participants:
                    pid = str(part.get("id") or "")
                    if not pid or pid == str(page_id) or pid in seen:
                        continue
                    seen.add(pid)
                    users.append({
                        "psid": pid,
                        "name": part.get("name", "Хэрэглэгч"),
                        "updated_time": updated_str,
                        "within_24h": within_24h
                    })
    except Exception as e:
        print(f"[Fetch Conversations Exception] Page {page_id}: {e}")

    return users


async def broadcast_new_post_to_messenger(
    page_id: str,
    page_name: str,
    access_token: str,
    post_url: str,
    caption: str,
    extra_psids: Optional[List[str]] = None,
    max_recipients: int = 100,
    web_link: str = "https://huree.site",
    android_link: str = "https://play.google.com/store/apps/details?id=mn.khuree.mobile",
    ios_link: str = "https://apps.apple.com/app/id6832608366"
) -> Dict[str, Any]:
    """
    Шинэ пост / видео нийтлэгдмэгц тухайн хуудас руу өмнө нь мессеж бичиж байсан
    (24 цагийн цонхонд идэвхтэй) хэрэглэгчид рүү шинэ видео/постын линкийг
    Messenger-ээр автоматаар илгээх.
    """
    if not access_token or not page_id:
        return {"page_id": page_id, "page_name": page_name, "total_targets": 0, "sent_count": 0, "failed_count": 0}

    # 1. Meta Conversations API-аас сүүлийн 24 цагийн хэрэглэгчдийг татах
    live_users = await fetch_page_messenger_users(page_id, access_token, limit=max_recipients, only_within_24h=True)
    target_psids: List[str] = []
    seen = set()

    for u in live_users:
        psid = str(u["psid"])
        if psid and psid != str(page_id) and psid not in seen:
            seen.add(psid)
            target_psids.append(psid)

    # 2. Дотоод DB дээр бүртгэгдсэн мессеж бичсэн хэрэглэгчдийг нэмэх
    if extra_psids:
        for psid in extra_psids:
            s_psid = str(psid or "").strip()
            if s_psid and s_psid != str(page_id) and s_psid not in seen:
                seen.add(s_psid)
                target_psids.append(s_psid)

    target_psids = target_psids[:max_recipients]
    if not target_psids:
        return {
            "page_id": page_id,
            "page_name": page_name,
            "total_targets": 0,
            "sent_count": 0,
            "skipped_window_count": 0,
            "failed_count": 0
        }

    # 3. Богино, ойлгомжтой шинэ видео/пост мэдэгдлийн зурвас бэлтгэх
    first_line = ""
    for line in (caption or "").splitlines():
        clean = line.strip()
        if clean:
            first_line = clean[:140]
            break
    if not first_line:
        first_line = "Шинэ кино / видео дөнгөж сая орлоо!"

    broadcast_msg = (
        f"🔥 ШИНЭ ВИДЕО ОРЛОО!\n\n"
        f"{first_line}\n\n"
        f"▶️ Шууд үзэх (Facebook): {post_url}\n\n"
        f"🎬 Бүтэн эхээр нь үзэх:\n"
        f"🌐 Вэб: {web_link}\n"
        f"🤖 Android: {android_link}\n"
        f"🍎 iPhone: {ios_link}\n"
        f"🔹 1 кино — 3,900₮ | Бүх 1000+ кино — 15,900₮ (QPay)"
    )

    sem = asyncio.Semaphore(8)
    sent_count = 0
    skipped_window_count = 0
    failed_count = 0
    sample_error = ""
    send_url = f"{GRAPH_API_URL}/me/messages"

    async def _send_one(client: httpx.AsyncClient, psid: str):
        nonlocal sent_count, skipped_window_count, failed_count, sample_error
        async with sem:
            try:
                resp = await client.post(
                    send_url,
                    params={"access_token": access_token},
                    json={
                        "messaging_type": "UPDATE",
                        "recipient": {"id": psid},
                        "message": {"text": broadcast_msg}
                    }
                )
                data = resp.json()
                if resp.status_code == 200 and not data.get("error"):
                    sent_count += 1
                else:
                    err = data.get("error", {})
                    err_code = err.get("code")
                    err_sub = err.get("error_subcode")
                    err_msg = err.get("message", "")
                    if not sample_error and err_msg:
                        sample_error = f"[{err_code}/{err_sub}] {err_msg}"
                    if err_code == 10 or err_sub in (2018278, 2018108):
                        skipped_window_count += 1
                    else:
                        failed_count += 1
            except Exception as e:
                if not sample_error:
                    sample_error = str(e)
                failed_count += 1

    async with httpx.AsyncClient(timeout=8.0) as client:
        await asyncio.gather(*[_send_one(client, psid) for psid in target_psids])

    print(
        f"[Messenger Broadcast] Page: {page_name} ({page_id}) | "
        f"Targets: {len(target_psids)} | Sent: {sent_count} | 24hSkip: {skipped_window_count} | Failed: {failed_count}"
    )

    return {
        "page_id": page_id,
        "page_name": page_name,
        "total_targets": len(target_psids),
        "sent_count": sent_count,
        "skipped_window_count": skipped_window_count,
        "failed_count": failed_count,
        "sample_error": sample_error
    }
