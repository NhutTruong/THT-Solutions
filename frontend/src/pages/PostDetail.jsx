import { useState, useEffect, useMemo } from 'react'
import { useParams, Link } from 'react-router-dom'
import {
  ArrowLeft, ExternalLink, MessageCircle, ThumbsUp, ThumbsDown,
  Minus, Loader2, Shield, Sparkles, Heart, Share2, Globe,
  TrendingUp, AlertTriangle, Zap, Target, BarChart3, CheckCircle2, PlayCircle,
} from 'lucide-react'
import { PieChart, Pie, Cell, Tooltip, ResponsiveContainer } from 'recharts'
import { getMonitoredPostDetail, getMonitoredPage, draftMonitoredPostReply } from '../services/api'

const FB_BLUE = '#1877F2'
const FB_MUTED = '#65676B'

const SENTIMENT_BADGE = {
  positive: { label: 'Tích cực', bg: 'bg-emerald-50', text: 'text-emerald-700', border: 'border-emerald-200', icon: ThumbsUp },
  negative: { label: 'Tiêu cực', bg: 'bg-red-50', text: 'text-red-700', border: 'border-red-200', icon: ThumbsDown },
  neutral: { label: 'Trung lập', bg: 'bg-slate-50', text: 'text-slate-600', border: 'border-slate-200', icon: Minus },
}

const PIE_COLORS = ['#10b981', '#94a3b8', '#ef4444']
const YOUTUBE_LINK_RE = /(https?:\/\/(?:www\.)?(?:youtube\.com\/watch\?[^\s]+|youtu\.be\/[^\s]+))/gi

function extractYoutubeLinks(text) {
  if (!text) return []
  const found = String(text).match(YOUTUBE_LINK_RE) || []
  const uniq = []
  const seen = new Set()
  for (const raw of found) {
    const clean = raw.trim().replace(/[),.;]+$/, '')
    if (!seen.has(clean)) {
      seen.add(clean)
      uniq.push(clean)
    }
  }
  return uniq
}

function stripYoutubeLinks(text) {
  if (!text) return ''
  return String(text).replace(YOUTUBE_LINK_RE, ' ').replace(/\s{2,}/g, ' ').trim()
}

function stripEmbeddedCommentTrail(text) {
  if (!text) return ''
  const lines = String(text).split(/\r?\n/)
  const kept = []
  for (const raw of lines) {
    const line = raw.trim()
    const low = line.toLowerCase()
    if (/^\*+\s*\d+\s*(phút|giờ|ngày|tuần|tháng|năm|m|h|d|w)\b/i.test(line)) break
    if (/^(phù hợp nhất|most relevant|tất cả bình luận|all comments|mới nhất|newest)\b/i.test(low)) break
    if (/^xem\s+(tất cả\s*)?\d+\s+phản hồi\b/i.test(low)) break
    if (low.includes('xem thêm bình luận')) break
    if (
      /(https?:\/\/\S+)/i.test(line)
      && line.length > 220
      && /(utm_source=|utm_medium=|utm_campaign=|fbclid=|gclid=|l\.facebook\.com|lm\.facebook\.com|s\.shopee\.vn)/i.test(low)
    ) continue
    kept.push(raw)
  }
  return kept.join('\n').trim()
}

function initials(name) {
  if (!name || typeof name !== 'string') return '?'
  const p = name.trim().split(/\s+/).filter(Boolean)
  if (p.length >= 2) return (p[0][0] + p[p.length - 1][0]).toUpperCase()
  return name.slice(0, 2).toUpperCase()
}

function isInvalidDisplayName(name) {
  const n = String(name || '').trim().toLowerCase()
  if (!n) return true
  return (n.includes('profile php') && n.includes('id=')) || (n.includes('profile.php') && n.includes('id='))
}

/** Ảnh đại diện fanpage từ API; lỗi tải → chữ cái trên nền xanh */
function PageAvatar({ page, displayName, className = '' }) {
  const [imgErr, setImgErr] = useState(false)
  const url = (page && page.avatar_url) ? String(page.avatar_url).trim() : ''
  const ok = url && /^https?:\/\//i.test(url) && !imgErr

  if (ok) {
    return (
      <img
        src={url}
        alt=""
        className={`rounded-full object-cover bg-[#E4E6EB] ring-2 ring-[#1877F2]/25 shadow-md shrink-0 ${className}`}
        referrerPolicy="no-referrer"
        loading="eager"
        decoding="async"
        onError={() => setImgErr(true)}
      />
    )
  }
  return (
    <div
      className={`rounded-full flex items-center justify-center shrink-0 text-[15px] font-bold text-white shadow-inner bg-[#1877F2] ring-2 ring-[#1877F2]/20 ${className}`}
      aria-hidden
    >
      {initials(displayName || page?.name || '?')}
    </div>
  )
}

const COMMENT_AVATAR_GRADIENTS = [
  'from-violet-500 to-purple-700',
  'from-sky-500 to-blue-700',
  'from-emerald-500 to-teal-700',
  'from-amber-500 to-orange-600',
  'from-rose-500 to-pink-700',
  'from-indigo-500 to-violet-700',
]

/** Avatar bình luận — màu ổn định theo tên */
function CommentAvatar({ name }) {
  const n = (name || '?').trim() || '?'
  const label = initials(n).slice(0, 2)
  const h = n.split('').reduce((a, c) => a + c.charCodeAt(0), 0)
  const grad = COMMENT_AVATAR_GRADIENTS[h % COMMENT_AVATAR_GRADIENTS.length]
  return (
    <div
      className={`w-10 h-10 sm:w-11 sm:h-11 rounded-full shrink-0 bg-gradient-to-br ${grad} flex items-center justify-center text-white text-[12px] sm:text-[13px] font-bold shadow-md ring-2 ring-white`}
      aria-hidden
    >
      {label}
    </div>
  )
}

