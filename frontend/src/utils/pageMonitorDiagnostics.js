/**
 * Chuẩn hoá payload MonitoredPage từ API — tránh undefined khi UI đọc field.
 */

export const SCAN_STATUS_LABELS = {
  pending: 'Đang chờ crawler',
  scanning: 'Đang phân tích nguồn',
  crawling: 'Đang crawl',
  discovering: 'Đang lấy bài gần nhất',
  processing: 'Đang lưu bài viết',
  success: 'Đã crawl xong',
  partial: 'Crawl một phần',
  timeout: 'Crawler timeout',
  blocked: 'Bị nền tảng chặn',
  needs_cookie: 'Cần session/cookie',
  invalid_url: 'URL không hợp lệ',
  parser_failed: 'Parser chưa đọc được',
  no_posts_found: 'Chưa thấy bài/video',
  failed: 'Không truy cập được',
}

export const HEALTH_LABELS = {
  healthy: 'Khỏe',
  degraded: 'Giảm chất lượng',
  crawling: 'Đang crawl',
  blocked: 'Bị chặn / rate limit',
  needs_cookie: 'Cần cookie / session',
  invalid_url: 'URL không hợp lệ',
}

/** Gợi ý hành động theo mã lỗi crawl (đồng bộ backend last_error_code). */
export const ERROR_CODE_HINTS = {
  writer_busy:
    'Crawler đang xử lý job khác. Đợi vài giây rồi bấm « Quét ngay » lại; không cần cookie.',
  profile_metadata_only:
    'Chỉ lấy được metadata profile (ảnh đại diện/tên/kênh), chưa có danh sách video/bài trong HTML. Thử: (1) Bấm Crawl lại sau 1–2 phút; (2) Thêm URL video/post cụ thể nếu có; (3) TikTok/IG lazy-load mạnh — kiểm tra nguồn public và môi trường Crawl4AI/Playwright.',
  parser_failed:
    'Đã tải trang nhưng không trích được feed bài/video từ HTML/JSON nhúng. Thử crawl lại; với IG/TikTok có thể do chặn bot hoặc DOM khác — xem tin nhắn crawl chi tiết phía trên.',
  login_required:
    'Nền tảng trả trang đăng nhập/challenge. Dùng nguồn public khác hoặc (Facebook) cấu hình storage state trong backend — không dán cookie vào frontend.',
  login_wall:
    'Facebook/Instagram trả trang đăng nhập (login wall) với crawler. Cấu hình FACEBOOK_COOKIE hoặc FACEBOOK_STORAGE_STATE trên backend; kiểm tra file storage còn hiệu lực.',
  needs_cookie:
    'Cần session hợp lệ phía backend (Facebook storage state hoặc tương đương). Kiểm tra README_ENV / biến môi trường server.',
  blocked:
    'Có thể rate limit hoặc chặn bot. Giảm tần suất crawl, thử sau, hoặc dùng proxy/session riêng cho môi trường production.',
  discover_failed:
    'Không lấy được danh sách bài từ Facebook (discovery). Kiểm tra URL fanpage/group public và cookie nếu Meta chặn.',
  no_public_posts_found:
    'Facebook không trả feed công khai cho crawler (mbasic + Crawl4AI). Thử: URL đúng fanpage/group public; cấu hình FACEBOOK_COOKIE hoặc FACEBOOK_STORAGE_STATE trên backend; tránh trang chỉ có bài hạn chế hoặc không có post public.',
  invalid_url:
    'URL không nhận dạng được. Dùng link fanpage/group/post đúng định dạng.',
  reddit_credentials_missing:
    'Thiếu REDDIT_CLIENT_ID / REDDIT_CLIENT_SECRET hoặc REDDIT_USER_AGENT. Tạo app trên reddit.com/prefs/apps và thêm biến vào backend/.env — xem README_ENV.md.',
  youtube_api_key_missing:
    'Thiếu YOUTUBE_API_KEY trên backend. Thêm key vào .env và bật YouTube Data API v3 trong Google Cloud Console.',
  youtube_channel_resolve_failed:
    'API không nhận diện được kênh từ URL. Kiểm tra link kênh (youtube.com/@handle, /channel/UC…) hoặc dùng URL một video trên trang YouTube.',
  youtube_no_uploads_playlist:
    'Kênh không có playlist uploads công khai (kênh ẩn hoặc hạn chế). Thử kênh khác hoặc kiểm tra quyền API.',
  crawl_failed: 'Lỗi crawl chung. Xem scan_message và thử « Quét ngay ».',
  timeout_recovered:
    'Lần crawl trước quá lây — hệ thống đã đánh dấu timeout. Bấm Crawl lại; nếu lặp lại, nền tảng có thể chặn hoặc phản hồi chậm.',
}

export function normalizeMonitoredPage(raw) {
  if (!raw || typeof raw !== 'object') {
    return {
      id: null,
      name: '',
      url: '',
      page_type: '',
      total_posts: 0,
      latest_posts_count: 0,
      scan_status: null,
      scan_message: null,
      scan_found_count: 0,
      scan_started_at: null,
      scan_finished_at: null,
      last_scanned_at: null,
      last_success_at: null,
      crawl_duration_seconds: null,
      last_error_code: null,
      health_status: null,
      monitor_interval_minutes: 3,
      is_active: true,
      positive_count: 0,
      negative_count: 0,
      neutral_count: 0,
      risk_level: 'LOW',
      is_demo_data: false,
      comments_count_24h: 0,
      negative_comments_24h: 0,
      negative_ratio_24h: null,
    }
  }
  return {
    ...raw,
    total_posts: Number(raw.total_posts) || 0,
    latest_posts_count: Number(raw.latest_posts_count) || 0,
    scan_found_count: Number(raw.scan_found_count) || 0,
    is_demo_data: Boolean(raw.is_demo_data),
    crawl_duration_seconds:
      raw.crawl_duration_seconds != null ? Number(raw.crawl_duration_seconds) : null,
    comments_count_24h: Number(raw.comments_count_24h) || 0,
    negative_comments_24h: Number(raw.negative_comments_24h) || 0,
    negative_ratio_24h:
      raw.negative_ratio_24h != null && raw.negative_ratio_24h !== ''
        ? Number(raw.negative_ratio_24h)
        : null,
  }
}

export function formatDateTimeVi(iso) {
  if (!iso) return null
  try {
    return new Date(iso).toLocaleString('vi-VN')
  } catch {
    return String(iso)
  }
}

export function formatDurationSeconds(sec) {
  if (sec == null || Number.isNaN(Number(sec))) return null
  const s = Number(sec)
  if (s < 60) return `${Math.round(s)} giây`
  const m = Math.floor(s / 60)
  const r = Math.round(s % 60)
  return r ? `${m} phút ${r} giây` : `${m} phút`
}

/** Tooltip/badge cho partial vs success */
export function outcomeBadge(scanStatus, lastErrorCode) {
  const st = String(scanStatus || '').toLowerCase()
  if (st === 'success') return { label: 'Hoàn thành', variant: 'success' }
  if (st === 'partial') return { label: 'Một phần', variant: 'partial' }
  if (['scanning', 'discovering', 'processing', 'crawling', 'pending'].includes(st)) {
    return { label: 'Đang chạy', variant: 'running' }
  }
  if (st === 'failed' || lastErrorCode) return { label: 'Lỗi / cần xử lý', variant: 'error' }
  return { label: 'Không rõ', variant: 'muted' }
}

export function errorCodeHint(code) {
  if (!code) return ''
  return ERROR_CODE_HINTS[code] || ''
}
