import { useEffect, useMemo, useRef, useState } from 'react'
import {
  Bot,
  BrainCircuit,
  ChevronDown,
  Loader2,
  Search,
  Send,
  ShieldCheck,
  Square,
} from 'lucide-react'
import { askRagChat, getRagChatTopics } from '../services/api'
import RagAnswerPanel from '../components/rag/RagAnswerPanel'

const QUICK_BY_ROLE = {
  PR: [
    'Bài/bình luận nào đang gây rủi ro truyền thông cần phản hồi sớm?',
    'Tóm tắt luận điểm tiêu cực lặp lại từ comment đã crawl (7 ngày).',
  ],
  marketing: [
    'Chủ đề/từ khóa nào đang tăng độ phủ trên news + social đã thu thập?',
    'Bài tích cực hoặc trung lập nào có tương tác cao để tận dụng truyền thông?',
  ],
  leadership: [
    '3 tín hiệu quan trọng nhất cần biết hôm nay từ dữ liệu đã crawl (có nguồn).',
    'So sánh mức tiêu cực: báo chí vs social trong phạm vi tôi chọn.',
  ],
  cskh: [
    'Bình luận/feedback tiêu cực lặp lại về sản phẩm/dịch vụ trong dữ liệu crawl?',
    'Có câu hỏi/khiếu nại lặp lại từ social hoặc comment công khai không?',
  ],
}

const QUICK_BASE = [
  'Chủ đề nào đang có tín hiệu tiêu cực đáng chú ý theo bình luận đã crawl?',
  'Có bài post social hoặc bình luận tiêu cực cần ưu tiên đọc không?',
  'Nguồn báo nào xuất hiện nhiều nhất trong các bài thu thập theo từ khóa tôi quan tâm?',
]