/** UI theo mức tín hiệu xu hướng từ API */
function trendSignalUi(signal) {
  switch (signal) {
    case 'critical':
      return {
        badge: 'Cảnh báo mạnh',
        chip: 'bg-red-600 text-white shadow-md',
        border: 'border-red-200',
        glow: 'post-insight-critical-glow',
        Icon: AlertTriangle,
        accent: 'text-red-700',
      }
    case 'risk':
      return {
        badge: 'Cần xử lý',
        chip: 'bg-orange-500 text-white shadow-md',
        border: 'border-orange-200',
        glow: 'post-insight-risk-glow',
        Icon: Zap,
        accent: 'text-orange-800',
      }
    case 'watch':
      return {
        badge: 'Theo dõi',
        chip: 'bg-amber-400 text-amber-950 shadow',
        border: 'border-amber-200',
        glow: '',
        Icon: Target,
        accent: 'text-amber-900',
      }
    case 'healthy':
      return {
        badge: 'Tích cực',
        chip: 'bg-emerald-500 text-white shadow-md',
        border: 'border-emerald-200',
        glow: '',
        Icon: CheckCircle2,
        accent: 'text-emerald-800',
      }
    case 'mixed':
      return {
        badge: 'Hỗn hợp',
        chip: 'bg-slate-600 text-white shadow',
        border: 'border-slate-200',
        glow: '',
        Icon: BarChart3,
        accent: 'text-slate-800',
      }
    default:
      return {
        badge: 'Chưa đủ dữ liệu',
        chip: 'bg-violet-600 text-white shadow-md',
        border: 'border-violet-200',
        glow: '',
        Icon: TrendingUp,
        accent: 'text-violet-900',
      }
  }
}

