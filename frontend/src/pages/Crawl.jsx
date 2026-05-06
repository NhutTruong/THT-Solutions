import { useEffect, useMemo, useState, useCallback } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  setupMonitoringTopic,
  getMonitoringTopicContent,
  getMonitoringTopicDebugRuns,
  getMonitoringTopics,
  toggleTopicAutopilot,
  refreshMonitoringTopic,
} from '../services/api'
import CrawlForm from '../components/crawl/CrawlForm'
import { DEFAULT_NEWS_SOURCES_FOR_MONITORING } from '../constants/monitoringNewsSources'
import ManualUrlCrawlSection from '../components/crawl/ManualUrlCrawlSection'
import {
  TrendingDown, TrendingUp, Minus, Search, ExternalLink,
  MessageSquare, FileText, BarChart3, AlertTriangle, Clock, ChevronDown,
  Power, RefreshCw, Loader2, Eye, Globe, Newspaper, Play, Users, Tv
} from 'lucide-react'

function SentimentBadge({ sentiment, size = 'sm' }) {
  const config = {
    positive: { bg: 'bg-emerald-50', text: 'text-emerald-700', border: 'border-emerald-200', label: 'Tích cực', icon: TrendingUp },
    negative: { bg: 'bg-rose-50', text: 'text-rose-700', border: 'border-rose-200', label: 'Tiêu cực', icon: TrendingDown },
    neutral: { bg: 'bg-amber-50', text: 'text-amber-700', border: 'border-amber-200', label: 'Trung lập', icon: Minus },
  }
  const c = config[sentiment] || config.neutral
  const Icon = c.icon
  const sizeClass = size === 'xs' ? 'text-[10px] px-1.5 py-0.5 gap-0.5' : 'text-xs px-2 py-0.5 gap-1'
  return (
    <span className={`inline-flex items-center ${sizeClass} rounded-full font-semibold border ${c.bg} ${c.text} ${c.border}`}>
      <Icon size={size === 'xs' ? 10 : 12} /> {c.label}
    </span>
  )
}

function StatCard({ label, value, sub, color = 'slate' }) {
  const colorMap = {
    slate: { border: 'border-slate-200', bg: 'bg-slate-50/60', title: 'text-slate-500', val: 'text-slate-800', sub: 'text-slate-500' },
    indigo: { border: 'border-indigo-200', bg: 'bg-indigo-50/60', title: 'text-indigo-500', val: 'text-indigo-800', sub: 'text-indigo-500' },
    rose: { border: 'border-rose-200', bg: 'bg-rose-50/60', title: 'text-rose-500', val: 'text-rose-800', sub: 'text-rose-500' },
    blue: { border: 'border-blue-200', bg: 'bg-blue-50/60', title: 'text-blue-500', val: 'text-blue-800', sub: 'text-blue-500' },
  }
  const cm = colorMap[color] || colorMap.slate
  return (
    <div className={`rounded-xl border ${cm.border} ${cm.bg} px-4 py-3`}>
      <p className={`text-[11px] font-medium ${cm.title} uppercase tracking-wider`}>{label}</p>
      <p className={`text-xl font-bold ${cm.val} mt-0.5`}>{value}</p>
      {sub && <p className={`text-[11px] ${cm.sub} mt-0.5`}>{sub}</p>}
    </div>
  )
}

const PLATFORM_ICON = {
  news: Newspaper,
  youtube: Play,
  facebook: Users,
  tiktok: Tv,
}

