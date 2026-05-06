import { Fragment, useEffect, useMemo, useState } from 'react'
import {
  AlertTriangle,
  ExternalLink,
  Loader2,
  MessageSquare,
  Minus,
  Quote,
  ShieldAlert,
  Sparkles,
  TrendingDown,
  TrendingUp,
  ListChecks,
} from 'lucide-react'
import {
  articleParagraphs,
  buildExecutiveBullets,
  buildTldrParagraphs,
  commentDominantLabel,
  dedupeRoughStrings,
  filterNoiseParagraphs,
  isLikelyNewsSubhead,
  looksLikeUrl,
  normalizeResult,
  refineHeadline,
  sentimentLabel,
  sourceSiteLabel,
  stripInlineNoise,
  isFinanceSidebarTeaser,
} from '../../utils/urlAnalyzerView'

function Badge({ children, tone = 'slate' }) {
  const tones = {
    slate: 'border-slate-200 bg-slate-50 text-slate-700',
    indigo: 'border-indigo-200 bg-indigo-50 text-indigo-700',
    emerald: 'border-emerald-200 bg-emerald-50 text-emerald-700',
    amber: 'border-amber-200 bg-amber-50 text-amber-800',
    rose: 'border-rose-200 bg-rose-50 text-rose-700',
    purple: 'border-purple-200 bg-purple-50 text-purple-700',
  }
  return <span className={`inline-flex rounded-full border px-2.5 py-1 text-xs font-bold ${tones[tone] || tones.slate}`}>{children}</span>
}

function prFallbackActions(commentDominant) {
  const base = [
    'Đối chiếu nhanh headline/ảnh và lead với bài gốc trước khi đăng phản hồi công khai.',
    'Chuẩn bị 1 đoạn trả lời ngắn (3–5 câu), tránh tranh luận dài trên các bình luận được kéo vào chủ đề phụ.',
    'Ưu tiên cập nhật FAQ hoặc mô tả nếu bài có tính thông tin dễ hiểu nhầm.',
  ]
  const d = commentDominant?.key
  if (d === 'negative') {
    return [
      'Có xu hướng tranh luận/tiêu cực trong mẫu — có thể chuẩn bị đính chính hoặc bổ sung nguồn tham khảo (không khẳng định nguyên nhân).',
      ...base,
    ].slice(0, 5)
  }
  if (d === 'positive') {
    return ['Mẫu nghiêng tích cực — có thể ghi nhận điểm mạnh trong nội bộ và theo dõi thêm thay đổi sắc thái.', ...base].slice(0, 5)
  }
  return base
}

function tldrDataSourceNote(view, execPack) {
  const lines = view?.ai?.summary_lines?.length || view?.summary_lines?.length
  if (lines) return 'Nguồn: tóm tắt có cấu trúc từ nội dung bài đã crawl (có thể kèm AI).'
  if (execPack.source === 'key_points') return 'Nguồn: ý chính trích từ phân tích có cấu trúc.'
  if (execPack.source === 'summary_lines') return 'Nguồn: khối tóm tắt nhiều câu.'
  return 'Nguồn: tóm tắt tổng hợp; khi thiếu AI, hệ thống dùng heuristic từ văn bản.'
}

