import { useCallback, useDeferredValue, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  Activity,
  Copy,
  ExternalLink,
  Loader2,
  Plus,
  RefreshCw,
  Search,
  Trash2,
} from 'lucide-react'
import { PageHeader } from '../components/product/ProductPrimitives'
import {
  createMonitoredPage,
  deleteMonitoredPage,
  getMonitoredPages,
  getPageMonitorCrawlerHealth,
  normalizeMonitoredPage,
  pollMonitoredPageUntilScanned,
  refreshMonitoredPage,
  SCAN_STATUS_LABELS,
} from '../services/api'

function formatErr(err) {
  const d = err?.response?.data?.detail
  if (typeof d === 'string') return d
  if (Array.isArray(d)) return d.map((x) => x?.msg || String(x)).join(' ')
  return err?.message || 'Lỗi không xác định'
}

function shortUrl(u, max = 40) {
  if (!u) return ''
  const s = String(u)
  return s.length <= max ? s : `${s.slice(0, max)}…`
}

export default function YoutubeListen() {
  const [pages, setPages] = useState([])
  const [loading, setLoading] = useState(true)
  const [health, setHealth] = useState(null)
  const [healthLoading, setHealthLoading] = useState(true)
  const [url, setUrl] = useState('')
  const [intervalMin, setIntervalMin] = useState(5)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [notice, setNotice] = useState('')
  const [query, setQuery] = useState('')
  const [refreshingId, setRefreshingId] = useState(null)
  const dq = useDeferredValue(query.trim().toLowerCase())

  const loadPages = useCallback(async () => {
    setLoading(true)
    try {
      const rows = await getMonitoredPages()
      setPages((rows || []).map(normalizeMonitoredPage))
    } catch {
      setPages([])
    } finally {
      setLoading(false)
    }
  }, [])

  const loadHealth = useCallback(async () => {
    setHealthLoading(true)
    try {
      setHealth(await getPageMonitorCrawlerHealth())
    } catch {
      setHealth(null)
    } finally {
      setHealthLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadPages()
    void loadHealth()
  }, [loadPages, loadHealth])

  const ytPages = useMemo(
    () =>
      pages.filter(
        (p) =>
          String(p.page_type || '').toLowerCase() === 'youtube'
          || String(p.url || '').toLowerCase().includes('youtube')
          || String(p.normalized_url || '').toLowerCase().includes('youtube'),
      ),
    [pages],
  )

  const filtered = useMemo(() => {
    if (!dq) return ytPages
    return ytPages.filter((p) => {
      const hay = `${p.name || ''} ${p.url || ''}`.toLowerCase()
      return hay.includes(dq)
    })
  }, [ytPages, dq])

  const ytConfigured = !!health?.youtube_data_api_v3?.configured

  const handleAdd = async (e) => {
    e.preventDefault()
    if (!url.trim()) return
    setBusy(true)
    setErr('')
    setNotice('')
    try {
      const created = await createMonitoredPage({
        url: url.trim(),
        page_type: 'youtube',
        monitor_interval_minutes: intervalMin,
      })
      setUrl('')
      setNotice('Đã thêm nguồn. Crawler nền đang chạy…')
      await loadPages()
      if (created?.id) {
        pollMonitoredPageUntilScanned(created.id, null, { firstRun: true, intervalMs: 2500, maxWaitMs: 120000 })
          .then(() => loadPages())
          .catch(() => loadPages())
      }
    } catch (ex) {
      setErr(formatErr(ex))
    } finally {
      setBusy(false)
    }
  }

  const onRefreshOne = async (id) => {
    setRefreshingId(id)
    setErr('')
    try {
      await refreshMonitoredPage(id)
      await pollMonitoredPageUntilScanned(id, null, { firstRun: false, intervalMs: 2000, maxWaitMs: 90000 })
      await loadPages()
    } catch (ex) {
      setErr(formatErr(ex))
    } finally {
      setRefreshingId(null)
    }
  }

  const onDelete = async (id, name) => {
    if (!window.confirm(`Xóa nguồn «${name}» và dữ liệu đã crawl?`)) return
    try {
      await deleteMonitoredPage(id)
      await loadPages()
    } catch (ex) {
      setErr(formatErr(ex))
    }
  }

  const copyUrl = async (u) => {
    try {
      await navigator.clipboard.writeText(u || '')
    } catch { /* ignore */ }
  }

  return (
    <div className="animate-fade-in space-y-8">
      <PageHeader
        eyebrow={(
          <span className="inline-flex items-center gap-2">
            <Activity size={14} className="text-indigo-500" />
            YouTube Data API
          </span>
        )}
        title="Giám sát YouTube"
        description="Thêm URL kênh (ưu tiên) hoặc URL một video. Scheduler đồng bộ mô tả, bình luận (theo quota) và phân tích cảm xúc — xem chi tiết tại /monitor."
        actions={(
          <button
            type="button"
            onClick={() => {
              void loadPages()
              void loadHealth()
            }}
            disabled={loading || healthLoading}
            className="inline-flex items-center gap-2 rounded-2xl border border-slate-200 bg-white px-4 py-2.5 text-sm font-bold text-slate-800 shadow-sm hover:bg-slate-50 disabled:opacity-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-400"
          >
            {(loading || healthLoading) ? <Loader2 size={16} className="animate-spin" /> : <RefreshCw size={16} />}
            Làm mới
          </button>
        )}
      />

      <div className="flex flex-col gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm sm:flex-row sm:items-center sm:justify-between">
        <div className="min-w-0 text-sm">
          <span className="font-black text-slate-900">Scheduler</span>
          <span className="mx-2 text-slate-300">·</span>
          <span className="font-semibold text-slate-600">
            {health?.scheduler?.enabled ? 'Bật' : 'Tắt'}
            {' · '}
            {health?.scheduler?.auto_crawl_paused ? 'Tạm dừng chu kỳ' : 'Tự động'}
          </span>
        </div>
        <div className="min-w-0 text-sm">
          <span className="font-black text-slate-900">YouTube API</span>
          <span className="mx-2 text-slate-300">·</span>
          <span className={`font-semibold ${ytConfigured ? 'text-emerald-700' : 'text-amber-700'}`}>
            {ytConfigured ? 'Đã cấu hình key' : 'Thiếu YOUTUBE_API_KEY'}
          </span>
          <a
            href={health?.youtube_data_api_v3?.docs_url || 'https://developers.google.com/youtube/v3'}
            className="ml-2 font-bold text-indigo-600 underline-offset-2 hover:underline"
            target="_blank"
            rel="noreferrer"
          >
            Tài liệu
          </a>
        </div>
      </div>

      {!ytConfigured && (
        <ol className="list-decimal space-y-2 rounded-2xl border border-amber-200 bg-amber-50/80 p-4 pl-8 text-sm font-semibold text-amber-950">
          <li>Google Cloud Console → bật YouTube Data API v3.</li>
          <li>Tạo API key (nên hạn chế theo API).</li>
          <li>Thêm <code className="rounded bg-white px-1">YOUTUBE_API_KEY=...</code> vào <code className="rounded bg-white px-1">backend/.env</code>, khởi động lại backend.</li>
        </ol>
      )}

      {err && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm font-semibold text-rose-800">
          {err}
        </div>
      )}
      {notice && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm font-semibold text-emerald-900">
          {notice}
        </div>
      )}

      <form onSubmit={handleAdd} className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        <h2 className="text-lg font-black text-slate-950">Thêm nguồn YouTube</h2>
        <p className="mt-1 text-sm text-slate-600">
          Ưu tiên URL kênh (@handle, /channel/UC…). Có thể dán URL một video — hệ thống chỉ theo dõi video đó theo chu kỳ.
        </p>
        <div className="mt-4 grid gap-3 md:grid-cols-[1fr_auto]">
          <div>
            <label htmlFor="yt-url" className="mb-1 block text-xs font-bold uppercase tracking-wide text-slate-500">
              URL kênh hoặc video
            </label>
            <input
              id="yt-url"
              type="url"
              inputMode="url"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder="https://www.youtube.com/@TenKenh hoặc https://www.youtube.com/watch?v=…"
              className="w-full rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm font-semibold text-slate-900 focus:border-indigo-400 focus:bg-white focus:outline-none focus:ring-2 focus:ring-indigo-100"
            />
          </div>
          <div>
            <label htmlFor="yt-int" className="mb-1 block text-xs font-bold uppercase tracking-wide text-slate-500">
              Chu kỳ (phút)
            </label>
            <select
              id="yt-int"
              value={intervalMin}
              onChange={(e) => setIntervalMin(+e.target.value)}
              className="w-full min-w-[8rem] rounded-2xl border border-slate-200 bg-white px-3 py-3 text-sm font-bold text-slate-800 focus:border-indigo-400 focus:outline-none"
            >
              {[2, 3, 5, 10, 15, 20, 30].map((m) => (
                <option key={m} value={m}>
                  {m} phút
                </option>
              ))}
            </select>
          </div>
        </div>
        <button
          type="submit"
          disabled={busy || !url.trim()}
          className="mt-4 inline-flex items-center gap-2 rounded-2xl bg-slate-950 px-5 py-3 text-sm font-black text-white shadow-sm hover:bg-indigo-700 disabled:opacity-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-400"
        >
          {busy ? <Loader2 size={16} className="animate-spin" /> : <Plus size={16} />}
          Thêm & quét nền
        </button>
      </form>

      <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-lg font-black text-slate-950">Nguồn đang theo dõi</h2>
            <p className="text-xs text-slate-500">{ytPages.length} nguồn YouTube</p>
          </div>
          <div className="relative max-w-md flex-1">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Lọc theo tên hoặc URL…"
              className="w-full rounded-2xl border border-slate-200 py-2.5 pl-10 pr-3 text-sm focus:border-indigo-400 focus:outline-none focus:ring-2 focus:ring-indigo-100"
            />
          </div>
        </div>

        {loading && !pages.length ? (
          <div className="mt-6 space-y-3">
            {[1, 2, 3].map((k) => (
              <div key={k} className="h-16 animate-pulse rounded-2xl bg-slate-100" />
            ))}
          </div>
        ) : filtered.length === 0 ? (
          <div className="mt-6 rounded-2xl border border-dashed border-slate-200 bg-slate-50 p-8 text-center">
            <p className="text-sm font-bold text-slate-700">Chưa có nguồn YouTube</p>
            <p className="mt-2 text-xs text-slate-500">Thêm URL ở form trên hoặc mở Mạng xã hội cho Facebook / TikTok.</p>
          </div>
        ) : (
          <ul className="mt-5 space-y-2">
            {filtered.map((p) => {
              const neg24 = p.negative_ratio_24h
              const negPct = neg24 != null ? Math.round(Number(neg24) * 100) : null
              const warn = (negPct != null && negPct >= 35) || ['HIGH', 'CRITICAL'].includes(p.risk_level)
              return (
                <li
                  key={p.id}
                  className="flex flex-col gap-3 rounded-2xl border border-slate-100 bg-slate-50/80 p-3 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <Link to={`/monitor/${p.id}`} className="truncate text-sm font-black text-indigo-700 hover:underline">
                        {p.name || 'Nguồn'}
                      </Link>
                      {warn && (
                        <span className="rounded-full bg-rose-100 px-2 py-0.5 text-[10px] font-black uppercase text-rose-800">
                          Theo dõi
                        </span>
                      )}
                    </div>
                    <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-500">
                      <span className="truncate font-mono" title={p.url}>{shortUrl(p.url, 48)}</span>
                      <button
                        type="button"
                        onClick={() => copyUrl(p.url)}
                        className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-slate-200 bg-white px-2 py-0.5 font-bold text-slate-600 hover:bg-slate-100"
                        title="Sao chép URL"
                      >
                        <Copy size={12} />
                        Copy
                      </button>
                    </div>
                    <p className="mt-1 text-xs font-semibold text-slate-600">
                      {p.total_posts || 0} video · {scanStatusLabel(p.scan_status)}
                      {negPct != null && (
                        <span className={negPct >= 35 ? ' text-rose-700' : ''}>
                          {' '}
                          · BL âm ~{negPct}% / 24h
                          {p.comments_count_24h ? ` (${p.comments_count_24h} mẫu)` : ''}
                        </span>
                      )}
                    </p>
                  </div>
                  <div className="flex shrink-0 flex-wrap gap-2 sm:justify-end">
                    <Link
                      to={`/monitor/${p.id}`}
                      className="inline-flex items-center gap-1 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-black text-slate-800 hover:border-indigo-300 focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-400"
                    >
                      <ExternalLink size={13} />
                      Chi tiết
                    </Link>
                    <button
                      type="button"
                      onClick={() => onRefreshOne(p.id)}
                      disabled={refreshingId === p.id}
                      className="inline-flex items-center gap-1 rounded-xl bg-indigo-600 px-3 py-2 text-xs font-black text-white hover:bg-indigo-700 disabled:opacity-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-400"
                    >
                      {refreshingId === p.id ? <Loader2 size={13} className="animate-spin" /> : <RefreshCw size={13} />}
                      Quét
                    </button>
                    <button
                      type="button"
                      onClick={() => onDelete(p.id, p.name)}
                      className="inline-flex items-center gap-1 rounded-xl bg-rose-50 px-3 py-2 text-xs font-black text-rose-700 hover:bg-rose-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-rose-300"
                    >
                      <Trash2 size={13} />
                      Xóa
                    </button>
                  </div>
                </li>
              )
            })}
          </ul>
        )}
      </div>

      <p className="text-center text-xs font-medium text-slate-500">
        Facebook / Instagram / TikTok:{' '}
        <Link className="font-bold text-indigo-600 hover:underline" to="/monitor">Mạng xã hội</Link>
        {' · '}
        Báo:{' '}
        <Link className="font-bold text-indigo-600 hover:underline" to="/news-monitor">News Monitor</Link>
      </p>
    </div>
  )
}

function scanStatusLabel(status) {
  const s = String(status || '').toLowerCase()
  return SCAN_STATUS_LABELS[s] || status || '—'
}
