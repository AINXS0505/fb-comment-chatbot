import re
import json
import random
import httpx
from typing import Dict, Any, Optional

MONGOLIAN_PHONE_REGEX = re.compile(r'(?:\+?976[\s-]?)?(?:[89][0-9]{7}|7[0-9]{7})')

WEB_SHORT_URL = "https://huree.site"
ANDROID_SHORT_URL = "https://play.google.com/store/apps/details?id=mn.khuree.mobile"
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


def _get_short_links(settings: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    s = settings or {}
    return {
        "web": (s.get("web_short_url") or WEB_SHORT_URL).strip(),
        "android": (s.get("android_short_url") or ANDROID_SHORT_URL).strip(),
        "ios": (s.get("ios_short_url") or IOS_SHORT_URL).strip(),
    }


def _links_block(links: Dict[str, str]) -> str:
    return (
        f"🌐 Вэб: {links['web']}\n"
        f"🤖 Android апп: {links['android']}\n"
        f"🍎 iPhone апп: {links['ios']}"
    )


def extract_phone_number(text: str) -> Optional[str]:
    """Монгол утасны дугаарыг (8 оронтой) коммент дотроос илрүүлэх"""
    if not text:
        return None
    cleaned = re.sub(r'(\d)[\s-](\d)', r'\1\2', text)
    matches = MONGOLIAN_PHONE_REGEX.findall(cleaned)
    if matches:
        num = matches[0].replace('+976', '').replace('-', '').strip()
        if len(num) == 8:
            return num
    return None


async def analyze_and_generate_replies(
    comment_text: str,
    sender_name: str,
    post_name: str,
    settings: Dict[str, str],
    custom_public_template: str = "",
    custom_private_template: str = ""
) -> Dict[str, Any]:
    """
    Gemini API ашиглан:
    1. Sentiment & Intent
    2. Утасны дугаар
    3. Богино, ойлгомжтой нийтийн коммент хариу
    4. Хэрэглэгчийг апп/сайт руу ороод киногоо үзэх хүртэл нь чиглүүлэх богино, ойлгомжтой чат хариу
    """
    extracted_phone = extract_phone_number(comment_text)
    api_key = settings.get("gemini_api_key", "").strip()
    model_name = settings.get("gemini_model", "gemini-3.8-flash")
    links = _get_short_links(settings)

    # If no API key provided, use direct guided rule-based response
    if not api_key:
        return fallback_rule_based_response(
            comment_text, sender_name, extracted_phone,
            custom_public_template or settings.get("default_public_reply", HUREE_COMMENT_REPLY),
            custom_private_template or settings.get("default_private_reply", HUREE_PROMO_TEXT),
            links=links
        )

    prompt = f"""
Та кино сонирхогчдод зориулсан 'Хүрээ Кино' ({links['web']}), 'Nice Drama Ai', 'WOW Mini Drama' хуудсуудын найрсаг онлайн туслах юм.
Хэрэглэгчийн коммент эсвэл Messenger чатын зурвасыг шинжилж, тухайн хүн яг одоо сайт/апп руу ороод киногоо үзэх хүртэл нь БОГИНО, ОЙЛГОМЖТОЙ, НУРШУУ БИШ хариу бичнэ үү.

[ХЭРЭГЛЭГЧИЙН НЭР]: {sender_name}
[КОММЕНТ / ЗУРВАС]: "{comment_text}"

[АЛБАН ЁСНЫ БОГИНО ХОЛБООСУУД — ЯГ ЭНЭ ХЭВЭЭР АШИГЛА]:
- Вэбсайт: {links['web']}
- Android апп: {links['android']}
- iPhone (iOS) апп: {links['ios']}

[ҮНДСЭН МЭДЭЭЛЭЛ]:
- 1,000+ Монгол дуу оруулалттай шилдэг кино, mini drama бэлэн (өдөр бүр шинэ кино нэмэгдэнэ).
- Үнэ: 1 кино — 3,900₮ | Бүх 1000+ кино (VIP багц) — 15,900₮.
- Төлбөр: Бүх банкны QPay-ээр төлөөд 1 секундэд үзэх эрх шууд нээгдэнэ.
- Үзэх 3 алхам: 1) Вэб эсвэл Апп-аар орох -> 2) Бүртгүүлээд киногоо сонгох -> 3) QPay-ээр төлөөд шууд үзэх.

[ХАТУУ ДҮРЭМ]:
1. Хэрэв хэрэглэгч 2 оронтой тоо (ж: "22", "45", "88") эсвэл "үзэх", "линк", "бүтэн" гэж бичвэл:
   - public_reply: "Сайн байна уу {sender_name}! Бүтэн үзэх линк болон апп татах холбоосыг чатаар тань шууд илгээлээ 🍿✨" маягийн 1 богино өгүүлбэр.
   - private_reply: 3 алхамт богино заавар + Вэб/Android/iPhone богино линк + Үнэ (3,900₮ / 15,900₮) + "Гацсан зүйл байвал энд бичээрэй, тусалъя!".
2. Хэрэв хэрэглэгч апп асуувал (Android/iPhone/татах): яг тохирох апп линк болон суулгах товч заавар өгнө (Android: Play Store-оос шууд татна, iPhone: App Store-оос шууд татна).
3. Хэрэв бүртгүүлэх, нэвтрэх, QPay төлөх эсвэл кино олох дээр асуувал: зөвхөн тэр алхмыг нь маш энгийн 2-3 мөрөөр тайлбарлаад, цааш үзэж чадсан эсэхийг нь асууна.
4. Урт, нуршуу тайлбар БҮҮ бич. Гар утсан дээр 3 секундэд уншаад шууд дараад ордог БОГИНО, ЦЭГЦТЭЙ, ОЙЛГОМЖТОЙ байх ёстой.
5. ЗӨВХӨН дээрх богино линкүүдийг ашиглана (урт Google Drive эсвэл урт Apple линк БҮҮ бич).

Та доорх JSON бүтцээр ЗӨВХӨН цэвэр JSON буцаана (markdown кодын тэмдэглэгээгүй):
{{
  "sentiment": "positive" эсвэл "neutral" эсвэл "question" эсвэл "negative",
  "intent": "movie_code" эсвэл "app_download" эсвэл "movie_count" эсвэл "price_inquiry" эсвэл "movie_link" эсвэл "support_help" эсвэл "general_inquiry",
  "phone": "8 оронтой утасны дугаар эсвэл хоосон",
  "public_reply": "1 богино эелдэг өгүүлбэр (нийтийн коммент хариу)",
  "private_reply": "Богино, ойлгомжтой, кино үзэх хүртэл чиглүүлэх чатын хариу"
}}
"""

    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}"
            payload = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {
                    "temperature": 0.2,
                    "responseMimeType": "application/json"
                }
            }
            resp = await client.post(url, json=payload)
            if resp.status_code == 200:
                data = resp.json()
                text_content = data["candidates"][0]["content"]["parts"][0]["text"].strip()
                if text_content.startswith("```json"):
                    text_content = text_content[7:]
                if text_content.endswith("```"):
                    text_content = text_content[:-3]

                result = json.loads(text_content.strip())
                if extracted_phone and not result.get("phone"):
                    result["phone"] = extracted_phone

                return {
                    "sentiment": result.get("sentiment", "neutral"),
                    "intent": result.get("intent", "movie_link"),
                    "phone": result.get("phone") or extracted_phone,
                    "public_reply": result.get("public_reply") or HUREE_COMMENT_REPLY,
                    "private_reply": result.get("private_reply") or HUREE_PROMO_TEXT
                }
            else:
                print(f"Gemini API error: {resp.status_code} - {resp.text}")
    except Exception as e:
        print(f"AI Generation exception: {e}")

    # Fallback
    return fallback_rule_based_response(
        comment_text, sender_name, extracted_phone,
        custom_public_template or settings.get("default_public_reply", HUREE_COMMENT_REPLY),
        custom_private_template or settings.get("default_private_reply", HUREE_PROMO_TEXT),
        links=links
    )


