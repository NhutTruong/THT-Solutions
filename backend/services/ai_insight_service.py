"""Rule-based AI insight helpers.

These helpers make the product useful even when an LLM key is unavailable.
They never invent evidence; every sentence is derived from counters/text passed in.
"""
from __future__ import annotations

from typing import Any


SENSITIVE_KEYWORDS = [
    "lừa đảo", "scam", "tẩy chay", "bóc phốt", "phốt", "kiện", "khiếu nại",
    "khủng hoảng", "độc hại", "ngộ độc", "tai nạn", "chết", "bồi thường",
    "giả mạo", "kém chất lượng", "treo đơn", "không hoàn tiền",
]


def risk_level_from_score(score: float) -> str:
    if score >= 80:
        return "CRITICAL"
    if score >= 60:
        return "HIGH"
    if score >= 35:
        return "MEDIUM"
    return "LOW"


def score_content_risk(
    *,
    sentiment: str | None = None,
    negative_ratio: float = 0.0,
    comment_count: int = 0,
    share_count: int = 0,
    reaction_count: int = 0,
    text: str = "",
) -> dict[str, Any]:
    """Return 0-100 risk score with concise reasons."""
    s = (sentiment or "neutral").lower()
    score = 8.0
    reasons: list[str] = []

    if s == "negative":
        score += 28
        reasons.append("nội dung chính mang sắc thái tiêu cực")
    elif s == "positive":
        score -= 6

    if negative_ratio >= 0.5:
        score += 30
        reasons.append("tỷ lệ phản hồi tiêu cực rất cao")
    elif negative_ratio >= 0.3:
        score += 20
        reasons.append("tỷ lệ phản hồi tiêu cực đáng chú ý")
    elif negative_ratio >= 0.15:
        score += 10

    volume = max(0, int(comment_count or 0)) + max(0, int(share_count or 0)) * 2 + max(0, int(reaction_count or 0)) // 20
    if volume >= 300:
        score += 18
        reasons.append("mức tương tác/lan truyền cao")
    elif volume >= 80:
        score += 10
        reasons.append("đã có tín hiệu thảo luận đáng kể")

    lower = (text or "").lower()
    hits = [kw for kw in SENSITIVE_KEYWORDS if kw in lower]
    if hits:
        score += min(22, 8 + len(hits) * 4)
        reasons.append("có từ khóa nhạy cảm: " + ", ".join(hits[:3]))

    score = round(max(0, min(100, score)), 1)
    level = risk_level_from_score(score)
    if not reasons:
        reasons.append("chưa có tín hiệu rủi ro rõ từ dữ liệu hiện có")
    return {"score": score, "level": level, "reasons": reasons[:4]}


def suggested_actions_for_risk(level: str, negative_ratio: float = 0.0) -> list[str]:
    level = (level or "LOW").upper()
    if level == "CRITICAL":
        return [
            "Ưu tiên xử lý trong 1-2 giờ, phân công PR/CSKH kiểm tra nội dung gốc.",
            "Chuẩn bị phản hồi chính thức ngắn, có dữ kiện xác minh.",
            "Theo dõi thêm các nguồn đang lan truyền cùng vấn đề.",
        ]
    if level == "HIGH":
        return [
            "Kiểm tra 3-5 bình luận/bài tiêu cực nổi bật trước khi phản hồi.",
            "Soạn sẵn Q&A cho nhóm chăm sóc khách hàng hoặc truyền thông.",
            "Crawl lại sau 15-30 phút để xác nhận xu hướng có tăng không.",
        ]
    if level == "MEDIUM" or negative_ratio >= 0.2:
        return [
            "Theo dõi thêm một chu kỳ quét trước khi phản hồi công khai.",
            "Ghi nhận các câu hỏi lặp lại để chuẩn bị phản hồi thống nhất.",
        ]
    return [
        "Tiếp tục giám sát định kỳ.",
        "Khai thác phản hồi tích cực làm nội dung truyền thông nếu phù hợp.",
    ]


