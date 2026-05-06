import axios from 'axios'

export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8001/api/v1'
export const API_ORIGIN = new URL(API_BASE_URL).origin

const api = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
  },
  timeout: 30000, // 30 seconds timeout
})

/** Axios riêng — không gắn interceptor — dùng xác thực /auth/me khi gặp 401 nghiệp vụ. */
const authProbe = axios.create({
  baseURL: API_BASE_URL,
  headers: { 'Content-Type': 'application/json' },
  timeout: 20000,
})

let authMeCheckPromise = null
/** Chỉ trả true khi /auth/me xác nhận token hết hạn/sai (401). Lỗi mạng → false (không logout). */
async function isSessionRejectedByServer() {
  const token = localStorage.getItem('token')
  if (!token) return true
  if (authMeCheckPromise) return authMeCheckPromise
  authMeCheckPromise = authProbe
    .get('/auth/me', { headers: { Authorization: `Bearer ${token}` } })
    .then(() => false)
    .catch((e) => {
      if (e.response?.status === 401) return true
      return false
    })
    .finally(() => {
      authMeCheckPromise = null
    })
  return authMeCheckPromise
}

// Request interceptor to add token
api.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem('token')
    if (token) {
      config.headers.Authorization = `Bearer ${token}`
    }
    return config
  },
  (error) => {
    return Promise.reject(error)
  }
)

// Response interceptor: 401 — chỉ xóa phiên khi /auth/me cũng trả 401 (token thật sự hết hạn).
// Tránh logout do lỗi upstream/proxy/endpoint lẻ hoặc nhầm status.
api.interceptors.response.use(
  (response) => response,
  async (error) => {
    if (import.meta.env.DEV) {
      console.error('API Error:', {
        url: error.config?.url,
        method: error.config?.method,
        status: error.response?.status,
        data: error.response?.data,
        message: error.message
      })
    }

    if (error.response?.status === 401) {
      const path = String(error.config?.url || '')
      if (path.includes('/auth/login')) {
        return Promise.reject(error)
      }
      const bad = await isSessionRejectedByServer()
      if (bad) {
        try {
          localStorage.removeItem('token')
          localStorage.removeItem('user')
          delete api.defaults.headers.common['Authorization']
        } catch { /* ignore */ }
        if (!window.location.pathname.includes('/login') && !window.location.pathname.includes('/register')) {
          window.location.href = '/login'
        }
      } else if (import.meta.env.DEV) {
        console.warn(
          '[api] 401 on',
          path,
          '— /auth/me vẫn hợp lệ, giữ phiên (có thể lỗi từng API hoặc race).',
        )
      }
    }
    return Promise.reject(error)
  }
)

// Auth APIs
export const login = async (email, password) => {
  const response = await api.post('/auth/login', { email, password })
  return response.data
}

export const register = async (userData) => {
  const response = await api.post('/auth/register', userData)
  return response.data
}

export const getCurrentUser = async () => {
  const response = await api.get('/auth/me')
  return response.data
}

// Topics APIs
export const getTopics = async () => {
  const response = await api.get('/topics')
  return response.data
}

export const getTopic = async (topicId) => {
  const response = await api.get(`/topics/${topicId}`)
  return response.data
}

export const createTopic = async (topicData) => {
  const response = await api.post('/topics', topicData)
  return response.data
}

export const updateTopic = async (topicId, topicData) => {
  const response = await api.put(`/topics/${topicId}`, topicData)
  return response.data
}

export const deleteTopic = async (topicId) => {
  await api.delete(`/topics/${topicId}`)
}

// News APIs
export const getNews = async (topicId, params = {}) => {
  const response = await api.get(`/news/topics/${topicId}`, { params })
  return response.data
}

export const getTopicNewsInsights = async (topicId, params = {}) => {
  const response = await api.get(`/news/topics/${topicId}/insights`, { params })
  return response.data
}

export const exportNewsCsv = async (topicId) => {
  const response = await api.get(`/news/topics/${topicId}/export`, {
    responseType: 'blob',
  })
  return response.data
}

export const exportNewsExcel = async (topicId) => {
  const response = await api.get(`/news/topics/${topicId}/export/excel`, {
    responseType: 'blob',
  })
  return response.data
}

