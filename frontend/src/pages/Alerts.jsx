import { useState, useEffect, useMemo, useCallback, useRef } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import {
  getHeatAlertInsight,
  getActiveAlerts,
  getAlertAdvice,
  getPageMonitorAlertAdvice,
  dismissActiveAlert,
  getApiErrorMessage,
  getNotifications,
  getUnreadNotificationCount,
  markNotificationRead,
  markAllNotificationsRead,
  postEvaluateAlertsNow,
} from '../services/api'
import { useCommandCenter } from '../contexts/CommandCenterContext'
import { PageHeader, PeriodSelect, JourneyLinks, ErrorBanner } from '../components/product/ProductPrimitives'
import Modal from '../components/Modal'
import {
  Shield,
  AlertTriangle,
  Clock,
  Zap,
  Loader2,
  Bell,
  ShieldCheck,
  Filter,
  ExternalLink,
  RefreshCw,
  Copy,
  Check,
  Inbox,
  Sparkles,
  Trash2,
  Newspaper,
  Tv,
  BarChart3,
  ListChecks,
  Lightbulb,
  Share2,
  ChevronRight,
} from 'lucide-react'

/** Thứ tự ưu tiên hiển thị (mặc định): nghiêm trọng → thấp. */
const SEVERITY_ORDER = { critical: 0, high: 1, medium: 2, low: 3 }

function clamp01(n) {
  const x = Number(n)
  if (!Number.isFinite(x)) return 0
  return Math.min(100, Math.max(0, x))
}

/** Thanh chỉ báo tỉ lệ tiêu cực (0–100%) — nhìn nhanh mức “nóng”. */
function NegativityMeter({ pct }) {
  const w = clamp01(pct)
  const hue =
    w >= 70 ? 'from-rose-500 to-rose-600' : w >= 45 ? 'from-amber-400 to-orange-500' : 'from-sky-400 to-indigo-500'
  return (
    <div className="space-y-1.5">
      <div className="flex items-baseline justify-between gap-2 text-[11px] text-slate-500">
        <span className="font-medium text-slate-600">Độ tiêu cực trong mẫu</span>
        <span className="tabular-nums font-bold text-slate-900">{w.toFixed(1)}%</span>
      </div>
      <div
        className="h-2.5 overflow-hidden rounded-full bg-slate-100 ring-1 ring-inset ring-slate-200/80"
        role="progressbar"
        aria-valuenow={Math.round(w)}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-label={`Tỉ lệ tiêu cực ${w.toFixed(1)} phần trăm`}
      >
        <div
          className={`h-full rounded-full bg-gradient-to-r ${hue} motion-reduce:transition-none transition-[width] duration-500 ease-out`}
          style={{ width: `${w}%` }}
        />
      </div>
    </div>
  )
}

/** Phân bổ mức độ để một thanh stacked ngắn. */
function countSeverityBuckets(alerts, normalizeSeverity) {
  let urgent = 0
  let follow = 0
  let calm = 0
  for (const a of alerts) {
    const n = normalizeSeverity(a.severity)
    if (n === 'high' || n === 'critical') urgent += 1
    else if (n === 'medium') follow += 1
    else calm += 1
  }
  const total = Math.max(1, urgent + follow + calm)
  return { urgent, follow, calm, total }
}

