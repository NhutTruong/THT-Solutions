"""Gemini-backed advisory plans for alerts — structured JSON, role-aware prompts."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from backend.services.llm_service import _gemini_generate

logger = logging.getLogger(__name__)


def _as_str_list(val: Any, max_items: int = 12) -> list[str]:
    if val is None:
        return []
    if isinstance(val, str):
        s = val.strip()
        return [s] if s else []
    out: list[str] = []
    if isinstance(val, list):
        for x in val[:max_items]:
            s = str(x).strip()
            if s:
                out.append(s)
    return out[:max_items]


def _parse_json_object(text: str | None) -> dict[str, Any] | None:
    if not text:
        return None
    t = text.strip()
    if t.startswith("```"):
        lines = t.split("\n")
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        while lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        t = "\n".join(lines).strip()
    try:
        obj = json.loads(t)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        pass
    i = t.find("{")
    j = t.rfind("}")
    if i >= 0 and j > i:
        try:
            obj = json.loads(t[i : j + 1])
            return obj if isinstance(obj, dict) else None
        except json.JSONDecodeError:
            return None
    return None


def _normalize_severity(s: str | None) -> str:
    x = (s or "").strip().lower()
    if x in ("low", "medium", "high"):
        return x
    return "medium"


def normalize_advisory_payload(
    raw: dict[str, Any],
    *,
    allow_press_statement: bool,
    entity_role: str,
) -> dict[str, Any]:
    """Chuẩn hóa field từ LLM/mock; gỡ thông cáo nếu không được phép."""
    summary = str(raw.get("situation_summary") or "").strip()
    if not summary:
        summary = "Tóm tắt chưa khả dụng — nên đối chiếu với dữ liệu thực tế trên Dashboard."

    drivers = _as_str_list(raw.get("likely_drivers"), 8)
    actions = _as_str_list(raw.get("recommended_actions"), 12)
    disc = str(raw.get("risk_disclaimer") or "").strip()
    if not disc:
        disc = (
            "Gợi ý mang tính hỗ trợ — không phải tư vấn pháp lý hay kết luận sự kiện; "
            "cần xác minh độc lập và phê duyệt nội bộ trước khi công khai."
        )

    press = raw.get("press_or_public_statement")
    press_s: str | None
    if press is None or (isinstance(press, str) and not press.strip()):
        press_s = None
    else:
        press_s = str(press).strip()
        low = press_s.lower()
        ph_re = r"\[\s*(tên\s*sự\s*cố|tên\s*sự cố|ten\s+su\s+co|tên\b|điền\s*tay|\.\.\.+|giải\s*pháp\s*\d|insert|placeholder)\s*\]"
        if any(x in low for x in ("[tên", "[ten ", "điền tay", "[...]", "tên sự cố")):
            press_s = None
        elif re.search(ph_re, low, re.I):
            press_s = None

    sev = _normalize_severity(str(raw.get("severity_hint") or "medium"))

    if not allow_press_statement or entity_role == "market_watch":
        press_s = None

    return {
        "situation_summary": summary,
        "likely_drivers": drivers or ["Nguyên nhân cần xác minh thêm qua tin/bình luận mới nhất."],
        "recommended_actions": actions
        or ["Mở Dashboard/Brief, rà soát các bài và bình luận tiêu cực được trích trong cửa sổ hiện tại."],
        "press_or_public_statement": press_s,
        "risk_disclaimer": disc,
        "severity_hint": sev,
    }


def _prompt_from_context(context: dict[str, Any]) -> str:
    mode = context.get("monitoring_mode") or "news_topic"
    subject = context.get("subject_label") or "Đối tượng theo dõi"
    keyword = context.get("main_keyword") or ""
    role = context.get("entity_role") or "brand_or_page"
    alert_msg = context.get("alert_message") or ""
    metrics = context.get("metrics") or {}
    severity = context.get("severity_hint") or "medium"
    allow_press = bool(context.get("allow_press_statement"))
    lines = context.get("evidence_lines") or []

    evidence_block = "\n".join(f"- {lx}" for lx in lines[:14]) if lines else "- (Chưa có dòng chứng cứ cụ thể.)"

    role_instr = ""
    if mode == "official_news_topic":
        role_instr = """