export const exportNewsPdf = async (topicId) => {
  const response = await api.get(`/news/topics/${topicId}/export/pdf`, {
    responseType: 'blob',
  })
  return response.data
}

export const createNews = async (topicId, data, model = '') => {
  const params = model ? { model } : undefined
  const response = await api.post(`/news/topics/${topicId}`, data, { params })
  return response.data
}

export const getNewsArticle = async (articleId) => {
  const response = await api.get(`/news/${articleId}`)
  return response.data
}

export const getNewsArticleDetail = async (articleId, params = {}) => {
  const response = await api.get(`/news/${articleId}/detail`, {
    params: { with_article_flow: true, ...params },
    timeout: 180000,
  })
  return response.data
}

export const updateNewsArticle = async (articleId, data) => {
  const response = await api.put(`/news/${articleId}`, data)
  return response.data
}

// Statistics APIs (topics/news)
export const getDashboardStats = async (days = 30) => {
  const response = await api.get('/statistics/dashboard', { params: { days } })
  return response.data
}

export const getAnalysisReport = async (params = {}) => {
  const response = await api.get('/reports/analysis', { params })
  return response.data
}

export const getBusinessInsights = async (params = {}) => {
  const response = await api.get('/reports/business-insights', { params })
  return response.data
}


export const getAnalysisModels = async () => {
  try {
    const response = await api.get('/analyze/models')
    const models = response.data?.models || {}
    return Object.keys(models).map((id) => ({
      id,
      name: id === 'phobert' ? 'PhoBERT' : id === 'xlmr' ? 'XLM-RoBERTa' : id,
    }))
  } catch {
    return [
      { id: 'phobert', name: 'PhoBERT' },
      { id: 'xlmr', name: 'XLM-RoBERTa' },
    ]
  }
}

// Analysis History
export const analyzeAndSave = async (payload, model = '') => {
  const params = model ? { model } : undefined
  const response = await api.post('/analyze/record', payload, { params })
  return response.data
}

export const analyzeAndSaveBulk = async (items, model = '') => {
  const params = model ? { model } : undefined
  const response = await api.post('/analyze/record/bulk', items, { params })
  return response.data
}

export const getAnalysisHistory = async (params = {}) => {
  const response = await api.get('/analyze/history', { params })
  return response.data
}

export const deleteAnalysisHistoryItem = async (historyId) => {
  const response = await api.delete(`/analyze/history/${historyId}`)
  return response.data
}

export const deleteAnalysisHistoryBulk = async (ids) => {
  const response = await api.delete('/analyze/history', { data: { ids } })
  return response.data
}

export const deleteAllAnalysisHistory = async () => {
  const response = await api.delete('/analyze/history', { params: { delete_all: true } })
  return response.data
}

export const postAnalysisHistoryRoundup = async (days = 7) => {
  const response = await api.post('/analyze/history/roundup', {}, { params: { days }, timeout: 45000 })
  return response.data
}

export const getAnalysisDashboard = async (days = 30) => {
  const response = await api.get('/analyze/dashboard', { params: { days } })
  return response.data
}

export const crawlEcom = async (payload) => {
  const response = await api.post('/crawl/ecommerce', payload)
  return response.data
}

export const crawlUrl = async (payload) => {
  const response = await api.post('/crawl/url', payload)
  return response.data
}

export const crawlRss = async (payload) => {
  const response = await api.post('/crawl/rss', payload)
  return response.data
}

export const crawlCrawl4aiUrl = async (payload) => {
  const response = await api.post('/crawl/crawl4ai/url', payload)
  return response.data
}

export const crawlCrawl4aiReviews = async (payload) => {
  const response = await api.post('/crawl/crawl4ai/reviews', payload)
  return response.data
}

export const crawlRun = async (payload) => {
  const urls = payload?.urls || []
  const hasFb = Array.isArray(urls) && urls.some(
    (u) => typeof u === 'string' && (u.includes('facebook.com') || u.includes('fb.com'))
  )
  const response = await api.post('/crawl/run', payload, {
    timeout: hasFb ? 600000 : 300000, // Facebook Crawl4AI có thể ~8 phút
  })
  return response.data
}

export const setupMonitoringTopic = async (payload, options = {}) => {
  const timeout = Number(options.timeoutMs || 0) > 0 ? Number(options.timeoutMs) : 600000
  const response = await api.post('/crawl/monitoring/setup', payload, {
    timeout, // news deep-monitor can take several minutes
  })
  return response.data
}

