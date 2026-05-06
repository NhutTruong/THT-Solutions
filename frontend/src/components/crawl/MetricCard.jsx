export default function MetricCard({ title, value, tone = 'neutral', icon }) {
  const toneClass = {
    neutral: 'bg-white text-slate-800 border-slate-200',
    info: 'bg-white text-slate-800 border-slate-200',
    warn: 'bg-white text-slate-800 border-slate-200',
    danger: 'bg-white text-slate-800 border-slate-200',
    success: 'bg-white text-slate-800 border-slate-200',
  }[tone]

  const accentClass = {
    neutral: 'text-slate-400',
    info: 'text-blue-500',
    warn: 'text-amber-500',
    danger: 'text-rose-500',
    success: 'text-emerald-500',
  }[tone]

  return (
    <div className={`rounded-lg border px-3 py-2.5 shadow-sm ${toneClass}`}>
      <div className="flex items-center justify-between text-[11px] font-semibold text-slate-500 tracking-wide">
        <span>{title}</span>
        <span className={`text-sm ${accentClass}`}>{icon}</span>
      </div>
      <div className="mt-1.5 text-xl font-semibold text-slate-900">{value}</div>
    </div>
  )
}
