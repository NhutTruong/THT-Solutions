import { memo, useCallback, useEffect, useMemo, useState, useTransition } from 'react'
import { Link } from 'react-router-dom'
import {
  Activity,
  BellRing,
  CalendarDays,
  ChevronDown,
  Clock,
  Copy,
  Eye,
  Flame,
  Gauge,
  Layers,
  Loader2,
  Newspaper,
  PauseCircle,
  PlayCircle,
  RefreshCw,
  Search,
  ShieldAlert,
  SlidersHorizontal,
  Sparkles,
  Target,
  Trash2,
  TrendingDown,
  FileText,
  MessageSquare,
  ExternalLink,
  Brain,
  Archive,
} from 'lucide-react'
import {
  setupMonitoringTopic,
  getMonitoringTopicContent,
  getMonitoringTopics,
  getMonitoringTopicDebugRuns,
  deleteTopic,
  toggleTopicAutopilot,
} from '../services/api'
import {
  NEWS_MONITOR_HOSTS,
  NEWS_SOURCE_META,
  DEFAULT_NEWS_SOURCES_FOR_MONITORING,
  sortNewsHostsSelected,
} from '../constants/monitoringNewsSources'
import NewsSourceCombobox from '../components/common/NewsSourceCombobox'

function SentimentChip({ value }) {
  const s = (value || 'neutral').toLowerCase()
  if (s === 'negative') return <span className="rounded-full border border-rose-200 bg-rose-50 px-2 py-0.5 text-xs font-semibold text-rose-700">Tiêu cực</span>
  if (s === 'positive') return <span className="rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-xs font-semibold text-emerald-700">Tích cực</span>
  return <span className="rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 text-xs font-semibold text-amber-700">Trung lập</span>
}

function MetricTile({ icon: Icon, label, value, hint, tone = 'indigo' }) {
  const tones = {
    indigo: 'border-indigo-100 bg-indigo-50/70 text-indigo-700',
    emerald: 'border-emerald-100 bg-emerald-50/70 text-emerald-700',
    rose: 'border-rose-100 bg-rose-50/70 text-rose-700',
    amber: 'border-amber-100 bg-amber-50/70 text-amber-800',
    slate: 'border-slate-200 bg-white text-slate-700',
  }
  return (
    <div className={`rounded-2xl border p-4 shadow-sm ${tones[tone] || tones.slate}`}>
      <div className="mb-2 flex items-center gap-2 text-xs font-bold uppercase tracking-wide opacity-80">
        <Icon size={15} />
        {label}
      </div>
      <p className="text-2xl font-black tracking-tight text-slate-950">{value}</p>
      {hint && <p className="mt-1 text-xs font-medium text-slate-500">{hint}</p>}
    </div>
  )
}

function SentimentBar({ positive = 0, neutral = 0, negative = 0 }) {
  const total = Math.max(1, positive + neutral + negative)
  const positiveWidth = (positive / total) * 100
  const neutralWidth = (neutral / total) * 100
  const negativeWidth = (negative / total) * 100
  return (
    <div>
      <div className="flex h-3 overflow-hidden rounded-full bg-slate-200">
        <div className="bg-emerald-500" style={{ width: `${positiveWidth}%` }} />
        <div className="bg-slate-400" style={{ width: `${neutralWidth}%` }} />
        <div className="bg-rose-500" style={{ width: `${negativeWidth}%` }} />
      </div>
      <div className="mt-2 flex flex-wrap gap-3 text-[11px] font-semibold text-slate-500">
        <span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-emerald-500" />Tích cực {positive}</span>
        <span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-slate-400" />Trung lập {neutral}</span>
        <span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-rose-500" />Tiêu cực {negative}</span>
      </div>
    </div>
  )
}

function formatApiError(err) {
  const detail = err?.response?.data?.detail
  if (typeof detail === 'string' && detail.trim()) return detail
  if (Array.isArray(detail) && detail.length) {
    return detail
      .map((item) => (typeof item === 'string' ? item : (item?.msg || JSON.stringify(item))))
      .join(' | ')
  }
  if (detail && typeof detail === 'object') {
    try {
      return JSON.stringify(detail)
    } catch {
      /* empty */
    }
  }
  return err?.message || 'Không thể chạy giám sát báo điện tử lúc này.'
}

function newsSourceRow(host) {
  const m = NEWS_SOURCE_META[host] || {
    label: host,
    logo: (host || '?').slice(0, 2).toUpperCase(),
    color: 'from-slate-400 to-slate-600',
  }
  return { key: host, ...m, group: 'Báo điện tử' }
}

function topicArticlesWindow(t) {
  return Number(t?.recent_articles_7d ?? t?.recent_articles_24h ?? 0)
}

function topicCommentsWindow(t) {
  return Number(t?.recent_comments_7d ?? t?.recent_comments_24h ?? 0)
}

function topicNegativeRatioWindow(t) {
  const v = t?.negative_ratio_7d ?? t?.negative_ratio_24h
  return Number(v ?? 0)
}