VAI TRÒ: GIÁM SÁT CHỦ ĐỀ CHỈ QUA BÁO ĐIỆN TỬ/RSS — BÁO LÀ KÊNH CHÍNH THỐNG.
- Hoàn toàn KHÔNG kết luận báo điện tử ‘tích cực/tiêu cực’ và KHÔNG khẳng định rủi ro uy tế toàn chủ đề từ chỉ số trong dữ liệu.
- Số âm/trung/tích trên BL là NHÃN MODEL trên không gian mạng — chỉ mô tả phân bổ thảo luận/phản xạ độc giả có điều kiện.
- Ưu tiên ngôn ngữ: “diễn biến trên KG mạng”, “khối lượng tin”, “một phần bình luận được gán nhãn…”, “đối chiếu đa nguồn”.
- recommended_actions: gợi ý theo dõi, đọc thêm nguồn, FAQ cho độc giả nếu phù hợp — KHÔNG họp khẩn PR vì ‘báo tiêu cực’ từ thống kê."""
    elif role == "market_watch":
        role_instr = """
VAI TRÒ DỮ LIỆU: Đây là GIÁM SÁT CHỦ ĐỀ THỊ TRƯỜNG / ẮT HÓA TIN (không phải thương hiệu cụ thể đang bị chỉ đích danh).
- KHÔNG mặc định họp khẩn ban giám đốc, không yêu cầu \"xin lỗi khủng hoảng\" như DN nếu dữ liệu không chỉ ra chủ thể cụ thể.
- Tập trung: đọc tín hiệu đám đông (comment tin), chủ đề trùng lặp, rủi ro hiểu nhầm, gợi ý báo điện tử/community (FAQ, chỉnh tiêu đề, làm rõ nguồn/giữ trung lập).
- Viết có điều kiện; không khẳng định \"mất đức tin\" / scandal chỉ vì âm trong khối lượng bài về chủ đề thị trường."""
    elif mode.startswith("youtube"):
        role_instr = """
VAI TRÒ: GIÁM SÁT YOUTUBE / CỘNG ĐỒNG VIDEO.
- Gợi ý pinned comment, bổ sung mô tả, tone cởi mở; tránh họp khẩn cấp DN nếu không có bằng chứng đại diện thương hiệu bị chỉ đích danh."""
    else:
        role_instr = """
VAI TRÒ: GIÁM SÁT TRANG / MXH HOẶC UY TÍN TỔ CHỨC.
- Mẫu phản hồi CSKH ngắn, tránh tranh luận công khai, checklist đối soát nội bộ.
- Không dramatize \"BÁO ĐỘNG ĐỎ\" chỉ vì chỉ báo âm trong ngưỡng hệ thống — phân nhánh có điều kiện."""

    press_rule = ""
    if allow_press and role != "market_watch" and mode != "official_news_topic":
        press_rule = (
            f"Bạn được phép có field press_or_public_statement khi severity_hint trong dữ liệu là HIGH "
            f"hoặc khi chứng cứ cho thấy tổ chức/page bị chỉ đích danh. Hiện tại severity_hint gợi ý là: {severity}."
            " Nếu không đạt điều kiện, đặt press_or_public_statement thành null."
        )
    else:
        press_rule = (
            'Đặt press_or_public_statement = null (người dùng chủ đề thị trường hoặc mức độ không cần thông cáo). '
            'Không bắt buộc thông cáo báo chí hay xin lỗi ôm đồm.'
        )

    metrics_json = json.dumps(metrics, ensure_ascii=False)

    return f"""Bạn là trợ lý chiến lược truyền thông của Reputa — Gợi ý NGẮN, thực tế, không dùng placeholder tiếng Việt kiểu [Tên Sự Cố].

BỐI CẢNH KỸ THUẬT:
- monitoring_mode: {mode}
- subject_label: {subject}
- main_keyword (nếu có): {keyword}
- entity_role: {role}
- severity_hint gợi ý (từ hệ thống): {severity}
- metrics (JSON): {metrics_json}

ALERT MESSAGE (chuỗi từ hệ thống):
{alert_msg}

EVIDENCE (tiêu đề / excerpt; có prefix nguồn):
{evidence_block}

{role_instr}

{press_rule}

YÊU CẦU ĐẦU RA: CHỈ MỘT object JSON duy nhất — không bọc Markdown, không văn bản ngoài JSON.
Keys bắt buộc (tiếng Anh snake_case để frontend parse được):
  "situation_summary": string — 2-4 câu, trung lập,
  "likely_drivers": array of strings (2-6) — không dramatize,
  "recommended_actions": array of strings (3-8) — mỗi dòng một hành động có thể làm được,
  "press_or_public_statement": string hoặc null — ngắn nếu cần, hoặc null,
  "risk_disclaimer": string — 1-2 câu về giới hạn gợi ý AI,
  "severity_hint": "low" | "medium" | "high" — ước lượng lại của bạn dựa trên chứng cứ đã có (không tự ép HIGH nếu chỉ là xu hướng tin thị trường).

QUY TẮC:
- Không dùng symbol Markdown (#, **, *) trong string.
- Không placeholder khoảng trống giả dạng [ ... ].
- Ngôn ngữ: tiếng Việt.
"""


