# Trung tâm điều hành (Command Center) — Reputa FE

Tài liệu ngắn cho dev / pilot: **một nguồn sự thật** về kỳ thời gian (`days`), brief (`hours`), **chủ đề thương hiệu** (`topicId`), **đối thủ benchmark** (`competitorId`) trên URL, primitives UI, và hợp đồng lỗi API.

## 1. Context + URL

- **Provider:** `CommandCenterProvider` trong `App.jsx` (bọc bên trong `BrowserRouter` để dùng `useSearchParams`).
- **Query:** `?days=…`, `?topicId=`, `?competitorId=`, `?hours=…` (brief) — cùng `buildUrl` khi đổi màn.
- **API JS:** `useCommandCenter()` → `{ days, hours, topicId, competitorId, setDays, setHours, setTopicId, setCompetitorId, buildUrl }`.
- **`buildUrl(path, { days?, hours?, topicId?, competitorId?, extra? })`:** tạo đường dẫn giữ kỳ, digest `hours`, chủ đề, và đối thủ (báo cáo so sánh). `competitorId: null` xóa khỏi query; không ghi đè thì theo context.
- **Màn đồng bộ:** `Dashboard`, `Digest` (Journey + brief, **hours** trên URL + `getDailyDigest` trong `api.js`), `Alerts`, `Reports`, `Topics` (CTA + feed), `History` (Journey), `News` (đồng bộ `topicId` từ route khi mở `/topics/:id/news`).
- **Dashboard:** mọi `Link` CTA ưu tiên `buildUrl` (cùng `days` / `topicId` / `hours`); mốc **Cập nhật lúc** = thời điểm fetch thành công (client); nút **Làm mới** = gọi lại tổng hợp (giữ kỳ), thanh mảnh ở đỉnh màn hình khi `refreshing` thay vì thay cả nội dung.
- **Digest:** cửa sổ tóm tắt = `hours` (search params); tải qua `getDailyDigest({ hours, refresh })` — `refresh: true` bỏ cache phía server (xem `backend/api/digest.py`).
- **Reports (benchmark SoV):** đổi `days` / `topicId` / `competitorId` sẽ **làm mờ số cũ** (banner) và cần **Tạo báo cáo lại**; khi tạo mới, kết quả cũ bị xóa tới khi tải xong — tránh dùng SoV kỳ cũ với kỳ mới. Chia sẻ cấu hình: `?days=&topicId=&competitorId=`.
- **Cảnh báo:** `?tab=alerts` (mặc định) hoặc `?tab=notifications` — tab «Thông báo in-app» dùng `GET /alerts/notifications` (khác `GET /alerts/active`); chuông Layout deeplink tới `buildUrl('/alerts', { extra: { tab: 'notifications' } })`.
## 2. Primitives (`src/components/product/ProductPrimitives.jsx`)

| Tên | Vai trò |
|-----|--------|
| `PageHeader` | Hero thống nhất (lớp `hero` + glow). |
| `Section` / `SectionCard` | Khối nội dung bo góc. |
| `PeriodSelect` | 7 / 14 / 30 / 90 ngày — cặp với `setDays` từ context. |
| `FilterBar` | Hàng bộ lọc. |
| `EmptyState`, `ErrorState`, `ErrorBanner`, `LoadingState`, `SkeletonList` | Trạng thái & skeleton. |
| `AIStatusRibbon` | Trạng thái tóm tắt tự động/ lỗi/ giới hạn/ `ai_notice` — **nhãn trung tính**, text theo `meta` + `next_retry_at` (tránh bịa tên mô hình khi chưa có từ BE). |
| `JourneyLinks` | CTA 1 bước tới bước kế — **nhận `to` đã từ `buildUrl`**. |
| `ExecutiveInsightRibbon` | Dưới `PageHeader` (Dashboard): map `insight_mode` từ `executive_summary` (BE) — mặc định rule-based, không gắn nhãn LLM nếu BE không trả. |
| `ProductMetricCard` | Thẻ số thống nhất. |
| `PilotCallout` / `PRODUCT_FEATURE_FLAGS` | Copy «bản pilot» — không bịa tính năng trả phí. |

## 3. Lỗi mạng (`api.js`)

- `getApiErrorMessage(error, fallback)`: 401 / 403 / 404 / 429 / 5xx / timeout / `detail` FastAPI.

## 4. Map nhanh trang → API (v1)

| Trang | Endpoint chính (prefix `/api/v1`) |
|--------|-----------------------------------|
| Dashboard | Tổng hợp (dashboard, report, alerts) |
| Brief | `getDailyDigest` → `GET /digest/daily?hours=…&refresh=` |
| Cảnh báo | `GET` alerts, advice |
| Báo cáo | `getBusinessInsights` (topics + days) |
| Chủ đề / News | `GET /topics`, `/news/...` |
| Lịch sử | `GET /analyze/history`, `GET /analyze-url/history`, roundup |
| RAG / Monitor / Crawl | theo `api.js` (không giả endpoint). |

Cập nhật file này khi thêm route mới hoặc đổi contract query.
