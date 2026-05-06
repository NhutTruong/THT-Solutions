# Reputa-Demo — Release readiness audit

**Phạm vi:** đồ bộ FE/BE, auth, AI/RAG/crawl, UX lõi, observability tối thiểu, bảo mật cấu hình.  
**Ngày:** 2026-04-27 (snapshot mã nguồn workspace).

---

## 1) System map (route ↔ API ↔ ý nghĩa)

| FE route | Backend mount (`/api/v1` + …) | Ghi chú |
|----------|-------------------------------|---------|
| `/dashboard` | `/statistics/dashboard`, `/dashboard/summary` | Hai nguồn metric — tên “summary” vs “dashboard” khác layer; kiểm tra không trùng KPI. |
| `/digest` | `/digest/…` | Quota-safe / circuit Gemini trong service. |
| `/alerts` | `/alerts/…` | “Cảnh báo” (rule + gửi). |
| Layout bell | `/alerts/notifications` | **Notifications** — đồng bộ tên: UI “thông báo”, sidebar “Cảnh báo”. |
| `/monitor`, `/monitor/:pageId`, `/monitor/:pageId/posts/:postId` | `/monitor/…` | “Page Monitor” — post detail timeout dài (120s) có chủ đích. |
| `/news-monitor`, `/news-monitor/articles/:id` | `/news/…`, `/news/{id}/detail` | Article detail tách khỏi topic news list. |
| `/crawl` | `/crawl/…` | Campaign + crawl4ai + monitoring topics. |
| `/url-analyzer` | `/analyze-url` | Prefix khác `/analyze` — đúng với router; đừng nhầm với text analyze. |
| `/topics`, `/topics/:id/news`, `…/timeline` | `/topics`, `/news/topics/…`, `/statistics/topics/…/timeline` | OK. |
| `/analyze` | `/analyze` | Phân tích văn bản; LLM optional. |
| `/rag-chat` | `/rag-chat/topics`, `/rag-chat/query` | Grounding + lexical (không bán “embedding”). |
| `/reports` | `/reports/…` | Báo cáo điều hành. |
| `/history` | `/analyze/history` (và có thể nguồn khác — xác nhận page chỉ dùng history analyze) | **Cần QA:** History có bao gồm URL analyzer không? |

**WebSocket:** `/api/v1/ws/…` (`ws_events`) — FE phải dùng cùng origin/API base.

---

## 2) Điểm mạnh

- **Auth 401:** `api.js` chỉ logout sau khi `/auth/me` xác nhận 401 — giảm logout oan khi endpoint lẻ lỗi.
- **PostDetail:** Có nhánh 401 với copy rõ “không hẳn hết phiên” — UX nhận thức tốt.
- **Gemini:** Circuit breaker / backoff / meta (`circuit_open`, `next_retry_at_iso`) — AI degrade có lộ trình.
- **RAG Chat:** Citations, toggle “kiến thức chung”, intent gate lãi suất, `retrieval_summary` — positioning không oversell semantic.
- **Crawl / monitor:** `db_write_lock` semaphore, cấu hình parallel writes; lifespan shutdown có timeout scheduler.
- **Health:** `/health` trả `version` + `api_v1_prefix` (sau patch) — smoke deploy.

---

## 3) Rủi ro & nợ kỹ thuật (ưu tiên)

### P0 — trước khi bán cho khách ngoài LAN / production

| ID | Hạng mục | Mô tả | Gợi ý xử lý | Ước lượng |
|----|-----------|--------|-------------|-----------|
| P0-1 | `SECRET_KEY` mặc định | `config.py` fallback `"your-secret-key-change-in-production"`. | Bắt buộc env production; fail-fast nếu default. | 0.5d |
| P0-2 | CORS `*` + `allow_credentials` | Có thể lỗi trình duyệt hoặc mở quá rộng khi deploy. | Whitelist domain; tắt `*` khi `credentials`. | 0.5d |
| P0-3 | Không rate limit API | Abuse / brute / crawl amplifiction. | Middleware limit theo IP+user (vd slowapi). | 1–2d |
| P0-4 | Cookie / state FB | `facebook_storage_state.json` từng thấy trong tree — không commit; rotating secrets. | `.gitignore` + doc “chỉ local”. | 0.25d |

### P1 — demo ổn nhưng dễ “vỡ” khi scale