const MonitoringTopicCard = memo(function MonitoringTopicCard({
  topicId,
  topicName,
  lastAutoCrawledAt,
  articlesCount,
  commentsCount,
  negativePct,
  autoMonitorEnabled,
  status,
  isActive,
  topicActionId,
  onSelect,
  onToggle,
  onDelete,
}) {
  const needsAttention = status === 'alert'
  const watching = status === 'watch'
  const riskBand = needsAttention || watching
  const pending = topicActionId === topicId
  return (
    <div
      onClick={() => onSelect({ topic_id: topicId, topic_name: topicName, auto_monitor_enabled: autoMonitorEnabled, status })}
      role="button"
      tabIndex={0}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault()
          onSelect({ topic_id: topicId, topic_name: topicName, auto_monitor_enabled: autoMonitorEnabled, status })
        }
      }}
      className={`group relative overflow-hidden rounded-2xl border p-4 text-left transition hover:-translate-y-0.5 hover:shadow-lg ${
        isActive ? 'border-indigo-300 bg-indigo-50 shadow-md shadow-indigo-100' : 'border-slate-200 bg-white hover:border-indigo-200'
      }`}
    >
      <div
        className={`absolute left-0 top-0 h-full w-1 ${needsAttention ? 'bg-rose-500' : watching ? 'bg-amber-500' : 'bg-emerald-500'}`}
      />
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="line-clamp-2 text-sm font-black text-slate-950">{topicName}</p>
          <p className="mt-1 text-xs text-slate-500">
            {lastAutoCrawledAt ? `Quét gần nhất ${new Date(lastAutoCrawledAt).toLocaleString('vi-VN')}` : 'Sẵn sàng quét tự động'}
          </p>
        </div>
        <span
          className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
            needsAttention
              ? 'bg-rose-100 text-rose-700'
              : watching
                ? 'bg-amber-100 text-amber-800'
                : 'bg-emerald-100 text-emerald-700'
          }`}
        >
          {needsAttention ? 'Cần chú ý' : watching ? 'Theo dõi' : autoMonitorEnabled ? 'Ổn định' : 'Tạm dừng'}
        </span>
      </div>
      <div className="mt-4 grid grid-cols-3 gap-2 text-xs">
        <div className="rounded-xl bg-slate-50 p-2 ring-1 ring-slate-100">
          <p className="text-slate-400">Bài 7 ngày</p>
          <p className="font-black text-slate-900">{articlesCount}</p>
        </div>
        <div className="rounded-xl bg-slate-50 p-2 ring-1 ring-slate-100">
          <p className="text-slate-400">BL 7 ngày</p>
          <p className="font-black text-slate-900">{commentsCount}</p>
        </div>
        <div className="rounded-xl bg-slate-50 p-2 ring-1 ring-slate-100">
          <p className="text-slate-400">Tiêu cực</p>
          <p className={`font-black ${riskBand ? 'text-rose-700' : 'text-slate-900'}`}>{negativePct.toFixed(1)}%</p>
        </div>
      </div>
      {articlesCount > 0 && commentsCount === 0 && (
        <p className="mt-2 text-[10px] font-medium leading-snug text-slate-500">
          Chưa có BL crawl — % tiêu cực phản ánh chủ yếu nhãn sentiment trên các bài báo.
        </p>
      )}
      <div className="mt-3 flex items-center justify-between text-xs font-bold text-indigo-600">
        <span className="inline-flex items-center gap-1">
          <Eye size={13} />
          Xem bài & bình luận
        </span>
        <ChevronDown size={14} className="-rotate-90 transition group-hover:translate-x-0.5" />
      </div>
      <div className="mt-3 flex flex-wrap gap-2 border-t border-slate-100 pt-3">
        <button
          type="button"
          onClick={(e) => onToggle({ topic_id: topicId, topic_name: topicName, auto_monitor_enabled: autoMonitorEnabled, status }, e)}
          disabled={pending}
          className={`inline-flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-[11px] font-black ${
            autoMonitorEnabled ? 'bg-amber-50 text-amber-700 hover:bg-amber-100' : 'bg-emerald-50 text-emerald-700 hover:bg-emerald-100'
          } disabled:opacity-60`}
        >
          {pending ? <Loader2 size={13} className="animate-spin" /> : autoMonitorEnabled ? <PauseCircle size={13} /> : <PlayCircle size={13} />}
          {autoMonitorEnabled ? 'Dừng cào' : 'Tiếp tục cào'}
        </button>
        <button
          type="button"
          onClick={(e) => onDelete({ topic_id: topicId, topic_name: topicName, auto_monitor_enabled: autoMonitorEnabled, status }, e)}
          disabled={pending}
          className="inline-flex items-center gap-1.5 rounded-xl bg-rose-50 px-3 py-1.5 text-[11px] font-black text-rose-700 hover:bg-rose-100 disabled:opacity-60"
        >
          <Trash2 size={13} />
          Xóa chủ đề
        </button>
      </div>
    </div>
  )
})

export default function NewsMonitor() {
  const TOPIC_PRESETS = [
    { id: 'policy-energy', label: 'Chính sách giá điện và năng lượng', query: 'chính sách giá điện, điều chỉnh giá điện, thị trường năng lượng', cluster: 'policy' },
    { id: 'policy-tax', label: 'Chính sách thuế và phí doanh nghiệp', query: 'chính sách thuế, ưu đãi thuế, nghĩa vụ thuế doanh nghiệp', cluster: 'policy' },
    { id: 'policy-real-estate-law', label: 'Chính sách đất đai và bất động sản', query: 'luật đất đai, chính sách bất động sản, quy hoạch nhà ở', cluster: 'policy' },
    { id: 'policy-health', label: 'Chính sách y tế công', query: 'chính sách y tế, bảo hiểm y tế, giá thuốc bệnh viện', cluster: 'policy' },
    { id: 'finance-banking', label: 'Ngân hàng và lãi suất', query: 'lãi suất, thanh khoản ngân hàng, nợ xấu, tín dụng', cluster: 'finance' },
    { id: 'finance-stock', label: 'Thị trường chứng khoán', query: 'chứng khoán, VN-Index, dòng tiền thị trường, cổ phiếu', cluster: 'finance' },
    { id: 'finance-fx-gold', label: 'Tỷ giá và giá vàng', query: 'tỷ giá USD, giá vàng, biến động thị trường tài chính', cluster: 'finance' },
    { id: 'finance-retail', label: 'Bán lẻ và sức mua tiêu dùng', query: 'bán lẻ, sức mua, giá cả, hành vi tiêu dùng', cluster: 'finance' },
    { id: 'society-education', label: 'Giáo dục và thi cử', query: 'giáo dục, thi cử, học phí, chất lượng trường học', cluster: 'society' },
    { id: 'society-labor', label: 'Lao động việc làm', query: 'lao động, việc làm, lương thưởng, nghỉ việc', cluster: 'society' },
    { id: 'society-healthcare', label: 'Sức khỏe cộng đồng', query: 'sức khỏe cộng đồng, bệnh dịch, quá tải y tế', cluster: 'society' },
    { id: 'society-traffic', label: 'Giao thông đô thị', query: 'ùn tắc giao thông, tai nạn, hạ tầng giao thông', cluster: 'society' },
    { id: 'society-environment', label: 'Môi trường và ô nhiễm', query: 'ô nhiễm môi trường, rác thải, chất lượng không khí', cluster: 'society' },
    { id: 'society-digital-crime', label: 'Tội phạm công nghệ cao', query: 'lừa đảo trực tuyến, tấn công mạng, an ninh số', cluster: 'society' },
    { id: 'custom', label: 'Tùy chỉnh chủ đề riêng', query: '', cluster: 'custom' },
  ]

  const [selectedPresetId, setSelectedPresetId] = useState(TOPIC_PRESETS[0].id)
  const [customTopicQuery, setCustomTopicQuery] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState(null)
  const [detail, setDetail] = useState(null)
  const [articleSearch, setArticleSearch] = useState('')
  const [commentSearch, setCommentSearch] = useState('')
  const [lastRunMeta, setLastRunMeta] = useState(null)
  const [monitoredTopics, setMonitoredTopics] = useState([])
  const [topicsLoading, setTopicsLoading] = useState(false)
  const [activeTopicId, setActiveTopicId] = useState(null)
  const [topicContentLoading, setTopicContentLoading] = useState(false)
  const [topicActionId, setTopicActionId] = useState(null)
  const [crawlRuns, setCrawlRuns] = useState([])
  const [articleSort, setArticleSort] = useState('priority')
  const [articleSentimentFilter, setArticleSentimentFilter] = useState('all')
  const [articleSourceFilter, setArticleSourceFilter] = useState('all')
  const [commentSentimentFilter, setCommentSentimentFilter] = useState('all')
  const [briefCopied, setBriefCopied] = useState(false)
  const [articleRiskFilter, setArticleRiskFilter] = useState('all')
  const [mentionFilter, setMentionFilter] = useState('all')
  const [triageView, setTriageView] = useState('active')
  const [triage, setTriage] = useState(() => ({ read: {}, important: {}, needs_reply: {}, archived: {} }))
  const [selectedNewsHosts, setSelectedNewsHosts] = useState(() => [...DEFAULT_NEWS_SOURCES_FOR_MONITORING])
  const [, startTopicsTransition] = useTransition()

  const activePreset = useMemo(
    () => TOPIC_PRESETS.find((p) => p.id === selectedPresetId) || TOPIC_PRESETS[0],
    [selectedPresetId],
  )

  const effectiveTopicQuery = useMemo(() => {
    if (activePreset.id === 'custom') return customTopicQuery.trim()
    return activePreset.query
  }, [activePreset, customTopicQuery])

  const monitoringTopicName = useMemo(() => {
    if (activePreset.id === 'custom') {
      const q = customTopicQuery.trim()
      if (!q) return 'Chủ đề tùy chỉnh'
      return q.length > 85 ? `${q.slice(0, 82)}…` : q
    }
    return activePreset.label
  }, [activePreset, customTopicQuery])

  const newsSourceOptions = useMemo(
    () => NEWS_MONITOR_HOSTS.map((host) => ({ ...newsSourceRow(host), value: host, domain: host })),
    [],
  )

  const loadMonitoringTopics = useCallback(async () => {
    setTopicsLoading(true)
    try {
      const rows = await getMonitoringTopics({ include_paused: true })
      const list = Array.isArray(rows) ? rows : []
      startTopicsTransition(() => setMonitoredTopics(list))
    } catch {
      startTopicsTransition(() => setMonitoredTopics([]))
    } finally {
      setTopicsLoading(false)
    }
  }, [startTopicsTransition])

  useEffect(() => {
    void loadMonitoringTopics()
  }, [loadMonitoringTopics])

  useEffect(() => {
    if (!activeTopicId) return
    try {
      const raw = localStorage.getItem(`nm_triage_v1_${activeTopicId}`)
      if (raw) {
        const p = JSON.parse(raw)
        setTriage({
          read: p.read || {},
          important: p.important || {},
          needs_reply: p.needs_reply || {},
          archived: p.archived || {},
        })
      } else {
        setTriage({ read: {}, important: {}, needs_reply: {}, archived: {} })
      }
    } catch {
      setTriage({ read: {}, important: {}, needs_reply: {}, archived: {} })
    }
  }, [activeTopicId])

  useEffect(() => {
    if (!activeTopicId) return
    try {
      localStorage.setItem(`nm_triage_v1_${activeTopicId}`, JSON.stringify(triage))
    } catch {
      /* ignore */
    }
  }, [activeTopicId, triage])

  const openMonitoringTopic = useCallback(async (topic) => {
    if (!topic?.topic_id) return
    setActiveTopicId(topic.topic_id)
    setTopicContentLoading(true)
    setError('')
    setResult(null)
    setArticleSearch('')
    setCommentSearch('')
    setArticleSort('priority')
    setArticleSentimentFilter('all')
    setArticleSourceFilter('all')
    setCommentSentimentFilter('all')
    try {
      const [topicDetail, debugRuns] = await Promise.all([
        getMonitoringTopicContent(topic.topic_id, {
          days: 7,
          article_limit: 30,
          comment_limit: 100,
        }),
        getMonitoringTopicDebugRuns(topic.topic_id, { limit: 5 }).catch(() => []),
      ])
      setDetail(topicDetail)
      setCrawlRuns(Array.isArray(debugRuns) ? debugRuns : [])
      setLastRunMeta({
        cluster: 'society',
        topicLabel: topic.topic_name,
        sources: [],
      })
    } catch (err) {
      setError(formatApiError(err))
    } finally {
      setTopicContentLoading(false)
    }
  }, [])

  const handleToggleTopicMonitoring = useCallback(async (topic, e) => {
    e?.stopPropagation()
    if (!topic?.topic_id) return
    setTopicActionId(topic.topic_id)
    setError('')
    try {
      await toggleTopicAutopilot(topic.topic_id)
      await loadMonitoringTopics()
    } catch (err) {
      setError(formatApiError(err))
    } finally {
      setTopicActionId(null)
    }
  }, [loadMonitoringTopics])

  const handleDeleteMonitoringTopic = useCallback(async (topic, e) => {
    e?.stopPropagation()
    if (!topic?.topic_id) return
    const ok = window.confirm(`Xóa chủ đề "${topic.topic_name}" khỏi danh sách giám sát? Dữ liệu chủ đề sẽ không còn hiển thị trong màn này.`)
    if (!ok) return
    setTopicActionId(topic.topic_id)
    setError('')
    try {
      await deleteTopic(topic.topic_id)
      if (activeTopicId === topic.topic_id) {
        setActiveTopicId(null)
        setDetail(null)
        setResult(null)
        setCrawlRuns([])
      }
      await loadMonitoringTopics()
    } catch (err) {
      setError(formatApiError(err))
    } finally {
      setTopicActionId(null)
    }
  }, [activeTopicId, loadMonitoringTopics])

  const buildExpertExplanation = ({ cluster, trend, articlesCount, commentsCount, topicLabel }) => {
    const ratio = trend?.ratio || {}
    const negativeRatio = Number(ratio.negative || 0)
    const dominant = String(trend?.dominant_sentiment || 'neutral').toLowerCase()

    const common = {
      context: `Dữ liệu hiện tại: ${articlesCount} bài báo, ${commentsCount} bình luận thu được, xu hướng chính: ${dominant}.`,
      risk: negativeRatio >= 40
        ? 'Rủi ro truyền thông đang cao, cần hành động trong 24 giờ.'
        : negativeRatio >= 25
          ? 'Rủi ro đang tăng, cần theo dõi sát và tạo thông điệp thống nhất.'
          : 'Rủi ro đang trong ngưỡng kiểm soát, tiếp tục theo dõi chu kỳ hàng ngày.',
    }

    if (cluster === 'policy') {
      return {
        title: 'Bản giải thích chuyên gia - Cụm Chính sách',
        summary: `${topicLabel}: tác động truyền thông phụ thuộc vào độ rõ ràng của thông tin và tốc độ phản hồi chính thống.`,
        details: [
          common.context,
          'Người đọc quan tâm nhất đến tính minh bạch, đối tượng bị ảnh hưởng và mốc thời gian áp dụng.',
          common.risk,
        ],
        actions: [
          'Công bố thông điệp 3 lớp: lý do - tác động - lộ trình.',
          'Tạo bộ Q&A ngắn gọn cho các câu hỏi nhạy cảm.',
          'Theo dõi nhóm bài báo có độ lan tỏa cao để phản hồi ưu tiên.',
        ],
      }
    }
    if (cluster === 'finance') {
      return {
        title: 'Bản giải thích chuyên gia - Cụm Tài chính',
        summary: `${topicLabel}: tâm lý thị trường phản ứng nhanh với thông tin về lãi suất, tỷ giá, thanh khoản và dự báo lợi nhuận.`,
        details: [
          common.context,
          'Nhóm độc giả tài chính thường nhạy với từ khóa "rủi ro", "suy giảm", "thua lỗ", "áp lực".',
          common.risk,
        ],
        actions: [
          'Cung cấp thêm dữ liệu đối chiếu (quarter-over-quarter, year-over-year).',
          'Xác định 3 luận điểm để giảm bất định của nhà đầu tư/người dùng.',
          'Đồng bộ thông điệp giữa bộ phận PR, IR và CSKH.',
        ],
      }
    }
    return {
      title: 'Bản giải thích chuyên gia - Cụm Xã hội',
      summary: `${topicLabel}: đối thoại cộng đồng thường phát sinh quanh sự công bằng, an toàn và chất lượng sống.`,
      details: [
        common.context,
        'Nhóm chủ đề xã hội cần ưu tiên nguồn tin xác thực và cách diễn đạt thận trọng, tránh gây hiểu lầm.',
        common.risk,
      ],
      actions: [
        'Nhận diện 5 vấn đề được nhắc đến nhiều nhất để ưu tiên phản hồi.',
        'Dùng thông điệp đồng cảm + dữ liệu thực tế + cam kết hành động cụ thể.',
        'Theo dõi biến động sentiment theo ngày để đo hiệu quả truyền thông.',
      ],
    }
  }

  const runMonitoring = async (e) => {
    e.preventDefault()
    if (!effectiveTopicQuery.trim()) {
      setError('Vui lòng chọn chủ đề có sẵn hoặc nhập từ khóa ở chế độ tùy chỉnh.')
      return
    }

    setLoading(true)
    setError('')
    try {
      const sourcesPayload = sortNewsHostsSelected(selectedNewsHosts)
      const payload = {
        topic_name: monitoringTopicName,
        topic_query: effectiveTopicQuery.trim(),
        platforms: ['news'],
        news_sources: sourcesPayload,
        include_foreign_news: false,
        auto_monitor_enabled: true,
        auto_monitor_interval_minutes: 15,
        crawl_comments: true,
        comment_limit: 60,
        max_urls: 30,
      }

      const setup = await setupMonitoringTopic(payload, { timeoutMs: 600000 })
      setResult(setup)
      setActiveTopicId(setup.topic_id)
      setLastRunMeta({
        cluster: activePreset.cluster === 'custom' ? 'society' : activePreset.cluster,
        topicLabel: monitoringTopicName,
        sources: sourcesPayload,
      })

      const topicDetail = await getMonitoringTopicContent(setup.topic_id, {
        days: 7,
        article_limit: 30,
        comment_limit: 100,
      })
      setDetail(topicDetail)
      getMonitoringTopicDebugRuns(setup.topic_id, { limit: 5 })
        .then((rows) => setCrawlRuns(Array.isArray(rows) ? rows : []))
        .catch(() => setCrawlRuns([]))
      loadMonitoringTopics()
    } catch (err) {
      setError(formatApiError(err))
    } finally {
      setLoading(false)
    }
  }

  const rawArticles = detail?.articles || []
  const rawComments = detail?.comments || []
  const sourceOptions = [...new Set(rawArticles.map((a) => a.source).filter(Boolean))]
  const topicKeywords = Array.isArray(detail?.overview?.top_keywords) ? detail.overview.top_keywords : []

  const toggleTriageField = (articleId, field) => {
    if (articleId == null) return
    setTriage((prev) => {
      const map = { ...(prev[field] || {}) }
      if (map[articleId]) delete map[articleId]
      else map[articleId] = true
      return { ...prev, [field]: map }
    })
  }

  const whyLine = (a) => {
    const s = String(a.sentiment || '').toLowerCase()
    const cc = Number(a.comments_count || 0)
    if (s === 'negative') return 'Ưu tiên: sentiment bài tiêu cực — cần ngữ cảnh trước khi phản hồi.'
    if (cc >= 10) return 'Nhiều bình luận: dư luận đang sôi — đọc nhanh thread công khai.'
    if (cc > 0) return 'Có tín hiệu độc giả — theo dõi thêm 12–24h.'
    return 'Theo dõi: ít tương tác công khai trên bài này.'
  }

  const articleRiskHeuristic = (a) => {
    const s = String(a.sentiment || '').toLowerCase()
    const cc = Number(a.comments_count || 0)
    if (s === 'negative' && cc >= 5) return { label: 'Cao', tone: 'rose' }
    if (s === 'negative' || cc >= 8) return { label: 'Chú ý', tone: 'amber' }
    if (s === 'positive') return { label: 'Cơ hội', tone: 'emerald' }
    return { label: 'Theo dõi', tone: 'slate' }
  }

  const articles = rawArticles
    .filter((a) => {
      const q = articleSearch.trim().toLowerCase()
      const hay = `${a.title || ''} ${a.summary || ''} ${a.source || ''}`.toLowerCase()
      const matchesSearch = !q || hay.includes(q)
      const matchesSentiment = articleSentimentFilter === 'all' || String(a.sentiment || 'neutral').toLowerCase() === articleSentimentFilter
      const matchesSource = articleSourceFilter === 'all' || a.source === articleSourceFilter
      const matchesRisk =
        articleRiskFilter === 'all'
        || (articleRiskFilter === 'attention'
          && (String(a.sentiment || '').toLowerCase() === 'negative' || Number(a.comments_count || 0) >= 8))
        || (articleRiskFilter === 'negative_only' && String(a.sentiment || '').toLowerCase() === 'negative')
      const hayM = `${a.title || ''} ${a.summary || ''}`.toLowerCase()
      const kws = topicKeywords.map((k) => String(k).toLowerCase()).filter(Boolean)
      const matchesMention =
        mentionFilter === 'all' || (kws.length > 0 && kws.some((k) => k.length > 1 && hayM.includes(k)))
      const id = a.article_id
      const isArch = triage.archived && triage.archived[id]
      const matchesTriage =
        triageView === 'all'
        || (triageView === 'active' && !isArch)
        || (triageView === 'archived' && isArch)
      return (
        matchesSearch
        && matchesSentiment
        && matchesSource
        && matchesRisk
        && matchesMention
        && matchesTriage
      )
    })
    .sort((a, b) => {
      if (articleSort === 'comments') return Number(b.comments_count || 0) - Number(a.comments_count || 0)
      if (articleSort === 'newest') return new Date(b.published_at || 0) - new Date(a.published_at || 0)
      if (articleSort === 'negative') {
        const score = (item) => (String(item.sentiment || '').toLowerCase() === 'negative' ? 100 : 0) + Number(item.comments_count || 0)
        return score(b) - score(a)
      }
      const priority = (item) => {
        const sentimentBoost = String(item.sentiment || '').toLowerCase() === 'negative' ? 80 : 0
        return sentimentBoost + Number(item.comments_count || 0) * 6 + (item.summary ? 10 : 0)
      }
      return priority(b) - priority(a)
    })

  const comments = rawComments.filter((c) => {
    const q = commentSearch.trim().toLowerCase()
    const hay = `${c.comment_text || ''} ${c.username || ''} ${c.article_title || ''}`.toLowerCase()
    const matchesSearch = !q || hay.includes(q)
    const matchesSentiment = commentSentimentFilter === 'all' || String(c.sentiment || 'neutral').toLowerCase() === commentSentimentFilter
    return matchesSearch && matchesSentiment
  })

  const negativeComments = rawComments.filter((c) => String(c.sentiment || '').toLowerCase() === 'negative').length
  const positiveComments = rawComments.filter((c) => String(c.sentiment || '').toLowerCase() === 'positive').length
  const neutralComments = rawComments.filter((c) => String(c.sentiment || '').toLowerCase() === 'neutral').length
  const negativeRatio = rawComments.length ? (negativeComments / rawComments.length) * 100 : 0
  const activeTopic = monitoredTopics.find((topic) => topic.topic_id === activeTopicId)
  const coverageRatio = rawArticles.length ? Math.round((rawArticles.filter((a) => Number(a.comments_count || 0) > 0).length / rawArticles.length) * 100) : 0
  const topNegativeComments = rawComments
    .filter((c) => String(c.sentiment || '').toLowerCase() === 'negative')
    .slice(0, 3)
  const sourceBreakdown = rawArticles.reduce((acc, article) => {
    const source = article.source || 'unknown'
    acc[source] = (acc[source] || 0) + 1
    return acc
  }, {})
  const topSources = Object.entries(sourceBreakdown)
    .sort((a, b) => b[1] - a[1])
    .slice(0, 4)
  const riskLevel = negativeRatio >= 40 ? 'critical' : negativeRatio >= 25 ? 'watch' : 'healthy'
  const riskCopy = {
    critical: {
      label: 'Rủi ro cao',
      title: 'Cần ưu tiên xử lý trong ngày',
      description: 'Tỷ lệ bình luận tiêu cực đang vượt ngưỡng an toàn. Nên rà soát bài gây tranh luận và chuẩn bị thông điệp phản hồi.',
    },
    watch: {
      label: 'Theo dõi sát',
      title: 'Có dấu hiệu cần quan sát',
      description: 'Dư luận bắt đầu có tín hiệu tiêu cực. Nên theo dõi nhóm bài nhiều comment và cập nhật dữ liệu ở chu kỳ tiếp theo.',
    },
    healthy: {
      label: 'Ổn định',
      title: 'Chưa có bất thường lớn',
      description: 'Tín hiệu hiện tại nằm trong vùng kiểm soát. Có thể tiếp tục theo dõi tự động và đọc các bài nổi bật.',
    },
  }[riskLevel]
  const priorityArticles = [...rawArticles]
    .sort((a, b) => {
      const score = (item) => (String(item.sentiment || '').toLowerCase() === 'negative' ? 80 : 0) + Number(item.comments_count || 0) * 6
      return score(b) - score(a)
    })
    .slice(0, 3)
  const negArticleCount = rawArticles.filter((a) => String(a.sentiment || '').toLowerCase() === 'negative').length
  const executiveThree = detail
    ? (() => {
        const top = priorityArticles[0]
        const riskLine = negativeRatio >= 25
          ? `Hôm nay: ~${negativeRatio.toFixed(0)}% bình luận tiêu cực, ${negArticleCount} bài gắn sentiment tiêu cực — ưu tiên kiểm soát kịch bản.`
          : `Hôm nay: tín hiệu chưa “đỉnh” tiêu cực; vẫn cần đọc 1–2 bài nóng theo ưu tiên hệ thống.`
        const priLine = top
          ? `Bài ưu tiên: «${top.title}» (${top.source || 'nguồn'}) — vì mức ưu tiên (sentiment/comment) trong bộ dữ liệu hiện tại.`
          : 'Bài ưu tiên: chưa xác định — tăng số bài/đổi từ khóa hoặc mở rộng 7–14 ngày nếu phù hợp.'
        const nextLine = negativeRatio >= 30
          ? 'Việc tiếp: đọc nhanh bài ưu tiên → ghi 3 dòng tình huống → tạo/dùng từ khóa cảnh báo trên cùng chủ đề.'
          : 'Việc tiếp: cập nhật Digest, giữ tần quét, ghi lại 1 câu tóm tắt cho sếp/team khi tài nguyên hẹp.'
        return [riskLine, priLine, nextLine]
      })()
    : null
  const dailyBrief = detail ? [
    `Bản tin nhanh - ${detail.topic_name || activeTopic?.topic_name || 'Chủ đề đang chọn'}`,
    `Mức rủi ro: ${riskCopy.label}. ${riskCopy.title}.`,
    `Dữ liệu: ${rawArticles.length} bài báo, ${rawComments.length} bình luận, tiêu cực ${negativeRatio.toFixed(1)}%, bài có comment ${coverageRatio}%.`,
    priorityArticles.length ? `Bài cần đọc trước: ${priorityArticles.map((a) => a.title).join(' | ')}` : 'Bài cần đọc trước: chưa có dữ liệu.',
    topNegativeComments.length ? `Bình luận tiêu cực nổi bật: ${topNegativeComments.map((c) => c.comment_text).join(' | ')}` : 'Bình luận tiêu cực nổi bật: chưa có.',
    `Khuyến nghị: ${negativeRatio >= 25 ? 'chuẩn bị thông điệp phản hồi và rà soát bài nhiều bình luận.' : 'duy trì theo dõi tự động, đọc bài có nhiều comment nhất.'}`,
  ].join('\n') : ''
  const copyDailyBrief = async () => {
    if (!dailyBrief) return
    try {
      await navigator.clipboard.writeText(dailyBrief)
      setBriefCopied(true)
      window.setTimeout(() => setBriefCopied(false), 1800)
    } catch {
      setError('Không copy được bản tin nhanh trên trình duyệt hiện tại.')
    }
  }
  const latestCrawlRun = crawlRuns[0] || null
  const crawlSuccessRate = latestCrawlRun?.selected_urls_count
    ? Math.round((Number(latestCrawlRun.crawled_success_count || 0) / Number(latestCrawlRun.selected_urls_count || 1)) * 100)
    : 0
  const coreInsight = detail?.overview?.core_intelligence || null
  const monitoringTotals = monitoredTopics.reduce((acc, topic) => {
    const neg = topicNegativeRatioWindow(topic)
    const st = topic.status || 'stable'
    const risky = neg >= 30 || st === 'alert' || st === 'watch'
    return {
      articles: acc.articles + topicArticlesWindow(topic),
      comments: acc.comments + topicCommentsWindow(topic),
      risky: acc.risky + (risky ? 1 : 0),
    }
  }, { articles: 0, comments: 0, risky: 0 })
  const aiNewsBrief = detail ? {
    headline: negativeRatio >= 30
      ? 'Có tín hiệu rủi ro truyền thông cần đọc trước.'
      : rawArticles.length > 0
        ? 'Dòng tin đang được theo dõi ổn định.'
        : 'Chưa đủ dữ liệu báo chí để tạo brief.',
    risks: priorityArticles.filter(a => String(a.sentiment || '').toLowerCase() === 'negative').slice(0, 3),
    actions: negativeRatio >= 25
      ? ['Đọc trước các bài nhiều bình luận tiêu cực.', 'Chuẩn bị thông điệp phản hồi/FAQ nếu chủ đề liên quan trực tiếp đến thương hiệu.', 'Theo dõi thêm bài cùng chủ đề trong 24 giờ tới.']
      : ['Duy trì vòng quét tự động.', 'Đưa bài tích cực hoặc trung lập quan trọng vào báo cáo nếu phù hợp.'],
  } : null

  const expertInsight = useMemo(() => {
    if (!result || !lastRunMeta) return null
    return buildExpertExplanation({
      cluster: lastRunMeta.cluster,
      trend: result.community_trend,
      articlesCount: Number(result.articles_count || 0),
      commentsCount: Number(result.comments_count || 0),
      topicLabel: lastRunMeta.topicLabel,
    })
  }, [result, lastRunMeta])

  return (
    <div className="animate-fade-in space-y-8">
      <div className="relative overflow-hidden rounded-[2rem] border border-indigo-100 bg-slate-950 p-6 text-white shadow-xl shadow-indigo-950/10">
        <div className="absolute -right-24 -top-24 h-72 w-72 rounded-full bg-indigo-500/30 blur-3xl" />
        <div className="absolute bottom-0 left-1/3 h-40 w-80 rounded-full bg-cyan-400/10 blur-3xl" />
        <div className="relative grid gap-6 lg:grid-cols-[1.35fr_0.65fr]">
          <div>
            <div className="mb-4 inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/10 px-3 py-1.5 text-xs font-semibold text-indigo-100 backdrop-blur">
              <Activity size={14} />
              Trung tâm giám sát truyền thông báo chí tự động
            </div>
            <h1 className="max-w-3xl text-3xl font-black leading-tight tracking-tight md:text-4xl">
              Phát hiện chủ đề nóng, đọc nhanh bài báo, đo phản ứng độc giả trong một màn hình
            </h1>
            <p className="mt-3 max-w-3xl text-sm leading-6 text-slate-300">
              Hệ thống crawl bài mới, tóm tắt nội dung, gom bình luận công khai và cảnh báo tín hiệu tiêu cực theo từng chủ đề để đội truyền thông phản ứng sớm hơn.
            </p>
            <div className="mt-5 flex flex-wrap gap-2">
              <span className="rounded-full bg-white/10 px-3 py-1.5 text-xs font-semibold text-white ring-1 ring-white/15">Tối đa 50 bài/chủ đề</span>
              <span className="rounded-full bg-white/10 px-3 py-1.5 text-xs font-semibold text-white ring-1 ring-white/15">Tóm tắt tự động</span>
              <span className="rounded-full bg-white/10 px-3 py-1.5 text-xs font-semibold text-white ring-1 ring-white/15">Phân tích comment</span>
              <span className="rounded-full bg-white/10 px-3 py-1.5 text-xs font-semibold text-white ring-1 ring-white/15">Gợi ý hành động</span>
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3 self-end">
            <div className="rounded-2xl border border-white/10 bg-white/10 p-4 backdrop-blur">
              <p className="text-xs text-slate-300">Chủ đề theo dõi</p>
              <p className="mt-1 text-3xl font-black">{monitoredTopics.length}</p>
            </div>
            <div className="rounded-2xl border border-white/10 bg-white/10 p-4 backdrop-blur">
              <p className="text-xs text-slate-300">Bài (7 ngày)</p>
              <p className="mt-1 text-3xl font-black">{monitoringTotals.articles}</p>
            </div>
            <div className="rounded-2xl border border-white/10 bg-white/10 p-4 backdrop-blur">
              <p className="text-xs text-slate-300">BL (7 ngày)</p>
              <p className="mt-1 text-3xl font-black">{monitoringTotals.comments}</p>
            </div>
            <div className="rounded-2xl border border-rose-300/20 bg-rose-500/15 p-4 backdrop-blur">
              <p className="text-xs text-rose-100">Chủ đề rủi ro</p>
              <p className="mt-1 text-3xl font-black">{monitoringTotals.risky}</p>
            </div>
          </div>
        </div>
      </div>

      <div className="grid gap-3 md:grid-cols-3">
        <div className="rounded-2xl border border-cyan-100 bg-cyan-50 p-4 shadow-sm">
          <div className="mb-2 flex items-center gap-2 text-cyan-800">
            <BellRing size={16} />
            <h3 className="text-sm font-black">Morning Brief</h3>
          </div>
          <p className="text-sm leading-6 text-slate-700">Mỗi sáng mở hệ thống để biết chủ đề nào nóng, bài nào cần đọc trước và sentiment đang đi theo hướng nào.</p>
        </div>
        <div className="rounded-2xl border border-rose-100 bg-rose-50 p-4 shadow-sm">
          <div className="mb-2 flex items-center gap-2 text-rose-800">
            <ShieldAlert size={16} />
            <h3 className="text-sm font-black">Cảnh báo rủi ro</h3>
          </div>
          <p className="text-sm leading-6 text-slate-700">Ưu tiên bài có nhiều bình luận tiêu cực để đội PR/CSKH phản hồi trước khi câu chuyện lan rộng.</p>
        </div>
        <div className="rounded-2xl border border-indigo-100 bg-indigo-50 p-4 shadow-sm">
          <div className="mb-2 flex items-center gap-2 text-indigo-800">
            <Target size={16} />
            <h3 className="text-sm font-black">Tối ưu vận hành</h3>
          </div>
          <p className="text-sm leading-6 text-slate-700">Dừng cào chủ đề hết quan tâm, xóa chủ đề cũ và tập trung tài nguyên vào vấn đề đang ảnh hưởng thật.</p>
        </div>
      </div>

      {aiNewsBrief && (
        <section className="rounded-3xl border border-indigo-100 bg-gradient-to-br from-indigo-50 to-white p-5 shadow-sm">
          <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
            <div>
              <p className="text-xs font-black uppercase tracking-[0.18em] text-indigo-500">AI News Brief</p>
              <h2 className="mt-2 text-xl font-black text-slate-950">{aiNewsBrief.headline}</h2>
              <p className="mt-2 text-sm leading-6 text-slate-600">
                {rawArticles.length} bài báo, {rawComments.length} bình luận, tỷ lệ tiêu cực {negativeRatio.toFixed(1)}%. Hệ thống ưu tiên bài có nhiều phản ứng tiêu cực và nguồn có độ phủ cao.
              </p>
            </div>
            <button onClick={copyDailyBrief} type="button" className="inline-flex items-center gap-2 rounded-2xl border border-indigo-200 bg-white px-4 py-2 text-sm font-bold text-indigo-700 hover:bg-indigo-50">
              <Copy size={15} /> {briefCopied ? 'Đã copy' : 'Copy brief'}
            </button>
          </div>
          <div className="mt-4 grid gap-3 lg:grid-cols-2">
            <div className="rounded-2xl border border-rose-100 bg-rose-50 p-4">
              <p className="text-xs font-black uppercase tracking-wide text-rose-700">Bài cần đọc trước</p>
              <ul className="mt-2 space-y-2 text-sm font-semibold leading-6 text-rose-950">
                {(aiNewsBrief.risks.length ? aiNewsBrief.risks : priorityArticles.slice(0, 3)).map((a, idx) => <li key={idx}>- {a.title}</li>)}
              </ul>
            </div>
            <div className="rounded-2xl border border-emerald-100 bg-emerald-50 p-4">
              <p className="text-xs font-black uppercase tracking-wide text-emerald-700">Hành động đề xuất</p>
              <ul className="mt-2 space-y-2 text-sm font-semibold leading-6 text-emerald-950">
                {aiNewsBrief.actions.map((item, idx) => <li key={idx}>- {item}</li>)}
              </ul>
            </div>
          </div>
        </section>
      )}

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
          {error}
        </div>
      )}

      <form onSubmit={runMonitoring} className="rounded-[1.75rem] border border-slate-200 bg-white p-5 shadow-sm">
        <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-black text-slate-950">Thiết lập vòng quét mới</h2>
            <p className="mt-1 text-sm text-slate-500">
              Chọn chủ đề, từ khóa và <span className="font-semibold text-slate-700">nguồn báo</span> (mặc định Tuổi Trẻ); autopilot tiếp tục thu thập bài mới theo đúng nguồn đã chọn.
            </p>
          </div>
          <div className="inline-flex items-center gap-2 rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1.5 text-xs font-bold text-emerald-700">
            <Clock size={14} />
            Auto-monitor 15 phút/lần
          </div>
        </div>

        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          <div className="lg:col-span-5">
            <label className="mb-1.5 block text-xs font-semibold uppercase tracking-wide text-slate-500">Chủ đề giám sát</label>
            <select
              value={selectedPresetId}
              onChange={(e) => setSelectedPresetId(e.target.value)}
              className="w-full rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm font-semibold text-slate-800 focus:border-indigo-300 focus:bg-white focus:outline-none"
            >
              {TOPIC_PRESETS.map((opt) => (
                <option key={opt.id} value={opt.id}>{opt.label}</option>
              ))}
            </select>
          </div>
          <div className="lg:col-span-7">
            <label className="mb-1.5 block text-xs font-semibold uppercase tracking-wide text-slate-500">Từ khóa thực thi</label>
            {activePreset.id === 'custom' ? (
              <input
                value={customTopicQuery}
                onChange={(e) => setCustomTopicQuery(e.target.value)}
                placeholder="Nhập chủ đề tùy chỉnh..."
                className="w-full rounded-2xl border border-slate-200 bg-white px-4 py-3 text-sm focus:border-indigo-300 focus:outline-none"
              />
            ) : (
              <div className="rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm font-medium text-slate-700">
                {activePreset.query}
              </div>
            )}
          </div>

          <div className="lg:col-span-12">
            <label className="mb-1.5 block text-xs font-semibold uppercase tracking-wide text-slate-500">Nguồn báo (chọn nhiều — giữ ít nhất một)</label>
            <div className="rounded-2xl border border-indigo-100 bg-indigo-50/50 px-4 py-3">
              <NewsSourceCombobox
                options={newsSourceOptions}
                selectedValues={selectedNewsHosts}
                onChange={(next) => {
                  const ordered = sortNewsHostsSelected(next)
                  if (ordered.length === 0) return
                  setSelectedNewsHosts(ordered)
                }}
                placeholder="Tất cả nguồn"
                multi
                minSelected={1}
                storageKey="news_monitor_selected_sources_v1"
              />
              <p className="mt-2 text-xs text-slate-600">
                Payload <code className="rounded bg-white/80 px-1 py-0.5 font-mono text-[10px] text-slate-800">news_sources</code>{' '}
                được sắp xếp bằng <span className="font-semibold">sortNewsHostsSelected</span>. Subdomain (*.vnexpress.net, …) lọc theo host đã chọn.
              </p>
            </div>
          </div>
        </div>
        <button
          type="submit"
          disabled={loading}
          className="mt-5 inline-flex items-center gap-2 rounded-2xl bg-gradient-to-r from-indigo-600 to-blue-600 px-5 py-3 text-sm font-black text-white shadow-lg shadow-indigo-200 hover:from-indigo-700 hover:to-blue-700 disabled:opacity-60"
        >
          {loading ? <Loader2 size={16} className="animate-spin" /> : <TrendingDown size={16} />}
          Chạy giám sát báo chí chuyên sâu
        </button>
      </form>

      {result && (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
          <MetricTile icon={FileText} label="Bài đã crawl" value={result.articles_count || 0} hint="Lưu tối đa 50 bài/chủ đề" tone="indigo" />
          <MetricTile icon={MessageSquare} label="Bình luận" value={result.comments_count || 0} hint="Comment công khai đã thu thập" tone="emerald" />
          <MetricTile icon={ShieldAlert} label="Sentiment chính" value={(result.community_trend?.dominant_sentiment || 'neutral').toUpperCase()} hint="Tổng hợp từ nội dung và comment" tone="amber" />
          <MetricTile icon={Sparkles} label="Gợi ý hành động" value={(result.suggestions || []).length} hint="Khuyến nghị cho vận hành" tone="rose" />
        </div>
      )}

      {result?.community_trend?.summary && (
        <div className="rounded-[1.75rem] border border-indigo-200 bg-gradient-to-br from-indigo-50 via-white to-blue-50 p-5 shadow-sm">
          <div className="flex items-center gap-2 text-indigo-800">
            <Flame size={17} />
            <h2 className="text-sm font-black">Phân tích xu hướng tổng quan</h2>
          </div>
          <p className="mt-2 text-sm leading-relaxed text-slate-700">{result.community_trend.summary}</p>
          {(result.suggestions || []).length > 0 && (
            <div className="mt-4 grid gap-2 md:grid-cols-2">
              {result.suggestions.slice(0, 5).map((s, idx) => (
                <p key={`${idx}-${s}`} className="rounded-xl border border-indigo-100 bg-white px-3 py-2 text-sm text-slate-700">- {s}</p>
              ))}
            </div>
          )}
        </div>
      )}

      {expertInsight && (
        <div className="rounded-2xl border border-blue-200 bg-blue-50/50 p-5">
          <div className="mb-2 flex items-center gap-2 text-blue-800">
            <Brain size={16} />
            <h2 className="text-sm font-semibold">{expertInsight.title}</h2>
          </div>
          <p className="text-sm font-semibold text-slate-800">{expertInsight.summary}</p>
          <div className="mt-2 space-y-1 text-sm text-slate-700">
            {expertInsight.details.map((d, idx) => <p key={`d-${idx}`}>- {d}</p>)}
          </div>
          <div className="mt-3 rounded-xl border border-blue-200 bg-white p-3">
            <p className="text-xs font-semibold uppercase tracking-wide text-blue-700">Khuyến nghị hành động ưu tiên</p>
            <div className="mt-1 space-y-1 text-sm text-slate-700">
              {expertInsight.actions.map((a, idx) => <p key={`a-${idx}`}>- {a}</p>)}
            </div>
          </div>
        </div>
      )}

      <div className="rounded-[1.75rem] border border-slate-200 bg-white p-5 shadow-sm">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="inline-flex items-center gap-2 rounded-full bg-orange-50 px-3 py-1 text-xs font-bold text-orange-700">
              <Flame size={14} />
              Trending topics
            </div>
            <h2 className="mt-2 text-xl font-black text-slate-950">Chủ đề người dùng đang quan tâm</h2>
            <p className="mt-1 text-sm text-slate-500">Chọn một chủ đề để mở nhanh bài báo, bình luận và tín hiệu rủi ro trong 7 ngày gần nhất.</p>
          </div>
          <button
            type="button"
            onClick={loadMonitoringTopics}
            disabled={topicsLoading}
            className="inline-flex items-center gap-2 rounded-xl border border-slate-200 px-3 py-2 text-xs font-bold text-slate-600 hover:bg-slate-50 disabled:opacity-60"
          >
            {topicsLoading ? <Loader2 size={14} className="animate-spin" /> : <RefreshCw size={14} />}
            Làm mới
          </button>
        </div>
        {monitoredTopics.length > 0 ? (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
            {monitoredTopics.map((topic) => (
              <MonitoringTopicCard
                key={topic.topic_id}
                topicId={topic.topic_id}
                topicName={topic.topic_name}
                lastAutoCrawledAt={topic.last_auto_crawled_at}
                articlesCount={topicArticlesWindow(topic)}
                commentsCount={topicCommentsWindow(topic)}
                negativePct={topicNegativeRatioWindow(topic)}
                autoMonitorEnabled={!!topic.auto_monitor_enabled}
                status={topic.status || 'stable'}
                isActive={activeTopicId === topic.topic_id}
                topicActionId={topicActionId}
                onSelect={openMonitoringTopic}
                onToggle={handleToggleTopicMonitoring}
                onDelete={handleDeleteMonitoringTopic}
              />
            ))}
          </div>
        ) : (
          <div className="rounded-xl border border-dashed border-slate-200 p-6 text-center text-sm text-slate-400">
            {topicsLoading ? 'Đang tải chủ đề...' : 'Chưa có chủ đề giám sát. Hãy chạy giám sát chuyên sâu để tạo chủ đề đầu tiên.'}
          </div>
        )}
        {topicContentLoading && (
          <div className="mt-3 inline-flex items-center gap-2 text-sm text-indigo-600">
            <Loader2 size={15} className="animate-spin" />
            Đang tải bài báo của chủ đề...
          </div>
        )}
      </div>

      {detail && (
        <div className="space-y-5">
          <div className="overflow-hidden rounded-[2rem] border border-slate-200 bg-white shadow-sm">
            <div className={`border-b p-5 ${riskLevel === 'critical' ? 'border-rose-100 bg-rose-50' : riskLevel === 'watch' ? 'border-amber-100 bg-amber-50' : 'border-emerald-100 bg-emerald-50'}`}>
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="max-w-3xl">
                  <div className="inline-flex items-center gap-2 rounded-full bg-white/80 px-3 py-1 text-xs font-black text-slate-700 ring-1 ring-slate-200">
                    <Gauge size={14} />
                    {riskCopy.label}
                  </div>
                  <h2 className="mt-3 text-2xl font-black leading-tight text-slate-950">{detail.topic_name || activeTopic?.topic_name || 'Chủ đề đang chọn'}</h2>
                  <p className="mt-2 text-sm leading-6 text-slate-600">{riskCopy.description}</p>
                </div>
                <div className="rounded-2xl bg-white p-4 shadow-sm ring-1 ring-slate-200">
                  <p className="text-xs font-bold uppercase tracking-wide text-slate-500">Crawl tự động</p>
                  <div className="mt-2 flex items-center gap-2">
                    <span className={`h-2.5 w-2.5 rounded-full ${activeTopic?.auto_monitor_enabled ? 'bg-emerald-500' : 'bg-amber-500'}`} />
                    <span className="text-sm font-black text-slate-900">{activeTopic?.auto_monitor_enabled ? 'Đang bật' : 'Đang tạm dừng'}</span>
                  </div>
                  <p className="mt-1 text-xs text-slate-500">{detail.window_days || 7} ngày dữ liệu gần nhất</p>
                  {activeTopic && (
                    <div className="mt-3 flex gap-2">
                      <button
                        type="button"
                        onClick={(e) => handleToggleTopicMonitoring(activeTopic, e)}
                        disabled={topicActionId === activeTopic.topic_id}
                        className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 px-3 py-2 text-xs font-black text-white hover:bg-slate-800 disabled:opacity-60"
                      >
                        {activeTopic.auto_monitor_enabled ? <PauseCircle size={13} /> : <PlayCircle size={13} />}
                        {activeTopic.auto_monitor_enabled ? 'Dừng cào' : 'Tiếp tục'}
                      </button>
                      <button
                        type="button"
                        onClick={(e) => handleDeleteMonitoringTopic(activeTopic, e)}
                        disabled={topicActionId === activeTopic.topic_id}
                        className="inline-flex items-center gap-1.5 rounded-xl bg-rose-100 px-3 py-2 text-xs font-black text-rose-700 hover:bg-rose-200 disabled:opacity-60"
                      >
                        <Trash2 size={13} />
                        Xóa
                      </button>
                    </div>
                  )}
                </div>
              </div>
            </div>

            {executiveThree && (
              <div className="border-b border-slate-200 bg-gradient-to-r from-slate-900 via-indigo-950 to-slate-900 px-5 py-4 text-white">
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <p className="text-xs font-black uppercase tracking-[0.2em] text-indigo-200">Điều quan trọng nhất (cửa sổ 7 ngày)</p>
                  <div className="flex flex-wrap gap-2 text-[11px]">
                    <Link to="/digest" className="rounded-lg bg-white/10 px-2.5 py-1 font-bold ring-1 ring-white/20 hover:bg-white/15">
                      Digest
                    </Link>
                    <Link to="/alerts" className="rounded-lg bg-white/10 px-2.5 py-1 font-bold ring-1 ring-white/20 hover:bg-white/15">
                      Cảnh báo
                    </Link>
                    <Link to="/topics" className="rounded-lg bg-white/10 px-2.5 py-1 font-bold ring-1 ring-white/20 hover:bg-white/15">
                      Chủ đề
                    </Link>
                    <Link to="/reports" className="rounded-lg bg-white/10 px-2.5 py-1 font-bold ring-1 ring-white/20 hover:bg-white/15">
                      Báo cáo
                    </Link>
                  </div>
                </div>
                <ol className="list-decimal space-y-1.5 pl-5 text-sm font-semibold leading-6 text-slate-100">
                  {executiveThree.map((line, i) => (
                    <li key={i} className="text-indigo-50">
                      {line}
                    </li>
                  ))}
                </ol>
                <div className="mt-3 flex flex-wrap gap-3 text-[11px] text-indigo-200">
                  <span>Sentiment BL: {positiveComments}+ / {neutralComments}· / {negativeComments}−</span>
                  <span>Bài tiêu cực (gắn nhãn): {negArticleCount}</span>
                  {detail?.overview?.top_keywords?.length > 0 && (
                    <span>Top từ khoá: {detail.overview.top_keywords.slice(0, 4).join(' · ')}</span>
                  )}
                </div>
              </div>
            )}

            <div className="grid gap-5 p-5 xl:grid-cols-[1fr_0.9fr]">
              <div className="space-y-4">
                <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
                  <MetricTile icon={FileText} label="Bài liên quan" value={rawArticles.length} hint={`${articles.length} đang hiển thị`} tone="indigo" />
                  <MetricTile icon={MessageSquare} label="Bình luận" value={rawComments.length} hint={`${comments.length} đang hiển thị`} tone="slate" />
                  <MetricTile icon={TrendingDown} label="Tiêu cực" value={`${negativeRatio.toFixed(1)}%`} hint={`${negativeComments} bình luận`} tone={negativeRatio >= 30 ? 'rose' : 'amber'} />
                  <MetricTile icon={Layers} label="Có comment" value={`${coverageRatio}%`} hint="Tỷ lệ bài có phản hồi" tone="emerald" />
                </div>

                <div className="rounded-2xl border border-slate-200 bg-slate-50 p-4">
                  <div className="mb-3 flex items-center justify-between">
                    <h3 className="text-sm font-black text-slate-900">Phân bố cảm xúc độc giả</h3>
                    <span className="text-xs font-bold text-slate-500">{rawComments.length} comments</span>
                  </div>
                  <SentimentBar positive={positiveComments} neutral={neutralComments} negative={negativeComments} />
                </div>

                <div className="rounded-2xl border border-slate-200 bg-white p-4">
                  <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <Activity size={16} className="text-indigo-600" />
                      <h3 className="text-sm font-black text-slate-900">Crawl health</h3>
                    </div>
                    <span className={`rounded-full px-2.5 py-1 text-xs font-black ${
                      latestCrawlRun?.status === 'success'
                        ? 'bg-emerald-100 text-emerald-700'
                        : latestCrawlRun?.status === 'failed'
                          ? 'bg-rose-100 text-rose-700'
                          : 'bg-amber-100 text-amber-700'
                    }`}>
                      {latestCrawlRun?.status || 'no-run'}
                    </span>
                  </div>
                  {latestCrawlRun ? (
                    <div>
                      <div className="grid grid-cols-4 gap-2 text-center text-xs">
                        <div className="rounded-xl bg-slate-50 p-2">
                          <p className="text-slate-400">Chọn</p>
                          <p className="font-black text-slate-900">{latestCrawlRun.selected_urls_count || 0}</p>
                        </div>
                        <div className="rounded-xl bg-slate-50 p-2">
                          <p className="text-slate-400">OK</p>
                          <p className="font-black text-emerald-700">{latestCrawlRun.crawled_success_count || 0}</p>
                        </div>
                        <div className="rounded-xl bg-slate-50 p-2">
                          <p className="text-slate-400">Fail</p>
                          <p className="font-black text-rose-700">{latestCrawlRun.crawled_failed_count || 0}</p>
                        </div>
                        <div className="rounded-xl bg-slate-50 p-2">
                          <p className="text-slate-400">Fallback</p>
                          <p className="font-black text-amber-700">{latestCrawlRun.fallback_saved_count || 0}</p>
                        </div>
                      </div>
                      <div className="mt-3">
                        <div className="mb-1 flex justify-between text-[11px] font-bold text-slate-500">
                          <span>Tỷ lệ crawl thành công</span>
                          <span>{crawlSuccessRate}%</span>
                        </div>
                        <div className="h-2 overflow-hidden rounded-full bg-slate-100">
                          <div className={`h-full ${crawlSuccessRate >= 70 ? 'bg-emerald-500' : crawlSuccessRate >= 35 ? 'bg-amber-500' : 'bg-rose-500'}`} style={{ width: `${crawlSuccessRate}%` }} />
                        </div>
                      </div>
                    </div>
                  ) : (
                    <p className="text-sm text-slate-400">Chưa có log crawl cho chủ đề này.</p>
                  )}
                </div>

                <div className="rounded-2xl border border-slate-900 bg-slate-950 p-4 text-white shadow-lg">
                  <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <BellRing size={17} className="text-cyan-300" />
                      <h3 className="text-sm font-black">Executive brief hôm nay</h3>
                    </div>
                    <button
                      type="button"
                      onClick={copyDailyBrief}
                      className="inline-flex items-center gap-1.5 rounded-xl bg-white/10 px-3 py-1.5 text-xs font-black text-white ring-1 ring-white/15 hover:bg-white/15"
                    >
                      <Copy size={13} />
                      {briefCopied ? 'Đã copy' : 'Copy brief'}
                    </button>
                  </div>
                  <div className="space-y-2 text-sm leading-6 text-slate-200">
                    <p><strong className="text-white">{riskCopy.title}.</strong> {riskCopy.description}</p>
                    <p>Dữ liệu hiện có: <strong className="text-white">{rawArticles.length}</strong> bài, <strong className="text-white">{rawComments.length}</strong> bình luận, tiêu cực <strong className="text-white">{negativeRatio.toFixed(1)}%</strong>.</p>
                    <p>Ưu tiên đọc: {priorityArticles[0]?.title || 'chưa có bài đủ tín hiệu.'}</p>
                  </div>
                </div>
              </div>

              <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-1">
                <div className="rounded-2xl border border-indigo-100 bg-indigo-50/70 p-4">
                  <div className="mb-2 flex items-center gap-2 text-indigo-800">
                    <Target size={16} />
                    <h3 className="text-sm font-black">Việc nên làm ngay</h3>
                  </div>
                  <div className="space-y-2 text-sm leading-6 text-slate-700">
                    <p>- Mở nhóm bài “ưu tiên” để nắm luận điểm chính trước khi họp/ngày làm việc.</p>
                    <p>- Nếu tiêu cực trên 25%, chuẩn bị thông điệp phản hồi ngắn và dữ liệu đối chứng.</p>
                    <p>- Dừng cào các chủ đề không còn quan tâm để giảm tải bộ nhớ và số vòng crawl.</p>
                  </div>
                </div>

                <div className="rounded-2xl border border-emerald-100 bg-emerald-50/80 p-4">
                  <div className="mb-2 flex items-center gap-2 text-emerald-800">
                    <CalendarDays size={16} />
                    <h3 className="text-sm font-black">Routine sử dụng hằng ngày</h3>
                  </div>
                  <div className="space-y-2 text-sm leading-6 text-slate-700">
                    <p>- Sáng: đọc brief, mở 3 bài ưu tiên, đánh dấu chủ đề rủi ro.</p>
                    <p>- Trưa: kiểm tra bình luận tiêu cực mới và nguồn báo đang dẫn dắt câu chuyện.</p>
                    <p>- Chiều: dừng chủ đề không còn nóng, thêm chủ đề phát sinh cho ngày mai.</p>
                  </div>
                </div>

                <div className="rounded-2xl border border-slate-200 bg-white p-4">
                  <div className="mb-3 flex items-center gap-2">
                    <Newspaper size={16} className="text-slate-500" />
                    <h3 className="text-sm font-black text-slate-900">Nguồn tin nổi bật</h3>
                  </div>
                  <div className="space-y-2">
                    {topSources.map(([source, count]) => (
                      <div key={source} className="flex items-center justify-between rounded-xl bg-slate-50 px-3 py-2 text-sm">
                        <span className="font-bold text-slate-700">{source}</span>
                        <span className="rounded-full bg-white px-2 py-0.5 text-xs font-black text-slate-600 ring-1 ring-slate-200">{count} bài</span>
                      </div>
                    ))}
                    {topSources.length === 0 && <p className="text-sm text-slate-400">Chưa đủ dữ liệu nguồn.</p>}
                  </div>
                </div>
              </div>
            </div>
          </div>

          {coreInsight && (
            <div className="rounded-[2rem] border border-blue-100 bg-gradient-to-br from-blue-50 via-white to-cyan-50 p-5 shadow-sm">
              <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="inline-flex items-center gap-2 rounded-full bg-blue-100 px-3 py-1 text-xs font-black text-blue-800">
                    <Brain size={14} />
                    RAG-ready intelligence
                  </div>
                  <h2 className="mt-2 text-xl font-black text-slate-950">{coreInsight.title || 'Bản tóm tắt cốt lõi theo chủ đề'}</h2>
                  <p className="mt-1 max-w-4xl text-sm leading-6 text-slate-600">{coreInsight.summary}</p>
                </div>
                <span className="rounded-full bg-white px-3 py-1 text-xs font-black text-slate-600 ring-1 ring-blue-100">
                  Trích xuất từ dữ liệu đã crawl
                </span>
              </div>

              {coreInsight.type === 'banking_interest' ? (
                <div className="grid gap-4 xl:grid-cols-3">
                  <div className="rounded-2xl border border-emerald-100 bg-white p-4">
                    <h3 className="mb-3 text-sm font-black text-emerald-800">Ngân hàng tín hiệu uy tín cao</h3>
                    <div className="space-y-2">
                      {(coreInsight.high_reputation || []).map((bank) => (
                        <div key={bank.name} className="rounded-xl bg-emerald-50 px-3 py-2">
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-black text-slate-900">{bank.name}</span>
                            <span className="text-xs font-black text-emerald-700">{bank.reputation_score}/100</span>
                          </div>
                          <p className="mt-1 text-xs text-slate-500">{bank.mentions} lượt nhắc · +{bank.positive} / -{bank.negative}</p>
                        </div>
                      ))}
                      {(!coreInsight.high_reputation || coreInsight.high_reputation.length === 0) && <p className="text-sm text-slate-400">Chưa đủ evidence tích cực rõ ràng.</p>}
                    </div>
                  </div>

                  <div className="rounded-2xl border border-rose-100 bg-white p-4">
                    <h3 className="mb-3 text-sm font-black text-rose-800">Ngân hàng cần theo dõi rủi ro</h3>
                    <div className="space-y-2">
                      {(coreInsight.low_reputation || []).map((bank) => (
                        <div key={bank.name} className="rounded-xl bg-rose-50 px-3 py-2">
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-black text-slate-900">{bank.name}</span>
                            <span className="text-xs font-black text-rose-700">{bank.reputation_score}/100</span>
                          </div>
                          <p className="mt-1 text-xs text-slate-500">{bank.mentions} lượt nhắc · +{bank.positive} / -{bank.negative}</p>
                        </div>
                      ))}
                      {(!coreInsight.low_reputation || coreInsight.low_reputation.length === 0) && <p className="text-sm text-slate-400">Chưa ghi nhận tín hiệu rủi ro nổi bật.</p>}
                    </div>
                  </div>

                  <div className="rounded-2xl border border-amber-100 bg-white p-4">
                    <h3 className="mb-3 text-sm font-black text-amber-800">Lãi suất / số liệu được trích xuất</h3>
                    <div className="max-h-72 space-y-2 overflow-y-auto pr-1">
                      {(coreInsight.rate_facts || []).map((fact, idx) => (
                        <div key={`${fact.value}-${idx}`} className="rounded-xl bg-amber-50 px-3 py-2">
                          <div className="flex items-center justify-between gap-2">
                            <span className="text-lg font-black text-slate-950">{fact.value}</span>
                            <span className="text-[11px] font-bold text-slate-500">{fact.source}</span>
                          </div>
                          <p className="mt-1 line-clamp-3 text-xs leading-5 text-slate-600">{fact.context}</p>
                        </div>
                      ))}
                      {(!coreInsight.rate_facts || coreInsight.rate_facts.length === 0) && <p className="text-sm text-slate-400">Chưa tìm thấy lãi suất cụ thể trong dữ liệu đã crawl.</p>}
                    </div>
                  </div>
                </div>
              ) : (
                <div className="grid gap-4 xl:grid-cols-3">
                  <div className="rounded-2xl border border-blue-100 bg-white p-4">
                    <h3 className="mb-3 text-sm font-black text-blue-800">Thực thể/đối tượng nổi bật</h3>
                    <div className="space-y-2">
                      {(coreInsight.entities || []).slice(0, 8).map((entity) => (
                        <div key={entity.name} className="flex items-center justify-between rounded-xl bg-blue-50 px-3 py-2 text-sm">
                          <span className="font-black text-slate-900">{entity.name}</span>
                          <span className="text-xs font-bold text-blue-700">{entity.mentions} lượt</span>
                        </div>
                      ))}
                      {(!coreInsight.entities || coreInsight.entities.length === 0) && <p className="text-sm text-slate-400">Chưa đủ dữ liệu thực thể.</p>}
                    </div>
                  </div>

                  <div className="rounded-2xl border border-indigo-100 bg-white p-4">
                    <h3 className="mb-3 text-sm font-black text-indigo-800">Số liệu/sự kiện cốt lõi</h3>
                    <div className="max-h-72 space-y-2 overflow-y-auto pr-1">
                      {(coreInsight.key_facts || []).map((fact, idx) => (
                        <div key={`${fact.value}-${idx}`} className="rounded-xl bg-indigo-50 px-3 py-2">
                          <p className="font-black text-slate-950">{fact.value}</p>
                          <p className="mt-1 line-clamp-3 text-xs leading-5 text-slate-600">{fact.context}</p>
                        </div>
                      ))}
                      {(!coreInsight.key_facts || coreInsight.key_facts.length === 0) && <p className="text-sm text-slate-400">Chưa có số liệu định lượng rõ trong bài crawl.</p>}
                    </div>
                  </div>

                  <div className="rounded-2xl border border-rose-100 bg-white p-4">
                    <h3 className="mb-3 text-sm font-black text-rose-800">Tín hiệu rủi ro từ bình luận</h3>
                    <div className="space-y-2">
                      {(coreInsight.risk_signals || []).slice(0, 5).map((signal, idx) => (
                        <p key={idx} className="rounded-xl bg-rose-50 px-3 py-2 text-xs leading-5 text-slate-700">{signal.text}</p>
                      ))}
                      {(!coreInsight.risk_signals || coreInsight.risk_signals.length === 0) && <p className="text-sm text-slate-400">Chưa có rủi ro nổi bật từ comment.</p>}
                    </div>
                  </div>
                </div>
              )}

              {(coreInsight.rag_notes || []).length > 0 && (
                <div className="mt-4 rounded-2xl border border-slate-200 bg-white/80 p-3">
                  <p className="text-xs font-black uppercase tracking-wide text-slate-500">Gợi ý dùng cho RAG/chatbot</p>
                  <div className="mt-1 space-y-1 text-sm text-slate-600">
                    {coreInsight.rag_notes.map((note, idx) => <p key={idx}>- {note}</p>)}
                  </div>
                </div>
              )}
            </div>
          )}

          <div className="grid grid-cols-1 gap-5 xl:grid-cols-[1.15fr_0.85fr]">
          <div className="rounded-[1.75rem] border border-slate-200 bg-white p-5 shadow-sm">
            <div className="mb-3 flex items-center justify-between">
              <div>
                <h3 className="text-lg font-black text-slate-950">Bài báo quan trọng ({articles.length})</h3>
                <p className="text-sm text-slate-500">Click “Xem chi tiết” để đọc tóm tắt, nguồn và toàn bộ comments của bài.</p>
              </div>
              <FileText size={18} className="text-indigo-500" />
            </div>
            <div className="relative mb-3">
              <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
              <input
                value={articleSearch}
                onChange={(e) => setArticleSearch(e.target.value)}
                placeholder="Tìm bài báo..."
                className="w-full rounded-xl border border-slate-200 py-2.5 pl-9 pr-3 text-sm"
              />
            </div>
            <div className="mb-3 rounded-2xl border border-slate-200 bg-slate-50 p-3">
              <div className="mb-2 flex items-center gap-2 text-xs font-black uppercase tracking-wide text-slate-500">
                <SlidersHorizontal size={14} />
                Bộ lọc ưu tiên đọc
              </div>
              <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                <select
                  value={articleSort}
                  onChange={(e) => setArticleSort(e.target.value)}
                  className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-bold text-slate-700"
                >
                  <option value="priority">Ưu tiên xử lý</option>
                  <option value="comments">Nhiều bình luận nhất</option>
                  <option value="negative">Rủi ro/tiêu cực trước</option>
                  <option value="newest">Mới nhất</option>
                </select>
                <select
                  value={articleSentimentFilter}
                  onChange={(e) => setArticleSentimentFilter(e.target.value)}
                  className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-bold text-slate-700"
                >
                  <option value="all">Tất cả sentiment</option>
                  <option value="negative">Tiêu cực</option>
                  <option value="neutral">Trung lập</option>
                  <option value="positive">Tích cực</option>
                </select>
                <select
                  value={articleSourceFilter}
                  onChange={(e) => setArticleSourceFilter(e.target.value)}
                  className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-bold text-slate-700"
                >
                  <option value="all">Tất cả nguồn</option>
                  {sourceOptions.map((source) => (
                    <option key={source} value={source}>{source}</option>
                  ))}
                </select>
                <select
                  value={articleRiskFilter}
                  onChange={(e) => setArticleRiskFilter(e.target.value)}
                  className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-bold text-slate-700"
                >
                  <option value="all">Mọi mức ưu tiên rủi ro</option>
                  <option value="attention">Cần chú ý (âm / nhiều BL)</option>
                  <option value="negative_only">Chỉ bài tiêu cực</option>
                </select>
                <select
                  value={mentionFilter}
                  onChange={(e) => setMentionFilter(e.target.value)}
                  className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-bold text-slate-700"
                >
                  <option value="all">Mọi bài (không lọc từ khoá)</option>
                  <option value="keywords">Trùng từ khoá nổi bật (overview)</option>
                </select>
                <select
                  value={triageView}
                  onChange={(e) => setTriageView(e.target.value)}
                  className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-bold text-slate-700"
                >
                  <option value="active">Ẩn bài đã lưu trữ</option>
                  <option value="all">Hiện tất cả (kể cả lưu trữ)</option>
                  <option value="archived">Chỉ bài lưu trữ</option>
                </select>
              </div>
            </div>
            <div className="max-h-[42rem] space-y-3 overflow-y-auto pr-1">
              {topicContentLoading && (
                <div className="space-y-3">
                  {[1, 2, 3, 4].map((k) => (
                    <div key={k} className="animate-pulse rounded-2xl border border-slate-100 bg-white p-4">
                      <div className="h-4 w-2/3 rounded bg-slate-200" />
                      <div className="mt-2 h-3 w-1/3 rounded bg-slate-100" />
                      <div className="mt-3 h-16 rounded-lg bg-slate-100" />
                    </div>
                  ))}
                </div>
              )}
              {!topicContentLoading && articles.map((a, idx) => {
                const commentCount = Number(a.comments_count || 0)
                const heat = Math.min(100, commentCount * 8)
                const risk = articleRiskHeuristic(a)
                const toneCls =
                  risk.tone === 'rose'
                    ? 'border-rose-200 bg-rose-50 text-rose-800'
                    : risk.tone === 'amber'
                      ? 'border-amber-200 bg-amber-50 text-amber-900'
                      : risk.tone === 'emerald'
                        ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                        : 'border-slate-200 bg-slate-100 text-slate-700'
                return (
                  <div key={a.article_id} className="group overflow-hidden rounded-2xl border border-slate-100 bg-white shadow-sm transition hover:border-indigo-200 hover:shadow-md">
                    <div className="flex gap-4 p-4">
                      <div className="hidden w-12 shrink-0 sm:block">
                        <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-slate-950 text-sm font-black text-white">
                          #{idx + 1}
                        </div>
                      </div>
                      <div className="min-w-0 flex-1">
                        <div className="flex items-start justify-between gap-2">
                          <p className="line-clamp-2 text-base font-black leading-snug text-slate-950">{a.title}</p>
                          <div className="flex shrink-0 flex-col items-end gap-1 sm:flex-row sm:items-center">
                            <span className={`rounded-full border px-2 py-0.5 text-[10px] font-black ${toneCls}`}>{risk.label}</span>
                            <SentimentChip value={a.sentiment} />
                          </div>
                        </div>
                        <p className="mt-2 text-xs font-semibold leading-5 text-indigo-800">
                          <span className="text-slate-500">Vì sao quan trọng: </span>
                          {whyLine(a)}
                        </p>
                        <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-slate-500">
                          <span className="rounded-full bg-slate-100 px-2 py-1 font-black text-slate-700">{a.source}</span>
                          <span className="inline-flex items-center gap-1">
                            <MessageSquare size={12} />
                            {commentCount} comments
                          </span>
                          {a.published_at && <span>{new Date(a.published_at).toLocaleDateString('vi-VN')}</span>}
                        </div>
                        <p className="mt-3 line-clamp-3 text-sm leading-6 text-slate-700">{a.summary || a.content_preview || 'Không có tóm tắt.'}</p>
                        <div className="mt-3">
                          <div className="mb-1 flex justify-between text-[11px] font-bold text-slate-500">
                            <span>Mức thảo luận</span>
                            <span>{commentCount > 0 ? 'Có tín hiệu độc giả' : 'Chưa có comment'}</span>
                          </div>
                          <div className="h-2 overflow-hidden rounded-full bg-slate-100">
                            <div
                              className={`h-full rounded-full ${commentCount >= 10 ? 'bg-rose-500' : commentCount > 0 ? 'bg-amber-500' : 'bg-slate-300'}`}
                              style={{ width: `${commentCount > 0 ? Math.max(12, heat) : 6}%` }}
                            />
                          </div>
                        </div>
                        <div className="mt-3 flex flex-wrap gap-1.5">
                          <button
                            type="button"
                            onClick={() => toggleTriageField(a.article_id, 'read')}
                            className={`rounded-lg px-2 py-1 text-[10px] font-black ${triage.read?.[a.article_id] ? 'bg-slate-900 text-white' : 'bg-slate-100 text-slate-600'}`}
                          >
                            Đã đọc
                          </button>
                          <button
                            type="button"
                            onClick={() => toggleTriageField(a.article_id, 'important')}
                            className={`rounded-lg px-2 py-1 text-[10px] font-black ${triage.important?.[a.article_id] ? 'bg-amber-500 text-white' : 'bg-amber-50 text-amber-800'}`}
                          >
                            Quan trọng
                          </button>
                          <button
                            type="button"
                            onClick={() => toggleTriageField(a.article_id, 'needs_reply')}
                            className={`rounded-lg px-2 py-1 text-[10px] font-black ${triage.needs_reply?.[a.article_id] ? 'bg-rose-600 text-white' : 'bg-rose-50 text-rose-800'}`}
                          >
                            Cần phản hồi
                          </button>
                          <button
                            type="button"
                            onClick={() => toggleTriageField(a.article_id, 'archived')}
                            className={`inline-flex items-center gap-0.5 rounded-lg px-2 py-1 text-[10px] font-black ${triage.archived?.[a.article_id] ? 'bg-slate-700 text-white' : 'bg-slate-100 text-slate-600'}`}
                          >
                            <Archive size={10} />
                            Lưu trữ
                          </button>
                        </div>
                      </div>
                    </div>
                    <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 bg-slate-50 px-4 py-3">
                      <span className="text-xs font-semibold text-slate-500">Lưu cục bộ trên trình duyệt (theo chủ đề đang mở).</span>
                      <div className="flex flex-wrap gap-2">
                        <Link
                          to={`/news-monitor/articles/${a.article_id}`}
                          className="inline-flex items-center gap-1 rounded-xl bg-indigo-600 px-3 py-2 text-xs font-black text-white shadow-sm hover:bg-indigo-700"
                        >
                          <FileText size={12} />
                          Xem chi tiết
                        </Link>
                        {a.source_url && (
                          <a
                            href={a.source_url}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-bold text-slate-600 hover:border-indigo-200 hover:text-indigo-600"
                          >
                            <ExternalLink size={12} />
                            Mở bài gốc
                          </a>
                        )}
                      </div>
                    </div>
                  </div>
                )
              })}
              {!topicContentLoading && articles.length === 0 && (
                <div className="rounded-2xl border border-dashed border-slate-200 bg-slate-50/80 py-10 text-center">
                  <p className="text-sm font-bold text-slate-700">Không có bài phù hợp bộ lọc.</p>
                  <p className="mt-1 text-xs text-slate-500">Thử nới lọc sentiment / rủi ro, hoặc tắt &quot;trùng từ khoá&quot; nếu chưa có từ khoá từ overview.</p>
                </div>
              )}
            </div>
          </div>

          <div className="rounded-[1.75rem] border border-slate-200 bg-white p-5 shadow-sm">
            <div className="mb-3 flex items-center justify-between">
              <div>
                <h3 className="text-lg font-black text-slate-950">Bình luận độc giả ({comments.length})</h3>
                <p className="text-sm text-slate-500">Tín hiệu từ người đọc dưới các bài đã crawl.</p>
              </div>
              <MessageSquare size={18} className="text-indigo-500" />
            </div>
            {topNegativeComments.length > 0 && (
              <div className="mb-3 rounded-2xl border border-rose-100 bg-rose-50 p-3">
                <div className="mb-2 flex items-center gap-2 text-rose-800">
                  <ShieldAlert size={15} />
                  <p className="text-xs font-black uppercase tracking-wide">Bình luận tiêu cực cần đọc trước</p>
                </div>
                <div className="space-y-2">
                  {topNegativeComments.map((comment) => (
                    <div key={`neg-${comment.comment_id}`} className="rounded-xl bg-white px-3 py-2 text-sm leading-5 text-slate-700 ring-1 ring-rose-100">
                      <p className="line-clamp-2">{comment.comment_text}</p>
                      {comment.article_title && <p className="mt-1 text-[11px] font-semibold text-rose-700">Bài: {comment.article_title}</p>}
                    </div>
                  ))}
                </div>
              </div>
            )}
            <div className="relative mb-3">
              <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
              <input
                value={commentSearch}
                onChange={(e) => setCommentSearch(e.target.value)}
                placeholder="Tìm bình luận..."
                className="w-full rounded-xl border border-slate-200 py-2.5 pl-9 pr-3 text-sm"
              />
            </div>
            <div className="mb-3 flex flex-wrap gap-2">
              {[
                ['all', 'Tất cả'],
                ['negative', 'Tiêu cực'],
                ['neutral', 'Trung lập'],
                ['positive', 'Tích cực'],
              ].map(([value, label]) => (
                <button
                  key={value}
                  type="button"
                  onClick={() => setCommentSentimentFilter(value)}
                  className={`rounded-full px-3 py-1.5 text-xs font-black ${
                    commentSentimentFilter === value
                      ? 'bg-slate-950 text-white'
                      : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
            <div className="max-h-[42rem] space-y-3 overflow-y-auto pr-1">
              {comments.map((c) => (
                <div key={c.comment_id} className="rounded-2xl border border-slate-100 bg-slate-50/60 p-3 hover:bg-white hover:shadow-sm">
                  <div className="mb-1 flex items-center justify-between gap-2">
                    <p className="text-xs font-black text-slate-800">{c.username || 'Ẩn danh'}</p>
                    <SentimentChip value={c.sentiment} />
                  </div>
                  <p className="line-clamp-4 text-sm leading-6 text-slate-700">{c.comment_text}</p>
                  {c.article_title && <p className="mt-1 text-[11px] text-slate-500">Bài: {c.article_title}</p>}
                </div>
              ))}
              {comments.length === 0 && <p className="py-8 text-center text-sm text-slate-400">Chưa thu được comment công khai.</p>}
            </div>
          </div>
          </div>
        </div>
      )}
    </div>
  )
}