export const getMonitoringTopics = async (params = {}) => {
  const response = await api.get('/crawl/monitoring/topics', { params })
  return response.data
}

export const refreshMonitoringTopic = async (topicId, options = {}) => {
  const timeout = Number(options.timeoutMs || 0) > 0 ? Number(options.timeoutMs) : 600000
  const response = await api.post(`/crawl/monitoring/topics/${topicId}/refresh`, null, {
    timeout,
  })
  return response.data
}

export const getMonitoringTopicContent = async (topicId, params = {}) => {
  const response = await api.get(`/crawl/monitoring/topics/${topicId}/content`, { params })
  return response.data
}

export const getMonitoringTopicDebugRuns = async (topicId, params = {}) => {
  const response = await api.get(`/crawl/monitoring/topics/${topicId}/debug`, { params })
  return response.data
}

export const getRagChatTopics = async (params = {}) => {
  const response = await api.get('/rag-chat/topics', { params })
  return response.data
}

export const askRagChat = async (payload, requestConfig = {}) => {
  const response = await api.post('/rag-chat/query', payload, {
    timeout: requestConfig.timeout ?? 60000,
    signal: requestConfig.signal,
  })
  return response.data
}

export const getArticles = async (params = {}) => {
  const response = await api.get('/news/articles', { params })
  return response.data
}

export const getActiveAlerts = async (params = {}) => {
  const response = await api.get('/alerts/active', { params })
  return response.data
}

/** Chẩn đoán vì sao chủ đề chưa kích hoạt cảnh báo (không ghi DB). */
export const getAlertsReadiness = async (params = {}) => {
  const response = await api.get('/alerts/readiness', { params })
  return response.data
}

/** Chạy cùng logic scheduler ngay lập tức (sau crawl / khi cần). */
export const postEvaluateAlertsNow = async () => {
  const response = await api.post('/alerts/evaluate-now')
  return response.data
}

/** Phân tích cảnh báo nóng theo comment (cache server, có refresh). */
export const getHeatAlertInsight = async (params = {}) => {
  const response = await api.get('/alerts/heat-insight', {
    params,
    timeout: 90000,
  })
  return response.data
}

export const getDashboardSummary = async (days = 30) => {
  const response = await api.get('/dashboard/summary', { params: { days } })
  return response.data
}

export const getDashboardCommandCenter = async (params = {}) => {
  const response = await api.get('/dashboard/command-center', { params })
  return response.data
}

/**
 * Daily digest — `refresh: true` bỏ cache phía server (vẫn tuân circuit LLM).
 * @param {{ hours?: number, refresh?: boolean }} opts
 */
export const getDailyDigest = async (opts = {}) => {
  const hours = Math.max(1, Math.min(168, Number(opts.hours) || 24))
  const params = { hours }
  if (opts.refresh) params.refresh = true
  const response = await api.get('/digest/daily', { params })
  return response.data
}

export const getSources = async () => {
  const response = await api.get('/news/sources')
  return response.data
}

export const getTopicStatistics = async (topicId, days = 30) => {
  const response = await api.get(`/statistics/topics/${topicId}`, {
    params: { days }
  })
  return response.data
}

export const analyzeSentiment = async (text, model = '') => {
  const params = model ? { model } : undefined
  const response = await api.post('/analyze', { text }, { params })
  return response.data
}

// AI PR Advisor — response { advisory: object, source: 'gemini' | 'mock' }
export const getAlertAdvice = async (topicId, { days = 7 } = {}) => {
  const response = await api.post(`/alerts/topics/${topicId}/advise`, {}, {
    params: { window_days: days },
  })
  return response.data
}

export const getPageMonitorAlertAdvice = async (pageId, { days = 7 } = {}) => {
  const response = await api.post(`/alerts/page-monitor/${pageId}/advise`, {}, {
    params: { window_days: days },
  })
  return response.data
}

/** Ẩn cảnh báo khỏi danh sách /active (chủ đề: có hạn; MXH: đánh dấu đã xử lý). */
export const dismissActiveAlert = async (payload) => {
  const response = await api.post('/alerts/active/dismiss', payload)
  return response.data
}

