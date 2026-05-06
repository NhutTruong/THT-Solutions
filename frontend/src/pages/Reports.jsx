import { useEffect, useMemo, useRef, useState, useCallback } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { getBusinessInsights, getTopics, getApiErrorMessage } from '../services/api'
import { useCommandCenter } from '../contexts/CommandCenterContext'
import {
  PageHeader,
  PeriodSelect,
  JourneyLinks,
  ErrorBanner,
  EmptyState,
  PilotCallout,
} from '../components/product/ProductPrimitives'
import {
  BarChart3,
  TrendingUp,
  TrendingDown,
  AlertTriangle,
  Loader2,
  ArrowRight,
  Target,
  Eye,
  Lightbulb,
  Layers,
  Copy,
  Check,
  ExternalLink,
} from 'lucide-react'
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from 'recharts'

/** Ngưỡng gợi ý: tổng lượt nhắc hai chủ đề dưới mức này → cảnh báo dữ liệu mỏng (FE, có thể chỉnh). */
const THIN_DATA_MENTION_THRESHOLD = 12

/**
 * Đồng bộ thời gian / cặp chủ đề (không auto gọi API thêm lần):
 * - Khi `days` hoặc `topicId` / `competitorTopicId` thay đổi trước khi bấm lại, so sánh với
 *   `lastRunKeyRef` (bản tạo gần nhất). Nếu khác → `setInsights(null)` + `staleHint`.
 * - Khi bấm «Tạo báo cáo» → gọi `getBusinessInsights` theo cấu hình hiện tại, cập nhật ref
 *   — user luôn thấy banner cảnh báo trước khi có số cũ với cấu hình mới (không auto-run để tránh
 *   gọi phí, đột ngột và khi còn sửa nhiều tham số). Thay tự gọi lại = chỉ tải theo bấm tạo.
 */

function paramKey(days, t1, t2) {
  return `${days}|${t1}|${t2}`
}

function BenchmarkTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null
  return (
    <div className="rounded-xl border border-slate-100 bg-white/95 px-3 py-2 text-xs shadow-lg backdrop-blur">
      <p className="mb-1 font-bold text-slate-700">{label}</p>
      {payload.map((p) => (
        <p key={p.name} className="font-semibold" style={{ color: p.color }}>
          {p.name}: {typeof p.value === 'number' ? p.value.toFixed(1) : p.value}%
        </p>
      ))}
    </div>
  )
}