/** Chip nguồn + nhãn đọc nhanh. */
function AlertSourceRibbon({ alert }) {
  const st = alert.source_type === 'page_monitor' ? 'page_monitor' : 'topic'
  const sub = String(alert.heat_source_subtype || '')
  const yt = sub.includes('youtube')
  const news = sub.includes('news')
  let Icon = Share2
  let tone = 'bg-violet-50 text-violet-800 ring-violet-200'
  let labelShort = humanizeSubtype(alert.heat_source_subtype) || 'Nguồn'
  if (st === 'topic') {
    Icon = Newspaper
    tone = 'bg-sky-50 text-sky-900 ring-sky-200'
    labelShort = humanizeSubtype(alert.heat_source_subtype) || 'Báo / chủ đề'
  } else if (yt) {
    Icon = Tv
    tone = 'bg-red-50 text-red-800 ring-red-200'
    labelShort = 'YouTube / video'
  } else if (news) {
    Icon = Newspaper
  }
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <span
        className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-semibold ring-1 ring-inset ${tone}`}
      >
        <Icon size={12} aria-hidden />
        {labelShort}
      </span>
      <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-medium text-slate-600 ring-1 ring-inset ring-slate-200/80">
        Quy tắc · {alert.alert_type || '—'}
      </span>
    </div>
  )
}

/** 3 bước gợi ý trong thẻ (chủ đề không có comment post). */
function TopicQuickPath({ alert, buildUrl, days }) {
  const topicId = alert.topic_id
  const newsTo = topicId ? buildUrl(`/topics/${topicId}/news`, { topicId }) : buildUrl('/topics')
  const digestTo = buildUrl('/digest')
  const dashTo = buildUrl('/dashboard')
  return (
    <div className="rounded-xl bg-gradient-to-br from-sky-50/90 to-white p-3 ring-1 ring-sky-100">
      <p className="flex items-center gap-1.5 text-[11px] font-semibold text-sky-950">
        <ListChecks size={14} className="text-sky-600" aria-hidden />
        Lộ trình 3 bước cho chủ đề báo ({days} ngày đang xem)
      </p>
      <ol className="mt-2.5 space-y-2 text-[11px] text-slate-700">
        <li className="flex gap-2 rounded-lg bg-white/90 p-2 ring-1 ring-slate-100">
          <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-sky-600 text-[10px] font-bold text-white">1</span>
          <div className="min-w-0">
            <span className="font-semibold text-slate-900">Đọc bài và bình luận crawl</span>
            <Link
              to={newsTo}
              className="mt-1 flex items-center gap-0.5 text-indigo-600 hover:underline"
            >
              Mở luồng tin chủ đề <ChevronRight size={14} aria-hidden />
            </Link>
          </div>
        </li>
        <li className="flex gap-2 rounded-lg bg-white/90 p-2 ring-1 ring-slate-100">
          <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-slate-700 text-[10px] font-bold text-white">2</span>
          <div className="min-w-0">
            <span className="font-semibold text-slate-900">Xu hướng & Brief tổng hợp</span>
            <div className="mt-1 flex flex-wrap gap-2">
              <Link to={digestTo} className="inline-flex items-center gap-0.5 text-indigo-600 hover:underline">
                Brief <ChevronRight size={14} aria-hidden />
              </Link>
              <span className="text-slate-300">|</span>
              <Link to={dashTo} className="inline-flex items-center gap-0.5 text-indigo-600 hover:underline">
                Dashboard <ChevronRight size={14} aria-hidden />
              </Link>
            </div>
          </div>
        </li>
        <li className="flex gap-2 rounded-lg bg-white/90 p-2 ring-1 ring-emerald-100">
          <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-emerald-600 text-[10px] font-bold text-white">3</span>
          <div className="min-w-0">
            <span className="flex items-center gap-1 font-semibold text-slate-900">
              <Lightbulb size={13} className="text-amber-500" aria-hidden />
              Kịch bản AI theo chỉ báo ngưỡng
            </span>
            <p className="mt-0.5 text-slate-600">Nút ngay bên dưới — gợi ý có cấu trúc, không phải kết luận khủng hoảng.</p>
          </div>
        </li>
      </ol>
    </div>
  )
}

/** Hàng chỉ báo đầu trang: chia bậc và nguồn. */
function HotAlertsBriefingStrip({ alerts, days, normalizeSeverity }) {
  if (!alerts.length) return null
  const { urgent, follow, calm, total } = countSeverityBuckets(alerts, normalizeSeverity)
  const topicCt = alerts.filter((a) => (a.source_type || '') !== 'page_monitor').length
  const monCt = alerts.filter((a) => a.source_type === 'page_monitor').length
  const broken = alerts.filter(
    (a) => a.source_type === 'page_monitor' && !(a.page_id ?? a.source_id),
  ).length
  const uPct = Math.round((urgent / total) * 1000) / 10
  const fPct = Math.round((follow / total) * 1000) / 10
  const cPct = Math.round((calm / total) * 1000) / 10
  return (
    <section
      aria-label="Tóm tắt cảnh báo nhanh"
      className="overflow-hidden rounded-2xl border border-indigo-200/80 bg-gradient-to-br from-indigo-50 via-white to-slate-50 p-4 shadow-sm"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <BarChart3 className="hidden h-9 w-9 shrink-0 text-indigo-300 sm:block" aria-hidden />
        <div className="min-w-0 flex-1">
          <p className="text-[10px] font-semibold uppercase tracking-wider text-indigo-600">Cửa sổ đang xem · {days} ngày</p>
          <p className="mt-1 text-lg font-semibold leading-snug text-slate-900">
            <span className="text-indigo-700">{alerts.length}</span> điểm nóng
            {topicCt ? (
              <>
                {' '}
                · <span className="font-bold text-slate-800">{topicCt}</span> chủ đề/báo
              </>
            ) : null}
            {monCt ? (
              <>
                {' '}
                · <span className="font-bold text-slate-800">{monCt}</span> giám sát MXH
              </>
            ) : null}
          </p>
          <p className="mt-1 max-w-xl text-xs leading-relaxed text-slate-600">
            Ưu tiên: <strong className="text-rose-600">{urgent}</strong> cao ·{' '}
            <strong className="text-amber-700">{follow}</strong> trung bình ·{' '}
            <strong className="text-sky-700">{calm}</strong> thấp.
            Mở từng thẻ phía dưới để xem chỉ báo % mẫu, liên kết nguồn và AI hỗ trợ.
          </p>
        </div>
        <div className="flex shrink-0 flex-col items-end gap-1.5 text-right">
          <div className="inline-flex flex-wrap justify-end gap-1.5">
            <span className="rounded-full bg-rose-100 px-2.5 py-1 text-[10px] font-bold text-rose-800 ring-1 ring-rose-200">
              Ưu tiên {urgent}
            </span>
            <span className="rounded-full bg-amber-50 px-2.5 py-1 text-[10px] font-bold text-amber-800 ring-1 ring-amber-200">
              Theo dõi {follow}
            </span>
          </div>
          {broken > 0 && (
            <p className="max-w-[14rem] text-[10px] font-medium leading-snug text-amber-800">
              {broken} thẻ MXH chưa gắn page — vào Giám sát để ghép đúng nguồn.
            </p>
          )}
        </div>
      </div>
      <div className="mt-3 space-y-1">
        <p className="text-[10px] font-medium uppercase tracking-wide text-slate-400">Tổng hợp mức độ trong danh sách</p>
        <div className="flex h-3 overflow-hidden rounded-full bg-slate-200/90 ring-1 ring-inset ring-slate-300/60">
          {urgent > 0 && (
            <div className="bg-rose-500" style={{ width: `${uPct}%` }} title={`Cao · ${urgent}`} />
          )}
          {follow > 0 && (
            <div className="bg-amber-400" style={{ width: `${fPct}%` }} title={`Trung bình · ${follow}`} />
          )}
          {calm > 0 && (
            <div className="bg-sky-500" style={{ width: `${cPct}%` }} title={`Thấp · ${calm}`} />
          )}
        </div>
        <div className="flex flex-wrap gap-3 text-[10px] text-slate-500">
          <span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-rose-500" /> Ưu tiên (~{uPct}%)</span>
          <span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-amber-400" /> Theo dõi (~{fPct}%)</span>
          <span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-sky-500" /> Thấp (~{cPct}%)</span>
        </div>
      </div>
    </section>
  )
}

/**
 * Trạng thái "Mới / Đang theo dõi" trên thẻ là heuristic FE từ severity
 * (API /active chưa trả is_read hay status) — nối BE sau khi có field thật.
 */
function statusFromSeverityHeuristic(sevNorm) {
  if (sevNorm === 'critical' || sevNorm === 'high') return { key: 'new', label: 'Mới' }
  return { key: 'watching', label: 'Đang theo dõi' }
}

function formatAlertTime(iso) {
  if (iso == null || iso === '') return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return '—'
  return d.toLocaleString('vi-VN')
}

/** @param {Record<string, unknown> | null | undefined} a */
function advisoryToPlain(a) {
  if (!a || typeof a.situation_summary !== 'string') return ''
  const lines = [`Tóm tắt\n${a.situation_summary.trim()}`, '']
  const drivers = Array.isArray(a.likely_drivers) ? a.likely_drivers : []
  const actions = Array.isArray(a.recommended_actions) ? a.recommended_actions : []
  if (drivers.length) {
    lines.push('Gợi ý động lực / nguyên nhân')
    drivers.forEach((d) => lines.push(`- ${String(d)}`))
    lines.push('')
  }
  if (actions.length) {
    lines.push('Hành động đề xuất')
    actions.forEach((x, i) => lines.push(`${i + 1}. ${String(x)}`))
    lines.push('')
  }
  if (typeof a.press_or_public_statement === 'string' && a.press_or_public_statement.trim()) {
    lines.push(`Thông điệp công khai (điều kiện)\n${a.press_or_public_statement.trim()}`, '')
  }
  if (typeof a.risk_disclaimer === 'string' && a.risk_disclaimer.trim()) {
    lines.push(`Lưu ý giới hạn\n${a.risk_disclaimer.trim()}`)
  }
  return lines.join('\n').trim()
}

/** @param {Record<string, unknown> | null | undefined} a */
function advisoryToMarkdown(a) {
  if (!a || typeof a.situation_summary !== 'string') return ''
  const parts = [`## Tóm tắt tình huống\n\n${a.situation_summary.trim()}`, '']
  const drivers = Array.isArray(a.likely_drivers) ? a.likely_drivers : []
  const actions = Array.isArray(a.recommended_actions) ? a.recommended_actions : []
  if (drivers.length) {
    parts.push('## Nguyên nhân / động lực có thể\n')
    drivers.forEach((d) => parts.push(`- ${String(d)}`))
    parts.push('')
  }
  if (actions.length) {
    parts.push('## Hành động đề xuất\n')
    actions.forEach((x, i) => parts.push(`${i + 1}. ${String(x)}`))
    parts.push('')
  }
  if (typeof a.press_or_public_statement === 'string' && a.press_or_public_statement.trim()) {
    parts.push(`## Thông điệp công khai (chỉ khi đạt điều kiện)\n\n${a.press_or_public_statement.trim()}`, '')
  }
  if (typeof a.risk_disclaimer === 'string' && a.risk_disclaimer.trim()) {
    parts.push(`### Lưu ý giới hạn\n\n${a.risk_disclaimer.trim()}`)
  }
  return parts.join('\n').trim()
}

function humanizeSubtype(sub) {
  const m = {
    youtube_video: 'YouTube · video',
    youtube_channel: 'YouTube · kênh',
    page_monitor_post: 'MXH · bài viết',
    social_monitor: 'MXH · nguồn',
    news_topic: 'Báo · chủ đề',
    news_topic_article_fallback: 'Báo · tin (thiếu BL)',
    news_comments: 'Báo · bình luận',
  }
  return m[String(sub)] || ''
}

function alertLinkTarget(alert, buildUrl) {
  if (alert.source_type === 'page_monitor') {
    const pid = alert.page_id ?? alert.source_id
    const pst = alert.post_id
    if (pid && pst) {
      return { to: buildUrl(`/monitor/${pid}/posts/${pst}`), label: 'Chi tiết video/bài', kind: 'post' }
    }
    if (pid) {
      return { to: buildUrl(`/monitor/${pid}`), label: 'Mở giám sát', kind: 'page' }
    }
    return { to: buildUrl('/monitor'), label: 'Danh sách nguồn', kind: 'list' }
  }
  if (alert.topic_id) {
    return { to: buildUrl(`/topics/${alert.topic_id}/news`, { topicId: alert.topic_id }), label: 'Mở nguồn', kind: 'topic' }
  }
  return { to: buildUrl('/topics'), label: 'Danh sách chủ đề', kind: 'topics' }
}

function canRequestAdvice(alert) {
  if (alert.source_type === 'page_monitor') {
    return Boolean(alert.page_id ?? alert.source_id)
  }
  return Boolean(alert.topic_id)
}

function canDismissAlert(alert) {
  if (alert.source_type === 'page_monitor') return Boolean(alert.alert_record_id)
  return Boolean(alert.topic_id)
}

function heatInsightGenerationLabel(gs, { cached, stale }) {
  if (gs === 'fresh_cache') return cached ? 'Đã cache · còn hạn' : 'Đã cache'
  if (gs === 'stale_cache') return stale ? 'Đã cache · nên làm mới' : 'Đã cache'
  if (gs === 'heuristic_live') return 'Heuristic (AI không đầy đủ)'
  if (gs === 'live') return 'Vừa tạo'
  return '—'
}