// Benchmark
export const getBenchmarkStats = async (topicId1, topicId2, days = 30) => {
  const response = await api.get('/statistics/benchmark', { params: { topic_id_1: topicId1, topic_id_2: topicId2, days } })
  return response.data
}

/** Trạng thái job nền (đề tài: giám sát & cảnh báo tự động) — GET /health, không JWT. */
export const getHealthAutomation = async () => {
  const response = await axios.get(`${API_ORIGIN}/health`, { timeout: 12000 })
  return response.data
}

// Toggle autopilot for a topic
export const toggleTopicAutopilot = async (topicId) => {
  const response = await api.post(`/topics/${topicId}/toggle-autopilot`)
  return response.data
}

// Analyze URL
export const analyzeUrl = async (payload) => {
  // Crawl (có thể tới 60s) + bình luận + nhiều bước AI — tổng thời gian dễ vượt 2 phút.
  const response = await api.post('/analyze-url', payload, { timeout: 240000 })
  return response.data
}

export const getUrlAnalysisHistory = async (params = {}) => {
  const response = await api.get('/analyze-url/history', { params })
  return response.data
}

export const getUrlAnalysisHistoryDetail = async (historyId) => {
  const response = await api.get(`/analyze-url/history/${historyId}`)
  return response.data
}

export const deleteUrlAnalysisHistoryItem = async (historyId) => {
  const response = await api.delete(`/analyze-url/history/${historyId}`)
  return response.data
}

/** @param {number[]} ids */
export const deleteUrlAnalysisHistoryBulk = async (ids) => {
  const response = await api.delete('/analyze-url/history', { data: { ids } })
  return response.data
}

export const deleteAllUrlAnalysisHistory = async () => {
  const response = await api.delete('/analyze-url/history', {
    params: { delete_all: true },
  })
  return response.data
}

// Notifications
export const getNotifications = async (params = {}) => {
  const response = await api.get('/alerts/notifications', { params })
  return response.data
}

export const getUnreadNotificationCount = async () => {
  const response = await api.get('/alerts/notifications/unread-count')
  return response.data
}

export const markNotificationRead = async (id) => {
  const response = await api.post(`/alerts/notifications/${id}/read`)
  return response.data
}

export const markAllNotificationsRead = async () => {
  const response = await api.post('/alerts/notifications/read-all')
  return response.data
}

// Sentiment Timeline
export const getTopicTimeline = async (topicId, params = {}) => {
  const response = await api.get(`/statistics/topics/${topicId}/timeline`, { params })
  return response.data
}

// ========== Page Monitor APIs ==========

export const getPageMonitorSchedulerStatus = async () => {
  const response = await api.get('/monitor/scheduler/status')
  return response.data
}

export const getPageMonitorCrawlerHealth = async () => {
  const response = await api.get('/monitor/crawler/health')
  return response.data
}

export const pausePageMonitorScheduler = async () => {
  const response = await api.post('/monitor/scheduler/pause')
  return response.data
}

export const resumePageMonitorScheduler = async () => {
  const response = await api.post('/monitor/scheduler/resume')
  return response.data
}

export const runPageMonitorSchedulerNow = async () => {
  const response = await api.post('/monitor/scheduler/run-now')
  return response.data
}

export const getMonitoredPages = async () => {
  const response = await api.get('/monitor/pages')
  return response.data
}

export const createMonitoredPage = async (payload) => {
  const response = await api.post('/monitor/pages', payload, { timeout: 60000 })
  return response.data
}

export const getMonitoredPage = async (pageId) => {
  const response = await api.get(`/monitor/pages/${pageId}`)
  return response.data
}

export const updateMonitoredPage = async (pageId, payload) => {
  const response = await api.put(`/monitor/pages/${pageId}`, payload)
  return response.data
}

export const deleteMonitoredPage = async (pageId) => {
  const response = await api.delete(`/monitor/pages/${pageId}`)
  return response.data
}

export const refreshMonitoredPage = async (pageId) => {
  const response = await api.post(`/monitor/pages/${pageId}/refresh`, null, { timeout: 20000 })
  return response.data
}

export const repairMonitoredPage = async (pageId, maxPosts = 30) => {
  const response = await api.post(`/monitor/pages/${pageId}/repair`, null, {
    params: { max_posts: maxPosts },
    timeout: 20000,
  })
  return response.data
}