| ID | Hạng mục | Mô tả | Gợi ý | Est. |
|----|-----------|--------|-------|------|
| P1-1 | Cổng backend lệch tài liệu | `app.py` `__main__` uvicorn `8000`; FE default `8001`; `vite` proxy `8001`. | Một nguồn sự thật (script + README_ENV). | 0.25d |
| P1-2 | SQLite hot path | Nhiều job nền + WAL — OK demo; production nên Postgres. | Roadmap infra. | — |
| P1-3 | LLM đồng bộ dài | URL analyzer / post detail có timeout dài — đúng UX; cần progress UI + cancel. | Skeleton + abort (fetch). | 1d |
| P1-4 | Tên “Dashboard vs Digest vs Reports” | Người mới không phân biệt. | Tooltip 1 dòng / onboarding 5 bước (user idea E). | 0.5d |
| P1-5 | Observability | Thiếu `request_id`, log structured cho crawl/AI. | Middleware + optional OpenTelemetry sau. | 1–2d |

### P2 — chất lượng / ROI

| ID | Hạng mục | Gợi ý |
|----|-----------|------|
| P2-1 | Design system | PageHeader / MetricCard / EmptyState thống nhất toàn app. |
| P2-2 | Command Center / Today | Một trang “việc hôm nay” (alert + post rủi ro + digest teaser). |
| P2-3 | Source registry | Health nguồn, lần crawl, lỗi cookie — vận hành thực tế. |
| P2-4 | Investigation workspace | Cluster/tag MVP. |
| P2-5 | Settings AI | Model, quota message, retention — minh bạch cho user. |

---

## 4) QA smoke (chạy tay hoặc script)

1. **Auth:** Login → `/auth/me` → force 401 từ một API giả lập → không redirect nếu `/auth/me` vẫn 200.
2. **PostDetail:** Tải bài + backfill; ngắt mạng giữa chừng → không logout; có message.
3. **URL analyzer:** Submit URL → history → xóa 1 mục / bulk delete.
4. **RAG:** Câu không có data → no hallucination; câu có data → ref khớp.
5. **Digest / Reports:** Load khi Gemini **circuit_open** → vẫn thấy dữ liệu cứng + banner AI.
6. **Crawl:** Chạy crawl nhỏ; không treo pool lock (xem log `db_write_lock` nếu thêm metric).
7. **Health:** `GET /health` → `status`, `version`, `api_v1_prefix`.

---

## 5) Roadmap ngắn — ROI cao (khách PR / cá nhân)

Ưu tiên **aha 5 phút** (có giá trị trước, feature list sau):

1. **Onboarding 5 bước (E)** — “10 phút có giá trị”: tạo topic → crawl 1 URL → bật 1 alert → mở monitor 1 page → mở digest.
2. **Command Center / Today (A)** — tổng alert + 3 post rủi ro + link digest; không cần backend mới nhiều nếu reuse API hiện có.
3. **Settings / quota messaging (F)** — hiển thị “AI tạm ngắt đến …” từ `next_retry_at_iso` toàn app.
4. **Source registry MVP (B)** — bảng nguồn + `last_scanned_at` + `scan_status` (đã có field page monitor → UI).
5. **Rate limit + SECRET_KEY production (P0)** — mở bán ngoài mạng nội bộ.
6. **URL analyzer: progress + AI offline strip** — giảm frustration.
7. **RAG (đã có):** mở rộng intent gate cho domain khác (giống lãi suất) theo nhu cầu khách.
8. **Postgres + migration** — khi có >1 user nghiêm túc.
9. **SSE streaming RAG** — sau khi có budget; không block demo.
10. **Embedding search** — PR riêng; không trộn vào positioning hiện tại.

---

## 6) Shipping recommendation

| Câu hỏi | Trả lời ngắn |
|---------|----------------|
| **Demo được khách chưa?** | **Được** cho **demo trong LAN / pilot nội bộ** với điều kiện: cấu hình `SECRET_KEY`, CORS hợp lý, không public internet không rate limit. |
| **Thiếu gì để “bán” SaaS?** | P0 (secrets, CORS, rate limit), DB production, observability tối thiểu, onboarding + Command Center để giảm “màn hình trống”. |
| **Có regress nav/auth rõ ràng trong audit?** | Không thấy route “orphan” chính; **History** nên QA nguồn dữ liệu. |

---

## 7) Patch trong session (đã làm)

- `/health` mở rộng metadata `version` + `api_v1_prefix` (đồng bộ ops / smoke).

**Không** refactor lan man; embedding / tool / streaming giữ **roadmap riêng** như ràng buộc.