def executive_summary(
    *,
    total_items: int,
    negative_count: int,
    alert_count: int,
    risk_level: str,
    top_topic: str | None = None,
) -> dict[str, Any]:
    if total_items <= 0:
        return {
            "insight_mode": "rule_based",
            "headline": "Chưa đủ dữ liệu để kết luận tình hình dư luận.",
            "bullets": [
                "Hãy thêm nguồn social, nguồn báo hoặc bộ từ khóa để bắt đầu theo dõi.",
                "Sau khi có dữ liệu crawl, hệ thống sẽ tự tạo nhận định rủi ro và hành động đề xuất.",
            ],
            "actions": ["Thêm nguồn mạng xã hội public", "Chạy crawl báo điện tử hoặc phân tích URL"],
        }

    negative_ratio = negative_count / max(1, total_items)
    if alert_count > 0 or risk_level in {"HIGH", "CRITICAL"}:
        headline = "Có tín hiệu rủi ro cần kiểm tra trước trong hôm nay."
    elif negative_ratio >= 0.25:
        headline = "Dư luận có tỷ lệ tiêu cực đáng theo dõi."
    else:
        headline = "Tình hình hiện tương đối ổn định."

    bullets = [
        f"Hệ thống ghi nhận {total_items} nội dung, trong đó {negative_count} nội dung tiêu cực ({negative_ratio * 100:.0f}%).",
        f"Mức rủi ro tổng quan: {risk_level}.",
    ]
    if alert_count:
        bullets.append(f"Có {alert_count} cảnh báo đang mở cần rà soát.")
    if top_topic:
        bullets.append(f"Chủ đề/nguồn đáng chú ý nhất: {top_topic}.")

    return {
        "insight_mode": "rule_based",
        "headline": headline,
        "bullets": bullets[:4],
        "actions": suggested_actions_for_risk(risk_level, negative_ratio)[:3],
    }


def draft_reply(text: str, tone: str = "professional", risk_level: str = "LOW") -> dict[str, Any]:
    if not (text or "").strip():
        return {"should_reply_publicly": False, "draft": "", "warning": "Chưa có nội dung để soạn phản hồi."}
    tone_label = {
        "empathetic": "đồng cảm",
        "apology": "xin lỗi",
        "explain": "giải thích",
        "neutral": "trung lập",
        "professional": "chuyên nghiệp",
    }.get(tone, "chuyên nghiệp")
    should_public = (risk_level or "LOW").upper() not in {"CRITICAL"}
    warning = ""
    if not should_public:
        warning = "Không nên phản hồi công khai ngay khi chưa xác minh; hãy chuyển PR/CSKH rà soát trước."
    draft = (
        f"Cảm ơn bạn đã phản ánh. Chúng tôi đã ghi nhận thông tin này và sẽ kiểm tra lại ngay để có phản hồi rõ ràng. "
        f"Nếu bạn có thêm chi tiết, vui lòng gửi thêm để đội phụ trách xử lý nhanh hơn."
    )
    if tone_label == "xin lỗi":
        draft = (
            "Chúng tôi xin lỗi vì trải nghiệm chưa tốt của bạn. Đội phụ trách đã ghi nhận vấn đề và sẽ kiểm tra ngay. "
            "Mong bạn gửi thêm thông tin để chúng tôi hỗ trợ cụ thể hơn."
        )
    elif tone_label == "giải thích":
        draft = (
            "Cảm ơn bạn đã nêu vấn đề. Chúng tôi xin làm rõ: thông tin hiện đang được kiểm tra lại với bộ phận phụ trách. "
            "Khi có kết quả xác minh, chúng tôi sẽ cập nhật minh bạch và hướng xử lý phù hợp."
        )
    elif tone_label == "trung lập":
        draft = "Chúng tôi đã ghi nhận phản hồi này và đang kiểm tra thêm. Cảm ơn bạn đã chia sẻ thông tin."
    return {"should_reply_publicly": should_public, "tone": tone_label, "draft": draft, "warning": warning}
