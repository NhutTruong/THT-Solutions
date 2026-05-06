import { useState } from 'react'
import { analyzeAndSave, getAnalysisModels } from '../services/api'
import {
  Sparkles, Loader2, TrendingUp, TrendingDown, Minus,
  AlertTriangle, Brain, Send, RotateCcw, MessageSquare, ShieldAlert
} from 'lucide-react'
import { useEffect } from 'react'

function SentimentResult({ result }) {
  if (!result) return null
  const cfg = {
    positive: { bg: 'bg-emerald-50', text: 'text-emerald-700', border: 'border-emerald-200', label: 'Tích cực', icon: TrendingUp, gradient: 'from-emerald-500 to-teal-500' },
    negative: { bg: 'bg-rose-50', text: 'text-rose-700', border: 'border-rose-200', label: 'Tiêu cực', icon: TrendingDown, gradient: 'from-rose-500 to-red-500' },
    neutral: { bg: 'bg-amber-50', text: 'text-amber-700', border: 'border-amber-200', label: 'Trung lập', icon: Minus, gradient: 'from-amber-500 to-yellow-500' },
  }
  const c = cfg[result.sentiment] || cfg.neutral
  const Icon = c.icon
  const score = result.sentiment_score || result.score || 0

  return (
    <div className="rounded-2xl border border-slate-200 bg-white shadow-sm overflow-hidden animate-fade-in">
      <div className={`p-6 ${c.bg} border-b ${c.border}`}>
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className={`w-12 h-12 rounded-xl bg-gradient-to-br ${c.gradient} flex items-center justify-center shadow-lg`}>
              <Icon size={24} className="text-white" />
            </div>
            <div>
              <p className="text-sm font-bold text-slate-500 uppercase tracking-wider">Kết quả Phân tích</p>
              <p className={`text-2xl font-black ${c.text}`}>{c.label}</p>
            </div>
          </div>
          <div className="text-right">
            <p className="text-3xl font-black text-slate-900">{(score * 100).toFixed(0)}%</p>
            <p className="text-[11px] text-slate-500">Confidence</p>
          </div>
        </div>
      </div>

      <div className="p-6 grid grid-cols-3 divide-x divide-slate-100">
        <div className="text-center px-4">
          <p className="text-[11px] text-slate-500 uppercase tracking-wider font-medium">Sentiment</p>
          <p className="text-lg font-bold text-slate-900 mt-1 capitalize">{result.sentiment}</p>
        </div>
        <div className="text-center px-4">
          <p className="text-[11px] text-slate-500 uppercase tracking-wider font-medium">Cảm xúc</p>
          <p className="text-lg font-bold text-slate-900 mt-1 capitalize">{result.emotion_label || result.emotion || 'N/A'}</p>
        </div>
        <div className="text-center px-4">
          <p className="text-[11px] text-slate-500 uppercase tracking-wider font-medium">Điểm số</p>
          <p className="text-lg font-bold text-slate-900 mt-1">{score.toFixed(3)}</p>
        </div>
      </div>
      <div className="border-t border-slate-100 bg-slate-50/70 p-5">
        <p className="text-xs font-black uppercase tracking-wide text-slate-400">Gợi ý phản hồi chuyên nghiệp</p>
        <p className="mt-2 text-sm font-semibold leading-6 text-slate-700">
          {result.sentiment === 'negative'
            ? 'Ưu tiên phản hồi ngắn, thừa nhận vấn đề nếu có cơ sở, xin thêm thông tin riêng và tránh tranh luận công khai.'
            : result.sentiment === 'positive'
              ? 'Có thể cảm ơn, khuếch đại phản hồi tích cực và lưu làm bằng chứng xã hội cho chiến dịch.'
              : 'Nên hỏi thêm ngữ cảnh trước khi kết luận; phản hồi theo hướng trung lập, rõ thông tin và không suy đoán.'}
        </p>
      </div>
    </div>
  )
}

const TEMPLATES = [
  {
    id: 'customer',
    label: 'Bình luận khách hàng',
    icon: MessageSquare,
    text: 'Sản phẩm dùng ổn nhưng giao hàng chậm, nhân viên hỗ trợ trả lời hơi lâu.',
  },
  {
    id: 'crisis',
    label: 'Bài phốt / khủng hoảng',
    icon: ShieldAlert,
    text: 'Tôi rất thất vọng vì thương hiệu xử lý khiếu nại không minh bạch, mọi người nên cân nhắc trước khi mua.',
  },
  {
    id: 'press',
    label: 'Phản hồi truyền thông',
    icon: Sparkles,
    text: 'Chúng tôi ghi nhận phản ánh của khách hàng và đang rà soát quy trình để đưa ra cập nhật chính thức sớm nhất.',
  },
]

