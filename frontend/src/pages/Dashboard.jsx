import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, BarChart, Bar } from 'recharts'
import { AlertTriangle, Download, RefreshCw } from 'lucide-react'
import { useCommandCenter } from '../contexts/CommandCenterContext'
import { getDashboardCommandCenter, getApiErrorMessage } from '../services/api'
import { PageHeader, PeriodSelect } from '../components/product/ProductPrimitives'

const FILTER_KEY = 'dashboard.command.filters.v1'

const SEVERITY_LABEL = {
  high: 'Cao',
  medium: 'Trung bình',
  low: 'Thấp',
}

function toSeverityLabel(value) {
  const key = String(value || '').toLowerCase().trim()
  return SEVERITY_LABEL[key] || String(value || 'Không rõ')
}

function compactRiskTitle(title = '', reason = '') {
  const combined = `${title} ${reason}`.replace(/\s+/g, ' ').trim()
  const topicMatch = combined.match(/Chủ đề chỉ báo điện tử:\s*([^.;\n]+)/i)
  if (topicMatch?.[1]) return `Chủ đề: ${topicMatch[1].trim()}`
  return String(title || 'Cảnh báo rủi ro').replace(/\s+/g, ' ').trim()
}

function compactRiskReason(reason = '', fallbackTitle = '') {
  const text = `${reason} ${fallbackTitle}`.replace(/\s+/g, ' ').trim()
  if (!text) return 'Cần rà soát dữ liệu để xác thực cảnh báo.'

  const highlights = []
  if (/không đủ\/?\s*không có bình luận crawl|0 mẫu BL/i.test(text)) {
    highlights.push('Thiếu dữ liệu bình luận 7 ngày (0 mẫu BL).')
  }

  const sentimentMatch = text.match(/(\d+)\s*\/\s*(\d+)\s*\(~?\s*([\d.]+)%\)/i)
  if (sentimentMatch) {
    highlights.push(`Tín hiệu từ tin đã crawl: ${sentimentMatch[1]}/${sentimentMatch[2]} (~${sentimentMatch[3]}%).`)
  }

  const spikeMatch = text.match(/spike tin\s*=\s*([^\.;,]+)/i)
  if (spikeMatch?.[1]) {
    highlights.push(`Spike tin: ${spikeMatch[1].trim()}.`)
  }

  if (/Cần crawl BL|cảnh báo phản ánh thảo luận online/i.test(text)) {
    highlights.push('Khuyến nghị: bổ sung crawl bình luận (API báo/thủ công).')
  }

  if (highlights.length) return highlights.slice(0, 3).join(' ')
  return text.slice(0, 160)
}

