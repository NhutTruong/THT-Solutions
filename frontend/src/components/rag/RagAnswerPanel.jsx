function FormattedAnswer({ text }) {
  return <div className="whitespace-pre-wrap text-sm leading-7 text-slate-800">{text || ''}</div>
}

export default function RagAnswerPanel({
  answer,
  confidence,
  keyPoints = [],
  recommendedNextSteps = [],
  needsMoreData = false,
  onQuickAction,
}) {
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        {confidence && (
          <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-bold uppercase text-slate-500">
            Độ tin cậy: {confidence}
          </span>
        )}
        {needsMoreData ? <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-bold text-amber-700">Cần thêm dữ liệu</span> : null}
      </div>

      <FormattedAnswer text={answer} />

      {keyPoints?.length > 0 && (
        <div className="rounded-2xl border border-slate-200 bg-slate-50 p-3">
          <p className="text-xs font-black text-slate-700">Ý chính</p>
          <ul className="mt-2 space-y-1 text-sm text-slate-800">
            {keyPoints.map((x) => <li key={x}>- {x}</li>)}
          </ul>
        </div>
      )}

      {recommendedNextSteps?.length > 0 && (
        <div className="rounded-2xl border border-indigo-100 bg-indigo-50/60 p-3">
          <p className="text-xs font-black text-indigo-900">Gợi ý bước tiếp theo</p>
          <ul className="mt-2 space-y-1 text-sm text-indigo-900">
            {recommendedNextSteps.map((x) => <li key={x}>- {x}</li>)}
          </ul>
        </div>
      )}

      <div className="flex flex-wrap gap-2">
        <button type="button" onClick={() => onQuickAction?.('shorter')} className="rounded-full border border-slate-200 bg-white px-3 py-1.5 text-[11px] font-bold text-slate-700">Trả lời ngắn hơn</button>
        <button type="button" onClick={() => onQuickAction?.('detailed')} className="rounded-full border border-slate-200 bg-white px-3 py-1.5 text-[11px] font-bold text-slate-700">Chi tiết hơn</button>
        <button type="button" onClick={() => onQuickAction?.('actions')} className="rounded-full border border-slate-200 bg-white px-3 py-1.5 text-[11px] font-bold text-slate-700">Gợi ý hành động</button>
      </div>

    </div>
  )
}
