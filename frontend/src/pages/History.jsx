import { useState, useEffect, useCallback, useMemo } from 'react'
import {
  getAnalysisHistory,
  getUrlAnalysisHistory,
  deleteAnalysisHistoryItem,
  deleteAnalysisHistoryBulk,
  deleteAllAnalysisHistory,
  deleteUrlAnalysisHistoryItem,
  deleteUrlAnalysisHistoryBulk,
  deleteAllUrlAnalysisHistory,
  postAnalysisHistoryRoundup,
  getApiErrorMessage,
} from '../services/api'
import { useCommandCenter } from '../contexts/CommandCenterContext'
import { PageHeader, JourneyLinks, ErrorBanner } from '../components/product/ProductPrimitives'
import {
  Clock,
  Loader2,
  Search,
  ChevronLeft,
  ChevronRight,
  Sparkles,
  Filter,
  Trash2,
} from 'lucide-react'
import HistoryActivityCard from '../components/history/HistoryActivityCard'
import { dayLabelVI, getDayKey } from '../components/history/dayLabel'

const ACTIVITY_TABS = [
  { id: 'all', label: 'Tất cả' },
  { id: 'text', label: 'Văn bản' },
  { id: 'url', label: 'URL' },
]

const DAY_OPTIONS = [
  { id: '7', label: '7 ngày' },
  { id: '30', label: '30 ngày' },
  { id: '90', label: '90 ngày' },
  { id: '365', label: '1 năm' },
  { id: '0', label: 'Mọi lúc' },
]

function mergeAndSort(textItems, urlItems) {
  const rows = [
    ...textItems.map((it) => ({
      kind: 'text',
      id: it.id,
      at: it.created_at,
      title: it.title || (it.input_text || '').slice(0, 120),
      summary: (it.input_text || '').slice(0, 220),
      sentiment: it.sentiment,
      score: it.sentiment_score,
    })),
    ...urlItems.map((it) => ({
      kind: 'url',
      id: it.id,
      at: it.analyzed_at,
      title: it.title || it.url,
      summary: (it.content_preview || it.summary || it.url || '').slice(0, 220),
      sentiment: it.sentiment,
      platform: it.platform,
      risk: it.risk_level,
      score: it.sentiment_score,
    })),
  ]
  rows.sort((a, b) => {
    const ta = new Date(a.at || 0).getTime()
    const tb = new Date(b.at || 0).getTime()
    return tb - ta
  })
  return rows
}

function groupByDay(rows) {
  const map = new Map()
  for (const r of rows) {
    const k = getDayKey(r.at)
    if (!map.has(k)) map.set(k, [])
    map.get(k).push(r)
  }
  return map
}