def fallback_rule_based_response(
    comment_text: str,
    sender_name: str,
    phone: Optional[str],
    public_template: str,
    private_template: str,
    links: Optional[Dict[str, str]] = None
) -> Dict[str, Any]:
    txt = (comment_text or "").lower().strip()
    l = links or _get_short_links()
    l_block = _links_block(l)

    # 0. 2 оронтой код (ж: 22, 47) эсвэл шууд үзэх коммент
    if re.fullmatch(r'\d{1,3}', txt):
        return {
            "sentiment": "positive",
            "intent": "movie_code",
            "phone": phone,
            "public_reply": f"Сайн байна уу {sender_name}! Бүтэн үзэх линк болон апп татах холбоосыг чатаар тань шууд илгээлээ 🍿✨",
            "private_reply": (
                f"Сайн байна уу {sender_name}! 🎬 Бүтэн үзэх холбоос энд байна:\n\n"
                f"{l_block}\n\n"
                "👉 Ороод бүртгүүлэн QPay-ээр төлөөд 1 секундэд шууд үзнэ:\n"
                "🔹 1 кино — 3,900₮ | 🔹 Бүх 1000+ кино — 15,900₮\n\n"
                "Орох эсвэл төлөх дээр гацвал шууд бичээрэй, тусалъя! ✨"
            )
        }

    # 1. Апп татах, Android / iPhone асуусан бол
    if any(w in txt for w in ["апп", "app", "android", "андроид", "iphone", "айфон", "ios", "apple", "татах", "суулгах"]):
        return {
            "sentiment": "question",
            "intent": "app_download",
            "phone": phone,
            "public_reply": f"Сайн байна уу {sender_name}! Android болон iPhone апп татах видео заавар болон холбоосыг чатаар тань шууд илгээлээ 📱✨",
            "private_reply": (
                f"Сайн байна уу {sender_name}! 📱 Апп татах видео заавар болон холбоосууд:\n\n"
                "🎬 Видео заавар: https://www.facebook.com/share/r/1A2Mxdbup7/\n\n"
                f"🤖 Android: {l['android']} (Play Store-оос шууд татна)\n"
                f"🍎 iPhone: {l['ios']} (App Store-оос шууд татна)\n"
                f"🌐 Эсвэл вэбээр шууд үзэх: {l['web']}\n\n"
                "🔹 1 кино — 3,900₮ | 🔹 Бүх кино (VIP) — 15,900₮ (QPay)\n"
                "Татаж суулгахад асуудал гарвал шууд бичээрэй! ✨"
            )
        }

    # 2. Бүртгүүлэх / QPay / гацсан асуулт
    if any(w in txt for w in ["бүртгүүл", "нэвтр", "qpay", "болохгүй", "алдаа", "гац", "төлсөн", "нээгдэхгүй", "яаж төлөх"]):
        return {
            "sentiment": "question",
            "intent": "support_help",
            "phone": phone,
            "public_reply": f"Сайн байна уу {sender_name}! Шууд туслах зааврыг чатаар илгээлээ, чатаа шалгаарай ✨",
            "private_reply": (
                f"Сайн байна уу {sender_name}! Шууд үзэхэд тусалъя 👇\n\n"
                f"1️⃣ {l['web']} эсвэл апп руу орно\n"
                "2️⃣ Утасны дугаар / и-мэйлээр бүртгүүлж нэвтэрнэ\n"
                "3️⃣ Киногоо сонгоод QPay QR-аар төлөхөд 1 секундэд автоматаар нээгдэнэ\n\n"
                f"🤖 Android: {l['android']}\n"
                f"🍎 iPhone: {l['ios']}\n\n"
                "Яг аль алхам дээр гацсан бэ? Бичээд илгээгээрэй, одоо шийдэж өгье! 🍿"
            )
        }

    # 3. Киноны тоо асуусан бол
    if any(w in txt for w in ["хэдэн кино", "heden kino", "тоо", "нийт кино", "хэдэн кинотой"]):
        return {
            "sentiment": "question",
            "intent": "movie_count",
            "phone": phone,
            "public_reply": f"Сайн байна уу {sender_name}! 1000+ Монгол хэлтэй кино бэлэн байгаа. Вэб болон апп линкийг чатаар илгээлээ 🍿",
            "private_reply": (
                f"Сайн байна уу {sender_name}! 🎬\n"
                "Манайд 1,000+ Монгол хэлтэй шилдэг кино, mini drama бэлэн (өдөр бүр шинэ кино нэмэгдэнэ).\n\n"
                f"{l_block}\n\n"
                "🔹 1 кино — 3,900₮ | 🔹 Бүх кино (VIP) — 15,900₮ (QPay шууд)\n"
                "Ороод үзэхэд тусламж хэрэгтэй бол бичээрэй! ✨"
            )
        }

    # 4. Үнэ асуусан бол
    if any(w in txt for w in ["үнэ", "хэд вэ", "hed we", "ямар үнэтэй", "төлбөр", "үнэтэй", "багц"]):
        return {
            "sentiment": "question",
            "intent": "price_inquiry",
            "phone": phone,
            "public_reply": f"Сайн байна уу {sender_name}! 1 кино — 3,900₮, бүх 1000+ кино — 15,900₮. Үзэх линк болон аппыг чатаар илгээлээ 🍿",
            "private_reply": (
                f"Сайн байна уу {sender_name}! 🎬 Үнийн мэдээлэл:\n\n"
                "🔹 1 кино — 3,900₮\n"
                "🔹 Бүх 1000+ кино (VIP) — 15,900₮\n"
                "⚡ QPay-ээр төлөөд 1 секундэд шууд үзнэ!\n\n"
                f"{l_block}\n\n"
                "Төлбөр эсвэл нэвтрэх дээр асуух зүйл байвал бичээрэй! ✨"
            )
        }

    # 5. Яаж үзэх, линк, сайтын тухай асуусан бол
    if any(w in txt for w in ["яаж үзэх", "хаанаас үзэх", "линк", "link", "үзэх үү", "хаана", "ямар сайт", "үргэлжлэл", "бүтэн"]):
        return {
            "sentiment": "question",
            "intent": "movie_link",
            "phone": phone,
            "public_reply": f"Сайн байна уу {sender_name}! Шууд үзэх вэб болон апп холбоосыг чатаар тань илгээлээ 🍿✨",
            "private_reply": (
                f"Сайн байна уу {sender_name}! 🍿 3 алхмаар шууд үзээрэй:\n\n"
                f"1️⃣ Холбоосоор орох:\n{l_block}\n"
                "2️⃣ Бүртгүүлээд киногоо сонгох\n"
                "3️⃣ QPay-ээр төлөх (1 кино 3,900₮ | Бүх кино 15,900₮) -> 1 секундэд нээгдэнэ!\n\n"
                "Ороод үзэхэд тусламж хэрэгтэй бол энд шууд бичээрэй! ✨"
            )
        }

    # Ерөнхий эсвэл тохируулсан хариу
    return {
        "sentiment": "positive",
        "intent": "general_inquiry",
        "phone": phone,
        "public_reply": public_template or HUREE_COMMENT_REPLY,
        "private_reply": private_template or HUREE_PROMO_TEXT
    }