def _mock_advisory(context: dict[str, Any]) -> dict[str, Any]:
    """Bản dự phòng cùng schema — ngắn, trung lập, không Markdown."""
    mode = str(context.get("monitoring_mode") or "news_topic")
    role = str(context.get("entity_role") or "brand_or_page")
    subject = str(context.get("subject_label") or "chủ đề")
    m = context.get("metrics") or {}
    neg = int(m.get("negative_count") or 0)
    tot = int(m.get("total_count") or 0)
    days = int(m.get("window_days") or 7)

    if mode == "official_news_topic":
        summary = (
            f"Chủ đề báo điện tử “{subject}” ({days} ngày): có tin thu thập và {tot} bình luận crawl; "
            f"khoảng {neg} mẫu BL được gán nhãn tiêu cực bởi model (không kết luận về phía báo hay toàn chủ đề)."
        )
        drivers = [
            "Phân bổ nhãn trên BL chỉ mô tả một phần phản ứng độc giả trên KG mạng.",
            "Tiêu đề/nội tin có thể kéo BL cảm tính dù bài trình bày trung lập.",
        ]
        actions = [
            "Theo dõi thêm 24–48h; đối chiếu thêm nguồn độc lập trước khi phản ứng công khai.",
            "Nếu vận hành nội dung: cân nhắc làm rõ dữ liệu/nguồn trong bài — không vì thống kê BL mà gán ‘báo tiêu cực’.",
            "Ghi nhận chủ đề BL lặp lại để hiểu ‘tranh luận đang ở đâu’, không suy ra kết luận đạo đức nghề nghiệp.",
        ]
        press = None
    elif role == "market_watch":
        summary = (
            f"Cửa sổ {days} ngày: khoảng {neg}/{tot} mẫu mang tín hiệu tiêu cực trên chủ đề “{subject}”. "
            "Đây thường phản ánh tâm lý thị trường / biến động giá — chưa hàm ý sự cố một thương hiệu cụ thể trừ khi có bài chỉ đích danh."
        )
        drivers = [
            "Tin vĩ mô hoặc biến động giá kéo theo bình luận phàn nàn chung.",
            "Tiêu đề gây cảm xúc khiến tỷ lệ âm trên bài tăng dù nội dung trung lập.",
        ]
        actions = [
            "Rà lại 5–10 bài âm gần nhất: ghi nhận chủ đề lặp trong comment (giá, chính sách, kỳ vọng).",
            "Nếu bạn là tòa soạn: cân nhắc thêm box giải thích ngắn / nguồn số liệu, tránh tiêu đề clickbait gây hiểu nhầm.",
            "Theo dõi thêm 24–48h trước khi can thiệp mạnh — trừ khi có tin sai sự thật về một chủ thể cụ thể.",
        ]
        press = None
    elif mode.startswith("youtube"):
        summary = (
            f"Tín hiệu tiêu cực trên kênh/video gắn “{subject}” trong cửa sổ {days} ngày ({neg}/{tot} mẫu tham chiếu). "
            "Ưu tiên quản trị cộng đồng bình luận và làm rõ thông tin trong mô tả."
        )
        drivers = [
            "Nội dung video hoặc tiêu đề gây hiểu nhầm.",
            "Bình luận cộng hưởng (giá, chất lượng, so sánh đối thủ).",
        ]
        actions = [
            "Chuẩn bị 1 pinned comment trung lập + 1 bullet trả lời câu hỏi lặp lại nhiều nhất.",
            "Bổ sung 2–3 dòng trong phần mô tả: nguồn thông tin, giới hạn bảo hành, cách liên hệ chính thức.",
            "Không tranh luận dài dòng dưới từng comment; chuyển về một kênh hỗ trợ/email nếu cần.",
        ]
        press = None
    else:
        summary = (
            f"Trang/page “{subject}”: tín hiệu phản hồi tiêu cực tăng trong {days} ngày ({neg}/{tot} mẫu). "
            "Cần phân biệt khiếu nại có thực và nhiễu troll trước khi đăng phản hồi cao."
        )
        drivers = [
            "Tỷ lệ phản hồi không kịp hoặc mẫu trả lời thiếu đồng nhất.",
            "Một điểm cụ thể (giá, giao hàng, chất lượng) bị nhắc lại nhiều lần.",
        ]
        actions = [
            "Dùng 1 template CSKH ngắn (cảm ơn + ghi nhận + bước tiếp theo) — không đổ lỗi công khai.",
            "Checklist nội bộ: ticket, log trả lời, đối chiếu với chính sách hiện hành.",
            "Tránh khóa luồng trừ khi có lạm dụng rõ — ưu tiên chuyển sang tin nhắn riêng.",
        ]
        press = None

    allow_fb = (
        bool(context.get("allow_press_statement"))
        and role != "market_watch"
        and mode != "official_news_topic"
        and not mode.startswith("youtube")
    )
    if allow_fb and neg >= 15 and tot >= 20:
        press = (
            "Nếu sự cố có bằng chứng đã xác minh: thông báo ngắn 2–3 câu — ghi nhận, đang xử lý, "
            "kênh liên hệ. Tránh language xin lỗi ôm đồm nếu chưa đủ căn cứ."
        )

    return {
        "situation_summary": summary,
        "likely_drivers": drivers,
        "recommended_actions": actions,
        "press_or_public_statement": press,
        "risk_disclaimer": (
            "Bản dự phòng khi API AI chưa khả dụng (quota/thiếu khóa). "
            "Không thay cho xác minh pháp lý hay quyết định điều hành."
        ),
        "severity_hint": "medium",
    }


