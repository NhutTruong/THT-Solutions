import { useState, useEffect, useCallback } from 'react'
import { Link } from 'react-router-dom'
import {
  Plus, Globe, Users, Store, RefreshCw, Trash2, Pause, Play,
  AlertTriangle, Eye,
  Shield, ShieldAlert, ShieldCheck, ShieldX, Loader2, Search,
  Camera, Video, Tv, Sparkles, Activity, Lightbulb,
} from 'lucide-react'
import {
  getMonitoredPages, createMonitoredPage, deleteMonitoredPage,
  updateMonitoredPage, refreshMonitoredPage, pollMonitoredPageUntilScanned,
  getPageMonitorSchedulerStatus, pausePageMonitorScheduler, resumePageMonitorScheduler,
  runPageMonitorSchedulerNow, getPageMonitorCrawlerHealth,
  normalizeMonitoredPage,
  formatDateTimeVi,
  formatDurationSeconds,
  errorCodeHint,
  outcomeBadge,
  HEALTH_LABELS,
  SCAN_STATUS_LABELS,
} from '../services/api'
import { PageHeader } from '../components/product/ProductPrimitives'

const INTERVAL_OPTIONS = [1, 2, 3, 5, 10, 15, 20, 25, 30]

const TYPE_CONFIG = {
  fanpage: { label: 'Facebook Page', icon: Globe, color: 'text-blue-600', bg: 'bg-blue-50', border: 'border-blue-200' },
  group: { label: 'Facebook Group', icon: Users, color: 'text-violet-600', bg: 'bg-violet-50', border: 'border-violet-200' },
  shop: { label: 'Social Shop', icon: Store, color: 'text-emerald-600', bg: 'bg-emerald-50', border: 'border-emerald-200' },
  instagram: { label: 'Instagram', icon: Camera, color: 'text-pink-600', bg: 'bg-pink-50', border: 'border-pink-200' },
  tiktok: { label: 'TikTok', icon: Video, color: 'text-slate-800', bg: 'bg-slate-100', border: 'border-slate-200' },
  youtube: { label: 'YouTube', icon: Tv, color: 'text-red-600', bg: 'bg-red-50', border: 'border-red-200' },
  reddit: { label: 'Nguồn cũ (Reddit)', icon: Globe, color: 'text-slate-500', bg: 'bg-slate-50', border: 'border-slate-200' },
}

function formatApiDetail(err) {
  const status = err?.response?.status
  if (status === 401) {
    return 'Phiên đăng nhập hết hạn. Vui lòng đăng nhập lại.'
  }
  const d = err?.response?.data?.detail
  if (typeof d === 'string' && d.trim()) return d
  if (Array.isArray(d) && d.length) {
    return d.map((x) => (typeof x === 'string' ? x : x?.msg || x?.message || JSON.stringify(x))).join(' ')
  }
  if (err?.code === 'ECONNABORTED' || err?.message?.includes?.('timeout')) {
    return 'Hết thời gian chờ máy chủ. Kiểm tra backend đang chạy và thử lại.'
  }
  if (!err?.response) {
    return 'Không kết nối được API. Kiểm tra backend và biến VITE_API_BASE_URL.'
  }
  return err?.message || 'Không thể thêm trang. Kiểm tra URL và thử lại.'
}

const RISK_CONFIG = {
  LOW: { icon: ShieldCheck, color: 'text-emerald-600', bg: 'bg-emerald-50', label: 'An toàn' },
  MEDIUM: { icon: Shield, color: 'text-amber-600', bg: 'bg-amber-50', label: 'Trung bình' },
  HIGH: { icon: ShieldAlert, color: 'text-orange-600', bg: 'bg-orange-50', label: 'Cao' },
  CRITICAL: { icon: ShieldX, color: 'text-red-600', bg: 'bg-red-50', label: 'Nghiêm trọng' },
}

const PLATFORM_OPTIONS = [
  { id: 'facebook', label: 'Facebook', icon: Globe, hint: 'Fanpage, group, shop' },
  { id: 'instagram', label: 'Instagram', icon: Camera, hint: 'Profile public' },
  { id: 'tiktok', label: 'TikTok', icon: Video, hint: 'Kênh public' },
]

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

function detectPlatform(page) {
  const raw = `${page?.url || ''} ${page?.normalized_url || ''} ${page?.page_type || ''}`.toLowerCase()
  if (String(page?.page_type || '').toLowerCase() === 'reddit' || raw.includes('reddit.com')) return 'reddit'
  if (raw.includes('youtube.com') || raw.includes('youtu.be') || raw.includes('youtube')) return 'youtube'
  if (raw.includes('instagram.com') || raw.includes('instagram')) return 'instagram'
  if (raw.includes('tiktok.com') || raw.includes('tiktok')) return 'tiktok'
  return 'facebook'
}