export default function UrlAnalyzerResultView({ result, analyzing = false }) {
  const [lightbox, setLightbox] = useState(null)
  const [commentSearch, setCommentSearch] = useState('')
  const [commentSort, setCommentSort] = useState('likes')
  const [insightTab, setInsightTab] = useState('points')
  const [showExtraPoints, setShowExtraPoints] = useState(false)

  const view = useMemo(() => normalizeResult(result), [result])

  const displayHeadline = useMemo(() => {
    const pickReadable = (x) => {
      const s = (x || '').trim()
      if (!s || looksLikeUrl(s)) return null
      return s
    }
    const ordered = [
      pickReadable(view?.article?.title),
      pickReadable(view?.title),
      pickReadable(view?.contentBlock?.title_preview),
    ].filter(Boolean)
    if (ordered.length) return ordered[0]
    return 'Không có tiêu đề'
  }, [view])

  const refinedTitle = useMemo(() => {
    const r = refineHeadline(displayHeadline)
    return r || displayHeadline || 'Không có tiêu đề'
  }, [displayHeadline])

  const siteBrand = useMemo(() => sourceSiteLabel(view?.url || ''), [view?.url])

  const articleImages = useMemo(() => {
    const m = view?.media
    if (!Array.isArray(m)) return []
    return m.filter((it) => it && it.url && (it.type === 'image' || !it.type || it.type !== 'video'))
  }, [view?.media])

  const articleFlow = useMemo(() => {
    const f = view?.contentBlock?.article_flow
    return Array.isArray(f) && f.length ? f : []
  }, [view?.contentBlock?.article_flow])

  const useArticleFlow = articleFlow.length > 0

  const articleFlowParagraphCount = useMemo(
    () => articleFlow.filter((b) => b && b.type === 'paragraph').length,
    [articleFlow],
  )

  const articleParas = useMemo(() => {
    const raw = view?.contentBlock?.main_text || view?.content_preview || ''
    return filterNoiseParagraphs(articleParagraphs(raw))
      .map((p) => stripInlineNoise(p))
      .filter(Boolean)
  }, [view])

  const filteredComments = useMemo(() => {
    const rows = [...(view?.comments || [])]
    const q = commentSearch.trim().toLowerCase()
    if (q) {
      return rows.filter((c) =>
        `${c.displayText || ''} ${c.displayAuthor || ''}`.toLowerCase().includes(q),
      )
    }
    return rows
  }, [view?.comments, commentSearch])

  const sortedComments = useMemo(() => {
    const rows = [...filteredComments]
    if (commentSort === 'likes') {
      rows.sort((a, b) => (Number(b.like_count) || 0) - (Number(a.like_count) || 0))
    } else if (commentSort === 'newest') {
      rows.sort((a, b) => {
        const ta = a.created_at ? new Date(a.created_at).getTime() : 0
        const tb = b.created_at ? new Date(b.created_at).getTime() : 0
        return tb - ta
      })
    }
    return rows
  }, [filteredComments, commentSort])

  const commentSentimentCounts = useMemo(() => {
    const s = view?.comments_sentiment_summary || {}
    const positive = Number(s.positive) || 0
    const neutral = Number(s.neutral) || 0
    const negative = Number(s.negative) || 0
    const total = positive + neutral + negative
    return { positive, neutral, negative, total }
  }, [view])

  const commentDominant = useMemo(
    () =>
      commentDominantLabel(
        commentSentimentCounts.positive,
        commentSentimentCounts.neutral,
        commentSentimentCounts.negative,
      ),
    [commentSentimentCounts],
  )

  const sentimentBarPct = useMemo(() => {
    const { positive, neutral, negative, total } = commentSentimentCounts
    if (!total)
      return { p: 0, n: 0, g: 0, pp: 0, np: 0, gp: 0 }
    const p = (positive / total) * 100
    const n = (neutral / total) * 100
    const g = (negative / total) * 100
    return {
      p,
      n,
      g,
      pp: Math.round((positive / total) * 100),
      np: Math.round((neutral / total) * 100),
      gp: Math.round((negative / total) * 100),
    }
  }, [commentSentimentCounts])

  const notableBlurbs = useMemo(() => {
    const rows = view?.publicReaction?.notable_comments
    if (!Array.isArray(rows)) return []
    return rows.slice(0, 3).map((row, idx) => {
      const txt = (row.comment_text ?? row.text ?? row.displayText ?? '').trim()
      return { id: row.id ?? idx, text: txt, sentiment: row.sentiment }
    }).filter((x) => x.text)
  }, [view])

  const bulletPack = useMemo(() => buildExecutiveBullets(view, { maxBullets: 14 }), [view])

  const tldrChunks = useMemo(() => buildTldrParagraphs(view, 4), [view])

  const actionPack = useMemo(() => {
    const fromRecommendation = String(view.ai_recommendation || '')
      .split(/\n+/)
      .map((s) => s.replace(/^[\d).\s]+/, '').trim())
      .filter(Boolean)
    const merged = dedupeRoughStrings([...(Array.isArray(view.actions) ? view.actions : []), ...fromRecommendation])
    if (merged.length) return merged.slice(0, 6)
    return prFallbackActions(commentDominant)
  }, [view, commentDominant])

  const quickReadLines = useMemo(() => {
    if (tldrChunks.length) return tldrChunks
    return bulletPack.bullets.slice(0, 4)
  }, [tldrChunks, bulletPack])

  useEffect(() => {
    if (result) setCommentSearch('')
  }, [result])

  useEffect(() => {
    setShowExtraPoints(false)
    setInsightTab('points')
  }, [result])

  if (!view) return null

  const contentSentChip = sentimentLabel(view.sentiment)
  const articleRiskLevel = view.risk_level || view.article?.risk_level

  const tabBtn =
    'min-h-[40px] flex-1 rounded-xl px-2 py-2 text-center text-[11px] font-semibold leading-tight transition sm:text-xs'

  return (
    <section className="relative w-full space-y-10 px-4 sm:px-8 lg:px-14 xl:px-20 2xl:px-24">
      {analyzing && (
        <div
          className="pointer-events-none absolute left-0 right-0 top-0 z-[15] flex justify-center px-4 pt-4 sm:pt-8"
          aria-live="polite"
        >
          <span className="pointer-events-auto inline-flex items-center gap-2 rounded-full border border-indigo-200 bg-white/95 px-4 py-2 text-xs font-semibold text-indigo-900 shadow-lg">
            <Loader2 size={14} className="motion-reduce:animate-none animate-spin text-indigo-600" aria-hidden /> Đang cập nhật phân
            tích (crawl + phân nhánh)…
          </span>
        </div>
      )}
          {view.partialNote && view.quality?.status !== 'poor' && (
            <div className="rounded-3xl border border-blue-200 bg-blue-50 p-4 text-sm font-semibold text-blue-950 shadow-sm">
              <span className="font-black">Ghi chú crawl: </span>
              {view.partialNote}
            </div>
          )}
          {view.socialCrawl && !view.socialCrawl?.json_embed_match && (
            <div className="rounded-3xl border border-slate-200 bg-slate-50 p-4 text-xs font-semibold text-slate-700">
              Instagram/TikTok: không khớp JSON nhúng — caption/metrics có thể lấy từ OG hoặc crawl thô; kết quả có thể là partial.
            </div>
          )}
          {view.quality?.status === 'poor' && (
            <div className="rounded-3xl border border-amber-200 bg-amber-50 p-5 text-amber-900 shadow-sm">
              <div className="flex items-start gap-3">
                <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0" />
                <div>
                  <p className="text-sm font-black">Chưa trích xuất được nội dung chính</p>
                  <p className="mt-1 text-sm leading-6">
                    {view.quality?.message || 'Facebook có thể yêu cầu đăng nhập, bài không public hoặc crawler đang bị chặn. Hệ thống không dùng text rác để tóm tắt AI.'}
                  </p>
                  {view.contentBlock?.title_preview && (
                    <p className="mt-2 rounded-2xl bg-white/70 p-3 text-sm font-semibold">
                      Preview lấy được: {view.contentBlock.title_preview}
                    </p>
                  )}
                  <div className="mt-3 flex flex-wrap gap-2 text-xs font-bold">
                    {(view.quality?.suggestions || ['Thử link canonical', 'Kiểm tra bài có public không', 'Cập nhật Facebook cookie/storage state', 'Crawl lại']).map((item) => (
                      <span key={item} className="rounded-full bg-white px-3 py-1">{item}</span>
                    ))}
                  </div>
                </div>
              </div>
            </div>
          )}
          <div className="mx-auto grid w-full max-w-[min(100%,92rem)] gap-10 lg:gap-12 xl:grid-cols-[minmax(0,1fr)_min(100%,380px)] xl:items-start">
            <article className="min-w-0 rounded-sm border border-slate-200/90 bg-white px-5 py-10 shadow-[0_2px_28px_rgba(15,23,42,0.06)] sm:px-10 sm:py-12 md:px-12 md:py-14">
            <header className="border-b border-slate-200 pb-8 text-left">
              <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                {siteBrand || (view.source?.platform || view.source_type || 'Nguồn tin').toString()}
                {view.source?.crawled_at ? (
                  <>
                    {' '}
                    · {new Date(view.source.crawled_at).toLocaleString('vi-VN')}
                  </>
                ) : null}
              </p>
              <div className="mt-4 flex flex-wrap gap-2" role="presentation">
                <Badge tone={view.sentiment === 'positive' ? 'emerald' : view.sentiment === 'negative' ? 'rose' : 'amber'}>
                  Nội dung · {contentSentChip}
                </Badge>
                {(articleRiskLevel || view.risk_score != null) && (
                  <Badge tone={/^high|critical/i.test(String(articleRiskLevel)) ? 'rose' : /^medium|watch/i.test(String(articleRiskLevel)) ? 'amber' : 'slate'}>
                    Rủi ro · {String(articleRiskLevel || '—').toUpperCase()}
                    {view.risk_score != null && !Number.isNaN(Number(view.risk_score))
                      ? ` · ${Math.round(Number(view.risk_score))}/100`
                      : ''}
                  </Badge>
                )}
                {commentSentimentCounts.total > 0 && commentDominant && (
                  <Badge tone={commentDominant.key === 'negative' ? 'rose' : commentDominant.key === 'positive' ? 'emerald' : 'amber'}>
                    BL · tiêu cực {sentimentBarPct.gp}% · {commentSentimentCounts.total} mẫu
                  </Badge>
                )}
              </div>
              <h1 className="mt-4 max-w-[95ch] font-sans text-2xl font-bold leading-snug tracking-normal text-slate-950 [text-wrap:balance] antialiased sm:text-[1.85rem] md:text-[2.05rem]">
                {refinedTitle}
              </h1>
              <div className="mt-6 flex flex-col gap-4 border-t border-slate-100 pt-6 sm:flex-row sm:items-center sm:justify-between">
                <a
                  href={view.url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex min-h-[44px] w-fit items-center gap-2 rounded-full bg-slate-900 px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-slate-800"
                >
                  <ExternalLink size={15} aria-hidden /> Mở bài gốc
                </a>
                <p className="max-w-xl text-[12px] leading-relaxed text-slate-500">
                  <span className="font-semibold text-slate-600">Tương tác (ước tính từ crawl):</span>{' '}
                  <span className="text-slate-700">thích {view.metricsBlock?.likes ?? '—'}</span> ·{' '}
                  <span className="text-slate-700">
                    bình luận {view.commentsMeta?.parsed_total ?? view.metricsBlock?.comments ?? view.comments?.length ?? '—'}
                  </span>{' '}
                  · <span className="text-slate-700">chia sẻ {view.metricsBlock?.shares ?? '—'}</span> ·{' '}
                  <span className="text-slate-700">xem {view.metricsBlock?.views ?? '—'}</span>
                </p>
              </div>
            </header>

            {useArticleFlow && articleFlowParagraphCount < 2 && (
              <div className="mb-8 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-950">
                <p className="font-semibold text-amber-950">Nội dung chưa trích được đầy đủ</p>
                <p className="mt-1 text-[13px] leading-relaxed text-amber-900/95">
                  Hệ thống có ít đoạn thân trong luồng đọc. Hãy mở bài gốc để đối chiếu hoặc thử làm mới sau vài phút.
                </p>
              </div>
            )}

            {!useArticleFlow && articleImages[0]?.url ? (
              <figure className="mt-8 overflow-hidden rounded-xl border border-slate-200/80 bg-white shadow-sm">
                <button
                  type="button"
                  onClick={() => setLightbox(articleImages[0].url)}
                  className="block w-full text-left"
                  aria-label="Xem ảnh lớn"
                >
                  <img src={articleImages[0].url} alt="" className="max-h-[min(420px,55vh)] w-full object-cover" loading="lazy" />
                </button>
                {articleImages[0].caption ? (
                  <figcaption className="border-t border-slate-100 px-3 py-2.5 text-center text-[13px] italic leading-snug text-slate-500">
                    {articleImages[0].caption}
                  </figcaption>
                ) : null}
              </figure>
            ) : null}

            <div className="mx-auto mt-10 max-w-[42rem] space-y-7 text-[1.06rem] leading-[1.7] tracking-normal text-slate-800 antialiased sm:text-[1.08rem] sm:leading-[1.72]">
              {view.contentBlock?.content_note ? (
                <p className="rounded-xl border border-amber-200/80 bg-amber-50/90 px-4 py-3 text-sm font-medium text-amber-950">
                  {view.contentBlock.content_note}
                </p>
              ) : null}

              {useArticleFlow ? (
                articleFlow.map((bl, idx) => {
                  if (bl.type === 'heading' && bl.text) {
                    return (
                      <h3
                        key={`flow-h-${idx}`}
                        className="scroll-mt-24 pt-2 font-sans text-[1.15rem] font-extrabold leading-snug tracking-normal text-slate-950 sm:text-[1.25rem]"
                      >
                        {bl.text}
                      </h3>
                    )
                  }
                  if (bl.type === 'image' && bl.url) {
                    return (
                      <figure
                        key={`flow-img-${idx}`}
                        className="overflow-hidden rounded-xl border border-slate-200/80 bg-slate-50/40 shadow-sm"
                      >
                        <button
                          type="button"
                          onClick={() => setLightbox(bl.url)}
                          className="block w-full text-left"
                          aria-label="Ảnh trong bài — xem lớn"
                        >
                          <img
                            src={bl.url}
                            alt=""
                            className="max-h-[min(520px,65vh)] w-full object-cover sm:max-h-[min(480px,60vh)]"
                            loading="lazy"
                          />
                        </button>
                        {bl.caption ? (
                          <figcaption className="border-t border-slate-100 px-1 py-3 text-left text-[13px] italic leading-relaxed text-slate-500 sm:px-2">
                            {bl.caption}
                          </figcaption>
                        ) : null}
                      </figure>
                    )
                  }
                  if (bl.type === 'video' && bl.url) {
                    const ek = bl.embed_kind || 'iframe'
                    return (
                      <figure
                        key={`flow-v-${idx}`}
                        className="overflow-hidden rounded-xl border border-slate-200/80 bg-slate-950 shadow-sm"
                      >
                        <div className="aspect-video w-full bg-black">
                          {ek === 'html5' ? (
                            <video controls className="h-full w-full object-contain" src={bl.url} preload="metadata" />
                          ) : (
                            <iframe
                              src={bl.url}
                              title="Video hoặc nội dung nhúng trong bài"
                              className="h-full w-full border-0"
                              allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share"
                              allowFullScreen
                              loading="lazy"
                              referrerPolicy="no-referrer-when-downgrade"
                            />
                          )}
                        </div>
                        {bl.caption ? (
                          <figcaption className="border-t border-slate-700 bg-slate-900 px-1 py-3 text-left text-[13px] italic leading-relaxed text-slate-400 sm:px-2">
                            {bl.caption}
                          </figcaption>
                        ) : null}
                      </figure>
                    )
                  }
                  if (bl.type === 'paragraph' && bl.text) {
                    const isLoginNoise =
                      bl.variant !== 'sapo' &&
                      bl.text.length < 220 &&
                      /\b(?:đăng\s+nhập|tài\s+khoản|gửi\s+bình\s+luận|hãy\s+đăng)\b/i.test(bl.text)
                    if (isLoginNoise) return null
                    if (
                      bl.variant !== 'sapo' &&
                      bl.variant !== 'quote' &&
                      bl.variant !== 'meta_links' &&
                      isFinanceSidebarTeaser(bl.text)
                    ) {
                      return null
                    }
                    if (bl.variant === 'meta_links') {
                      const links = Array.isArray(bl.links) ? bl.links : []
                      if (links.length > 0) {
                        return (
                          <details
                            key={`flow-ml-${idx}`}
                            className="group border-t border-slate-200 pt-4"
                          >
                            <summary className="cursor-pointer list-none text-xs font-semibold text-slate-600 [&::-webkit-details-marker]:hidden">
                              <span className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 group-open:bg-white">
                                Liên kết &amp; điều hướng trang báo ({links.length}) — chủ yếu từ chân bài crawl
                              </span>
                            </summary>
                            <nav aria-label="Liên kết và từ khóa cuối bài" className="mt-3 rounded-xl border border-slate-100 bg-slate-50/80 p-3">
                              <div className="flex flex-wrap gap-x-2 gap-y-1.5 text-[11px] font-normal leading-snug text-slate-500">
                                {links.map((l, li) => (
                                  <Fragment key={`${idx}-lnk-${li}`}>
                                    {li > 0 ? <span className="select-none text-slate-300">·</span> : null}
                                    <a
                                      href={l.href}
                                      target="_blank"
                                      rel="noreferrer"
                                      className="text-slate-600 underline decoration-slate-300 underline-offset-2 hover:text-indigo-600 hover:decoration-indigo-300"
                                    >
                                      {l.label}
                                    </a>
                                  </Fragment>
                                ))}
                              </div>
                            </nav>
                          </details>
                        )
                      }
                      return (
                        <p key={`flow-ml-${idx}`} className="border-t border-slate-200 pt-5 text-[11px] leading-relaxed text-slate-500">
                          {bl.text}
                        </p>
                      )
                    }
                    const paraIndex = articleFlow.slice(0, idx).filter((b) => b.type === 'paragraph').length
                    const isSapo = bl.variant === 'sapo'
                    const isQuote = bl.variant === 'quote'
                    const isLead = paraIndex === 0 && !bl.variant
                    if (isQuote) {
                      return (
                        <blockquote
                          key={`flow-p-${idx}`}
                          className="border-l-4 border-slate-300 pl-4 text-[1.02rem] italic leading-relaxed text-slate-700"
                        >
                          {bl.text}
                        </blockquote>
                      )
                    }
                    if (isSapo) {
                      return (
                        <p
                          key={`flow-p-${idx}`}
                          className="text-justify text-[1.12rem] font-semibold leading-[1.78] text-slate-900 sm:text-[1.2rem]"
                        >
                          {bl.text}
                        </p>
                      )
                    }
                    if (isLikelyNewsSubhead(bl.text, paraIndex)) {
                      return (
                        <h3
                          key={`flow-p-${idx}`}
                          className="scroll-mt-24 pt-2 font-sans text-[1.15rem] font-extrabold leading-snug tracking-normal text-slate-950 sm:text-[1.25rem]"
                        >
                          {bl.text}
                        </h3>
                      )
                    }
                    return (
                      <p
                        key={`flow-p-${idx}`}
                        className={`text-justify antialiased ${
                          isLead ? 'text-[1.15rem] font-medium leading-[1.85] text-slate-900 sm:text-[1.22rem]' : ''
                        }`}
                      >
                        {bl.text}
                      </p>
                    )
                  }
                  return null
                })
              ) : articleParas.length > 0 ? (
                articleParas.map((para, idx) => (
                  <Fragment key={`para-${idx}`}>
                    {isLikelyNewsSubhead(para, idx) ? (
                      <h3 className="scroll-mt-24 pt-2 font-sans text-[1.15rem] font-extrabold leading-snug tracking-normal text-slate-950 sm:text-[1.25rem]">
                        {para}
                      </h3>
                    ) : (
                      <p
                        className={`text-justify antialiased ${idx === 0 ? 'text-[1.15rem] font-medium leading-[1.85] text-slate-900 sm:text-[1.22rem]' : ''}`}
                      >
                        {para}
                      </p>
                    )}
                    {articleImages[idx + 1]?.url ? (
                      <figure className="overflow-hidden rounded-xl border border-slate-200/80 bg-slate-50/40 shadow-sm">
                        <button
                          type="button"
                          onClick={() => setLightbox(articleImages[idx + 1].url)}
                          className="block w-full text-left"
                          aria-label="Ảnh minh họa — xem lớn"
                        >
                          <img
                            src={articleImages[idx + 1].url}
                            alt=""
                            className="max-h-[min(380px,48vh)] w-full object-cover"
                            loading="lazy"
                          />
                        </button>
                        {articleImages[idx + 1].caption ? (
                          <figcaption className="border-t border-slate-100 px-3 py-2.5 text-center text-[13px] italic leading-snug text-slate-500">
                            {articleImages[idx + 1].caption}
                          </figcaption>
                        ) : null}
                      </figure>
                    ) : null}
                  </Fragment>
                ))
              ) : (view.article?.excerpt || view.contentBlock?.excerpt) ? (
                <div>
                  <p className="text-[11px] font-bold uppercase tracking-wide text-slate-400">Tóm tắt / đoạn dẫn (OG)</p>
                  <p className="mt-2 text-justify">{view.article?.excerpt || view.contentBlock?.excerpt}</p>
                </div>
              ) : view.contentBlock?.title_preview ? (
                <p className="italic text-slate-600">
                  Chỉ lấy được tiêu đề hoặc preview: {view.contentBlock.title_preview}
                </p>
              ) : (
                <p className="text-slate-500">Chưa trích xuất được thân bài. Thử nguồn public hoặc nền tảng khác.</p>
              )}
            </div>
          </article>

            <aside className="flex min-w-0 flex-col gap-4 xl:sticky xl:top-6 xl:self-start" aria-label="Diễn giải nhanh và xu hướng">
              <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
                <p className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                  <Sparkles size={14} className="text-indigo-500" aria-hidden />
                  TL;DR — đọc lướt
                </p>
                {quickReadLines.length > 0 ? (
                  <div className="mt-3 space-y-2.5 text-sm leading-relaxed text-slate-800">
                    {quickReadLines.map((line, i) => (
                      <p key={i} className="border-l-2 border-indigo-200 pl-3">
                        {line}
                      </p>
                    ))}
                  </div>
                ) : (
                  <p className="mt-3 text-sm text-slate-600">Chưa đủ tín hiệu để tách TL;DR rõ ràng — mở tab “Điểm chính” hoặc thân bài bên trái.</p>
                )}
                <p className="mt-3 text-[11px] leading-snug text-slate-500">
                  {tldrChunks.length
                    ? tldrDataSourceNote(view, bulletPack)
                    : 'Nguồn: các ý chính đã lọc (heuristic) khi chưa có khối tóm tắt câu độc lập.'}{' '}
                  Hệ thống có thể kết hợp dữ liệu bài và bình luận; không thay thế quyết định của bạn.
                </p>
              </div>

              <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
                <div className="border-b border-slate-100 bg-slate-50/90 px-2 py-2">
                  <p className="mb-2 px-2 text-[10px] font-semibold uppercase tracking-wide text-slate-500">Diễn giải nhanh</p>
                  <div className="flex gap-1 rounded-xl bg-slate-100/90 p-1" role="tablist" aria-label="Chế độ diễn giải">
                    <button
                      type="button"
                      role="tab"
                      aria-selected={insightTab === 'points'}
                      onClick={() => setInsightTab('points')}
                      className={`${tabBtn} ${insightTab === 'points' ? 'bg-white text-indigo-800 shadow-sm ring-1 ring-slate-200/80' : 'text-slate-600 hover:text-slate-900'}`}
                    >
                      Điểm chính
                    </button>
                    <button
                      type="button"
                      role="tab"
                      aria-selected={insightTab === 'trends'}
                      onClick={() => setInsightTab('trends')}
                      className={`${tabBtn} ${insightTab === 'trends' ? 'bg-white text-indigo-800 shadow-sm ring-1 ring-slate-200/80' : 'text-slate-600 hover:text-slate-900'}`}
                    >
                      Xu hướng / rủi ro
                    </button>
                    <button
                      type="button"
                      role="tab"
                      aria-selected={insightTab === 'actions'}
                      onClick={() => setInsightTab('actions')}
                      className={`${tabBtn} flex items-center justify-center gap-1 ${insightTab === 'actions' ? 'bg-white text-emerald-900 shadow-sm ring-1 ring-slate-200/80' : 'text-slate-600 hover:text-slate-900'}`}
                    >
                      <ListChecks size={14} aria-hidden /> Việc nên làm
                    </button>
                  </div>
                </div>

                <div className="p-4">
                  {insightTab === 'points' && (
                    <div role="tabpanel">
                      {bulletPack.bullets.length > 0 ? (
                        <>
                          <ul className="space-y-3 text-sm leading-snug text-slate-800">
                            {(showExtraPoints ? bulletPack.bullets : bulletPack.bullets.slice(0, 7)).map((b, idx) => (
                              <li key={idx} className="flex gap-2">
                                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-rose-500" aria-hidden />
                                <span>{b}</span>
                              </li>
                            ))}
                          </ul>
                          {bulletPack.bullets.length > 7 ? (
                            <button
                              type="button"
                              onClick={() => setShowExtraPoints((v) => !v)}
                              className="mt-3 text-xs font-semibold text-indigo-700 hover:underline"
                            >
                              {showExtraPoints ? 'Thu gọn' : `Xem thêm (${bulletPack.bullets.length - 7} ý)`}
                            </button>
                          ) : null}
                          <p className="mt-3 text-[11px] text-slate-500">
                            Ưu tiên khẳng định có thể kiểm chứng từ bài / bình luận cụ thể; ẩn phần trùng và menu crawl.
                          </p>
                        </>
                      ) : (
                        <p className="text-sm text-slate-600">Chưa tách được ý chính — thử làm mới phân tích hoặc mở bài gốc để đối chiếu.</p>
                      )}
                    </div>
                  )}

                  {insightTab === 'trends' && (
                    <div role="tabpanel" className="space-y-4">
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="flex flex-1 items-center gap-2 text-xs font-semibold uppercase tracking-wide text-indigo-800">
                          <MessageSquare className="h-4 w-4 shrink-0 text-indigo-600" aria-hidden strokeWidth={2.5} />
                          Xu hướng trong mẫu bình luận
                        </h3>
                      </div>
                      {commentDominant ? (
                        <p className="flex flex-wrap items-center gap-2 text-sm font-semibold text-slate-900">
                          {commentDominant.key === 'positive' ? (
                            <TrendingUp className="h-5 w-5 shrink-0 text-emerald-600" aria-hidden />
                          ) : commentDominant.key === 'negative' ? (
                            <TrendingDown className="h-5 w-5 shrink-0 text-rose-600" aria-hidden />
                          ) : (
                            <Minus className="h-5 w-5 shrink-0 text-amber-600" aria-hidden />
                          )}
                          <span>{commentDominant.label}</span>
                        </p>
                      ) : (
                        <p className="text-sm font-medium text-slate-600">Chưa có đủ bình luận để xác định xu hướng.</p>
                      )}

                      <div className="flex h-3 overflow-hidden rounded-full bg-slate-200/90 ring-1 ring-white/60">
                        <div className="h-full bg-gradient-to-b from-emerald-400 to-emerald-600" style={{ width: `${sentimentBarPct.p}%` }} title="Tích cực" />
                        <div className="h-full bg-gradient-to-b from-slate-400 to-slate-500" style={{ width: `${sentimentBarPct.n}%` }} title="Trung lập" />
                        <div className="h-full bg-gradient-to-b from-rose-400 to-rose-600" style={{ width: `${sentimentBarPct.g}%` }} title="Tiêu cực" />
                      </div>
                      <div className="flex flex-wrap gap-x-3 gap-y-1 text-[11px] font-semibold text-slate-600">
                        <span className="text-emerald-800">
                          Tích cực {commentSentimentCounts.positive}
                          {commentSentimentCounts.total ? ` (${sentimentBarPct.pp}%)` : ''}
                        </span>
                        <span>Trung lập {commentSentimentCounts.neutral}{commentSentimentCounts.total ? ` (${sentimentBarPct.np}%)` : ''}</span>
                        <span className="text-rose-800">
                          Tiêu cực {commentSentimentCounts.negative}
                          {commentSentimentCounts.total ? ` (${sentimentBarPct.gp}%)` : ''}
                        </span>
                      </div>

                      <div className="space-y-3 border-t border-slate-100 pt-3 text-sm leading-relaxed text-slate-800">
                        {view.ai_trend_summary ? (
                          <p className="whitespace-pre-wrap">{view.ai_trend_summary}</p>
                        ) : view.publicReaction?.summary ? (
                          <p>{view.publicReaction.summary}</p>
                        ) : (
                          <p className="text-slate-600">
                            Chưa có đoạn AI cho xu hướng; khi bật GEMINI_API_KEY, hệ thống sẽ diễn giải theo bình luận thực tế.
                          </p>
                        )}
                        {view.sentimentCommentsAi ? (
                          <p className="rounded-lg border-l-4 border-violet-400 bg-violet-50/60 px-3 py-2 text-[13px] text-slate-800">
                            <span className="font-semibold text-violet-900">Chủ đề bàn tán (gợi ý): </span>
                            {view.sentimentCommentsAi}
                          </p>
                        ) : null}
                        {view.riskNoteAi ? (
                          <p className="flex gap-2 rounded-lg border border-amber-100 bg-amber-50/80 px-3 py-2 text-[13px] text-amber-950">
                            <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" aria-hidden />
                            <span>{view.riskNoteAi}</span>
                          </p>
                        ) : null}
                        {view.sentimentMainAi ? (
                          <p className="text-[13px] text-slate-700">
                            <span className="font-semibold text-slate-900">Nội dung bài (gợi ý): </span>
                            {view.sentimentMainAi}
                          </p>
                        ) : null}
                      </div>
                    </div>
                  )}

                  {insightTab === 'actions' && (
                    <div role="tabpanel">
                      <ol className="list-decimal space-y-2.5 pl-4 text-sm leading-snug text-slate-800">
                        {actionPack.map((act, idx) => (
                          <li key={idx}>{act}</li>
                        ))}
                      </ol>
                      <p className="mt-3 text-[11px] text-slate-500">
                        Gợi ý vận hành cho PR/comms — điều chỉnh theo ngữ cảnh nội bộ; tránh phản hồi vội nếu chưa đối chiếu bài gốc.
                      </p>
                    </div>
                  )}
                </div>
              </div>

              {notableBlurbs.length > 0 ? (
                <div className="rounded-2xl border border-slate-200 bg-slate-50/80 p-4">
                  <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">Trích bình luận nổi bật</p>
                  <ul className="mt-3 space-y-3">
                    {notableBlurbs.map((nb) => (
                      <li
                        key={nb.id}
                        className="relative rounded-xl border border-slate-100 bg-white py-3 pl-9 pr-3 text-[13px] leading-relaxed text-slate-800 shadow-sm"
                      >
                        <Quote className="absolute left-2.5 top-3.5 h-4 w-4 text-indigo-300" aria-hidden />
                        <span className="text-xs font-semibold text-slate-500">{sentimentLabel(nb.sentiment)} · </span>
                        <span className="italic text-slate-800">
                          {nb.text.length > 220 ? `${nb.text.slice(0, 220)}…` : nb.text}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </aside>
          </div>

          <details className="group mx-auto w-full max-w-[min(100%,92rem)] rounded-2xl border border-slate-200 bg-white shadow-sm open:shadow-md open:ring-1 open:ring-slate-200/80">
            <summary className="cursor-pointer list-none px-5 py-4 text-sm font-bold text-slate-900 marker:content-none [&::-webkit-details-marker]:hidden">
              <span className="flex items-center justify-between gap-2">
                <span className="flex items-center gap-2">
                  <MessageSquare className="h-4 w-4 text-indigo-500" />
                  Chi tiết bình luận ({view.commentsMeta?.parsed_total ?? view.comments?.length ?? 0})
                </span>
                <span className="text-xs font-semibold text-indigo-600 group-open:text-indigo-800">Mở rộng</span>
              </span>
            </summary>
            <div className="border-t border-slate-100 px-5 pb-6 pt-2">
              <div className="mb-4 flex flex-wrap gap-2">
                <input
                  type="search"
                  value={commentSearch}
                  onChange={(e) => setCommentSearch(e.target.value)}
                  placeholder="Lọc bình luận..."
                  className="min-w-[200px] flex-1 rounded-2xl border border-slate-200 px-3 py-2.5 text-sm outline-none focus:border-indigo-300"
                />
                <select
                  value={commentSort}
                  onChange={(e) => setCommentSort(e.target.value)}
                  className="rounded-2xl border border-slate-200 px-3 py-2.5 text-xs font-bold text-slate-700"
                >
                  <option value="likes">Ưu tiên tương tác</option>
                  <option value="newest">Mới nhất</option>
                  <option value="order">Thứ tự crawl</option>
                </select>
              </div>
              {sortedComments.length === 0 ? (
                <p className="rounded-2xl bg-slate-50 p-8 text-center text-sm text-slate-500">
                  {view.source_type === 'news'
                    ? 'Không có bình luận về bài báo này (trang báo không có BL hoặc chưa mở bình luận).'
                    : 'Không có bình luận trong phản hồi crawl.'}
                </p>
              ) : (
                <ul className="max-h-[min(380px,50vh)] space-y-3 overflow-y-auto pr-1">
                  {sortedComments.map((c, idx) => (
                    <li key={c.id || idx} className="rounded-2xl border border-slate-100 bg-slate-50/90 p-4 transition hover:bg-white">
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div>
                          <p className="text-sm font-bold text-slate-900">{c.displayAuthor}</p>
                          {c.created_at ? (
                            <p className="text-[11px] text-slate-400">{new Date(c.created_at).toLocaleString('vi-VN')}</p>
                          ) : null}
                        </div>
                        <div className="flex flex-wrap items-center gap-2">
                          <Badge tone={c.sentiment === 'negative' ? 'rose' : c.sentiment === 'positive' ? 'emerald' : 'amber'}>
                            {sentimentLabel(c.sentiment)}
                          </Badge>
                          {(c.like_count ?? 0) > 0 ? (
                            <span className="text-xs font-semibold text-slate-500">{c.like_count} thích</span>
                          ) : null}
                        </div>
                      </div>
                      <p className="mt-2 whitespace-pre-wrap text-sm leading-relaxed text-slate-800">{c.displayText || '—'}</p>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </details>

          {lightbox && (
            <button
              type="button"
              className="fixed inset-0 z-[80] flex items-center justify-center bg-black/80 p-4"
              onClick={() => setLightbox(null)}
              aria-label="Đóng xem ảnh"
            >
              <img src={lightbox} alt="" className="max-h-[90vh] max-w-full rounded-2xl object-contain shadow-2xl" onClick={(e) => e.stopPropagation()} />
            </button>
          )}
        </section>
  )
}