def generate_alert_advisory(context: dict[str, Any]) -> dict[str, Any]:
    """
    Trả về: {{ "advisory": dict bình thường hóa, "source": "gemini"|"mock" }}.
    """
    allow_press = bool(context.get("allow_press_statement"))
    role = str(context.get("entity_role") or "brand_or_page")
    prompt = _prompt_from_context(context)
    raw_txt = _gemini_generate(prompt)
    parsed = _parse_json_object(raw_txt or "")

    if parsed:
        adv = normalize_advisory_payload(parsed, allow_press_statement=allow_press, entity_role=role)
        return {"advisory": adv, "source": "gemini"}

    logger.info("[Gemini] Không có phản hồi hoặc JSON không đọc được — mock advisory.")
    mock = _mock_advisory(context)
    adv = normalize_advisory_payload(mock, allow_press_statement=allow_press, entity_role=role)
    return {"advisory": adv, "source": "mock"}


# Back-compat (string Markdown) — không dùng cho luồng mới.
def generate_crisis_plan(
    alert_message: str,
    brand_name: str = "Tổ chức/Doanh nghiệp",
    negative_samples: list[str] | None = None,
) -> str:
    """@deprecated Dùng generate_alert_advisory + context dict."""
    ctx = {
        "monitoring_mode": "news_topic",
        "subject_label": brand_name,
        "main_keyword": "",
        "entity_role": "brand_or_page",
        "alert_message": alert_message,
        "metrics": {"window_days": 7, "negative_count": 0, "total_count": 0, "negative_ratio": 0.0},
        "severity_hint": "medium",
        "allow_press_statement": True,
        "evidence_lines": negative_samples or [],
    }
    out = generate_alert_advisory(ctx)
    a = out.get("advisory") or {}
    lines = [
        a.get("situation_summary", ""),
        "",
        "Động lực có thể:",
        *[f"- {x}" for x in (a.get("likely_drivers") or [])],
        "",
        "Hành động gợi ý:",
        *[f"- {x}" for x in (a.get("recommended_actions") or [])],
    ]
    if a.get("press_or_public_statement"):
        lines.extend(["", "Thông điệp công khai (nếu cần):", str(a["press_or_public_statement"])])
    lines.extend(["", a.get("risk_disclaimer") or ""])
    return "\n".join(lines)