/** Chờ quét nền có kết quả/trạng thái rõ ràng — dùng sau refresh / thêm trang. */
export const pollMonitoredPageUntilScanned = async (
  pageId,
  previousLastScanned = null,
  { intervalMs = 2000, maxWaitMs = 240000, firstRun = false } = {},
) => {
  const prev = previousLastScanned ?? ''
  const effectiveMax = firstRun ? Math.min(maxWaitMs, 120000) : maxWaitMs
  const effectiveInterval = firstRun ? Math.min(Math.max(intervalMs, 2000), 5000) : intervalMs
  const start = Date.now()
  while (Date.now() - start < effectiveMax) {
    const p = await getMonitoredPage(pageId)
    const ts = p.last_scanned_at || ''
    const status = String(p.scan_status || '').toLowerCase()
    const terminal = ['success', 'partial', 'failed', 'timeout', 'blocked', 'needs_cookie', 'invalid_url', 'parser_failed', 'no_posts_found']
    if (terminal.includes(status)) return p
    if ((p.scan_found_count || 0) > 0 || (p.total_posts || 0) > 0) return p
    if (ts && ts !== prev) return p
    await new Promise((r) => setTimeout(r, effectiveInterval))
  }
  return getMonitoredPage(pageId)
}

/** Gói AI Social Monitor (Gemini tùy chọn) — không chặn crawl. */
export const getMonitorPageAiInsights = async (pageId) => {
  const response = await api.get(`/monitor/pages/${pageId}/ai-insights`, { timeout: 25000 })
  return response.data
}

export const getMonitoredPagePosts = async (pageId, params = {}) => {
  const response = await api.get(`/monitor/pages/${pageId}/posts`, { params })
  return response.data
}

export const getMonitoredPostDetail = async (pageId, postId, params = {}, requestConfig = {}) => {
  const response = await api.get(`/monitor/pages/${pageId}/posts/${postId}`, {
    params,
    timeout: requestConfig.timeout ?? 120000,
  })
  return response.data
}

export const draftMonitoredPostReply = async (pageId, postId, payload = {}) => {
  const response = await api.post(`/monitor/pages/${pageId}/posts/${postId}/reply-draft`, payload, {
    timeout: 60000,
  })
  return response.data
}

export const getMonitoredPageStats = async (pageId, days = 30) => {
  const response = await api.get(`/monitor/pages/${pageId}/stats`, { params: { days } })
  return response.data
}

/** Field helpers + copy gợi ý lỗi crawl — dùng chung PageMonitor / PageDetail. */
export {
  normalizeMonitoredPage,
  formatDateTimeVi,
  formatDurationSeconds,
  errorCodeHint,
  outcomeBadge,
  HEALTH_LABELS,
  SCAN_STATUS_LABELS,
  ERROR_CODE_HINTS,
} from '../utils/pageMonitorDiagnostics'

/** Lỗi nghiệp vụ thống nhất cho toast/banner (đối chiếu HTTP + Axios). */
export function getApiErrorMessage(error, fallback = 'Có lỗi xảy ra. Vui lòng thử lại.') {
  if (!error) return fallback
  const status = error.response?.status
  const data = error.response?.data
  const detail = data?.detail
  if (typeof detail === 'string' && detail.trim()) return detail
  if (Array.isArray(detail) && detail.length) {
    const parts = detail.map((d) => (typeof d === 'string' ? d : d?.msg || d?.message || String(d)))
    if (parts.some(Boolean)) return parts.filter(Boolean).join(' — ')
  }
  if (data?.message && typeof data.message === 'string') return data.message
  if (error.code === 'ECONNABORTED' || String(error.message || '').toLowerCase().includes('timeout')) {
    return 'Hết thời gian chờ máy chủ. Kiểm tra mạng hoặc thử lại.'
  }
  if (status === 429) return 'Quá nhiều yêu cầu. Thử lại sau vài giây.'
  if (status === 403) return 'Bạn không có quyền thực hiện thao tác này.'
  if (status === 401) return 'Phiên đăng nhập không hợp lệ hoặc đã hết hạn.'
  if (status === 404) return 'Không tìm thấy tài nguyên.'
  if (status != null && status >= 500) return 'Máy chủ tạm lỗi. Thử lại sau.'
  return fallback
}

export default api