export default function PostDetail() {
  const { pageId, postId } = useParams()
  const [data, setData] = useState(null)
  const [page, setPage] = useState(null)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [filter, setFilter] = useState('all')
  const [replyTone, setReplyTone] = useState('professional')
  const [replyDraft, setReplyDraft] = useState(null)
  const [replyLoading, setReplyLoading] = useState(false)
  const [replyError, setReplyError] = useState('')

  useEffect(() => {
    const detailCacheKey = `post-detail:${pageId}:${postId}`
    const pageCacheKey = `post-page:${pageId}`
    let cancelled = false

    const readCache = (key) => {
      try {
        const raw = sessionStorage.getItem(key)
        if (!raw) return null
        return JSON.parse(raw)
      } catch {
        return null
      }
    }
    const writeCache = (key, value) => {
      try {
        sessionStorage.setItem(key, JSON.stringify(value))
      } catch {
        // ignore storage quota errors
      }
    }

    const cachedDetail = readCache(detailCacheKey)
    const cachedPage = readCache(pageCacheKey)
    if (cachedDetail?.post) {
      setData(cachedDetail)
      setLoading(false)
    }
    if (cachedPage?.id) {
      setPage(cachedPage)
    }

    const load = async () => {
      try {
        setLoadError('')
        // Tải nhanh dữ liệu hiện có trước để tránh timeout khi backfill lâu.
        const detail = await getMonitoredPostDetail(
          pageId,
          postId,
          { backfill: false },
          { timeout: 20000 },
        )
        if (cancelled) return
        setData(detail)
        writeCache(detailCacheKey, detail)
        setLoading(false)

        // Backfill bình luận chạy nền: nếu thành công thì tự cập nhật lại UI.
        getMonitoredPostDetail(
          pageId,
          postId,
          { backfill: true },
          { timeout: 180000 },
        )
          .then((fresh) => {
            if (cancelled || !fresh?.post) return
            setData(fresh)
            writeCache(detailCacheKey, fresh)
          })
          .catch(() => {
            // silent: vẫn giữ dữ liệu đã tải nhanh ban đầu
          })

        getMonitoredPage(pageId)
          .then((p) => {
            if (cancelled) return
            setPage(p)
            writeCache(pageCacheKey, p)
          })
          .catch(() => {
            if (cancelled) return
            setPage((prev) => prev || null)
          })
      } catch (err) {
        if (cancelled) return
        const st = err?.response?.status
        const msg = err?.response?.data?.detail
        if (st === 401) {
          setLoadError(
            typeof msg === 'string' && msg
              ? msg
              : 'Máy chủ từ chối yêu cầu này. Nếu bạn vẫn đăng nhập, hãy làm mới trang hoặc thử lại sau (lỗi này không phải do hết phiên mặc định).',
          )
        } else {
          setLoadError(typeof msg === 'string' && msg ? msg : 'Không tải được chi tiết bài viết.')
        }
        if (!cachedDetail?.post) {
          setData(null)
        }
      } finally {
        if (!cancelled) setLoading(false)
      }
    }
    load()
    return () => {
      cancelled = true
    }
  }, [pageId, postId])

  const contentText = data?.post?.content_text || ''
  const youtubeLinks = useMemo(() => extractYoutubeLinks(contentText), [contentText])
  const bodyParagraphs = useMemo(() => {
    const t = stripEmbeddedCommentTrail(stripYoutubeLinks(contentText))
    if (!t) return []
    return t.split(/\n{2,}/).map((p) => p.trim()).filter(Boolean)
  }, [contentText])

  const postForMedia = data?.post || null
  const mediaGallery = useMemo(() => {
    const structured = Array.isArray(postForMedia?.media_items) ? postForMedia.media_items : []
    const ok = structured.filter((x) => x && typeof x.url === 'string' && x.url.startsWith('http'))
    if (ok.length) return ok
    const legacy = Array.isArray(postForMedia?.image_urls) ? postForMedia.image_urls : []
    return legacy.filter(Boolean).map((url, idx) => ({ type: 'image', url, order: idx, low_confidence: false }))
  }, [postForMedia])
  const imageMedia = useMemo(
    () => mediaGallery.filter((m) => ['image', 'thumbnail'].includes(m.type)),
    [mediaGallery],
  )
  const linkMedia = useMemo(
    () => mediaGallery.filter((m) => ['video', 'permalink'].includes(m.type)),
    [mediaGallery],
  )

  if (loading) {
    return (
      <div className="min-h-[60vh] flex items-center justify-center bg-[#F0F2F5]">
        <Loader2 className="w-8 h-8 animate-spin" style={{ color: FB_BLUE }} />
      </div>
    )
  }

  if (!data || !data.post) {
    return (
      <div className="min-h-[60vh] flex items-center justify-center bg-[#F0F2F5] px-4">
        <div className="max-w-lg w-full bg-white border border-slate-200 rounded-2xl p-5 text-center shadow-sm">
          <p className="text-sm font-semibold text-slate-800 mb-1">Không mở được chi tiết bài viết</p>
          <p className="text-xs text-slate-500 mb-4">{loadError || 'Dữ liệu bài viết không hợp lệ hoặc đã bị xóa.'}</p>
          <Link
            to={pageId ? `/monitor/${pageId}` : '/monitor'}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-indigo-600 text-white text-sm font-medium hover:bg-indigo-700"
          >
            <ArrowLeft className="w-4 h-4" />
            Quay lại trang theo dõi
          </Link>
        </div>
      </div>
    )
  }
  const {
    post,
    comments = [],
    display_comments = [],
    featured_comments = [],
    sentiment_summary,
    aggregate_sentiment,
    coverage_info,
    action_recommendation,
    trend_insight,
    monitor_comment_cap = 800,
    youtube_comment_context: youtubeCtx,
  } = data
  const commentsList = Array.isArray(display_comments) && display_comments.length
    ? display_comments
    : (Array.isArray(comments) ? comments : [])
  const featuredComments = Array.isArray(featured_comments) ? featured_comments : []
  const sig = trend_insight?.signal || 'unknown'
  const tui = trendSignalUi(sig)
  const SigIcon = tui.Icon
  const featuredIds = new Set(featuredComments.map(c => c?.id).filter((id) => id != null))

  const pieData = [
    { name: 'Tích cực', value: sentiment_summary?.positive || 0 },
    { name: 'Trung lập', value: sentiment_summary?.neutral || 0 },
    { name: 'Tiêu cực', value: sentiment_summary?.negative || 0 },
  ].filter(d => d.value > 0)

  const filteredComments = filter === 'all'
    ? commentsList
    : commentsList.filter(c => c?.sentiment === filter)
  const totalComments = sentiment_summary?.total || commentsList.length || 0
  const isYoutubePost = (post.platform || '').toLowerCase() === 'youtube'
  const negativeRatio = aggregate_sentiment?.negative_ratio ?? sentiment_summary?.negative_ratio ?? 0
  const positiveRatio = aggregate_sentiment?.positive_ratio ?? sentiment_summary?.positive_ratio ?? 0
  const topNegative = commentsList
    .filter((c) => c?.sentiment === 'negative')
    .slice(0, 3)
  const handleDraftReply = async (text = '') => {
    setReplyLoading(true)
    setReplyError('')
    try {
      const res = await draftMonitoredPostReply(pageId, post.id, {
        text: text || topNegative[0]?.comment_text || post.content_text || '',
        tone: replyTone,
      })
      setReplyDraft(res)
    } catch (err) {
      setReplyError(err?.response?.data?.detail || 'Không thể soạn phản hồi lúc này.')
    } finally {
      setReplyLoading(false)
    }
  }
  const exploitIdeas = [
    totalComments >= 20
      ? 'Tách 3 nhóm ý kiến chính (ủng hộ / trung lập / phản đối) để làm báo cáo xu hướng theo bài.'
      : 'Mẫu bình luận còn ít, nên quét thêm để có kết luận ổn định hơn cho báo cáo.',
    negativeRatio >= 35
      ? 'Ưu tiên dựng mẫu phản hồi cho nhóm bình luận tiêu cực có tương tác cao.'
      : 'Dùng bình luận tích cực nổi bật để tạo nội dung truyền thông tiếp theo.',
    topNegative.length > 0
      ? 'Trích cụm từ lặp lại trong bình luận tiêu cực để phát hiện vấn đề gốc cần xử lý.'
      : 'Theo dõi thêm từ khóa mới trong bình luận để nhận diện sớm rủi ro nội dung.',
  ]

  const sentBadge = SENTIMENT_BADGE[post.sentiment] || SENTIMENT_BADGE.neutral
  const SentIcon = sentBadge.icon
  const rawAuthorName = post.author_name || ''
  const displayName = !isInvalidDisplayName(rawAuthorName)
    ? rawAuthorName
    : (page?.name || rawAuthorName || 'Trang')

  return (
    <div className="min-h-screen w-full pb-16 bg-gradient-to-br from-slate-100 via-[#eef2f7] to-slate-200/90 font-sans antialiased [text-rendering:optimizeLegibility]">
      <div className="w-full max-w-[min(1600px,100%)] mx-auto px-3 sm:px-6 lg:px-10 pt-4 pb-10 space-y-5">
        {/* Điều hướng: không dùng sticky — tránh che nội dung khi cuộn */}
        <div className="flex flex-wrap items-center gap-3 justify-between rounded-2xl border border-white/80 bg-white/95 backdrop-blur-md px-4 py-3.5 shadow-lg shadow-slate-300/30 ring-1 ring-slate-200/60">
          <div className="flex items-center gap-3 min-w-0 flex-1">
            <Link
              to={`/monitor/${pageId}`}
              className="inline-flex items-center gap-2 rounded-xl bg-[#E7F3FF] hover:bg-[#D8ECFC] text-[#1877F2] text-sm font-semibold px-3.5 py-2.5 transition-colors shrink-0 border border-[#B8DAFF]/70 shadow-sm"
            >
              <ArrowLeft className="w-4 h-4 shrink-0" />
              Về trang
            </Link>
            <div className="min-w-0 border-l border-[#E4E6EB] pl-3 flex items-center gap-3">
              <PageAvatar page={page} displayName={page?.name || displayName} className="h-9 w-9 sm:h-10 sm:w-10 shrink-0" />
              <div className="min-w-0">
                <p className="text-[15px] md:text-base font-bold text-[#050505] truncate">Chi tiết bài viết</p>
                <p className="text-[12px] text-[#65676B] truncate">{page?.name || 'Giám sát'}</p>
              </div>
            </div>
          </div>
          <div className={`flex items-center gap-1.5 px-3 py-1.5 rounded-full border ${sentBadge.bg} ${sentBadge.border} shrink-0`}>
            <SentIcon className={`w-4 h-4 ${sentBadge.text}`} />
            <span className={`text-xs font-semibold ${sentBadge.text}`}>{sentBadge.label}</span>
          </div>
        </div>

        <div className="text-[11px] text-[#65676B] px-0.5">
          <Link to="/monitor" className="hover:underline font-medium" style={{ color: FB_BLUE }}>Giám sát</Link>
          <span className="mx-1">›</span>
          <Link to={`/monitor/${pageId}`} className="hover:underline font-medium" style={{ color: FB_BLUE }}>{page?.name || 'Trang'}</Link>
        </div>

        {/* Tổng quan nhanh */}
        <section className="bg-white rounded-2xl border border-slate-200 shadow-sm p-4 sm:p-5">
          <h2 className="text-sm font-bold text-slate-900 mb-3">Tổng quan nhanh</h2>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            <div className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2.5">
              <p className="text-[11px] text-slate-500">Tổng bình luận</p>
              <p className="text-lg font-bold text-slate-900">
                {(aggregate_sentiment?.total_comments_analyzed ?? totalComments).toLocaleString()}
              </p>
            </div>
            <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2.5">
              <p className="text-[11px] text-emerald-700">Tích cực</p>
              <p className="text-lg font-bold text-emerald-800">{positiveRatio.toFixed(1)}%</p>
            </div>
            <div className="rounded-xl border border-red-200 bg-red-50 px-3 py-2.5">
              <p className="text-[11px] text-red-700">Tiêu cực</p>
              <p className="text-lg font-bold text-red-800">{negativeRatio.toFixed(1)}%</p>
            </div>
            <div className="rounded-xl border border-indigo-200 bg-indigo-50 px-3 py-2.5">
              <p className="text-[11px] text-indigo-700">Rủi ro</p>
              <p className="text-lg font-bold text-indigo-800">{post.risk_score?.toFixed(0) ?? 0}/100</p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white px-3 py-2.5">
              <p className="text-[11px] text-slate-500">Tương tác</p>
              <p className="text-sm font-bold text-slate-800">
                {(post.like_count || 0).toLocaleString()} thích · {(post.share_count || 0).toLocaleString()} chia sẻ · {(post.view_count || 0).toLocaleString()} xem
              </p>
            </div>
          </div>
        </section>

        {isYoutubePost && youtubeCtx && (
          <section className="space-y-3">
            <div
              className={`rounded-2xl border px-4 py-3 text-[13px] leading-relaxed ${
                youtubeCtx.fetch_capped_by_config
                  ? 'border-amber-200 bg-amber-50/90 text-amber-950'
                  : 'border-sky-200 bg-sky-50/80 text-slate-800'
              }`}
            >
              <p className="font-bold text-slate-900 mb-1 flex flex-wrap items-center gap-2">
                YouTube — thu thập bình luận (API)
                {youtubeCtx.comment_order_label && (
                  <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-white/80 border border-slate-200 text-slate-700">
                    Thứ tự: {youtubeCtx.comment_order_label}
                  </span>
                )}
              </p>
              <p className="text-[12px] text-slate-700">
                <strong className="text-slate-900">Đã lưu trong hệ thống:</strong>{' '}
                {youtubeCtx.analyzed_comment_count ?? youtubeCtx.stored_comment_count ?? totalComments}
                {youtubeCtx.api_comment_count != null ? (
                  <>
                    {' '}
                    / <strong className="text-slate-900">{youtubeCtx.api_comment_count}</strong> (từ thống kê video
                    {youtubeCtx.api_comment_count === 0 ? ' — có thể tắt bình luận' : ''})
                  </>
                ) : (
                  <span> / không xác định (API)</span>
                )}
                . Mục tiêu mỗi lần quét: <strong>{youtubeCtx.target_per_scan}</strong> · trần cấu hình:{' '}
                <strong>{youtubeCtx.max_fetch_config}</strong>
                {youtubeCtx.replies_enabled && (
                  <span className="ml-1 text-emerald-800">· Đang bật lấy phản hồi (replies)</span>
                )}
                .
              </p>
              {coverage_info && (
                <p className="mt-2 text-[12px] text-slate-800">
                  <strong>Kết luận từ toàn bộ bình luận đã quét:</strong>{' '}
                  {coverage_info.fetched_count?.toLocaleString?.() || 0}
                  {coverage_info.estimated_total != null ? `/${coverage_info.estimated_total.toLocaleString()}` : ''}
                  {' '}bình luận · Coverage {aggregate_sentiment?.analysis_coverage ?? 0}%
                  {coverage_info.is_full_scan ? ' (full scan)' : ' (partial do quota/config)'}.
                </p>
              )}
              {youtubeCtx.fetch_capped_by_config && (
                <p className="mt-2 text-[12px] text-amber-900/95">
                  Đã chạm trần cấu hình (target/quota tải) — số bình luận lưu có thể thấp hơn tổng trên YouTube. Tăng{' '}
                  <code className="text-[11px] bg-white/70 px-1 rounded">YOUTUBE_MONITOR_TARGET_COMMENTS</code> /{' '}
                  <code className="text-[11px] bg-white/70 px-1 rounded">YOUTUBE_COMMENT_MAX_FETCH</code> trong env nếu
                  quota cho phép.
                </p>
              )}
              <p className="mt-2 text-[11px] text-slate-500">{youtubeCtx.quota_note}</p>
              {!youtubeCtx.fetch_capped_by_config &&
                youtubeCtx.api_comment_count != null &&
                youtubeCtx.api_comment_count > (youtubeCtx.analyzed_comment_count ?? 0) &&
                (youtubeCtx.analyzed_comment_count ?? 0) < (youtubeCtx.target_per_scan ?? 0) && (
                  <p className="mt-2 text-[12px] text-sky-900/90">
                    Đang tải / đồng bộ thêm bình luận trong nền… Nếu sau vài phút vẫn thiếu, hãy bấm « Quét ngay » trên
                    kênh hoặc làm mới trang chi tiết (backfill có thể mất đến vài phút với video nhiều BL).
                  </p>
                )}
            </div>

            {youtubeCtx.owner_insight &&
              Array.isArray(youtubeCtx.owner_insight.recommendations) &&
              youtubeCtx.owner_insight.recommendations.length > 0 && (
                <div className="rounded-2xl border border-emerald-200 bg-emerald-50/50 px-4 py-3">
                  <h3 className="text-sm font-bold text-emerald-950 mb-2">Gợi ý cho chủ kênh (từ dữ liệu đã thu)</h3>
                  <ul className="space-y-1.5 text-[13px] text-emerald-950/95">
                    {youtubeCtx.owner_insight.recommendations.map((line, i) => (
                      <li key={i} className="flex gap-2">
                        <span className="font-bold text-emerald-700">{i + 1}.</span>
                        <span>{line}</span>
                      </li>
                    ))}
                  </ul>
                  {youtubeCtx.owner_insight.top_keywords?.length > 0 && (
                    <p className="mt-3 text-[11px] text-emerald-900/80">
                      Từ khóa lặp: {youtubeCtx.owner_insight.top_keywords.slice(0, 8).join(', ')}
                    </p>
                  )}
                </div>
              )}
          </section>
        )}

        <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 xl:gap-8 items-start">
          <div className="xl:col-span-7 space-y-6 min-w-0">
        {/* Card bài viết — layout giống feed FB */}
        <article className="bg-white rounded-2xl shadow-[0_4px_24px_rgba(0,0,0,0.06)] border border-[#DADDE1] overflow-hidden ring-1 ring-black/[0.03]">
          {/* Header — avatar trang (ảnh từ fanpage nếu có) */}
          <div className="px-5 sm:px-8 pt-5 pb-2 flex items-start gap-3">
            <PageAvatar page={page} displayName={displayName} className="h-11 w-11 sm:h-12 sm:w-12" />
            <div className="flex-1 min-w-0 pt-0.5">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <p className="text-[15px] font-semibold leading-tight text-[#050505]">{displayName}</p>
                  <div className="flex items-center gap-1.5 mt-0.5 text-[12px]" style={{ color: FB_MUTED }}>
                    <span>{post.created_at ? new Date(post.created_at).toLocaleString('vi-VN') : ''}</span>
                    <span aria-hidden>·</span>
                    <span className="inline-flex items-center gap-0.5">
                      <Globe className="w-3.5 h-3.5 opacity-80" aria-hidden />
                      Công khai
                    </span>
                  </div>
                </div>
                <div className="flex items-center gap-0.5 shrink-0">
                  <a
                    href={post.post_url}
                    target="_blank"
                    rel="noreferrer"
                    className="p-2 rounded-full hover:bg-black/[0.05] text-[#65676B]"
                    title="Mở trên Facebook"
                  >
                    <ExternalLink className="w-[18px] h-[18px]" />
                  </a>
                </div>
              </div>
            </div>
          </div>

          {/* Nội dung — phông Inter + dòng đọc rõ */}
          <div className="px-5 sm:px-8 pb-4">
            {bodyParagraphs.length > 0 ? (
              bodyParagraphs.map((para, i) => (
                <p
                  key={i}
                  className="text-[15px] md:text-[16px] leading-[1.65] tracking-[0.01em] text-[#050505] whitespace-pre-wrap break-words mb-4 last:mb-0"
                >
                  {para}
                </p>
              ))
            ) : (
              <p className="text-[15px] text-[#65676B] italic">(Không có nội dung văn bản)</p>
            )}
          </div>

          {youtubeLinks.length > 0 && (
            <div className="px-5 sm:px-8 pb-4">
              <div className="rounded-xl border border-red-200 bg-red-50/60 p-3">
                <p className="text-[12px] font-semibold text-red-900 mb-2">Video đính kèm trong bài</p>
                <div className="space-y-2">
                  {youtubeLinks.map((url) => (
                    <a
                      key={url}
                      href={url}
                      target="_blank"
                      rel="noreferrer"
                      className="flex items-center gap-2 rounded-lg bg-white border border-red-100 px-3 py-2 text-[13px] text-red-900 hover:bg-red-50"
                    >
                      <PlayCircle className="w-4 h-4 text-red-600 shrink-0" />
                      <span className="truncate">{url}</span>
                    </a>
                  ))}
                </div>
              </div>
            </div>
          )}

          {/* Ảnh / thumbnail — gallery; video & permalink là nút mở app/trang gốc */}
          {imageMedia.length > 0 && (
            <div className={`w-full bg-[#F0F2F5] ${imageMedia.length === 1 ? '' : 'grid grid-cols-2 gap-px'}`}>
              {imageMedia.map((m, idx) => (
                <a
                  key={`${m.url}-${idx}`}
                  href={m.url}
                  target="_blank"
                  rel="noreferrer"
                  className={`relative block bg-black/5 overflow-hidden ${
                    imageMedia.length === 3 && idx === 0 ? 'col-span-2' : ''
                  }`}
                >
                  <img
                    src={m.url}
                    alt=""
                    className="w-full h-auto max-h-[min(70vh,560px)] object-contain object-center mx-auto"
                    loading={idx === 0 ? 'eager' : 'lazy'}
                    referrerPolicy="no-referrer"
                    onError={(e) => { e.target.style.display = 'none' }}
                  />
                </a>
              ))}
            </div>
          )}
          {linkMedia.length > 0 && (
            <div className="px-5 sm:px-8 pb-4 flex flex-wrap gap-2">
              {linkMedia.map((m, idx) => (
                <a
                  key={`link-${idx}`}
                  href={m.url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-2 rounded-xl bg-[#050505] text-white px-4 py-2.5 text-sm font-semibold hover:bg-[#222]"
                >
                  <PlayCircle className="w-4 h-4 shrink-0" />
                  {m.type === 'video' ? 'Mở video / app' : 'Mở bài trên nền tảng'}
                </a>
              ))}
            </div>
          )}

          {/* Tóm tắt tương tác */}
          <div className="px-5 sm:px-8 py-2.5 border-t border-[#E4E6EB] flex items-center justify-between text-[12px] text-[#65676B]">
            <span className="truncate">
              {post.total_comments > 0 && (
                <>
                  <MessageCircle className="inline w-4 h-4 mr-1 align-text-bottom opacity-90" />
                  {post.total_comments} bình luận
                </>
              )}
            </span>
          </div>

          {/* Gợi ý hệ thống */}
          {post.ai_summary && (
            <div className="mx-5 sm:mx-8 mb-3 p-4 rounded-xl bg-[#E7F3FF] border border-[#B8DAFF]/90">
              <p className="text-[12px] font-semibold text-[#0A4A7A] mb-1.5">Xu hướng theo bình luận đã thu thập</p>
              <p className="text-[13px] md:text-[14px] text-[#1a3a5c] leading-relaxed tracking-wide">{post.ai_summary}</p>
            </div>
          )}
          {!trend_insight && action_recommendation && (
            <div className="mx-5 sm:mx-8 mb-4 p-4 rounded-xl bg-amber-50 border border-amber-100 animate-fade-in">
              <p className="text-[12px] font-semibold text-amber-900 mb-1 flex items-center gap-1.5">
                <Sparkles className="w-3.5 h-3.5 shrink-0" />
                Gợi ý cho người vận hành trang
              </p>
              <p className="text-[13px] text-amber-900/95 leading-relaxed">{action_recommendation}</p>
            </div>
          )}

          <div className="px-5 sm:px-8 py-2.5 bg-[#F7F8FA] border-t border-[#E4E6EB] text-[12px] text-[#65676B] flex flex-wrap gap-x-3 gap-y-1">
            <span className="flex items-center gap-1">
              <Shield className="w-3.5 h-3.5" />
              Rủi ro: {post.risk_score?.toFixed(0) ?? 0}/100 ({post.risk_level})
            </span>
            {post.emotion_label && <span>Cảm xúc bài: {post.emotion_label}</span>}
          </div>
        </article>

        {/* Đánh giá xu hướng khách quan + cảnh báo theo nội dung */}
        {trend_insight && (
          <section
            className={`rounded-2xl border-2 bg-white/95 backdrop-blur-md overflow-hidden shadow-xl animate-slide-up ${tui.border} ${tui.glow}`}
          >
            <div
              className={`h-1.5 w-full bg-gradient-to-r ${
                sig === 'critical'
                  ? 'from-rose-600 via-red-500 to-amber-400'
                  : sig === 'risk'
                    ? 'from-orange-500 via-amber-400 to-yellow-300'
                    : sig === 'healthy'
                      ? 'from-emerald-500 via-teal-400 to-cyan-400'
                      : 'from-indigo-500 via-violet-500 to-fuchsia-400'
              }`}
            />
            <div className="p-4 sm:p-5">
              <div className="flex flex-wrap items-start gap-3 mb-3">
                <div className={`p-2.5 rounded-2xl bg-gradient-to-br from-white to-slate-50 border border-white shadow-inner`}>
                  <SigIcon className={`w-7 h-7 ${tui.accent}`} strokeWidth={2} />
                </div>
                <div className="flex-1 min-w-0">
                  <div className="flex flex-wrap items-center gap-2 mb-1">
                    <span className={`text-[11px] font-bold uppercase tracking-wide px-2.5 py-0.5 rounded-full ${tui.chip}`}>
                      {tui.badge}
                    </span>
                    <span className="text-[11px] text-[#65676B] font-medium">Phân tích theo nội dung + bình luận đã lưu</span>
                  </div>
                  <h2 className="text-[17px] sm:text-lg font-bold text-[#050505] leading-snug">
                    {trend_insight?.headline}
                  </h2>
                  {trend_insight?.theme_label && (
                    <p className="mt-2 text-[12px] text-[#65676B]">
                      <span className="font-semibold text-[#1877F2]">Chủ đề gợi nhận:</span>{' '}
                      {trend_insight?.theme_label}
                    </p>
                  )}
                </div>
              </div>

              <p className="text-[14px] leading-relaxed text-[#1c1e21] mb-4 pl-0 sm:pl-1 border-l-4 border-[#1877F2]/80 pl-3 bg-[#F0F2F5]/60 rounded-r-lg py-2">
                {trend_insight?.summary}
              </p>

              {sentiment_summary && (sentiment_summary.total ?? 0) > 0 && (() => {
                const tot = Math.max(1, sentiment_summary.total || 1)
                const pw = ((sentiment_summary.positive || 0) / tot) * 100
                const nw = ((sentiment_summary.neutral || 0) / tot) * 100
                const negw = ((sentiment_summary.negative || 0) / tot) * 100
                return (
                <div className="mb-5">
                  <p className="text-[12px] font-semibold text-[#65676B] mb-2 flex items-center gap-1.5">
                    <BarChart3 className="w-4 h-4" />
                    Tỷ lệ cảm xúc (trên mẫu đã phân tích)
                  </p>
                  <div className="h-4 rounded-full overflow-hidden flex bg-slate-200/90 shadow-inner">
                    <div
                      className="bar-sentiment-fill bg-gradient-to-b from-emerald-400 to-emerald-600"
                      style={{ width: `${pw}%` }}
                      title="Tích cực"
                    />
                    <div
                      className="bar-sentiment-fill bg-gradient-to-b from-slate-300 to-slate-500"
                      style={{ width: `${nw}%` }}
                    />
                    <div
                      className="bar-sentiment-fill bg-gradient-to-b from-rose-400 to-red-600"
                      style={{ width: `${negw}%` }}
                    />
                  </div>
                  <div className="flex justify-between text-[11px] mt-1.5 text-[#65676B] font-medium">
                    <span className="text-emerald-700">+ {pw.toFixed(1)}%</span>
                    <span className="text-slate-600">◆ {nw.toFixed(1)}% trung lập</span>
                    <span className="text-red-700">− {negw.toFixed(1)}%</span>
                  </div>
                </div>
                )
              })()}

              {trend_insight?.confidence_note && (
                <p className="text-[11px] text-amber-900/90 bg-amber-50 border border-amber-100 rounded-lg px-3 py-2 mb-4">
                  {trend_insight?.confidence_note}
                </p>
              )}

              {Array.isArray(trend_insight?.action_items) && trend_insight.action_items.length > 0 && (
                <div>
                  <p className="text-[12px] font-bold text-[#050505] mb-2 flex items-center gap-2">
                    <Target className="w-4 h-4 text-[#1877F2]" />
                    Nên làm gì (theo xu hướng & chủ đề bài)
                  </p>
                  <ol className="space-y-2.5">
                    {trend_insight.action_items.map((item, idx) => (
                      <li
                        key={idx}
                        className="flex gap-3 text-[13px] leading-snug text-[#1c1e21] bg-gradient-to-r from-white to-[#F0F2F5]/90 rounded-xl border border-[#E4E6EB] px-3 py-2.5 shadow-sm hover:shadow-md transition-shadow animate-fade-in"
                        style={{ animationDelay: `${idx * 0.04}s` }}
                      >
                        <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-[#1877F2] text-white text-[12px] font-bold shadow">
                          {idx + 1}
                        </span>
                        <span className="pt-0.5">{item}</span>
                      </li>
                    ))}
                  </ol>
                </div>
              )}
            </div>
          </section>
        )}

        {/* Thu thập BL — giải thích số lượng */}
        <div className="rounded-2xl border border-[#DADDE1] bg-gradient-to-br from-white to-slate-50/80 backdrop-blur px-4 py-3 text-[12px] leading-relaxed text-[#65676B] shadow-md">
          <strong className="text-[#050505]">Bình luận chi tiết đang hiển thị:</strong> {commentsList.length} mẫu đại diện.
          <span> Đây là tập đại diện để đọc nhanh, không phải toàn bộ.</span>
          {(aggregate_sentiment?.total_comments_analyzed ?? 0) > 0 && (
            <span>
              {' '}Kết luận sentiment dùng tập đầy đủ:{' '}
              <strong className="text-[#050505]">
                {(aggregate_sentiment?.total_comments_analyzed ?? 0).toLocaleString()} bình luận
              </strong>.
            </span>
          )}
          {post.total_comments != null && post.total_comments !== commentsList.length && (
            <span> / tổng hiển thị trên bài: {post.total_comments}</span>
          )}
          {isYoutubePost && youtubeCtx ? (
            <span>
              . Mục tiêu quét YouTube: <strong className="text-[#050505]">{youtubeCtx.target_per_scan}</strong> BL/lần
              (trần <strong>{youtubeCtx.max_fetch_config}</strong>).
            </span>
          ) : (
            <span>
              . Mỗi lần quét lấy tối đa <strong className="text-[#050505]">{monitor_comment_cap}</strong> bình luận.
            </span>
          )}
        </div>

        {/* Gợi ý khai thác thêm từ dữ liệu crawl */}
        <section className="rounded-2xl border border-violet-200 bg-violet-50/70 px-4 py-4 shadow-sm">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
            <div>
              <h3 className="text-sm font-black text-violet-950 flex items-center gap-2">
                <Sparkles className="h-4 w-4 text-violet-600" />
                AI Reply Assistant
              </h3>
              <p className="mt-1 text-[12px] leading-5 text-violet-900/75">
                Soạn bản nháp phản hồi cho bài hoặc bình luận tiêu cực. Hệ thống không tự đăng.
              </p>
            </div>
            <div className="flex gap-2">
              <select
                value={replyTone}
                onChange={(e) => setReplyTone(e.target.value)}
                className="rounded-xl border border-violet-200 bg-white px-3 py-2 text-xs font-bold text-violet-900"
              >
                <option value="professional">Chuyên nghiệp</option>
                <option value="empathetic">Đồng cảm</option>
                <option value="apology">Xin lỗi</option>
                <option value="explain">Giải thích</option>
                <option value="neutral">Trung lập</option>
              </select>
              <button
                type="button"
                onClick={() => handleDraftReply()}
                disabled={replyLoading}
                className="inline-flex items-center gap-2 rounded-xl bg-violet-700 px-3 py-2 text-xs font-black text-white disabled:opacity-50"
              >
                {replyLoading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
                Soạn phản hồi
              </button>
            </div>
          </div>
          {replyError && <p className="mt-3 rounded-xl bg-rose-50 px-3 py-2 text-xs font-bold text-rose-700">{replyError}</p>}
          {replyDraft && (
            <div className="mt-4 rounded-2xl border border-white bg-white/80 p-4 text-sm leading-6 text-slate-700">
              {replyDraft.warning && <p className="mb-2 rounded-xl bg-amber-50 px-3 py-2 text-xs font-bold text-amber-700">{replyDraft.warning}</p>}
              <p className="text-[11px] font-black uppercase tracking-wide text-violet-500">
                Bản nháp {replyDraft.source === 'llm' ? 'từ LLM' : 'rule-based'}
              </p>
              <p className="mt-2 font-semibold">{replyDraft.draft}</p>
            </div>
          )}
        </section>

        {/* Gợi ý khai thác thêm từ dữ liệu crawl */}
        <section className="rounded-2xl border border-indigo-200 bg-indigo-50/60 px-4 py-3">
          <h3 className="text-sm font-bold text-indigo-900 mb-2">Có thể khai thác thêm gì từ dữ liệu đã crawl?</h3>
          <ul className="space-y-1.5 text-[13px] text-indigo-900/90">
            {exploitIdeas.map((item, idx) => (
              <li key={idx}>- {item}</li>
            ))}
          </ul>
        </section>

          </div>

        {/* Cột phải: thống kê + nổi bật — sticky trên desktop */}
        <aside className="xl:col-span-5 space-y-6 min-w-0 xl:sticky xl:top-5 xl:self-start xl:max-h-[calc(100vh-1.5rem)] xl:overflow-y-auto xl:pr-1 xl:[scrollbar-gutter:stable]">
        {/* Thống kê */}
        <div className="space-y-4">
          <div className="bg-white rounded-2xl border border-[#DADDE1] p-5 shadow-xl shadow-slate-200/60 ring-1 ring-white/80">
            <h3 className="text-[14px] font-bold text-[#050505] mb-1 flex items-center gap-2">
              <TrendingUp className="w-4 h-4 text-[#1877F2]" />
              Thống kê bình luận
            </h3>
            <p className="text-[11px] text-[#65676B] mb-4">Số liệu trên toàn bộ mẫu đã lưu trong hệ thống</p>
            <div className="grid grid-cols-3 gap-2 sm:gap-3">
              <StatBox label="Tích cực" value={sentiment_summary?.positive || 0}
                ratio={sentiment_summary?.positive_ratio} color="emerald" />
              <StatBox label="Trung lập" value={sentiment_summary?.neutral || 0}
                ratio={100 - (sentiment_summary?.positive_ratio || 0) - (sentiment_summary?.negative_ratio || 0)} color="slate" />
              <StatBox label="Tiêu cực" value={sentiment_summary?.negative || 0}
                ratio={sentiment_summary?.negative_ratio} color="red" />
            </div>
          </div>

          <div className="bg-white rounded-2xl border border-[#DADDE1] p-5 shadow-lg shadow-slate-200/70">
            <h3 className="text-[13px] font-bold text-[#050505] mb-2">Phân bố cảm xúc</h3>
            {pieData.length > 0 ? (
              <div className="h-[200px] w-full min-h-[160px]">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie data={pieData} cx="50%" cy="50%" innerRadius={48} outerRadius={72} dataKey="value" paddingAngle={2}>
                      {pieData.map((_, i) => <Cell key={i} fill={PIE_COLORS[i % PIE_COLORS.length]} />)}
                    </Pie>
                    <Tooltip />
                  </PieChart>
                </ResponsiveContainer>
              </div>
            ) : (
              <div className="rounded-2xl border border-dashed border-slate-200 bg-slate-50 p-5 text-center text-sm font-semibold text-slate-500">
                Chưa có đủ bình luận để vẽ phân bố cảm xúc. Hãy quét lại hoặc đợi crawler bổ sung dữ liệu.
              </div>
            )}
          </div>
        </div>

        {/* Bình luận nổi bật — thẻ rõ ràng, không dùng inline-bubble lệch */}
        <div className="rounded-2xl border border-amber-200/70 bg-gradient-to-b from-amber-50/90 via-white to-white shadow-xl shadow-amber-100/40 overflow-hidden ring-1 ring-amber-100/50">
            <div className="px-4 py-3.5 bg-gradient-to-r from-amber-400/25 via-orange-50 to-amber-50/80 border-b border-amber-100/90">
              <div className="flex items-start gap-3">
                <div className="p-2 rounded-xl bg-white shadow-sm border border-amber-100">
                  <Heart className="w-5 h-5 text-rose-500" strokeWidth={2} />
                </div>
                <div>
                  <h3 className="text-[14px] font-bold text-amber-950 tracking-tight">Bình luận nổi bật</h3>
                  <p className="text-[11px] text-amber-900/75 mt-0.5 leading-snug">
                    Ưu tiên theo tương tác (thích + phản hồi) từ dữ liệu crawl
                  </p>
                </div>
              </div>
            </div>
            {featuredComments.length > 0 ? (
            <ul className="p-3 sm:p-4 space-y-3">
              {featuredComments.map((comment, fidx) => {
                const cBadge = SENTIMENT_BADGE[comment.sentiment] || SENTIMENT_BADGE.neutral
                const eng = (comment.like_count || 0) + 2 * (comment.reply_count || 0)
                return (
                  <li
                    key={comment.id != null ? `feat-${comment.id}` : `feat-i-${fidx}`}
                    className="rounded-xl border border-slate-200/90 bg-white p-3.5 shadow-sm hover:shadow-md hover:border-slate-300/80 transition-all"
                  >
                    <div className="flex gap-3 sm:gap-4">
                      <CommentAvatar name={comment.username} />
                      <div className="flex-1 min-w-0">
                        <div className="flex flex-wrap items-center gap-2 gap-y-1 mb-2">
                          <span className="text-[14px] font-semibold text-[#050505] tracking-tight">
                            {comment.username || 'Ẩn danh'}
                          </span>
                          <span className={`text-[10px] font-semibold px-2 py-0.5 rounded-full border ${cBadge.bg} ${cBadge.text} ${cBadge.border}`}>
                            {cBadge.label}
                          </span>
                        </div>
                        <p className="text-[14px] sm:text-[15px] leading-relaxed text-[#1c1e21] whitespace-pre-wrap break-words">
                          {comment.comment_text}
                        </p>
                        <div className="mt-2.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-[12px] text-[#65676B]">
                          {comment.like_count > 0 && (
                            <span className="inline-flex items-center gap-1 rounded-full bg-rose-50 px-2 py-0.5 text-rose-800 border border-rose-100">
                              <Heart className="w-3.5 h-3.5" /> {comment.like_count}
                            </span>
                          )}
                          {comment.reply_count > 0 && (
                            <span className="inline-flex items-center gap-1 rounded-full bg-sky-50 px-2 py-0.5 text-sky-900 border border-sky-100">
                              <MessageCircle className="w-3.5 h-3.5" /> {comment.reply_count}
                            </span>
                          )}
                          {eng > 0 && (
                            <span className="text-[11px] font-semibold text-amber-900/90">Điểm ước lượng: {eng}</span>
                          )}
                        </div>
                      </div>
                    </div>
                  </li>
                )
              })}
            </ul>
            ) : (
              <div className="m-4 rounded-2xl border border-dashed border-amber-200 bg-white/80 p-4 text-sm font-semibold text-amber-900">
                Chưa có bình luận nổi bật. Khi có bình luận đủ tương tác, hệ thống sẽ ưu tiên hiển thị tại đây.
              </div>
            )}
          </div>

        </aside>

        </div>

        {/* Danh sách BL — trải rộng toàn vùng nội dung */}
        <div className="w-full bg-white rounded-2xl border border-[#DADDE1] shadow-xl shadow-slate-300/20 overflow-hidden ring-1 ring-black/[0.04]">
          <div className="flex items-center justify-between px-4 py-3 border-b border-[#E4E6EB] bg-[#F7F8FA]">
            <h3 className="text-[15px] font-bold text-[#050505]">
              Bình luận ({filteredComments.length})
            </h3>
            <div className="flex gap-1 flex-wrap justify-end">
              {['all', 'positive', 'neutral', 'negative'].map(f => (
                <button
                  key={f}
                  type="button"
                  onClick={() => setFilter(f)}
                  className={`px-2.5 py-1 text-[11px] font-semibold rounded-full transition-colors ${
                    filter === f
                      ? 'text-white'
                      : 'text-[#65676B] hover:bg-[#E4E6EB]'
                  }`}
                  style={filter === f ? { backgroundColor: FB_BLUE } : {}}
                >
                  {f === 'all' ? 'Tất cả' : f === 'positive' ? 'Tích cực' : f === 'negative' ? 'Tiêu cực' : 'Trung lập'}
                </button>
              ))}
            </div>
          </div>

          {filteredComments.length === 0 ? (
            <div className="p-10 text-center text-[13px] text-[#65676B]">
              Không có bình luận trong bộ lọc này.
            </div>
          ) : (
            <div className="divide-y divide-[#E4E6EB]">
              {filteredComments.map((comment, idx) => {
                const cBadge = SENTIMENT_BADGE[comment.sentiment] || SENTIMENT_BADGE.neutral
                return (
                  <div key={comment.id ?? `comment-${idx}`} className="px-4 sm:px-5 py-4 flex gap-3 sm:gap-4 hover:bg-[#F7F8FA]/90 transition-colors">
                    <CommentAvatar name={comment.username} />
                    <div className="flex-1 min-w-0">
                      <div className="rounded-2xl border border-slate-200/80 bg-[#F0F2F5] px-3.5 py-2.5 sm:px-4 sm:py-3">
                        <div className="flex flex-wrap items-center gap-2 mb-1.5">
                          {featuredIds.has(comment.id) && (
                            <span className="text-[10px] font-bold text-amber-900 bg-amber-100 border border-amber-200/80 px-2 py-0.5 rounded-full">Nổi bật</span>
                          )}
                          <span className="text-[14px] font-semibold text-[#050505]">{comment.username || 'Ẩn danh'}</span>
                          {(comment.like_count > 0 || comment.reply_count > 0) && (
                            <span className="text-[11px] text-[#65676B] flex items-center gap-1.5">
                              {comment.like_count > 0 && <><Heart className="w-3.5 h-3.5" />{comment.like_count}</>}
                              {comment.reply_count > 0 && <><MessageCircle className="w-3.5 h-3.5" />{comment.reply_count}</>}
                            </span>
                          )}
                          <span className={`text-[10px] font-semibold px-2 py-0.5 rounded-full border ${cBadge.bg} ${cBadge.text} ${cBadge.border}`}>{cBadge.label}</span>
                          {comment.sentiment_score != null && (
                            <span className="text-[10px] text-[#65676B]">({(comment.sentiment_score * 100).toFixed(0)}%)</span>
                          )}
                        </div>
                        <p className="text-[14px] sm:text-[15px] text-[#050505] leading-relaxed whitespace-pre-wrap break-words tracking-[0.01em]">
                          {comment.comment_text}
                        </p>
                      </div>
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

function StatBox({ label, value, ratio, color }) {
  const colorMap = {
    emerald: 'bg-emerald-50 text-emerald-700 border-emerald-200',
    slate: 'bg-slate-50 text-slate-600 border-slate-200',
    red: 'bg-red-50 text-red-700 border-red-200',
  }
  return (
    <div className={`rounded-lg border p-3 text-center ${colorMap[color]}`}>
      <p className="text-xl font-bold">{value}</p>
      <p className="text-[11px] font-semibold mt-0.5">{label}</p>
      {ratio != null && <p className="text-[10px] mt-0.5 opacity-90">{ratio.toFixed(1)}%</p>}
    </div>
  )
}
