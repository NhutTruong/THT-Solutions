import { useState, useEffect, useCallback, useMemo } from 'react'
import { useParams, Link } from 'react-router-dom'
import {
  ArrowLeft, RefreshCw, Settings, ExternalLink, MessageCircle,
  TrendingUp, TrendingDown, Minus, AlertTriangle, Clock, Eye,
  Shield, ShieldAlert, ShieldCheck, ShieldX, Loader2, BarChart3, Sparkles,
} from 'lucide-react'
import { AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, PieChart, Pie, Cell } from 'recharts'
import {
  getMonitoredPage, getMonitoredPagePosts, getMonitoredPageStats,
  refreshMonitoredPage, repairMonitoredPage, updateMonitoredPage, pollMonitoredPageUntilScanned,
  getMonitorPageAiInsights,
  normalizeMonitoredPage,
  formatDateTimeVi,
  formatDurationSeconds,
  errorCodeHint,
  outcomeBadge,
  HEALTH_LABELS,
  SCAN_STATUS_LABELS,
} from '../services/api'

const INTERVAL_OPTIONS = [1, 2, 3, 5, 10, 15, 20, 25, 30]

const RISK_CONFIG = {
  LOW: { icon: ShieldCheck, color: 'text-emerald-600', bg: 'bg-emerald-50', border: 'border-emerald-200', label: 'An toàn' },
  MEDIUM: { icon: Shield, color: 'text-amber-600', bg: 'bg-amber-50', border: 'border-amber-200', label: 'Trung bình' },
  HIGH: { icon: ShieldAlert, color: 'text-orange-600', bg: 'bg-orange-50', border: 'border-orange-200', label: 'Cao' },
  CRITICAL: { icon: ShieldX, color: 'text-red-600', bg: 'bg-red-50', border: 'border-red-200', label: 'Nghiêm trọng' },
}

const SENTIMENT_COLORS = { positive: '#10b981', neutral: '#94a3b8', negative: '#ef4444' }
const PIE_COLORS = ['#10b981', '#94a3b8', '#ef4444']

const QUALITY_BADGE = {
  ok: { label: 'Đủ nội dung', cls: 'bg-emerald-50 text-emerald-700 border-emerald-200' },
  missing_content: { label: 'Thiếu nội dung', cls: 'bg-rose-50 text-rose-700 border-rose-200' },
  missing_comments: { label: 'Thiếu comment', cls: 'bg-amber-50 text-amber-700 border-amber-200' },
  repaired: { label: 'Đã sửa', cls: 'bg-indigo-50 text-indigo-700 border-indigo-200' },
  unknown: { label: 'Chưa xác định', cls: 'bg-slate-50 text-slate-600 border-slate-200' },
}

const PLATFORM_LABEL_VI = {
  youtube: 'YouTube (API)',
  facebook: 'Facebook',
  instagram: 'Instagram',
  tiktok: 'TikTok',
}

function platformLabelVi(p) {
  const key = String(p || '').toLowerCase()
  return PLATFORM_LABEL_VI[key] || (p ? String(p) : '')
}

const HEALTH_PANEL_CLS = {
  healthy: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  degraded: 'bg-amber-50 text-amber-900 border-amber-200',
  crawling: 'bg-blue-50 text-blue-800 border-blue-200',
  blocked: 'bg-rose-50 text-rose-800 border-rose-200',
  needs_cookie: 'bg-purple-50 text-purple-800 border-purple-200',
  invalid_url: 'bg-slate-100 text-slate-700 border-slate-200',
}

const OUTCOME_BADGE_CLS = {
  success: 'bg-emerald-100 text-emerald-900 border-emerald-200',
  partial: 'bg-amber-100 text-amber-900 border-amber-200',
  running: 'bg-blue-100 text-blue-900 border-blue-200',
  error: 'bg-rose-100 text-rose-900 border-rose-200',
  muted: 'bg-slate-100 text-slate-700 border-slate-200',
}

/** Ưu tiên ảnh có cấu trúc từ API; fallback image_urls. */
function postThumbnailUrl(post) {
  const items = Array.isArray(post?.media_items) ? post.media_items : []
  const img = items.find((x) => x?.url && ['image', 'thumbnail'].includes(x.type))
  if (img?.url) return img.url
  const fallbackVid = items.find((x) => x?.url && x.type === 'video')
  const legacy = Array.isArray(post?.image_urls) ? post.image_urls : []
  if (!legacy.length && fallbackVid?.url) return fallbackVid.url
  return legacy[0] || null
}

