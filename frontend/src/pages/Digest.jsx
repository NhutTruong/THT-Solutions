import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useCommandCenter } from '../contexts/CommandCenterContext'
import { AIStatusRibbon, JourneyLinks, PilotCallout } from '../components/product/ProductPrimitives'
import { getDailyDigest, getApiErrorMessage } from '../services/api'
import {
  Sparkles, AlertTriangle, ShieldCheck, TrendingDown, TrendingUp,
  FileText, MessageSquare, RefreshCw, ChevronRight, Copy, Check, ExternalLink,
} from 'lucide-react'

function formatServerOrClientTime(iso) {
  if (!iso) return '—'
  try {
    const d = new Date(iso)
    if (Number.isNaN(d.getTime())) return '—'
    return d.toLocaleString('vi-VN')
  } catch {
    return '—'
  }
}

/** Tránh in URL theo dõi dài vào ô nguồn (lỗi layout cột Digest). */
function formatDigestSourceLabel(raw, fallback) {
  const s = (raw ?? '').trim()
  if (!s) return fallback || '—'
  if (/^https?:\/\//i.test(s)) {
    try {
      const host = new URL(s).hostname.replace(/^www\./i, '')
      return host || 'Nguồn'
    } catch {
      return 'Nguồn'
    }
  }
  const max = 56
  return s.length > max ? `${s.slice(0, max)}…` : s
}

function StatusBadge({ status }) {
  const styles = {
    alert: { bg: 'bg-rose-50', text: 'text-rose-700', border: 'border-rose-200', label: 'Cảnh báo' },
    watch: { bg: 'bg-amber-50', text: 'text-amber-700', border: 'border-amber-200', label: 'Theo dõi' },
    stable: { bg: 'bg-emerald-50', text: 'text-emerald-700', border: 'border-emerald-200', label: 'Ổn định' },
    no_data: { bg: 'bg-slate-50', text: 'text-slate-500', border: 'border-slate-200', label: 'Chưa có dữ liệu' },
  }
  const s = styles[status] || styles.stable
  return (
    <span className={`inline-flex items-center px-2.5 py-1 rounded-full text-xs font-semibold border ${s.bg} ${s.text} ${s.border}`}>
      {s.label}
    </span>
  )
}

/** Phân bổ nhãn: chỉ báo thuần điện tử = BL; chủ đề hỗn hợp/MXH = bài trong cửa sổ. */
function SentimentMiniBar({ positive, neutral, negative, total, narrativeProfile }) {
  const official = narrativeProfile === 'official_news'
  if (!total) {
    return (
      <span className="text-xs text-slate-400">
        {official ? 'Chưa có BL crawl trong cửa sổ — chưa mô tả được diễn biến online.' : 'Chưa có bài trong cửa sổ'}
      </span>
    )
  }
  const pP = Math.round((positive / total) * 100)
  const nP = Math.round((negative / total) * 100)
  const uP = Math.max(0, 100 - pP - nP)
  const scope = official ? 'bình luận (nhãn model)' : 'bài viết'
  const note = official
    ? 'Chủ đề chỉ báo điện tử: thanh là phân bổ nhãn model trên BL đã crawl — không kết luận tone báo chính thống hay toàn chủ đề.'
    : 'Thanh là phân bổ trên các bài; tỉ lệ chủ đề hỗn hợp/MXH vẫn có thể tính thêm bình luận.'
  return (
    <div className="w-full space-y-1">
      <div className="flex items-center gap-2">
        <div className="flex h-2 flex-1 overflow-hidden rounded-full bg-slate-100" role="img" aria-label={`${scope}: tích cực ${pP}%, trung tính ${uP}%, tiêu cực ${nP}%`}>
          {pP > 0 && <div className="bg-emerald-500" style={{ width: `${pP}%` }} />}
          {uP > 0 && <div className="bg-amber-400" style={{ width: `${uP}%` }} />}
          {nP > 0 && <div className="bg-rose-500" style={{ width: `${nP}%` }} />}
        </div>
        <span className="shrink-0 text-[11px] font-medium text-slate-500">
          {official ? `${nP}% nhãn ‘tiêu cực’ (BL)` : `${nP}% tiêu cực (bài)`}
        </span>
      </div>
      <p className="text-[10px] text-slate-400">{note}</p>
    </div>
  )
}

