"""
Seed dữ liệu minh họa cho giám sát Facebook / Instagram / TikTok (Page Monitor không crawl thật).
Không scrape — chỉ ORM + placeholder ảnh công khai (picsum).

Quy mô mặc định: DEMO_POST_COUNT bài × DEMO_COMMENTS_PER_POST bình luận/bài.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from backend.models import MonitoredPage, MonitoredPost, PageComment
from backend.services.ai_insight_service import score_content_risk
from backend.services.page_monitor_service import _build_comment_trend_summary, _comment_identity_hash

logger = logging.getLogger(__name__)

# Kích thước demo thương mại (đồng bộ copy UI / báo cáo).
DEMO_POST_COUNT = 15
DEMO_COMMENTS_PER_POST = 50


def _plat_key(page: MonitoredPage) -> str:
    pt = (page.page_type or "").lower()
    if pt in {"instagram", "tiktok"}:
        return pt
    return "facebook"


def _pic(seed: str, w: int = 800, h: int = 520) -> str:
    return f"https://picsum.photos/seed/{seed}/{w}/{h}"


def _post_bodies(plat: str) -> list[dict[str, Any]]:
    """Mẫu nội dung bài (lặp / mở rộng lên DEMO_POST_COUNT)."""
    if plat == "tiktok":
        return [
            {"body": "POV: team content vừa lên kịch bản xong mà deadline vẫn dí sát 😅 #trending #team", "likes": 890, "views": 124000, "shares": 112, "sent": "neutral", "sc": 0.55},
            {"body": "Tips quay 15s: ánh sáng ngược nhẹ + hook trong 2 giây đầu. Ai cần checklist để mình gửi.", "likes": 2100, "views": 340000, "shares": 420, "sent": "positive", "sc": 0.72},
            {"body": "Clip phản hồi khách: ship chậm 2 ngày — xin lỗi và đã đổi đơn. Mong mọi người góp ý thêm.", "likes": 340, "views": 89000, "shares": 28, "sent": "negative", "sc": 0.38},
            {"body": "Behind the scene hôm qua: máy hết pin giữa chừng, vẫn kịp 😂", "likes": 4500, "views": 520000, "shares": 310, "sent": "positive", "sc": 0.81},
            {"body": "Mini FAQ: giờ giao hàng / đổi trả — lưu ý clip có timestamp.", "likes": 120, "views": 45000, "shares": 8, "sent": "neutral", "sc": 0.52},
            {"body": "Sound trending tuần này + cách né bản quyền (chỉ mang tính gợi ý).", "likes": 670, "views": 156000, "shares": 55, "sent": "neutral", "sc": 0.58},
            {"body": "Livestream tối nay 20h: giải đáp thắc mắc về gói dịch vụ mới.", "likes": 280, "views": 67000, "shares": 15, "sent": "positive", "sc": 0.68},
            {"body": "Challenge nội bộ: 1 ý tưởng / 1 ngày — tuần này team đang thử format phỏng vấn nhanh.", "likes": 190, "views": 41000, "shares": 12, "sent": "positive", "sc": 0.74},
            {"body": "Update: đã fix lỗi link bio trên một số máy Android. Cảm ơn các bạn báo bug.", "likes": 95, "views": 22000, "shares": 4, "sent": "neutral", "sc": 0.51},
            {"body": "Tổng hợp comment hay tuần qua — sẽ làm series ngắn.", "likes": 510, "views": 98000, "shares": 33, "sent": "positive", "sc": 0.77},
        ]
    if plat == "instagram":
        return [
            {"body": "Bộ ảnh sản phẩm mùa này — tone pastel, chụp tự nhiên ánh sáng cửa sổ.\n\n#lookbook #studio #brand", "likes": 2400, "views": None, "shares": 40, "sent": "positive", "sc": 0.79},
            {"body": "Stories highlight: quy trình đóng gói & kiểm tra chất lượng trước khi gửi.", "likes": 890, "views": None, "shares": 12, "sent": "neutral", "sc": 0.56},
            {"body": "Thông báo: đợt flash sale cuối tuần — slot có hạn, xem caption trước khi đặt.", "likes": 1200, "views": None, "shares": 88, "sent": "positive", "sc": 0.71},
            {"body": "Một vài phản hồi về màu sắc thực tế vs ảnh — mình đang thu thập để chỉnh preset.", "likes": 340, "views": None, "shares": 6, "sent": "neutral", "sc": 0.48},
            {"body": "Reels 30s: so sánh hai phiên bản — vote A/B giúp team trong comment.", "likes": 5600, "views": None, "shares": 210, "sent": "positive", "sc": 0.83},
            {"body": "Tips retouch nhẹ nhàng — giữ texture da, không làm mất chi tiết vải.", "likes": 450, "views": None, "shares": 22, "sent": "positive", "sc": 0.76},
            {"body": "Check-in địa điểm pop-up cuối tuần — ai đến tag để nhận sticker nhỏ.", "likes": 780, "views": None, "shares": 35, "sent": "positive", "sc": 0.69},
            {"body": "Xin lỗi vì DM phản hồi chậm trong 48h — đã bổ sung người trực.", "likes": 210, "views": None, "shares": 5, "sent": "negative", "sc": 0.42},
            {"body": "Album khách hàng thật (đã xin phép) — cảm ơn mọi người đã cho phép chia sẻ.", "likes": 1500, "views": None, "shares": 19, "sent": "positive", "sc": 0.85},
            {"body": "Roadmap nội dung tháng tới: nhiều hơn về bền vững & đóng gói tối giản.", "likes": 620, "views": None, "shares": 11, "sent": "neutral", "sc": 0.59},
        ]
    # facebook / fanpage / group / shop
    return [
        {"body": "Cập nhật tuần này: chúng tôi mở rộng khung giờ hỗ trợ đến 21h để phản hồi nhanh hơn. Cảm ơn cộng đồng đã góp ý trong khảo sát tháng trước.", "likes": 420, "views": None, "shares": 28, "sent": "positive", "sc": 0.73},
        {"body": "Nhắc nhẹ: vui lòng không chia sẻ thông tin đơn hàng của người khác trong comment — team sẽ xử lý qua tin nhắn riêng.", "likes": 180, "views": None, "shares": 9, "sent": "neutral", "sc": 0.54},
        {"body": "Bài viết tổng hợp: chính sách đổi trả trong 7 ngày, điều kiện sản phải nguyên seal. Chi tiết xem phần ghim.", "likes": 960, "views": None, "shares": 140, "sent": "neutral", "sc": 0.57},
        {"body": "Thông báo bảo trì hệ thống chat: tối thứ Năm 22h–23h có thể phản hồi chậm 15–30 phút.", "likes": 95, "views": None, "shares": 4, "sent": "neutral", "sc": 0.49},
        {"body": "Tuần lễ ưu đãi dành cho thành viên nhóm: mã GROUP2026 — áp dụng theo điều khoản kèm theo.", "likes": 2100, "views": None, "shares": 310, "sent": "positive", "sc": 0.78},
        {"body": "Case study ngắn: cách team xử lý khiếu nại đợt trước — minh bạch quy trình, không công kích khách.", "likes": 560, "views": None, "shares": 42, "sent": "positive", "sc": 0.66},
        {"body": "Kính mời tham gia buổi livestream Q&A thứ Bảy: gửi câu hỏi trước bằng form trong bio.", "likes": 340, "views": None, "shares": 18, "sent": "positive", "sc": 0.67},
        {"body": "Một số bình luận spam quảng cáo dịch vụ lạ đã được gỡ — cảm ơn các bạn báo cáo.", "likes": 120, "views": None, "shares": 3, "sent": "negative", "sc": 0.44},
        {"body": "Hình ảnh sự kiện offline tại Hà Nội — album đầy đủ sẽ đăng trong 24h tới.", "likes": 1500, "views": None, "shares": 67, "sent": "positive", "sc": 0.82},
        {"body": "Cam kết: mọi phản hồi tiêu cực hợp lệ đều được ghi nhận và trả lời công khai khi phù hợp.", "likes": 780, "views": None, "shares": 25, "sent": "positive", "sc": 0.61},
    ]


def _comment_rows() -> list[tuple[str, str, str, float, int, int]]:
    """52 bình luận đa dạng — phân bổ ~18 tiêu cực, ~20 trung lập, ~14 tích cực."""
    return [
        ("Minh Tuấn", "Spoiler hơi sớm nhưng mình vẫn thích phần kết 😄", "positive", 0.86, 14, 1),
        ("Thu Hà", "Góp ý: nên ghi rõ thời gian giao dự kiến ngay trên form đặt hàng.", "neutral", 0.52, 8, 2),
        ("Hải Đăng", "Ship chậm hơn dự kiến 3 ngày — hơi thất vọng vì mình cần gấp.", "negative", 0.28, 22, 4),
        ("Phương Anh", "Mình mua lần 2 rồi, chất lượng ổn so với giá.", "positive", 0.81, 31, 0),
        ("Quốc Bảo", "?? link hướng dẫn bị 404, check lại giúp", "negative", 0.35, 5, 1),
        ("Ngọc Linh", "Ủng hộ team, làm thêm content về FAQ đi ạ 🙏", "positive", 0.84, 18, 1),
        ("Văn Tài", "Không hiểu sao inbox không ai trả lời suốt 1 ngày???", "negative", 0.22, 45, 6),
        ("Mỹ Duyên", "Mình hỏi cho bạn: có ship COD không bạn?", "neutral", 0.51, 3, 0),
        ("Đức Thịnh", "Giá tăng so với tháng trước — có giải thích không?", "negative", 0.31, 12, 3),
        ("Kim Chi", "Tone thương hiệu đẹp, ảnh rõ nét 👍", "positive", 0.88, 9, 0),
        ("Hoàng Nam", "Spam: inbox mình với / không quan tâm — xóa giúp", "negative", 0.40, 2, 0),
        ("Bảo Châu", "Cho mình xin size chart chi tiết hơn với ạ.", "neutral", 0.54, 7, 1),
        ("Trung Kiên", "Packaging bị móp một góc — mong đổi hộp khi gửi lại.", "negative", 0.27, 15, 2),
        ("Lệ Quyên", "Cảm ơn vì video rất rõ ràng, không nói lan man.", "positive", 0.90, 20, 0),
        ("Sơn Hà", "Mình thấy comment tiêu cực bị xóa — minh bạch quy tắc lọc đi admin.", "negative", 0.33, 28, 5),
        ("Yến Nhi", "😍😍😍 quá ưng ý", "positive", 0.92, 40, 1),
        ("Đình Phúc", "So với đối thủ A thì bên này phản hồi chậm hơn thật.", "negative", 0.26, 11, 2),
        ("Thanh Tâm", "Ai biết mã giảm ship inbox mình với (spam nhẹ nhàng 😅)", "neutral", 0.48, 4, 1),
        ("Hữu Tình", "Nội dung hay nhưng tiêu đề hơi clickbait một chút.", "neutral", 0.46, 19, 3),
        ("Cát Tiên", "Mình pass đơn vì thời gian chờ quá lâu — mong cải thiện.", "negative", 0.24, 33, 2),
        ("An Khang", "Cho em xin địa chỉ cửa hàng offline tại TP.HCM.", "neutral", 0.55, 6, 0),
        ("Bích Ngọc", "Team support thân thiện, giải thích dễ hiểu.", "positive", 0.87, 16, 0),
        ("Tuấn Kiệt", "Sao lại xóa bình luận của mình hôm qua? Mình chỉ hỏi giá.", "negative", 0.29, 52, 8),
        ("Diệu Linh", "Mình thích phần behind the scene — làm thêm đi ạ!", "positive", 0.83, 14, 1),
        ("Vũ Minh", "🔥🔥🔥", "positive", 0.78, 60, 0),
        ("Hạnh My", "Màu thực tế khác ảnh một chút — có video soi dưới ánh đèn không?", "neutral", 0.50, 21, 2),
        ("Gia Huy", "Bị charge 2 lần — đã hoàn tiền sau khi mail. OK nhưng hơi mệt.", "negative", 0.36, 9, 1),
        ("Ánh Tuyết", "Cảm ơn đã xử lý khiếu nại công khai, nhìn uy tín hơn.", "positive", 0.85, 25, 1),
        ("Quang Vinh", "Mình follow từ hồi mới 2k sub — giữ vững chất lượng nhé!", "positive", 0.80, 11, 0),
        ("Như Ý", "Comment test — mong admin không xóa 😂", "neutral", 0.56, 2, 0),
        ("Đức Anh", "Giọng đọc trong clip hơi nhỏ, mong chỉnh gain.", "neutral", 0.47, 13, 1),
        ("Phượng Mai", "Shipper giao thiếu 1 món — đã được bù sau 2 ngày.", "negative", 0.34, 18, 2),
        ("Trọng Hiếu", "Mình recommend cho nhóm bạn — feedback đều ok.", "positive", 0.82, 7, 0),
        ("Thảo Vy", "Không ship được về tỉnh à admin?", "neutral", 0.53, 5, 1),
        ("Xuân Sang", "Chất liệu vải hơi nóng khi trời oi — có phiên bản mỏng hơn không?", "neutral", 0.49, 17, 3),
        ("Lan Chi", "Love u guys 💖", "positive", 0.91, 44, 0),
        ("Hồng Đức", "Chính sách đổi trả rối quá — rút gọn bullet được không?", "negative", 0.30, 29, 4),
        ("Tường Vy", "Mình thấy bài PR trên group khác — có phải chính chủ không?", "neutral", 0.45, 10, 2),
        ("Mạnh Dũng", "Okela", "positive", 0.75, 3, 0),
        ("Kiều Oanh", "Mình gửi mail nhưng chưa thấy auto-reply?", "negative", 0.32, 6, 1),
        ("Tiến Đạt", "Cho em link sheet so sánh gói dịch vụ với ạ.", "neutral", 0.52, 8, 0),
        ("Khánh Ly", "Negative feedback nhưng hy vọng team đọc: UX app hơi khó với người lớn tuổi.", "negative", 0.27, 36, 5),
        ("Bảo Nam", "Đã nhận hàng — đóng gói chắc tay.", "positive", 0.79, 12, 0),
        ("Quỳnh Giang", "Ưu đãi còn hiệu lực đến khi nào shop?", "neutral", 0.58, 9, 1),
        ("Việt Hưng", "Mình thấy có vài comment clone nhau — lạ vậy?", "neutral", 0.44, 14, 2),
        ("Thanh Hương", "Tuyệt vời, mong có thêm bản podcast.", "positive", 0.86, 19, 0),
        ("Đăng Khoa", "Không hài lòng cách trả lời template — thiếu cá nhân hóa.", "negative", 0.25, 41, 3),
        ("Nhật Vy", "Hehe cute 🐱", "positive", 0.77, 28, 0),
        ("Quốc Huy", "Check giúp mình đơn #DEMO-18293 — vẫn pending.", "negative", 0.31, 8, 1),
        ("Ánh Dương", "Mình share story — traffic về page nhiều hơn đúng không?", "neutral", 0.50, 6, 0),
        ("Thiên Long", "Good job team!", "positive", 0.84, 15, 0),
        ("Mai Phương", "Mình đặt nhầm size — đổi được không trong 24h?", "neutral", 0.56, 11, 2),
        ("Văn Hậu", "Tệ — không như quảng cáo.", "negative", 0.19, 66, 9),
    ]


def seed_demo_for_page(db: Session, page: MonitoredPage) -> None:
    """
    Tạo DEMO_POST_COUNT bài × DEMO_COMMENTS_PER_POST BL/bài (dữ liệu đa dạng).
    Idempotent cho page mới (trống). Không gọi mạng.
    """
    if db.query(MonitoredPost).filter(MonitoredPost.page_id == page.id).count() > 0:
        logger.info("seed_demo_for_page: page_id=%s đã có bài — bỏ qua.", page.id)
        return

    plat = _plat_key(page)
    tmpl = _post_bodies(plat)
    bodies: list[dict[str, Any]] = []
    for i in range(DEMO_POST_COUNT):
        row = dict(tmpl[i % len(tmpl)])
        if i >= len(tmpl):
            extra = f"\n\n— Demo nội dung mở rộng #{i + 1} —"
            row["body"] = (row["body"] + extra)[:8000]
        bodies.append(row)

    comments_template = _comment_rows()

    now = datetime.now(timezone.utc)
    base_url = (page.normalized_url or page.url or "https://example.com").rstrip("/")
    pid = int(page.id)

    posts: list[MonitoredPost] = []
    for i, row in enumerate(bodies):
        seed_s = f"rpdemop{pid}n{i}"
        img_url = _pic(seed_s)
        media_json = json.dumps(
            [
                {"type": "image", "url": img_url, "order": 0, "low_confidence": False},
                {"type": "video", "url": _pic(f"{seed_s}v", 640, 360), "order": 1, "low_confidence": False},
            ],
            ensure_ascii=False,
        )
        posted = now - timedelta(days=int(i * 1.4), hours=int(i % 5))
        body_text = row["body"]
        risk = score_content_risk(
            sentiment=row["sent"],
            negative_ratio=0.0,
            comment_count=0,
            reaction_count=int(row["likes"] or 0),
            share_count=int(row.get("shares") or 0),
            text=body_text[:800],
        )
        mp = MonitoredPost(
            page_id=pid,
            platform=plat if plat in {"instagram", "tiktok"} else "facebook",
            post_url=f"{base_url}/posts/demo-{pid}-{i}",
            fb_post_id=f"demo_post_{pid}_{i}",
            content_text=body_text[:8000],
            image_urls=json.dumps([img_url], ensure_ascii=False),
            media_items_json=media_json,
            author_name=(page.name or "Trang")[:255],
            posted_at=posted,
            like_count=int(row["likes"] or 0),
            share_count=int(row.get("shares") or 0),
            view_count=int(row["views"]) if row.get("views") is not None else None,
            sentiment=row["sent"],
            sentiment_score=float(row["sc"]),
            emotion_label=None,
            total_comments=0,
            positive_count=0,
            negative_count=0,
            neutral_count=0,
            risk_score=float(risk.get("score", 0)),
            risk_level=str(risk.get("level", "LOW")),
            ai_summary=None,
            last_comment_scan_at=None,
        )
        db.add(mp)
        posts.append(mp)

    db.flush()

    comm_idx = 0
    for post_index, post in enumerate(posts):
        pos = neg = neu = 0
        for ci in range(DEMO_COMMENTS_PER_POST):
            uname, text, lab, sc, lk, rp = comments_template[ci % len(comments_template)]
            text_u = f"{text} ·b{post_index + 1}-c{ci + 1}"
            ch = _comment_identity_hash(text_u, uname)
            if lab == "positive":
                pos += 1
            elif lab == "negative":
                neg += 1
            else:
                neu += 1
            ca = now - timedelta(minutes=comm_idx * 2 + ci)
            db.add(
                PageComment(
                    post_id=post.id,
                    comment_text=text_u[:2000],
                    username=uname[:255],
                    like_count=max(0, int(lk)),
                    reply_count=max(0, int(rp)),
                    sentiment=lab,
                    sentiment_score=float(sc),
                    emotion_label=None,
                    comment_hash=ch,
                    created_at=ca,
                )
            )
            comm_idx += 1

        total = pos + neg + neu
        post.total_comments = total
        post.positive_count = pos
        post.negative_count = neg
        post.neutral_count = neu
        post.ai_summary = _build_comment_trend_summary(pos, neg, neu)
        tr = max(1, total)
        nr = neg / tr
        rr = score_content_risk(
            sentiment=post.sentiment,
            negative_ratio=nr,
            comment_count=total,
            reaction_count=int(post.like_count or 0),
            share_count=int(post.share_count or 0),
            text=(post.content_text or "")[:800],
        )
        post.risk_score = float(rr.get("score", post.risk_score or 0))
        post.risk_level = str(rr.get("level", post.risk_level or "LOW"))
        post.last_comment_scan_at = now

    # Trang
    page.is_demo_data = True
    page.avatar_url = (page.avatar_url or "").strip() or f"https://picsum.photos/seed/rpdemouser{pid}/200/200"
    page.description = (
        (page.description or "").strip()
        or f"Nguồn demo: {DEMO_POST_COUNT} bài × {DEMO_COMMENTS_PER_POST} BL/bài (minh họa). Không crawl thật từ nền tảng."
    )[:4000]
    page.total_posts = len(posts)
    page.last_scanned_at = datetime.now(timezone.utc)
    page.last_success_at = page.last_scanned_at
    page.scan_status = "success"
    page.scan_message = (
        f"Hoàn tất (demo): {DEMO_POST_COUNT} bài viết × {DEMO_COMMENTS_PER_POST} bình luận/bài — dữ liệu minh họa, không lấy từ Facebook/Instagram/TikTok thật."
    )[:1000]
    page.scan_found_count = len(posts)
    page.scan_finished_at = page.last_scanned_at
    page.scan_started_at = page.last_scanned_at
    page.health_status = "healthy"
    page.last_error_code = None

    db.flush()
    total_c = len(posts) * DEMO_COMMENTS_PER_POST
    logger.info(
        "seed_demo_for_page: page_id=%s platform=%s posts=%s comments_total=%s",
        pid,
        plat,
        len(posts),
        total_c,
    )
