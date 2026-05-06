import { useEffect, useState, useRef } from 'react'
import { useSearchParams } from 'react-router-dom'
import { AlertTriangle, Link2, Loader2, Search, Sparkles } from 'lucide-react'
import { analyzeUrl, getUrlAnalysisHistoryDetail } from '../services/api'
import UrlAnalyzerResultView from '../components/urlAnalyzer/UrlAnalyzerResultView'
import { formatAnalyzeUrlError } from '../utils/urlAnalyzerView'

const PLATFORMS = [
  { id: 'auto', label: 'Tự nhận diện' },
  { id: 'facebook', label: 'Facebook' },
  { id: 'instagram', label: 'Instagram' },
  { id: 'tiktok', label: 'TikTok' },
  { id: 'youtube', label: 'YouTube' },
  { id: 'news', label: 'Báo điện tử' },
  { id: 'web', label: 'Website' },
]

const LOADING_STEPS = [
  'Đang kiểm tra URL',
  'Đang crawl nội dung chính',
  'Đang lấy bình luận nếu có',
  'Đang phân tích AI',
  'Đang chờ máy chủ (crawl + AI có thể 1–3 phút)',
]

export default function UrlAnalyzer() {
  const [searchParams, setSearchParams] = useSearchParams()
  const lastHistoryOpenRef = useRef(null)
  const [url, setUrl] = useState('')
  const [platform, setPlatform] = useState('auto')
  const [loading, setLoading] = useState(false)
  const [loadingStep, setLoadingStep] = useState(0)
  const [error, setError] = useState('')
  const [result, setResult] = useState(null)

  useEffect(() => {
    const u = searchParams.get('url')
    if (typeof u === 'string' && u.trim() && !url.trim()) {
      setUrl(u.trim())
    }
  }, [searchParams, url])

  useEffect(() => {
    const hid = searchParams.get('history')
    if (!hid) {
      lastHistoryOpenRef.current = null
      return
    }
    const id = parseInt(hid, 10)
    if (Number.isNaN(id) || lastHistoryOpenRef.current === id) return
    lastHistoryOpenRef.current = id
    ;(async () => {
      try {
        const detail = await getUrlAnalysisHistoryDetail(id)
        if (detail?.response) {
          setResult(detail.response)
          setUrl(detail.response.url || detail.url || '')
        }
      } catch {
        setError('Không mở được bản ghi lịch sử từ liên kết.')
      } finally {
        setSearchParams(
          (prev) => {
            const n = new URLSearchParams(prev)
            n.delete('history')
            return n
          },
          { replace: true },
        )
      }
    })()
  }, [searchParams, setSearchParams])

  useEffect(() => {
    if (!loading) return undefined
    const id = window.setInterval(() => {
      setLoadingStep((prev) => Math.min(prev + 1, LOADING_STEPS.length - 1))
    }, 1200)
    return () => window.clearInterval(id)
  }, [loading])

  const handleAnalyze = async (e, overrideUrl = null) => {
    e?.preventDefault?.()
    const targetUrl = (overrideUrl || url).trim()
    if (!targetUrl) {
      setError('Vui lòng dán URL cần phân tích.')
      return
    }
    if (!/^https?:\/\//i.test(targetUrl)) {
      setError('URL phải bắt đầu bằng http:// hoặc https://.')
      return
    }
    setError('')
    setResult(null)
    setLoading(true)
    setLoadingStep(0)
    try {
      const data = await analyzeUrl({ url: targetUrl, platform, max_chars: 7000, max_comments: 80 })
      setResult(data)
      setUrl(targetUrl)
    } catch (err) {
      setError(formatAnalyzeUrlError(err))
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="min-h-screen w-full bg-[#f4f4f2] pb-20 pt-0">
      <section className="relative w-full overflow-hidden border-b border-slate-800/20 bg-gradient-to-br from-slate-900 via-slate-800 to-slate-900 px-4 py-8 text-white shadow-lg sm:px-10 lg:px-16 xl:px-24">
        <div className="absolute -right-20 -top-20 h-64 w-64 rounded-full bg-indigo-500/15 blur-3xl" />
        <div className="relative max-w-[90rem]">
          <div className="inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/10 px-3 py-1 text-[11px] font-bold uppercase tracking-wide text-indigo-100">
            <Sparkles size={13} />
            Đọc nhanh như một trang báo
          </div>
          <h1 className="mt-4 text-2xl font-black leading-tight tracking-tight md:text-3xl">
            Dán link — một cột nội dung, xu hướng bình luận ngay bên dưới
          </h1>
          <p className="mt-3 max-w-2xl text-sm leading-relaxed text-slate-300">
            Bố cục rộng, chữ dễ đọc; phần thừa được ẩn gọn để tiết kiệm thời gian đọc tin.
          </p>
        </div>
      </section>

      <section className="w-full border-b border-slate-200/80 bg-white px-4 py-5 shadow-sm sm:px-8 lg:px-14 xl:px-20">
        <div className="mb-4 flex flex-wrap gap-2">
          {PLATFORMS.map((p) => (
            <button
              key={p.id}
              type="button"
              onClick={() => setPlatform(p.id)}
              className={`rounded-2xl border px-3 py-2 text-xs font-bold transition ${
                platform === p.id ? 'border-indigo-300 bg-indigo-50 text-indigo-700' : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50'
              }`}
            >
              {p.label}
            </button>
          ))}
        </div>
        <form onSubmit={handleAnalyze} className="flex flex-col gap-3 lg:flex-row">
          <div className="relative flex-1">
            <Link2 className="absolute left-4 top-1/2 h-5 w-5 -translate-y-1/2 text-slate-400" />
            <input
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              disabled={loading}
              placeholder="Dán link bài báo, bài Facebook, TikTok, Instagram hoặc website cần phân tích..."
              className="w-full rounded-2xl border border-slate-200 bg-slate-50 py-4 pl-12 pr-4 text-sm font-semibold text-slate-800 outline-none transition focus:border-indigo-300 focus:bg-white focus:ring-4 focus:ring-indigo-50"
            />
          </div>
          <button
            type="submit"
            disabled={loading}
            className="inline-flex items-center justify-center gap-2 rounded-2xl bg-indigo-600 px-6 py-4 text-sm font-black text-white hover:bg-indigo-700 disabled:opacity-60"
          >
            {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Search className="h-4 w-4" />}
            {loading ? 'Đang phân tích' : 'Phân tích ngay'}
          </button>
        </form>
        {loading && (
          <div className="mt-4 rounded-2xl border border-indigo-100 bg-indigo-50 p-4">
            <div className="flex items-center justify-between text-xs font-bold text-indigo-700">
              <span>{LOADING_STEPS[loadingStep]}</span>
              <span>
                Giai đoạn {loadingStep + 1}/{LOADING_STEPS.length}
              </span>
            </div>
            <div className="mt-2 h-2 overflow-hidden rounded-full bg-white">
              <div
                className="h-full rounded-full bg-indigo-600 transition-all duration-500"
                style={{
                  width: `${Math.min(((loadingStep + 1) / LOADING_STEPS.length) * 90, 90)}%`,
                }}
              />
            </div>
            <p className="mt-2 text-[11px] font-medium leading-relaxed text-indigo-600/90">
              Thanh chỉ minh họa bước xử lý, không đồng bộ thời gian thật. Vẫn đang phân tích cho đến khi nội dung hiện bên dưới.
            </p>
          </div>
        )}
        {error && (
          <div className="mt-4 flex items-start gap-3 rounded-2xl border border-rose-200 bg-rose-50 p-4 text-sm font-semibold text-rose-700">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}
      </section>

      {result && <UrlAnalyzerResultView result={result} />}

    </div>
  )
}