/** Top bài tiêu cực có liên kết nội bộ + URL gốc (B2B). */
function DigestNegativeArticlesSection({ topics, buildUrl }) {
  const rows = []
  const seen = new Set()
  for (const topic of topics || []) {
    for (const a of topic.top_articles || []) {
      if (a.sentiment !== 'negative') continue
      const id = a.article_id
      if (id != null) {
        if (seen.has(id)) continue
        seen.add(id)
      }
      rows.push({ article: a, topic })
      if (rows.length >= 5) break
    }
    if (rows.length >= 5) break
  }
  const cfg = 'border-rose-100 bg-rose-50/60 text-rose-800'
  return (
    <section className={`min-w-0 rounded-2xl border p-5 shadow-sm ${cfg}`}>
      <div className="mb-1 flex items-center gap-2">
        <TrendingDown size={16} className="shrink-0" />
        <h3 className="text-sm font-black">Bài/ tin tiêu cực nổi bật</h3>
      </div>
      <p className="mb-3 text-[11px] font-medium leading-relaxed text-slate-500">
        Ưu tiên xử lý: mở bài trong hệ thống. Với chủ đề chỉ báo điện tử: &quot;tin tiêu cực&quot; ở đây chỉ là bài được gán nhãn model trên phần
        text — không dùng để kết luận định tính báo chính thống; khi có BL, đọc để hiểu diễn biến KG mạng.
      </p>
      {rows.length ? (
        <ul className="space-y-2">
          {rows.map(({ article: a, topic }) => (
            <li
              key={a.article_id ?? `${topic.topic_id}-${a.title}`}
              className="max-w-full min-w-0 overflow-hidden rounded-xl bg-white/70 px-3 py-2 text-sm leading-5"
            >
              <div className="min-w-0 font-semibold text-slate-800">
                {a.article_id != null ? (
                  <Link
                    to={buildUrl(`/news-monitor/articles/${a.article_id}`)}
                    className="block truncate text-left text-indigo-800 underline decoration-indigo-200 underline-offset-2 hover:text-indigo-950"
                    title={a.title || undefined}
                  >
                    {a.title}
                  </Link>
                ) : (
                  <span className="block truncate text-slate-800" title={a.title || undefined}>
                    {a.title}
                  </span>
                )}
              </div>
              <div className="mt-1 flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 text-[11px] text-slate-500">
                <span className="max-w-full break-words">
                  {formatDigestSourceLabel(a.source, topic.topic_name)}
                </span>
                {a.source_url ? (
                  <a
                    href={a.source_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-0.5 font-bold text-rose-700 hover:underline"
                  >
                    Mở nguồn
                    <ExternalLink size={10} className="opacity-80" aria-hidden />
                  </a>
                ) : null}
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <p className="rounded-xl bg-white/70 px-3 py-3 text-sm font-semibold leading-5 text-slate-500">
          Chưa có bài tiêu cực nổi bật trong cửa sổ này.
        </p>
      )}
    </section>
  )
}

function DigestPanel({ title, subtitle, icon: Icon, tone, items, empty }) {
  const cfg = {
    rose: 'border-rose-100 bg-rose-50/60 text-rose-800',
    amber: 'border-amber-100 bg-amber-50/60 text-amber-900',
    emerald: 'border-emerald-100 bg-emerald-50/60 text-emerald-900',
  }[tone] || 'border-slate-100 bg-white text-slate-800'
  return (
    <section className={`min-w-0 rounded-2xl border p-5 shadow-sm ${cfg}`}>
      <div className="mb-1 flex items-center gap-2">
        <Icon size={16} className="shrink-0" />
        <h3 className="text-sm font-black">{title}</h3>
      </div>
      {subtitle && <p className="mb-3 text-[11px] font-medium leading-relaxed text-slate-500">{subtitle}</p>}
      {items?.length > 0 ? (
        <ul className="space-y-2">
          {items.slice(0, 5).map((item, idx) => (
            <li key={idx} className="rounded-xl bg-white/70 px-3 py-2 text-sm font-semibold leading-5 text-slate-700">
              {item}
            </li>
          ))}
        </ul>
      ) : (
        <p className="rounded-xl bg-white/70 px-3 py-3 text-sm font-semibold leading-5 text-slate-500">{empty}</p>
      )}
    </section>
  )
}

function kpiTextClass(color) {
  return {
    indigo: 'text-indigo-700',
    blue: 'text-blue-700',
    sky: 'text-sky-700',
    rose: 'text-rose-700',
    emerald: 'text-emerald-700',
    slate: 'text-slate-700',
  }[color] || 'text-slate-700'
}

function DigestPageSkeleton() {
  return (
    <div className="space-y-5 animate-fade-in motion-reduce:animate-none" aria-hidden>
      <div className="h-32 rounded-2xl bg-slate-200/70 motion-reduce:animate-none animate-pulse" />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        {Array.from({ length: 5 }, (_, i) => (
          <div key={i} className="h-24 rounded-xl border border-slate-100 bg-white p-3 shadow-sm">
            <div className="skeleton mb-2 h-3 w-1/2 rounded" />
            <div className="skeleton h-6 w-3/4 rounded" />
          </div>
        ))}
      </div>
      <div className="h-40 rounded-2xl border border-amber-100 bg-amber-50/40 p-4">
        <div className="skeleton mb-3 h-4 w-1/3 rounded" />
        <div className="space-y-2">
          <div className="skeleton h-3 w-full rounded" />
          <div className="skeleton h-3 w-5/6 rounded" />
        </div>
      </div>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        {Array.from({ length: 3 }, (_, i) => (
          <div key={i} className="h-40 rounded-2xl border border-slate-100 bg-slate-50/80 motion-reduce:animate-none animate-pulse" />
        ))}
      </div>
    </div>
  )
}

export default function Digest() {
  const { buildUrl, hours, setHours } = useCommandCenter()
  const [digest, setDigest] = useState(null)
  const [error, setError] = useState('')
  const [booting, setBooting] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [copyOk, setCopyOk] = useState(false)
  const [fetchedAt, setFetchedAt] = useState(null)
  const loadedOnce = useRef(false)

  useEffect(() => {
    let cancelled = false
    if (!loadedOnce.current) {
      setBooting(true)
    } else {
      setRefreshing(true)
    }
    setError('')
    const run = async () => {
      try {
        const data = await getDailyDigest({ hours, refresh: false })
        if (cancelled) return
        setDigest(data)
        setFetchedAt(new Date().toISOString())
        loadedOnce.current = true
      } catch (err) {
        if (!cancelled) {
          setDigest(null)
          setError(
            getApiErrorMessage(
              err,
              err?.response?.status === 429
                ? 'Quá nhiều yêu cầu. Thử lại sau; làm mới cưỡng bức cũng bị giới hạn.'
                : 'Không thể tải Daily Digest.',
            ),
          )
        }
      } finally {
        if (!cancelled) {
          setBooting(false)
          setRefreshing(false)
        }
      }
    }
    run()
    return () => { cancelled = true }
  }, [hours])

  const forceRefresh = async () => {
    if (loadedOnce.current) setRefreshing(true)
    else setBooting(true)
    setError('')
    try {
      const data = await getDailyDigest({ hours, refresh: true })
      setDigest(data)
      setFetchedAt(new Date().toISOString())
      loadedOnce.current = true
    } catch (err) {
      setError(
        getApiErrorMessage(
          err,
          err?.response?.status === 429
            ? 'Quá nhiều yêu cầu — hãy chờ trước khi cưỡng bức tóm tắt lại.'
            : 'Không thể tải Daily Digest.',
        ),
      )
    } finally {
      setBooting(false)
      setRefreshing(false)
    }
  }

  const copyBrief = async () => {
    if (!digest) return
    const lines = []
    if (digest.ai_briefing) lines.push(digest.ai_briefing.trim())
    if (digest.key_risks?.length) {
      lines.push('', 'Rủi ro cần nắm:')
      digest.key_risks.forEach((r) => lines.push(`• ${r}`))
    }
    if (digest.recommendations?.length) {
      lines.push('', 'Ưu tiên việc cần làm:')
      digest.recommendations.forEach((r) => lines.push(`• ${r}`))
    }
    const text = lines.join('\n')
    if (!text.trim()) return
    try {
      await navigator.clipboard.writeText(text)
      setCopyOk(true)
      setTimeout(() => setCopyOk(false), 2000)
    } catch {
      setCopyOk(false)
    }
  }

  const generatedStr = formatServerOrClientTime(digest?.generated_at)
  const fetchedStr = formatServerOrClientTime(fetchedAt)
  const briefingSource = digest
    ? digest.ai_available
      ? 'Bản tóm tắt từ mô hình hỗ trợ theo tình trạng API (bản dự phòng: thống kê/ quy tắc khi cần).'
      : 'Bản tóm tắt từ thống kê/ quy tắc trên dữ liệu bạn (không dùng mô hình cho lượt tạo này).'
    : ''

  const digestTopics = digest?.topics || []
  const onlyOfficialNews =
    digestTopics.length > 0 && digestTopics.every((t) => t.narrative_profile === 'official_news')
  const anyOfficialNews = digestTopics.some((t) => t.narrative_profile === 'official_news')

  return (
    <div className="space-y-6">
      {refreshing && !booting && (
        <div
          className="pointer-events-none fixed left-0 right-0 top-0 z-50 h-0.5 overflow-hidden bg-amber-200/80"
          aria-hidden
        >
          <div className="h-full w-1/2 motion-reduce:animate-none animate-pulse bg-amber-600" />
        </div>
      )}

      <div className="relative overflow-hidden rounded-2xl bg-gradient-to-br from-amber-500 via-orange-500 to-rose-500 p-5 text-white sm:p-7">
        <div
          className="absolute right-0 top-0 h-40 w-40 -translate-y-1/2 translate-x-1/3 rounded-full bg-white/5 blur-3xl motion-reduce:blur-none"
          aria-hidden
        />
        <div className="relative z-10 space-y-4">
          <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
            <div className="flex min-w-0 items-center gap-3">
              <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-white/15 backdrop-blur">
                <Sparkles className="h-6 w-6 text-white" />
              </div>
              <div>
                <h1 className="text-xl font-bold sm:text-2xl">Brief hằng ngày</h1>
                <p className="text-sm text-white/85">Đọc nhanh tình hình PR/ truyền thông từ dữ liệu bạn (bản pilot).</p>
              </div>
            </div>
            <div className="flex min-h-[44px] flex-wrap items-center justify-end gap-2 sm:min-h-0">
              <JourneyLinks
                items={[
                  { to: buildUrl('/dashboard'), label: 'Dashboard' },
                  { to: buildUrl('/alerts'), label: 'Cảnh báo' },
                  { to: buildUrl('/reports'), label: 'Báo cáo' },
                  { to: buildUrl('/rag-chat'), label: 'Hỏi AI' },
                ]}
              />
            </div>
          </div>
          <div className="flex flex-col gap-3 border-t border-white/20 pt-3 sm:flex-row sm:flex-wrap sm:items-center sm:justify-end">
            <label className="flex min-w-0 items-center gap-2 text-sm font-medium text-white/90">
              <span className="sr-only">Cửa sổ thời gian tóm tắt (giờ)</span>
              <select
                value={hours}
                onChange={(e) => setHours(Number(e.target.value))}
                className="min-h-[44px] min-w-[8rem] rounded-xl border border-white/20 bg-white/15 px-3 py-2.5 text-sm text-white outline-none backdrop-blur"
                aria-label="Cửa sổ tóm tắt: số giờ gần đây"
              >
                <option value={6} className="text-slate-900">6 giờ</option>
                <option value={12} className="text-slate-900">12 giờ</option>
                <option value={24} className="text-slate-900">24 giờ</option>
                <option value={48} className="text-slate-900">48 giờ</option>
                <option value={168} className="text-slate-900">7 ngày</option>
              </select>
            </label>
            <button
              type="button"
              onClick={forceRefresh}
              disabled={booting || refreshing}
              className="inline-flex min-h-[44px] items-center justify-center gap-1.5 rounded-xl border border-white/20 bg-white/15 px-4 py-2.5 text-sm font-semibold text-white backdrop-blur transition-all hover:bg-white/25 disabled:opacity-50"
            >
              <RefreshCw
                size={16}
                className={refreshing && !booting ? 'animate-spin motion-reduce:animate-none' : ''}
                aria-hidden
              />
              Làm mới
            </button>
          </div>
          <p className="text-[10px] leading-relaxed text-white/65" title="Giảm tần gọi mô hình: dùng làm mới thông thường trước, chỉ cưỡng bức khi cần.">
            Pilot B2B — làm mới cưỡng bức tải bản tóm tắt mới (bỏ cache phía hệ thống); tần suất vẫn theo cấu hình máy chủ.
          </p>
        </div>
      </div>

      {booting && <DigestPageSkeleton />}

      {error && !booting && (
        <div className="flex items-center gap-3 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800" role="alert">
          <AlertTriangle size={16} className="shrink-0" aria-hidden />
          <span>{error}</span>
        </div>
      )}

      {digest && !booting && (digest.ai_notice || !digest.ai_available) && (
        <AIStatusRibbon notice={digest.ai_notice} meta={digest.ai_notice ? null : digest} />
      )}

      {digest && !booting && digest.ai_available && !digest.ai_notice && (
        <p className="text-xs font-semibold text-slate-600" role="status">
          Tóm tắt tự động hoạt động; nội dung khung dưới lấy từ tình hình tải mới nhất theo {hours} giờ.
        </p>
      )}

      {digest && !booting && (
        <div className="space-y-5 animate-fade-in motion-reduce:animate-none">
          <div className="flex flex-col gap-1 text-xs text-slate-500 sm:flex-row sm:flex-wrap sm:items-center sm:gap-3">
            <span>
              Tạo/ gói tóm tắt (máy chủ): <time dateTime={digest.generated_at || undefined}>{generatedStr}</time>
            </span>
            <span className="text-slate-400">Mốc tải trang: {fetchedStr} — Đọc trễ phụ thuộc crawl/ lịch quét.</span>
            {digest.digest_cache_hit && (
              <span className="text-amber-800">Lượt tải này: bản từ cache tóm tắt (bấm Làm mới để cưỡng bức theo cấu hình).</span>
            )}
          </div>

          <div className="grid grid-cols-2 gap-3 md:grid-cols-5" aria-label="Chỉ số tổng quan digest">
            {[
              { label: 'Chủ đề', value: digest.total_topics, color: 'indigo' },
              { label: 'Bài viết', value: digest.total_articles, color: 'blue' },
              { label: 'Bình luận', value: digest.total_comments, color: 'sky' },
              {
                label: onlyOfficialNews
                  ? '% BL nhãn tiêu cực (model)'
                  : anyOfficialNews
                    ? '% Tín hiệu âm (tổng hợp)'
                    : '% Tiêu cực',
                value: `${Number(digest.overall_negative_ratio ?? 0).toFixed(1)}%`,
                color: Number(digest.overall_negative_ratio ?? 0) >= 30 ? 'rose' : 'emerald',
              },
              { label: 'Trạng thái', value: null, color: 'slate', badge: digest.overall_status },
            ].map((kpi, i) => (
              <div key={i} className="rounded-xl border border-slate-200 bg-white p-4 text-center shadow-sm">
                <p className="mb-1 text-[11px] font-medium uppercase tracking-wider text-slate-500">{kpi.label}</p>
                {kpi.badge ? (
                  <StatusBadge status={kpi.badge} />
                ) : (
                  <p className={`text-xl font-bold ${kpiTextClass(kpi.color)}`}>{kpi.value}</p>
                )}
              </div>
            ))}
          </div>

          <div className="relative rounded-2xl border border-amber-200 bg-gradient-to-br from-amber-50 to-orange-50/50 p-5 shadow-sm sm:p-6">
            <div className="mb-2 flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
              <div className="flex items-center gap-2">
                <Sparkles size={18} className="shrink-0 text-amber-500" />
                <h2 id="heading-brief" className="text-base font-bold text-amber-900">
                  Tóm tắt hôm nay
                </h2>
              </div>
              <button
                type="button"
                onClick={copyBrief}
                className="inline-flex min-h-[44px] items-center gap-1.5 rounded-xl border border-amber-200 bg-white/90 px-3 text-xs font-bold text-amber-950 shadow-sm transition hover:bg-white"
                aria-label="Sao chép tóm tắt: brief và rủi ro/ việc cần làm"
              >
                {copyOk ? <Check size={14} className="text-emerald-600" /> : <Copy size={14} />}
                {copyOk ? 'Đã chép' : 'Sao chép brief'}
              </button>
            </div>
            <p className="mb-3 text-[11px] font-medium leading-relaxed text-slate-500">{briefingSource}</p>
            <p className="whitespace-pre-wrap text-sm leading-relaxed text-slate-700" aria-labelledby="heading-brief">
              {(digest.ai_briefing ?? '').trim() ||
                'Chưa có nội dung brief. Hãy thử Làm mới hoặc kiểm tra kết nối / cấu hình AI trên máy chủ.'}
            </p>
          </div>

          <div
            className="grid min-w-0 grid-cols-1 gap-4 lg:grid-cols-3 lg:[&>*]:min-w-0"
            aria-label="Bản tin theo tình huống"
          >
            <DigestNegativeArticlesSection topics={digest.topics} buildUrl={buildUrl} />
            <DigestPanel
              title="Chủ đề cần tầm ngắm"
              subtitle="Theo trạng thái cảnh báo / theo dõi."
              icon={TrendingUp}
              tone="amber"
              items={(digest.topics || [])
                .filter((topic) => ['alert', 'watch'].includes(topic.status))
                .slice(0, 5)
                .map((topic) =>
                  topic.narrative_profile === 'official_news'
                    ? `${topic.topic_name}: ${Number(topic.negative_ratio ?? 0).toFixed(1)}% BL nhãn ‘tiêu cực’ (model)`
                    : `${topic.topic_name}: ${Number(topic.negative_ratio ?? 0).toFixed(1)}% tiêu cực (bài + BL)`,
                )}
              empty="Chưa có chủ đề tăng rủi ro rõ ràng."
            />
            <DigestPanel
              title="Ưu tiên việc cần làm"
              subtitle="Gợi ý hành động từ quy tắc/ dữ liệu (có thể bổ sung từ mô hình trong brief phía trên)."
              icon={ShieldCheck}
              tone="emerald"
              items={digest.recommendations || []}
              empty="Chưa đủ dữ liệu để khuyến nghị hành động cụ thể."
            />
          </div>

          {digest.key_risks?.length > 0 && (
            <section className="rounded-2xl border border-rose-100 bg-rose-50/50 p-5 shadow-sm" aria-labelledby="heading-risks">
              <div className="mb-3 flex items-center gap-2">
                <AlertTriangle size={16} className="text-rose-500" aria-hidden />
                <h3 id="heading-risks" className="text-sm font-bold text-rose-800">
                  Bối cảnh rủi ro (bổ trợ, không lặp khối công việc phía trên)
                </h3>
              </div>
              <ul className="space-y-2 text-sm text-rose-800">
                {digest.key_risks.map((r, i) => (
                  <li key={i} className="flex items-start gap-2">
                    <ChevronRight size={14} className="mt-0.5 shrink-0" aria-hidden />
                    <span>{r}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}

          <div
            className="flex flex-wrap gap-2 rounded-2xl border border-slate-200 bg-slate-50/80 p-4 text-sm font-bold text-slate-800"
            role="navigation"
            aria-label="Bước kế từ brief"
          >
            <span className="w-full text-xs font-black uppercase tracking-wide text-slate-400">Đi tới màn hình</span>
            <Link
              to={buildUrl('/alerts')}
              className="inline-flex min-h-[44px] min-w-min items-center gap-1 rounded-xl bg-indigo-600 px-3 py-2.5 text-white transition hover:bg-indigo-700"
            >
              Trung tâm cảnh báo
              <ExternalLink size={12} className="opacity-80" aria-hidden />
            </Link>
            <Link
              to={buildUrl('/reports')}
              className="inline-flex min-h-[44px] items-center gap-1 rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-slate-800 transition hover:border-indigo-200"
            >
              Báo cáo điều hành
            </Link>
            <Link
              to={buildUrl('/dashboard')}
              className="inline-flex min-h-[44px] items-center rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-slate-800 transition hover:border-indigo-200"
            >
              Tổng quan số
            </Link>
          </div>

          <div className="rounded-2xl border border-slate-200 bg-white shadow-sm">
            <div className="border-b border-slate-100 p-5">
              <h2 className="text-base font-bold text-slate-900">Chi tiết theo chủ đề</h2>
              <p className="mt-1 text-xs text-slate-500">
                Tiêu đề liên kết tới trang bài trong hệ thống; có thể mở URL gốc khi có.
              </p>
            </div>
            <div className="divide-y divide-slate-100">
              {digest.topics?.map((topic) => (
                <div key={topic.topic_id} className="p-5 transition-colors hover:bg-slate-50/50">
                  <div className="mb-3 flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                    <div className="flex min-w-0 flex-wrap items-center gap-2 sm:gap-3">
                      <Link
                        to={buildUrl(`/topics/${topic.topic_id}/news`, { topicId: topic.topic_id })}
                        className="text-sm font-bold text-indigo-800 underline decoration-indigo-200 underline-offset-2 hover:text-indigo-950"
                      >
                        {topic.topic_name}
                      </Link>
                      <StatusBadge status={topic.status} />
                    </div>
                    <div className="flex items-center justify-between gap-4 sm:justify-end">
                      <div className="flex items-center gap-4 text-xs text-slate-500">
                        <span className="flex items-center gap-1">
                          <FileText size={12} />
                          {topic.total_articles} bài
                        </span>
                        <span className="flex items-center gap-1">
                          <MessageSquare size={12} />
                          {topic.total_comments} BL
                        </span>
                      </div>
                      <Link
                        to={buildUrl(`/topics/${topic.topic_id}/news`, { topicId: topic.topic_id })}
                        className="inline-flex min-h-[40px] shrink-0 items-center text-xs font-bold text-indigo-600 hover:underline"
                      >
                        Xem chủ đề →
                      </Link>
                    </div>
                  </div>
                  <SentimentMiniBar
                    positive={topic.positive_count}
                    neutral={topic.neutral_count}
                    negative={topic.negative_count}
                    total={
                      topic.narrative_profile === 'official_news' ? topic.total_comments : topic.total_articles
                    }
                    narrativeProfile={topic.narrative_profile}
                  />
                  {topic.top_articles?.length > 0 && (
                    <div className="mt-3 space-y-1.5" role="list" aria-label="Bài nổi bật">
                      {topic.top_articles.map((a, i) => (
                        <div
                          key={a.article_id ?? `${topic.topic_id}-${i}`}
                          className="flex min-w-0 items-center gap-2 text-xs text-slate-600"
                          role="listitem"
                        >
                          <span
                            className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                              a.sentiment === 'negative' ? 'bg-rose-400' : a.sentiment === 'positive' ? 'bg-emerald-400' : 'bg-amber-400'
                            }`}
                            aria-hidden
                          />
                          <span className="min-w-0 flex-1 truncate" title={a.title}>
                            {a.article_id != null ? (
                              <Link
                                to={buildUrl(`/news-monitor/articles/${a.article_id}`)}
                                className="font-medium text-indigo-700 hover:underline"
                              >
                                {a.title}
                              </Link>
                            ) : (
                              a.title
                            )}
                          </span>
                          {formatDigestSourceLabel(a.source, '') !== '—' && (
                            <span className="max-w-[9rem] shrink truncate text-slate-400" title={a.source || undefined}>
                              · {formatDigestSourceLabel(a.source, '')}
                            </span>
                          )}
                          {a.source_url ? (
                            <a
                              href={a.source_url}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="shrink-0 text-slate-400 hover:text-indigo-600"
                              title="Mở bài gốc"
                              aria-label="Mở bài gốc"
                            >
                              <ExternalLink size={12} />
                            </a>
                          ) : null}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              ))}
              {(!digest.topics || digest.topics.length === 0) && (
                <div className="py-12 text-center text-sm text-slate-400">Chưa có dữ liệu giám sát trong khoảng thời gian này.</div>
              )}
            </div>
          </div>

          <PilotCallout
            className="pt-1"
            message="Bản pilot B2B: brief dựa trên bài/ chủ đề đã cấu hình trong tài khoản; không thêm nguồn ngoài phạm vi bạn cấp."
          />
        </div>
      )}
    </div>
  )
}
