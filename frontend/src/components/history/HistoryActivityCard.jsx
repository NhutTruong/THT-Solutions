import { Link } from 'react-router-dom'
import { FileText, Link2, ExternalLink, Trash2, CheckSquare, Square } from 'lucide-react'

const SENT = {
  positive: { bg: 'bg-emerald-50', text: 'text-emerald-800', b: 'border-emerald-200', l: 'Tích cực' },
  negative: { bg: 'bg-rose-50', text: 'text-rose-800', b: 'border-rose-200', l: 'Tiêu cực' },
  neutral: { bg: 'bg-amber-50', text: 'text-amber-900', b: 'border-amber-200', l: 'Trung lập' },
}

function MiniSent({ v }) {
  const c = SENT[(v || 'neutral').toLowerCase()] || SENT.neutral
  return (
    <span className={`rounded-full border px-2 py-0.5 text-[10px] font-bold ${c.bg} ${c.text} ${c.b}`}>{c.l}</span>
  )
}

/**
 * @param {{ kind: 'text' | 'url', id: number, at: string, title: string, summary: string, sentiment?: string, platform?: string, risk?: string, score?: number, onDelete?: () => void, selected?: boolean, onToggleSelect?: () => void, selectMode?: boolean }}
 */
export default function HistoryActivityCard({
  kind,
  id,
  at,
  title,
  summary,
  sentiment,
  platform,
  risk,
  score,
  onDelete,
  selected,
  onToggleSelect,
  selectMode,
}) {
  const Icon = kind === 'url' ? Link2 : FileText
  const kindLabel = kind === 'url' ? 'Phân tích URL' : 'Phân tích văn bản'
  const detailTo =
    kind === 'url' ? `/url-analyzer?history=${id}` : `/analyze` /* text re-run: đưa về trang phân tích — đủ dùng */

  return (
    <div
      className={`rounded-2xl border bg-white p-4 shadow-sm transition-all ${
        selected ? 'border-indigo-400 ring-2 ring-indigo-100' : 'border-slate-100 hover:border-slate-200 hover:shadow'
      }`}
    >
      <div className="flex gap-3">
        {selectMode && (
          <button
            type="button"
            onClick={onToggleSelect}
            className="mt-0.5 shrink-0 text-slate-400 hover:text-indigo-600"
            aria-label="Chọn"
          >
            {selected ? <CheckSquare size={18} className="text-indigo-600" /> : <Square size={18} />}
          </button>
        )}
        <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-slate-100 text-slate-600">
          <Icon size={18} />
        </div>
        <div className="min-w-0 flex-1">
          <p className="text-[10px] font-black uppercase tracking-wide text-indigo-500">{kindLabel}</p>
          <p className="mt-0.5 line-clamp-2 text-sm font-bold text-slate-900">{title || '—'}</p>
          {summary ? <p className="mt-1 line-clamp-2 text-xs text-slate-500">{summary}</p> : null}
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <MiniSent v={sentiment} />
            {kind === 'url' && platform && (
              <span className="rounded-full border border-slate-200 bg-slate-50 px-2 py-0.5 text-[10px] font-bold text-slate-600">
                {platform}
              </span>
            )}
            {kind === 'url' && risk && (
              <span className="text-[10px] font-bold text-rose-700">Rủi ro: {String(risk).toUpperCase()}</span>
            )}
            {typeof score === 'number' && !Number.isNaN(score) && (
              <span className="text-[10px] text-slate-400">Điểm: {(score).toFixed(2)}</span>
            )}
            <span className="ml-auto text-[10px] text-slate-400">
              {at ? new Date(at).toLocaleString('vi-VN') : ''}
            </span>
          </div>
          <div className="mt-3 flex flex-wrap gap-2">
            {kind === 'url' && (
              <Link
                to={detailTo}
                className="inline-flex items-center gap-1 rounded-xl border border-indigo-200 bg-indigo-50 px-3 py-1.5 text-[11px] font-bold text-indigo-800 hover:bg-indigo-100"
              >
                Mở trong Phân tích URL <ExternalLink size={12} />
              </Link>
            )}
            {kind === 'text' && (
              <Link
                to={detailTo}
                className="inline-flex items-center gap-1 rounded-xl border border-slate-200 bg-slate-50 px-3 py-1.5 text-[11px] font-bold text-slate-700 hover:border-indigo-200"
              >
                Tới Phân tích văn bản
              </Link>
            )}
            {onDelete && (
              <button
                type="button"
                onClick={onDelete}
                className="inline-flex items-center gap-1 rounded-xl border border-rose-200 bg-rose-50/80 px-3 py-1.5 text-[11px] font-bold text-rose-700 hover:bg-rose-100"
              >
                <Trash2 size={12} /> Xóa
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