export default function RagChat() {
  const [topics, setTopics] = useState([])
  const [selectedTopic, setSelectedTopic] = useState('')
  const [days, setDays] = useState(14)
  const [allowGeneral, setAllowGeneral] = useState(false)
  const [platformScope, setPlatformScope] = useState('both')
  const [detailLevel, setDetailLevel] = useState('normal')
  const [rolePack, setRolePack] = useState('PR')

  const [question, setQuestion] = useState('')
  const [messages, setMessages] = useState([
    {
      role: 'assistant',
      answer:
        'Xin chào. Mình sẽ trả lời ngắn gọn, đúng trọng tâm dựa trên dữ liệu đã crawl và đưa gợi ý hành động tiếp theo.',
      isWelcome: true,
    },
  ])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [alertId, setAlertId] = useState('')
  const abortRef = useRef(null)
  const bottomRef = useRef(null)

  useEffect(() => {
    getRagChatTopics()
      .then(setTopics)
      .catch(() => setTopics([]))
  }, [])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, loading])

  const selectedTopicName = useMemo(() => {
    if (!selectedTopic) return 'Toàn hệ thống đã crawl'
    return topics.find((t) => String(t.id) === String(selectedTopic))?.name || 'Chủ đề đã chọn'
  }, [selectedTopic, topics])

  const buildHistory = (msgs) =>
    msgs
      .filter((m) => !m.isWelcome && (m.role === 'user' || m.role === 'assistant'))
      .slice(-6)
      .map((m) => ({
        role: m.role,
        content: m.role === 'user' ? m.question : (m.answer || '').slice(0, 2000),
      }))

  const submitQuestion = async (value = question) => {
    const finalQuestion = (value || '').toString().trim()
    if (!finalQuestion || loading) return

    setError('')
    setQuestion('')
    setMessages((prev) => [...prev, { role: 'user', question: finalQuestion }])
    setLoading(true)
    const controller = new AbortController()
    abortRef.current = controller
    let localQuestion = finalQuestion
    let localDetail = detailLevel
    if (finalQuestion.startsWith('/')) {
      const cmd = finalQuestion.split(' ')[0].toLowerCase()
      const rest = finalQuestion.slice(cmd.length).trim()
      if (cmd === '/topic' && rest) {
        const found = topics.find((t) => String(t.id) === rest || String(t.name || '').toLowerCase().includes(rest.toLowerCase()))
        if (found) {
          setSelectedTopic(String(found.id))
          localQuestion = `Tóm tắt rủi ro gần đây cho chủ đề ${found.name}.`
        }
      } else if (cmd === '/alert' && rest) {
        setAlertId(rest)
        localQuestion = `Phân tích cảnh báo ${rest}: nguyên nhân khả dĩ, mức độ và kế hoạch 24h.`
      } else if (cmd === '/compare') {
        localQuestion = 'So sánh 7 ngày vs 30 ngày: đâu là thay đổi chính và nguồn kích hoạt?'
      } else if (cmd === '/plan') {
        localQuestion = `Lập kế hoạch xử lý 24h cho: ${rest || 'tín hiệu tiêu cực gần nhất'}.`
        localDetail = 'detailed'
      }
    }
    try {
      const data = await askRagChat({
        question: localQuestion,
        topic_id: selectedTopic ? Number(selectedTopic) : null,
        days,
        limit: 8,
        allow_general_knowledge: allowGeneral,
        platform_scope: platformScope,
        detail_level: localDetail,
        include_debug: false,
        alert_id: alertId ? Number(alertId) : null,
        history: buildHistory([
          ...messages,
          { role: 'user', question: localQuestion, isWelcome: false },
        ]),
      }, { signal: controller.signal })
      setMessages((prev) => [...prev, { role: 'assistant', ...data }])
    } catch (err) {
      if (err?.name === 'CanceledError' || err?.code === 'ERR_CANCELED') {
        setError('Đã dừng phản hồi hiện tại.')
      } else {
        setError(err?.response?.data?.detail || 'Không thể hỏi RAG Chat lúc này.')
      }
    } finally {
      setLoading(false)
      abortRef.current = null
    }
  }

  const quickList = useMemo(
    () => [...(QUICK_BY_ROLE[rolePack] || []), ...QUICK_BASE].slice(0, 6),
    [rolePack],
  )

  return (
    <div className="space-y-6">
      <section className="overflow-hidden rounded-[28px] border border-indigo-100 bg-gradient-to-br from-slate-950 via-indigo-950 to-blue-900 text-white shadow-xl shadow-indigo-950/10">
        <div className="relative p-6 lg:p-8">
          <div className="absolute right-8 top-8 h-40 w-40 rounded-full bg-cyan-400/20 blur-3xl" />
          <div className="relative flex flex-col gap-6 lg:flex-row lg:items-end lg:justify-between">
            <div className="max-w-3xl">
              <div className="mb-4 inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/10 px-3 py-1 text-xs font-semibold text-cyan-100">
                <BrainCircuit className="h-4 w-4" />
                Trợ lý + truy xuất từ khóa nội bộ
              </div>
              <h1 className="text-3xl font-black tracking-tight lg:text-4xl">Hỏi dữ liệu THT Solutions — trả lời gọn, đúng trọng tâm</h1>
              <p className="mt-3 max-w-2xl text-sm leading-6 text-indigo-100">
                Trợ lý ưu tiên trả lời ngắn gọn, bám đúng chủ đề, đọc là nắm được kết luận và bước tiếp theo.
              </p>
            </div>
            <div className="grid min-w-[260px] grid-cols-2 gap-3 text-sm">
              <div className="rounded-2xl border border-white/10 bg-white/10 p-4">
                <p className="text-xs text-indigo-100">Phạm vi</p>
                <p className="mt-1 font-bold">{selectedTopicName}</p>
              </div>
              <div className="rounded-2xl border border-white/10 bg-white/10 p-4">
                <p className="text-xs text-indigo-100">Chế độ</p>
                <p className="mt-1 font-bold">{allowGeneral ? 'Có thể bổ sung kiến thức chung' : 'Chỉ nội bộ'}</p>
              </div>
            </div>
          </div>
        </div>
      </section>

      <div className="grid gap-6 xl:grid-cols-[320px_1fr]">
        <aside className="space-y-4">
          <div className="rounded-3xl border border-slate-200 bg-white p-5 shadow-sm">
            <div className="mb-3 flex items-center gap-2 text-sm font-bold text-slate-900">
              <Search className="h-4 w-4 text-indigo-500" />
              Phạm vi truy vấn
            </div>
            <div className="relative">
              <select
                value={selectedTopic}
                onChange={(e) => setSelectedTopic(e.target.value)}
                className="w-full appearance-none rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 pr-10 text-sm font-semibold text-slate-700 outline-none transition focus:border-indigo-300 focus:bg-white focus:ring-4 focus:ring-indigo-100"
              >
                <option value="">Toàn hệ thống</option>
                {topics.map((topic) => (
                  <option key={topic.id} value={topic.id}>
                    {topic.name}
                  </option>
                ))}
              </select>
              <ChevronDown className="pointer-events-none absolute right-3 top-3.5 h-4 w-4 text-slate-400" />
            </div>
            <div className="mt-3 grid grid-cols-2 gap-2">
              <label className="text-xs font-bold text-slate-500">Ngày dữ liệu</label>
              <select
                value={days}
                onChange={(e) => setDays(Number(e.target.value))}
                className="col-span-2 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-bold text-slate-800"
              >
                <option value={7}>7 ngày</option>
                <option value={14}>14 ngày</option>
                <option value={30}>30 ngày</option>
                <option value={60}>60 ngày</option>
                <option value={90}>90 ngày</option>
              </select>
            </div>
            <div className="mt-2 grid grid-cols-2 gap-2">
              <label className="text-xs font-bold text-slate-500">Kênh</label>
              <select
                value={platformScope}
                onChange={(e) => setPlatformScope(e.target.value)}
                className="col-span-2 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-bold text-slate-800"
              >
                <option value="both">Báo chí + mạng xã hội</option>
                <option value="news">Chỉ báo chí / comment bài</option>
                <option value="social">Chỉ social monitor</option>
              </select>
            </div>
            <div className="mt-2 grid grid-cols-2 gap-2">
              <label className="text-xs font-bold text-slate-500">Alert context</label>
              <input
                value={alertId}
                onChange={(e) => setAlertId(e.target.value)}
                placeholder="ID cảnh báo (tuỳ chọn)"
                className="col-span-2 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-bold text-slate-800"
              />
            </div>
            <div className="mt-2 grid grid-cols-2 gap-2">
              <label className="text-xs font-bold text-slate-500">Độ dài</label>
              <select
                value={detailLevel}
                onChange={(e) => setDetailLevel(e.target.value)}
                className="col-span-2 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-bold text-slate-800"
              >
                <option value="compact">Gọn (compact)</option>
                <option value="normal">Cân bằng</option>
                <option value="detailed">Chi tiết hơn</option>
              </select>
            </div>
            <label className="mt-3 flex cursor-pointer items-center gap-2 text-xs font-bold text-slate-700">
              <input
                type="checkbox"
                checked={allowGeneral}
                onChange={(e) => setAllowGeneral(e.target.checked)}
                className="rounded border-slate-300"
              />
              Cho phép kiến thức chung (luôn gắn nhãn, không bịa là dữ liệu nội bộ)
            </label>
            <p className="mt-3 text-xs leading-5 text-slate-500">
              Chủ đề sắc mô tả: chọn 1 topic để kẹp bài/comment; để toàn hệ thống khi cần tổng hợp cả social.
            </p>
          </div>

          <div className="rounded-3xl border border-slate-200 bg-white p-5 shadow-sm">
            <div className="mb-2 text-xs font-bold uppercase text-slate-500">Câu gợi theo vai trò</div>
            <div className="mb-2 flex flex-wrap gap-1">
              {['PR', 'marketing', 'leadership', 'cskh'].map((r) => (
                <button
                  key={r}
                  type="button"
                  onClick={() => setRolePack(r)}
                  className={`rounded-lg px-2.5 py-1 text-[11px] font-black ${
                    rolePack === r ? 'bg-slate-900 text-white' : 'bg-slate-100 text-slate-600'
                  }`}
                >
                  {r === 'leadership' ? 'Lãnh đạo' : r === 'marketing' ? 'Marketing' : r === 'cskh' ? 'CSKH' : 'PR'}
                </button>
              ))}
            </div>
            <div className="space-y-2">
              {quickList.map((q) => (
                <button
                  key={q}
                  onClick={() => submitQuestion(q)}
                  className="w-full rounded-2xl border border-slate-200 px-3 py-2 text-left text-xs font-semibold text-slate-600 transition hover:border-indigo-200 hover:bg-indigo-50 hover:text-indigo-700"
                >
                  {q}
                </button>
              ))}
            </div>
          </div>

          <div className="rounded-3xl border border-emerald-100 bg-emerald-50 p-5 text-sm text-emerald-800">
            <div className="mb-2 flex items-center gap-2 font-bold">
              <ShieldCheck className="h-4 w-4" />
              Trust
            </div>
            <p className="text-xs leading-5">
              Mặc định ưu tiên dữ liệu nội bộ đã thu thập, trả lời dạng dễ đọc và tập trung vào điều cần quyết định.
            </p>
          </div>
        </aside>

        <section className="flex min-h-[680px] flex-col overflow-hidden rounded-3xl border border-slate-200 bg-white shadow-sm">
          <div className="border-b border-slate-100 px-5 py-4">
            <div className="flex items-center gap-3">
              <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-indigo-600 text-white">
                <Bot className="h-5 w-5" />
              </div>
              <div>
                <h2 className="text-base font-black text-slate-900">THT Solutions RAG Assistant</h2>
                <p className="text-xs text-slate-500">Hiển thị câu trả lời sạch: kết luận chính, ý chính và gợi ý hành động.</p>
              </div>
            </div>
          </div>

          <div className="flex-1 space-y-5 overflow-y-auto bg-slate-50/70 p-5">
            {messages.map((msg, idx) => (
              <div key={idx} className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}>
                {msg.role === 'user' ? (
                  <div className="max-w-[78%] rounded-3xl bg-indigo-600 px-5 py-3 text-sm font-semibold leading-6 text-white shadow-sm">
                    {msg.question}
                  </div>
                ) : (
                  <div className="max-w-[92%] space-y-2 rounded-3xl border border-slate-200 bg-white p-5 shadow-sm">
                    {msg.isWelcome ? (
                      <p className="whitespace-pre-wrap text-sm text-slate-700">{msg.answer}</p>
                    ) : (
                      <RagAnswerPanel
                        answer={msg.answer}
                        confidence={msg.confidence}
                        keyPoints={msg.key_points}
                        recommendedNextSteps={msg.recommended_next_steps}
                        needsMoreData={msg.needs_more_data}
                        onQuickAction={(mode) => {
                          const latestUserQuestion = [...messages].reverse().find((m) => m.role === 'user')?.question || ''
                          if (!latestUserQuestion) return
                          if (mode === 'shorter') submitQuestion(`Trả lời ngắn hơn cho câu hỏi: ${latestUserQuestion}`)
                          if (mode === 'detailed') submitQuestion(`Trả lời chi tiết hơn nhưng vẫn bám đúng chủ đề cho câu hỏi: ${latestUserQuestion}`)
                          if (mode === 'actions') submitQuestion(`Chỉ đưa ra các hành động cần làm tiếp theo cho câu hỏi: ${latestUserQuestion}`)
                        }}
                      />
                    )}
                  </div>
                )}
              </div>
            ))}
            {loading && (
              <div className="flex justify-start">
                <div className="w-full max-w-md space-y-2 rounded-3xl border border-slate-200 bg-white p-4 shadow-sm">
                  <div className="flex items-center gap-2 text-sm font-medium text-slate-500">
                    <Loader2 className="h-4 w-4 shrink-0 animate-spin text-indigo-500" />
                    Đang phân tích dữ liệu...
                  </div>
                  <div className="space-y-2">
                    <div className="h-2.5 w-[85%] animate-pulse rounded bg-slate-200" />
                    <div className="h-2.5 w-full animate-pulse rounded bg-slate-100" />
                    <div className="h-2.5 w-3/5 animate-pulse rounded bg-slate-100" />
                  </div>
                </div>
              </div>
            )}
            <div ref={bottomRef} />
          </div>

          {error && (
            <div className="border-t border-rose-100 bg-rose-50 px-5 py-3 text-sm font-semibold text-rose-700">{error}</div>
          )}
          <form
            onSubmit={(e) => {
              e.preventDefault()
              submitQuestion()
            }}
            className="border-t border-slate-100 bg-white p-4"
          >
            <div className="flex gap-3">
              <input
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                placeholder="Hỏi hoặc dùng /topic /alert /compare /plan"
                className="min-w-0 flex-1 rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm outline-none transition focus:border-indigo-300 focus:bg-white focus:ring-4 focus:ring-indigo-100"
              />
              {loading && (
                <button
                  type="button"
                  onClick={() => abortRef.current?.abort()}
                  className="inline-flex items-center gap-2 rounded-2xl border border-slate-200 bg-white px-4 py-3 text-sm font-bold text-slate-700"
                >
                  <Square className="h-4 w-4" />
                  Stop
                </button>
              )}
              <button
                type="submit"
                disabled={loading || !question.trim()}
                className="inline-flex items-center gap-2 rounded-2xl bg-indigo-600 px-5 py-3 text-sm font-bold text-white shadow-lg shadow-indigo-500/20 transition hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-50"
              >
                <Send className="h-4 w-4" />
                Gửi
              </button>
            </div>
          </form>
        </section>
      </div>
    </div>
  )
}
