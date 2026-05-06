import { useState, useEffect } from 'react'
import { useParams, Link } from 'react-router-dom'
import {
  AreaChart, Area, BarChart, Bar, Cell,
  XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer
} from 'recharts'
import { getTopicTimeline } from '../services/api'
import {
  TrendingUp, TrendingDown, Minus, ArrowLeft, Loader2,
  AlertTriangle, MessageSquare, Calendar, Activity
} from 'lucide-react'

const SENTIMENT_COLORS = { positive: '#10b981', neutral: '#f59e0b', negative: '#ef4444' }

function SentimentBadge({ sentiment }) {
  const cfg = {
    positive: { bg: 'bg-emerald-50', text: 'text-emerald-700', border: 'border-emerald-200', label: 'Tích cực', icon: TrendingUp },
    negative: { bg: 'bg-rose-50', text: 'text-rose-700', border: 'border-rose-200', label: 'Tiêu cực', icon: TrendingDown },
    neutral: { bg: 'bg-amber-50', text: 'text-amber-700', border: 'border-amber-200', label: 'Trung lập', icon: Minus },
  }
  const c = cfg[sentiment] || cfg.neutral
  const Icon = c.icon
  return (
    <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold border ${c.bg} ${c.text} ${c.border}`}>
      <Icon size={10} /> {c.label}
    </span>
  )
}

const CustomTooltip = ({ active, payload, label }) => {
  if (!active || !payload?.length) return null
  return (
    <div className="bg-white/95 backdrop-blur-sm rounded-xl px-4 py-3 shadow-xl border border-slate-100">
      <p className="text-xs font-semibold text-slate-500 mb-1">{label}</p>
      {payload.map((p, i) => (
        <p key={i} className="text-sm font-bold" style={{ color: p.color }}>
          {p.name}: {p.value?.toLocaleString()}
        </p>
      ))}
    </div>
  )
}

export default function SentimentTimeline() {
  const { topicId } = useParams()
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [days, setDays] = useState(30)

  useEffect(() => {
    const load = async () => {
      setLoading(true)
      setError(null)
      try {
        const res = await getTopicTimeline(topicId, { days })
        setData(res)
      } catch (err) {
        setError('Không thể tải dữ liệu timeline')
        console.error(err)
      } finally {
        setLoading(false)
      }
    }
    load()
  }, [topicId, days])

  if (loading) {
    return (
      <div className="flex items-center justify-center h-[60vh]">
        <Loader2 className="w-8 h-8 text-indigo-500 animate-spin" />
      </div>
    )
  }

  if (error) {
    return (
      <div className="flex flex-col items-center justify-center h-[60vh] gap-4">
        <AlertTriangle className="w-12 h-12 text-rose-400" />
        <p className="text-lg font-semibold text-slate-700">{error}</p>
        <Link to="/topics" className="btn btn-primary">Quay lại</Link>
      </div>
    )
  }

  const timeline = data?.timeline || []
  const comments = data?.highlight_comments || []

  const totals = timeline.reduce((acc, d) => ({
    positive: acc.positive + (d.positive || 0),
    neutral: acc.neutral + (d.neutral || 0),
    negative: acc.negative + (d.negative || 0),
    total: acc.total + (d.total || 0),
  }), { positive: 0, neutral: 0, negative: 0, total: 0 })

  const summaryData = [
    { name: 'Tích cực', value: totals.positive, color: SENTIMENT_COLORS.positive },
    { name: 'Trung lập', value: totals.neutral, color: SENTIMENT_COLORS.neutral },
    { name: 'Tiêu cực', value: totals.negative, color: SENTIMENT_COLORS.negative },
  ]

  return (
    <div className="space-y-6 animate-fade-in">
      {/* Header */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <Link to="/topics" className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-500 hover:text-indigo-600 mb-2">
            <ArrowLeft size={14} /> Quay lại Chủ đề
          </Link>
          <h1 className="text-2xl font-black text-slate-900">
            Xu hướng Dư luận: <span className="text-indigo-600">{data?.topic_name || `Topic #${topicId}`}</span>
          </h1>
          <p className="text-sm text-slate-500 mt-1">Phân tích sentiment theo thời gian trong {days} ngày qua</p>
        </div>
        <div className="flex items-center gap-3">
          <Calendar size={16} className="text-slate-400" />
          <select
            value={days}
            onChange={(e) => setDays(Number(e.target.value))}
            className="rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-sm font-medium text-slate-700 shadow-sm focus:ring-2 focus:ring-indigo-300"
          >
            <option value={7}>7 ngày</option>
            <option value={14}>14 ngày</option>
            <option value={30}>30 ngày</option>
            <option value={60}>60 ngày</option>
            <option value={90}>90 ngày</option>
          </select>
        </div>
      </div>

      {/* Summary KPIs */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        {[
          { label: 'Tổng bài viết', value: totals.total, gradient: 'from-indigo-500 to-blue-500' },
          { label: 'Tích cực', value: totals.positive, gradient: 'from-emerald-500 to-teal-500' },
          { label: 'Trung lập', value: totals.neutral, gradient: 'from-amber-500 to-yellow-500' },
          { label: 'Tiêu cực', value: totals.negative, gradient: 'from-rose-500 to-red-500' },
        ].map((kpi) => (
          <div key={kpi.label} className="bg-white rounded-2xl border border-slate-100 p-5 shadow-sm">
            <p className="text-[11px] text-slate-500 font-medium uppercase tracking-wider">{kpi.label}</p>
            <p className="text-2xl font-black text-slate-900 mt-1">{kpi.value.toLocaleString()}</p>
            <div className={`mt-2 h-1.5 rounded-full bg-gradient-to-r ${kpi.gradient} opacity-40`} style={{ width: `${Math.min(100, (kpi.value / Math.max(totals.total, 1)) * 100)}%` }} />
          </div>
        ))}
      </div>

      {/* Sentiment Timeline Chart */}
      <div className="bg-white p-6 rounded-2xl shadow-sm border border-gray-100">
        <h2 className="text-base font-bold mb-5 flex items-center gap-2 text-slate-800">
          <Activity size={18} className="text-purple-500" /> Diễn biến Sentiment
        </h2>
        {timeline.length === 0 ? (
          <div className="flex items-center justify-center h-64 text-slate-400 text-sm">Chưa có dữ liệu trong khoảng thời gian này</div>
        ) : (
          <div className="h-80">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={timeline}>
                <defs>
                  <linearGradient id="tlPos" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#10b981" stopOpacity={0.35} />
                    <stop offset="100%" stopColor="#10b981" stopOpacity={0.02} />
                  </linearGradient>
                  <linearGradient id="tlNeu" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#f59e0b" stopOpacity={0.25} />
                    <stop offset="100%" stopColor="#f59e0b" stopOpacity={0.02} />
                  </linearGradient>
                  <linearGradient id="tlNeg" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#ef4444" stopOpacity={0.35} />
                    <stop offset="100%" stopColor="#ef4444" stopOpacity={0.02} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#f0f0f0" />
                <XAxis dataKey="date" tick={{ fill: '#94a3b8', fontSize: 11 }} axisLine={false} tickLine={false} tickFormatter={(v) => v?.slice(5) || v} />
                <YAxis tick={{ fill: '#94a3b8', fontSize: 11 }} axisLine={false} tickLine={false} />
                <Tooltip content={<CustomTooltip />} />
                <Legend />
                <Area type="monotone" dataKey="positive" name="Tích cực" stroke="#10b981" strokeWidth={2.5} fill="url(#tlPos)" dot={{ r: 3, fill: '#fff', strokeWidth: 2 }} activeDot={{ r: 6 }} />
                <Area type="monotone" dataKey="neutral" name="Trung lập" stroke="#f59e0b" strokeWidth={2} fill="url(#tlNeu)" dot={false} />
                <Area type="monotone" dataKey="negative" name="Tiêu cực" stroke="#ef4444" strokeWidth={2.5} fill="url(#tlNeg)" dot={{ r: 3, fill: '#fff', strokeWidth: 2 }} activeDot={{ r: 6 }} />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        )}
      </div>

      {/* Sentiment Distribution Bar */}
      {totals.total > 0 && (
        <div className="bg-white p-6 rounded-2xl shadow-sm border border-gray-100">
          <h2 className="text-base font-bold mb-4 text-slate-800">Tỷ lệ Sentiment tổng thể</h2>
          <div className="flex rounded-full overflow-hidden h-4 bg-slate-100">
            {summaryData.map((d) => (
              <div
                key={d.name}
                style={{ width: `${(d.value / Math.max(totals.total, 1)) * 100}%`, backgroundColor: d.color }}
                className="transition-all duration-500 first:rounded-l-full last:rounded-r-full"
                title={`${d.name}: ${d.value} (${((d.value / Math.max(totals.total, 1)) * 100).toFixed(1)}%)`}
              />
            ))}
          </div>
          <div className="flex justify-between mt-3">
            {summaryData.map((d) => (
              <div key={d.name} className="flex items-center gap-2">
                <span className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: d.color }} />
                <span className="text-xs font-medium text-slate-600">{d.name}: {d.value} ({((d.value / Math.max(totals.total, 1)) * 100).toFixed(1)}%)</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Highlight Negative Comments */}
      {comments.length > 0 && (
        <div className="bg-white p-6 rounded-2xl shadow-sm border border-gray-100">
          <h2 className="text-base font-bold mb-4 flex items-center gap-2 text-slate-800">
            <MessageSquare size={16} className="text-rose-500" /> Bình luận Tiêu cực Nổi bật
          </h2>
          <div className="space-y-3">
            {comments.slice(0, 10).map((c, i) => (
              <div key={i} className="flex gap-3 p-4 bg-rose-50/50 rounded-xl border border-rose-100">
                <div className="w-8 h-8 rounded-lg bg-rose-100 flex items-center justify-center shrink-0">
                  <AlertTriangle size={14} className="text-rose-500" />
                </div>
                <div className="flex-1 min-w-0">
                  <p className="text-sm text-slate-700 leading-relaxed">{c.text}</p>
                  <div className="flex items-center gap-3 mt-2">
                    <span className="text-[11px] font-medium text-slate-500">{c.username}</span>
                    <SentimentBadge sentiment={c.sentiment} />
                    {c.created_at && (
                      <span className="text-[10px] text-slate-400">{new Date(c.created_at).toLocaleDateString('vi-VN')}</span>
                    )}
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
