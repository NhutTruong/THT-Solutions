import { useEffect, useMemo, useRef, useState } from 'react'
import { Check, ChevronDown, Search } from 'lucide-react'

function cx(...parts) {
  return parts.filter(Boolean).join(' ')
}

function byLabel(a, b) {
  return String(a.label || '').localeCompare(String(b.label || ''), 'vi')
}

function groupForOption(opt) {
  if (opt.group) return opt.group
  const domain = String(opt.domain || opt.value || '').toLowerCase()
  const popular = new Set(['vnexpress.net', 'tuoitre.vn', 'dantri.com.vn', 'cafef.vn', 'baomoi.com'])
  if (popular.has(domain)) return 'Nguồn phổ biến'
  if (domain.endsWith('.vn') || domain === 'baomoi.com' || domain === 'doisongphapluat.com') return 'Nguồn Việt Nam'
  return 'Nguồn quốc tế'
}

function summaryText(selectedCount, total, placeholder) {
  if (!selectedCount) return placeholder || 'Tất cả nguồn'
  if (selectedCount === total) return 'Tất cả nguồn'
  if (selectedCount <= 3) return `${selectedCount} nguồn đã chọn`
  return `${selectedCount} nguồn đã chọn`
}

export default function NewsSourceCombobox({
  options = [],
  selectedValues = [],
  onChange,
  placeholder = 'Tất cả nguồn',
  multi = true,
  confirmMode = false,
  storageKey = '',
  minSelected = 0,
}) {
  const rootRef = useRef(null)
  const listRef = useRef(null)
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [activeIndex, setActiveIndex] = useState(0)
  const [draft, setDraft] = useState(selectedValues)

  useEffect(() => {
    if (!open) {
      setDraft(selectedValues)
    }
  }, [selectedValues, open])

  useEffect(() => {
    if (!storageKey || !Array.isArray(options) || options.length === 0) return
    if (selectedValues?.length) return
    try {
      const raw = localStorage.getItem(storageKey)
      if (!raw) return
      const parsed = JSON.parse(raw)
      if (!Array.isArray(parsed)) return
      const allowed = new Set(options.map((o) => o.value))
      const restored = parsed.filter((v) => allowed.has(v))
      if (restored.length) onChange(restored)
    } catch {
      // ignore
    }
  }, [storageKey, options, onChange, selectedValues])

  useEffect(() => {
    if (!storageKey) return
    try {
      localStorage.setItem(storageKey, JSON.stringify(selectedValues || []))
    } catch {
      // ignore
    }
  }, [storageKey, selectedValues])

  useEffect(() => {
    if (!open) return undefined
    const onClickOutside = (ev) => {
      if (!rootRef.current?.contains(ev.target)) {
        setOpen(false)
      }
    }
    document.addEventListener('mousedown', onClickOutside)
    return () => document.removeEventListener('mousedown', onClickOutside)
  }, [open])

  const normalizedOptions = useMemo(() => {
    return options.map((o) => ({
      ...o,
      domain: o.domain || o.value,
      group: groupForOption(o),
    }))
  }, [options])

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    let rows = normalizedOptions
    if (q) {
      rows = rows.filter((o) => {
        const label = String(o.label || '').toLowerCase()
        const domain = String(o.domain || '').toLowerCase()
        return label.includes(q) || domain.includes(q)
      })
    }
    const selectedSet = new Set((confirmMode ? draft : selectedValues) || [])
    return rows
      .slice()
      .sort((a, b) => {
        const as = selectedSet.has(a.value) ? 1 : 0
        const bs = selectedSet.has(b.value) ? 1 : 0
        if (as !== bs) return bs - as
        return byLabel(a, b)
      })
  }, [normalizedOptions, query, confirmMode, draft, selectedValues])

  useEffect(() => {
    setActiveIndex(0)
  }, [query, open])

  const effectiveSelected = confirmMode ? draft : selectedValues
  const selectedSet = useMemo(() => new Set(effectiveSelected || []), [effectiveSelected])
  const total = normalizedOptions.length

  const grouped = useMemo(() => {
    const map = new Map()
    for (const item of filtered) {
      const key = item.group || 'Khác'
      if (!map.has(key)) map.set(key, [])
      map.get(key).push(item)
    }
    return Array.from(map.entries())
  }, [filtered])

  const flat = useMemo(() => grouped.flatMap(([, arr]) => arr), [grouped])

  const emit = (values) => {
    if (multi && minSelected > 0 && values.length < minSelected) return
    onChange(values)
  }

  const toggle = (value) => {
    const current = confirmMode ? draft : selectedValues
    const has = current.includes(value)
    const next = has ? current.filter((x) => x !== value) : [...current, value]
    if (confirmMode) {
      if (minSelected > 0 && next.length < minSelected) return
      setDraft(next)
    } else {
      emit(next)
    }
  }

  const selectAll = () => {
    const all = normalizedOptions.map((o) => o.value)
    if (confirmMode) setDraft(all)
    else emit(all)
  }

  const clearAll = () => {
    const cleared = minSelected > 0 ? selectedValues.slice(0, minSelected) : []
    if (confirmMode) setDraft(cleared)
    else emit(cleared)
  }

  const apply = () => {
    emit(draft)
    setOpen(false)
  }

  const onKeyDownRoot = (e) => {
    if (!open && (e.key === 'ArrowDown' || e.key === 'Enter' || e.key === ' ')) {
      e.preventDefault()
      setOpen(true)
      return
    }
    if (!open) return
    if (e.key === 'Escape') {
      e.preventDefault()
      setOpen(false)
      return
    }
    if (!flat.length) return
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setActiveIndex((prev) => Math.min(flat.length - 1, prev + 1))
      return
    }
    if (e.key === 'ArrowUp') {
      e.preventDefault()
      setActiveIndex((prev) => Math.max(0, prev - 1))
      return
    }
    if (e.key === 'Enter') {
      e.preventDefault()
      const target = flat[activeIndex]
      if (target) toggle(target.value)
    }
  }

  useEffect(() => {
    if (!open || !listRef.current || !flat[activeIndex]) return
    const node = listRef.current.querySelector(`[data-value="${flat[activeIndex].value}"]`)
    node?.scrollIntoView({ block: 'nearest' })
  }, [open, activeIndex, flat])

  const selectedRows = normalizedOptions.filter((o) => selectedSet.has(o.value))

  return (
    <div ref={rootRef} className="relative" onKeyDown={onKeyDownRoot}>
      <button
        type="button"
        onClick={() => setOpen((s) => !s)}
        className={cx(
          'flex w-full items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-left shadow-sm transition',
          'hover:border-indigo-300 focus:outline-none focus:ring-2 focus:ring-indigo-400/50',
        )}
      >
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1.5">
            {selectedRows.slice(0, 2).map((row) => (
              <span key={row.value} className={cx('inline-flex h-6 w-6 items-center justify-center rounded-lg bg-gradient-to-br text-[10px] font-black text-white', row.color)}>
                {row.logo || String(row.label || '?').slice(0, 2).toUpperCase()}
              </span>
            ))}
            {selectedRows.length > 2 && (
              <span className="inline-flex rounded-full bg-slate-100 px-2 py-0.5 text-xs font-bold text-slate-600">
                +{selectedRows.length - 2}
              </span>
            )}
          </div>
          <p className="truncate text-sm font-semibold text-slate-800">
            {summaryText(selectedRows.length, total, placeholder)}
          </p>
        </div>
        <ChevronDown className={cx('h-4 w-4 text-slate-500 transition', open && 'rotate-180')} />
      </button>

      {open && (
        <div className="absolute z-30 mt-2 w-full overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xl">
          <div className="sticky top-0 z-10 border-b border-slate-100 bg-white p-3">
            <div className="relative">
              <Search size={14} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
              <input
                autoFocus
                type="search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Lọc theo tên báo hoặc domain..."
                className="w-full rounded-lg border border-slate-200 py-2 pl-9 pr-3 text-sm focus:border-indigo-300 focus:outline-none"
              />
            </div>
            <div className="mt-2 flex items-center justify-between text-xs">
              <div className="font-semibold text-slate-500">
                Đã chọn {selectedSet.size}/{total}
              </div>
              <div className="flex gap-1">
                <button type="button" onClick={selectAll} className="rounded-md border border-slate-200 px-2 py-1 font-semibold text-slate-600 hover:bg-slate-50">
                  Chọn tất cả
                </button>
                <button type="button" onClick={clearAll} className="rounded-md border border-slate-200 px-2 py-1 font-semibold text-slate-600 hover:bg-slate-50">
                  Bỏ chọn
                </button>
                {confirmMode && (
                  <button type="button" onClick={apply} className="rounded-md bg-indigo-600 px-2 py-1 font-semibold text-white hover:bg-indigo-700">
                    Áp dụng
                  </button>
                )}
              </div>
            </div>
          </div>

          <div ref={listRef} className="max-h-72 overflow-y-auto">
            {grouped.length === 0 ? (
              <p className="p-4 text-center text-sm text-slate-500">Không tìm thấy nguồn phù hợp.</p>
            ) : (
              grouped.map(([group, rows]) => (
                <div key={group}>
                  <div className="sticky top-0 z-[1] border-y border-slate-100 bg-slate-50 px-3 py-1 text-[11px] font-black uppercase tracking-wide text-slate-500">
                    {group}
                  </div>
                  {rows.map((row) => {
                    const selected = selectedSet.has(row.value)
                    const idx = flat.findIndex((f) => f.value === row.value)
                    const active = idx === activeIndex
                    return (
                      <button
                        key={row.value}
                        data-value={row.value}
                        type="button"
                        onClick={() => toggle(row.value)}
                        className={cx(
                          'flex w-full items-center gap-3 px-3 py-2.5 text-left transition',
                          active && 'bg-slate-100',
                          selected ? 'bg-indigo-50/80' : 'hover:bg-slate-50',
                        )}
                      >
                        <span className={cx('inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-gradient-to-br text-[10px] font-black text-white', row.color)}>
                          {row.logo || String(row.label || '?').slice(0, 2).toUpperCase()}
                        </span>
                        <span className="min-w-0 flex-1">
                          <span className="block truncate text-sm font-semibold text-slate-800">{row.label}</span>
                          <span className="block truncate text-xs text-slate-500">{row.domain}</span>
                        </span>
                        {selected && <Check size={16} className="text-indigo-600" />}
                      </button>
                    )
                  })}
                </div>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  )
}
