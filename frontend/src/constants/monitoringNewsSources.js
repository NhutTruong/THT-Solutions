/**
 * Đồng bộ backend `AUTO_MONITOR_NEWS_HOSTS`: sorted(VN_NEWS_RSS_FEEDS.keys() ∩ NEWS_ALLOWED_HOSTS).
 */
export const NEWS_MONITOR_HOSTS = [
  'baomoi.com',
  'cafef.vn',
  'dantri.com.vn',
  'doisongphapluat.com',
  'laodong.vn',
  'nhandan.vn',
  'thanhnien.vn',
  'tienphong.vn',
  'tuoitre.vn',
  'vietnamnet.vn',
  'vnexpress.net',
  'vov.vn',
  'vtv.vn',
  'zingnews.vn',
]

/** Mặc định khi thiết lập giám sát báo (khớp backend DEFAULT_MONITORING_NEWS_SOURCES). */
export const DEFAULT_NEWS_SOURCES_FOR_MONITORING = ['tuoitre.vn']

export const NEWS_SOURCE_META = {
  'baomoi.com': { label: 'Báo Mới', logo: 'BM', color: 'from-sky-500 to-blue-600' },
  'cafef.vn': { label: 'CafeF', logo: 'CF', color: 'from-amber-500 to-orange-600' },
  'dantri.com.vn': { label: 'Dân Trí', logo: 'DT', color: 'from-emerald-500 to-teal-600' },
  'doisongphapluat.com': { label: 'ĐSPL', logo: 'PL', color: 'from-violet-500 to-purple-600' },
  'laodong.vn': { label: 'Lao Động', logo: 'LD', color: 'from-rose-500 to-red-600' },
  'nhandan.vn': { label: 'Nhân Dân', logo: 'ND', color: 'from-red-600 to-rose-700' },
  'thanhnien.vn': { label: 'Thanh Niên', logo: 'TN', color: 'from-indigo-500 to-blue-700' },
  'tienphong.vn': { label: 'Tiền Phong', logo: 'TP', color: 'from-fuchsia-500 to-pink-600' },
  'tuoitre.vn': { label: 'Tuổi Trẻ', logo: 'TT', color: 'from-blue-500 to-cyan-600' },
  'vietnamnet.vn': { label: 'VietnamNet', logo: 'VN', color: 'from-lime-600 to-green-700' },
  'vnexpress.net': { label: 'VnExpress', logo: 'VE', color: 'from-slate-600 to-slate-800' },
  'vov.vn': { label: 'VOV', logo: 'VV', color: 'from-cyan-600 to-blue-800' },
  'vtv.vn': { label: 'VTV', logo: 'TV', color: 'from-blue-700 to-indigo-800' },
  'zingnews.vn': { label: 'Zing', logo: 'ZN', color: 'from-yellow-500 to-amber-600' },
}

export function sortNewsHostsSelected(hosts) {
  const order = new Map(NEWS_MONITOR_HOSTS.map((h, i) => [h, i]))
  return [...hosts].sort((a, b) => (order.get(a) ?? 99) - (order.get(b) ?? 99))
}
