import { Link } from 'react-router-dom'
import {
  AlertTriangle, ArrowUpRight, CheckCircle2, Info, Loader2, Search, Sparkles,
} from 'lucide-react'

/** Cờ sản phẩm (mở rộng: billing) — UI copy only, backend không bịa. */
export const PRODUCT_FEATURE_FLAGS = {
  pilot: true,
}

export function SectionCard({ title, description, action, children, className = '' }) {
  return (
    <section className={`rounded-3xl border border-slate-200 bg-white p-5 shadow-sm ${className}`}>
      {(title || description || action) && (
        <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div>
            {title && <h2 className="text-base font-black text-slate-950">{title}</h2>}
            {description && <p className="mt-1 text-sm leading-6 text-slate-500">{description}</p>}
          </div>
          {action}
        </div>
      )}
      {children}
    </section>
  )
}

export function EmptyState({ title, description, action, icon: Icon = Search }) {
  return (
    <div className="rounded-3xl border border-dashed border-slate-300 bg-white p-10 text-center shadow-sm">
      <Icon className="mx-auto mb-3 h-10 w-10 text-slate-300" />
      <h3 className="text-base font-black text-slate-900">{title}</h3>
      {description && <p className="mx-auto mt-2 max-w-lg text-sm leading-6 text-slate-500">{description}</p>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  )
}

export function ErrorState({ message, onRetry }) {
  return (
    <div className="rounded-3xl border border-rose-200 bg-rose-50 p-6 text-center text-rose-700">
      <AlertTriangle className="mx-auto mb-3 h-9 w-9" />
      <p className="text-sm font-bold">{message || 'Không thể tải dữ liệu lúc này.'}</p>
      {onRetry && (
        <button onClick={onRetry} className="mt-4 rounded-2xl bg-rose-600 px-4 py-2 text-sm font-bold text-white hover:bg-rose-700">
          Thử lại
        </button>
      )}
    </div>
  )
}

export function LoadingState({ label = 'Đang tải dữ liệu...' }) {
  return (
    <div className="flex min-h-[240px] flex-col items-center justify-center gap-3 text-slate-500">
      <Loader2 className="h-8 w-8 animate-spin text-indigo-500" />
      <p className="text-sm font-semibold">{label}</p>
    </div>
  )
}

export function StatusBadge({ tone = 'neutral', children }) {
  const cls = {
    success: 'border-emerald-200 bg-emerald-50 text-emerald-700',
    warning: 'border-amber-200 bg-amber-50 text-amber-700',
    danger: 'border-rose-200 bg-rose-50 text-rose-700',
    info: 'border-indigo-200 bg-indigo-50 text-indigo-700',
    neutral: 'border-slate-200 bg-slate-50 text-slate-600',
  }[tone] || 'border-slate-200 bg-slate-50 text-slate-600'
  return (
    <span className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-xs font-black ${cls}`}>
      {tone === 'success' && <CheckCircle2 className="h-3.5 w-3.5" />}
      {children}
    </span>
  )
}

/** Cùng nội dung SectionCard — tên thống nhất tài liệu COMMAND_CENTER. */
export const Section = SectionCard

const PERIOD_OPTIONS = [
  { value: 7, label: '7 ngày' },
  { value: 14, label: '14 ngày' },
  { value: 30, label: '30 ngày' },
  { value: 90, label: '90 ngày' },
]

/**
 * Bộ chọn kỳ — cập nhật URL thông qua onChange(days) từ Command Center.
 */
export function PeriodSelect({ value, onChange, className = '', ariaLabel = 'Chọn kỳ thống kê (7–90 ngày)' }) {
  return (
    <select
      value={value}
      onChange={(e) => onChange(Number(e.target.value))}
      aria-label={ariaLabel}
      className={`min-h-[44px] rounded-xl border border-slate-200 bg-white/90 px-4 py-2.5 text-sm font-bold text-slate-800 shadow-sm focus:ring-2 focus:ring-indigo-300 ${className}`}
    >
      {PERIOD_OPTIONS.map((o) => (
        <option key={o.value} value={o.value}>
          {o.label}
        </option>
      ))}
    </select>
  )
}

export function FilterBar({ children, className = '' }) {
  return <div className={`flex flex-wrap items-center gap-2 ${className}`}>{children}</div>
}

/** Hero chung — giữ lớp `hero` trong index.css. */
export function PageHeader({ eyebrow, title, description, actions, children, withGlow = true }) {
  return (
    <div className="hero relative">
      {withGlow && (
        <>
          <div className="pointer-events-none absolute -right-20 -top-20 h-60 w-60 rounded-full bg-indigo-400/10 blur-3xl" />
          <div className="pointer-events-none absolute -bottom-10 -left-10 h-40 w-40 rounded-full bg-blue-400/10 blur-2xl" />
        </>
      )}
      <div className="relative z-10 flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0 max-w-3xl">
          {eyebrow && <div className="hero-badge mb-3 inline-flex max-w-full flex-wrap gap-2">{eyebrow}</div>}
          {typeof title === 'string' ? (
            <h1 className="text-2xl font-black leading-tight text-slate-900 lg:text-3xl">{title}</h1>
          ) : (
            <div className="text-2xl font-black leading-tight text-slate-900 lg:text-3xl">{title}</div>
          )}
          {description && <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-500">{description}</p>}
        </div>
        {actions && <div className="flex flex-shrink-0 flex-wrap items-center gap-3">{actions}</div>}
      </div>
      {children}
    </div>
  )
}

/** Thanh cảnh báo gọn — 401/429/timeout. */
export function ErrorBanner({ message, onRetry, className = '' }) {
  return (
    <div
      className={`flex items-start gap-3 rounded-2xl border border-rose-200 bg-rose-50/95 px-4 py-3 text-sm font-semibold text-rose-800 ${className}`}
    >
      <AlertTriangle className="mt-0.5 h-4 w-4 flex-shrink-0" />
      <div className="min-w-0 flex-1">
        <p>{message}</p>
        {onRetry && (
          <button
            type="button"
            onClick={onRetry}
            className="mt-2 rounded-xl bg-rose-600 px-3 py-1.5 text-xs font-bold text-white hover:bg-rose-700"
          >
            Thử lại
          </button>
        )}
      </div>
    </div>
  )
}

export function SkeletonList({ count = 4, className = '' }) {
  return (
    <div className={`space-y-3 ${className}`}>
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className="h-20 animate-pulse rounded-2xl bg-slate-200/80" />
      ))}
    </div>
  )
}

function formatRetryVn(iso) {
  if (iso == null || iso === '') return ''
  try {
    const d = new Date(iso)
    if (Number.isNaN(d.getTime())) return String(iso)
    return d.toLocaleString('vi-VN', { timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone })
  } catch {
    return String(iso)
  }
}

/**
 * Tình tráng tóm tắt tự động (ai_available, ai_error_code, ai_rate_limited, next_retry_at, ai_notice).
 * Nhãn mặc định trung tính — không gắn tên mô hình nếu payload không xác định (đối chiếu digest, roundup, RAG).
 */
export function AIStatusRibbon({ meta, notice, className = '' }) {
  if (notice) {
    return (
      <div
        className={`flex items-start gap-2 rounded-2xl border border-amber-200 bg-amber-50/95 px-3 py-2.5 text-xs font-semibold leading-relaxed text-amber-950 ${className}`}
        role="status"
      >
        <Info className="mt-0.5 h-4 w-4 flex-shrink-0 text-amber-600" />
        <span>
          <span className="font-black text-amber-900">Lưu ý từ hệ thống</span> — {notice}
        </span>
      </div>
    )
  }
  if (!meta || typeof meta !== 'object') return null
  if (meta.ai_available) {
    return (
      <div
        className={`inline-flex items-center gap-1.5 rounded-2xl border border-emerald-200 bg-emerald-50/90 px-3 py-2 text-xs font-bold text-emerald-800 ${className}`}
        role="status"
      >
        <Sparkles className="h-3.5 w-3.5" />
        Tóm tắt tự động: sẵn sàng
      </div>
    )
  }
  const code = meta.ai_error_code
  const retryRaw = meta.next_retry_at ?? meta.next_retry_at_iso
  const retryVn = retryRaw ? formatRetryVn(retryRaw) : ''
  const line =
    code === 'no_api_key'
      ? 'Chưa cấu hình khóa dịch vụ — dùng bản tóm tắt/ quy tắc thay thế.'
      : code === 'no_topics'
        ? 'Chưa có chủ đề giám sát — cấu hình ở Crawl & Chủ đề.'
        : code === 'circuit_open' || meta.ai_rate_limited
          ? `Tạm giới hạn hoặc hết hạn mức yêu cầu${retryVn ? ` — gợi ý thử lại khoảng ${retryVn}.` : '.'}`
          : 'Không tạo được nội dung tóm tắt tự động lúc này — xem phần bản dự phòng bên dưới.'

  return (
    <div
      className={`flex items-start gap-2 rounded-2xl border border-amber-200 bg-amber-50/95 px-3 py-2.5 text-xs font-semibold text-amber-950 ${className}`}
      role="status"
    >
      <Info className="mt-0.5 h-4 w-4 flex-shrink-0 text-amber-600" />
      <span>
        <span className="font-black text-amber-900">Tóm tắt tự động: dự phòng</span> — {line}
      </span>
    </div>
  )
}

/**
 * Dashboard: map `executive_summary.insight_mode` từ API (ví dụ rule_based). Không ghi «GPT» nếu BE chưa trả.
 */
export function ExecutiveInsightRibbon({ insightMode, className = '' }) {
  const m = (insightMode || 'rule_based').toString().toLowerCase()
  const text =
    m === 'rule_based'
      ? 'Nhận định điều hành: quy tắc thống kê trên dữ liệu đã thu thập (không dùng LLM ở bước tóm tắt này).'
      : 'Nhận định điều hành — xem trường insight_mode từ API.'

  return (
    <div
      className={`rounded-2xl border border-indigo-100/80 bg-indigo-50/60 px-3 py-2.5 text-xs font-semibold leading-relaxed text-indigo-950 ${className}`}
      role="status"
    >
      {text}
    </div>
  )
}

export function ProductMetricCard({ label, value, sub, icon: Icon, tone = 'indigo' }) {
  const ring = { indigo: 'text-indigo-500', rose: 'text-rose-500', emerald: 'text-emerald-500', slate: 'text-slate-400' }[tone] || 'text-slate-400'
  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="flex items-center justify-between text-[11px] font-black uppercase tracking-wide text-slate-400">
        <span className="truncate">{label}</span>
        {Icon && <Icon className={`h-4 w-4 ${ring}`} />}
      </div>
      <p className="mt-1.5 text-2xl font-black text-slate-900">{value}</p>
      {sub && <p className="mt-0.5 text-xs font-semibold text-slate-500">{sub}</p>}
    </div>
  )
}

/**
 * Liên kết chéo 1 bước (điều hành ↔ chủ đề ↔ thu thập...).
 * `to` đã bao gồm query nếu cần (buildUrl từ useCommandCenter).
 */
export function JourneyLinks({ items }) {
  if (!items?.length) return null
  return (
    <div className="mt-3 flex flex-wrap gap-2">
      {items.map((item) => (
        <Link
          key={item.to}
          to={item.to}
          className="inline-flex items-center gap-1 rounded-full border border-slate-200 bg-white px-3 py-1.5 text-xs font-bold text-slate-700 transition-colors hover:border-indigo-200 hover:text-indigo-800"
        >
          {item.label} <ArrowUpRight className="h-3 w-3" />
        </Link>
      ))}
    </div>
  )
}

export function PilotCallout({ message, className = '' }) {
  if (!PRODUCT_FEATURE_FLAGS.pilot) return null
  return (
    <p className={`text-center text-xs text-slate-500 ${className}`}>
      {message ||
        'Bản pilot — giới hạn tính năng có thể nới theo gói dịch vụ.'}
    </p>
  )
}