export default function Dashboard() {
  const { days, setDays, buildUrl } = useCommandCenter()
  const [payload, setPayload] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [filters, setFilters] = useState(() => {
    try {
      return JSON.parse(sessionStorage.getItem(FILTER_KEY) || '{"source":"all","risk":"all","topicId":""}')
    } catch {
      return { source: 'all', risk: 'all', topicId: '' }
    }
  })

  useEffect(() => {
    sessionStorage.setItem(FILTER_KEY, JSON.stringify(filters))
  }, [filters])

  const load = async () => {
    setLoading(true)
    setError('')
    try {
      const data = await getDashboardCommandCenter({
        days,
        source: filters.source,
        risk: filters.risk,
        topic_id: filters.topicId ? Number(filters.topicId) : undefined,
      })
      setPayload(data)
    } catch (e) {
      setError(getApiErrorMessage(e, 'Không tải được Dashboard Command Center.'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    load()
  }, [days, filters.source, filters.risk, filters.topicId])

  const exportCsv = () => {
    if (!payload) return
    const rows = (payload.risk_radar || []).map((r) => [r.rank, r.severity, r.title, r.reason].join(','))
    const content = ['rank,severity,title,reason', ...rows].join('\n')
    const blob = new Blob([content], { type: 'text/csv;charset=utf-8;' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `dashboard_snapshot_${Date.now()}.csv`
    a.click()
    URL.revokeObjectURL(url)
  }

  const summary = payload?.summary || {}
  const trend = payload?.trend_timeseries || []
  const topTopics = summary?.top_topics || []
  const kpis = payload?.overview_kpis || []
  const aiBrief = payload?.ai_brief?.daily_executive_brief || []

  const channelData = useMemo(() => (payload?.channel_breakdown || []).map((x) => ({
    name: x.channel,
    volume: x.volume,
    negative: x.negative_ratio,
  })), [payload])

  if (loading && !payload) {
    return <div className="space-y-4"><div className="skeleton h-24 rounded-2xl" /><div className="skeleton h-48 rounded-2xl" /><div className="skeleton h-72 rounded-2xl" /></div>
  }
  const cleanQuery = (q = {}) => Object.fromEntries(Object.entries(q).filter(([, v]) => v !== null && v !== undefined && v !== ''))
  if (error && !payload) {
    return <div className="rounded-2xl border border-rose-200 bg-rose-50 p-6 text-rose-700">{error}</div>
  }

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Dashboard điều hành"
        title="Trung tâm điều hành dư luận"
        description="Vào là thấy tình trạng, rủi ro, xu hướng và việc cần làm ngay."
        actions={(
          <div className="flex items-center gap-2">
            <button type="button" onClick={load} className="inline-flex items-center gap-1 rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm font-bold"><RefreshCw size={14} /> Làm mới</button>
            <button type="button" onClick={exportCsv} className="inline-flex items-center gap-1 rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm font-bold"><Download size={14} /> Xuất CSV</button>
            <button type="button" onClick={() => window.print()} className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm font-bold">In/PDF</button>
            <PeriodSelect value={days} onChange={setDays} />
          </div>
        )}
      />

      <section className="grid gap-3 rounded-2xl border border-slate-200 bg-white p-4 md:grid-cols-4">
        <select className="rounded-xl border border-slate-200 px-3 py-2 text-sm" value={filters.source} onChange={(e) => setFilters((s) => ({ ...s, source: e.target.value }))}>
          <option value="all">Tất cả kênh</option><option value="news">Tin tức</option><option value="social">Mạng xã hội</option><option value="youtube">YouTube</option>
        </select>
        <select className="rounded-xl border border-slate-200 px-3 py-2 text-sm" value={filters.risk} onChange={(e) => setFilters((s) => ({ ...s, risk: e.target.value }))}>
          <option value="all">Mọi mức rủi ro</option><option value="high">Rủi ro cao</option><option value="medium">Rủi ro vừa</option><option value="low">Rủi ro thấp</option>
        </select>
        <select className="rounded-xl border border-slate-200 px-3 py-2 text-sm" value={filters.topicId} onChange={(e) => setFilters((s) => ({ ...s, topicId: e.target.value }))}>
          <option value="">Tất cả chủ đề</option>
          {topTopics.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
        </select>
        <div className="text-xs text-slate-500">Độ tin cậy: <b>{payload?.data_coverage?.confidence_level?.toUpperCase()}</b> ({Math.round((payload?.data_coverage?.confidence_score || 0) * 100)}%)</div>
      </section>

      <section className="grid gap-3 md:grid-cols-2 xl:grid-cols-6">
        {kpis.map((k) => (
          <div key={k.key} className="rounded-2xl border border-slate-200 bg-white p-4">
            <p className="text-xs font-bold uppercase text-slate-400" title={k.tooltip}>{k.label}</p>
            <p className="mt-1 text-xl font-black text-slate-900">{typeof k.value === 'number' ? k.value.toLocaleString() : k.value}</p>
            <p className={`text-xs font-semibold ${Number(k.delta_pct) >= 0 ? 'text-emerald-600' : 'text-rose-600'}`}>{Number(k.delta_pct) >= 0 ? '+' : ''}{Number(k.delta_pct || 0).toFixed(1)}%</p>
          </div>
        ))}
      </section>

      <section className="grid gap-4 xl:grid-cols-3">
        <div className="rounded-2xl border border-slate-200 bg-white p-4 xl:col-span-2">
          <h3 className="text-base font-black text-slate-900">Bảng cảnh báo rủi ro</h3>
          <div className="mt-3 space-y-2">
            {(payload?.risk_radar || []).slice(0, 5).map((r) => (
              <div key={`${r.rank}-${r.title}`} className="flex items-center justify-between rounded-xl border border-slate-200 p-3">
                <div>
                  <p className="text-sm font-bold text-slate-900">{compactRiskTitle(r.title, r.reason)}</p>
                  <p className="text-xs text-slate-500">{compactRiskReason(r.reason, r.title)}</p>
                </div>
                <div className="flex items-center gap-2">
                  <span className="rounded-full bg-rose-50 px-2 py-1 text-xs font-bold text-rose-700">{toSeverityLabel(r.severity)}</span>
                  <Link to={buildUrl(r.cta_view || '/alerts')} className="text-xs font-bold text-indigo-600">Xem</Link>
                  <Link
                    to={buildUrl(r.cta_ai_plan || '/reports', cleanQuery(r.cta_ai_plan_query || {}))}
                    className="rounded-lg bg-indigo-600 px-2.5 py-1 text-xs font-bold text-white hover:bg-indigo-700"
                  >
                    Tạo kế hoạch AI
                  </Link>
                </div>
              </div>
            ))}
            {(payload?.risk_radar || []).length === 0 && <p className="text-sm text-slate-400">Không có cảnh báo ưu tiên.</p>}
          </div>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-white p-4">
          <h3 className="text-base font-black text-slate-900">Gợi ý hành động AI</h3>
          <div className="mt-3 space-y-2">
            {(payload?.actions || []).map((a) => (
              <div key={a.title} className="rounded-lg bg-slate-50 p-3">
                <p className="text-xs font-bold text-indigo-600">P{a.priority}</p>
                <p className="text-sm font-semibold text-slate-900">{a.title}</p>
                <p className="text-xs text-slate-600">{a.detail}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="grid gap-4 xl:grid-cols-2">
        <div className="rounded-2xl border border-slate-200 bg-white p-4">
          <h3 className="text-base font-black text-slate-900">Xu hướng và tín hiệu cảm xúc</h3>
          <div className="mt-3 h-72">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={trend}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="date" tickFormatter={(v) => String(v).slice(5)} />
                <YAxis />
                <Tooltip />
                <Area dataKey="negative" stroke="#ef4444" fill="#fee2e2" />
                <Area dataKey="positive" stroke="#10b981" fill="#d1fae5" />
              </AreaChart>
            </ResponsiveContainer>
          </div>
          <div className="mt-2 text-xs text-slate-600">
            {(payload?.what_changed || []).map((x) => <p key={x}>- {x}</p>)}
          </div>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-white p-4">
          <h3 className="text-base font-black text-slate-900">Hiệu suất theo kênh</h3>
          <div className="mt-3 h-72">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={channelData}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="name" />
                <YAxis />
                <Tooltip />
                <Bar dataKey="volume" fill="#6366f1" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </section>

      <section className="rounded-2xl border border-slate-200 bg-white p-4">
        <h3 className="text-base font-black text-slate-900">Tóm tắt điều hành hằng ngày</h3>
        <div className="mt-3 space-y-2">
          {aiBrief.map((line) => <p key={line} className="rounded-lg bg-slate-50 px-3 py-2 text-sm text-slate-700">{line}</p>)}
          {!aiBrief.length && <div className="flex items-center gap-2 text-sm text-slate-500"><AlertTriangle size={14} /> AI unavailable: đang dùng fallback rule-based.</div>}
        </div>
      </section>

      {loading && <p className="text-xs text-slate-500">Đang làm mới dữ liệu...</p>}
      {error && <p className="text-xs text-rose-600">{error}</p>}
    </div>
  )
}
