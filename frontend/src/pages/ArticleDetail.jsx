import { useEffect, useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import {
  ArrowLeft,
  ExternalLink,
  Loader2,
  RefreshCw,
  MessageSquare,
  Newspaper,
  ThumbsDown,
  ThumbsUp,
  Minus,
  ShieldAlert,
  Sparkles,
  Target,
  Layers,
  Copy,
  Users,
  Radio,
  GitBranch,
} from 'lucide-react'
import { analyzeUrl, getNewsArticleDetail, getApiErrorMessage } from '../services/api'
import ArticleFlowBlocks from '../components/article/ArticleFlowBlocks'
import UrlAnalyzerResultView from '../components/urlAnalyzer/UrlAnalyzerResultView'

function SentimentChip({ value }) {
  const s = (value || 'neutral').toLowerCase()
  if (s === 'negative') return <span className="rounded-full border border-rose-200 bg-rose-50 px-2 py-0.5 text-xs font-semibold text-rose-700">Tiêu cực</span>
  if (s === 'positive') return <span className="rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-xs font-semibold text-emerald-700">Tích cực</span>
  return <span className="rounded-full border border-slate-200 bg-slate-50 px-2 py-0.5 text-xs font-semibold text-slate-600">Trung lập</span>
}

function StatCard({ icon: Icon, label, value, tone }) {
  const tones = {
    emerald: 'border-emerald-200 bg-emerald-50 text-emerald-700',
    rose: 'border-rose-200 bg-rose-50 text-rose-700',
    slate: 'border-slate-200 bg-slate-50 text-slate-700',
    indigo: 'border-indigo-200 bg-indigo-50 text-indigo-700',
  }
  return (
    <div className={`rounded-2xl border p-4 ${tones[tone] || tones.slate}`}>
      <div className="mb-2 flex items-center gap-2 text-xs font-semibold">
        <Icon size={15} />
        {label}
      </div>
      <p className="text-2xl font-bold">{value}</p>
    </div>
  )
}

function RiskBadge({ level, score }) {
  const l = String(level || 'LOW').toUpperCase()
  const isHigh = l === 'HIGH' || l === 'CRITICAL'
  const isMed = l === 'MEDIUM' || l === 'WATCH' || l === 'MED'
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-semibold ${
        isHigh
          ? 'border-rose-200 bg-rose-50 text-rose-800'
          : isMed
            ? 'border-amber-200 bg-amber-50 text-amber-900'
            : 'border-slate-200 bg-slate-50 text-slate-700'
      }`}
    >
      Rủi ro: {l}
      {score != null && <span className="font-bold opacity-80">· {Math.round(Number(score))}/100</span>}
    </span>
  )
}

function ArticleDetailSkeleton() {
  return (
    <div className="min-h-screen bg-[var(--color-bg,#f6f7fb)] pb-20">
      <div className="border-b border-slate-200 bg-white px-4 py-4 shadow-sm sm:px-8">
        <div className="mx-auto flex max-w-[92rem] flex-wrap items-center justify-between gap-3">
          <div className="h-10 w-48 animate-pulse rounded-xl bg-slate-100" />
          <div className="flex gap-2">
            <div className="h-10 w-32 animate-pulse rounded-full bg-slate-100" />
            <div className="h-10 w-24 animate-pulse rounded-full bg-slate-100" />
          </div>
        </div>
      </div>
      <div className="mx-auto mt-6 max-w-[92rem] space-y-6 px-4 sm:px-8">
        <div className="grid gap-8 xl:grid-cols-[minmax(0,1fr)_min(100%,360px)]">
          <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm sm:p-10">
            <div className="mb-8 h-3 w-1/4 animate-pulse rounded bg-slate-200" />
            <div className="mt-4 h-10 w-[90%] max-w-4xl animate-pulse rounded-xl bg-slate-200" />
            <div className="mt-8 space-y-3">
              {[1, 2, 3, 4, 5].map((i) => (
                <div key={i} className="h-4 w-full animate-pulse rounded bg-slate-100" style={{ width: `${88 - i * 9}%` }} />
              ))}
            </div>
          </div>
          <div className="space-y-4">
            <div className="h-40 animate-pulse rounded-2xl border border-slate-200 bg-white" />
            <div className="h-72 animate-pulse rounded-2xl border border-indigo-100 bg-indigo-50/60" />
          </div>
        </div>
      </div>
    </div>
  )
}

export default function ArticleDetail() {
  const { articleId } = useParams()
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [filter, setFilter] = useState('all')
  const [lightboxUrl, setLightboxUrl] = useState(null)
  const [urlAnalyzerResult, setUrlAnalyzerResult] = useState(null)
  const [urlAnalyzerFailed, setUrlAnalyzerFailed] = useState(false)
  const [analyzeNonce, setAnalyzeNonce] = useState(0)
  const [analyzeInFlight, setAnalyzeInFlight] = useState(false)
  const [analyzeRefreshBanner, setAnalyzeRefreshBanner] = useState('')
  const [analyzeLastFinishedAt, setAnalyzeLastFinishedAt] = useState(null)

  useEffect(() => {
    let cancelled = false
    const load = async () => {
      try {
        setLoading(true)
        setError('')
        const detail = await getNewsArticleDetail(articleId, {
          comment_limit: 200,
          with_article_flow: false,
        })
        if (!cancelled) setData(detail)
      } catch (err) {
        if (!cancelled) {
          const msg = err?.response?.data?.detail
          setError(typeof msg === 'string' ? msg : 'Không tải được chi tiết bài báo.')
        }
      } finally {
        if (!cancelled) setLoading(false)
      }
    }
    load()
    return () => {
      cancelled = true
    }
  }, [articleId])

  useEffect(() => {
    setUrlAnalyzerResult(null)
    setUrlAnalyzerFailed(false)
    setAnalyzeNonce(0)
    setAnalyzeRefreshBanner('')
    setAnalyzeLastFinishedAt(null)
    setAnalyzeInFlight(false)
  }, [data?.article?.id, data?.article?.source_url])

  useEffect(() => {
    const raw = String(data?.article?.source_url || '')
      .split('#')[0]
      .trim()
    if (!raw || !/^https?:\/\//i.test(raw)) {
      return undefined
    }
    let cancelled = false
    setAnalyzeInFlight(true)
    ;(async () => {
      try {
        const res = await analyzeUrl({
          url: raw,
          platform: 'auto',
          max_chars: 7000,
          max_comments: 120,
        })
        if (cancelled) return
        setAnalyzeRefreshBanner('')
        setUrlAnalyzerResult(res)
        setUrlAnalyzerFailed(false)
        setAnalyzeLastFinishedAt(new Date().toISOString())
      } catch (err) {
        if (cancelled) return
        setUrlAnalyzerResult((prev) => {
          if (prev != null && analyzeNonce > 0) {
            setAnalyzeRefreshBanner(
              getApiErrorMessage(err, 'Không làm mới được phân tích. Dữ liệu hiển thị là bản trước đó.'),
            )
            return prev
          }
          setUrlAnalyzerFailed(true)
          return null
        })
      } finally {
        if (!cancelled) setAnalyzeInFlight(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [data?.article?.id, data?.article?.source_url, analyzeNonce])

  const article = data?.article
  const comments = Array.isArray(data?.comments) ? data.comments : []
  const featuredComments = Array.isArray(data?.featured_comments) ? data.featured_comments : []
  const summary = data?.sentiment_summary || {}
  const mediaRisk = data?.media_risk || {}
  const aiBrief = data?.ai_brief || {}
  const keyPoints = Array.isArray(data?.key_points) ? data.key_points : []
  const recommendedActions = Array.isArray(data?.recommended_actions) ? data.recommended_actions : []
  const relatedArticles = Array.isArray(data?.related_articles) ? data.related_articles : []
  const insightPack = useMemo(() => {
    const p = data?.insight_pack
    return p && typeof p === 'object' ? p : {}
  }, [data])
  const paragraphs = useMemo(() => {
    const text = article?.content || article?.summary || ''
    return String(text).split(/\n{2,}/).map((p) => p.trim()).filter(Boolean)
  }, [article])
  const articleFlow = useMemo(() => {
    const f = data?.article_flow
    return Array.isArray(f) && f.length ? f : []
  }, [data])
  const filteredComments = filter === 'all' ? comments : comments.filter((c) => c.sentiment === filter)
  const total = Number(summary.total || comments.length || 0)
  const positiveRatio = total ? Math.round(((summary.positive || 0) / total) * 100) : 0
  const negativeRatio = total ? Math.round(((summary.negative || 0) / total) * 100) : 0
  const actionHint = negativeRatio >= 35
    ? 'Ưu tiên kiểm tra nguồn gốc phản ứng tiêu cực, chuẩn bị phản hồi ngắn gọn và theo dõi thêm bình luận mới.'
    : positiveRatio >= 45
      ? 'Có thể dùng bài này như tín hiệu tích cực; tiếp tục theo dõi để phát hiện thay đổi sắc thái.'
      : 'Theo dõi thêm trước khi kết luận; dữ liệu hiện tại chưa cho thấy rủi ro nổi bật.'

  if (loading) {
    return <ArticleDetailSkeleton />
  }

  if (error || !article) {
    return (
      <div className="mx-auto max-w-xl rounded-2xl border border-rose-200 bg-rose-50 p-5 text-center text-sm text-rose-700">
        <p className="font-semibold">Không mở được chi tiết bài báo</p>
        <p className="mt-1">{error || 'Dữ liệu bài báo không hợp lệ.'}</p>
        <Link to="/news-monitor" className="mt-4 inline-flex items-center gap-2 rounded-xl bg-rose-600 px-4 py-2 text-white">
          <ArrowLeft size={16} />
          Về giám sát báo điện tử
        </Link>
      </div>
    )
  }

  const articlePageUrl = String(article.source_url || '')
    .split('#')[0]
    .trim()
  const canRunUrlAnalyzer = /^https?:\/\//i.test(articlePageUrl)

  if (canRunUrlAnalyzer && !urlAnalyzerResult && !urlAnalyzerFailed) {
    return (
      <div className="min-h-screen w-full bg-[var(--color-bg,#f6f7fb)] pb-20">
        <div className="border-b border-slate-200 bg-white px-4 py-3 shadow-sm sm:px-6">
          <Link
            to="/news-monitor"
            className="inline-flex items-center gap-2 text-sm font-semibold text-slate-700 hover:text-indigo-600"
          >
            <ArrowLeft size={16} />
            Về giám sát báo điện tử
          </Link>
          <p className="mt-2 text-xs text-slate-500">
            Đang tải cùng pipeline <strong className="text-slate-700">Phân tích URL</strong> (nội dung + bình luận) — thường 1–3 phút.
          </p>
        </div>
        <div className="flex flex-col items-center justify-center px-4 py-16">
          <Loader2 className="h-10 w-10 animate-spin text-indigo-600" aria-hidden />
          <p className="mt-4 max-w-md text-center text-sm text-slate-600">
            Bài từ giám sát tự động: hiển thị sẽ giống trang Phân tích URL (đọc báo, xu hướng bình luận, chi tiết bình luận).
          </p>
        </div>
      </div>
    )
  }

  if (urlAnalyzerResult) {
    return (
      <div className="min-h-screen w-full bg-[var(--color-bg,#f6f7fb)] pb-20 pt-0">
        <div className="border-b border-slate-200 bg-white px-4 py-3 shadow-sm sm:px-8 lg:px-14">
          <div className="mx-auto flex max-w-[min(100%,92rem)] flex-col gap-2 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between">
            <div>
              <Link
                to="/news-monitor"
                className="inline-flex min-h-[44px] items-center gap-2 text-sm font-semibold text-slate-700 hover:text-indigo-600"
              >
                <ArrowLeft size={16} aria-hidden />
                Về giám sát báo điện tử
              </Link>
              <p className="mt-1 text-xs text-slate-500">
                Bài từ <span className="font-semibold text-slate-700">crawl tự động</span> — đọc lướt bên phải (TL;DR · điểm chính), thân bài bên trái.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {analyzeLastFinishedAt && (
                <span className="text-[11px] text-slate-500" title={analyzeLastFinishedAt}>
                  Phân tích: {new Date(analyzeLastFinishedAt).toLocaleString('vi-VN')}
                </span>
              )}
              <button
                type="button"
                disabled={analyzeInFlight}
                onClick={() => {
                  setAnalyzeRefreshBanner('')
                  setAnalyzeNonce((n) => n + 1)
                }}
                className="inline-flex min-h-[44px] items-center gap-2 rounded-full border border-indigo-200 bg-indigo-50 px-4 py-2 text-xs font-semibold text-indigo-900 shadow-sm hover:bg-indigo-100 disabled:cursor-not-allowed disabled:opacity-50"
              >
                <RefreshCw size={15} className={analyzeInFlight ? 'motion-reduce:animate-none animate-spin' : ''} aria-hidden />
                Làm mới phân tích
              </button>
            </div>
          </div>
          {analyzeRefreshBanner && (
            <div
              className="mx-auto mt-2 max-w-[min(100%,92rem)] rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs font-medium text-amber-950"
              role="status"
            >
              {analyzeRefreshBanner}
            </div>
          )}
        </div>
        <UrlAnalyzerResultView result={urlAnalyzerResult} analyzing={analyzeInFlight && !!urlAnalyzerResult} />
      </div>
    )
  }

  const aiMeta = insightPack.ai_meta && typeof insightPack.ai_meta === 'object' ? insightPack.ai_meta : {}
  const execLines = Array.isArray(insightPack.executive_lines) ? insightPack.executive_lines : []
  const keyClaims = Array.isArray(insightPack.key_claims) ? insightPack.key_claims : []
  const stakeholders = Array.isArray(insightPack.stakeholder_impact) ? insightPack.stakeholder_impact : []
  const actionsStruct = Array.isArray(insightPack.recommended_actions_struct) ? insightPack.recommended_actions_struct : []
  const comms = Array.isArray(insightPack.suggested_comms) ? insightPack.suggested_comms : []
  const custQs = Array.isArray(insightPack.customer_questions) ? insightPack.customer_questions : []
  const alertKws = Array.isArray(insightPack.alert_keyword_suggestions) ? insightPack.alert_keyword_suggestions : []
  const aiOffline = aiMeta.ai_available === false
  const insufficient = insightPack.insufficient_data

  const copyText = async (text) => {
    try {
      await navigator.clipboard.writeText(text)
    } catch {
      /* ignore */
    }
  }

  return (
    <>
    <div className="space-y-6">
      {urlAnalyzerFailed && (
        <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-950">
          Không tải được bố cục Phân tích URL (timeout / nguồn chặn). Hiển thị chế độ chi tiết dự phòng — bạn vẫn có thể mở{' '}
          <Link to={`/url-analyzer?url=${encodeURIComponent(articlePageUrl)}`} className="font-bold text-indigo-600 underline">
            Phân tích URL
          </Link>{' '}
          thủ công.
        </div>
      )}
      <div className="flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between">
        <Link to="/news-monitor" className="inline-flex w-fit items-center gap-2 rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50">
          <ArrowLeft size={16} />
          Về giám sát báo điện tử
        </Link>
        <div className="flex flex-wrap items-center gap-2">
          <div className="hidden sm:flex items-center gap-1.5">
            <Link
              to="/digest"
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-[11px] font-bold text-slate-600 hover:border-indigo-200 hover:text-indigo-600"
            >
              Digest
            </Link>
            <Link
              to="/alerts"
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-[11px] font-bold text-slate-600 hover:border-indigo-200 hover:text-indigo-600"
            >
              Cảnh báo
            </Link>
            <Link
              to="/topics"
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-[11px] font-bold text-slate-600 hover:border-indigo-200 hover:text-indigo-600"
            >
              Chủ đề
            </Link>
          </div>
          <SentimentChip value={article.sentiment} />
          <RiskBadge level={mediaRisk.level} score={mediaRisk.score} />
        </div>
      </div>

      {aiOffline && (
        <div className="rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-700">
          <span className="font-bold text-slate-900">AI: chế độ dự phòng. </span>
          Phân tích có cấu trúc đang dùng luật/heuristic từ dữ liệu đã crawl (không cần quota LLM). Luồng đọc tin vẫn bình thường.
          {aiMeta.reason && <span className="ml-1 text-xs text-slate-500">({String(aiMeta.reason)})</span>}
        </div>
      )}

      <article className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="mb-4 flex items-start gap-3">
          <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-indigo-600 text-white">
            <Newspaper size={18} />
          </div>
          <div className="min-w-0 flex-1">
            <p className="text-xs font-semibold uppercase tracking-wide text-indigo-600">{data.topic_name || 'Chủ đề theo dõi'}</p>
            <h1 className="mt-1 text-2xl font-bold leading-snug tracking-normal text-slate-950 [text-wrap:balance] antialiased">
              {article.title || 'Không tiêu đề'}
            </h1>
            <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-slate-500">
              <span>
                Nguồn: <strong className="text-slate-700">{article.source || '—'}</strong>
              </span>
              {article.published_date && <span>Ngày đăng: {new Date(article.published_date).toLocaleString('vi-VN')}</span>}
              {article.author && <span>Tác giả: {article.author}</span>}
              <span>Lượt xem: {article.view_count ?? 0}</span>
              {article.source_url && (
                <a href={article.source_url} target="_blank" rel="noreferrer" className="font-bold text-indigo-600 hover:underline">
                  Link gốc
                </a>
              )}
            </div>
          </div>
        </div>

        {articleFlow.length > 0 && (
          <section className="mb-6 rounded-2xl border border-slate-200 bg-slate-50/60 p-4">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-bold text-slate-900">Luồng đọc tin (theo HTML bài gốc)</h2>
              <Link
                to={`/url-analyzer?url=${encodeURIComponent(String((article.source_url || '').split('#')[0]))}`}
                className="text-xs font-bold text-indigo-600 hover:underline"
              >
                Phân tích URL đầy đủ
              </Link>
            </div>
            <ArticleFlowBlocks blocks={articleFlow} onImageClick={setLightboxUrl} />
          </section>
        )}

        <p className="mb-3 text-[11px] font-semibold uppercase tracking-wide text-slate-500">Báo cáo nhanh — tín hiệu từ dữ liệu đã crawl + AI (kiểm chứng độc lập)</p>

        <div className="mb-5 grid gap-3 lg:grid-cols-[1.2fr_0.8fr]">
          <div className="rounded-2xl border border-slate-200 bg-slate-50/80 p-4">
            <p className="text-xs font-bold uppercase tracking-wide text-slate-600">Dữ liệu crawl / tóm tắt nhanh</p>
            <p className="mt-2 text-sm leading-relaxed text-slate-800">
              {aiBrief.summary || article.summary || paragraphs[0] || 'Chưa có tóm tắt. Mở bài gốc để lấy ngữ cảnh.'}
            </p>
            <p className="mt-2 text-[11px] text-slate-500">{aiBrief.source === 'llm' ? 'Tóm tắt: LLM trên nội dung đã lưu' : 'Tóm tắt: luật từ nội dung đã lưu'}</p>
          </div>
          <div className="rounded-2xl border border-amber-200 bg-amber-50/90 p-4">
            <p className="text-xs font-bold uppercase tracking-wide text-amber-800">Mức rủi ro (hệ thống)</p>
            <p className="mt-1 text-2xl font-bold text-amber-950">
              {Math.round(mediaRisk.score || 0)}/100 <span className="text-sm font-bold">({mediaRisk.level || 'LOW'})</span>
            </p>
            <p className="mt-1 text-sm leading-relaxed text-amber-950">{(mediaRisk.reasons || [actionHint]).filter(Boolean).join('; ')}</p>
            {insightPack.risk_explain && <p className="mt-2 text-xs text-amber-900/90">Giải thích thêm: {insightPack.risk_explain}</p>}
          </div>
        </div>

        <div className="mb-5 rounded-2xl border border-indigo-200 bg-gradient-to-br from-indigo-50/90 to-white p-5">
          <div className="mb-2 flex items-center justify-between gap-2">
            <h2 className="flex items-center gap-2 text-sm font-bold text-indigo-950">
              <Sparkles size={16} className="text-indigo-500" />
              Tóm tắt quản lý (AI / heuristic)
            </h2>
            {insufficient && <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-bold text-amber-900">insufficient_data</span>}
          </div>
          {execLines.length > 0 ? (
            <ul className="space-y-1.5 text-sm leading-6 text-slate-800">
              {execLines.map((line, idx) => (
                <li key={idx} className="flex gap-2">
                  <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-indigo-400" />
                  <span>{line}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-slate-600">Chưa có tóm tắt cấp quản lý. Vẫn có thể dùng khối ý chính bên dưới (trích từ văn bản).</p>
          )}
        </div>

        <div className="mb-5 grid gap-3 lg:grid-cols-2">
          <section className="rounded-2xl border border-slate-200 p-4">
            <h2 className="text-sm font-bold text-slate-900">Luận điểm / sự kiện cần nắm</h2>
            <ul className="mt-3 space-y-2">
              {(keyClaims.length ? keyClaims : keyPoints.map((t) => ({ text: t, needs_verification: true }))).map((c, idx) => {
                const text = typeof c === 'string' ? c : c.text
                const needs = typeof c === 'object' && c ? c.needs_verification : true
                return (
                  <li key={idx} className="text-sm leading-6 text-slate-800">
                    <span className="text-slate-500">· </span>
                    {text}
                    {needs && (
                      <span className="ml-2 inline-block rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-bold text-amber-900">cần kiểm chứng</span>
                    )}
                  </li>
                )
              })}
            </ul>
          </section>
          <section className="rounded-2xl border border-slate-200 p-4">
            <h2 className="flex items-center gap-2 text-sm font-bold text-slate-900">
              <Users size={16} className="text-slate-500" />
              Tác động theo nhóm
            </h2>
            {stakeholders.length > 0 ? (
              <ul className="mt-3 space-y-2 text-sm text-slate-800">
                {stakeholders.map((s, idx) => (
                  <li key={idx}>
                    <span className="font-bold text-slate-900">{s.group}</span>
                    {s.note && <p className="mt-0.5 text-slate-600">{s.note}</p>}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mt-3 text-sm text-slate-600">Chưa tách nhóm; xem mục ảnh hưởng tổng hợp bên dưới (heuristic từ sentiment).</p>
            )}
          </section>
        </div>

        <div className="mb-5 grid gap-3 lg:grid-cols-2">
          <section className="rounded-2xl border border-emerald-200 bg-emerald-50/50 p-4">
            <h2 className="flex items-center gap-2 text-sm font-bold text-emerald-900">
              <Target size={16} />
              Hành động đề xuất (ưu tiên)
            </h2>
            {actionsStruct.length > 0 ? (
              <ul className="mt-3 space-y-2 text-sm text-emerald-950">
                {actionsStruct.map((a, idx) => (
                  <li key={idx} className="rounded-xl border border-emerald-100 bg-white/80 p-2">
                    <p>{a.text}</p>
                    <p className="mt-1 text-[11px] font-bold text-emerald-800">
                      {(a.priority || 'medium').toString()} {a.deadline_hint && <>· hạn: {a.deadline_hint}</>}
                    </p>
                  </li>
                ))}
              </ul>
            ) : (
              <ul className="mt-3 space-y-2 text-sm text-emerald-950">
                {(recommendedActions.length ? recommendedActions : [actionHint]).map((item, idx) => (
                  <li key={idx}>- {item}</li>
                ))}
              </ul>
            )}
          </section>
          <section className="rounded-2xl border border-indigo-200 bg-indigo-50/40 p-4">
            <h2 className="flex items-center gap-2 text-sm font-bold text-indigo-950">
              <Radio size={16} className="text-indigo-600" />
              Gợi ý thông điệp (PR)
            </h2>
            {comms.length > 0 ? (
              <ul className="mt-3 space-y-3 text-sm text-indigo-950">
                {comms.map((c, idx) => (
                  <li key={idx} className="rounded-xl border border-indigo-100 bg-white/90 p-3">
                    <p className="text-[11px] font-semibold uppercase text-indigo-500">{c.tone}</p>
                    <p className="mt-1 leading-relaxed">{c.text}</p>
                    <button
                      type="button"
                      onClick={() => copyText(c.text || '')}
                      className="mt-2 inline-flex items-center gap-1 text-[11px] font-bold text-indigo-600 hover:underline"
                    >
                      <Copy size={12} />
                      Copy
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mt-3 text-sm text-indigo-900/80">Chưa sinh sẵn 3 khẩu; dùng khối tóm tắt trên hoặc mở bài gốc soạn thủ công.</p>
            )}
          </section>
        </div>

        {(insightPack.narrative_framing || insightPack.compare_sources_note || alertKws.length > 0 || insightPack.clustering_hint) && (
          <div className="mb-5 grid gap-3 md:grid-cols-2">
            {insightPack.narrative_framing && (
              <section className="rounded-2xl border border-slate-200 p-4">
                <h2 className="text-sm font-bold text-slate-900">Khung tường thuật (giọng điệu trọng tâm)</h2>
                <p className="mt-2 text-sm text-slate-700">{insightPack.narrative_framing}</p>
              </section>
            )}
            {insightPack.compare_sources_note && (
              <section className="rounded-2xl border border-slate-200 p-4">
                <h2 className="flex items-center gap-2 text-sm font-bold text-slate-900">
                  <GitBranch size={16} />
                  So sánh nguồn (cùng chủ đề)
                </h2>
                <p className="mt-2 text-sm text-slate-700">{insightPack.compare_sources_note}</p>
              </section>
            )}
            {alertKws.length > 0 && (
              <section className="rounded-2xl border border-amber-200 bg-amber-50/60 p-4 md:col-span-2">
                <h2 className="text-sm font-bold text-amber-900">Gợi ý từ khóa cảnh báo (từ bài này)</h2>
                <div className="mt-2 flex flex-wrap gap-2">
                  {alertKws.map((k) => (
                    <span key={k} className="rounded-full border border-amber-200 bg-white px-2.5 py-1 text-xs font-bold text-amber-900">
                      {k}
                    </span>
                  ))}
                </div>
                <div className="mt-2 flex flex-wrap gap-2">
                  <Link to="/alerts" className="text-xs font-bold text-amber-800 hover:underline">
                    Mở cảnh báo →
                  </Link>
                  <button
                    type="button"
                    onClick={() => copyText(alertKws.join(', '))}
                    className="text-xs font-bold text-amber-800 hover:underline"
                  >
                    Copy từ khóa
                  </button>
                </div>
              </section>
            )}
            {insightPack.clustering_hint && (
              <section className="rounded-2xl border border-dashed border-slate-200 bg-slate-50/80 p-4 md:col-span-2">
                <h2 className="text-sm font-bold text-slate-800">Cụm tin (roadmap)</h2>
                <p className="mt-1 text-sm text-slate-600">{insightPack.clustering_hint}</p>
              </section>
            )}
          </div>
        )}

        {custQs.length > 0 && (
          <section className="mb-5 rounded-2xl border border-rose-100 bg-rose-50/50 p-4">
            <h2 className="text-sm font-bold text-rose-900">Câu hỏi / băn khoăn tiềm tàng từ độc giả (trích từ bài và tín hiệu chung)</h2>
            <ul className="mt-2 list-inside list-disc text-sm text-rose-950">
              {custQs.map((q, i) => (
                <li key={i}>{q}</li>
              ))}
            </ul>
          </section>
        )}

        <div className="mb-2 grid gap-3 lg:grid-cols-2">
          <section className="rounded-2xl border border-slate-200 bg-slate-50/60 p-4">
            <h2 className="flex items-center gap-2 text-sm font-bold text-slate-900">
              <Sparkles size={16} className="text-indigo-500" />
              Ý chính (heuristic từ văn bản)
            </h2>
            <ul className="mt-3 space-y-2 text-sm leading-6 text-slate-700">
              {(keyPoints.length ? keyPoints : ['Chưa đủ nội dung để trích ý chính.']).map((item, idx) => (
                <li key={idx}>- {item}</li>
              ))}
            </ul>
          </section>
          <section className="rounded-2xl border border-rose-100 bg-rose-50/60 p-4">
            <h2 className="flex items-center gap-2 text-sm font-bold text-rose-900">
              <ShieldAlert size={16} />
              Ảnh hưởng truyền thông (bình luận + bài)
            </h2>
            <p className="mt-3 text-sm leading-6 text-rose-950">{data.implication || actionHint}</p>
          </section>
        </div>

        <div className="rounded-2xl border border-slate-100 bg-slate-50/70 p-4">
          <p className="mb-3 text-xs font-bold uppercase tracking-wide text-slate-500">Dữ liệu crawl: thân bài (đã lưu)</p>
          <div className="space-y-3 text-[15px] leading-7 text-slate-800">
            {paragraphs.length > 0
              ? paragraphs.slice(0, 8).map((p, idx) => <p key={idx}>{p}</p>)
              : <p className="text-slate-500">Chưa có nội dung chi tiết trong cơ sở dữ liệu (vẫn có thể mở link gốc).</p>}
          </div>
        </div>

        {article.source_url && (
          <a
            href={article.source_url}
            target="_blank"
            rel="noreferrer"
            className="mt-5 inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700"
          >
            <ExternalLink size={16} />
            Mở bài gốc
          </a>
        )}
      </article>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatCard icon={MessageSquare} label="Tổng bình luận" value={summary.total || comments.length || 0} tone="indigo" />
        <StatCard icon={ThumbsUp} label={`Tích cực (${positiveRatio}%)`} value={summary.positive || 0} tone="emerald" />
        <StatCard icon={Minus} label="Trung lập" value={summary.neutral || 0} tone="slate" />
        <StatCard icon={ThumbsDown} label={`Tiêu cực (${negativeRatio}%)`} value={summary.negative || 0} tone="rose" />
      </div>

      <section className="rounded-2xl border border-amber-200 bg-amber-50/60 p-5">
        <h2 className="text-sm font-bold text-amber-950">Bình luận nổi bật</h2>
        {featuredComments.length > 0 ? (
          <div className="mt-3 grid gap-3 lg:grid-cols-2">
            {featuredComments.map((comment, idx) => (
              <CommentCard key={`featured-${idx}`} comment={comment} featured />
            ))}
          </div>
        ) : (
          <p className="mt-3 rounded-2xl border border-amber-100 bg-white/70 p-4 text-sm text-amber-900">
            Chưa có bình luận nổi bật. Hệ thống sẽ hiển thị khi có bình luận đủ tương tác hoặc đủ tín hiệu cảm xúc.
          </p>
        )}
      </section>

      {relatedArticles.length > 0 && (
        <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="flex items-center gap-2 text-sm font-bold text-slate-900"><Layers size={16} className="text-indigo-500" />Cụm tin liên quan</h2>
          <div className="mt-3 grid gap-3 lg:grid-cols-2">
            {relatedArticles.map((item) => (
              <Link key={item.id} to={`/news-monitor/articles/${item.id}`} className="rounded-2xl border border-slate-100 bg-slate-50 p-4 hover:border-indigo-200 hover:bg-indigo-50">
                <p className="line-clamp-2 text-sm font-bold text-slate-900">{item.title}</p>
                <div className="mt-2 flex items-center gap-2 text-xs text-slate-500">
                  <span>{item.source}</span>
                  <SentimentChip value={item.sentiment} />
                </div>
              </Link>
            ))}
          </div>
        </section>
      )}

      <section className="rounded-2xl border border-slate-200 bg-white shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 p-5">
          <h2 className="text-base font-bold text-slate-900">Bình luận ({filteredComments.length})</h2>
          <div className="flex flex-wrap gap-1">
            {['all', 'positive', 'neutral', 'negative'].map((item) => (
              <button
                key={item}
                type="button"
                onClick={() => setFilter(item)}
                className={`rounded-full px-3 py-1 text-xs font-semibold ${
                  filter === item ? 'bg-indigo-600 text-white' : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
                }`}
              >
                {item === 'all' ? 'Tất cả' : item === 'positive' ? 'Tích cực' : item === 'negative' ? 'Tiêu cực' : 'Trung lập'}
              </button>
            ))}
          </div>
        </div>
        <div className="divide-y divide-slate-100">
          {filteredComments.map((comment, idx) => (
            <CommentCard key={`${comment.news_article_id}-${idx}`} comment={comment} />
          ))}
          {filteredComments.length === 0 && (
            <p className="p-8 text-center text-sm text-slate-400">Chưa có bình luận trong bộ lọc này.</p>
          )}
        </div>
      </section>
    </div>
    {lightboxUrl && (
      <div
        className="fixed inset-0 z-[60] flex items-center justify-center bg-black/80 p-4"
        role="presentation"
        onClick={() => setLightboxUrl(null)}
      >
        <img
          src={lightboxUrl}
          alt=""
          className="max-h-[90vh] max-w-full object-contain"
          onClick={(e) => e.stopPropagation()}
        />
      </div>
    )}
  </>
  )
}

function CommentCard({ comment, featured = false }) {
  return (
    <div className={`p-4 ${featured ? 'rounded-xl border border-amber-100 bg-white shadow-sm' : ''}`}>
      <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm font-semibold text-slate-900">{comment.username || 'Ẩn danh'}</p>
        <SentimentChip value={comment.sentiment} />
      </div>
      <p className="whitespace-pre-wrap text-sm leading-relaxed text-slate-700">{comment.comment_text}</p>
      <div className="mt-2 flex flex-wrap gap-3 text-xs text-slate-500">
        <span>{comment.source}</span>
        {comment.emotion_label && <span>Cảm xúc: {comment.emotion_label}</span>}
        {(comment.like_count || 0) > 0 && <span>{comment.like_count} thích</span>}
        {(comment.reply_count || 0) > 0 && <span>{comment.reply_count} phản hồi</span>}
        {comment.created_at && <span>{new Date(comment.created_at).toLocaleString('vi-VN')}</span>}
      </div>
    </div>
  )
}