export default function Crawl() {
  const navigate = useNavigate()
  const [monitoringForm, setMonitoringForm] = useState({
    topic_name: '',
    topic_query: '',
    platforms: ['news'],
    news_sources: [...DEFAULT_NEWS_SOURCES_FOR_MONITORING],
    include_foreign_news: false,
    auto_monitor_interval_minutes: 15,
    auto_monitor_enabled: true,
    crawl_comments: false,
    comment_limit: 20,
    max_urls: 5,
  })
  const [monitoringResult, setMonitoringResult] = useState(null)
  const [crawlStatus, setCrawlStatus] = useState('idle')
  const [crawlError, setCrawlError] = useState('')
  const [crawlNotice, setCrawlNotice] = useState('')
  const [monitoringTopicContent, setMonitoringTopicContent] = useState(null)
  const [monitoringDebugRuns, setMonitoringDebugRuns] = useState([])
  const [contentTab, setContentTab] = useState('overview')
  const [articleSearch, setArticleSearch] = useState('')
  const [articleSourceFilter, setArticleSourceFilter] = useState('all')
  const [articleSentimentFilter, setArticleSentimentFilter] = useState('all')
  const [commentSearch, setCommentSearch] = useState('')
  const [commentSentimentFilter, setCommentSentimentFilter] = useState('all')
  const [showDebug, setShowDebug] = useState(false)
  const selectedTopicOverview = monitoringTopicContent?.overview || null

  // Topic management state
  const [existingTopics, setExistingTopics] = useState([])
  const [loadingTopics, setLoadingTopics] = useState(false)
  const [togglingTopicId, setTogglingTopicId] = useState(null)
  const [refreshingTopicId, setRefreshingTopicId] = useState(null)
  const [selectedViewTopicId, setSelectedViewTopicId] = useState(null)

  const loadExistingTopics = useCallback(async () => {
    setLoadingTopics(true)
    try {
      const data = await getMonitoringTopics({ include_paused: true })
      setExistingTopics(Array.isArray(data) ? data : [])
    } catch {
      setCrawlError('Không thể tải danh sách keyword set đang giám sát. Kiểm tra API hoặc thử làm mới trang.')
    } finally {
      setLoadingTopics(false)
    }
  }, [])

  useEffect(() => {
    loadExistingTopics()
  }, [loadExistingTopics])

  const handleToggleAutopilot = async (topicId) => {
    setTogglingTopicId(topicId)
    try {
      await toggleTopicAutopilot(topicId)
      await loadExistingTopics()
    } catch {
      setCrawlError('Không thể chuyển trạng thái auto-pilot.')
    } finally {
      setTogglingTopicId(null)
    }
  }

  const handleRefreshTopic = async (topicId) => {
    setRefreshingTopicId(topicId)
    try {
      await refreshMonitoringTopic(topicId)
      await loadExistingTopics()
      setCrawlNotice('Đã làm mới dữ liệu thành công!')
    } catch {
      setCrawlError('Không thể làm mới dữ liệu chủ đề.')
    } finally {
      setRefreshingTopicId(null)
    }
  }

  const handleSetupMonitoring = async (e) => {
    e.preventDefault()
    setCrawlError('')
    setCrawlNotice('')
    setMonitoringResult(null)

    if (!monitoringForm.topic_query.trim()) {
      setCrawlError('Vui lòng nhập chủ đề bạn muốn theo dõi.')
      return
    }
    if (!monitoringForm.platforms.length) {
      setCrawlError('Vui lòng chọn ít nhất 1 nền tảng.')
      return
    }

    try {
      setCrawlStatus('running')
      const payload = {
        ...monitoringForm,
        topic_name: monitoringForm.topic_name.trim() || monitoringForm.topic_query.trim(),
        topic_query: monitoringForm.topic_query.trim(),
      }
      const data = await setupMonitoringTopic(payload)
      setMonitoringResult(data)
      setCrawlNotice(
        `Thiết lập thành công "${data.topic_name}" — ${data.extracted_keywords.length} từ khóa, ${data.articles_count} bài viết, ${data.comments_count} bình luận.`
      )
      setCrawlStatus('success')
      await handleViewTopicContent(data.topic_id)
      await loadExistingTopics()
    } catch (err) {
      const isTimeout = err?.code === 'ECONNABORTED'
      setCrawlError(
        isTimeout
          ? 'Thiết lập mất nhiều thời gian hơn dự kiến. Vui lòng thử lại với ít nền tảng hoặc giảm số URL.'
          : (err.response?.data?.detail || 'Không thể thiết lập theo dõi tự động')
      )
      setCrawlStatus('error')
    }
  }

  const handleViewTopicContent = async (topicId) => {
    setSelectedViewTopicId(topicId)
    try {
      const [data, debugRuns] = await Promise.all([
        getMonitoringTopicContent(topicId, { days: 7, article_limit: 20, comment_limit: 50 }),
        getMonitoringTopicDebugRuns(topicId, { limit: 10 }),
      ])
      setMonitoringTopicContent(data)
      setMonitoringDebugRuns(debugRuns || [])
      setContentTab('overview')
    } catch (err) {
      setCrawlError(err.response?.data?.detail || 'Không thể tải dữ liệu chi tiết.')
    }
  }

  const contentSourceOptions = useMemo(() => {
    return Array.from(new Set((monitoringTopicContent?.articles || []).map((a) => a.source).filter(Boolean)))
  }, [monitoringTopicContent])

  const filteredTopicArticles = useMemo(() => {
    return (monitoringTopicContent?.articles || []).filter((article) => {
      if (articleSourceFilter !== 'all' && article.source !== articleSourceFilter) return false
      if (articleSentimentFilter !== 'all' && article.sentiment !== articleSentimentFilter) return false
      if (articleSearch.trim()) {
        const q = articleSearch.toLowerCase().trim()
        const hay = `${article.title || ''} ${article.summary || ''} ${article.source || ''}`.toLowerCase()
        if (!hay.includes(q)) return false
      }
      return true
    })
  }, [monitoringTopicContent, articleSourceFilter, articleSentimentFilter, articleSearch])

  const filteredTopicComments = useMemo(() => {
    return (monitoringTopicContent?.comments || []).filter((comment) => {
      if (commentSentimentFilter !== 'all' && comment.sentiment !== commentSentimentFilter) return false
      if (commentSearch.trim()) {
        const q = commentSearch.toLowerCase().trim()
        const hay = `${comment.comment_text || ''} ${comment.username || ''} ${comment.source || ''} ${comment.article_title || ''}`.toLowerCase()
        if (!hay.includes(q)) return false
      }
      return true
    })
  }, [monitoringTopicContent, commentSentimentFilter, commentSearch])

  const trendNegativeRatio = useMemo(() => {
    return Number(selectedTopicOverview?.negative_ratio ?? monitoringResult?.community_trend?.ratio?.negative ?? 0)
  }, [selectedTopicOverview, monitoringResult])

  const dominantTrend = useMemo(() => {
    return String(selectedTopicOverview?.dominant_sentiment ?? monitoringResult?.community_trend?.dominant_sentiment ?? 'neutral').toLowerCase()
  }, [selectedTopicOverview, monitoringResult])

  const negativeRepresentativeComments = useMemo(() => {
    return (monitoringTopicContent?.comments || []).filter((c) => c.sentiment === 'negative').slice(0, 3)
  }, [monitoringTopicContent])
  const campaignStats = useMemo(() => {
    const negRatio = (t) => Number(t.negative_ratio_7d ?? t.negative_ratio_24h ?? 0)
    const artWin = (t) => Number(t.recent_articles_7d ?? t.recent_articles_24h ?? 0)
    const comWin = (t) => Number(t.recent_comments_7d ?? t.recent_comments_24h ?? 0)
    const active = existingTopics.filter(t => t.auto_monitor_enabled).length
    const alerts = existingTopics.filter(t => t.status === 'alert' || negRatio(t) >= 30).length
    const mentionsWindow = existingTopics.reduce((sum, t) => sum + artWin(t) + comWin(t), 0)
    const topRisk = [...existingTopics].sort((a, b) => negRatio(b) - negRatio(a))[0]
    return { active, alerts, mentionsWindow, topRisk, negRatio }
  }, [existingTopics])

  return (
    <div className="animate-fade-in space-y-8">
      <section className="hero">
        <div className="absolute -top-20 -right-20 h-60 w-60 rounded-full bg-emerald-400/10 blur-3xl pointer-events-none" />
        <div className="relative z-10 flex flex-col gap-5 lg:flex-row lg:items-end lg:justify-between">
          <div>
            <div className="hero-badge mb-3">
              <Search size={14} />
              KEYWORD & CAMPAIGN MONITORING
            </div>
            <h1 className="text-2xl font-black text-slate-900">Giám sát từ khóa theo chiến dịch</h1>
            <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-500">
              Tạo bộ từ khóa cho thương hiệu, đối thủ, sản phẩm hoặc sự kiện; theo dõi nguồn báo/social, sentiment và tín hiệu tăng bất thường.
            </p>
          </div>
          <div className="grid min-w-[320px] grid-cols-2 gap-3">
            <StatCard label="Bộ đang chạy" value={campaignStats.active} color="indigo" />
            <StatCard label="Tín hiệu rủi ro" value={campaignStats.alerts} color="rose" />
          </div>
        </div>
      </section>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        <StatCard label="Tổng nhắc đến (7 ngày)" value={campaignStats.mentionsWindow} sub="Bài + bình luận (snapshot list chủ đề)" color="blue" />
        <StatCard label="Keyword set" value={existingTopics.length} sub="Chiến dịch/chủ đề đã cấu hình" color="slate" />
        <StatCard
          label="Rủi ro cao nhất"
          value={campaignStats.topRisk?.topic_name || 'Chưa có'}
          sub={campaignStats.topRisk ? `${campaignStats.negRatio(campaignStats.topRisk)}% tiêu cực (7 ngày)` : 'Thiết lập keyword set để bắt đầu'}
          color={Number(campaignStats.topRisk ? campaignStats.negRatio(campaignStats.topRisk) : 0) >= 30 ? 'rose' : 'indigo'}
        />
      </div>

      {crawlError && (
        <div className="flex items-center gap-3 px-4 py-3 rounded-xl border border-rose-200 bg-rose-50 text-rose-700 text-sm">
          <AlertTriangle size={16} className="shrink-0" />
          <span>{crawlError}</span>
          <button onClick={() => setCrawlError('')} className="ml-auto text-rose-400 hover:text-rose-600 text-xs font-medium">Ẩn</button>
        </div>
      )}
      {crawlNotice && (
        <div className="flex items-center gap-3 px-4 py-3 rounded-xl border border-emerald-200 bg-emerald-50 text-emerald-700 text-sm font-medium">
          <TrendingUp size={16} className="shrink-0" />
          <span>{crawlNotice}</span>
          <button onClick={() => setCrawlNotice('')} className="ml-auto text-emerald-400 hover:text-emerald-600 text-xs font-medium">Ẩn</button>
        </div>
      )}

      <ManualUrlCrawlSection />

      {/* ═══ EXISTING TOPICS MANAGEMENT PANEL ═══ */}
      {existingTopics.length > 0 && (
        <div className="rounded-2xl border border-slate-200 bg-white shadow-sm overflow-hidden">
          <div className="p-5 border-b border-slate-100 bg-gradient-to-r from-slate-50 to-white">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-3">
                <div className="w-9 h-9 rounded-lg bg-gradient-to-br from-emerald-500 to-teal-600 flex items-center justify-center shadow-md shadow-emerald-200">
                  <Globe className="w-4 h-4 text-white" />
                </div>
                <div>
                  <h3 className="text-base font-bold text-slate-900">Keyword set đang giám sát</h3>
                  <p className="text-[11px] text-slate-500">{existingTopics.filter(t => t.auto_monitor_enabled).length} đang chạy · {existingTopics.filter(t => !t.auto_monitor_enabled).length} đã dừng</p>
                </div>
              </div>
              <button
                onClick={loadExistingTopics}
                disabled={loadingTopics}
                className="text-xs text-slate-500 hover:text-indigo-600 flex items-center gap-1 transition-colors"
              >
                <RefreshCw size={12} className={loadingTopics ? 'animate-spin' : ''} /> Làm mới
              </button>
            </div>
          </div>

          <div className="divide-y divide-slate-100">
            {existingTopics.map((topic) => {
              const isEnabled = topic.auto_monitor_enabled
              const isToggling = togglingTopicId === topic.topic_id
              const isRefreshing = refreshingTopicId === topic.topic_id
              const isViewing = selectedViewTopicId === topic.topic_id
              const statusColor = topic.status === 'alert' ? 'rose' : topic.status === 'watch' ? 'amber' : 'emerald'

              return (
                <div key={topic.topic_id} className={`p-4 hover:bg-slate-50/50 transition-colors ${isViewing ? 'bg-indigo-50/30' : ''}`}>
                  <div className="flex items-center gap-4">
                    {/* Status indicator */}
                    <div className={`w-2.5 h-2.5 rounded-full shrink-0 ${
                      !isEnabled ? 'bg-slate-300' : statusColor === 'rose' ? 'bg-rose-500 animate-pulse' : statusColor === 'amber' ? 'bg-amber-500 animate-pulse' : 'bg-emerald-500 animate-pulse'
                    }`} />

                    {/* Topic info */}
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center gap-2 mb-1">
                        <h4 className="text-sm font-semibold text-slate-900 truncate">{topic.topic_name}</h4>
                        <span className={`text-[9px] px-1.5 py-0.5 rounded-full font-bold uppercase tracking-wider ${
                          isEnabled ? 'bg-emerald-100 text-emerald-700' : 'bg-slate-100 text-slate-500'
                        }`}>
                          {isEnabled ? 'Auto' : 'Dừng'}
                        </span>
                      </div>
                      <div className="flex items-center gap-3 text-[11px] text-slate-400">
                        <span className="flex items-center gap-1">
                          {topic.platforms.map(p => {
                            const PIcon = PLATFORM_ICON[p] || Globe
                            return <PIcon key={p} size={10} className="text-slate-400" />
                          })}
                        </span>
                        <span>•</span>
                        <span>{Number(topic.recent_articles_7d ?? topic.recent_articles_24h ?? 0)} bài/7d</span>
                        <span>•</span>
                        <span>{Number(topic.recent_comments_7d ?? topic.recent_comments_24h ?? 0)} BL/7d</span>
                        {Number(topic.negative_ratio_7d ?? topic.negative_ratio_24h ?? 0) > 0 && (
                          <>
                            <span>•</span>
                            <span className={Number(topic.negative_ratio_7d ?? topic.negative_ratio_24h ?? 0) >= 30 ? 'text-rose-500 font-semibold' : ''}>
                              {Number(topic.negative_ratio_7d ?? topic.negative_ratio_24h ?? 0)}% tiêu cực
                            </span>
                          </>
                        )}
                      </div>
                    </div>

                    {/* Actions */}
                    <div className="flex items-center gap-1.5 shrink-0">
                      <button
                        onClick={() => handleViewTopicContent(topic.topic_id)}
                        className={`p-2 rounded-lg transition-colors ${isViewing ? 'bg-indigo-100 text-indigo-600' : 'text-slate-400 hover:bg-slate-100 hover:text-slate-600'}`}
                        title="Xem chi tiết"
                      >
                        <Eye size={15} />
                      </button>

                      <button
                        onClick={() => handleRefreshTopic(topic.topic_id)}
                        disabled={isRefreshing}
                        className="p-2 rounded-lg text-slate-400 hover:bg-blue-50 hover:text-blue-600 transition-colors disabled:opacity-50"
                        title="Crawl ngay"
                      >
                        {isRefreshing ? <Loader2 size={15} className="animate-spin" /> : <RefreshCw size={15} />}
                      </button>

                      <button
                        onClick={() => handleToggleAutopilot(topic.topic_id)}
                        disabled={isToggling}
                        className={`p-2 rounded-lg transition-all ${
                          isEnabled
                            ? 'text-emerald-600 hover:bg-rose-50 hover:text-rose-600'
                            : 'text-slate-400 hover:bg-emerald-50 hover:text-emerald-600'
                        } disabled:opacity-50`}
                        title={isEnabled ? 'Dừng auto-pilot' : 'Bật auto-pilot'}
                      >
                        {isToggling ? <Loader2 size={15} className="animate-spin" /> : <Power size={15} />}
                      </button>
                    </div>
                  </div>
                </div>
              )
            })}
          </div>
        </div>
      )}

      {/* ═══ SETUP NEW MONITORING FORM ═══ */}
      <CrawlForm
        monitoringForm={monitoringForm}
        setMonitoringForm={setMonitoringForm}
        crawlStatus={crawlStatus}
        onSetupMonitoring={handleSetupMonitoring}
      />

      {/* MONITORING RESULT SUMMARY */}
      {monitoringResult && (
        <div className="rounded-2xl border border-indigo-100 bg-gradient-to-br from-indigo-50/80 via-white to-blue-50/60 p-6 shadow-sm animate-slide-up">
          <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 mb-4">
            <div>
              <h3 className="text-base font-bold text-slate-900">Kết quả Giám sát: {monitoringResult.topic_name}</h3>
              <p className="text-xs text-slate-500 mt-0.5">{monitoringResult.articles_count} bài · {monitoringResult.comments_count} bình luận</p>
            </div>
            <div className={`flex items-center gap-2 px-3 py-1.5 rounded-full text-xs font-bold ${
              trendNegativeRatio >= 45 ? 'bg-rose-100 text-rose-700' :
              trendNegativeRatio >= 25 ? 'bg-amber-100 text-amber-700' :
              'bg-emerald-100 text-emerald-700'
            }`}>
              {dominantTrend === 'negative' ? <TrendingDown size={12} /> : dominantTrend === 'positive' ? <TrendingUp size={12} /> : <Minus size={12} />}
              {dominantTrend.toUpperCase()} · Tiêu cực {trendNegativeRatio}%
            </div>
          </div>

          <div className="flex flex-wrap gap-1.5 mb-4">
            {monitoringResult.extracted_keywords?.map((kw) => (
              <span key={kw} className="px-2 py-0.5 rounded-full text-[11px] font-medium bg-white border border-indigo-100 text-indigo-700">
                #{kw}
              </span>
            ))}
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="rounded-xl border border-indigo-100 bg-white p-4">
              <p className="text-xs font-bold text-indigo-600 mb-2 uppercase tracking-wider">Xu hướng Truyền thông</p>
              <p className="text-sm text-slate-700 leading-relaxed">
                {monitoringResult.community_trend?.summary || 'Đang tổng hợp xu hướng...'}
              </p>
            </div>

            <div className="rounded-xl border border-rose-100 bg-rose-50/50 p-4">
              <p className="text-xs font-bold text-rose-600 mb-2 uppercase tracking-wider">Bình luận Tiêu cực Tiêu biểu</p>
              <div className="space-y-2">
                {negativeRepresentativeComments.length > 0 ? (
                  negativeRepresentativeComments.map((item) => (
                    <div key={item.comment_id} className="text-sm text-slate-700 pl-3 border-l-2 border-rose-200">
                      "{item.comment_text}"
                    </div>
                  ))
                ) : (
                  <p className="text-sm text-slate-500 italic">Chưa ghi nhận bình luận tiêu cực.</p>
                )}
              </div>
            </div>
          </div>

          {trendNegativeRatio >= 30 && (
            <div className="mt-4 rounded-xl border border-amber-200 bg-amber-50 p-4">
              <p className="text-xs font-bold text-amber-700 mb-2 flex items-center gap-1.5">
                <AlertTriangle size={13} /> Đề xuất Hành động
              </p>
              <div className="text-sm text-amber-800 space-y-1">
                <p>• Phản hồi chính thức trong 2-4 giờ đầu với thông điệp nhất quán.</p>
                <p>• Xử lý nhóm ý kiến tiêu cực có tần suất cao nhất trước.</p>
                <p>• Chuẩn bị Q&A ngắn cho CSKH để giảm lan truyền tiêu cực.</p>
              </div>
            </div>
          )}
        </div>
      )}

      {/* TOPIC CONTENT DETAIL */}
      {monitoringTopicContent && (
        <div className="rounded-2xl border border-slate-200 bg-white shadow-sm animate-slide-up">
          <div className="border-b border-slate-100">
            <button
              onClick={() => setShowDebug(!showDebug)}
              className="flex items-center justify-between w-full px-6 py-3 text-left hover:bg-slate-50 transition-colors"
            >
              <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider flex items-center gap-2">
                <Clock size={13} /> Nhật ký Crawl ({monitoringDebugRuns.length} lần)
              </span>
              <ChevronDown size={14} className={`text-slate-400 transition-transform ${showDebug ? 'rotate-180' : ''}`} />
            </button>
            {showDebug && (
              <div className="px-6 pb-4 space-y-2 max-h-44 overflow-y-auto">
                {monitoringDebugRuns.map((run) => (
                  <div key={run.run_id} className="flex items-center justify-between rounded-lg border border-slate-100 bg-slate-50/50 px-3 py-2 text-xs">
                    <div className="flex items-center gap-2">
                      <span className={`w-2 h-2 rounded-full ${run.status === 'success' ? 'bg-emerald-500' : run.status === 'failed' ? 'bg-rose-500' : 'bg-amber-500'}`} />
                      <span className="font-semibold text-slate-700">#{run.run_id}</span>
                      <span className="text-slate-400">{run.trigger_type}</span>
                    </div>
                    <span className="text-slate-500">
                      {run.crawled_success_count} OK · {run.crawled_failed_count} fail · {run.comments_count} BL
                    </span>
                  </div>
                ))}
                {monitoringDebugRuns.length === 0 && (
                  <p className="text-xs text-slate-400 py-2">Chưa có log crawl.</p>
                )}
              </div>
            )}
          </div>

          <div className="p-6 space-y-5">
            <div className="flex items-center justify-between">
              <h3 className="text-lg font-bold text-slate-900">
                {monitoringTopicContent.topic_name}
              </h3>
              <span className="text-xs text-slate-400">{monitoringTopicContent.window_days} ngày gần nhất</span>
            </div>

            {selectedTopicOverview && (
              <div className="space-y-4">
                <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                  <StatCard label="Tổng bài viết" value={selectedTopicOverview.total_articles} color="slate" />
                  <StatCard label="Tổng bình luận" value={selectedTopicOverview.total_comments} color="indigo" />
                  <StatCard label="Tỷ lệ Tiêu cực" value={`${selectedTopicOverview.negative_ratio}%`} color="rose" />
                  <StatCard label="Xu hướng chính" value={selectedTopicOverview.dominant_sentiment?.toUpperCase()} color="blue" />
                </div>

                <div className="rounded-xl border border-indigo-100 bg-indigo-50/50 p-4">
                  <p className="text-xs font-bold text-indigo-600 mb-1.5 uppercase tracking-wider">Tóm tắt & Xu hướng</p>
                  <p className="text-sm text-slate-700 leading-relaxed">{selectedTopicOverview.trend_summary}</p>
                  {(selectedTopicOverview.top_sources || []).length > 0 && (
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {selectedTopicOverview.top_sources.map((src) => (
                        <span key={src} className="px-2 py-0.5 rounded-full text-[11px] bg-white border border-indigo-100 text-indigo-700 font-medium">{src}</span>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* TAB BAR */}
            <div className="flex items-center gap-1 bg-slate-100 rounded-xl p-1">
              {[
                { id: 'overview', label: 'Tổng quan', icon: BarChart3 },
                { id: 'articles', label: `Bài viết (${monitoringTopicContent.articles?.length || 0})`, icon: FileText },
                { id: 'comments', label: `Bình luận (${monitoringTopicContent.comments?.length || 0})`, icon: MessageSquare },
              ].map((tab) => {
                const Icon = tab.icon
                return (
                  <button
                    key={tab.id}
                    onClick={() => setContentTab(tab.id)}
                    className={`flex items-center gap-1.5 flex-1 justify-center px-3 py-2 rounded-lg text-sm font-medium transition-all ${
                      contentTab === tab.id ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-500 hover:text-slate-700'
                    }`}
                  >
                    <Icon size={14} /> {tab.label}
                  </button>
                )
              })}
            </div>

            {/* TAB: OVERVIEW */}
            {contentTab === 'overview' && (
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
                <div>
                  <h4 className="text-sm font-bold text-slate-700 mb-3 flex items-center gap-1.5">
                    <FileText size={14} className="text-indigo-500" /> Bài viết mới nhất
                  </h4>
                  <div className="space-y-2.5">
                    {(monitoringTopicContent.articles || []).slice(0, 5).map((article) => (
                      <div
                        key={article.article_id}
                        role="button"
                        tabIndex={0}
                        onClick={() => navigate(`/news-monitor/articles/${article.article_id}`)}
                        onKeyDown={(e) => e.key === 'Enter' && navigate(`/news-monitor/articles/${article.article_id}`)}
                        className="group cursor-pointer rounded-xl border border-slate-100 p-3.5 transition-colors hover:border-indigo-200 hover:bg-indigo-50/40"
                      >
                        <div className="flex items-start justify-between gap-2">
                          <p className="text-sm font-medium text-slate-900 line-clamp-2 flex-1">{article.title}</p>
                          <SentimentBadge sentiment={article.sentiment} size="xs" />
                        </div>
                        <div className="flex items-center gap-3 mt-2 text-[11px] text-slate-400">
                          <span>{article.source}</span>
                          <span>·</span>
                          <span>{article.comments_count} bình luận</span>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
                <div>
                  <h4 className="text-sm font-bold text-slate-700 mb-3 flex items-center gap-1.5">
                    <MessageSquare size={14} className="text-blue-500" /> Bình luận mới nhất
                  </h4>
                  <div className="space-y-2.5">
                    {(monitoringTopicContent.comments || []).slice(0, 5).map((comment) => (
                      <div key={comment.comment_id} className="rounded-xl border border-slate-100 p-3.5 hover:bg-slate-50 transition-colors">
                        <div className="flex items-center justify-between gap-2 mb-1.5">
                          <p className="text-xs font-semibold text-slate-700">{comment.username || 'Ẩn danh'} <span className="text-slate-400 font-normal">· {comment.source}</span></p>
                          <SentimentBadge sentiment={comment.sentiment} size="xs" />
                        </div>
                        <p className="text-sm text-slate-600 line-clamp-2">{comment.comment_text}</p>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            )}

            {/* TAB: ARTICLES */}
            {contentTab === 'articles' && (
              <div className="space-y-4">
                <div className="grid grid-cols-1 md:grid-cols-4 gap-2.5">
                  <div className="md:col-span-2 relative">
                    <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
                    <input
                      value={articleSearch}
                      onChange={(e) => setArticleSearch(e.target.value)}
                      placeholder="Tìm theo tiêu đề, từ khóa..."
                      className="w-full rounded-xl border border-slate-200 pl-9 pr-3 py-2.5 text-sm focus:ring-2 focus:ring-indigo-300"
                    />
                  </div>
                  <select
                    value={articleSourceFilter}
                    onChange={(e) => setArticleSourceFilter(e.target.value)}
                    className="rounded-xl border border-slate-200 px-3 py-2.5 text-sm"
                  >
                    <option value="all">Tất cả nguồn</option>
                    {contentSourceOptions.map((src) => <option key={src} value={src}>{src}</option>)}
                  </select>
                  <select
                    value={articleSentimentFilter}
                    onChange={(e) => setArticleSentimentFilter(e.target.value)}
                    className="rounded-xl border border-slate-200 px-3 py-2.5 text-sm"
                  >
                    <option value="all">Tất cả sắc thái</option>
                    <option value="positive">Tích cực</option>
                    <option value="neutral">Trung lập</option>
                    <option value="negative">Tiêu cực</option>
                  </select>
                </div>

                <div className="space-y-2.5 max-h-[30rem] overflow-y-auto pr-1 scrollbar-thin scrollbar-thumb-slate-200">
                  {filteredTopicArticles.map((article) => (
                    <div
                      key={article.article_id}
                      className="group rounded-xl border border-slate-100 p-4 transition-all hover:border-slate-200 hover:bg-slate-50/50"
                    >
                      <div className="flex items-start justify-between gap-3">
                        <button
                          type="button"
                          onClick={() => navigate(`/news-monitor/articles/${article.article_id}`)}
                          className="flex-1 min-w-0 text-left"
                        >
                          <p className="text-sm font-semibold text-slate-900 line-clamp-2">{article.title}</p>
                          <p className="text-xs text-slate-500 mt-1.5 line-clamp-2">{article.summary || 'Không có tóm tắt.'}</p>
                          <div className="flex items-center gap-3 mt-2 text-[11px] text-slate-400">
                            <span className="font-medium">{article.source}</span>
                            <span>·</span>
                            <span>{article.comments_count} bình luận</span>
                          </div>
                          <p className="mt-2 text-[11px] font-semibold text-indigo-600">Xem như Phân tích URL →</p>
                        </button>
                        <div className="flex flex-col items-end gap-2 shrink-0">
                          <SentimentBadge sentiment={article.sentiment} />
                          <a
                            href={article.source_url}
                            target="_blank"
                            rel="noreferrer"
                            className="opacity-0 group-hover:opacity-100 transition-opacity text-xs text-indigo-600 hover:underline flex items-center gap-1"
                          >
                            <ExternalLink size={11} /> Mở báo
                          </a>
                        </div>
                      </div>
                    </div>
                  ))}
                  {filteredTopicArticles.length === 0 && (
                    <div className="text-center py-8 text-sm text-slate-400">Không có bài viết phù hợp bộ lọc.</div>
                  )}
                </div>
              </div>
            )}

            {/* TAB: COMMENTS */}
            {contentTab === 'comments' && (
              <div className="space-y-4">
                <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
                  <div className="md:col-span-2 relative">
                    <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
                    <input
                      value={commentSearch}
                      onChange={(e) => setCommentSearch(e.target.value)}
                      placeholder="Tìm theo nội dung bình luận..."
                      className="w-full rounded-xl border border-slate-200 pl-9 pr-3 py-2.5 text-sm focus:ring-2 focus:ring-indigo-300"
                    />
                  </div>
                  <select
                    value={commentSentimentFilter}
                    onChange={(e) => setCommentSentimentFilter(e.target.value)}
                    className="rounded-xl border border-slate-200 px-3 py-2.5 text-sm"
                  >
                    <option value="all">Tất cả sắc thái</option>
                    <option value="positive">Tích cực</option>
                    <option value="neutral">Trung lập</option>
                    <option value="negative">Tiêu cực</option>
                  </select>
                </div>

                <div className="space-y-2.5 max-h-[30rem] overflow-y-auto pr-1 scrollbar-thin scrollbar-thumb-slate-200">
                  {filteredTopicComments.map((comment) => (
                    <div key={comment.comment_id} className="rounded-xl border border-slate-100 p-4 hover:bg-slate-50/50 transition-all">
                      <div className="flex items-center justify-between gap-2 mb-2">
                        <div className="flex items-center gap-2">
                          <div className="w-7 h-7 rounded-full bg-gradient-to-br from-slate-200 to-slate-300 flex items-center justify-center text-[10px] font-bold text-slate-600">
                            {(comment.username || 'A')[0].toUpperCase()}
                          </div>
                          <div>
                            <p className="text-xs font-semibold text-slate-800">{comment.username || 'Ẩn danh'}</p>
                            <p className="text-[10px] text-slate-400">{comment.source}</p>
                          </div>
                        </div>
                        <SentimentBadge sentiment={comment.sentiment} size="xs" />
                      </div>
                      <p className="text-sm text-slate-700 leading-relaxed">{comment.comment_text}</p>
                      {comment.article_title && (
                        <div className="mt-2 text-[11px] text-slate-400 flex items-center gap-1">
                          <FileText size={10} /> {comment.article_title}
                        </div>
                      )}
                    </div>
                  ))}
                  {filteredTopicComments.length === 0 && (
                    <div className="text-center py-8 text-sm text-slate-400">Không có bình luận phù hợp bộ lọc.</div>
                  )}
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