export default function PageMonitor() {
  const [pages, setPages] = useState([])
  const [loading, setLoading] = useState(true)
  const [showAdd, setShowAdd] = useState(false)
  const [addUrl, setAddUrl] = useState('')
  const [addPlatform, setAddPlatform] = useState('facebook')
  const [addInterval, setAddInterval] = useState(2)
  const [adding, setAdding] = useState(false)
  const [addError, setAddError] = useState('')
  const [addProgress, setAddProgress] = useState('')
  const [pageLoadError, setPageLoadError] = useState('')
  const [refreshError, setRefreshError] = useState('')
  const [crawlerHealth, setCrawlerHealth] = useState(null)
  const [refreshingId, setRefreshingId] = useState(null)
  const [autoCrawlPaused, setAutoCrawlPaused] = useState(false)
  const [schedulerLoading, setSchedulerLoading] = useState(false)
  const [schedulerTip, setSchedulerTip] = useState('')
  const [runningCycleNow, setRunningCycleNow] = useState(false)
  const [socialFilter, setSocialFilter] = useState('all')

  const fetchPages = useCallback(async () => {
    try {
      const data = await getMonitoredPages()
      const normalized = (data || []).map(normalizeMonitoredPage)
      setPages(normalized)
      setPageLoadError('')
      return normalized
    } catch (err) {
      setPageLoadError(formatApiDetail(err) || 'Không tải được danh sách nguồn social.')
    }
    finally { setLoading(false) }
    return []
  }, [])

  const fetchCrawlerHealth = useCallback(async () => {
    try {
      const h = await getPageMonitorCrawlerHealth()
      setCrawlerHealth(h)
      return h
    } catch {
      return null
    }
  }, [])

  const fetchSchedulerStatus = useCallback(async () => {
    try {
      const s = await getPageMonitorSchedulerStatus()
      setAutoCrawlPaused(!!s?.auto_crawl_paused)
    } catch { /* silent */ }
  }, [])

  useEffect(() => { fetchPages() }, [fetchPages])
  useEffect(() => { fetchSchedulerStatus() }, [fetchSchedulerStatus])
  useEffect(() => { fetchCrawlerHealth() }, [fetchCrawlerHealth])
  useEffect(() => {
    let stopped = false
    const loop = async () => {
      if (stopped) return
      let latestPages = []
      try {
        latestPages = await fetchPages()
      } catch {
        // silent
      }
      if (stopped) return
      const minActiveInterval = (latestPages || [])
        .filter((p) => p?.is_active !== false)
        .reduce((min, p) => Math.min(min, Math.max(1, Number(p?.monitor_interval_minutes || 15))), 999)
      const nextDelay = minActiveInterval <= 2 ? 8000 : minActiveInterval <= 5 ? 15000 : 30000
      setTimeout(loop, nextDelay)
    }
    loop()
    return () => { stopped = true }
  }, [fetchPages])

  const handleAdd = async (e) => {
    e.preventDefault()
    if (!addUrl.trim()) return
    const raw = addUrl.trim().toLowerCase()
    if (raw.includes('youtube.com') || raw.includes('youtu.be')) {
      setAddError(
        'YouTube thêm từ mục « YouTube » trong menu (/listen-youtube) — cần YOUTUBE_API_KEY trên backend.',
      )
      return
    }
    if (raw.includes('reddit.com')) {
      setAddError('Reddit đã gỡ khỏi sản phẩm. Hãy xóa nguồn Reddit cũ trong danh sách nếu còn.')
      return
    }
    setAdding(true)
    setAddError('')
    setAddProgress('Đang phân tích nguồn...')
    try {
      const created = await createMonitoredPage({
        url: addUrl.trim(),
        page_type: addPlatform === 'facebook' ? 'auto' : addPlatform,
        monitor_interval_minutes: addInterval,
      })
      setAddUrl('')
      setShowAdd(false)
      await fetchPages()
      if (created?.id) {
        setAddProgress('Đang lấy bài/video mới nhất (first-run, thường dưới ~2 phút khi nguồn public)...')
        pollMonitoredPageUntilScanned(created.id, null, {
          firstRun: true,
          intervalMs: 2500,
          maxWaitMs: 120000,
        })
          .then((p) => {
            const gotItems = (p?.total_posts || 0) > 0 || (p?.scan_found_count || 0) > 0
            if (p?.scan_status === 'failed') {
              setAddError(p.scan_message || 'Không thể truy cập nguồn này hoặc nguồn không công khai.')
            } else if (gotItems) {
              setAddProgress(`Đã lấy được bài đầu tiên trong DB. Mở « Chi tiết » để xem nội dung (tổng ${p.total_posts || p.scan_found_count || 0} bài).`)
            } else if (p?.scan_status === 'partial') {
              setAddError('')
              setAddProgress(
                p.last_error_code === 'writer_busy'
                  ? `${p.scan_message || 'Crawler đang bận.'} Bấm « Quét ngay » trên thẻ nguồn sau vài giây.`
                  : (p.scan_message || 'Đã lấy được một phần hoặc chưa có bài hợp lệ — xem mã lỗi trên thẻ nguồn.'),
              )
            } else if (!gotItems) {
              setAddProgress(p?.scan_message || 'Chưa có bài trong DB sau first-run — xem trạng thái và mã lỗi trên thẻ nguồn, rồi « Quét ngay ».')
            }
            return fetchPages()
          })
          .catch((err) => {
            setAddError(formatApiDetail(err) || 'Không thể kiểm tra trạng thái crawl.')
            return fetchPages()
          })
          .finally(() => setTimeout(() => setAddProgress(''), 2500))
      }
    } catch (err) {
      setAddError(formatApiDetail(err))
    } finally {
      setAdding(false)
    }
  }

  const handleDelete = async (id, name) => {
    if (!window.confirm(`Xóa "${name}" và toàn bộ dữ liệu theo dõi?`)) return
    try {
      await deleteMonitoredPage(id)
      setPages(prev => prev.filter(p => p.id !== id))
    } catch { /* silent */ }
  }

  const handleToggle = async (page) => {
    try {
      const updated = await updateMonitoredPage(page.id, { is_active: !page.is_active })
      setPages(prev => prev.map(p => p.id === page.id ? normalizeMonitoredPage(updated) : p))
    } catch { /* silent */ }
  }

  const handleRefresh = async (id) => {
    setRefreshingId(id)
    setRefreshError('')
    try {
      const p = pages.find((x) => x.id === id)
      const prevTs = p?.last_scanned_at || null
      await refreshMonitoredPage(id)
      const latest = await pollMonitoredPageUntilScanned(id, prevTs)
      if (latest?.scan_status === 'failed') {
        setRefreshError(latest.scan_message || 'Nguồn này chưa trả về bài viết public.')
      }
      await fetchPages()
    } catch (err) {
      setRefreshError(formatApiDetail(err) || 'Không thể quét lại nguồn này.')
    }
    finally { setRefreshingId(null) }
  }

  const handleToggleAutoCrawl = async () => {
    setSchedulerLoading(true)
    try {
      if (autoCrawlPaused) {
        await resumePageMonitorScheduler()
      } else {
        await pausePageMonitorScheduler()
      }
      await fetchSchedulerStatus()
    } catch { /* silent */ }
    finally { setSchedulerLoading(false) }
  }

  const handleRunNowCycle = async () => {
    setRunningCycleNow(true)
    setSchedulerTip('')
    try {
      const data = await runPageMonitorSchedulerNow()
      if (data?.started) {
        setSchedulerTip('Đã kích hoạt quét scheduler. Danh sách nguồn sẽ cập nhật trong giây tới.')
      } else {
        setRefreshError(data?.detail || 'Một chu kỳ quét đang chạy — vui lòng đợi.')
      }
      await fetchPages()
      await fetchCrawlerHealth()
    } catch (err) {
      setRefreshError(err?.response?.data?.detail || 'Không thể kích hoạt quét ngay.')
    } finally {
      setRunningCycleNow(false)
      setTimeout(() => setSchedulerTip(''), 6000)
    }
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center h-64">
        <Loader2 className="w-8 h-8 text-indigo-500 animate-spin" />
      </div>
    )
  }

  const activePages = pages.filter((p) => p.is_active !== false).length
  const totalPosts = pages.reduce((sum, p) => sum + Number(p.total_posts || 0), 0)
  const totalPositive = pages.reduce((sum, p) => sum + Number(p.positive_count || 0), 0)
  const totalNegative = pages.reduce((sum, p) => sum + Number(p.negative_count || 0), 0)
  const totalNeutral = pages.reduce((sum, p) => sum + Number(p.neutral_count || 0), 0)
  const totalComments = totalPositive + totalNegative + totalNeutral
  const negativeRate = totalComments ? Math.round((totalNegative / totalComments) * 100) : 0
  const highRiskPages = pages.filter((p) => ['HIGH', 'CRITICAL'].includes(p.risk_level)).length
  const legacyYoutubeCount = pages.filter((p) => detectPlatform(p) === 'youtube').length
  const legacyRedditCount = pages.filter((p) => detectPlatform(p) === 'reddit').length
  const actionQueue = [...pages]
    .sort((a, b) => {
      const riskWeight = { CRITICAL: 4, HIGH: 3, MEDIUM: 2, LOW: 1 }
      return (
        (riskWeight[b.risk_level] || 0) - (riskWeight[a.risk_level] || 0)
        || Number(b.negative_count || 0) - Number(a.negative_count || 0)
        || Number(b.total_posts || 0) - Number(a.total_posts || 0)
      )
    })
    .slice(0, 4)
  const filteredPages = pages.filter((page) => {
    if (socialFilter === 'all') return true
    if (socialFilter === 'risk') return ['HIGH', 'CRITICAL'].includes(page.risk_level)
    if (socialFilter === 'active') return page.is_active !== false
    return detectPlatform(page) === socialFilter
  })
  const socialReadiness = Math.min(100, Math.round(
    (activePages > 0 ? 30 : 0)
    + (totalPosts > 0 ? 25 : 0)
    + (totalComments > 0 ? 25 : 0)
    + (!autoCrawlPaused ? 20 : 0)
  ))
  const nextBestAction = highRiskPages > 0
    ? 'Ưu tiên xử lý nguồn mức rủi ro cao theo quy trình nội bộ.'
    : pages.length === 0
      ? 'Thêm một nguồn Facebook, Instagram hoặc TikTok để bắt đầu.'
      : totalComments === 0
        ? 'Dùng «Quét ngay» trên thẻ nguồn hoặc chờ chu kỳ scheduler.'
        : 'Theo dõi scheduler; lọc theo nền tảng hoặc rủi ro khi số nguồn lớn.'

  return (
    <div className="animate-fade-in space-y-8">
      <PageHeader
        eyebrow={(
          <span className="inline-flex items-center gap-2">
            <Activity className="h-3.5 w-3.5 text-indigo-500" />
            Mạng xã hội
          </span>
        )}
        title="Giám sát fanpage & kênh"
        description={
          <>
            Thêm link Facebook, Instagram hoặc TikTok — dashboard hiển thị bài, bình luận và mức rủi ro. YouTube dùng mục riêng (
            <Link to="/listen-youtube" className="font-bold text-indigo-600 underline-offset-2 hover:underline">YouTube</Link>
            ).
          </>
        }
        actions={(
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => setShowAdd(true)}
              className="inline-flex items-center gap-2 rounded-2xl bg-slate-950 px-4 py-2.5 text-sm font-black text-white shadow-sm transition hover:bg-indigo-700 focus:outline-none focus:ring-2 focus:ring-indigo-400 focus:ring-offset-2"
            >
              <Plus className="h-4 w-4" />
              Thêm nguồn
            </button>
            <button
              type="button"
              onClick={handleRunNowCycle}
              disabled={runningCycleNow}
              className="inline-flex items-center gap-2 rounded-2xl border border-slate-200 bg-white px-4 py-2.5 text-sm font-bold text-slate-800 shadow-sm transition hover:bg-slate-50 disabled:opacity-50 focus:outline-none focus:ring-2 focus:ring-slate-300"
            >
              {runningCycleNow ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}
              Quét ngay (tất cả)
            </button>
          </div>
        )}
      />

      <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm sm:p-6">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-xl border border-slate-100 bg-slate-50/80 p-4">
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Đang theo dõi</p>
            <p className="mt-1 text-2xl font-black text-slate-900">{activePages}</p>
          </div>
          <div className="rounded-xl border border-slate-100 bg-slate-50/80 p-4">
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Bài đã lưu</p>
            <p className="mt-1 text-2xl font-black text-slate-900">{totalPosts}</p>
          </div>
          <div className="rounded-xl border border-slate-100 bg-slate-50/80 p-4">
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Tỷ lệ BL tiêu cực</p>
            <p className={`mt-1 text-2xl font-black ${negativeRate >= 35 ? 'text-rose-600' : 'text-emerald-600'}`}>{negativeRate}%</p>
          </div>
          <div className="rounded-xl border border-slate-100 bg-slate-50/80 p-4">
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Nguồn rủi ro cao</p>
            <p className="mt-1 text-2xl font-black text-amber-600">{highRiskPages}</p>
          </div>
        </div>
        <p className="mt-4 text-xs text-slate-500">
          Bản demo mặc định dùng dữ liệu minh họa cho FB/IG/TikTok; tích hợp thật cấu hình trên backend khi triển khai.
        </p>
      </section>

      {(pageLoadError || refreshError || addError || addProgress || schedulerTip) && (
        <div className={`rounded-2xl border px-4 py-3 text-sm font-semibold ${
          pageLoadError || refreshError || addError
            ? 'border-rose-200 bg-rose-50 text-rose-700'
            : 'border-emerald-200 bg-emerald-50 text-emerald-800'
        }`}>
          {pageLoadError || refreshError || addError || addProgress || schedulerTip}
        </div>
      )}

      {crawlerHealth && (
        <div className="grid gap-3 rounded-3xl border border-slate-200 bg-white p-4 text-xs text-slate-600 shadow-sm md:grid-cols-2 lg:grid-cols-5">
          <div>
            <p className="font-black uppercase tracking-wide text-slate-400">Scheduler</p>
            <p className="mt-1 font-bold text-slate-800">
              {crawlerHealth.scheduler?.enabled ? 'Đang bật' : 'Đang tắt'} · {crawlerHealth.scheduler?.auto_crawl_paused ? 'Tạm dừng' : 'Tự động'}
            </p>
          </div>
          <div>
            <p className="font-black uppercase tracking-wide text-slate-400">Mục tiêu/lần</p>
            <p className="mt-1 font-bold text-slate-800">{crawlerHealth.targets?.target_posts || 5} bài · {crawlerHealth.targets?.target_comments || 0} bình luận</p>
          </div>
          <div>
            <p className="font-black uppercase tracking-wide text-slate-400">Cookie</p>
            <p className="mt-1 font-bold text-slate-800">{crawlerHealth.facebook_auth?.cookie?.configured ? 'Đã cấu hình' : 'Chưa cấu hình'}</p>
          </div>
          <div>
            <p className="font-black uppercase tracking-wide text-slate-400">Storage state</p>
            <p className="mt-1 font-bold text-slate-800">{crawlerHealth.facebook_auth?.storage_state?.exists ? 'Sẵn sàng' : 'Chưa có/không thấy file'}</p>
          </div>
          <div>
            <p className="font-black uppercase tracking-wide text-slate-400">YouTube API</p>
            <p className="mt-1 font-bold text-slate-800">{crawlerHealth.youtube_data_api_v3?.configured ? 'Đã cấu hình' : 'Chưa cấu hình'}</p>
            <p className="mt-0.5 text-[10px] leading-4 text-slate-500 line-clamp-3">{crawlerHealth.youtube_data_api_v3?.hint_vi}</p>
          </div>
        </div>
      )}

      {legacyYoutubeCount > 0 && (
        <div className="rounded-2xl border border-indigo-200 bg-indigo-50 px-4 py-3 text-sm font-semibold text-indigo-900">
          Có {legacyYoutubeCount} nguồn YouTube lưu tại đây — thêm mới tại{' '}
          <Link className="font-black text-indigo-700 underline-offset-2 hover:underline" to="/listen-youtube">
            /listen-youtube
          </Link>
          .
        </div>
      )}
      {legacyRedditCount > 0 && (
        <div className="rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm font-semibold text-slate-800">
          Có {legacyRedditCount} nguồn Reddit lưu cũ — không còn quét. Nên xóa khỏi danh sách.
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[1.1fr_0.9fr]">
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
            <div>
              <div className="inline-flex items-center gap-2 rounded-full bg-rose-50 px-3 py-1 text-xs font-black text-rose-700">
                <ShieldAlert className="h-3.5 w-3.5" />
                Action Queue
              </div>
              <h3 className="mt-3 text-xl font-black text-slate-900">Nguồn cần xử lý ưu tiên</h3>
              <p className="mt-1 text-sm leading-6 text-slate-600">
                Xếp hạng theo mức rủi ro, số bình luận tiêu cực và lượng bài đã crawl để đội vận hành biết nên mở nguồn nào trước.
              </p>
            </div>
            <div className="rounded-2xl bg-slate-950 px-4 py-3 text-white">
              <p className="text-[11px] text-slate-300">Social readiness</p>
              <p className="text-2xl font-black">{socialReadiness}%</p>
            </div>
          </div>
          <div className="mt-5 space-y-3">
            {actionQueue.length > 0 ? actionQueue.map((page, idx) => {
              const riskConf = RISK_CONFIG[page.risk_level] || RISK_CONFIG.LOW
              const RiskIcon = riskConf.icon
              return (
                <Link
                  key={page.id}
                  to={`/monitor/${page.id}`}
                  className="group flex items-center justify-between gap-3 rounded-2xl border border-slate-100 bg-slate-50 p-3 transition hover:border-indigo-200 hover:bg-indigo-50"
                >
                  <div className="flex min-w-0 items-center gap-3">
                    <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-white text-sm font-black text-slate-700 shadow-sm">
                      #{idx + 1}
                    </div>
                    <div className="min-w-0">
                      <p className="truncate text-sm font-black text-slate-900 group-hover:text-indigo-700">{page.name}</p>
                      <p className="mt-0.5 text-xs text-slate-500">
                        {page.total_posts || 0} bài · {page.negative_count || 0} tiêu cực · {detectPlatform(page)}
                      </p>
                    </div>
                  </div>
                  <span className={`inline-flex shrink-0 items-center gap-1 rounded-full px-2.5 py-1 text-xs font-black ${riskConf.bg} ${riskConf.color}`}>
                    <RiskIcon className="h-3.5 w-3.5" />
                    {riskConf.label}
                  </span>
                </Link>
              )
            }) : (
              <div className="rounded-2xl border border-dashed border-slate-200 bg-slate-50 p-6 text-center text-sm text-slate-500">
                Chưa có dữ liệu ưu tiên. Hãy thêm nguồn đầu tiên để hệ thống tạo action queue.
              </div>
            )}
          </div>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-slate-50/80 p-5 shadow-sm">
          <div className="inline-flex items-center gap-2 rounded-full bg-white px-3 py-1 text-xs font-black text-indigo-700 shadow-sm ring-1 ring-slate-100">
            <Lightbulb className="h-3.5 w-3.5" />
            Gợi ý tiếp theo
          </div>
          <p className="mt-3 text-sm font-semibold leading-6 text-slate-700">
            {nextBestAction}
          </p>
        </div>
      </div>

      {autoCrawlPaused && (
        <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-2 text-xs text-amber-900">
          Quét <strong>tự động</strong> đang tắt — scheduler không chạy chu kỳ. Bạn vẫn có thể <strong>Quét ngay</strong> trên từng trang.
        </div>
      )}

      {/* Add Form */}
      {showAdd && (
        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <h3 className="mb-1 text-base font-black text-slate-900">Thêm nguồn mạng xã hội</h3>
          <p className="mb-4 text-sm text-slate-600">
            Facebook, Instagram, TikTok: dán link trang/kênh. YouTube:{' '}
            <Link to="/listen-youtube" className="font-bold text-indigo-700 underline-offset-2 hover:underline">
              trang riêng
            </Link>
            .
          </p>
          <form onSubmit={handleAdd} className="space-y-4">
            <div>
              <label className="block text-sm font-medium text-slate-700 mb-2">Chọn nền tảng</label>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 xl:grid-cols-3">
                {PLATFORM_OPTIONS.map((platform) => {
                  const Icon = platform.icon
                  const active = addPlatform === platform.id
                  return (
                    <button
                      key={platform.id}
                      type="button"
                      onClick={() => setAddPlatform(platform.id)}
                      disabled={adding}
                      className={`flex items-center gap-3 rounded-2xl border p-3 text-left transition ${
                        active
                          ? 'border-indigo-300 bg-indigo-50 text-indigo-800 ring-4 ring-indigo-100'
                          : 'border-slate-200 bg-white text-slate-600 hover:border-slate-300 hover:bg-slate-50'
                      }`}
                    >
                      <div className={`flex h-10 w-10 items-center justify-center rounded-xl ${active ? 'bg-indigo-600 text-white' : 'bg-slate-100 text-slate-500'}`}>
                        <Icon className="h-4 w-4" />
                      </div>
                      <div>
                        <p className="text-sm font-black">{platform.label}</p>
                        <p className="text-xs opacity-75">{platform.hint}</p>
                      </div>
                    </button>
                  )
                })}
              </div>
            </div>
            <div>
              <label className="block text-sm font-medium text-slate-700 mb-1.5">URL page / group / shop (Facebook, Instagram, TikTok)</label>
              <div className="relative">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400" />
                <input
                  type="text"
                  inputMode="url"
                  autoComplete="url"
                  value={addUrl}
                  onChange={e => setAddUrl(e.target.value)}
                  placeholder="facebook.com/…, instagram.com/… hoặc tiktok.com/@…"
                  className="w-full pl-10 pr-4 py-3 border border-slate-200 rounded-xl text-sm focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500 outline-none"
                  disabled={adding}
                />
              </div>
              <p className="text-xs text-slate-400 mt-1.5">
                Dùng link trang/kênh, không dùng link bài viết/share. API thêm nguồn trả về nhanh; crawler chạy nền và danh sách tự làm mới khi lấy xong bài/comment.
              </p>
            </div>
            <div>
              <label className="block text-sm font-medium text-slate-700 mb-1.5">Chu kỳ quét tự động (1-30 phút)</label>
              <select
                value={addInterval}
                onChange={(e) => setAddInterval(+e.target.value)}
                disabled={adding}
                className="w-full max-w-xs px-3 py-2 border border-slate-200 rounded-xl text-sm focus:ring-2 focus:ring-indigo-500 outline-none"
              >
                {INTERVAL_OPTIONS.map((m) => (
                  <option key={m} value={m}>Mỗi {m} phút</option>
                ))}
              </select>
            </div>
            {addError && (
              <div className="flex items-center gap-2 text-sm text-red-600 bg-red-50 border border-red-200 rounded-lg px-3 py-2">
                <AlertTriangle className="w-4 h-4 shrink-0" />
                {addError}
              </div>
            )}
            {(adding || addProgress) && !addError && (
              <div className="flex items-center gap-2 rounded-lg border border-indigo-200 bg-indigo-50 px-3 py-2 text-sm font-semibold text-indigo-700">
                <Loader2 className="h-4 w-4 animate-spin" />
                {addProgress || 'Đang tạo nguồn theo dõi...'}
              </div>
            )}
            <div className="flex gap-3">
              <button
                type="submit"
                disabled={adding || !addUrl.trim()}
                className="flex items-center gap-2 px-5 py-2.5 bg-indigo-600 text-white text-sm font-semibold rounded-xl hover:bg-indigo-700 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
              >
                {adding ? <Loader2 className="w-4 h-4 animate-spin" /> : <Plus className="w-4 h-4" />}
                {adding ? 'Đang thêm...' : 'Thêm & Bắt đầu theo dõi'}
              </button>
              <button
                type="button"
                onClick={() => { setShowAdd(false); setAddError('') }}
                className="px-5 py-2.5 text-sm font-medium text-slate-600 bg-slate-100 rounded-xl hover:bg-slate-200 transition-colors"
              >
                Hủy
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Empty state */}
      {pages.length === 0 && !showAdd && (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center shadow-sm">
          <Globe className="mx-auto mb-4 h-12 w-12 text-indigo-300" />
          <h3 className="mb-2 text-lg font-black text-slate-900">Chưa có nguồn nào</h3>
          <p className="mx-auto mb-6 max-w-md text-sm text-slate-600">
            Thêm Facebook, Instagram hoặc TikTok để xem bài, bình luận và rủi ro trên dashboard.
          </p>
          <button
            type="button"
            onClick={() => setShowAdd(true)}
            className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-5 py-2.5 text-sm font-bold text-white shadow-sm transition hover:bg-indigo-700 focus:outline-none focus:ring-2 focus:ring-indigo-400 focus:ring-offset-2"
          >
            <Plus className="h-4 w-4" />
            Thêm nguồn
          </button>
        </div>
      )}

      {/* Pages grid */}
      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        {pages.some((p) => p.is_demo_data) && (
          <div
            className="mb-4 flex flex-col gap-2 rounded-2xl border border-amber-200 bg-gradient-to-r from-amber-50 to-orange-50 px-4 py-3 sm:flex-row sm:items-center sm:justify-between"
            title="Dữ liệu minh họa — kết nối API/crawler chính thức sẽ thay bằng dữ liệu thời gian thực khi tắt chế độ demo trên backend."
          >
            <div className="flex items-start gap-2 text-sm text-amber-950">
              <Sparkles className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
              <div>
                <p className="font-black">Dữ liệu demo</p>
                <p className="mt-0.5 text-xs font-medium leading-5 text-amber-900/90">
                  Số liệu minh họa cho FB/IG/TikTok — không thay thế nguồn thật khi triển khai production.
                </p>
              </div>
            </div>
            <span className="shrink-0 self-center rounded-full border border-amber-300/80 bg-white/90 px-2.5 py-1 text-[10px] font-black uppercase tracking-wide text-amber-800">
              Demo
            </span>
          </div>
        )}
        <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
          <div>
            <h3 className="text-base font-black text-slate-900">Danh mục nguồn đang giám sát</h3>
            <p className="mt-1 text-xs text-slate-500">
              Lọc nhanh theo nền tảng hoặc trạng thái rủi ro để vận hành dễ hơn khi số lượng nguồn tăng.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            {[
              ['all', 'Tất cả'],
              ['risk', 'Rủi ro cao'],
              ['active', 'Đang chạy'],
              ['facebook', 'Facebook'],
              ['instagram', 'Instagram'],
              ['tiktok', 'TikTok'],
            ].map(([id, label]) => (
              <button
                key={id}
                type="button"
                onClick={() => setSocialFilter(id)}
                className={`rounded-xl px-3 py-2 text-xs font-black transition ${
                  socialFilter === id
                    ? 'bg-slate-950 text-white shadow-sm'
                    : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>
      </div>
      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-5">
        {filteredPages.map(page => {
          const typeConf = TYPE_CONFIG[page.page_type] || TYPE_CONFIG[detectPlatform(page)] || TYPE_CONFIG.fanpage
          const riskConf = RISK_CONFIG[page.risk_level] || RISK_CONFIG.LOW
          const TypeIcon = typeConf.icon
          const RiskIcon = riskConf.icon
          const totalComments = (page.positive_count || 0) + (page.negative_count || 0) + (page.neutral_count || 0)
          const isRefreshing = refreshingId === page.id
          const scanKey = String(page.scan_status || '').toLowerCase()
          const scanConf = SCAN_STATUS_CONFIG[scanKey] || {
            label: page.scan_status
              ? (SCAN_STATUS_LABELS[scanKey] || page.scan_status)
              : 'Trạng thái crawl',
            cls: 'bg-slate-50 text-slate-700 border-slate-200',
          }
          const outcome = outcomeBadge(page.scan_status, page.last_error_code)
          const healthKey = String(page.health_status || '').toLowerCase()
          const healthCls = HEALTH_PANEL_CLS[healthKey] || HEALTH_PANEL_CLS.degraded
          const outcomeCls = OUTCOME_BADGE_CLS[outcome.variant] || OUTCOME_BADGE_CLS.muted
          const crawlHint = page.last_error_code ? errorCodeHint(page.last_error_code) : ''
          const hasCrawlDiag = !!(
            page.scan_message ||
            page.scan_status ||
            page.health_status ||
            page.last_error_code ||
            page.last_scanned_at ||
            page.last_success_at != null ||
            page.crawl_duration_seconds != null
          )

          return (
            <div
              key={page.id}
              className={`bg-white rounded-2xl border shadow-sm hover:shadow-md transition-all ${
                page.is_active ? 'border-slate-200' : 'border-slate-100 opacity-60'
              }`}
            >
              {/* Card header */}
              <div className="p-5 pb-3">
                <div className="flex items-start justify-between mb-3">
                  <div className="flex items-center gap-3 min-w-0">
                    <div className={`w-10 h-10 rounded-xl ${typeConf.bg} ${typeConf.border} border flex items-center justify-center shrink-0`}>
                      <TypeIcon className={`w-5 h-5 ${typeConf.color}`} />
                    </div>
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <Link
                          to={`/monitor/${page.id}`}
                          className="text-sm font-bold text-slate-800 hover:text-indigo-600 transition-colors truncate block"
                        >
                          {page.name}
                        </Link>
                        {page.is_demo_data && (
                          <span
                            className="shrink-0 rounded-full border border-amber-300 bg-amber-50 px-2 py-0.5 text-[10px] font-black uppercase tracking-wide text-amber-900"
                            title="Nguồn đang hiển thị dữ liệu minh họa (demo)."
                          >
                            Dữ liệu demo
                          </span>
                        )}
                      </div>
                      <span className={`text-[10px] font-semibold uppercase tracking-wider ${typeConf.color}`}>
                        {typeConf.label}
                      </span>
                    </div>
                  </div>
                  <div className={`flex items-center gap-1 px-2 py-1 rounded-lg ${riskConf.bg}`}>
                    <RiskIcon className={`w-3.5 h-3.5 ${riskConf.color}`} />
                    <span className={`text-[10px] font-bold ${riskConf.color}`}>{riskConf.label}</span>
                  </div>
                </div>

                {/* Stats row */}
                <div className="grid grid-cols-3 gap-2 mb-3">
                  <div className="bg-slate-50 rounded-lg px-2.5 py-2 text-center">
                    <p className="text-xs text-slate-500">Bài viết</p>
                    <p className="text-base font-bold text-slate-800">{page.total_posts || 0}</p>
                  </div>
                  <div className="bg-emerald-50 rounded-lg px-2.5 py-2 text-center">
                    <p className="text-xs text-emerald-600">Tích cực</p>
                    <p className="text-base font-bold text-emerald-700">{page.positive_count || 0}</p>
                  </div>
                  <div className="bg-red-50 rounded-lg px-2.5 py-2 text-center">
                    <p className="text-xs text-red-600">Tiêu cực</p>
                    <p className="text-base font-bold text-red-700">{page.negative_count || 0}</p>
                  </div>
                </div>

                {/* Sentiment bar */}
                {totalComments > 0 && (
                  <div className="flex h-2 rounded-full overflow-hidden bg-slate-100 mb-3">
                    {page.positive_count > 0 && (
                      <div className="bg-emerald-500" style={{ width: `${(page.positive_count / totalComments) * 100}%` }} />
                    )}
                    {(totalComments - (page.positive_count || 0) - (page.negative_count || 0)) > 0 && (
                      <div className="bg-slate-300" style={{ width: `${((totalComments - page.positive_count - page.negative_count) / totalComments) * 100}%` }} />
                    )}
                    {page.negative_count > 0 && (
                      <div className="bg-red-500" style={{ width: `${(page.negative_count / totalComments) * 100}%` }} />
                    )}
                  </div>
                )}

                {/* Meta */}
                <div className="flex items-center justify-between text-[11px] text-slate-400">
                  <span>
                    {page.last_scanned_at
                      ? `Quét lúc ${new Date(page.last_scanned_at).toLocaleString('vi-VN')}`
                      : 'Chưa quét'}
                  </span>
                  <span>Chu kỳ {Math.min(30, Math.max(1, page.monitor_interval_minutes || 15))}p</span>
                  <span className={`flex items-center gap-1 ${page.is_active ? 'text-emerald-500' : 'text-slate-400'}`}>
                    <span className={`w-1.5 h-1.5 rounded-full ${page.is_active ? 'bg-emerald-500' : 'bg-slate-300'}`} />
                    {page.is_active ? 'Đang theo dõi' : 'Tạm dừng'}
                  </span>
                </div>
                <div className={`mt-3 rounded-xl border px-3 py-2 text-xs font-semibold ${scanConf.cls}`}>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2 min-w-0">
                      <span className="font-black">{scanConf.label}</span>
                      <span
                        className={`px-2 py-0.5 rounded-lg border text-[10px] font-bold ${outcomeCls}`}
                        title={outcome.variant === 'partial' ? 'Một phần bài hoặc dữ liệu thiếu — xem chi tiết' : 'Kết quả crawl'}
                      >
                        {outcome.label}
                      </span>
                      {page.health_status && (
                        <span
                          className={`px-2 py-0.5 rounded-lg border text-[10px] font-bold ${healthCls}`}
                          title={HEALTH_LABELS[healthKey] || page.health_status}
                        >
                          {HEALTH_LABELS[healthKey] || page.health_status}
                        </span>
                      )}
                    </div>
                    {['scanning', 'discovering', 'processing'].includes(scanKey) && (
                      <Loader2 className="h-3.5 w-3.5 animate-spin shrink-0" />
                    )}
                  </div>
                  {page.scan_message ? (
                    <p className="mt-1 font-medium leading-5 opacity-90">{page.scan_message}</p>
                  ) : !hasCrawlDiag ? (
                    <p className="mt-1 text-[11px] font-medium opacity-80">Chưa có thông báo crawl. Bấm « Quét ngay » để lấy dữ liệu.</p>
                  ) : null}
                  {page.last_error_code && (
                    <p className="mt-1 text-[11px] font-mono text-slate-700">
                      Mã lỗi: <span className="font-bold">{page.last_error_code}</span>
                    </p>
                  )}
                  {crawlHint ? (
                    <p className="mt-1 text-[11px] font-normal leading-snug opacity-95 text-slate-800">{crawlHint}</p>
                  ) : null}
                  {(page.scan_found_count || 0) > 0 && (
                    <p className="mt-1 text-[11px] opacity-80">
                      Lần quét gần nhất ghi nhận {page.scan_found_count} bài mới/cập nhật.
                    </p>
                  )}
                  <dl className="mt-2 grid gap-1 text-[11px] font-normal opacity-90 border-t border-black/5 pt-2">
                    <div className="flex justify-between gap-2">
                      <dt className="text-slate-600 shrink-0">Quét cuối</dt>
                      <dd className="text-right font-semibold text-slate-800">{formatDateTimeVi(page.last_scanned_at) || '—'}</dd>
                    </div>
                    <div className="flex justify-between gap-2">
                      <dt className="text-slate-600 shrink-0">Crawl OK gần nhất</dt>
                      <dd className="text-right font-semibold text-slate-800">{formatDateTimeVi(page.last_success_at) || '—'}</dd>
                    </div>
                    <div className="flex justify-between gap-2">
                      <dt className="text-slate-600 shrink-0">Thời lượng crawl</dt>
                      <dd className="text-right font-semibold text-slate-800">{formatDurationSeconds(page.crawl_duration_seconds) || '—'}</dd>
                    </div>
                    <div className="flex justify-between gap-2">
                      <dt className="text-slate-600 shrink-0">Tổng bài lưu / lần quét</dt>
                      <dd className="text-right font-semibold text-slate-800">
                        {page.total_posts ?? 0} / {page.latest_posts_count ?? page.scan_found_count ?? 0}
                      </dd>
                    </div>
                  </dl>
                </div>
              </div>

              {/* Card actions */}
              <div className="flex border-t border-slate-100 divide-x divide-slate-100">
                <Link
                  to={`/monitor/${page.id}`}
                  className="flex-1 flex items-center justify-center gap-1.5 py-2.5 text-xs font-medium text-indigo-600 hover:bg-indigo-50 transition-colors"
                >
                  <Eye className="w-3.5 h-3.5" />
                  Chi tiết
                </Link>
                <button
                  onClick={() => handleRefresh(page.id)}
                  disabled={isRefreshing}
                  className="flex-1 flex items-center justify-center gap-1.5 py-2.5 text-xs font-medium text-slate-600 hover:bg-slate-50 transition-colors disabled:opacity-50"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${isRefreshing ? 'animate-spin' : ''}`} />
                  {isRefreshing ? 'Đang quét...' : 'Quét ngay'}
                </button>
                <button
                  onClick={() => handleToggle(page)}
                  className="flex-1 flex items-center justify-center gap-1.5 py-2.5 text-xs font-medium text-amber-600 hover:bg-amber-50 transition-colors"
                >
                  {page.is_active ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
                  {page.is_active ? 'Dừng' : 'Bật'}
                </button>
                <button
                  onClick={() => handleDelete(page.id, page.name)}
                  className="flex-1 flex items-center justify-center gap-1.5 py-2.5 text-xs font-medium text-red-500 hover:bg-red-50 transition-colors"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                  Xóa
                </button>
              </div>
            </div>
          )
        })}
      </div>
      {pages.length > 0 && filteredPages.length === 0 && (
        <div className="rounded-3xl border border-dashed border-slate-300 bg-white p-8 text-center text-sm font-semibold text-slate-500">
          Không có nguồn nào khớp bộ lọc hiện tại.
        </div>
      )}
    </div>
  )
}