export default function Analyze() {
  const [text, setText] = useState('')
  const [result, setResult] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [models, setModels] = useState([])
  const [selectedModel, setSelectedModel] = useState('')

  useEffect(() => {
    getAnalysisModels().then(setModels).catch(() => {})
  }, [])

  const handleAnalyze = async () => {
    if (!text.trim()) return
    setLoading(true)
    setError(null)
    setResult(null)
    try {
      const res = await analyzeAndSave({
        input_text: text.trim(),
        title: text.trim().slice(0, 50),
        content: text.trim(),
      }, selectedModel || '')
      setResult(res)
    } catch (err) {
      setError(err.response?.data?.detail || 'Lỗi phân tích. Vui lòng thử lại.')
    } finally {
      setLoading(false)
    }
  }

  const handleReset = () => {
    setText('')
    setResult(null)
    setError(null)
  }

  return (
    <div className="space-y-6 animate-fade-in max-w-4xl mx-auto">
      {/* Hero */}
      <div className="hero">
        <div className="absolute -top-20 -right-20 w-60 h-60 bg-purple-400/10 rounded-full blur-3xl pointer-events-none" />
        <div className="relative z-10">
          <div className="hero-badge mb-3">
            <Brain size={14} />
            PHÂN TÍCH VĂN BẢN AI
          </div>
          <h1 className="text-2xl font-black text-slate-900">
            Phân tích nhanh nội dung thủ công
          </h1>
          <p className="text-sm text-slate-500 mt-2 max-w-lg">
            Dán comment, bài phốt hoặc phản hồi truyền thông để nhận sentiment, cảm xúc, rủi ro và gợi ý phản hồi ngắn gọn.
          </p>
        </div>
      </div>

      <div className="grid gap-3 md:grid-cols-3">
        {TEMPLATES.map((tpl) => {
          const Icon = tpl.icon
          return (
            <button
              key={tpl.id}
              type="button"
              onClick={() => setText(tpl.text)}
              className="rounded-2xl border border-slate-200 bg-white p-4 text-left shadow-sm transition hover:-translate-y-0.5 hover:border-indigo-200 hover:bg-indigo-50/40"
            >
              <Icon size={18} className="mb-2 text-indigo-500" />
              <p className="text-sm font-black text-slate-900">{tpl.label}</p>
              <p className="mt-1 line-clamp-2 text-xs leading-5 text-slate-500">{tpl.text}</p>
            </button>
          )
        })}
      </div>

      {/* Input Area */}
      <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="p-6">
          <div className="flex items-center justify-between mb-4">
            <label className="text-sm font-bold text-slate-700">Nội dung cần phân tích</label>
            {models.length > 0 && (
              <select
                value={selectedModel}
                onChange={(e) => setSelectedModel(e.target.value)}
                className="text-xs border border-slate-200 rounded-lg px-3 py-1.5 text-slate-600 focus:ring-2 focus:ring-indigo-300"
              >
                <option value="">Mô hình mặc định</option>
                {models.map((m) => (
                  <option key={m.id || m} value={m.id || m}>{m.name || m}</option>
                ))}
              </select>
            )}
          </div>
          <textarea
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Nhập hoặc dán bình luận, bài viết, thông cáo hoặc phản hồi cần phân tích..."
            rows={6}
            className="w-full rounded-xl border border-slate-200 bg-slate-50/50 px-4 py-3 text-sm text-slate-800 placeholder-slate-400 resize-none focus:outline-none focus:ring-2 focus:ring-indigo-300 focus:border-transparent transition-all"
          />
          <div className="flex items-center justify-between mt-4">
            <p className="text-[11px] text-slate-400">{text.length} ký tự</p>
            <div className="flex gap-2">
              <button
                onClick={handleReset}
                className="flex items-center gap-1.5 px-4 py-2.5 text-xs font-medium text-slate-600 bg-slate-100 rounded-xl hover:bg-slate-200 transition-colors"
              >
                <RotateCcw size={14} /> Xóa
              </button>
              <button
                onClick={handleAnalyze}
                disabled={loading || !text.trim()}
                className="flex items-center gap-2 px-6 py-2.5 text-sm font-bold text-white bg-gradient-to-r from-indigo-600 to-blue-600 rounded-xl hover:shadow-lg hover:shadow-indigo-200 transition-all disabled:opacity-50 disabled:cursor-not-allowed"
              >
                {loading ? <Loader2 size={16} className="animate-spin" /> : <Send size={16} />}
                {loading ? 'Đang phân tích...' : 'Phân tích'}
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* Error */}
      {error && (
        <div className="flex items-center gap-3 p-4 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-sm">
          <AlertTriangle size={18} />
          {error}
        </div>
      )}

      {/* Result */}
      <SentimentResult result={result} />
    </div>
  )
}
