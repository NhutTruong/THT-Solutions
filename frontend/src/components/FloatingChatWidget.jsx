import { useEffect, useRef, useState } from 'react'
import { Bot, Loader2, Maximize2, MessageSquareText, Minus, Send, X } from 'lucide-react'
import { Link } from 'react-router-dom'
import { askRagChat, getRagChatTopics } from '../services/api'
import RagAnswerPanel from './rag/RagAnswerPanel'

const QUICK_PROMPTS = [
  'Rủi ro truyền thông cần chú ý (7 ngày, theo dữ liệu đã crawl)?',
  'Bài/comment tiêu cực nổi bật theo phạm vi hiện tại?',
  'So sánh tín hiệu: báo chí vs social monitor.',
]

export default function FloatingChatWidget({ open, onOpenChange }) {
  const [topics, setTopics] = useState([])
  const [selectedTopic, setSelectedTopic] = useState('')
  const [days, setDays] = useState(14)
  const [allowGeneral, setAllowGeneral] = useState(false)
  const [platformScope, setPlatformScope] = useState('both')
  const [question, setQuestion] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [messages, setMessages] = useState([
    {
      role: 'assistant',
      answer:
        'Mình là Trợ lý THT Solutions: trả lời từ dữ liệu nội bộ đã lưu. Có thể bật kiến thức chung khi cần.',
      isWelcome: true,
    },
  ])
  const bottomRef = useRef(null)

  useEffect(() => {
    if (!open || topics.length > 0) return
    getRagChatTopics()
      .then(setTopics)
      .catch(() => setTopics([]))
  }, [open, topics.length])

  useEffect(() => {
    if (open) {
      bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
    }
  }, [messages, loading, open])

  const buildHistory = (msgs) =>
    msgs
      .filter((m) => !m.isWelcome && (m.role === 'user' || m.role === 'assistant'))
      .slice(-5)
      .map((m) => ({
        role: m.role,
        content: m.role === 'user' ? m.question : (m.answer || '').slice(0, 1500),
      }))

  const runQuery = async (explicit) => {
    const finalQuestion = (typeof explicit === 'string' && explicit.trim() !== '' ? explicit : question).trim()
    if (!finalQuestion || loading) return

    setError('')
    setQuestion('')
    setMessages((prev) => [...prev, { role: 'user', question: finalQuestion }])
    setLoading(true)
    try {
      const data = await askRagChat({
        question: finalQuestion,
        topic_id: selectedTopic ? Number(selectedTopic) : null,
        days,
        limit: 7,
        allow_general_knowledge: allowGeneral,
        platform_scope: platformScope,
        detail_level: 'compact',
        include_debug: false,
        history: buildHistory([...messages, { role: 'user', question: finalQuestion }]),
      })
      setMessages((prev) => [...prev, { role: 'assistant', ...data }])
    } catch (err) {
      const detail = err?.response?.data?.detail || 'Không thể gọi RAG Chat. Thử lại sau.'
      setError(detail)
      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          answer:
            '**TL;DR:**\nHệ thống chưa trả lời (lỗi mạng hoặc server). Bạn vẫn có thể mở trang RAG Chat đầy đủ hoặc thử lại.\n**Giới hạn:**\nKhông có bằng chứng bổ sung khi lỗi này xảy ra.',
          evidences: [],
          grounding: 'no_data',
          answer_mode: 'internal',
          llm_used: false,
          llm_error: 'client_error',
        },
      ])
    } finally {
      setLoading(false)
    }
  }

  const submitQuestion = () => runQuery()

  return (
    <>
      <button
        type="button"
        onClick={() => onOpenChange(true)}
        className={`fixed bottom-6 right-6 z-50 flex h-14 w-14 items-center justify-center rounded-2xl bg-gradient-to-br from-indigo-600 to-blue-600 text-white shadow-2xl shadow-indigo-500/30 transition hover:-translate-y-0.5 hover:shadow-indigo-500/40 ${open ? 'pointer-events-none scale-95 opacity-0' : ''}`}
        title="Mở Trợ lý AI THT Solutions"
        aria-label="Mở Trợ lý AI THT Solutions"
      >
        <Bot className="h-6 w-6" />
        <span className="absolute -right-1 -top-1 flex h-4 w-4">
          <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-300 opacity-60" />
          <span className="relative inline-flex h-4 w-4 rounded-full border-2 border-white bg-emerald-400" />
        </span>
      </button>

      {open && (
        <section className="fixed bottom-6 right-6 z-[80] flex h-[min(680px,calc(100vh-48px))] w-[min(420px,calc(100vw-32px))] flex-col overflow-hidden rounded-[28px] border border-slate-200 bg-white shadow-2xl shadow-slate-900/20">
          <header className="flex items-center justify-between border-b border-slate-100 bg-gradient-to-r from-slate-950 via-indigo-950 to-blue-900 px-4 py-3 text-white">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-2xl bg-white/10">
                <Bot className="h-5 w-5" />
              </div>
              <div>
                <h2 className="text-sm font-black">Trợ lý AI THT Solutions</h2>
                <p className="text-[11px] text-indigo-100">Từ khóa + nguồn nội bộ</p>
              </div>
            </div>
            <div className="flex items-center gap-1">
              <Link
                to="/rag-chat"
                className="rounded-xl p-2 text-indigo-100 transition hover:bg-white/10 hover:text-white"
                title="Mở trang RAG Chat đầy đủ"
                onClick={() => onOpenChange(false)}
              >
                <Maximize2 className="h-4 w-4" />
              </Link>
              <button
                type="button"
                onClick={() => onOpenChange(false)}
                className="rounded-xl p-2 text-indigo-100 transition hover:bg-white/10 hover:text-white"
                title="Thu nhỏ"
              >
                <Minus className="h-4 w-4" />
              </button>
              <button
                type="button"
                onClick={() => onOpenChange(false)}
                className="rounded-xl p-2 text-indigo-100 transition hover:bg-white/10 hover:text-white"
                title="Đóng"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
          </header>

          <div className="border-b border-slate-100 bg-slate-50 px-3 py-2">
            <select
              value={selectedTopic}
              onChange={(e) => setSelectedTopic(e.target.value)}
              className="mb-2 w-full rounded-xl border border-slate-200 bg-white px-2.5 py-1.5 text-[11px] font-semibold text-slate-600"
            >
              <option value="">Toàn hệ thống</option>
              {topics.map((topic) => (
                <option key={topic.id} value={topic.id}>
                  {topic.name}
                </option>
              ))}
            </select>
            <div className="mb-2 flex flex-wrap gap-1.5 text-[10px]">
              <select
                value={days}
                onChange={(e) => setDays(Number(e.target.value))}
                className="rounded-lg border border-slate-200 bg-white px-2 py-1 font-bold text-slate-600"
              >
                <option value={7}>7d</option>
                <option value={14}>14d</option>
                <option value={30}>30d</option>
              </select>
              <select
                value={platformScope}
                onChange={(e) => setPlatformScope(e.target.value)}
                className="rounded-lg border border-slate-200 bg-white px-2 py-1 font-bold text-slate-600"
              >
                <option value="both">News+So</option>
                <option value="news">News</option>
                <option value="social">So</option>
              </select>
              <label className="flex items-center gap-1 font-bold text-slate-600">
                <input
                  type="checkbox"
                  checked={allowGeneral}
                  onChange={(e) => setAllowGeneral(e.target.checked)}
                  className="rounded"
                />
                GK
              </label>
            </div>
            <div className="flex gap-2 overflow-x-auto pb-1">
              {QUICK_PROMPTS.map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  onClick={() => setQuestion(prompt)}
                  className="shrink-0 rounded-full border border-slate-200 bg-white px-2.5 py-1 text-[10px] font-bold text-slate-600 hover:border-indigo-200"
                >
                  {prompt.length > 42 ? `${prompt.slice(0, 40)}…` : prompt}
                </button>
              ))}
            </div>
          </div>

          <div className="flex-1 space-y-4 overflow-y-auto bg-slate-50/70 p-3">
            {messages.map((msg, idx) => (
              <div key={idx} className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}>
                {msg.role === 'user' ? (
                  <div className="max-w-[82%] rounded-3xl bg-indigo-600 px-4 py-2.5 text-sm font-semibold leading-6 text-white shadow-sm">
                    {msg.question}
                  </div>
                ) : (
                  <div className="max-w-[98%] space-y-2 rounded-2xl border border-slate-200 bg-white p-3 text-xs shadow-sm">
                    {msg.isWelcome ? (
                      <p className="whitespace-pre-wrap text-slate-700">{msg.answer}</p>
                    ) : (
                      <>
                        <div className="mb-1 flex items-center gap-1 text-[10px] font-bold text-indigo-600">
                          <MessageSquareText className="h-3.5 w-3.5" />
                          Trả lời
                        </div>
                        <RagAnswerPanel
                          answer={msg.answer}
                          evidences={msg.evidences}
                          grounding={msg.grounding}
                          answerMode={msg.answer_mode}
                          confidence={msg.confidence}
                          llmUsed={msg.llm_used}
                          llmError={msg.llm_error}
                          suggestedClarifications={msg.suggested_clarifications}
                          suggestedActions={msg.suggested_actions}
                          retrievalSummary={msg.retrieval_summary}
                          onPickClarification={(q) => runQuery(q)}
                        />
                      </>
                    )}
                  </div>
                )}
              </div>
            ))}
            {loading && (
              <div className="flex justify-start">
                <div className="w-full max-w-sm space-y-2 rounded-2xl border border-slate-200 bg-white p-3 text-xs text-slate-500 shadow-sm">
                  <div className="flex items-center gap-2">
                    <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-indigo-500" />
                    Đang tìm bằng chứng…
                  </div>
                  <div className="space-y-1.5">
                    <div className="h-2 w-[90%] animate-pulse rounded bg-slate-200" />
                    <div className="h-2 w-full animate-pulse rounded bg-slate-100" />
                    <div className="h-2 w-[66%] animate-pulse rounded bg-slate-100" />
                  </div>
                </div>
              </div>
            )}
            <div ref={bottomRef} />
          </div>

          {error && (
            <div className="border-t border-rose-100 bg-rose-50 px-3 py-2 text-[11px] font-semibold text-rose-700">
              {error}
            </div>
          )}

          <form
            onSubmit={(e) => {
              e.preventDefault()
              submitQuestion()
            }}
            className="border-t border-slate-100 bg-white p-2.5"
          >
            <div className="flex gap-2">
              <input
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                placeholder="Hỏi theo dữ liệu đã crawl…"
                className="min-w-0 flex-1 rounded-2xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm outline-none focus:border-indigo-300"
              />
              <button
                type="submit"
                disabled={loading || !question.trim()}
                className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl bg-indigo-600 text-white transition hover:bg-indigo-700 disabled:opacity-50"
                title="Gửi"
              >
                <Send className="h-4 w-4" />
              </button>
            </div>
          </form>
        </section>
      )}
    </>
  )
}