const SCAN_STATUS_CONFIG = {
  pending: { label: 'Đang chờ crawler', cls: 'bg-slate-50 text-slate-700 border-slate-200' },
  scanning: { label: 'Đang phân tích nguồn', cls: 'bg-blue-50 text-blue-700 border-blue-200' },
  crawling: { label: 'Đang crawl', cls: 'bg-blue-50 text-blue-700 border-blue-200' },
  discovering: { label: 'Đang lấy bài gần nhất', cls: 'bg-indigo-50 text-indigo-700 border-indigo-200' },
  processing: { label: 'Đang lưu bài viết', cls: 'bg-amber-50 text-amber-700 border-amber-200' },
  success: { label: 'Đã crawl xong', cls: 'bg-emerald-50 text-emerald-700 border-emerald-200' },
  partial: { label: 'Crawl một phần', cls: 'bg-amber-50 text-amber-700 border-amber-200' },
  timeout: { label: 'Crawler timeout', cls: 'bg-orange-50 text-orange-700 border-orange-200' },
  blocked: { label: 'Bị nền tảng chặn', cls: 'bg-rose-50 text-rose-700 border-rose-200' },
  needs_cookie: { label: 'Cần session/cookie', cls: 'bg-purple-50 text-purple-700 border-purple-200' },
  invalid_url: { label: 'URL không hợp lệ', cls: 'bg-slate-50 text-slate-700 border-slate-200' },
  parser_failed: { label: 'Parser chưa đọc được', cls: 'bg-orange-50 text-orange-700 border-orange-200' },
  no_posts_found: { label: 'Chưa thấy bài/video', cls: 'bg-amber-50 text-amber-700 border-amber-200' },
  failed: { label: 'Không truy cập được', cls: 'bg-rose-50 text-rose-700 border-rose-200' },
}

