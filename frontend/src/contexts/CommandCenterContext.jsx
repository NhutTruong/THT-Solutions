import { createContext, useCallback, useContext, useMemo } from 'react'
import { useSearchParams } from 'react-router-dom'

/**
 * Nguồn sự thật: query `days`, `topicId`, `competitorId`, `hours` (Brief) trên URL.
 * Màn nào đọc: dùng useCommandCenter(). Màn Reports dùng thêm `competitorId` (chủ đề đối thủ).
 * có thể gọi setTopicId(3) khi mount để liên kết bộ lọc toàn app.
 */
const CommandCenterContext = createContext(null)

export const DEFAULT_COMMAND_DAYS = 30
/** Cửa sổ giờ cho GET /digest/daily — đồng bộ query `?hours=`. */
export const DEFAULT_COMMAND_HOURS = 24
const PERIOD_CHOICES = new Set([7, 14, 30, 90])
const HOURS_CHOICES = new Set([6, 12, 24, 48, 168])

function normalizeDaysParam(raw) {
  if (raw == null || raw === '') return null
  const n = parseInt(String(raw), 10)
  if (!Number.isFinite(n)) return null
  if (PERIOD_CHOICES.has(n)) return n
  if (n > 0 && n <= 365) return n
  return null
}

function normalizeHoursParam(raw) {
  if (raw == null || raw === '') return null
  const n = parseInt(String(raw), 10)
  if (!Number.isFinite(n)) return null
  if (HOURS_CHOICES.has(n)) return n
  return null
}

export function CommandCenterProvider({ children }) {
  const [searchParams, setSearchParams] = useSearchParams()

  const days = useMemo(() => {
    const d = normalizeDaysParam(searchParams.get('days'))
    return d ?? DEFAULT_COMMAND_DAYS
  }, [searchParams])

  const topicId = useMemo(() => {
    const t = searchParams.get('topicId')
    if (t == null || t === '') return null
    const n = parseInt(t, 10)
    return Number.isFinite(n) && n > 0 ? n : null
  }, [searchParams])

  const competitorId = useMemo(() => {
    const t = searchParams.get('competitorId')
    if (t == null || t === '') return null
    const n = parseInt(t, 10)
    return Number.isFinite(n) && n > 0 ? n : null
  }, [searchParams])

  const hours = useMemo(() => {
    const h = normalizeHoursParam(searchParams.get('hours'))
    return h ?? DEFAULT_COMMAND_HOURS
  }, [searchParams])

  const setDays = useCallback(
    (next) => {
      setSearchParams(
        (prev) => {
          const p = new URLSearchParams(prev)
          p.set('days', String(next))
          return p
        },
        { replace: true },
      )
    },
    [setSearchParams],
  )

  const setTopicId = useCallback(
    (id) => {
      setSearchParams(
        (prev) => {
          const p = new URLSearchParams(prev)
          if (id == null || id === '') p.delete('topicId')
          else p.set('topicId', String(id))
          return p
        },
        { replace: true },
      )
    },
    [setSearchParams],
  )

  const setCompetitorId = useCallback(
    (id) => {
      setSearchParams(
        (prev) => {
          const p = new URLSearchParams(prev)
          if (id == null || id === '') p.delete('competitorId')
          else p.set('competitorId', String(id))
          return p
        },
        { replace: true },
      )
    },
    [setSearchParams],
  )

  const setHours = useCallback(
    (next) => {
      setSearchParams(
        (prev) => {
          const p = new URLSearchParams(prev)
          const n = typeof next === 'number' ? next : parseInt(String(next), 10)
          if (!Number.isFinite(n) || !HOURS_CHOICES.has(n)) p.set('hours', String(DEFAULT_COMMAND_HOURS))
          else p.set('hours', String(n))
          return p
        },
        { replace: true },
      )
    },
    [setSearchParams],
  )

  /**
   * Tạo URL với cùng kỳ (days) / chủ đề (topicId) / brief (hours) hiện tại; có thể ghi đè.
   * extra: thêm cặp query khác, ví dụ { history: 12 }.
   */
  const buildUrl = useCallback(
    (pathname, overrides = {}) => {
      const p = new URLSearchParams()
      const d = overrides.days != null ? overrides.days : days
      p.set('days', String(d))
      const h = overrides.hours != null ? overrides.hours : hours
      p.set('hours', String(h))
      if (overrides.topicId !== undefined) {
        if (overrides.topicId != null && overrides.topicId !== '') p.set('topicId', String(overrides.topicId))
      } else if (topicId != null) {
        p.set('topicId', String(topicId))
      }
      if (overrides.competitorId !== undefined) {
        if (overrides.competitorId != null && overrides.competitorId !== '') p.set('competitorId', String(overrides.competitorId))
      } else if (competitorId != null) {
        p.set('competitorId', String(competitorId))
      }
      const extra = overrides.extra
      if (extra && typeof extra === 'object') {
        for (const [k, v] of Object.entries(extra)) {
          if (v == null || v === '') continue
          p.set(k, String(v))
        }
      }
      const q = p.toString()
      return q ? `${pathname}?${q}` : pathname
    },
    [days, hours, topicId, competitorId],
  )

  const value = useMemo(
    () => ({
      days,
      hours,
      topicId,
      competitorId,
      setDays,
      setHours,
      setTopicId,
      setCompetitorId,
      buildUrl,
    }),
    [days, hours, topicId, competitorId, setDays, setHours, setTopicId, setCompetitorId, buildUrl],
  )

  return <CommandCenterContext.Provider value={value}>{children}</CommandCenterContext.Provider>
}

export function useCommandCenter() {
  const ctx = useContext(CommandCenterContext)
  if (!ctx) {
    throw new Error('useCommandCenter: bọc <CommandCenterProvider> (trong App).')
  }
  return ctx
}

export function useCommandCenterSafe() {
  return useContext(CommandCenterContext)
}
