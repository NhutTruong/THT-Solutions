import { useEffect, useMemo, useState, useRef } from 'react'
import { Link2, Loader2, Send, ChevronDown, ChevronUp } from 'lucide-react'
import { crawlRun, getTopics, API_ORIGIN } from '../../services/api'
import { useAuth } from '../../hooks/useAuth'

function wsBaseFromApiOrigin() {
  try {
    const u = new URL(API_ORIGIN)
    u.protocol = u.protocol === 'https:' ? 'wss:' : 'ws:'
    return u.origin
  } catch {
    return 'ws://127.0.0.1:8001'
  }
}

export default function ManualUrlCrawlSection() {
  const { user } = useAuth()
  const wsRef = useRef(null)
  const [open, setOpen] = useState(true)
  const [crawlForm, setCrawlForm] = useState({
    urls: '',
    source: '',
    topic_id: '',
    max_chars: 4000,
    crawl_comments: false,
    comment_limit: 120,
  })
  const [topics, setTopics] = useState([])
  const [crawlStatus, setCrawlStatus] = useState('idle')
  const [crawlError, setCrawlError] = useState('')
  const [crawlNotice, setCrawlNotice] = useState('')
  const [crawlResults, setCrawlResults] = useState([])
  const [commentSummary, setCommentSummary] = useState(null)
  const [crawlProgress, setCrawlProgress] = useState(0)

  useEffect(() => {
    return () => {
      if (wsRef.current) wsRef.current.close()
    }
  }, [])

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      try {
        const data = await getTopics()
        if (!cancelled) setTopics(Array.isArray(data) ? data : [])
      } catch {
        /* silent */
      }
    })()
    return () => {
      cancelled = true
    }
  }, [])

  const parsedUrls = useMemo(() => {
    const lines = crawlForm.urls
      .split('\n')
      .map((line) => line.trim())
      .filter(Boolean)
    return Array.from(new Set(lines)).filter(
      (line) => line.startsWith('http://') || line.startsWith('https://')
    )
  }, [crawlForm.urls])

  const handleCrawl = async (e) => {
    e.preventDefault()
    setCrawlError('')
    setCrawlNotice('')
    setCrawlResults([])
    setCommentSummary(null)
    setCrawlProgress(0)
    if (wsRef.current) {
      wsRef.current.close()
      wsRef.current = null
    }
    if (parsedUrls.length === 0) {
      setCrawlError('Vui lòng nhập ít nhất 1 URL hợp lệ (http/https).')
      return
    }
    setCrawlStatus('running')
    try {
      const payload = {
        urls: parsedUrls,
        source: crawlForm.source.trim() || null,
        topic_id: crawlForm.topic_id ? Number(crawlForm.topic_id) : null,
        max_chars: crawlForm.max_chars || 4000,
        crawl_comments: !!crawlForm.crawl_comments,
        comment_limit: crawlForm.comment_limit || 120,
      }
      const data = await crawlRun(payload)

      if (data.task_id && user?.id) {
        const wsUrl = `${wsBaseFromApiOrigin()}/api/v1/ws/${user.id}`
        const ws = new WebSocket(wsUrl)
        wsRef.current = ws
        ws.onopen = () => {
          setCrawlNotice('Đang kết nối để nhận trạng thái tiến trình...')
        }
        ws.onmessage = (event) => {
          try {
            const msg = JSON.parse(event.data)
            if (msg.task_id !== data.task_id) return
            if (msg.type === 'CRAWL_PROGRESS') {
              setCrawlProgress(msg.progress ?? msg.data?.percent ?? 0)
              if (msg.data?.message) setCrawlNotice(msg.data.message)
            } else if (msg.type === 'CRAWL_RESULT') {
              setCrawlResults(msg.data?.articles || [])
              setCommentSummary(msg.data?.comments || null)
              setCrawlStatus('success')
              setCrawlProgress(100)
              setCrawlNotice(
                `Hoàn tất! Đã xử lý ${msg.data?.articles?.length || 0} bài viết.`
              )
              ws.close()
            } else if (msg.type === 'CRAWL_ERROR') {
              setCrawlError(msg.error || 'Có lỗi khi crawl')
              setCrawlStatus('error')
              ws.close()
            }
          } catch {
            /* ignore */
          }
        }
        ws.onerror = () => {}
        ws.onclose = () => {}
      } else {
        setCrawlResults(data.articles || [])
        setCommentSummary(data.comments || null)
        setCrawlNotice(`Đã xử lý ${data.articles?.length || 0} bài viết.`)
        setCrawlStatus('success')
      }
    } catch (err) {
      setCrawlError(err.response?.data?.detail || err.message || 'Không thể crawl')
      setCrawlStatus('error')
    }
  }

  return (
    <div className="rounded-2xl border border-indigo-200/80 bg-gradient-to-br from-indigo-50/40 via-white to-slate-50/30 shadow-sm overflow-hidden">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        className="w-full flex items-center justify-between gap-3 px-5 py-4 text-left bg-white/60 hover:bg-indigo-50/40 transition-colors border-b border-indigo-100/80"
      >
        <div className="flex items-center gap-3 min-w-0">
          <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-indigo-500 to-violet-600 flex items-center justify-center shadow-md shadow-indigo-200 shrink-0">
            <Link2 className="w-5 h-5 text-white" />
          </div>
          <div className="min-w-0">
            <h2 className="text-base font-bold text-slate-900">Crawl URL thủ công</h2>
            <p className="text-xs text-slate-500 truncate">
              Dán danh sách URL (mỗi dòng một link) — dùng cùng backend crawl4ai với giám sát tự động
            </p>
          </div>
        </div>
        {open ? (
          <ChevronUp className="w-5 h-5 text-slate-400 shrink-0" />
        ) : (
          <ChevronDown className="w-5 h-5 text-slate-400 shrink-0" />
        )}
      </button>

      {open && (
        <div className="p-5 space-y-4">
          {crawlError && (
            <div className="px-3 py-2 rounded-lg border border-rose-200 bg-rose-50 text-rose-700 text-sm">
              {crawlError}
            </div>
          )}
          {crawlNotice && crawlStatus !== 'running' && (
            <div className="px-3 py-2 rounded-lg border border-emerald-200 bg-emerald-50 text-emerald-800 text-sm">
              {crawlNotice}
            </div>
          )}

          <form onSubmit={handleCrawl} className="space-y-4">
            <div>
              <label className="block text-xs font-semibold text-slate-600 uppercase tracking-wider mb-1.5">
                Danh sách URL
              </label>
              <textarea
                rows={5}
                value={crawlForm.urls}
                onChange={(e) => setCrawlForm({ ...crawlForm, urls: e.target.value })}
                className="w-full rounded-xl border border-slate-200 px-4 py-3 text-sm focus:ring-2 focus:ring-indigo-300 focus:border-indigo-400 bg-white/80 font-mono"
                placeholder="https://..."
              />
              <p className="mt-1 text-[11px] text-slate-400">
                Đã nhận {parsedUrls.length} URL hợp lệ
              </p>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div>
                <label className="block text-xs font-semibold text-slate-600 uppercase tracking-wider mb-1.5">
                  Gán chủ đề (tuỳ chọn)
                </label>
                <select
                  value={crawlForm.topic_id}
                  onChange={(e) => setCrawlForm({ ...crawlForm, topic_id: e.target.value })}
                  className="w-full rounded-xl border border-slate-200 px-4 py-2.5 text-sm focus:ring-2 focus:ring-indigo-300 bg-white/80"
                >
                  <option value="">Tự gán theo từ khóa</option>
                  {topics.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.name}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 uppercase tracking-wider mb-1.5">
                  Nguồn hiển thị (tuỳ chọn)
                </label>
                <input
                  type="text"
                  value={crawlForm.source}
                  onChange={(e) => setCrawlForm({ ...crawlForm, source: e.target.value })}
                  className="w-full rounded-xl border border-slate-200 px-4 py-2.5 text-sm focus:ring-2 focus:ring-indigo-300 bg-white/80"
                  placeholder="VD: Tuổi Trẻ, Facebook..."
                />
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 items-end">
              <div>
                <label className="block text-xs font-semibold text-slate-600 uppercase tracking-wider mb-1.5">
                  Giới hạn ký tự nội dung
                </label>
                <input
                  type="number"
                  min={500}
                  max={20000}
                  value={crawlForm.max_chars}
                  onChange={(e) =>
                    setCrawlForm({ ...crawlForm, max_chars: Number(e.target.value) || 4000 })
                  }
                  className="w-full rounded-xl border border-slate-200 px-4 py-2.5 text-sm focus:ring-2 focus:ring-indigo-300 bg-white/80"
                />
              </div>
              <div className="flex items-center gap-2 pb-2">
                <input
                  id="manual-crawl-comments"
                  type="checkbox"
                  checked={crawlForm.crawl_comments}
                  onChange={(e) =>
                    setCrawlForm({ ...crawlForm, crawl_comments: e.target.checked })
                  }
                  className="rounded border-slate-300 text-indigo-600 focus:ring-indigo-400"
                />
                <label htmlFor="manual-crawl-comments" className="text-sm text-slate-700">
                  Thu thập bình luận
                </label>
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 uppercase tracking-wider mb-1.5">
                  Số bình luận tối đa
                </label>
                <input
                  type="number"
                  min={1}
                  max={500}
                  value={crawlForm.comment_limit}
                  onChange={(e) =>
                    setCrawlForm({ ...crawlForm, comment_limit: Number(e.target.value) || 120 })
                  }
                  disabled={!crawlForm.crawl_comments}
                  className="w-full rounded-xl border border-slate-200 px-4 py-2.5 text-sm focus:ring-2 focus:ring-indigo-300 bg-white/80 disabled:opacity-50"
                />
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-3">
              <button
                type="submit"
                disabled={crawlStatus === 'running'}
                className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-indigo-600 text-white text-sm font-semibold shadow-md shadow-indigo-200 hover:bg-indigo-700 disabled:opacity-60 disabled:cursor-not-allowed"
              >
                {crawlStatus === 'running' ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : (
                  <Send className="w-4 h-4" />
                )}
                Chạy crawl
              </button>
              {crawlStatus === 'running' && (
                <span className="text-sm text-slate-600">
                  {crawlProgress}% — {crawlNotice || 'Đang xử lý...'}
                </span>
              )}
            </div>
          </form>

          {crawlStatus === 'running' && (
            <div className="h-2 rounded-full bg-slate-200 overflow-hidden">
              <div
                className="h-full bg-indigo-500 transition-all duration-300"
                style={{ width: `${Math.min(100, crawlProgress)}%` }}
              />
            </div>
          )}

          {crawlResults.length > 0 && crawlStatus !== 'running' && (
            <div className="rounded-xl border border-slate-200 bg-white/90 p-4 space-y-3">
              <h3 className="text-sm font-bold text-slate-800">Kết quả ({crawlResults.length})</h3>
              <ul className="space-y-2 max-h-72 overflow-y-auto">
                {crawlResults.map((item, idx) => (
                  <li
                    key={idx}
                    className="rounded-lg border border-slate-100 bg-slate-50/80 px-3 py-2 text-sm"
                  >
                    <div className="font-semibold text-slate-900 line-clamp-2">{item.title}</div>
                    <div className="text-xs text-slate-500 mt-0.5">{item.source}</div>
                    {item.source_url && (
                      <a
                        href={item.source_url}
                        target="_blank"
                        rel="noreferrer"
                        className="text-xs text-indigo-600 hover:underline mt-1 inline-block"
                      >
                        Mở liên kết
                      </a>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {commentSummary?.total_comments != null && crawlForm.crawl_comments && (
            <p className="text-xs text-slate-500">
              Tổng bình luận thu được: {commentSummary.total_comments}
            </p>
          )}
        </div>
      )}
    </div>
  )
}