function OperationalHeatInsightBlock({ alert, days, buildUrl }) {
  const openedOnce = useRef(false)
  const [loading, setLoading] = useState(false)
  const [insight, setInsight] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    openedOnce.current = false
    setInsight(null)
    setError('')
  }, [alert.post_id, days, alert.alert_record_id])

  const loadInsight = async (refresh) => {
    if (!alert.post_id) return
    setLoading(true)
    setError('')
    try {
      const res = await getHeatAlertInsight({
        post_id: alert.post_id,
        window_days: days,
        refresh: refresh ? true : undefined,
        alert_record_id: alert.alert_record_id || undefined,
      })
      setInsight(res)
      const text = typeof res.main_hypothesis === 'string' ? res.main_hypothesis.trim() : ''
      if ((res.status === 'error' || !text) && res.status !== 'insufficient_data') {
        setError(res.error_detail || 'Không có bản phân tích chi tiết ngay.')
      }
    } catch (e) {
      setInsight(null)
      setError(getApiErrorMessage(e, 'Không thể tải phân tích vận hành.'))
    } finally {
      setLoading(false)
    }
  }

  if (alert.source_type !== 'page_monitor') {
    return <TopicQuickPath alert={alert} buildUrl={buildUrl} days={days} />
  }

  if (!alert.post_id) {
    return (
      <div className="rounded-xl border border-amber-200 bg-gradient-to-br from-amber-50 to-white p-3 text-[11px] text-amber-950 ring-1 ring-amber-100">
        <p className="font-semibold text-amber-900">Phân tích theo comment (MXH/YT)</p>
        <p className="mt-1 leading-relaxed text-amber-950/85">
          Thẻ này chưa gắn được <strong>một video/bài</strong> trong giám sát — hệ thống không thống kê mẫu bình luận theo bài được. Hãy kiểm tra job crawl hoặc chọn đúng nguồn trong Giám sát.
        </p>
        <Link
          to={buildUrl('/monitor')}
          className="mt-2 inline-flex items-center gap-0.5 font-semibold text-indigo-700 hover:underline"
        >
          Đến Giám sát MXH <ChevronRight size={14} aria-hidden />
        </Link>
      </div>
    )
  }

  return (
    <div className="space-y-2 rounded-xl border border-indigo-100 bg-gradient-to-b from-white to-indigo-50/40 px-3 py-3 text-[11px] text-slate-700 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="inline-flex items-center gap-1.5 font-semibold text-indigo-900">
          <Sparkles size={14} aria-hidden /> Phân tích vận hành (AI)
        </p>
        {insight && (
          <span className="rounded-full border border-indigo-200 bg-indigo-50 px-2 py-0.5 text-[10px] font-black uppercase tracking-wide text-indigo-800">
            {heatInsightGenerationLabel(insight.generation_state, {
              cached: insight.cached,
              stale: insight.stale,
            })}
          </span>
        )}
      </div>

      <details
        className="rounded-lg border border-slate-100 bg-slate-50/80"
        onToggle={(e) => {
          if (!e.currentTarget.open) return
          if (openedOnce.current) return
          openedOnce.current = true
          loadInsight(false)
        }}
      >
        <summary className="cursor-pointer list-none px-2 py-2 font-bold text-slate-800 [&::-webkit-details-marker]:hidden">
          Mở nội dung chẩn đoán có căn cứ
        </summary>
        <div className="space-y-3 border-t border-slate-100 px-2 py-3 text-slate-700">
          {loading && (
            <div className="flex items-center gap-2 text-slate-500" aria-live="polite">
              <Loader2 size={14} className="motion-reduce:animate-none animate-spin text-indigo-500" aria-hidden /> Đang tạo
              hoặc tải từ cache…
            </div>
          )}
          {!!error && !loading && (
            <p className="rounded-lg border border-rose-200 bg-rose-50 p-2 text-[11px] font-semibold text-rose-900" role="alert">
              {error}
            </p>
          )}

          {(insight?.status === 'ok' || insight?.status === 'insufficient_data') && insight?.confidence && (
            <p className="text-[10px] font-bold uppercase tracking-wide text-slate-400">
              Độ tin cậy đánh giá: <span className="text-slate-700">{insight.confidence}</span>
              {insight.sample_note && <span className="mx-1">·</span>}
              <span className="font-semibold lowercase text-slate-600">{insight.sample_note}</span>
            </p>
          )}
          {(insight?.status === 'ok' || insight?.status === 'insufficient_data') &&
            typeof insight?.main_hypothesis === 'string' &&
            insight.main_hypothesis.trim() && (
              <section>
                <h4 className="text-[10px] font-black uppercase tracking-wide text-slate-400">
                  {insight.status === 'insufficient_data' ? 'Bối cảnh dữ liệu' : 'Giả thuyết có điều kiện'}
                </h4>
                <p
                  className={
                    insight.status === 'insufficient_data'
                      ? 'mt-1 font-semibold leading-snug text-amber-900'
                      : 'mt-1 leading-relaxed text-slate-800'
                  }
                >
                  {insight.main_hypothesis}
                </p>
              </section>
            )}
          {insight?.status === 'ok' &&
            !!insight?.evidence_themes?.length && (
              <section>
                <h4 className="text-[10px] font-black uppercase tracking-wide text-slate-400">Chủ đề lặp lại trong mẫu</h4>
                <ul className="mt-1 space-y-2">
                  {insight.evidence_themes.map((t, idx) => (
                    <li key={`${idx}-${t.theme}`} className="rounded-lg border border-rose-100 bg-rose-50/70 p-2">
                      <p className="font-bold text-rose-900">{t.theme}</p>
                      {t.approx_freq_label ? <p className="text-[10px] text-rose-800/90">{t.approx_freq_label}</p> : null}
                      {(t.snippets || []).length > 0 && (
                        <ul className="mt-1 space-y-0.5 text-[10px] text-slate-700">
                          {t.snippets.map((s, j) => (
                            <li key={j}>“{s}”</li>
                          ))}
                        </ul>
                      )}
                    </li>
                  ))}
                </ul>
              </section>
            )}
          {(insight?.status === 'ok' || insight?.status === 'insufficient_data') && (
            <section>
              <h4 className="text-[10px] font-black uppercase tracking-wide text-slate-400">Điểm được khen / trung lập có giá trị</h4>
              {insight.positives_gap_reason ? (
                <p className="mt-1 text-slate-600">{insight.positives_gap_reason}</p>
              ) : null}
              {!!insight?.positives?.length && (
                <ul className="mt-1 space-y-2">
                  {insight.positives.map((t, idx) => (
                    <li key={`p-${idx}-${t.theme}`} className="rounded-lg border border-emerald-100 bg-emerald-50/70 p-2">
                      <p className="font-bold text-emerald-900">{t.theme}</p>
                      {t.approx_freq_label ? <p className="text-[10px] text-emerald-800/90">{t.approx_freq_label}</p> : null}
                      {(t.snippets || []).length > 0 && (
                        <ul className="mt-1 space-y-0.5 text-[10px] text-slate-700">
                          {t.snippets.map((s, j) => (
                            <li key={j}>“{s}”</li>
                          ))}
                        </ul>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )}
          {insight?.status === 'ok' && !!insight?.next_steps?.length && (
            <section>
              <h4 className="text-[10px] font-black uppercase tracking-wide text-slate-400">Nên làm tiếp (gợi ý có thứ tự)</h4>
              <ol className="mt-1 list-decimal space-y-1 pl-4">
                {insight.next_steps.map((step, idx) => (
                  <li key={idx}>{step}</li>
                ))}
              </ol>
            </section>
          )}
          {(insight || loading) && (
            <p className="border-t border-slate-100 pt-2 text-[10px] leading-relaxed text-slate-400">
              {insight?.disclaimer}{' '}
              Trích đoạn đã được rút ngắn và ẩn danh tối đa; không tái đăng định danh người bình luận.
            </p>
          )}

          <button
            type="button"
            disabled={loading}
            onClick={() => loadInsight(true)}
            className="inline-flex min-h-[40px] w-full items-center justify-center gap-2 rounded-xl border border-indigo-200 bg-indigo-50 px-3 py-2 font-bold text-indigo-900 hover:bg-indigo-100 disabled:opacity-50"
          >
            <RefreshCw size={14} className={loading ? 'motion-reduce:animate-none animate-spin' : ''} aria-hidden />
            Làm mới phân tích
          </button>
        </div>
      </details>
    </div>
  )
}

export default function Alerts() {
  const { days, setDays, buildUrl } = useCommandCenter()
  const [searchParams, setSearchParams] = useSearchParams()
  const activeTab = searchParams.get('tab') === 'notifications' ? 'notifications' : 'alerts'

  const setTab = (t) => {
    setSearchParams(
      (prev) => {
        const p = new URLSearchParams(prev)
        if (t === 'notifications') p.set('tab', 'notifications')
        else p.delete('tab')
        return p
      },
      { replace: true },
    )
  }

  const [alerts, setAlerts] = useState([])
  const [listLoading, setListLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [lastListFetchAt, setLastListFetchAt] = useState(null)
  const [error, setError] = useState('')

  const [adviceModalOpen, setAdviceModalOpen] = useState(false)
  const [adviceLoading, setAdviceLoading] = useState(false)
  const [adviceTopicName, setAdviceTopicName] = useState('')
  const [advisoryPlan, setAdvisoryPlan] = useState(null)
  const [advisorySource, setAdvisorySource] = useState(null)
  const [copyFormat, setCopyFormat] = useState('plain')
  const [adviceError, setAdviceError] = useState('')
  const [adviceCopyOk, setAdviceCopyOk] = useState(false)

  const [severityFilter, setSeverityFilter] = useState('all')
  const [sourceFilter, setSourceFilter] = useState('all')
  const [statusFilter, setStatusFilter] = useState('all')
  const [urgentOnly, setUrgentOnly] = useState(false)
  const [evaluateBusy, setEvaluateBusy] = useState(false)

  const [notifs, setNotifs] = useState([])
  const [notifLoading, setNotifLoading] = useState(false)
  const [unreadNotif, setUnreadNotif] = useState(0)
  const [dismissingCardKey, setDismissingCardKey] = useState(null)
  const lastAdviceAlertRef = useRef(null)

  const fetchAlerts = useCallback(
    async (isManualRefresh, silent = false) => {
      if (!silent) {
        if (isManualRefresh) {
          setRefreshing(true)
        } else {
          setListLoading(true)
        }
      }
      setError('')
      try {
        const data = await getActiveAlerts({ days })
        setAlerts(Array.isArray(data) ? data : [])
        setLastListFetchAt(new Date().toISOString())
      } catch (err) {
        if (!silent) {
          setError(getApiErrorMessage(err, 'Không thể tải dữ liệu cảnh báo'))
        }
      } finally {
        if (!silent) {
          setListLoading(false)
          setRefreshing(false)
        }
      }
    },
    [days],
  )

  useEffect(() => {
    if (activeTab !== 'alerts') return
    fetchAlerts(false)
  }, [days, activeTab, fetchAlerts])

  useEffect(() => {
    if (activeTab !== 'alerts') return
    const t = setInterval(() => {
      fetchAlerts(false, true)
    }, 90_000)
    return () => clearInterval(t)
  }, [activeTab, fetchAlerts])

  const loadNotifications = useCallback(async () => {
    setNotifLoading(true)
    try {
      const [list, u] = await Promise.all([
        getNotifications({ limit: 50, unread_only: false }),
        getUnreadNotificationCount().catch(() => ({ count: 0 })),
      ])
      setNotifs(list || [])
      setUnreadNotif(u?.count ?? 0)
    } catch {
      setNotifs([])
    } finally {
      setNotifLoading(false)
    }
  }, [])

  useEffect(() => {
    if (activeTab === 'notifications') {
      loadNotifications()
    }
  }, [activeTab, loadNotifications])

  useEffect(() => {
    getUnreadNotificationCount()
      .then((d) => setUnreadNotif(d?.count ?? 0))
      .catch(() => {})
  }, [])

  const handleEvaluateAlertsNow = async () => {
    setEvaluateBusy(true)
    try {
      await postEvaluateAlertsNow()
      await fetchAlerts(true)
      await loadNotifications()
      const uc = await getUnreadNotificationCount().catch(() => ({ count: 0 }))
      setUnreadNotif(uc?.count ?? 0)
    } catch (err) {
      setError(getApiErrorMessage(err, 'Không chạy được đánh giá cảnh báo chủ đề.'))
    } finally {
      setEvaluateBusy(false)
    }
  }

  const onMarkNotifRead = async (id) => {
    try {
      await markNotificationRead(id)
      setNotifs((prev) => prev.map((n) => (n.id === id ? { ...n, is_read: true } : n)))
      setUnreadNotif((c) => Math.max(0, c - 1))
    } catch { /* ignore */ }
  }

  const onMarkAllNotifs = async () => {
    try {
      await markAllNotificationsRead()
      setNotifs((prev) => prev.map((n) => ({ ...n, is_read: true })))
      setUnreadNotif(0)
    } catch { /* ignore */ }
  }

  const severityConfig = {
    'cao': { bg: 'bg-rose-50', border: 'border-rose-200', text: 'text-rose-700', label: 'Cao', icon: AlertTriangle, accent: 'rose' },
    'high': { bg: 'bg-rose-50', border: 'border-rose-200', text: 'text-rose-700', label: 'Cao', icon: AlertTriangle, accent: 'rose' },
    'critical': { bg: 'bg-rose-50', border: 'border-rose-200', text: 'text-rose-700', label: 'Nghiêm trọng', icon: AlertTriangle, accent: 'rose' },
    'trung bình': { bg: 'bg-amber-50', border: 'border-amber-200', text: 'text-amber-700', label: 'Trung bình', icon: Bell, accent: 'amber' },
    'medium': { bg: 'bg-amber-50', border: 'border-amber-200', text: 'text-amber-700', label: 'Trung bình', icon: Bell, accent: 'amber' },
    'thấp': { bg: 'bg-blue-50', border: 'border-blue-200', text: 'text-blue-700', label: 'Thấp', icon: Shield, accent: 'blue' },
    'low': { bg: 'bg-blue-50', border: 'border-blue-200', text: 'text-blue-700', label: 'Thấp', icon: Shield, accent: 'blue' },
  }

  const normalizeSeverity = (severity) => {
    const raw = (severity || 'low').toString().toLowerCase()
    if (raw === 'cao') return 'high'
    if (raw === 'trung bình' || raw === 'trung binh' || raw === 'warning') return 'medium'
    if (raw === 'thấp' || raw === 'thap' || raw === 'info') return 'low'
    return raw
  }
  const getSeverity = (severity) => severityConfig[normalizeSeverity(severity)] || severityConfig.low

  const sourceOptions = useMemo(
    () => Array.from(new Set(alerts.map((a) => a.source_type || 'topic').filter(Boolean))),
    [alerts],
  )

  const sortedAlerts = useMemo(() => {
    return [...alerts].sort((a, b) => {
      const na = normalizeSeverity(a.severity)
      const nb = normalizeSeverity(b.severity)
      const oa = SEVERITY_ORDER[na] ?? 4
      const ob = SEVERITY_ORDER[nb] ?? 4
      if (oa !== ob) return oa - ob
      return new Date(b.created_at || 0) - new Date(a.created_at || 0)
    })
  }, [alerts])

  const filteredAlerts = useMemo(() => {
    return sortedAlerts.filter((alert) => {
      const sev = normalizeSeverity(alert.severity)
      if (urgentOnly && sev !== 'high' && sev !== 'critical') return false
      const src = alert.source_type || 'topic'
      const st = statusFromSeverityHeuristic(sev)
      if (severityFilter !== 'all' && sev !== severityFilter) return false
      if (sourceFilter !== 'all' && src !== sourceFilter) return false
      if (statusFilter !== 'all' && st.key !== statusFilter) return false
      return true
    })
  }, [sortedAlerts, severityFilter, sourceFilter, statusFilter, urgentOnly])

  const criticalCount = useMemo(
    () => alerts.filter((a) => ['critical', 'high'].includes(normalizeSeverity(a.severity))).length,
    [alerts],
  )
  const mediumCount = useMemo(
    () => alerts.filter((a) => normalizeSeverity(a.severity) === 'medium').length,
    [alerts],
  )

  const filtersActive =
    severityFilter !== 'all' || sourceFilter !== 'all' || statusFilter !== 'all' || urgentOnly

  const clearFilters = () => {
    setSeverityFilter('all')
    setSourceFilter('all')
    setStatusFilter('all')
    setUrgentOnly(false)
  }

  const copyAdvice = async () => {
    const text =
      copyFormat === 'markdown' ? advisoryToMarkdown(advisoryPlan) : advisoryToPlain(advisoryPlan)
    if (!text?.trim()) return
    try {
      await navigator.clipboard.writeText(text)
      setAdviceCopyOk(true)
      setTimeout(() => setAdviceCopyOk(false), 2000)
    } catch {
      setAdviceCopyOk(false)
    }
  }

  const handleDismissAlert = async (alert, cardKey) => {
    if (!canDismissAlert(alert)) return
    const lines = [
      'Ẩn cảnh báo khỏi danh sách hiện tại?',
      '',
      alert.source_type === 'page_monitor'
        ? 'Cảnh báo giám sát MXH/YouTube sẽ được đánh dấu đã xử lý (không còn trong danh sách mở).'
        : `Cảnh báo chủ đề sẽ ẩn trong ${days} ngày (bằng số ngày bạn đang chọn trên trang).`,
    ]
    if (!window.confirm(lines.join('\n'))) return
    setDismissingCardKey(cardKey)
    setError('')
    try {
      if (alert.source_type === 'page_monitor') {
        await dismissActiveAlert({
          source_type: 'page_monitor',
          alert_record_id: alert.alert_record_id,
          window_days: days,
        })
      } else {
        await dismissActiveAlert({
          source_type: 'topic',
          topic_id: alert.topic_id,
          heat_source_subtype: alert.heat_source_subtype || 'news_topic',
          alert_type: alert.alert_type,
          window_days: days,
        })
      }
      await fetchAlerts(false)
    } catch (err) {
      setError(getApiErrorMessage(err, 'Không thể ẩn cảnh báo. Thử lại sau.'))
    } finally {
      setDismissingCardKey(null)
    }
  }

  const runAdviceForAlert = async (alert, { openModal = true } = {}) => {
    if (!canRequestAdvice(alert)) return
    lastAdviceAlertRef.current = alert
    if (openModal) {
      setAdviceTopicName(alert.source_name || alert.topic_name || alert.page_name || 'Nguồn cảnh báo')
      setAdviceModalOpen(true)
    }
    setAdviceLoading(true)
    setAdvisoryPlan(null)
    setAdvisorySource(null)
    setCopyFormat('plain')
    setAdviceError('')
    try {
      let response
      if (alert.source_type === 'page_monitor') {
        const pid = alert.page_id ?? alert.source_id
        response = await getPageMonitorAlertAdvice(pid, { days })
      } else {
        response = await getAlertAdvice(alert.topic_id, { days })
      }
      const plan = response?.advisory ?? null
      const src = response?.source ?? null
      setAdvisoryPlan(plan)
      setAdvisorySource(typeof src === 'string' ? src : null)
      if (
        !plan ||
        typeof plan.situation_summary !== 'string' ||
        !String(plan.situation_summary || '').trim()
      ) {
        setAdviceError('Dịch vụ không trả về kịch bản hợp lệ (thiếu tóm tắt). Thử lại sau hoặc kiểm tra cấu hình AI.')
      }
    } catch (err) {
      setAdviceError(getApiErrorMessage(err, 'Không thể tạo kịch bản. Kiểm tra mạng, đăng nhập, hoặc cấu hình máy chủ.'))
      setAdvisoryPlan(null)
      setAdvisorySource(null)
    } finally {
      setAdviceLoading(false)
    }
  }

  const handleGenerateAdvice = async (alert) => {
    await runAdviceForAlert(alert, { openModal: true })
  }

  const handleRetryAdvice = () => {
    const a = lastAdviceAlertRef.current
    if (a) runAdviceForAlert(a, { openModal: false })
  }

  const listUpdatedStr = lastListFetchAt ? formatAlertTime(lastListFetchAt) : '—'
  const tabClass = (t) =>
    `inline-flex min-h-[44px] items-center rounded-full px-4 text-sm font-bold transition-colors ${
      activeTab === t
        ? 'bg-indigo-600 text-white shadow'
        : 'bg-slate-100 text-slate-700 hover:bg-slate-200'
    }`

  return (
    <div className="animate-fade-in space-y-8 motion-reduce:animate-none">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex gap-1 rounded-2xl border border-slate-200 bg-slate-50/80 p-1" role="tablist" aria-label="Cảnh báo rủi ro hoặc thông báo">
          <button type="button" className={tabClass('alerts')} role="tab" aria-selected={activeTab === 'alerts'} onClick={() => setTab('alerts')}>
            Cảnh báo rủi ro
          </button>
          <button
            type="button"
            className={tabClass('notifications')}
            role="tab"
            aria-selected={activeTab === 'notifications'}
            onClick={() => setTab('notifications')}
          >
            Thông báo in-app
            {unreadNotif > 0 && <span className="ml-1.5 rounded-full bg-rose-500 px-1.5 py-0.5 text-[10px] text-white">{unreadNotif > 99 ? '99+' : unreadNotif}</span>}
          </button>
        </div>
        {activeTab === 'alerts' && (
          <div className="flex flex-wrap items-center justify-end gap-2">
            <p className="w-full text-right text-xs text-slate-500 sm:w-auto" role="status">
              Cập nhật danh sách: <time dateTime={lastListFetchAt || undefined}>{listUpdatedStr}</time> (máy bạn)
            </p>
            <button
              type="button"
              onClick={() => fetchAlerts(true)}
              disabled={listLoading || refreshing}
              className="inline-flex min-h-[44px] min-w-[44px] items-center justify-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 text-sm font-semibold text-slate-700 shadow-sm hover:border-indigo-200 disabled:opacity-50"
              aria-label="Làm mới danh cảnh báo (giữ số ngày đã chọn)"
            >
              <RefreshCw
                className={refreshing ? 'h-4 w-4 motion-reduce:animate-none animate-spin' : 'h-4 w-4'}
                aria-hidden
              />
            </button>
            <button
              type="button"
              onClick={() => handleEvaluateAlertsNow()}
              disabled={listLoading || refreshing || evaluateBusy}
              className="inline-flex min-h-[44px] items-center justify-center gap-1.5 rounded-xl border border-indigo-200 bg-indigo-50 px-3 text-sm font-bold text-indigo-900 shadow-sm hover:bg-indigo-100 disabled:opacity-50"
              title="Chạy luật cảnh báo chủ đề ngay (giống scheduler), không cần chờ 5 phút"
            >
              {evaluateBusy ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : <Zap className="h-4 w-4" aria-hidden />}
              Đánh giá ngay
            </button>
          </div>
        )}
      </div>

      {refreshing && !listLoading && (
        <div className="pointer-events-none fixed left-0 right-0 top-0 z-50 h-0.5 overflow-hidden bg-slate-200/80" aria-hidden>
          <div className="h-full w-1/2 motion-reduce:animate-none animate-pulse bg-rose-500" />
        </div>
      )}

      <PageHeader
        eyebrow={(
          <span className="inline-flex items-center gap-2">
            <AlertTriangle size={14} className="text-rose-500" />
            {activeTab === 'alerts' ? 'Cảnh báo truyền thông' : 'Hộp thư nội bộ'}
          </span>
        )}
        title="Trung tâm cảnh báo & phản ứng"
        description="Mỗi thẻ = một tín hiệu vượt ngưỡng trong cửa sổ ngày bạn chọn: % mẫu tiêu cực, lối tới dữ liệu, AI gợi ý bước làm — không cần đoán ý nghĩa chỉ số."
        actions={activeTab === 'alerts' ? <PeriodSelect value={days} onChange={setDays} /> : null}
      >
        <JourneyLinks
          items={[
            { to: buildUrl('/dashboard'), label: 'Dashboard' },
            { to: buildUrl('/digest'), label: 'Brief' },
            { to: buildUrl('/reports'), label: 'Báo cáo' },
            { to: buildUrl('/monitor'), label: 'Giám sát MXH' },
            { to: buildUrl('/history'), label: 'Lịch sử' },
          ]}
        />
      </PageHeader>

      {error && <ErrorBanner message={error} onRetry={() => fetchAlerts(false)} />}

      {activeTab === 'alerts' && !listLoading && alerts.length > 0 && (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <RiskStat label="Cảnh báo mở" value={alerts.length} tone="slate" sub={`đang hiển thị · ${days} ngày`} />
            <RiskStat label="Cần xử lý ngay" value={criticalCount} tone="rose" sub="mức cao hoặc nghiêm trọng" />
            <RiskStat label="Đang theo dõi" value={mediumCount} tone="amber" sub="mức trung bình" />
            <RiskStat label="Loại nguồn" value={sourceOptions.length} tone="indigo" sub="báo chủ đề / MXH" />
          </div>
          <HotAlertsBriefingStrip alerts={alerts} days={days} normalizeSeverity={normalizeSeverity} />
        </>
      )}

      {activeTab === 'alerts' && !listLoading && alerts.length > 0 && (
        <div className="space-y-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-sm font-black text-slate-800">
              <Filter size={16} className="text-indigo-500" aria-hidden />
              Bộ lọc
            </div>
            {filtersActive && (
              <button
                type="button"
                onClick={clearFilters}
                className="text-xs font-bold text-indigo-600 hover:underline"
              >
                Xóa bộ lọc
              </button>
            )}
          </div>
          <div className="mb-2 flex flex-wrap items-center gap-2">
            <span className="text-xs text-slate-500">Sắp xếp mặc định: mức độ ưu tiên (cao trước) → mới theo thời gian.</span>
            <label className="ml-auto flex cursor-pointer items-center gap-2 text-xs font-bold text-slate-700">
              <input
                type="checkbox"
                className="h-4 w-4 rounded border-slate-300 text-indigo-600"
                checked={urgentOnly}
                onChange={(e) => setUrgentOnly(e.target.checked)}
              />
              Chỉ cần xử lý ngay (Cao+)
            </label>
          </div>
          <div className="grid gap-3 md:grid-cols-3">
            <label className="text-xs">
              <span className="mb-0.5 block text-slate-500">Mức độ</span>
              <select
                value={severityFilter}
                onChange={(e) => setSeverityFilter(e.target.value)}
                className="min-h-[44px] w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm font-semibold text-slate-700"
              >
                <option value="all">Tất cả mức độ</option>
                <option value="critical">Nghiêm trọng</option>
                <option value="high">Cao</option>
                <option value="medium">Trung bình</option>
                <option value="low">Thấp</option>
              </select>
            </label>
            <label className="text-xs">
              <span className="mb-0.5 block text-slate-500">Nguồn</span>
              <select
                value={sourceFilter}
                onChange={(e) => setSourceFilter(e.target.value)}
                className="min-h-[44px] w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm font-semibold text-slate-700"
              >
                <option value="all">Tất cả nguồn</option>
                {sourceOptions.map((src) => (
                  <option key={src} value={src}>
                    {src === 'page_monitor' ? 'Giám sát mạng xã hội' : 'Chủ đề/báo điện tử'}
                  </option>
                ))}
              </select>
            </label>
            <label className="text-xs">
              <span className="mb-0.5 block text-slate-500">Trạng thái gợi ý</span>
              <select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                className="min-h-[44px] w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm font-semibold text-slate-700"
              >
                <option value="all">Tất cả</option>
                <option value="new">Mới / ưu tiên</option>
                <option value="watching">Theo dõi</option>
              </select>
            </label>
          </div>
        </div>
      )}

      {activeTab === 'alerts' && listLoading ? (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
          {[1, 2, 3].map((i) => (
            <div key={i} className="skeleton h-64 rounded-2xl" />
          ))}
        </div>
      ) : activeTab === 'alerts' && alerts.length === 0 ? (
        <div className="flex flex-col items-center justify-center rounded-2xl border border-slate-200 bg-white py-20 shadow-sm">
          <div
            className="mb-4 flex h-20 w-20 items-center justify-center rounded-full bg-emerald-50 motion-reduce:animate-none animate-float"
            aria-hidden
          >
            <ShieldCheck className="h-10 w-10 text-emerald-500" />
          </div>
          <h3 className="mb-1 text-lg font-bold text-slate-900">Hệ thống An toàn</h3>
          <p className="max-w-md text-center text-sm text-slate-500">
            Trong {days} ngày qua không ghi nhận tín hiệu vượt ngưỡng từ dữ liệu bạn. Tiếp tục giám sát tự động; cảnh báo phụ thuộc tần suất thu thập/ quy tắc tài khoản.
          </p>
          <ul className="mt-4 max-w-lg list-disc space-y-1.5 px-6 text-left text-xs text-slate-600">
            <li>
              <strong className="text-slate-800">Bộ lọc:</strong> nếu bật «Chỉ cần xử lý ngay (Cao+)» hoặc lọc nguồn, danh sách có thể trống dù vẫn có cảnh báo mức thấp — thử «Xóa bộ lọc».
            </li>
            <li>
              <strong className="text-slate-800">Chủ đề:</strong> cần đủ tin/BL crawl trong cửa sổ ngày; scheduler chạy mỗi ≥5 phút (khi <code className="rounded bg-slate-100 px-1">REPUTA_BACKGROUND_JOBS=true</code>).
            </li>
            <li>
              <strong className="text-slate-800">YouTube / MXH:</strong> cảnh báo spike lưu DB khi đủ bình luận và tỉ lệ tiêu cực theo luật server — nếu chưa đồng bộ BL, chưa có thẻ «giám sát».
            </li>
            <li>
              Bấm <strong>Đánh giá ngay</strong> phía trên để chạy luật chủ đề ngay (sau khi crawl). Xem <code className="rounded bg-slate-100 px-1">GET /health</code> → <code className="rounded bg-slate-100 px-1">automation</code> để kiểm tra job nền.
            </li>
          </ul>
        </div>
      ) : activeTab === 'alerts' ? (
        <div className="grid gap-5 md:grid-cols-2 xl:grid-cols-3">
          {filteredAlerts.map((alert, idx) => {
            const sev = getSeverity(alert.severity)
            const SevIcon = sev.icon
            const negPct = (alert.negative_ratio != null ? (alert.negative_ratio <= 1 ? alert.negative_ratio * 100 : alert.negative_ratio) : 0)
            const negStr = Number.isFinite(negPct) ? negPct.toFixed(1) : '0.0'
            const sourceName = alert.source_name || alert.topic_name || alert.page_name || 'Nguồn cảnh báo'
            const reasonFallback = negStr !== '0.0'
              ? `Tín hiệu tiêu cực ~${negStr}% · ${alert.negative_count}/${alert.total_count} · ${days} ngày.`
              : `Biến động chủ đề/bình luận · cửa sổ ${days} ngày.`

            const primaryLine =
              String(alert.diagnostic_preview || '').trim() ||
              String(alert.summary_line || '').trim() ||
              reasonFallback.trim()

            const { to: openTo, label: openLabel } = alertLinkTarget(alert, buildUrl)
            const canAi = canRequestAdvice(alert)
            const canDismiss = canDismissAlert(alert)
            const cardKey = `${alert.source_type}-${alert.page_id ?? alert.source_id ?? ''}-${alert.post_id ?? ''}-${alert.topic_id ?? ''}-${String(alert.created_at)}-${idx}`

            return (
              <div
                key={cardKey}
                className={`group relative overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm transition-all duration-300 motion-reduce:animate-none animate-slide-up hover:shadow-md ${
                  sev.accent === 'rose'
                    ? 'border-l-[5px] border-l-rose-500'
                    : sev.accent === 'amber'
                      ? 'border-l-[5px] border-l-amber-500'
                      : 'border-l-[5px] border-l-sky-500'
                }`}
                style={idx < 9 ? { animationDelay: `${idx * 0.04}s` } : undefined}
              >
                <div className="space-y-3 p-4">
                  <div className="flex flex-wrap items-center gap-2">
                    <AlertSourceRibbon alert={alert} />
                    <span className="ml-auto text-[10px] font-medium text-slate-400">{days} ngày</span>
                  </div>
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex min-w-0 flex-1 items-start gap-2.5">
                      <div className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border ${sev.bg} ${sev.border}`}>
                        <SevIcon size={18} className={sev.text} />
                      </div>
                      <div className="min-w-0">
                        <p className="text-sm font-bold leading-snug text-slate-950">{sourceName}</p>
                        <p className="mt-0.5 text-[11px] text-slate-500">
                          Cập nhật {formatAlertTime(alert.created_at)}
                        </p>
                      </div>
                    </div>
                    <div className="flex shrink-0 items-center gap-1">
                      {canDismiss && (
                        <button
                          type="button"
                          title={
                            alert.source_type === 'page_monitor'
                              ? 'Đánh dấu đã xử lý và ẩn khỏi danh sách'
                              : `Ẩn ${days} ngày (khớp cửa sổ đang chọn)`
                          }
                          disabled={listLoading || dismissingCardKey === cardKey}
                          onClick={() => handleDismissAlert(alert, cardKey)}
                          className="inline-flex min-h-[36px] min-w-[36px] items-center justify-center rounded-xl border border-slate-200 bg-white text-slate-500 hover:border-rose-200 hover:bg-rose-50 hover:text-rose-700 disabled:opacity-40"
                          aria-label="Ẩn cảnh báo khỏi danh sách"
                        >
                          <Trash2 size={15} aria-hidden />
                        </button>
                      )}
                      <span
                        className={`shrink-0 text-[10px] font-black uppercase tracking-wider ${sev.bg} ${sev.text} rounded-full border ${sev.border} px-2 py-0.5`}
                      >
                        {sev.label === 'Trung bình'
                          ? 'TB'
                          : sev.label === 'Cao' || sev.label === 'Nghiêm trọng'
                            ? 'CAO'
                            : sev.label === 'Thấp'
                              ? 'THẤP'
                              : sev.label}
                      </span>
                    </div>
                  </div>

                  <div className="space-y-1">
                    <p className="text-sm font-semibold leading-snug text-slate-800">{primaryLine}</p>
                    {alert.diagnostic_preview &&
                      alert.summary_line &&
                      alert.diagnostic_preview.trim() !== String(alert.summary_line).trim() && (
                        <p className="text-[11px] font-medium leading-snug text-slate-500">{alert.summary_line}</p>
                      )}
                  </div>

                  <NegativityMeter pct={negPct} />
                  <div className="flex flex-wrap gap-2 text-[11px]">
                    <span className="inline-flex items-center gap-1 rounded-lg bg-rose-50 px-2.5 py-1 font-bold tabular-nums text-rose-800 ring-1 ring-rose-100">
                      {negStr}% tiêu cực
                    </span>
                    <span className="inline-flex items-center gap-1 rounded-lg bg-slate-50 px-2.5 py-1 font-semibold tabular-nums text-slate-800 ring-1 ring-slate-100">
                      {alert.negative_count} / {alert.total_count} mẫu
                    </span>
                  </div>

                  <p className="flex items-center gap-1 text-[10px] text-slate-400">
                    <Clock size={11} aria-hidden />
                    Cùng cửa sổ {days} ngày với bộ chọn phía trên trang
                  </p>

                  <Link
                    to={openTo}
                    className="inline-flex min-h-[44px] w-full items-center justify-center gap-2 rounded-2xl bg-slate-950 px-4 py-3 text-sm font-black text-white shadow-sm transition hover:bg-indigo-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-400"
                  >
                    <ExternalLink size={16} aria-hidden />
                    {openLabel}
                  </Link>

                  <details className="rounded-xl border border-indigo-100 bg-gradient-to-b from-indigo-50/60 to-white ring-1 ring-indigo-100/80">
                    <summary className="flex cursor-pointer list-none items-center justify-between gap-2 px-3 py-3 text-xs font-semibold text-indigo-900 [&::-webkit-details-marker]:hidden">
                      <span className="flex items-center gap-2">
                        <Zap size={15} className="text-amber-500" aria-hidden />
                        Bước tiếp: dữ liệu & AI
                      </span>
                      <ChevronRight size={16} className="shrink-0 text-indigo-400 opacity-70" aria-hidden />
                    </summary>
                    <div className="space-y-3 border-t border-indigo-100/80 px-3 py-3 text-xs text-slate-600">
                      <p className="rounded-lg bg-white/80 p-2 text-[11px] leading-relaxed text-slate-600 ring-1 ring-slate-100">
                        <strong className="text-slate-800">Vì sao mở phần này?</strong> Trên thẻ là chỉ báo ngưỡng; bên dưới là lộ trình xem dữ liệu gốc + gợi ý hành động (kể cả khi chưa có comment theo bài MXH).
                      </p>
                      <OperationalHeatInsightBlock alert={alert} days={days} buildUrl={buildUrl} />

                      <div className="rounded-xl border border-amber-200/80 bg-gradient-to-br from-amber-50 via-white to-violet-50/50 p-3 ring-1 ring-amber-100/60">
                        <p className="flex items-center gap-1.5 text-[11px] font-semibold text-amber-950">
                          <Lightbulb size={14} className="text-amber-500" aria-hidden />
                          Kịch bản AI (tóm gọn có cấu trúc)
                        </p>
                        <p className="mt-1 text-[11px] leading-relaxed text-slate-600">
                          Một nút để nhận tóm tắt nguyên nhân có điều kiện + việc nên làm — phù hợp chủ đề báo hay trang/video tùy nguồn.
                        </p>
                        {canAi ? (
                          <button
                            type="button"
                            onClick={() => handleGenerateAdvice(alert)}
                            className="mt-3 inline-flex min-h-[44px] w-full items-center justify-center gap-2 rounded-xl bg-indigo-600 px-3 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-indigo-700"
                          >
                            <Sparkles size={16} aria-hidden />
                            Tạo kịch bản AI
                          </button>
                        ) : (
                          <div className="mt-2 space-y-2 rounded-lg border border-amber-200 bg-amber-50/90 p-2 text-[11px] font-medium text-amber-950">
                            <p>Chưa gắn đủ nguồn giám sát để gọi kịch bản (thiếu page hoặc bài trong hệ thống).</p>
                            <Link
                              to={buildUrl('/monitor')}
                              className="inline-flex items-center gap-0.5 font-semibold text-indigo-700 hover:underline"
                            >
                              Cấu hình Giám sát MXH <ChevronRight size={14} aria-hidden />
                            </Link>
                          </div>
                        )}
                      </div>
                    </div>
                  </details>
                </div>
              </div>
            )
          })}
          {filteredAlerts.length === 0 && (
            <div className="col-span-full rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center text-sm font-semibold text-slate-500">
              Không có cảnh báo khớp bộ lọc.{' '}
              <button type="button" className="font-bold text-indigo-600 hover:underline" onClick={clearFilters}>
                Xóa bộ lọc
              </button>
            </div>
          )}
        </div>
      ) : null}

      {activeTab === 'notifications' && (
        <section className="space-y-4" aria-label="Thông báo tài khoản">
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-sm text-slate-600">
              Thông báo vận hành (không trùng tab cảnh báo nóng).
            </p>
            {unreadNotif > 0 && (
              <button
                type="button"
                onClick={onMarkAllNotifs}
                className="text-xs font-bold text-indigo-600 hover:underline"
              >
                Đánh dấu tất cả đã đọc
              </button>
            )}
          </div>
          {notifLoading ? (
            <div className="space-y-2">
              {[1, 2, 3].map((i) => (
                <div key={i} className="h-20 rounded-2xl bg-slate-100 motion-reduce:animate-none animate-pulse" />
              ))}
            </div>
          ) : notifs.length === 0 ? (
            <div className="flex flex-col items-center rounded-2xl border border-slate-200 bg-white py-16 text-slate-500">
              <Inbox className="mb-2 h-10 w-10 opacity-30" />
              <p className="text-sm font-medium">Chưa có thông báo in-app</p>
            </div>
          ) : (
            <ul className="space-y-2">
              {notifs.map((n) => (
                <li key={n.id}>
                  <div
                    role="button"
                    tabIndex={0}
                    onClick={() => !n.is_read && onMarkNotifRead(n.id)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' && !n.is_read) onMarkNotifRead(n.id)
                    }}
                    className={`flex cursor-pointer gap-3 rounded-2xl border px-4 py-3 ${
                      n.is_read ? 'border-slate-100 bg-slate-50/60' : 'border-indigo-100 bg-white shadow-sm'
                    }`}
                  >
                    <div className="min-w-0 flex-1">
                      <p className="text-sm font-bold text-slate-900">{n.title}</p>
                      {n.message && <p className="mt-1 text-xs text-slate-600">{n.message}</p>}
                      <p className="mt-1 text-[10px] text-slate-400">
                        {formatAlertTime(n.created_at)}
                        {n.topic_id && ` · `}
                        {n.topic_id && (
                          <Link
                            to={buildUrl(`/topics/${n.topic_id}/news`, { topicId: n.topic_id })}
                            className="font-bold text-indigo-600"
                            onClick={(e) => e.stopPropagation()}
                          >
                            Chủ đề {n.topic_id}
                          </Link>
                        )}
                      </p>
                    </div>
                    {!n.is_read && <span className="h-2 w-2 shrink-0 rounded-full bg-indigo-500" aria-label="Chưa đọc" />}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {activeTab === 'alerts' && (
        <p className="text-xs text-slate-500">
          Quy tắc: đủ mẫu + vượt ngưỡng theo chủ đề hoặc bình luận giám sát; chống spam theo cửa sổ thời gian.
        </p>
      )}

      <Modal
        isOpen={adviceModalOpen}
        onClose={() => {
          setAdviceModalOpen(false)
          setAdviceError('')
          setAdvisoryPlan(null)
          setAdvisorySource(null)
          lastAdviceAlertRef.current = null
        }}
        title={<span className="font-semibold text-slate-900">Kịch bản hỗ trợ · {adviceTopicName}</span>}
      >
        {adviceLoading ? (
          <div className="flex flex-col items-center gap-3 py-12 text-slate-500" role="status" aria-live="polite">
            <Loader2 size={28} className="h-7 w-7 motion-reduce:animate-none animate-spin text-indigo-500" />
            <p className="max-w-md text-center text-sm font-medium leading-relaxed">
              Đang tạo kịch bản theo chỉ báo của bạn… Nếu API AI hết quota, hệ thống hiển thị bản dự phòng cùng cấu trúc và sẽ ghi nhãn “Dự phòng”.
            </p>
          </div>
        ) : (
          <div className="space-y-4">
            <div className="flex items-start gap-2.5 rounded-xl border border-amber-200 bg-amber-50 p-3">
              <AlertTriangle size={14} className="mt-0.5 shrink-0 text-amber-600" />
              <p className="text-xs leading-relaxed text-amber-950">
                Gợi ý hỗ trợ có điều kiện — không phải kết luận khủng hoảng. Phê duyệt nội bộ trước khi đăng. Chỉ dùng mục thông điệp công khai khi căn cứ và quy định cho phép.
              </p>
            </div>
            {advisorySource === 'mock' && advisoryPlan && (
              <div
                className="rounded-xl border border-slate-300 bg-slate-100 px-3 py-2 text-xs font-semibold leading-relaxed text-slate-800"
                role="status"
              >
                Đang dùng <span className="text-indigo-700">bản dự phòng máy chủ</span>
                {' '}
                (không có phản hồi Gemini hoặc không đọc được JSON).
              </div>
            )}
            {advisorySource === 'gemini' && advisoryPlan && (
              <p className="text-[11px] font-medium leading-relaxed text-slate-500">
                Được tạo từ mô hình AI.
              </p>
            )}
            {adviceError && (
              <div className="space-y-2" role="alert">
                <p className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-sm font-medium text-rose-800">
                  {adviceError}
                </p>
                {lastAdviceAlertRef.current && (
                  <button
                    type="button"
                    onClick={handleRetryAdvice}
                    disabled={adviceLoading}
                    className="inline-flex min-h-[40px] w-full items-center justify-center gap-2 rounded-xl border border-rose-200 bg-white px-3 text-sm font-semibold text-rose-900 hover:bg-rose-50 disabled:opacity-50 sm:w-auto"
                  >
                    <RefreshCw size={16} className={adviceLoading ? 'motion-reduce:animate-none animate-spin' : ''} aria-hidden />
                    Thử lại kịch bản
                  </button>
                )}
                <p className="text-[10px] leading-relaxed text-slate-500">
                  Request phải tới được backend. Lỗi 401/429/503 thường do phiên đăng nhập, quota, hoặc máy chủ chưa cấu hình khóa AI trên máy chủ của bạn.
                </p>
              </div>
            )}
            {!!advisoryPlan && typeof advisoryPlan.situation_summary === 'string' && (
              <div>
                <div className="mb-3 flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                  <div className="flex flex-wrap gap-1.5 rounded-lg border border-slate-200 bg-slate-50/80 p-1">
                    <button
                      type="button"
                      onClick={() => setCopyFormat('plain')}
                      className={`rounded-md px-2.5 py-1 text-xs font-semibold ${
                        copyFormat === 'plain'
                          ? 'bg-white text-indigo-800 shadow-sm'
                          : 'text-slate-600 hover:bg-white/80'
                      }`}
                    >
                      Sao chép: văn bản thuần
                    </button>
                    <button
                      type="button"
                      onClick={() => setCopyFormat('markdown')}
                      className={`rounded-md px-2.5 py-1 text-xs font-semibold ${
                        copyFormat === 'markdown'
                          ? 'bg-white text-indigo-800 shadow-sm'
                          : 'text-slate-600 hover:bg-white/80'
                      }`}
                    >
                      Sao chép: Markdown
                    </button>
                  </div>
                  <button
                    type="button"
                    onClick={copyAdvice}
                    className="inline-flex min-h-[40px] items-center gap-1.5 self-start rounded-lg border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-800 shadow-sm hover:border-indigo-200"
                  >
                    {adviceCopyOk ? <Check size={14} className="text-emerald-600" /> : <Copy size={14} />}
                    {adviceCopyOk ? 'Đã chép vào clipboard' : 'Chép vào clipboard'}
                  </button>
                </div>
                <div className="max-h-[55vh] space-y-4 overflow-y-auto rounded-xl border border-slate-100 bg-slate-50 p-4 [overflow-wrap:break-word]">
                  <section aria-labelledby="adv-summary-heading">
                    <h3 id="adv-summary-heading" className="text-sm font-semibold text-slate-900">
                      Tóm tắt tình huống
                    </h3>
                    <p className="mt-1.5 text-sm leading-relaxed text-slate-700">{advisoryPlan.situation_summary}</p>
                  </section>

                  {(advisoryPlan.likely_drivers?.length ?? 0) > 0 && (
                    <section aria-labelledby="adv-drivers-heading">
                      <h3 id="adv-drivers-heading" className="text-sm font-semibold text-slate-900">
                        Động lực / chủ đề có thể
                      </h3>
                      <ul className="mt-2 list-disc space-y-1.5 pl-5 text-sm leading-relaxed text-slate-700">
                        {advisoryPlan.likely_drivers.map((d, idx) => (
                          <li key={`d-${idx}`}>{d}</li>
                        ))}
                      </ul>
                    </section>
                  )}

                  {(advisoryPlan.recommended_actions?.length ?? 0) > 0 && (
                    <section aria-labelledby="adv-actions-heading">
                      <h3 id="adv-actions-heading" className="text-sm font-semibold text-slate-900">
                        Hành động đề xuất
                      </h3>
                      <ol className="mt-2 list-decimal space-y-1.5 pl-5 text-sm leading-relaxed text-slate-700">
                        {advisoryPlan.recommended_actions.map((a, idx) => (
                          <li key={`a-${idx}`}>{a}</li>
                        ))}
                      </ol>
                    </section>
                  )}

                  {typeof advisoryPlan.press_or_public_statement === 'string'
                    && advisoryPlan.press_or_public_statement.trim().length > 0 && (
                    <section aria-labelledby="adv-press-heading" className="rounded-lg border border-indigo-100 bg-indigo-50/70 p-3">
                      <h3 id="adv-press-heading" className="text-sm font-semibold text-indigo-950">
                        Thông điệp công khai (điều kiện)
                      </h3>
                      <p className="mt-1.5 text-sm leading-relaxed text-indigo-950/90">{advisoryPlan.press_or_public_statement}</p>
                    </section>
                  )}

                  {(typeof advisoryPlan.risk_disclaimer === 'string' && advisoryPlan.risk_disclaimer.trim().length > 0) ||
                  (typeof advisoryPlan.severity_hint === 'string' && advisoryPlan.severity_hint.trim()) ? (
                    <footer className="border-t border-slate-200 pt-3">
                      {typeof advisoryPlan.risk_disclaimer === 'string'
                        && advisoryPlan.risk_disclaimer.trim().length > 0 && (
                        <p className="text-xs leading-relaxed text-slate-500">{advisoryPlan.risk_disclaimer}</p>
                      )}
                      {typeof advisoryPlan.severity_hint === 'string' && advisoryPlan.severity_hint.trim() ? (
                        <p
                          className={
                            advisoryPlan.risk_disclaimer?.trim()
                              ? 'mt-2 text-[11px] text-slate-400'
                              : 'text-[11px] text-slate-400'
                          }
                        >
                          Mức nghiêm trọng gợi ý trong kịch bản:{' '}
                          <span className="font-semibold text-slate-600">{advisoryPlan.severity_hint}</span>
                        </p>
                      ) : null}
                    </footer>
                  ) : null}
                </div>
              </div>
            )}
            {!advisoryPlan && !adviceError && !adviceLoading && (
              <p className="text-sm text-slate-500">Không có nội dung hiển thị.</p>
            )}
          </div>
        )}
      </Modal>
    </div>
  )
}

function RiskStat({ label, value, tone, sub }) {
  const cls = {
    rose: 'border-rose-200 bg-rose-50 text-rose-700',
    amber: 'border-amber-200 bg-amber-50 text-amber-700',
    indigo: 'border-indigo-200 bg-indigo-50 text-indigo-700',
    slate: 'border-slate-200 bg-white text-slate-800',
  }[tone] || 'border-slate-200 bg-white text-slate-800'
  return (
    <div className={`rounded-2xl border p-4 shadow-sm ${cls}`}>
      <p className="text-[11px] font-semibold uppercase tracking-wide opacity-80">{label}</p>
      <p className="mt-1 text-2xl font-bold tabular-nums">{value}</p>
      {sub ? <p className="mt-1 text-[10px] font-medium leading-snug opacity-75">{sub}</p> : null}
    </div>
  )
}
