/** Nhãn ngày tiếng Việt: Hôm nay, Hôm qua, hoặc DD/MM/YYYY */
export function getDayKey(iso) {
  if (!iso) return 'unknown'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return 'unknown'
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

export function dayLabelVI(iso) {
  if (!iso) return 'Không rõ ngày'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return 'Không rõ ngày'
  const t0 = new Date()
  t0.setHours(0, 0, 0, 0)
  const t = new Date(d)
  t.setHours(0, 0, 0, 0)
  const diff = (t0 - t) / 864e5
  if (diff === 0) return 'Hôm nay'
  if (diff === 1) return 'Hôm qua'
  return d.toLocaleDateString('vi-VN', { day: '2-digit', month: '2-digit', year: 'numeric' })
}
