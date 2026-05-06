import { useState, useEffect, useMemo } from 'react'
import { useParams, Link, useNavigate } from 'react-router-dom'
import { useCommandCenter } from '../contexts/CommandCenterContext'
import {
  getNews,
  updateNewsArticle,
  getTopic,
  exportNewsCsv,
  exportNewsExcel,
  exportNewsPdf,
  getTopicStatistics,
  getSources,
  getTopicNewsInsights,
} from '../services/api'

export default function News() {
  const { topicId } = useParams()
  const navigate = useNavigate()
  const { setTopicId } = useCommandCenter()
  const [news, setNews] = useState([])
  const [topic, setTopic] = useState(null)
  const [stats, setStats] = useState(null)
  const [insights, setInsights] = useState(null)
  const [loading, setLoading] = useState(true)
  const [insightLoading, setInsightLoading] = useState(true)
  const [filter, setFilter] = useState({
    sentiment: '',
    source: '',
    is_spam: null,
    is_saved: null
  })
  const [sources, setSources] = useState([])

  const handleExport = async () => {
    try {
      const blob = await exportNewsCsv(topicId)
      const url = window.URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `topic_${topicId}_news.csv`
      a.click()
      window.URL.revokeObjectURL(url)
    } catch (error) {
      console.error('Export error:', error)
      alert('Không thể export CSV')
    }
  }

  const handleExportExcel = async () => {
    try {
      const blob = await exportNewsExcel(topicId)
      const url = window.URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `topic_${topicId}_news.xlsx`
      a.click()
      window.URL.revokeObjectURL(url)
    } catch (error) {
      console.error('Export excel error:', error)
      alert('Không thể export Excel')
    }
  }

  const handleExportPdf = async () => {
    try {
      const blob = await exportNewsPdf(topicId)
      const url = window.URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `topic_${topicId}_news.pdf`
      a.click()
      window.URL.revokeObjectURL(url)
    } catch (error) {
      console.error('Export pdf error:', error)
      alert('Không thể export PDF')
    }
  }

  useEffect(() => {
    if (topicId) setTopicId(Number(topicId))
  }, [topicId, setTopicId])

  useEffect(() => {
    if (topicId) {
      loadTopic()
      loadStats()
      loadNews()
      loadSources()
      loadInsights()
    }
  }, [topicId, filter])

  /** Auto-pilot cào nền: làm mới danh sách định kỳ khi chủ đề bật giám sát tự động (không cần F5). */
  useEffect(() => {
    if (!topicId || !topic?.auto_monitor_enabled) return undefined
    const tickMs = 90_000
    const id = window.setInterval(() => {
      loadTopic()
      loadStats()
      loadNews()
      loadSources()
      loadInsights()
    }, tickMs)
    return () => window.clearInterval(id)
  }, [topicId, topic?.auto_monitor_enabled, filter])

  const loadTopic = async () => {
    try {
      const data = await getTopic(topicId)
      setTopic(data)
    } catch (error) {
      console.error('Error loading topic:', error)
    }
  }

  const loadStats = async () => {
    try {
      const data = await getTopicStatistics(topicId, 30)
      setStats(data)
    } catch (error) {
      console.error('Error loading topic stats:', error)
    }
  }

  const loadNews = async () => {
    setLoading(true)
    try {
      const params = {}
      if (filter.sentiment) params.sentiment = filter.sentiment
      if (filter.source) params.source = filter.source
      if (filter.is_spam !== null) params.is_spam = filter.is_spam
      if (filter.is_saved !== null) params.is_saved = filter.is_saved

      const data = await getNews(topicId, params)
      setNews(data)
    } catch (error) {
      console.error('Error loading news:', error)
    } finally {
      setLoading(false)
    }
  }

  const loadInsights = async () => {
    setInsightLoading(true)
    try {
      const data = await getTopicNewsInsights(topicId, { days: 30, hours: 24 })
      setInsights(data)
    } catch (error) {
      console.error('Error loading insights:', error)
      setInsights(null)
    } finally {
      setInsightLoading(false)
    }
  }

  const loadSources = async () => {
    try {
      const data = await getSources()
      setSources(data)
    } catch (error) {
      console.error('Error loading sources:', error)
    }
  }

  const handleUpdate = async (articleId, updates) => {
    try {
      await updateNewsArticle(articleId, updates)
      loadNews()
    } catch (error) {
      console.error('Error updating article:', error)
      alert('Có lỗi xảy ra')
    }
  }

  const getSentimentColor = (sentiment) => {
    switch (sentiment) {
      case 'positive':
        return 'bg-green-100 text-green-800 border-green-300'
      case 'negative':
        return 'bg-red-100 text-red-800 border-red-300'
      case 'neutral':
        return 'bg-yellow-100 text-yellow-800 border-yellow-300'
      default:
        return 'bg-gray-100 text-gray-800 border-gray-300'
    }
  }

  const getSentimentLabel = (sentiment) => {
    switch (sentiment) {
      case 'positive':
        return 'Tích cực'
      case 'negative':
        return 'Tiêu cực'
      case 'neutral':
        return 'Trung lập'
      default:
        return sentiment
    }
  }

  const officialNews = topic?.narrative_profile === 'official_news'
  const articleToneLabel = (sentiment) =>
    officialNews ? `${getSentimentLabel(sentiment)} (nhãn model · tham khảo)` : getSentimentLabel(sentiment)
  const snapshot = insights?.topic_overview || {}
  const keywordPack = insights?.keyword_insight_pack || {}
  const topCurrentKeywords = keywordPack?.top_keywords_current || []
  const risingKeywords = keywordPack?.rising_keywords || []
  const fallingKeywords = keywordPack?.falling_keywords || []
  const quickActions = insights?.recommended_actions || []
  const evidenceRows = insights?.evidence || []
  const aiBrief = insights?.ai_brief?.lines || []
  const confidence = insights?.confidence || {}
  const sentimentStats = snapshot?.sentiment_ratio || {}

  const compactTrend = useMemo(() => {
    if (!stats?.articles_by_day?.length) return []
    const maxCount = Math.max(...stats.articles_by_day.map((d) => Number(d.count || 0)), 1)
    return stats.articles_by_day.slice(-14).map((item) => ({
      ...item,
      height: Math.max(6, Math.round((Number(item.count || 0) / maxCount) * 56)),
    }))
  }, [stats])

  return (
    <div className="space-y-6">
      <div>
        <Link to="/topics" className="text-primary-600 hover:text-primary-700 mb-4 inline-block">
          ← Quay lại danh sách chủ đề
        </Link>
        {topic && (
          <div className="mt-2">
            <h1 className="text-3xl font-bold text-gray-900 mb-2">{topic.name}</h1>
            <p className="text-gray-600">
              Từ khóa: <span className="font-medium">{topic.main_keyword}</span>
            </p>
            {topic.description && (
              <p className="text-sm text-gray-500 mt-1">{topic.description}</p>
            )}
          </div>
        )}
        {officialNews && (
          <div className="mt-4 rounded-lg border border-sky-200 bg-sky-50 px-4 py-3 text-sm text-sky-950">
            <p className="font-semibold">Chế độ chủ đề chỉ báo điện tử</p>
            <p className="mt-1 text-sky-900/90">
              Sắc thái gắn cho <strong>mỗi bài</strong> là kết quả mô hình trên đoạn văn bản — chỉ mang tính tham khảo,{' '}
              <strong>không</strong> dùng để kết luận báo chính thống hay tình hình toàn chủ đề.
              Diễn biến trên không gian mạng (nếu có) nên nhìn thêm qua <strong>bình luận</strong> đã crawl và các nguồn khác.
            </p>
          </div>
        )}
      </div>

      {/* Executive Snapshot */}
      <section className="grid gap-4 xl:grid-cols-5">
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <p className="text-xs font-bold uppercase tracking-wide text-slate-400">Tổng bài</p>
          <p className="mt-1 text-2xl font-black text-slate-900">{snapshot.total_articles ?? stats?.total_articles ?? 0}</p>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <p className="text-xs font-bold uppercase tracking-wide text-slate-400">Tổng bình luận</p>
          <p className="mt-1 text-2xl font-black text-slate-900">{snapshot.total_comments ?? 0}</p>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <p className="text-xs font-bold uppercase tracking-wide text-slate-400">Tỷ lệ tiêu cực</p>
          <p className="mt-1 text-2xl font-black text-rose-700">{Number(snapshot.negative_ratio || sentimentStats.negative || 0).toFixed(1)}%</p>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <p className="text-xs font-bold uppercase tracking-wide text-slate-400">Mức rủi ro</p>
          <p className="mt-1 text-2xl font-black text-slate-900">{(snapshot.risk_level || 'low').toUpperCase()}</p>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <p className="text-xs font-bold uppercase tracking-wide text-slate-400">Xu hướng 7d</p>
          <p className={`mt-1 text-2xl font-black ${Number(snapshot.trend_7d_delta_pct || 0) >= 0 ? 'text-amber-700' : 'text-emerald-700'}`}>
            {Number(snapshot.trend_7d_delta_pct || 0) >= 0 ? '+' : ''}{Number(snapshot.trend_7d_delta_pct || 0).toFixed(1)}%
          </p>
        </div>
      </section>

      <section className="rounded-2xl border border-indigo-200 bg-indigo-50/70 p-4">
        <p className="text-xs font-black uppercase tracking-wide text-indigo-500">Kết luận nhanh</p>
        <p className="mt-2 text-sm font-semibold text-indigo-900">
          {snapshot.quick_conclusion || 'Đang tổng hợp tín hiệu từ bài viết và nguồn.'}
        </p>
      </section>

      {/* Topic Intelligence */}
      <section className="grid gap-4 lg:grid-cols-3">
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm lg:col-span-2">
          <div className="flex items-center justify-between">
            <h3 className="text-lg font-black text-slate-900">Topic Intelligence</h3>
            <span className="text-xs font-bold text-slate-500">Confidence: {(confidence.level || 'low').toUpperCase()} ({Math.round((confidence.score || 0) * 100)}%)</span>
          </div>
          <div className="mt-3 grid gap-3 md:grid-cols-3">
            <div>
              <p className="text-xs font-bold uppercase text-emerald-600">Rising keywords</p>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {risingKeywords.slice(0, 6).map((k) => <span key={`r-${k.keyword}`} className="rounded-full bg-emerald-50 px-2 py-1 text-xs font-semibold text-emerald-700">#{k.keyword}</span>)}
                {!risingKeywords.length && <span className="text-xs text-slate-400">Chưa đủ dữ liệu</span>}
              </div>
            </div>
            <div>
              <p className="text-xs font-bold uppercase text-rose-600">Falling keywords</p>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {fallingKeywords.slice(0, 6).map((k) => <span key={`f-${k.keyword}`} className="rounded-full bg-rose-50 px-2 py-1 text-xs font-semibold text-rose-700">#{k.keyword}</span>)}
                {!fallingKeywords.length && <span className="text-xs text-slate-400">Không có biến động giảm rõ</span>}
              </div>
            </div>
            <div>
              <p className="text-xs font-bold uppercase text-sky-600">Ổn định / hiện tại</p>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {topCurrentKeywords.slice(0, 6).map((k) => <span key={`t-${k.keyword}`} className="rounded-full bg-sky-50 px-2 py-1 text-xs font-semibold text-sky-700">#{k.keyword}</span>)}
                {!topCurrentKeywords.length && <span className="text-xs text-slate-400">Chưa đủ dữ liệu</span>}
              </div>
            </div>
          </div>
          <div className="mt-4 rounded-xl border border-slate-200 bg-slate-50 p-3">
            <p className="text-xs font-bold uppercase text-slate-500">What changed?</p>
            <ul className="mt-2 space-y-1 text-sm text-slate-700">
              {(insights?.what_changed || []).map((line) => (
                <li key={line}>- {line}</li>
              ))}
            </ul>
          </div>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <h4 className="text-sm font-black uppercase tracking-wide text-slate-500">AI Brief 5 câu</h4>
          <div className="mt-3 space-y-2 text-sm text-slate-700">
            {aiBrief.map((line) => (
              <p key={line} className="rounded-lg bg-slate-50 px-3 py-2">{line}</p>
            ))}
            {!aiBrief.length && <p className="text-slate-400">Đang chờ dữ liệu để tạo brief.</p>}
          </div>
          <div className="mt-4 rounded-xl border border-slate-200 p-3">
            <p className="text-xs font-bold uppercase text-slate-500">Trend mini chart (14 ngày)</p>
            <div className="mt-2 flex items-end gap-1.5">
              {compactTrend.map((d) => (
                <div key={d.date} title={`${d.date}: ${d.count}`} className="w-3 rounded-t bg-indigo-300" style={{ height: `${d.height}px` }} />
              ))}
            </div>
          </div>
        </div>
      </section>

      {/* Action Center */}
      <section className="grid gap-4 lg:grid-cols-2">
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <h3 className="text-lg font-black text-slate-900">Action Center</h3>
          <div className="mt-3 space-y-2">
            {quickActions.map((item) => (
              <div key={`${item.priority}-${item.action}`} className="rounded-xl border border-slate-200 p-3">
                <p className="text-xs font-bold uppercase text-indigo-500">Ưu tiên {item.priority}</p>
                <p className="mt-1 text-sm font-semibold text-slate-900">{item.action}</p>
                <p className="mt-1 text-xs text-slate-600">Lý do: {item.reason}</p>
                <p className="text-xs text-emerald-700">Expected impact: {item.expected_impact}</p>
              </div>
            ))}
            {!quickActions.length && <p className="text-sm text-slate-400">Chưa có đề xuất hành động.</p>}
          </div>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <h4 className="text-sm font-black uppercase tracking-wide text-slate-500">Suggested responses</h4>
          <div className="mt-3 space-y-2 text-sm">
            <div className="rounded-lg bg-slate-50 p-3"><span className="font-bold text-slate-700">News-topic:</span> {insights?.suggested_responses?.news_topic}</div>
            <div className="rounded-lg bg-slate-50 p-3"><span className="font-bold text-slate-700">Social sentiment:</span> {insights?.suggested_responses?.social_sentiment}</div>
            <div className="rounded-lg bg-slate-50 p-3"><span className="font-bold text-slate-700">YouTube comments:</span> {insights?.suggested_responses?.youtube_comments}</div>
          </div>
        </div>
      </section>

      {/* Filters */}
      <div className="card">
        <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              {officialNews ? 'Sắc thái nội dung (nhãn model)' : 'Sắc thái'}
            </label>
            <select
              value={filter.sentiment}
              onChange={(e) => setFilter({ ...filter, sentiment: e.target.value })}
              className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
            >
              <option value="">Tất cả</option>
              <option value="positive">Tích cực</option>
              <option value="neutral">Trung lập</option>
              <option value="negative">Tiêu cực</option>
            </select>
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              Nguồn tin
            </label>
            <select
              value={filter.source}
              onChange={(e) => setFilter({ ...filter, source: e.target.value })}
              className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
            >
              <option value="">Tất cả</option>
              {sources.map((s) => (
                <option key={s.source} value={s.source}>
                  {s.source} ({s.count})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              Trạng thái
            </label>
            <select
              value={filter.is_spam === null ? '' : filter.is_spam ? 'spam' : 'not_spam'}
              onChange={(e) =>
                setFilter({
                  ...filter,
                  is_spam: e.target.value === '' ? null : e.target.value === 'spam'
                })
              }
              className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
            >
              <option value="">Tất cả</option>
              <option value="not_spam">Không phải rác</option>
              <option value="spam">Tin rác</option>
            </select>
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              Ghi nhớ
            </label>
            <select
              value={filter.is_saved === null ? '' : filter.is_saved ? 'saved' : 'not_saved'}
              onChange={(e) =>
                setFilter({
                  ...filter,
                  is_saved: e.target.value === '' ? null : e.target.value === 'saved'
                })
              }
              className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
            >
              <option value="">Tất cả</option>
              <option value="saved">Đã ghi nhớ</option>
              <option value="not_saved">Chưa ghi nhớ</option>
            </select>
          </div>
        </div>
      </div>

      <div className="flex justify-end">
        <button onClick={handleExport} className="btn btn-secondary">
          ⬇️ Export CSV
        </button>
        <button onClick={handleExportExcel} className="btn btn-secondary ml-2">
          ⬇️ Export Excel
        </button>
        <button onClick={handleExportPdf} className="btn btn-secondary ml-2">
          ⬇️ Export PDF
        </button>
      </div>

      {/* Evidence & Drill-down */}
      <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        <h3 className="text-lg font-black text-slate-900">Evidence & Drill-down</h3>
        <p className="mt-1 text-sm text-slate-500">Nguồn và bài viết đóng góp lớn vào tín hiệu hiện tại.</p>
        <div className="mt-3 space-y-2">
          {evidenceRows.map((row) => (
            <button
              key={row.article_id}
              type="button"
              onClick={() => navigate(`/news-monitor/articles/${row.article_id}`)}
              className="w-full rounded-xl border border-slate-200 p-3 text-left hover:bg-slate-50"
            >
              <div className="flex items-start justify-between gap-3">
                <div>
                  <p className="text-sm font-semibold text-slate-900">{row.title}</p>
                  <p className="text-xs text-slate-500">{row.source} • score {row.contribution_score}</p>
                </div>
                <span className={`rounded-full px-2 py-1 text-xs font-bold ${getSentimentColor(row.sentiment)}`}>{articleToneLabel(row.sentiment)}</span>
              </div>
            </button>
          ))}
          {!evidenceRows.length && <p className="text-sm text-slate-400">Chưa có bằng chứng nổi bật trong kỳ.</p>}
        </div>
      </section>

      {/* Articles list */}
      {loading ? (
        <div className="flex items-center justify-center h-64">
          <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-primary-600"></div>
        </div>
      ) : news.length === 0 ? (
        <div className="card text-center py-12">
          <p className="text-gray-500">Chưa có bình luận nào</p>
        </div>
      ) : (
        <div className="space-y-4">
          {news.map((article) => (
            <div key={article.id} className="card hover:shadow-lg transition-shadow">
              <div className="flex justify-between items-start mb-4">
                <div className="flex-1">
                  <h3 className="text-lg font-semibold text-gray-900 mb-2">
                    {article.title || 'Bình luận không tiêu đề'}
                  </h3>
                  {article.summary && (
                    <p className="text-gray-600 text-sm mb-2">{article.summary}</p>
                  )}
                  <div className="flex flex-wrap gap-2 text-sm text-gray-500">
                    {article.published_date && (
                      <span>
                        • {new Date(article.published_date).toLocaleDateString('vi-VN')}
                      </span>
                    )}
                    <span>• {article.view_count} lượt xem</span>
                  </div>
                </div>
                <div className="ml-4 flex items-start space-x-2">
                  {article.is_saved && (
                    <span className="text-yellow-500 text-xl" title="Đã ghi nhớ">
                      ⭐
                    </span>
                  )}
                  {article.is_spam && (
                    <span className="text-red-500 text-xl" title="Tin rác">
                      🗑️
                    </span>
                  )}
                  <span
                    className={`px-3 py-1 rounded-lg border-2 text-xs font-medium ${getSentimentColor(
                      article.sentiment
                    )}`}
                  >
                    {articleToneLabel(article.sentiment)}
                  </span>
                </div>
              </div>

              <div className="flex flex-wrap gap-2 pt-4 border-t border-gray-200">
                <button
                  onClick={() =>
                    handleUpdate(article.id, {
                      sentiment: article.sentiment === 'positive' ? 'neutral' : 'positive'
                    })
                  }
                  className={`px-3 py-1 rounded text-sm ${
                    article.sentiment === 'positive'
                      ? 'bg-green-100 text-green-700'
                      : 'bg-gray-100 text-gray-700 hover:bg-green-50'
                  }`}
                >
                  ✅ Tích cực
                </button>
                <button
                  onClick={() =>
                    handleUpdate(article.id, {
                      sentiment: article.sentiment === 'neutral' ? 'positive' : 'neutral'
                    })
                  }
                  className={`px-3 py-1 rounded text-sm ${
                    article.sentiment === 'neutral'
                      ? 'bg-yellow-100 text-yellow-700'
                      : 'bg-gray-100 text-gray-700 hover:bg-yellow-50'
                  }`}
                >
                  ➖ Trung lập
                </button>
                <button
                  onClick={() =>
                    handleUpdate(article.id, {
                      sentiment: article.sentiment === 'negative' ? 'neutral' : 'negative'
                    })
                  }
                  className={`px-3 py-1 rounded text-sm ${
                    article.sentiment === 'negative'
                      ? 'bg-red-100 text-red-700'
                      : 'bg-gray-100 text-gray-700 hover:bg-red-50'
                  }`}
                >
                  ❌ Tiêu cực
                </button>
                <button
                  onClick={() =>
                    handleUpdate(article.id, { is_spam: !article.is_spam })
                  }
                  className={`px-3 py-1 rounded text-sm ${
                    article.is_spam
                      ? 'bg-red-100 text-red-700'
                      : 'bg-gray-100 text-gray-700 hover:bg-red-50'
                  }`}
                >
                  {article.is_spam ? '🗑️ Bỏ đánh dấu rác' : '🗑️ Đánh dấu rác'}
                </button>
                <button
                  onClick={() =>
                    handleUpdate(article.id, { is_saved: !article.is_saved })
                  }
                  className={`px-3 py-1 rounded text-sm ${
                    article.is_saved
                      ? 'bg-yellow-100 text-yellow-700'
                      : 'bg-gray-100 text-gray-700 hover:bg-yellow-50'
                  }`}
                >
                  {article.is_saved ? '⭐ Bỏ ghi nhớ' : '⭐ Ghi nhớ'}
                </button>
                <button
                  onClick={() => navigate(`/news-monitor/articles/${article.id}`)}
                  className="px-3 py-1 rounded text-sm bg-blue-100 text-blue-700 hover:bg-blue-200"
                >
                  👁️ Xem chi tiết
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {insightLoading && <p className="text-sm text-slate-500">Đang phân tích insight chủ đề...</p>}
    </div>
  )
}