export default function PageDetail() {
  const { pageId } = useParams()
  const [page, setPage] = useState(null)
  const [posts, setPosts] = useState([])
  const [stats, setStats] = useState(null)
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [repairing, setRepairing] = useState(false)
  const [sort, setSort] = useState('newest')
  const [showSettings, setShowSettings] = useState(false)
  const [settingsForm, setSettingsForm] = useState({})
  const [loadError, setLoadError] = useState('')
  const [actionError, setActionError] = useState('')
  const [aiPack, setAiPack] = useState(null)
  const [aiLoading, setAiLoading] = useState(false)
  const [aiError, setAiError] = useState('')

  const fetchData = useCallback(async () => {
    try {
      const [pageData, postsData, statsData] = await Promise.all([
        getMonitoredPage(pageId),
        getMonitoredPagePosts(pageId, { sort, limit: 50 }),
        getMonitoredPageStats(pageId, 30),
      ])
      setPage(normalizeMonitoredPage(pageData))
      setPosts(postsData || [])
      setStats(statsData)
      setSettingsForm({
        monitor_interval_minutes: pageData.monitor_interval_minutes,
        retention_days: pageData.retention_days,
        max_posts_per_scan: pageData.max_posts_per_scan,
        auto_repair_enabled: pageData.auto_repair_enabled ?? true,
      })
      setLoadError('')
    } catch (err) {
      setLoadError(err?.response?.data?.detail || 'Không tải được dữ liệu nguồn giám sát.')
    } finally { setLoading(false) }
  }, [pageId, sort])

  useEffect(() => { fetchData() }, [fetchData])

  useEffect(() => {
    if (!pageId || !page || (page.total_posts || 0) < 1) {
      setAiPack(null)
      return
    }
    let cancelled = false
    setAiLoading(true)
    setAiError('')
    getMonitorPageAiInsights(pageId)
      .then((data) => {
        if (!cancelled) setAiPack(data)
      })
      .catch((err) => {
        if (!cancelled) {
          const demo = page?.is_demo_data
          if (err?.code === 'ECONNABORTED' || err?.message?.includes?.('timeout')) {
            setAiError(
              demo
                ? 'Hết thời gian chờ gói insight demo — thử làm mới trang; số liệu bài/BL mẫu vẫn trên trang này.'
                : 'Gói insight AI hết thời gian chờ — bảng số liệu và bài viết bên dưới vẫn từ dữ liệu crawl thật.',
            )
          } else {
            setAiError(
              demo
                ? 'Không tải được gói insight demo. Bảng thống kê và bài viết mẫu vẫn hiển thị bên dưới.'
                : 'Gói AI tạm không tải được (quota Gemini hoặc lỗi máy chủ). Nội dung bài và thống kê không phụ thuộc AI.',
            )
          }
        }
      })
      .finally(() => {
        if (!cancelled) setAiLoading(false)
      })
    return () => { cancelled = true }
  }, [pageId, page?.total_posts, page?.is_demo_data])

  const handleRefresh = async () => {
    setRefreshing(true)
    try {
      const prevTs = page?.last_scanned_at || null
      await refreshMonitoredPage(pageId)
      await pollMonitoredPageUntilScanned(pageId, prevTs)
      await fetchData()
      setActionError('')
    } catch (err) {
      setActionError(err?.response?.data?.detail || 'Không thể quét nguồn lúc này. Vui lòng thử lại sau.')
    }
    finally { setRefreshing(false) }
  }

  const handleRepairData = async () => {
    setRepairing(true)
    try {
      const prevTs = page?.last_scanned_at || null
      await repairMonitoredPage(pageId, 40)
      await pollMonitoredPageUntilScanned(pageId, prevTs, { intervalMs: 2500, maxWaitMs: 300000 })
      await fetchData()
      setActionError('')
    } catch (err) {
      setActionError(err?.response?.data?.detail || 'Không thể sửa dữ liệu rỗng lúc này.')
    } finally {
      setRepairing(false)
    }
  }

  const handleSaveSettings = async () => {
    try {
      const updated = await updateMonitoredPage(pageId, settingsForm)
      setPage(normalizeMonitoredPage(updated))
      setShowSettings(false)
      setActionError('')
    } catch (err) {
      setActionError(err?.response?.data?.detail || 'Không thể lưu cài đặt nguồn giám sát.')
    }
  }

  const displayedPosts = posts || []
  const cleanDataRate = useMemo(() => {
    const total = displayedPosts.length
    if (!total) return 0
    const cleanCount = displayedPosts.filter((p) => ['ok', 'repaired'].includes(p.data_quality_status)).length
    return Math.round((cleanCount / total) * 100)
  }, [displayedPosts])

  if (loading) {
    return (
      <div className="flex items-center justify-center h-64">
        <Loader2 className="w-8 h-8 text-indigo-500 animate-spin" />
      </div>
    )
  }

  if (!page) {
    return (
      <div className="rounded-3xl border border-rose-100 bg-white p-8 text-center shadow-sm">
        <AlertTriangle className="mx-auto mb-3 h-10 w-10 text-rose-500" />
        <h2 className="text-lg font-black text-slate-900">Không tải được nguồn giám sát</h2>
        <p className="mt-2 text-sm text-slate-500">{loadError || 'Nguồn không tồn tại hoặc bạn không có quyền truy cập.'}</p>
        <Link to="/monitor" className="mt-5 inline-flex rounded-2xl bg-indigo-600 px-4 py-2 text-sm font-bold text-white">
          Quay lại danh sách
        </Link>
      </div>
    )
  }

  const riskConf = RISK_CONFIG[page.risk_level] || RISK_CONFIG.LOW
  const RiskIcon = riskConf.icon
  const totalComments = (page.positive_count || 0) + (page.negative_count || 0) + (page.neutral_count || 0)
  const scanKey = String(page.scan_status || '').toLowerCase()
  const scanConf = SCAN_STATUS_CONFIG[scanKey] || {
    label: page.scan_status ? (SCAN_STATUS_LABELS[scanKey] || page.scan_status) : 'Trạng thái crawl',
    cls: 'bg-slate-50 text-slate-700 border-slate-200',
  }
  const outcome = outcomeBadge(page.scan_status, page.last_error_code)
  const outcomeCls = OUTCOME_BADGE_CLS[outcome.variant] || OUTCOME_BADGE_CLS.muted
  const healthKey = String(page.health_status || '').toLowerCase()
  const healthCls = HEALTH_PANEL_CLS[healthKey] || HEALTH_PANEL_CLS.degraded
  const crawlHint = page.last_error_code ? errorCodeHint(page.last_error_code) : ''

  const pieData = [
    { name: 'Tích cực', value: stats?.positive_comments || 0 },
    { name: 'Trung lập', value: stats?.neutral_comments || 0 },
    { name: 'Tiêu cực', value: stats?.negative_comments || 0 },
  ].filter(d => d.value > 0)

  return (
    <div className="space-y-6">
      {page.is_demo_data && (
        <div
          className="flex flex-col gap-2 rounded-2xl border border-amber-200 bg-gradient-to-r from-amber-50 to-orange-50 p-4 sm:flex-row sm:items-center sm:justify-between"
          title="Bộ dữ liệu minh họa do REPUTA_SOCIAL_DEMO_MODE tạo — không phải crawl thời gian thực."
        >
          <div className="flex items-start gap-3 text-sm text-amber-950">
            <Sparkles className="mt-0.5 h-5 w-5 shrink-0 text-amber-600" />
            <div>
              <p className="font-black">Dữ liệu minh họa (demo)</p>
              <p className="mt-1 text-xs font-medium leading-relaxed text-amber-900/95">
                Bài viết, media và bình luận là mẫu nội bộ để demo đầy đủ tính năng. Khi tắt chế độ demo trên backend
                và dùng crawl/API thật, dữ liệu sẽ được thay thế.
              </p>
            </div>
          </div>
          <span className="shrink-0 self-center rounded-full border border-amber-300 bg-white/90 px-3 py-1 text-[10px] font-black uppercase tracking-widest text-amber-900">
            Demo
          </span>
        </div>
      )}
      {/* Breadcrumb + header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <Link to="/monitor" className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-500 hover:text-indigo-600 mb-2">
            <ArrowLeft className="w-3.5 h-3.5" />
            Quay lại Giám sát Mạng Xã Hội
          </Link>
          <div className="flex items-center gap-3">
            <h1 className="text-2xl font-bold text-slate-900">{page.name}</h1>
            <div className={`flex items-center gap-1 px-2.5 py-1 rounded-lg ${riskConf.bg} ${riskConf.border} border`}>
              <RiskIcon className={`w-4 h-4 ${riskConf.color}`} />
              <span className={`text-xs font-bold ${riskConf.color}`}>{riskConf.label}</span>
            </div>
          </div>
          <div className="flex items-center gap-3 mt-1 text-xs text-slate-500">
            <a href={page.url} target="_blank" rel="noreferrer" className="flex items-center gap-1 hover:text-indigo-600">
              <ExternalLink className="w-3 h-3" /> Xem nguồn gốc
            </a>
            <span className="flex items-center gap-1">
              <Clock className="w-3 h-3" />
              {page.last_scanned_at ? `Quét lúc ${new Date(page.last_scanned_at).toLocaleString('vi-VN')}` : 'Chưa quét'}
            </span>
          </div>
        </div>
        <div className="flex gap-2">
          <button
            onClick={() => setShowSettings(!showSettings)}
            className="flex items-center gap-1.5 px-4 py-2 text-xs font-medium text-slate-600 bg-white border border-slate-200 rounded-xl hover:bg-slate-50 transition-colors"
          >
            <Settings className="w-3.5 h-3.5" />
            Cài đặt
          </button>
          <button
            onClick={handleRefresh}
            disabled={refreshing}
            className="flex items-center gap-1.5 px-4 py-2 text-xs font-semibold text-white bg-indigo-600 rounded-xl hover:bg-indigo-700 disabled:opacity-50 transition-colors"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? 'animate-spin' : ''}`} />
            {refreshing ? 'Đang quét...' : 'Quét ngay'}
          </button>
          <button
            onClick={handleRepairData}
            disabled={repairing}
            className="flex items-center gap-1.5 px-4 py-2 text-xs font-semibold text-indigo-700 bg-indigo-50 border border-indigo-200 rounded-xl hover:bg-indigo-100 disabled:opacity-50 transition-colors"
            title="Sửa các bài đang thiếu nội dung/bình luận"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${repairing ? 'animate-spin' : ''}`} />
            {repairing ? 'Đang sửa dữ liệu...' : 'Sửa dữ liệu rỗng'}
          </button>
        </div>
      </div>

      {/* Settings panel */}
      {showSettings && (
        <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm">
          <h3 className="text-sm font-bold text-slate-800 mb-3">Cài đặt giám sát</h3>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">Chu kỳ quét tự động (1-30 phút)</label>
              <select
                value={Math.min(30, Math.max(1, settingsForm.monitor_interval_minutes || 15))}
                onChange={e => setSettingsForm(f => ({ ...f, monitor_interval_minutes: +e.target.value }))}
                className="w-full px-3 py-2 border border-slate-200 rounded-lg text-sm"
              >
                {INTERVAL_OPTIONS.map((m) => (
                  <option key={m} value={m}>{m} phút</option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">Giữ dữ liệu (ngày)</label>
              <input type="number" min={7} max={90} value={settingsForm.retention_days || 30}
                onChange={e => setSettingsForm(f => ({ ...f, retention_days: +e.target.value }))}
                className="w-full px-3 py-2 border border-slate-200 rounded-lg text-sm" />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">Bài viết/lần quét</label>
              <input type="number" min={1} max={20} value={settingsForm.max_posts_per_scan || 10}
                onChange={e => setSettingsForm(f => ({ ...f, max_posts_per_scan: +e.target.value }))}
                className="w-full px-3 py-2 border border-slate-200 rounded-lg text-sm" />
            </div>
          </div>
          <label className="mt-4 inline-flex items-center gap-2 text-xs text-slate-700">
            <input
              type="checkbox"
              checked={settingsForm.auto_repair_enabled ?? true}
              onChange={e => setSettingsForm(f => ({ ...f, auto_repair_enabled: e.target.checked }))}
              className="w-4 h-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
            />
            Bật auto-repair theo lịch cho riêng trang này
          </label>
          <div className="flex gap-2 mt-4">
            <button onClick={handleSaveSettings}
              className="px-4 py-2 text-xs font-semibold text-white bg-indigo-600 rounded-lg hover:bg-indigo-700">
              Lưu thay đổi
            </button>
            <button onClick={() => setShowSettings(false)}
              className="px-4 py-2 text-xs font-medium text-slate-600 bg-slate-100 rounded-lg hover:bg-slate-200">
              Hủy
            </button>
          </div>
        </div>
      )}

      {actionError && (
        <div className="flex items-center gap-3 rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm font-semibold text-rose-700">
          <AlertTriangle className="h-4 w-4 shrink-0" />
          <span>{actionError}</span>
          <button onClick={() => setActionError('')} className="ml-auto text-xs font-black text-rose-500 hover:text-rose-700">Ẩn</button>
        </div>
      )}

      <div className={`rounded-2xl border px-5 py-4 shadow-sm ${scanConf.cls}`}>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <p className="text-sm font-black">{scanConf.label}</p>
              <span className={`px-2 py-0.5 rounded-lg border text-[10px] font-black ${outcomeCls}`}>{outcome.label}</span>
              {page.health_status && (
                <span className={`px-2 py-0.5 rounded-lg border text-[10px] font-black ${healthCls}`} title={HEALTH_LABELS[healthKey] || page.health_status}>
                  {HEALTH_LABELS[healthKey] || page.health_status}
                </span>
              )}
            </div>
            <p className="mt-1 text-xs font-semibold leading-5 opacity-90">
              {page.scan_message || 'Chưa có thông báo chi tiết từ lần crawl gần nhất. Bấm « Quét ngay » để cập nhật.'}
            </p>
            {page.last_error_code && (
              <p className="mt-2 text-xs font-mono text-slate-700">
                Mã lỗi: <span className="font-bold">{page.last_error_code}</span>
              </p>
            )}
            {crawlHint && (
              <p className="mt-1 text-xs leading-snug text-slate-800 bg-white/60 rounded-lg px-2 py-1.5 border border-black/5">{crawlHint}</p>
            )}
          </div>
          <div className="flex flex-col items-end gap-2 shrink-0">
            {['scanning', 'discovering', 'processing'].includes(scanKey) ? (
              <Loader2 className="h-5 w-5 animate-spin text-indigo-600" />
            ) : (
              <span className="text-[11px] font-bold text-slate-700">
                Lần quét: +{page.scan_found_count ?? 0} · Tổng bài DB: {page.total_posts ?? 0}
              </span>
            )}
          </div>
        </div>
        <dl className="mt-4 grid gap-2 sm:grid-cols-2 text-xs border-t border-black/10 pt-3">
          <div className="flex justify-between gap-2">
            <dt className="text-slate-600">Quét cuối</dt>
            <dd className="font-semibold text-slate-900">{formatDateTimeVi(page.last_scanned_at) || '—'}</dd>
          </div>
          <div className="flex justify-between gap-2">
            <dt className="text-slate-600">Crawl thành công gần nhất</dt>
            <dd className="font-semibold text-slate-900">{formatDateTimeVi(page.last_success_at) || '—'}</dd>
          </div>
          <div className="flex justify-between gap-2">
            <dt className="text-slate-600">Thời lượng crawl</dt>
            <dd className="font-semibold text-slate-900">{formatDurationSeconds(page.crawl_duration_seconds) || '—'}</dd>
          </div>
          <div className="flex justify-between gap-2">
            <dt className="text-slate-600">Bài lưu / ghi nhận lần quét</dt>
            <dd className="font-semibold text-slate-900">{page.total_posts ?? 0} / {page.latest_posts_count ?? page.scan_found_count ?? 0}</dd>
          </div>
        </dl>
      </div>

      {(aiLoading || aiPack || aiError) && (
        <div className="rounded-2xl border border-indigo-200 bg-gradient-to-br from-indigo-50/90 to-white p-5 shadow-sm">
          <div className="flex items-center justify-between gap-2 mb-3">
            <h3 className="text-sm font-black text-indigo-950">AI Social Monitor</h3>
            {aiLoading && <Loader2 className="h-4 w-4 animate-spin text-indigo-600" />}
          </div>
          {aiError && (
            <p className="text-xs font-semibold text-rose-600">{aiError}</p>
          )}
          {aiPack?.insufficient_data && (
            <p className="text-xs text-slate-600 mb-2">{aiPack.reason || 'Chưa đủ dữ liệu để AI phân tích sâu.'}</p>
          )}
          {aiPack?.trust_brief?.lines?.length > 0 && (
            <div className="mb-4">
              <p className="text-[11px] font-black uppercase text-indigo-700 mb-1">Trust brief</p>
              <ul className="text-sm font-semibold text-slate-800 space-y-1 list-disc list-inside">
                {aiPack.trust_brief.lines.map((line, i) => (
                  <li key={i}>{line}</li>
                ))}
              </ul>
              {aiPack.trust_brief.sentiment_overview && (
                <p className="mt-2 text-xs text-slate-600">{aiPack.trust_brief.sentiment_overview}</p>
              )}
              {aiPack.trust_brief.risk_hint && (
                <p className="mt-1 text-xs font-semibold text-amber-800">{aiPack.trust_brief.risk_hint}</p>
              )}
            </div>
          )}
          {Array.isArray(aiPack?.why_posts) && aiPack.why_posts.length > 0 && (
            <div className="mb-4 space-y-3">
              <p className="text-[11px] font-black uppercase text-indigo-700">Vì sao bài đáng chú ý</p>
              {aiPack.why_posts.slice(0, 6).map((wp, idx) => (
                <div key={String(wp.post_id ?? idx)} className="rounded-xl border border-slate-100 bg-white/80 p-3">
                  <Link to={`/monitor/${pageId}/posts/${wp.post_id}`} className="text-[11px] font-bold text-indigo-600 hover:underline">
                    Bài #{wp.post_id ?? '—'}
                  </Link>
                  <ul className="mt-1 text-xs text-slate-700 space-y-0.5 list-disc list-inside">
                    {(wp.bullets || []).slice(0, 4).map((b, j) => (
                      <li key={j}>{b}</li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
          )}
          {aiPack?.risk_panel && (
            <div className="mb-4 rounded-xl border border-slate-100 bg-white/70 p-3">
              <p className="text-[11px] font-black uppercase text-slate-700">Risk &amp; early warning</p>
              <p className="text-lg font-black text-slate-900">
                {aiPack.risk_panel.score != null ? `${Math.round(aiPack.risk_panel.score)}/100` : '—'}
              </p>
              {(aiPack.risk_panel.reasons || []).length > 0 && (
                <ul className="text-xs text-slate-700 mt-1 list-disc list-inside">{aiPack.risk_panel.reasons.map((r, i) => <li key={i}>{r}</li>)}</ul>
              )}
              {(aiPack.risk_panel.trigger_words || []).length > 0 && (
                <p className="text-[11px] text-slate-500 mt-2">
                  Trigger: {(aiPack.risk_panel.trigger_words || []).join(', ')}
                </p>
              )}
            </div>
          )}
          {!!aiPack?.comment_intel && (
            <div className="mb-4 rounded-xl border border-slate-100 bg-white/70 p-3">
              <p className="text-[11px] font-black uppercase text-slate-700">Comment intelligence</p>
              <p className="text-xs text-slate-800 whitespace-pre-wrap">{aiPack.comment_intel}</p>
            </div>
          )}
          {(aiPack?.suggested_actions?.length > 0 || aiPack?.reply_assistant) && (
            <div className="grid gap-3 sm:grid-cols-2">
              {aiPack?.suggested_actions?.length > 0 && (
                <div className="rounded-xl border border-emerald-100 bg-emerald-50/60 p-3">
                  <p className="text-[11px] font-black uppercase text-emerald-800">Hành động ưu tiên</p>
                  <ul className="text-xs font-semibold text-emerald-950 mt-1 space-y-1 list-decimal list-inside">
                    {aiPack.suggested_actions.map((a, i) => <li key={i}>{a}</li>)}
                  </ul>
                </div>
              )}
              {aiPack?.reply_assistant && (
                <div className="rounded-xl border border-violet-100 bg-violet-50/60 p-3">
                  <p className="text-[11px] font-black uppercase text-violet-900">Reply assistant</p>
                  {aiPack.reply_assistant.draft_pr && (
                    <p className="text-xs mt-1"><span className="font-bold">PR:</span> {aiPack.reply_assistant.draft_pr}</p>
                  )}
                  {aiPack.reply_assistant.draft_support && (
                    <p className="text-xs mt-1"><span className="font-bold">CSKH:</span> {aiPack.reply_assistant.draft_support}</p>
                  )}
                  {aiPack.reply_assistant.caution && (
                    <p className="text-xs mt-2 font-semibold text-amber-900">{aiPack.reply_assistant.caution}</p>
                  )}
                </div>
              )}
            </div>
          )}
          {aiPack?.narrative_framing && (
            <div className="mt-4 rounded-xl border border-slate-100 bg-white/70 p-3">
              <p className="text-[11px] font-black uppercase text-slate-700">Narrative framing</p>
              <p className="text-xs text-slate-800">{aiPack.narrative_framing}</p>
            </div>
          )}
        </div>
      )}

      <section className="grid gap-3 lg:grid-cols-3">
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <p className="text-xs font-black uppercase tracking-wide text-slate-400">AI Source Brief</p>
          <p className="mt-2 text-sm font-semibold leading-6 text-slate-800">
            Nguồn {page.name} hiện có {page.total_posts || 0} bài/video đang lưu. Health: {page.health_status || 'unknown'}.
            {page.last_success_at ? ` Lần crawl thành công gần nhất: ${new Date(page.last_success_at).toLocaleString('vi-VN')}.` : ' Chưa có lần crawl thành công rõ ràng.'}
          </p>
        </div>
        <div className="rounded-2xl border border-amber-100 bg-amber-50 p-4 shadow-sm">
          <p className="text-xs font-black uppercase tracking-wide text-amber-700">AI Data Quality</p>
          <p className="mt-2 text-sm font-semibold leading-6 text-amber-950">
            {page.health_status === 'healthy'
              ? `Dữ liệu đang dùng được. Tỷ lệ bài đủ nội dung khoảng ${cleanDataRate}%.`
              : page.last_error_code
                ? `Dữ liệu chưa ổn định — mã ${page.last_error_code}. ${page.scan_message || ''}${errorCodeHint(page.last_error_code) ? ` — ${errorCodeHint(page.last_error_code)}` : ''}`
                : 'Chưa đủ tín hiệu để đánh giá chất lượng dữ liệu.'}
          </p>
        </div>
        <div className="rounded-2xl border border-indigo-100 bg-indigo-50 p-4 shadow-sm">
          <p className="text-xs font-black uppercase tracking-wide text-indigo-700">AI Suggested Actions</p>
          <p className="mt-2 text-sm font-semibold leading-6 text-indigo-950">
            {page.health_status === 'needs_cookie'
              ? 'Cập nhật storage state/cookie phía backend (không dán vào trình duyệt), rồi Crawl lại.'
              : page.health_status === 'blocked'
                ? 'Kiểm tra nguồn public, giảm tần suất crawl hoặc dùng session/proxy riêng.'
              : page.last_error_code === 'profile_metadata_only'
                ? 'Feed video/bài chưa vào HTML — thử Crawl lại sau vài phút, hoặc thêm URL video/post cụ thể; TikTok/IG có thể lazy-load hoặc chặn bot.'
              : page.last_error_code === 'parser_failed'
                ? 'Parser không đọc được danh sách từ trang đã tải — Crawl lại; nếu lặp lại, nền tảng có thể đổi DOM hoặc chặn.'
                : (page.negative_count || 0) > 0
                  ? 'Ưu tiên xem các bài tiêu cực/rủi ro cao và chuẩn bị phản hồi phù hợp.'
                  : 'Duy trì theo dõi tự động và crawl lại khi cần kiểm tra dữ liệu mới.'}
          </p>
        </div>
      </section>

      {/* KPI Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-4">
        <KpiCard label="Tổng bài viết" value={stats?.total_posts || 0} icon={BarChart3} color="indigo" />
        <KpiCard label="Tích cực" value={stats?.positive_comments || 0} icon={TrendingUp} color="emerald" />
        <KpiCard label="Tiêu cực" value={stats?.negative_comments || 0} icon={TrendingDown} color="red" />
        <KpiCard label="Tổng bình luận" value={stats?.total_comments || 0} icon={MessageCircle} color="slate" />
        <KpiCard label="Tỷ lệ dữ liệu sạch (%)" value={cleanDataRate} icon={Eye} color="indigo" />
      </div>

      {/* Charts row */}
      {stats && (stats.sentiment_by_day?.length > 0 || pieData.length > 0) && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
          {/* Timeline */}
          {stats.sentiment_by_day?.length > 0 && (
            <div className="lg:col-span-2 bg-white rounded-2xl border border-slate-200 p-5 shadow-sm">
              <h3 className="text-sm font-bold text-slate-800 mb-4">Xu hướng cảm xúc theo ngày (bình luận)</h3>
              <ResponsiveContainer width="100%" height={220}>
                <AreaChart data={stats.sentiment_by_day}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#f1f5f9" />
                  <XAxis dataKey="date" tick={{ fontSize: 10 }} tickFormatter={d => d.slice(5)} />
                  <YAxis tick={{ fontSize: 10 }} />
                  <Tooltip />
                  <Area type="monotone" dataKey="positive" stackId="1" fill="#10b981" stroke="#10b981" fillOpacity={0.4} />
                  <Area type="monotone" dataKey="neutral" stackId="1" fill="#94a3b8" stroke="#94a3b8" fillOpacity={0.3} />
                  <Area type="monotone" dataKey="negative" stackId="1" fill="#ef4444" stroke="#ef4444" fillOpacity={0.4} />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          )}

          {/* Pie chart */}
          {pieData.length > 0 && (
            <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm">
              <h3 className="text-sm font-bold text-slate-800 mb-4">Phân bố cảm xúc</h3>
              <ResponsiveContainer width="100%" height={220}>
                <PieChart>
                  <Pie data={pieData} cx="50%" cy="50%" innerRadius={50} outerRadius={80} dataKey="value" paddingAngle={2}>
                    {pieData.map((_, i) => <Cell key={i} fill={PIE_COLORS[i % PIE_COLORS.length]} />)}
                  </Pie>
                  <Tooltip />
                </PieChart>
              </ResponsiveContainer>
              <div className="flex justify-center gap-4 mt-2">
                {pieData.map((d, i) => (
                  <div key={d.name} className="flex items-center gap-1.5 text-xs">
                    <span className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: PIE_COLORS[i] }} />
                    {d.name}: {d.value}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
      {stats && !(stats.sentiment_by_day?.length > 0 || pieData.length > 0) && (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-6 text-center shadow-sm">
          <BarChart3 className="mx-auto mb-2 h-8 w-8 text-slate-300" />
          <p className="text-sm font-bold text-slate-700">Chưa có dữ liệu cảm xúc để vẽ biểu đồ</p>
          <p className="mt-1 text-xs text-slate-500">Hãy quét lại nguồn hoặc chờ crawler lấy thêm bình luận công khai.</p>
        </div>
      )}

      {/* Posts list */}
      <div className="bg-white rounded-2xl border border-slate-200 shadow-sm">
        <div className="flex items-center justify-between p-5 pb-3 border-b border-slate-100">
          <h3 className="text-sm font-bold text-slate-800">Bài viết ({posts.length})</h3>
          <select value={sort} onChange={e => setSort(e.target.value)}
            className="text-xs border border-slate-200 rounded-lg px-3 py-1.5">
            <option value="newest">Mới nhất</option>
            <option value="oldest">Cũ nhất</option>
            <option value="risk">Rủi ro cao nhất</option>
          </select>
        </div>

        {posts.length === 0 ? (
          <div className="p-10 text-center">
            <AlertTriangle className="mx-auto mb-3 h-10 w-10 text-amber-400" />
            <h3 className="text-base font-black text-slate-900">Chưa có bài viết public được lưu</h3>
            <p className="mx-auto mt-2 max-w-2xl text-sm leading-6 text-slate-500">
              {page.scan_message || 'Hãy bấm « Quét ngay ». Nếu vẫn không có dữ liệu, thử link fanpage/profile/group public khác, kiểm tra nguồn có công khai không, hoặc cập nhật cookie/storage state Facebook phía backend.'}
            </p>
            {(page.last_error_code || page.health_status) && (
              <div className="mx-auto mt-3 max-w-2xl rounded-xl border border-amber-200 bg-amber-50/80 px-4 py-3 text-left text-xs font-semibold text-amber-950">
                {page.last_error_code && (
                  <p className="font-mono text-[11px] text-amber-900">Mã: {page.last_error_code}</p>
                )}
                {errorCodeHint(page.last_error_code) && (
                  <p className="mt-1 leading-snug">{errorCodeHint(page.last_error_code)}</p>
                )}
                {!errorCodeHint(page.last_error_code) && page.health_status === 'degraded' && (
                  <p className="mt-1 leading-snug">Nguồn đang ở trạng thái giảm chất lượng — xem ô « Trạng thái crawl » phía trên để biết chi tiết.</p>
                )}
              </div>
            )}
            <div className="mt-5 flex flex-wrap justify-center gap-3">
              <button onClick={handleRefresh} disabled={refreshing} className="inline-flex items-center gap-2 rounded-2xl bg-indigo-600 px-4 py-2 text-sm font-bold text-white disabled:opacity-50">
                <RefreshCw className={`h-4 w-4 ${refreshing ? 'animate-spin' : ''}`} />
                Crawl lại ngay
              </button>
              <a href={page.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-2 rounded-2xl border border-slate-200 bg-white px-4 py-2 text-sm font-bold text-slate-700 hover:bg-slate-50">
                <ExternalLink className="h-4 w-4" />
                Kiểm tra nguồn
              </a>
            </div>
          </div>
        ) : (
          <div className="divide-y divide-slate-100">
            {posts.map(post => {
              const postRisk = RISK_CONFIG[post.risk_level] || RISK_CONFIG.LOW
              const PostRiskIcon = postRisk.icon
              const total = post.total_comments || 0
              const quality = QUALITY_BADGE[post.data_quality_status] || QUALITY_BADGE.unknown

              return (
                <Link
                  key={post.id}
                  to={`/monitor/${pageId}/posts/${post.id}`}
                  className="flex items-start gap-4 px-5 py-4 hover:bg-slate-50 transition-colors"
                >
                  {/* Sentiment indicator */}
                  <div className={`w-1 h-12 rounded-full shrink-0 mt-1 ${
                    post.sentiment === 'negative' ? 'bg-red-500' :
                    post.sentiment === 'positive' ? 'bg-emerald-500' : 'bg-slate-300'
                  }`} />

                  {/* Thumbnail — media_items hoặc image_urls */}
                  {postThumbnailUrl(post) && (
                    <div className="w-16 h-16 rounded-lg overflow-hidden shrink-0 bg-slate-100 ring-1 ring-slate-200/80">
                      <img src={postThumbnailUrl(post)} alt=""
                        className="w-full h-full object-cover"
                        loading="lazy"
                        referrerPolicy="no-referrer"
                        onError={e => { e.target.parentElement.style.display = 'none' }}
                      />
                    </div>
                  )}

                  <div className="flex-1 min-w-0">
                    <p className="text-sm text-slate-800 line-clamp-2 leading-relaxed">
                      {post.content_text?.slice(0, 200) || post.post_url || '(Không có nội dung)'}
                    </p>
                    {post.ai_summary && (
                      <p className="text-[11px] text-indigo-600 mt-1 line-clamp-2">{post.ai_summary}</p>
                    )}
                    <div className="flex items-center gap-3 mt-2 text-[11px] text-slate-400">
                      <span className="flex items-center gap-1">
                        <MessageCircle className="w-3 h-3" />
                        {total} bình luận
                      </span>
                      <span className={`inline-flex items-center px-2 py-0.5 rounded-md border font-semibold ${quality.cls}`}>
                        {quality.label}
                      </span>
                      {post.platform && (
                        <span className="font-semibold text-slate-500">{platformLabelVi(post.platform)}</span>
                      )}
                      {(post.like_count || 0) > 0 && <span>{post.like_count} thích</span>}
                      {(post.share_count || 0) > 0 && <span>{post.share_count} chia sẻ</span>}
                      {(post.view_count || 0) > 0 && <span>{post.view_count} lượt xem</span>}
                      {post.positive_count > 0 && (
                        <span className="text-emerald-600">+{post.positive_count}</span>
                      )}
                      {post.negative_count > 0 && (
                        <span className="text-red-600">-{post.negative_count}</span>
                      )}
                      <span>{post.created_at ? new Date(post.created_at).toLocaleDateString('vi-VN') : ''}</span>
                    </div>
                  </div>

                  <div className={`flex items-center gap-1 px-2 py-1 rounded-lg shrink-0 ${postRisk.bg}`}>
                    <PostRiskIcon className={`w-3.5 h-3.5 ${postRisk.color}`} />
                    <span className={`text-[10px] font-bold ${postRisk.color}`}>
                      {post.risk_score?.toFixed(0) || 0}
                    </span>
                  </div>
                </Link>
              )
            })}
          </div>
        )}
      </div>
    </div>
  )
}

function KpiCard({ label, value, icon: Icon, color }) {
  const colorMap = {
    indigo: 'bg-indigo-50 text-indigo-600 border-indigo-200',
    emerald: 'bg-emerald-50 text-emerald-600 border-emerald-200',
    red: 'bg-red-50 text-red-600 border-red-200',
    slate: 'bg-slate-50 text-slate-600 border-slate-200',
  }
  const cls = colorMap[color] || colorMap.slate
  return (
    <div className={`rounded-2xl border p-4 ${cls}`}>
      <div className="flex items-center gap-2 mb-2">
        <Icon className="w-4 h-4" />
        <span className="text-xs font-medium">{label}</span>
      </div>
      <p className="text-2xl font-bold">{value.toLocaleString()}</p>
    </div>
  )
}