export default function History() {
  const { buildUrl } = useCommandCenter()
  const [activityTab, setActivityTab] = useState('all')
  const [days, setDays] = useState('30')
  const [sentiment, setSentiment] = useState('all')
  const [search, setSearch] = useState('')
  const [searchApplied, setSearchApplied] = useState('')
  const [mergedRows, setMergedRows] = useState([])
  const [textOnly, setTextOnly] = useState([])
  const [urlOnly, setUrlOnly] = useState([])
  const [urlTotal, setUrlTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [page, setPage] = useState(1)
  const [selectMode, setSelectMode] = useState(false)
  const [selected, setSelected] = useState(() => new Set())
  const [roundupOpen, setRoundupOpen] = useState(false)
  const [roundupLoading, setRoundupLoading] = useState(false)
  const [roundupData, setRoundupData] = useState(null)

  const pageSize = 12
  const daysNum = days === '0' ? null : parseInt(days, 10)

  const load = useCallback(async () => {
    setLoading(true)
    setError('')
    const q = searchApplied.trim() || undefined
    const sent = sentiment === 'all' ? undefined : sentiment
    const d = daysNum

    try {
      if (activityTab === 'text') {
        const data = await getAnalysisHistory({
          limit: 100,
          offset: 0,
          days: d || undefined,
          q,
          sentiment: sent,
        })
        const list = Array.isArray(data) ? data : []
        setTextOnly(list)
        setMergedRows([])
        setUrlOnly([])
        setUrlTotal(0)
      } else if (activityTab === 'url') {
        const res = await getUrlAnalysisHistory({
          limit: 100,
          offset: 0,
          days: d || undefined,
          q,
          sentiment: sent && sent !== 'all' ? sent : 'all',
          platform: 'all',
          risk_level: 'all',
          status: 'all',
        })
        const list = Array.isArray(res?.items) ? res.items : []
        setUrlOnly(list)
        setUrlTotal(res?.total ?? list.length)
        setMergedRows([])
        setTextOnly([])
      } else {
        const [tData, uRes] = await Promise.all([
          getAnalysisHistory({
            limit: 80,
            offset: 0,
            days: d || undefined,
            q,
            sentiment: sent,
          }),
          getUrlAnalysisHistory({
            limit: 80,
            offset: 0,
            days: d || undefined,
            q,
            sentiment: sent && sent !== 'all' ? sent : 'all',
            platform: 'all',
            risk_level: 'all',
            status: 'all',
          }),
        ])
        const tList = Array.isArray(tData) ? tData : []
        const uList = Array.isArray(uRes?.items) ? uRes.items : []
        setMergedRows(mergeAndSort(tList, uList))
        setTextOnly([])
        setUrlOnly([])
        setUrlTotal(uRes?.total ?? 0)
      }
    } catch (err) {
      console.error(err)
      setError(getApiErrorMessage(err, 'Không tải được lịch sử. Kiểm tra mạng hoặc thử lại sau.'))
    } finally {
      setLoading(false)
    }
  }, [activityTab, daysNum, searchApplied, sentiment])

  useEffect(() => {
    load()
  }, [load])

  const displayRows = useMemo(() => {
    if (activityTab === 'all') return mergedRows
    if (activityTab === 'text') {
      return textOnly.map((it) => ({
        kind: 'text',
        id: it.id,
        at: it.created_at,
        title: it.title || (it.input_text || '').slice(0, 120),
        summary: (it.input_text || '').slice(0, 220),
        sentiment: it.sentiment,
        score: it.sentiment_score,
      }))
    }
    return urlOnly.map((it) => ({
      kind: 'url',
      id: it.id,
      at: it.analyzed_at,
      title: it.title || it.url,
      summary: (it.content_preview || it.summary || it.url || '').slice(0, 220),
      sentiment: it.sentiment,
      platform: it.platform,
      risk: it.risk_level,
      score: it.sentiment_score,
    }))
  }, [activityTab, mergedRows, textOnly, urlOnly])

  const paged = useMemo(() => {
    const start = (page - 1) * pageSize
    return displayRows.slice(start, start + pageSize)
  }, [displayRows, page])

  const totalPages = Math.max(1, Math.ceil(displayRows.length / pageSize))
  const grouped = useMemo(() => groupByDay(paged), [paged])

  const toggleKey = (kind, id) => `${kind}:${id}`
  const toggleOne = (kind, id) => {
    const k = toggleKey(kind, id)
    setSelected((prev) => {
      const n = new Set(prev)
      if (n.has(k)) n.delete(k)
      else n.add(k)
      return n
    })
  }

  const runRoundup = async () => {
    setRoundupLoading(true)
    setRoundupData(null)
    try {
      const d = daysNum || 7
      const r = await postAnalysisHistoryRoundup(d)
      setRoundupData(r)
    } catch (e) {
      setRoundupData({ fallback_text: 'Không gọi được tóm tắt. Thử lại sau.' })
    } finally {
      setRoundupLoading(false)
    }
  }

  const handleDeleteOne = async (kind, id) => {
    if (!window.confirm('Xóa mục này khỏi lịch sử?')) return
    try {
      if (kind === 'url') await deleteUrlAnalysisHistoryItem(id)
      else await deleteAnalysisHistoryItem(id)
      setSelected((s) => {
        const n = new Set(s)
        n.delete(toggleKey(kind, id))
        return n
      })
      await load()
    } catch (e) {
      setError(e?.response?.data?.detail || 'Xóa thất bại.')
    }
  }

  const handleDeleteSelected = async () => {
    if (selected.size === 0) return
    if (!window.confirm(`Xóa ${selected.size} mục đã chọn?`)) return
    const textIds = []
    const urlIds = []
    for (const k of selected) {
      const [kind, id] = k.split(':')
      if (kind === 'text') textIds.push(parseInt(id, 10))
      if (kind === 'url') urlIds.push(parseInt(id, 10))
    }
    try {
      if (textIds.length) await deleteAnalysisHistoryBulk(textIds)
      if (urlIds.length) await deleteUrlAnalysisHistoryBulk(urlIds)
      setSelected(new Set())
      setSelectMode(false)
      await load()
    } catch (e) {
      setError(e?.response?.data?.detail || 'Xóa hàng loạt thất bại.')
    }
  }

  const handlePurgeAll = async () => {
    if (activityTab === 'all') {
      if (!window.confirm('Xóa toàn bộ lịch sử phân tích URL và văn bản? Không hoàn tác.')) return
      try {
        await Promise.all([deleteAllUrlAnalysisHistory(), deleteAllAnalysisHistory()])
        await load()
      } catch (e) {
        setError(e?.response?.data?.detail || 'Lỗi khi xóa toàn bộ.')
      }
      return
    }
    if (activityTab === 'url') {
      if (!window.confirm('Xóa toàn bộ lịch sử phân tích URL?')) return
      try {
        await deleteAllUrlAnalysisHistory()
        await load()
      } catch (e) {
        setError(e?.response?.data?.detail || 'Lỗi xóa URL.')
      }
      return
    }
    if (!window.confirm('Xóa toàn bộ lịch sử phân tích văn bản?')) return
    try {
      await deleteAllAnalysisHistory()
      await load()
    } catch (e) {
      setError(e?.response?.data?.detail || 'Lỗi xóa văn bản.')
    }
  }

  return (
    <div className="space-y-6 animate-fade-in">
      <PageHeader
        eyebrow={(
          <span className="inline-flex items-center gap-2">
            <Clock size={14} className="text-indigo-500" />
            Hoạt động hệ thống
          </span>
        )}
        title="Lịch sử hoạt động"
        description="Phân tích văn bản đã lưu và phân tích URL — cùng bộ lọc thời gian, tìm kiếm, xóa an toàn theo từng loại."
      >
        <JourneyLinks
          items={[
            { to: buildUrl('/analyze'), label: 'Phân tích văn bản' },
            { to: buildUrl('/url-analyzer'), label: 'Phân tích URL' },
            { to: buildUrl('/dashboard'), label: 'Dashboard' },
            { to: buildUrl('/digest'), label: 'Brief' },
            { to: buildUrl('/reports'), label: 'Báo cáo' },
          ]}
        />
      </PageHeader>

      <div className="flex flex-col gap-3 rounded-2xl border border-slate-200 bg-slate-50/80 p-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex flex-wrap gap-2">
          {ACTIVITY_TABS.map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => {
                setActivityTab(t.id)
                setPage(1)
                setSelected(new Set())
              }}
              className={`rounded-xl px-4 py-2 text-xs font-bold transition ${
                activityTab === t.id
                  ? 'bg-slate-900 text-white shadow'
                  : 'bg-white text-slate-600 border border-slate-200 hover:border-indigo-200'
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => {
              setRoundupOpen(true)
              runRoundup()
            }}
            className="inline-flex items-center gap-2 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs font-bold text-amber-900 hover:bg-amber-100"
          >
            <Sparkles size={14} /> Tóm tắt nhanh (AI)
          </button>
        </div>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div>
          <label className="mb-1 block text-[10px] font-bold uppercase text-slate-400">Thời gian</label>
          <select
            value={days}
            onChange={(e) => {
              setDays(e.target.value)
              setPage(1)
            }}
            className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-bold text-slate-800"
          >
            {DAY_OPTIONS.map((o) => (
              <option key={o.id} value={o.id}>
                {o.label}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="mb-1 block text-[10px] font-bold uppercase text-slate-400">Cảm xúc</label>
          <select
            value={sentiment}
            onChange={(e) => {
              setSentiment(e.target.value)
              setPage(1)
            }}
            className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-bold text-slate-800"
          >
            <option value="all">Tất cả</option>
            <option value="positive">Tích cực</option>
            <option value="neutral">Trung lập</option>
            <option value="negative">Tiêu cực</option>
          </select>
        </div>
        <div className="sm:col-span-2">
          <label className="mb-1 block text-[10px] font-bold uppercase text-slate-400">Tìm (tiêu đề / nội dung / URL)</label>
          <div className="flex gap-2">
            <div className="relative min-w-0 flex-1">
              <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
              <input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && (setSearchApplied(search), setPage(1))}
                placeholder="Nhập từ khóa, Enter để lọc..."
                className="w-full rounded-xl border border-slate-200 bg-white py-2.5 pl-9 pr-3 text-xs font-semibold outline-none focus:ring-2 focus:ring-indigo-200"
              />
            </div>
            <button
              type="button"
              onClick={() => {
                setSearchApplied(search)
                setPage(1)
              }}
              className="shrink-0 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-bold text-white shadow hover:bg-indigo-700"
            >
              Lọc
            </button>
          </div>
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-slate-500">
          <Filter size={12} className="inline" /> {displayRows.length} mục
          {activityTab === 'url' && ` · tổng số (ước): ${urlTotal}`}
        </p>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => {
              setSelectMode((s) => !s)
              setSelected(new Set())
            }}
            className="rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-bold text-slate-700"
          >
            {selectMode ? 'Thoát chọn' : 'Chọn nhiều'}
          </button>
          {selectMode && (
            <button
              type="button"
              disabled={selected.size === 0}
              onClick={handleDeleteSelected}
              className="inline-flex items-center gap-1 rounded-xl border border-rose-200 bg-rose-50 px-3 py-1.5 text-xs font-bold text-rose-700 disabled:opacity-40"
            >
              <Trash2 size={12} /> Xóa ({selected.size})
            </button>
          )}
          <button
            type="button"
            onClick={handlePurgeAll}
            className="rounded-xl border border-amber-200 bg-amber-50/90 px-3 py-1.5 text-xs font-bold text-amber-900"
          >
            {activityTab === 'all' ? 'Xóa tất cả (URL + văn bản)…' : activityTab === 'url' ? 'Xóa toàn bộ URL' : 'Xóa toàn bộ văn bản'}
          </button>
        </div>
      </div>

      {roundupOpen && (
        <div className="rounded-2xl border border-amber-100 bg-amber-50/50 p-4 text-sm text-amber-950">
          <div className="mb-2 flex items-center justify-between">
            <p className="font-black">Tóm tắt nhanh (Gemini nếu bật; không thì thống kê)</p>
            <button type="button" onClick={() => setRoundupOpen(false)} className="text-xs font-bold text-amber-800">
              Đóng
            </button>
          </div>
          {roundupLoading && <p className="text-xs">Đang tạo tóm tắt…</p>}
          {!roundupLoading && roundupData && (
            <div className="space-y-2 text-xs">
              {roundupData.text && <p className="whitespace-pre-wrap font-medium leading-6 text-slate-800">{roundupData.text}</p>}
              {!roundupData.text && roundupData.fallback_text && (
                <p className="text-slate-600">{roundupData.fallback_text}</p>
              )}
              {roundupData.ai_error_code && roundupData.ai_error_code !== 'no_api_key' && (
                <p className="text-amber-800/80">
                  AI: {roundupData.ai_error_code === 'circuit_open' ? 'tạm tắt (circuit)' : roundupData.ai_error_code}
                  {roundupData.next_retry_at_iso ? ` — thử lại sau ${roundupData.next_retry_at_iso}` : ''}
                </p>
              )}
              {roundupData.counts && (
                <p className="text-slate-500">Văn bản: {roundupData.counts.text} · URL: {roundupData.counts.url}</p>
              )}
            </div>
          )}
        </div>
      )}

      {error && <ErrorBanner message={error} onRetry={load} />}

      {loading ? (
        <div className="space-y-3">
          <div className="h-24 animate-pulse rounded-2xl bg-slate-200/80" />
          <div className="h-24 animate-pulse rounded-2xl bg-slate-100" />
        </div>
      ) : displayRows.length === 0 ? (
        <div className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-slate-200 bg-slate-50/80 py-20 text-slate-400">
          <Clock size={40} className="mb-3 text-slate-300" />
          <p className="text-sm font-bold text-slate-500">Chưa có hoạt động nào khớp bộ lọc</p>
          <p className="mt-1 max-w-sm text-center text-xs">Thử mở rộng số ngày, bỏ lọc cảm xúc, hoặc chạy &quot;Phân tích văn bản / Phân tích URL&quot;.</p>
        </div>
      ) : (
        <div className="space-y-8">
          {Array.from(grouped.entries())
            .sort((a, b) => b[0].localeCompare(a[0]))
            .map(([dayKey, rows]) => {
              const label = dayLabelVI(rows[0]?.at)
              return (
                <div key={dayKey}>
                  <p className="mb-2 text-xs font-black uppercase tracking-wide text-slate-400">{label}</p>
                  <div className="space-y-3">
                    {rows.map((r) => (
                      <HistoryActivityCard
                        key={toggleKey(r.kind, r.id)}
                        kind={r.kind}
                        id={r.id}
                        at={r.at}
                        title={r.title}
                        summary={r.summary}
                        sentiment={r.sentiment}
                        platform={r.platform}
                        risk={r.risk}
                        score={r.score}
                        onDelete={selectMode ? undefined : () => handleDeleteOne(r.kind, r.id)}
                        selectMode={selectMode}
                        selected={selected.has(toggleKey(r.kind, r.id))}
                        onToggleSelect={() => toggleOne(r.kind, r.id)}
                      />
                    ))}
                  </div>
                </div>
              )
            })}
        </div>
      )}

      {!loading && displayRows.length > 0 && (
        <div className="flex items-center justify-center gap-3">
          <button
            type="button"
            onClick={() => setPage((p) => Math.max(1, p - 1))}
            disabled={page === 1}
            className="inline-flex items-center gap-1 rounded-xl border border-slate-200 bg-white px-4 py-2 text-xs font-bold text-slate-600 disabled:cursor-not-allowed disabled:opacity-40"
          >
            <ChevronLeft size={14} /> Trước
          </button>
          <span className="text-xs font-bold text-slate-500">
            Trang {page} / {totalPages}
          </span>
          <button
            type="button"
            onClick={() => setPage((p) => p + 1)}
            disabled={page >= totalPages}
            className="inline-flex items-center gap-1 rounded-xl border border-slate-200 bg-white px-4 py-2 text-xs font-bold text-slate-600 disabled:cursor-not-allowed disabled:opacity-40"
          >
            Sau <ChevronRight size={14} />
          </button>
        </div>
      )}
    </div>
  )
}
