import hmac
import hashlib
import urllib.parse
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
    """
    if not access_token:
        print(f"[Error] Access token байхгүй байна.")
        return {"error": "Missing access token"}

    url = f"{GRAPH_API_URL}/me/messages"
    params = {"access_token": access_token}
    payload = {
        "recipient": {"comment_id": comment_id},
        "message": {"text": message}
    }

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(url, params=params, json=payload)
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


# --- MULTI-ACCOUNT OAUTH & ANY-PAGE CONNECTION HELPERS ---

OAUTH_SCOPES = [
    "pages_show_list",
    "pages_messaging",
    "pages_read_engagement",
    "pages_manage_metadata",
    "pages_read_user_content",
    "pages_manage_posts",
    "pages_manage_engagement",
]


def build_facebook_oauth_url(app_id: str, redirect_uri: str, state: str = "fb_connect") -> str:
    """Build Facebook Login OAuth URL allowing any authorized Facebook account to connect Pages."""
    params = {
        "client_id": app_id,
        "redirect_uri": redirect_uri,
        "scope": ",".join(OAUTH_SCOPES),
        "response_type": "code",
        "auth_type": "rerequest",
        "state": state,
    }
    return f"https://www.facebook.com/{GRAPH_API_AI_VERSION}/dialog/oauth?{urllib.parse.urlencode(params)}"


async def exchange_code_for_user_token(
    code: str,
    redirect_uri: str,
    app_id: str,
    app_secret: str,
) -> Dict[str, Any]:
    """Exchange OAuth authorization code for a User Access Token."""
    if not app_id or not app_secret:
        return {"success": False, "error": "FB_APP_ID эсвэл FB_APP_SECRET тохируулаагүй байна."}
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(
                f"{GRAPH_API_AI_URL}/oauth/access_token",
                params={
                    "client_id": app_id,
                    "redirect_uri": redirect_uri,
                    "client_secret": app_secret,
                    "code": code,
                },
            )
            data = resp.json()
            if resp.status_code == 200 and data.get("access_token"):
                return {"success": True, "access_token": data["access_token"], "raw": data}
            return {"success": False, "error": data.get("error", {}).get("message", str(data))}
    except Exception as e:
        return {"success": False, "error": str(e)}


async def exchange_for_long_lived_user_token(
    short_token: str,
    app_id: str,
    app_secret: str,
) -> Dict[str, Any]:
    """Convert short-lived User Token to Long-Lived User Token (~60 days) so /me/accounts returns Never-Expiring Page Tokens."""
    if not short_token or not app_id or not app_secret:
        return {"success": False, "access_token": short_token, "extended": False}
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(
                f"{GRAPH_API_AI_URL}/oauth/access_token",
                params={
                    "grant_type": "fb_exchange_token",
                    "client_id": app_id,
                    "client_secret": app_secret,
                    "fb_exchange_token": short_token,
                },
            )
            data = resp.json()
            if resp.status_code == 200 and data.get("access_token"):
                return {"success": True, "access_token": data["access_token"], "extended": True, "raw": data}
            return {
                "success": False,
                "access_token": short_token,
                "extended": False,
                "error": data.get("error", {}).get("message", str(data)),
            }
    except Exception as e:
        return {"success": False, "access_token": short_token, "extended": False, "error": str(e)}


async def get_user_managed_pages(user_access_token: str) -> Dict[str, Any]:
    """Fetch all Facebook Pages managed by a User Access Token (returns Page Access Tokens)."""
    pages: List[Dict[str, Any]] = []
    next_url: Optional[str] = f"{GRAPH_API_AI_URL}/me/accounts"
    params: Optional[Dict[str, Any]] = {
        "fields": "id,name,access_token,category,tasks",
        "limit": 100,
        "access_token": user_access_token,
    }
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            while next_url:
                resp = await client.get(next_url, params=params)
                params = None  # Subsequent pagination URLs already contain query params
                data = resp.json()
                if resp.status_code != 200 or data.get("error"):
                    return {"success": False, "error": data.get("error", {}).get("message", str(data)), "pages": []}
                for item in data.get("data", []):
                    if item.get("id") and item.get("access_token"):
                        pages.append({
                            "page_id": str(item["id"]),
                            "page_name": str(item.get("name") or f"Page {item['id']}"),
                            "access_token": str(item["access_token"]),
                            "category": item.get("category", ""),
                        })
                next_url = data.get("paging", {}).get("next")
        return {"success": True, "pages": pages}
    except Exception as e:
        return {"success": False, "error": str(e), "pages": []}


async def inspect_token_and_resolve_pages(
    raw_token: str,
    app_id: str = "",
    app_secret: str = "",
) -> Dict[str, Any]:
    """
    Smart auto-detection for ANY Facebook account's token:
    - If raw_token is a User Access Token -> optionally extends to Long-Lived User Token, then resolves all managed Pages (Never-Expiring Page Tokens).
    - If raw_token is already a Page Access Token -> validates via /me and returns that single Page.
    """
    token = (raw_token or "").strip()
    if not token:
        return {"success": False, "error": "Access Token хоосон байна."}

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            me_resp = await client.get(
                f"{GRAPH_API_AI_URL}/me",
                params={"fields": "id,name,category", "access_token": token},
            )
            me_data = me_resp.json()
            if me_resp.status_code != 200 or me_data.get("error"):
                return {
                    "success": False,
                    "error": me_data.get("error", {}).get("message", "Токен хүчингүй эсвэл хугацаа дууссан байна."),
                }

            # A Page object has 'category' on /me; a User object does not. Also test /me/accounts.
            is_likely_page = bool(me_data.get("category"))
            if not is_likely_page:
                effective_user_token = token
                extended = False
                if app_id and app_secret:
                    ext = await exchange_for_long_lived_user_token(token, app_id, app_secret)
                    if ext.get("success") and ext.get("access_token"):
                        effective_user_token = ext["access_token"]
                        extended = True

                acc_res = await get_user_managed_pages(effective_user_token)
                if acc_res.get("success") and acc_res.get("pages"):
                    return {
                        "success": True,
                        "token_type": "user",
                        "extended_to_never_expiring": extended,
                        "account_name": me_data.get("name", ""),
                        "pages": acc_res["pages"],
                    }

            # Treat as Page Access Token
            return {
                "success": True,
                "token_type": "page",
                "extended_to_never_expiring": False,
                "account_name": me_data.get("name", ""),
                "pages": [{
                    "page_id": str(me_data["id"]),
                    "page_name": str(me_data.get("name") or f"Page {me_data['id']}"),
                    "access_token": token,
                    "category": me_data.get("category", ""),
                }],
            }
    except Exception as e:
        return {"success": False, "error": str(e)}


async def subscribe_page_to_webhook(
    page_id: str,
    page_access_token: str,
    fields: str = "feed,messages",
) -> Dict[str, Any]:
    """Subscribe a Facebook Page to the Meta App's Webhook fields (feed, messages)."""
    if not page_id or not page_access_token:
        return {"success": False, "error": "Missing page_id or access_token"}
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                f"{GRAPH_API_AI_URL}/{page_id}/subscribed_apps",
                data={
                    "subscribed_fields": fields,
                    "access_token": page_access_token,
                },
            )
            data = resp.json()
            if resp.status_code == 200 and data.get("success"):
                return {"success": True, "subscribed_fields": fields.split(","), "response": data}
            return {"success": False, "error": data.get("error", {}).get("message", str(data))}
    except Exception as e:
        return {"success": False, "error": str(e)}


async def check_page_health(page_id: str, page_access_token: str) -> Dict[str, Any]:
    """Verify a Page Access Token and check its subscribed webhook apps."""
    if not page_id or not page_access_token:
        return {"valid": False, "error": "Missing token"}
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            p_resp = await client.get(
                f"{GRAPH_API_AI_URL}/{page_id}",
                params={"fields": "id,name", "access_token": page_access_token},
            )
            p_data = p_resp.json()
            if p_resp.status_code != 200 or p_data.get("error"):
                return {
                    "valid": False,
                    "error": p_data.get("error", {}).get("message", "Token invalid"),
                }
            s_resp = await client.get(
                f"{GRAPH_API_AI_URL}/{page_id}/subscribed_apps",
                params={"access_token": page_access_token},
            )
            s_data = s_resp.json() if s_resp.status_code == 200 else {}
            return {
                "valid": True,
                "page_id": str(p_data.get("id", page_id)),
                "page_name": p_data.get("name", ""),
                "subscribed_apps": s_data.get("data", []),
            }
    except Exception as e:
        return {"valid": False, "error": str(e)}
