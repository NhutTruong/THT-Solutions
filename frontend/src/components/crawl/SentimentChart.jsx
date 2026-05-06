const SENTIMENT_LABELS = {
  positive: 'Tích cực',
  neutral: 'Trung lập',
  negative: 'Tiêu cực',
}

const SENTIMENT_COLORS = {
  positive: 'bg-emerald-400',
  neutral: 'bg-slate-400',
  negative: 'bg-rose-400',
}

export default function SentimentChart({ counts = {}, total = 0 }) {
  const safeTotal = total || 1
  return (
    <div className="space-y-3">
      {Object.keys(SENTIMENT_LABELS).map((key) => {
        const value = counts[key] || 0
        const pct = Math.round((value / safeTotal) * 100)
        return (
          <div key={key}>
            <div className="flex items-center justify-between text-xs text-slate-600 mb-1">
              <span>{SENTIMENT_LABELS[key]}</span>
              <span>{pct}%</span>
            </div>
            <div className="h-2 w-full rounded-full bg-slate-100">
              <div className={`h-2 rounded-full ${SENTIMENT_COLORS[key]}`} style={{ width: `${pct}%` }} />
            </div>
          </div>
        )
      })}
    </div>
  )
}