async def craft_post_caption(
    movie_title: str,
    genre: str,
    extra_details: str,
    settings: Dict[str, str]
) -> Dict[str, Any]:
    """
    Facebook хуудас болон группүүдэд зориулсан:
    - Коммент бичүүлэх ухаалаг сэдэвтэй
    - Санамсаргүй 2 оронтой тоо (ж: 22, 47, 83) үүсгэж "бүтэн үзэх бол 22 гэж бичээрэй" гэсэн маш ойлгомжтой уриалгатай
    - Богино Вэб + Android + iPhone апп линкүүдтэй пост бэлтгэх.
    """
    api_key = settings.get("gemini_api_key", "").strip()
    model_name = settings.get("gemini_model", "gemini-3.8-flash")
    clean_title = movie_title.strip() if movie_title else "Онцлох Шинэ Драма"
    links = _get_short_links(settings)
    l_block = _links_block(links)

    # Санамсаргүй 2 оронтой тоо (11-99)
    trigger_code = str(random.randint(11, 99))

    genre_lower = (genre or "").lower()

    if "тэрбумтан" in genre_lower or "өшөө" in genre_lower or "billionaire" in genre_lower:
        hook_1 = (
            f"🎬🔥 \"{clean_title}\" — ТА ТҮҮНИЙ ОРОНД БАЙСАН БОЛ УУЧЛАХ УУ?\n\n"
            f"\"Ядуу гэж голоод хөөсөн хүмүүс нь жинхэнэ эзнийг хараад царай нь яаж хувирсан бол?\" 😱👑\n"
            f"Хамгийн их сэтгэгдэл дагуулсан гал гарсан эргэлттэй цувралын БҮТЭН АНГИ бэлэн боллоо!\n\n"
            f"👇 БҮТЭН ҮЗЭХ БОЛ доор \"{trigger_code}\" гэж коммент бичээрэй — үзэх холбоос чатаар тань 1 секундэд шууд очно! ⚡\n\n"
            f"{l_block}\n"
            f"🔹 1 кино — 3,900₮ | 🔹 Бүх 1000+ кино — 15,900₮ (QPay шууд)\n\n"
            f"#HureeKino #MiniDrama #ШинэКино #Тэрбумтан #hureesite"
        )
        hook_2 = (
            f"😱 \"{clean_title}\" — Энэ хэсгийн үргэлжлэлийг үзээд хүн бүр шоконд орсон!\n\n"
            f"👇 Бүтэн үзэх бол доор \"{trigger_code}\" гэж бичээрэй (чатаар шууд очно ⚡)\n"
            f"{l_block}\n"
            f"🔹 1 кино 3,900₮ | Бүх кино 15,900₮ QPay\n"
            f"#MiniDrama #HureeKino #ӨшөөАвалт"
        )
    elif "салалт" in genre_lower or "хүүхэд" in genre_lower or "divorce" in genre_lower:
        hook_1 = (
            f"🎬💔 \"{clean_title}\" — 5 ЖИЛИЙН ДАРАА ЭРГЭН ИРСЭН ТҮҮХ...\n\n"
            f"Хөөгдөж гарсан эхнэр эргэн ирэхдээ хөтөлж яваа хүү нь хэний хүүхэд вэ? Та ийм хүнийг уучилж чадах байсан уу? 🥺💥\n\n"
            f"👇 БҮТЭН ҮЗЭХ БОЛ доор \"{trigger_code}\" гэж коммент бичээрэй — бүтэн үзэх линк чатаар тань шууд очно! ⚡\n\n"
            f"{l_block}\n"
            f"🔹 1 кино — 3,900₮ | 🔹 Бүх 1000+ кино — 15,900₮ (QPay шууд)\n\n"
            f"#HureeKino #Драма #MiniDrama #Салалт #hureesite"
        )
        hook_2 = (
            f"💔 Нулимс дуслуулам эргэлт: \"{clean_title}\"\n"
            f"👇 Бүтэн ангийг үзэх бол доор \"{trigger_code}\" гэж бичээрэй (линк чатаар шууд очно ⚡)\n"
            f"{l_block}\n"
            f"🔹 1 кино 3,900₮ | Бүх кино 15,900₮ QPay\n"
            f"#HureeKino #MiniDrama #Драма"
        )
    else:
        hook_1 = (
            f"🎬✨ \"{clean_title}\" — ТА ЭНЭ ХЭСГИЙГ ҮЗЭЭД ЮУ ГЭЖ БОДОЖ БАЙНА?\n\n"
            f"Үзсэн хүн бүр үргэлжлэлийг нь нэхэж байгаа хамгийн шилдэг цуврал Монгол дуу оруулалттай, Full HD чанартайгаар бүрэн орлоо! 🍿\n\n"
            f"👇 БҮТЭН ҮЗЭХ БОЛ доор \"{trigger_code}\" гэж коммент бичээрэй — үзэх холбоос чатаар тань шууд очно! ⚡\n\n"
            f"{l_block}\n"
            f"🔹 1 кино — 3,900₮ | 🔹 Бүх 1000+ кино — 15,900₮ (QPay шууд)\n\n"
            f"#HureeKino #МонголКино #ШинэКино #MiniDrama #hureesite"
        )
        hook_2 = (
            f"🍿 \"{clean_title}\" бүрэн эхээрээ орлоо!\n"
            f"👇 Бүтэн үзэх бол доор \"{trigger_code}\" гэж бичээрэй — үзэх линк чатаар шууд очно ⚡\n"
            f"{l_block}\n"
            f"🔹 1 кино 3,900₮ | Бүх кино 15,900₮ QPay\n"
            f"#HureeKino #MiniDrama"
        )

    sales_fallback = (
        f"🎬 \"{clean_title}\" — Бүтэн эхээрээ Монгол хэлтэйгээр нээгдлээ!\n"
        f"👇 Бүтэн үзэх бол доор \"{trigger_code}\" гэж коммент бичээрэй (линк чатаар 1 секундэд очно ⚡)\n\n"
        f"{l_block}\n"
        f"🔹 1 кино — 3,900₮ | 🔹 Бүх 1000+ кино (VIP) — 15,900₮ (QPay)\n"
        f"#HureeKino #ШинэКино #hureesite"
    )

    variations = [
        {"title": f"🔥 Сэдэвтэй Вирал Пост (Код: {trigger_code})", "text": hook_1},
        {"title": f"⚡ Богино Reel хувилбар (Код: {trigger_code})", "text": hook_2},
        {"title": f"💳 Шууд Үзэх & Апп + QPay (Код: {trigger_code})", "text": sales_fallback}
    ]

    if not api_key:
        return {
            "caption": hook_1,
            "short_caption": hook_2,
            "trigger_code": trigger_code,
            "variations": variations
        }

    prompt = f"""
Та Facebook-ийн 6 кино хуудас болон группүүдэд өндөр коммент, хандалт авдаг мэргэжлийн контент бичигч юм.
Дараах кинонд зориулж үзэгчдийн сонирхлыг дээд зэргээр татах, КОММЕНТ БИЧҮҮЛЭХ СЭДЭВТЭЙ маш ухаалаг монгол пост бичнэ үү.

[КИНОНЫ НЭР]: {clean_title}
[ТӨРӨЛ / ЖАНР]: {genre or 'Драма, Романс, Адал явдалт'}
[НЭМЭЛТ МЭДЭЭЛЭЛ]: {extra_details}
[ЭНЭ ПОСТНЫ БҮТЭН ҮЗЭХ КОД (2 оронтой тоо)]: {trigger_code}

[ЗААВАЛ ХАНГАХ ХАТУУ ШААРДЛАГА]:
1. Эхлэл дээр киноны үйл явдалтай холбоотой ХҮНИЙ СЭТГЭЛ ХӨДӨЛГӨХ эсвэл ХЭЛЭЛЦҮҮЛЭГ ҮҮСГЭХ ухаалаг сэдэв/асуулт тавь (ж: "Та ийм үед яах байсан бэ?", "Энэ нууцыг мэдээд хүн бүр шоконд орсон...").
2. Хүн уншаад л "Аан, {trigger_code} гэж коммент бичвэл бүтэн үзэх юм байна!" гэж 1 секундэд ойлгохоор маш тодорхой, ухаалаг уриалга оруул:
   Жнь: 👇 БҮТЭН ҮЗЭХ БОЛ доор "{trigger_code}" гэж коммент бичээрэй — үзэх холбоос чатаар тань шууд очно! ⚡
3. Доорх 3 БОГИНО ЛИНКИЙГ бүх 3 хувилбарт ЗААВАЛ яг энэ хэвээр нь оруул (урт линк битгий бич):
   🌐 Вэб: {links['web']}
   🤖 Android апп: {links['android']}
   🍎 iPhone апп: {links['ios']}
4. Үнэ ба QPay: 1 кино — 3,900₮ | Бүх 1000+ кино — 15,900₮ (QPay шууд).
5. Төгсгөлд 4-5 холбогдох hashtag оруул.

ЗӨВХӨН цэвэр JSON буцаана уу:
{{
  "main_caption": "Сэдэвтэй, коммент татах хамгийн ухаалаг үндсэн пост ({trigger_code} код болон 3 богино линк орсон)",
  "short_caption": "Богино, хурц Reel/видео тайлбар ({trigger_code} код болон 3 богино линк орсон)",
  "sales_caption": "Шууд үзэх уриалгатай QPay & Апп хувилбар ({trigger_code} код болон 3 богино линк орсон)"
}}
"""
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}"
            payload = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {
                    "temperature": 0.7,
                    "responseMimeType": "application/json"
                }
            }
            resp = await client.post(url, json=payload)
            if resp.status_code == 200:
                data = resp.json()
                text_content = data["candidates"][0]["content"]["parts"][0]["text"].strip()
                if text_content.startswith("```json"):
                    text_content = text_content[7:]
                if text_content.endswith("```"):
                    text_content = text_content[:-3]
                parsed = json.loads(text_content.strip())

                def _ensure_required(text: str, fallback: str) -> str:
                    if not text:
                        return fallback
                    out = text.strip()
                    if trigger_code not in out:
                        out += f"\n\n👇 БҮТЭН ҮЗЭХ БОЛ доор \"{trigger_code}\" гэж коммент бичээрэй — үзэх линк чатаар шууд очно! ⚡"
                    if links["android"] not in out or links["ios"] not in out:
                        out += f"\n\n{l_block}"
                    return out

                m_cap = _ensure_required(parsed.get("main_caption", ""), hook_1)
                s_cap = _ensure_required(parsed.get("short_caption", ""), hook_2)
                sales_cap = _ensure_required(parsed.get("sales_caption", ""), sales_fallback)

                return {
                    "caption": m_cap,
                    "short_caption": s_cap,
                    "trigger_code": trigger_code,
                    "variations": [
                        {"title": f"🔥 Сэдэвтэй Вирал Пост (AI | Код: {trigger_code})", "text": m_cap},
                        {"title": f"⚡ Богино Reel тайлбар (AI | Код: {trigger_code})", "text": s_cap},
                        {"title": f"💳 Шууд Үзэх & Апп + QPay (AI | Код: {trigger_code})", "text": sales_cap}
                    ]
                }
    except Exception as e:
        print(f"craft_post_caption error: {e}")

    return {
        "caption": hook_1,
        "short_caption": hook_2,
        "trigger_code": trigger_code,
        "variations": variations
    }
