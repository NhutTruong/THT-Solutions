import { useMemo } from 'react'

const SENTIMENT_LABELS = {
  positive: 'Tích cực',
  neutral: 'Trung lập',
  negative: 'Tiêu cực',
}

const SENTIMENT_BADGE = {
  positive: 'bg-emerald-50 text-emerald-700',
  neutral: 'bg-amber-50 text-amber-700',
  negative: 'bg-rose-50 text-rose-700',
}

export default function CommentList({ items = [], filter, onFilterChange }) {
  const filtered = useMemo(() => {
    if (filter === 'all') return items
    return items.filter((item) => item.sentiment === filter)
  }, [items, filter])

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <h4 className="text-sm font-semibold text-slate-700">Bình luận tiêu biểu</h4>
        <select
          value={filter}
          onChange={(e) => onFilterChange(e.target.value)}
          className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs text-slate-700"
        >
          <option value="all">Tất cả</option>
          <option value="positive">Tích cực</option>
          <option value="neutral">Trung lập</option>
          <option value="negative">Tiêu cực</option>
        </select>
      </div>
      {filtered.length === 0 ? (
        <p className="text-sm text-slate-500">Chưa có bình luận phù hợp.</p>
      ) : (
        <div className="space-y-2">
          {filtered.map((item, idx) => (
            <div key={idx} className="rounded-lg border border-slate-200 bg-white p-3 text-sm text-slate-700">
              <div className="flex items-center justify-between text-xs text-slate-500 mb-2">
                <span className="font-semibold text-slate-700">{item.username || `User #${idx + 1}`}</span>
                <span className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${SENTIMENT_BADGE[item.sentiment]}`}>
                  {SENTIMENT_LABELS[item.sentiment] || 'Trung lập'}
                </span>
              </div>
              <div className="line-clamp-2 text-slate-700">{item.comment_text}</div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
