import { Link } from 'react-router-dom'
import {
  Cpu,
  RefreshCw,
  BellRing,
  Radar,
  Zap,
  ChevronRight,
  AlertTriangle,
  CheckCircle2,
  CircleSlash,
} from 'lucide-react'

function Dot({ ok }) {
  return (
    <span
      className={`inline-flex h-2 w-2 shrink-0 rounded-full ${ok ? 'bg-emerald-500' : 'bg-amber-500'}`}
      aria-hidden
    />
  )
}

/**
 * Panel hiển thị trạng thái job nền từ GET /health — đối chiếu đề tài “giám sát & cảnh báo tự động”.
 */
export default function AutomationStatusPanel({
  data,
  loading,
  error,
  buildUrl,
  compact = false,
  onRetry,
}) {
  const auto = data?.automation
  if (loading) {
    return (
      <div className="rounded-2xl border border-slate-200 bg-gradient-to-br from-slate-50 to-indigo-50/40 p-4 text-sm text-slate-500">
        <div className="flex items-center gap-2">
          <RefreshCw className="h-4 w-4 shrink-0 animate-spin text-indigo-500" />
          Đang kiểm tra chế độ tự động trên máy chủ…
        </div>
      </div>
    )
  }
  if (error) {
    return (
      <div className="rounded-2xl border border-amber-200 bg-amber-50/90 p-4 text-sm text-amber-900">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <p className="flex items-center gap-2 font-semibold">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            Không đọc được trạng thái tự động: {error}
          </p>
          {onRetry && (
            <button
              type="button"
              onClick={onRetry}
              className="rounded-lg border border-amber-300 bg-white px-2 py-1 text-xs font-bold text-amber-800"
            >
              Thử lại
            </button>
          )}
        </div>
        <p className="mt-2 text-xs text-amber-800/90">
          Đảm bảo backend chạy tại {import.meta.env.VITE_API_BASE_URL || 'cùng origin API'} và cổng đúng (thường 8001).
        </p>
      </div>
    )
  }
  if (!auto) return null

  const bgOn = auto.background_jobs_enabled
  const rows = [
    {
      key: 'alert',
      icon: BellRing,
      label: 'Lịch cảnh báo topic',
      ok: bgOn && auto.alert_scheduler_enabled,
      detail: bgOn && auto.alert_scheduler_enabled
        ? `Mỗi ~${auto.alert_interval_minutes} phút — quét tỷ lệ tiêu cực / spike → Alert + Notification`
        : 'Tắt hoặc job nền tắt',
    },
    {
      key: 'pilot',
      icon: Zap,
      label: 'Auto-pilot crawl chủ đề',
      ok: bgOn && auto.auto_pilot_enabled && auto.auto_pilot_scheduler_running,
      detail:
        bgOn && auto.auto_pilot_enabled
          ? `Chu kỳ ${auto.auto_pilot_tick_minutes} phút · scheduler ${auto.auto_pilot_scheduler_running ? 'đang chạy' : 'chưa thấy running (kiểm tra log khởi động)'}`
          : 'Tắt trong cấu hình',
    },
    {
      key: 'mon',
      icon: Radar,
      label: 'Giám sát trang MXH (Page Monitor)',
      ok: bgOn && auto.page_monitor_enabled && auto.page_monitor_scheduler_running,
      detail:
        bgOn && auto.page_monitor_enabled
          ? `Chu kỳ ${auto.page_monitor_tick_minutes} phút · scheduler ${auto.page_monitor_scheduler_running ? 'đang chạy' : 'chưa thấy running'}`
          : 'Tắt trong cấu hình',
    },
  ]

  return (
    <section
      className={`rounded-2xl border border-indigo-200/80 bg-gradient-to-br from-white via-indigo-50/50 to-violet-50/40 shadow-sm ${
        compact ? 'p-4' : 'p-5 sm:p-6'
      }`}
      aria-labelledby="automation-panel-title"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-indigo-600 text-white shadow-md">
            <Cpu size={22} strokeWidth={2.2} aria-hidden />
          </div>
          <div>
            <h2 id="automation-panel-title" className="text-sm font-black uppercase tracking-wide text-indigo-900">
              Giám sát &amp; cảnh báo tự động
            </h2>
            <p className="mt-1 max-w-2xl text-xs leading-relaxed text-slate-600">
              Đây là các tiến trình nền đúng với đề tài: <strong className="text-slate-800">quét định kỳ</strong>,{' '}
              <strong className="text-slate-800">theo dõi trang MXH</strong>,{' '}
              <strong className="text-slate-800">rule cảnh báo</strong> trên dữ liệu đã thu thập — không cần bạn bấm crawl mỗi lần.
            </p>
          </div>
        </div>
        <Link
          to={buildUrl('/dashboard')}
          className="inline-flex items-center gap-1 rounded-xl border border-indigo-200 bg-white px-3 py-2 text-xs font-bold text-indigo-700 shadow-sm hover:bg-indigo-50"
        >
          Tóm tắt trạng thái trên Dashboard <ChevronRight size={14} />
        </Link>
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-2 text-xs font-semibold">
        {bgOn ? (
          <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-100 px-2.5 py-1 text-emerald-900">
            <CheckCircle2 size={14} /> Job nền (REPUTA_BACKGROUND_JOBS) đang bật
          </span>
        ) : (
          <span className="inline-flex items-center gap-1.5 rounded-full bg-slate-200 px-2.5 py-1 text-slate-800">
            <CircleSlash size={14} /> Job nền tắt — chỉ API / crawl thủ công
          </span>
        )}
      </div>

      <ul className="mt-4 space-y-2.5">
        {rows.map((r) => {
          const Icon = r.icon
          return (
            <li
              key={r.key}
              className="flex gap-3 rounded-xl border border-white/80 bg-white/90 px-3 py-2.5 shadow-sm ring-1 ring-slate-100"
            >
              <Icon className="mt-0.5 h-4 w-4 shrink-0 text-indigo-600" aria-hidden />
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <Dot ok={r.ok} />
                  <span className="text-sm font-bold text-slate-900">{r.label}</span>
                </div>
                <p className="mt-0.5 text-xs leading-relaxed text-slate-600">{r.detail}</p>
              </div>
            </li>
          )
        })}
      </ul>

      {!compact && auto.page_monitor_last_cycle && (
        <p className="mt-3 text-[11px] leading-relaxed text-slate-500">
          Page monitor lần chạy gần nhất:{' '}
          <span className="font-semibold text-slate-700">{auto.page_monitor_last_cycle.last_outcome || '—'}</span>
          {auto.page_monitor_last_cycle.last_elapsed_seconds != null && (
            <> · {Number(auto.page_monitor_last_cycle.last_elapsed_seconds).toFixed(1)}s</>
          )}
        </p>
      )}
    </section>
  )
}