export default function Reports() {
  const location = useLocation()
  const {
    days,
    setDays,
    buildUrl,
    topicId: qTopic,
    setTopicId: setUrlTopic,
    competitorId: qCompetitor,
    setCompetitorId: setUrlCompetitor,
  } = useCommandCenter()

  const [topics, setTopics] = useState([])
  const [topicId, setTopicId] = useState('')
  const [competitorTopicId, setCompetitorTopicId] = useState('')
  const [insights, setInsights] = useState(null)
  const [loading, setLoading] = useState(false)
  const [bootLoading, setBootLoading] = useState(true)
  const [error, setError] = useState('')
  const [staleHint, setStaleHint] = useState(false)
  const [exportCopyOk, setExportCopyOk] = useState(false)
  const lastRunKeyRef = useRef('')
  const [barAnim, setBarAnim] = useState(true)
  const deepLinkContext = useMemo(() => {
    const sp = new URLSearchParams(location.search || '')
    const riskTitle = (sp.get('riskTitle') || '').trim()
    const riskLevel = (sp.get('riskContext') || '').trim()
    const alertId = (sp.get('alertId') || '').trim()
    if (!riskTitle && !riskLevel && !alertId) return null
    return { riskTitle, riskLevel, alertId }
  }, [location.search])

  useEffect(() => {
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)')
    const apply = () => setBarAnim(!mq.matches)
    apply()
    if (typeof mq.addEventListener === 'function') {
      mq.addEventListener('change', apply)
      return () => mq.removeEventListener('change', apply)
    }
    mq.addListener(apply)
    return () => mq.removeListener(apply)
  }, [])

  useEffect(() => {
    const loadTopics = async () => {
      try {
        const data = await getTopics()
        setTopics(data || [])
        if (data?.length >= 2) {
          const primary =
            qTopic && data.some((t) => t.id === qTopic) ? data.find((t) => t.id === qTopic) : data[0]
          const other = (() => {
            if (qCompetitor && data.some((t) => t.id === qCompetitor) && qCompetitor !== primary.id) {
              return data.find((t) => t.id === qCompetitor)
            }
            return data.find((t) => t.id !== primary.id) || data[1]
          })()
          setTopicId(String(primary.id))
          setCompetitorTopicId(String(other.id))
        } else if (data?.length === 1) {
          setTopicId(String(data[0].id))
        }
      } catch (err) {
        setError(getApiErrorMessage(err, 'Không thể tải danh sách chủ đề.'))
      } finally {
        setBootLoading(false)
      }
    }
    loadTopics()
  }, [qTopic, qCompetitor])

  useEffect(() => {
    const k = paramKey(days, topicId, competitorTopicId)
    if (!topicId || !competitorTopicId) return
    if (lastRunKeyRef.current && lastRunKeyRef.current !== k) {
      setInsights(null)
      setStaleHint(true)
    }
  }, [days, topicId, competitorTopicId])

  const canGenerate = useMemo(
    () => Boolean(topicId && competitorTopicId && topicId !== competitorTopicId),
    [topicId, competitorTopicId],
  )

  const runReport = async () => {
    if (!canGenerate) {
      setError('Vui lòng chọn 2 chủ đề khác nhau.')
      return
    }
    try {
      setLoading(true)
      setInsights(null)
      setError('')
      const data = await getBusinessInsights({
        topic_id: Number(topicId),
        competitor_topic_id: Number(competitorTopicId),
        days,
      })
      setInsights(data)
      lastRunKeyRef.current = paramKey(days, topicId, competitorTopicId)
      setStaleHint(false)
    } catch (err) {
      setError(getApiErrorMessage(err, 'Không thể tạo báo cáo benchmark.'))
    } finally {
      setLoading(false)
    }
  }

  const buildMarkdown = useCallback(
    (data) => {
      if (!data) return ''
      const sov = data.sov || {}
      const pain = Array.isArray(data.pain_points) ? data.pain_points : []
      const rec = Array.isArray(data.action_recommendations) ? data.action_recommendations : []
      const primary = data.primary_topic || {}
      const comp = data.competitor_topic || {}
      const gen = data.generated_at ? formatIsoVi(data.generated_at) : '—'
      const ps = sov.primary_share != null ? Number(sov.primary_share) : null
      const cs = sov.competitor_share != null ? Number(sov.competitor_share) : null
      const lines = [
        '# Báo cáo điều hành THT Solutions (benchmark SOV)',
        '',
        `Tạo lúc (server): ${gen}`,
        `Mốc xuất / sao chép (máy khách): ${new Date().toLocaleString('vi-VN')}`,
        `Cửa sổ: ${data.window_days ?? days} ngày`,
        `Thương hiệu: ${primary.name || '—'} (id ${primary.id ?? '—'})`,
        `Đối thủ: ${comp.name || '—'} (id ${comp.id ?? '—'})`,
        '',
        '## SOV (quy tắc số lượng bài + bình luận đã ingest)',
        `- Tổng lượt nhắc: ${sov.total_mentions ?? 0}`,
        `- Thương hiệu: ${ps != null && !Number.isNaN(ps) ? ps.toFixed(1) : '—'}% (${sov.primary_mentions ?? 0} mẫu)`,
        `- Đối thủ: ${cs != null && !Number.isNaN(cs) ? cs.toFixed(1) : '—'}% (${sov.competitor_mentions ?? 0} mẫu)`,
        '',
        '## Pain-point (chủ yếu từ bình luận tiêu cực, phân nhóm từ khóa)',
        ...pain.slice(0, 8).map((p, i) => {
          const sh = p?.share != null ? p.share : '—'
          const lab = p?.aspect_label || p?.aspect_key || '—'
          return `${i + 1}. ${lab}: ${sh}%${p?.sample_comment ? ` — mẫu: ${p.sample_comment}` : ''}`
        }),
        pain.length === 0 ? '— (chưa đủ dữ liệu)' : '',
        '',
        '## Gợi ý hành động (rule-based từ so sánh tỷ lệ)',
        ...rec.map((r, i) => `${i + 1}. ${r || '—'}`),
        '',
        '_Nguồn: dữ liệu trong tài khoản; không bổ sung số từ bên ngoài hệ thống._',
      ]
      return lines.filter((l) => l !== null).join('\n')
    },
    [days],
  )

  const exportMarkdown = () => {
    if (!insights) return
    const md = buildMarkdown(insights)
    const blob = new Blob([md], { type: 'text/markdown;charset=utf-8' })
    const href = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = href
    a.download = `reputa-benchmark-${days}d-${Date.now()}.md`
    a.click()
    URL.revokeObjectURL(href)
  }

  const copyMarkdown = async () => {
    if (!insights) return
    try {
      await navigator.clipboard.writeText(buildMarkdown(insights))
      setExportCopyOk(true)
      setTimeout(() => setExportCopyOk(false), 2000)
    } catch {
      setExportCopyOk(false)
    }
  }

  if (bootLoading) {
    return (
      <div className="space-y-8">
        <div className="skeleton h-28 rounded-2xl" />
        <div className="skeleton h-20 rounded-2xl" />
        <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
          {[1, 2, 3].map((i) => (
            <div key={i} className="skeleton h-32 rounded-2xl" />
          ))}
        </div>
      </div>
    )
  }

  if (topics.length < 2) {
    return (
      <EmptyState
        icon={Layers}
        title="Cần tối thiểu 2 chủ đề để tạo báo cáo"
        description="Hãy tạo thêm chủ đề cho thương hiệu, đối thủ hoặc chiến dịch để hệ thống so sánh độ phủ thảo luận và sắc thái."
        action={(
          <Link to={buildUrl('/topics')} className="btn btn-primary">
            Mở Chủ đề & xu hướng
          </Link>
        )}
      />
    )
  }

  const benchmarkRows = insights?.sentiment_benchmark || []
  const painPoints = insights?.pain_points || []
  const recommendations = insights?.action_recommendations || []
  const sov = insights?.sov
  const totalMentions = sov?.total_mentions ?? 0
  const isThin = insights && totalMentions < THIN_DATA_MENTION_THRESHOLD
  const primaryName = insights?.primary_topic?.name
  const competitorName = insights?.competitor_topic?.name
  const ps = sov?.primary_share != null ? Number(sov.primary_share) : null
  const cs = sov?.competitor_share != null ? Number(sov.competitor_share) : null
  const headline =
    ps != null && cs != null && !Number.isNaN(ps) && !Number.isNaN(cs) && ps >= cs
      ? 'Thương hiệu đang có độ phủ thảo luận (SoV) cao hơn đối thủ trong tập bài/ bình luận đã thu thập.'
      : 'Trong tập mẫu, đối thủ có tỷ trọng thảo luận lớn hơn (SoV) — xem bảng và pain-point bên dưới.'

  const benchmarkChartData = benchmarkRows.map((row) => ({
    name: row.topic_name?.length > 12 ? row.topic_name.slice(0, 12) + '…' : row.topic_name,
    'Tích cực': row.positive_ratio,
    'Trung lập': row.neutral_ratio,
    'Tiêu cực': row.negative_ratio,
    topic_id: row.topic_id,
  }))

  return (
    <div className="animate-fade-in space-y-8 motion-reduce:animate-none">
      <PageHeader
        eyebrow={(
          <span className="inline-flex items-center gap-2">
            <BarChart3 size={14} className="text-indigo-500" />
            Báo cáo doanh nghiệp
          </span>
        )}
        title="Báo cáo điều hành"
        description="So sánh 2 chủ đề, SoV thảo luận, sắc thái, pain-point và gợi ý từ quy tắc thống kê (không LLM). Số trích từ bài/ bình luận đã ingest trong tài khoản."
        actions={(
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:gap-3">
            <PeriodSelect value={days} onChange={setDays} aria-label="Cửa sổ số ngày cho benchmark" />
          </div>
        )}
      >
        <JourneyLinks
          items={[
            { to: buildUrl('/dashboard'), label: 'Dashboard' },
            { to: buildUrl('/digest'), label: 'Brief' },
            { to: buildUrl('/alerts'), label: 'Cảnh báo' },
            { to: buildUrl('/news-monitor'), label: 'Giám sát báo' },
            { to: buildUrl('/topics'), label: 'Chủ đề' },
            { to: buildUrl('/history'), label: 'Lịch sử' },
            { to: buildUrl('/rag-chat'), label: 'Hỏi AI' },
          ]}
        />
      </PageHeader>

      {deepLinkContext && (
        <div className="rounded-2xl border border-indigo-200 bg-indigo-50/80 px-4 py-3 text-sm text-indigo-950">
          <p className="font-semibold">
            Ngữ cảnh từ Dashboard: {deepLinkContext.riskTitle || 'Tín hiệu rủi ro'}
            {deepLinkContext.riskLevel ? ` · mức ${deepLinkContext.riskLevel}` : ''}
            {deepLinkContext.alertId ? ` · alert #${deepLinkContext.alertId}` : ''}
          </p>
          <p className="mt-1 text-xs text-indigo-800">
            Hệ thống đã prefill chủ đề/cửa sổ thời gian từ liên kết. Bấm <strong>Tạo báo cáo</strong> để sinh kế hoạch đối ứng.
          </p>
        </div>
      )}

      {staleHint && !loading && (
        <div
          className="rounded-2xl border border-amber-200 bg-amber-50/90 px-4 py-3 text-sm font-semibold text-amber-950"
          role="status"
        >
          Dữ liệu chưa khớp khoảng thời gian hoặc cặp chủ đề — bấm <strong>Tạo báo cáo</strong> để tải số liệu
          theo cấu hình hiện tại.
        </div>
      )}

      <div className="grid grid-cols-1 items-end gap-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm md:grid-cols-2 lg:grid-cols-3">
        <div>
          <label className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-slate-500">
            Thương hiệu của bạn
          </label>
          <select
            className="min-h-[44px] w-full rounded-xl border border-slate-200 bg-slate-50/50 px-3 py-2.5 text-sm focus:ring-2 focus:ring-indigo-300"
            value={topicId}
            onChange={(e) => {
              const v = e.target.value
              setTopicId(v)
              setUrlTopic(Number(v))
            }}
            aria-label="Chủ đề thương hiệu (primary)"
          >
            {topics
              .filter((t) => String(t.id) !== competitorTopicId)
              .map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                </option>
              ))}
          </select>
        </div>
        <div>
          <label className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-slate-500">
            Đối thủ so sánh
          </label>
          <select
            className="min-h-[44px] w-full rounded-xl border border-slate-200 bg-slate-50/50 px-3 py-2.5 text-sm focus:ring-2 focus:ring-indigo-300"
            value={competitorTopicId}
            onChange={(e) => {
              const v = e.target.value
              setCompetitorTopicId(v)
              setUrlCompetitor(Number(v))
            }}
            aria-label="Chủ đề đối thủ (competitor)"
          >
            {topics
              .filter((t) => String(t.id) !== topicId)
              .map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                </option>
              ))}
          </select>
        </div>
        <div className="md:col-span-2 lg:col-span-1">
          <button
            type="button"
            onClick={runReport}
            disabled={loading || !canGenerate}
            className="inline-flex h-[42px] w-full min-h-[44px] items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-blue-600 text-sm font-semibold text-white transition-all hover:shadow-lg hover:shadow-indigo-200 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {loading ? (
              <>
                <Loader2 size={14} className="motion-reduce:animate-none animate-spin" />
                Đang tạo…
              </>
            ) : (
              <>
                <BarChart3 size={14} />
                Tạo báo cáo
              </>
            )}
          </button>
        </div>
      </div>
      <p className="text-center text-xs text-slate-500 md:text-left">
        Kỳ: <span className="font-bold text-slate-700">{days} ngày</span> — cùng trên thanh cấu hình URL (
        <code className="text-[11px]">days=</code>
        ) với Dashboard/ Digest. SoV = lượt bài + bình luận trong kỳ, đã tải lên hệ thống.
      </p>

      {error && <ErrorBanner message={error} onRetry={runReport} />}

      {loading && (
        <div className="space-y-4" aria-busy>
          <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
            {[1, 2, 3].map((i) => (
              <div key={i} className="skeleton h-32 rounded-2xl" />
            ))}
          </div>
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <div className="skeleton h-64 rounded-2xl" />
            <div className="skeleton h-64 rounded-2xl" />
          </div>
        </div>
      )}

      {insights && !loading && (
        <>
          {isThin && (
            <div
              className="flex flex-col gap-3 rounded-2xl border border-amber-200 bg-amber-50/90 px-4 py-3 text-sm text-amber-950 sm:flex-row sm:items-center sm:justify-between"
              role="status"
            >
              <div className="flex items-start gap-2">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
                <span>
                  Dữ liệu mỏng (tổng khoảng {totalMentions} lượt nhắc, dưới ngưỡng gợi ý {THIN_DATA_MENTION_THRESHOLD}).
                  Nên tăng thu thập trước khi dùng cho kết luận chiến lược dài hạn.
                </span>
              </div>
              <Link
                to={buildUrl('/news-monitor')}
                className="inline-flex min-h-[44px] shrink-0 items-center justify-center rounded-xl bg-amber-800 px-4 text-sm font-bold text-white hover:bg-amber-900"
              >
                Mở giám sát báo điện tử
              </Link>
            </div>
          )}

          <div className="rounded-3xl border border-indigo-100 bg-gradient-to-br from-indigo-50 to-white p-6 shadow-sm">
            <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
              <div>
                <p className="text-xs font-black uppercase tracking-[0.18em] text-indigo-500">Tóm tắt điều hành (rule từ SoV &amp; sắc thái — không gắn nhãn mô hình LLM từ BE)</p>
                <h2 className="mt-2 text-xl font-black text-slate-950">{headline}</h2>
                <p className="mt-2 max-w-3xl text-sm leading-6 text-slate-600">
                  {primaryName && competitorName
                    ? `So sánh: «${primaryName}» với «${competitorName}» trong ${insights.window_days ?? days} ngày.`
                    : 'So sánh hai chủ đề theo tập bài/ bình luận bạn cho vào hệ thống.'}
                </p>
                {insights.generated_at && (
                  <p className="mt-1 text-xs text-slate-400">
                    Gói tính (máy chủ): {formatIsoVi(insights.generated_at)}
                  </p>
                )}
              </div>
              <div className="flex flex-col gap-2 sm:flex-row">
                <button
                  type="button"
                  onClick={exportMarkdown}
                  className="min-h-[44px] rounded-2xl border border-indigo-200 bg-white px-4 py-2 text-sm font-bold text-indigo-700 hover:bg-indigo-50"
                >
                  Xuất Markdown
                </button>
                <button
                  type="button"
                  onClick={copyMarkdown}
                  className="inline-flex min-h-[44px] items-center justify-center gap-1.5 rounded-2xl border border-slate-200 bg-white px-4 py-2 text-sm font-bold text-slate-800 hover:bg-slate-50"
                >
                  {exportCopyOk ? <Check size={16} className="text-emerald-600" /> : <Copy size={16} />}
                  {exportCopyOk ? 'Đã chép' : 'Sao chép'}
                </button>
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
            {[
              { label: 'Tổng lượt nhắc', value: sov?.total_mentions ?? 0, icon: Target, gradient: 'from-slate-500 to-slate-600' },
              { label: 'SoV bạn', value: ps != null && !Number.isNaN(ps) ? `${ps.toFixed(1)}%` : '—', icon: TrendingUp, gradient: 'from-indigo-500 to-blue-500' },
              { label: 'SoV đối thủ', value: cs != null && !Number.isNaN(cs) ? `${cs.toFixed(1)}%` : '—', icon: TrendingDown, gradient: 'from-rose-500 to-pink-500' },
            ].map((item) => (
              <div key={item.label} className="kpi-card">
                <div>
                  <p className="kpi-trend">{item.label}</p>
                  <p className="text-3xl font-black text-slate-900">{item.value}</p>
                </div>
                <div className="kpi-icon" style={{ background: `linear-gradient(135deg, var(--tw-gradient-stops))` }}>
                  <div className={`flex h-14 w-14 items-center justify-center rounded-2xl bg-gradient-to-br ${item.gradient} text-white shadow-lg`}>
                    <item.icon size={24} />
                  </div>
                </div>
              </div>
            ))}
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
              <h2 className="mb-5 flex items-center gap-2 text-base font-bold text-slate-900">
                <Eye size={16} className="text-indigo-500" aria-hidden />
                So sánh sắc thái (% bài + bình luận)
              </h2>
              {benchmarkChartData.length > 0 ? (
                <>
                  <p className="mb-3 text-xs text-slate-500">
                    Tên trên trục rút gọn — <strong>mở feed từng chủ đề ở bảng cạnh</strong> (deep link theo <code className="text-[11px]">topicId</code>).
                  </p>
                  <div
                    className="h-64 w-full min-w-0"
                    role="img"
                    aria-label="Biểu đồ cột sắc thái theo chủ đề — mở từng chủ đề ở bảng cạnh"
                  >
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={benchmarkChartData} layout="vertical" margin={{ left: 10 }}>
                        <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke="#f0f0f0" />
                        <XAxis
                          type="number"
                          tick={{ fill: '#94a3b8', fontSize: 11 }}
                          axisLine={false}
                          tickLine={false}
                          domain={[0, 100]}
                          tickFormatter={(v) => `${v}%`}
                        />
                        <YAxis
                          dataKey="name"
                          type="category"
                          tick={{ fill: '#4b5563', fontSize: 12, fontWeight: 600 }}
                          width={100}
                          axisLine={false}
                          tickLine={false}
                        />
                        <Tooltip content={<BenchmarkTooltip />} />
                        <Bar
                          dataKey="Tích cực"
                          fill="#10b981"
                          isAnimationActive={barAnim}
                          radius={[0, 4, 4, 0]}
                          stackId="a"
                          name="Tích cực"
                        />
                        <Bar
                          dataKey="Trung lập"
                          fill="#f59e0b"
                          isAnimationActive={barAnim}
                          radius={[0, 0, 0, 0]}
                          stackId="a"
                          name="Trung lập"
                        />
                        <Bar
                          dataKey="Tiêu cực"
                          fill="#ef4444"
                          isAnimationActive={barAnim}
                          radius={[0, 4, 4, 0]}
                          stackId="a"
                          name="Tiêu cực"
                        />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </>
              ) : (
                <div className="flex h-64 items-center justify-center text-sm text-slate-400">Chưa có dữ liệu bảng benchmark.</div>
              )}
            </div>

            <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
              <div className="border-b border-slate-100 bg-slate-50/50 px-4 py-4 sm:px-6">
                <h2 className="text-base font-bold text-slate-900">Chi tiết theo chủ đề</h2>
                <p className="text-xs text-slate-500">Bấm tên khi cần mở feed bài/ tin theo {days} ngày.</p>
              </div>
              <div className="overflow-x-auto" role="region" aria-label="Bảng so sánh" tabIndex={0}>
                <table className="w-full min-w-[28rem] text-sm">
                  <thead>
                    <tr className="border-b border-slate-100">
                      <th className="px-4 py-3 text-left text-xs font-semibold uppercase text-slate-400 sm:px-6">Chủ đề</th>
                      <th className="px-3 py-3 text-center text-xs font-semibold text-slate-400">Lượt</th>
                      <th className="px-3 py-3 text-center text-xs font-semibold text-emerald-500">Tích cực</th>
                      <th className="px-3 py-3 text-center text-xs font-semibold text-amber-500">Trung lập</th>
                      <th className="px-3 py-3 text-center text-xs font-semibold text-rose-500">Tiêu cực</th>
                    </tr>
                  </thead>
                  <tbody>
                    {benchmarkRows.map((row) => (
                      <tr key={row.topic_id} className="border-b border-slate-50 transition-colors hover:bg-slate-50/50">
                        <td className="px-4 py-3.5 font-semibold text-slate-900 sm:px-6">
                          {row.topic_id ? (
                            <Link
                              to={buildUrl(`/topics/${row.topic_id}/news`, { topicId: row.topic_id })}
                              className="inline-flex items-center gap-1 text-indigo-800 underline decoration-indigo-200 underline-offset-2 hover:text-indigo-950"
                            >
                              {row.topic_name}
                              <ExternalLink className="h-3.5 w-3.5 shrink-0 opacity-60" aria-hidden />
                            </Link>
                          ) : (
                            row.topic_name
                          )}
                        </td>
                        <td className="px-3 py-3.5 text-center font-medium">{row.mentions ?? 0}</td>
                        <td className="px-3 py-3.5 text-center font-bold text-emerald-600">
                          {row.positive_ratio != null ? row.positive_ratio : '—'}%
                        </td>
                        <td className="px-3 py-3.5 text-center text-amber-600">
                          {row.neutral_ratio != null ? row.neutral_ratio : '—'}%
                        </td>
                        <td className="px-3 py-3.5 text-center font-bold text-rose-600">
                          {row.negative_ratio != null ? row.negative_ratio : '—'}%
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
              <h2 className="mb-5 flex items-center gap-2 text-base font-bold text-slate-900">
                <AlertTriangle size={16} className="text-rose-500" aria-hidden />
                Pain-point nổi bật
              </h2>
              <div className="space-y-4">
                {painPoints.length === 0 && (
                  <p className="py-4 text-center text-sm text-slate-400">Chưa đủ bình luận tiêu cực phân nhóm.</p>
                )}
                {painPoints.map((point, i) => (
                  <div key={point.aspect_key} className="group">
                    <div className="mb-1.5 flex items-center justify-between text-sm">
                      <span className="flex items-center gap-2 font-semibold text-slate-800">
                        <span
                          className={`flex h-5 w-5 items-center justify-center rounded text-[10px] font-bold text-white ${
                            i === 0 ? 'bg-rose-500' : i === 1 ? 'bg-amber-500' : 'bg-slate-400'
                          }`}
                        >
                          {i + 1}
                        </span>
                        {point.aspect_label}
                      </span>
                      <span className="text-xs font-bold text-slate-500">
                        {point?.share != null ? `${point.share}` : '—'}%
                      </span>
                    </div>
                    <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100">
                      <div
                        className={`h-full rounded-full transition-all duration-700 motion-reduce:transition-none ${
                          i === 0 ? 'bg-rose-500' : i === 1 ? 'bg-amber-500' : 'bg-indigo-500'
                        }`}
                        style={{ width: `${Math.min(100, point?.share != null ? point.share : 0)}%` }}
                      />
                    </div>
                    {point.sample_comment && (
                      <p className="mt-1.5 line-clamp-2 text-[11px] italic text-slate-400">«{point.sample_comment}»</p>
                    )}
                  </div>
                ))}
              </div>
            </div>

            <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
              <h2 className="mb-5 flex items-center gap-2 text-base font-bold text-slate-900">
                <Lightbulb size={16} className="text-amber-500" aria-hidden />
                Gợi ý hành động
              </h2>
              <div className="space-y-3">
                {recommendations.length === 0 && (
                  <p className="py-4 text-center text-sm text-slate-400">Chưa có khuyến nghị từ quy tắc so sánh.</p>
                )}
                {recommendations.map((item, idx) => (
                  <div
                    key={idx}
                    className="flex items-start gap-3 rounded-xl border border-slate-100 bg-slate-50/80 p-3.5 transition-colors hover:bg-slate-50"
                  >
                    <div className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-lg bg-indigo-100">
                      <ArrowRight size={12} className="text-indigo-600" aria-hidden />
                    </div>
                    <p className="text-sm leading-relaxed text-slate-700">{item}</p>
                  </div>
                ))}
              </div>
            </div>
          </div>

          <PilotCallout
            className="pt-0"
            message="Báo cáo benchmark: thương mại/ SLA (đồng bộ nguồn, tần quét) theo hợp đồng; không tự tạo số từ web mở."
          />
        </>
      )}

      <footer className="mt-2 border-t border-slate-200/90 pt-4 text-center text-xs leading-relaxed text-slate-500 sm:text-left">
        Phạm vi số liệu: chỉ nội dung đã ingest trong hệ thống (theo chủ đề và kỳ) — không bổ sung số từ ngoài tài khoản.
      </footer>
    </div>
  )
}

function formatIsoVi(iso) {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return String(iso)
  return d.toLocaleString('vi-VN')
}
