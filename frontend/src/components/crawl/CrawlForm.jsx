import { Globe, Users, Play, Tv, Newspaper, Loader2, Zap, Settings2, MessageSquare } from 'lucide-react'
import {
  NEWS_MONITOR_HOSTS,
  NEWS_SOURCE_META,
  DEFAULT_NEWS_SOURCES_FOR_MONITORING,
  sortNewsHostsSelected,
} from '../../constants/monitoringNewsSources'
import NewsSourceCombobox from '../common/NewsSourceCombobox'

const PLATFORMS = [
  { id: 'news', label: 'Báo chí', icon: Newspaper, desc: 'Crawl đa nguồn báo trong allowlist (RSS VN + host được phép)', reliable: true },
  { id: 'youtube', label: 'YouTube', icon: Play, desc: 'Giám sát kênh (API): dùng trang « YouTube » (/listen-youtube); tại đây chỉ thử tìm video public theo keyword nếu bật.', reliable: true },
  { id: 'facebook', label: 'Facebook', icon: Users, desc: 'Tìm kiếm bài viết công khai (giới hạn)', reliable: false },
  { id: 'tiktok', label: 'TikTok', icon: Tv, desc: 'Video & comment (giới hạn)', reliable: false },
]

export default function CrawlForm({
  monitoringForm,
  setMonitoringForm,
  crawlStatus,
  onSetupMonitoring,
}) {
  const togglePlatform = (platform) => {
    const exists = monitoringForm.platforms.includes(platform)
    const next = exists
      ? monitoringForm.platforms.filter((p) => p !== platform)
      : [...monitoringForm.platforms, platform]
    setMonitoringForm({ ...monitoringForm, platforms: next })
  }

  const isRunning = crawlStatus === 'running'
  const newsSelected = monitoringForm.platforms.includes('news')
  const newsSourceOptions = NEWS_MONITOR_HOSTS.map((h) => {
    const row = NEWS_SOURCE_META[h] || { label: h, logo: h.slice(0, 2).toUpperCase(), color: 'from-slate-400 to-slate-600' }
    return { value: h, label: row.label, logo: row.logo, color: row.color, domain: h }
  })

  return (
    <div className="relative overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
      {isRunning && (
        <div className="absolute top-0 left-0 right-0 h-1 bg-slate-100 overflow-hidden z-20">
          <div className="h-full bg-gradient-to-r from-indigo-500 via-blue-500 to-indigo-500 animate-[shimmer_1.5s_ease-in-out_infinite]" 
               style={{ width: '40%', animation: 'shimmer 1.5s ease-in-out infinite' }} />
        </div>
      )}
      
      <div className="p-6 border-b border-slate-100 bg-gradient-to-r from-slate-50 to-white">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-indigo-500 to-blue-600 flex items-center justify-center shadow-lg shadow-indigo-200">
              <Globe className="w-5 h-5 text-white" />
            </div>
            <div>
              <h3 className="text-lg font-bold text-slate-900">Thiết lập Giám sát Tự động</h3>
              <p className="text-xs text-slate-500">Nhập chủ đề, chọn nền tảng — hệ thống tự động crawl, phân tích sentiment & cảnh báo</p>
            </div>
          </div>
          <div className={`flex items-center gap-2 px-3 py-1.5 rounded-full text-xs font-semibold transition-all ${
            isRunning ? 'bg-indigo-50 text-indigo-700 animate-pulse-soft' :
            crawlStatus === 'success' ? 'bg-emerald-50 text-emerald-700' :
            crawlStatus === 'error' ? 'bg-rose-50 text-rose-700' :
            'bg-slate-100 text-slate-500'
          }`}>
            {isRunning && <Loader2 size={12} className="animate-spin" />}
            {isRunning ? 'Đang xử lý...' : crawlStatus === 'success' ? 'Hoàn tất' : crawlStatus === 'error' ? 'Lỗi' : 'Sẵn sàng'}
          </div>
        </div>
      </div>

      <form className="p-6 space-y-5" onSubmit={onSetupMonitoring}>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div>
            <label className="block text-xs font-semibold text-slate-600 uppercase tracking-wider mb-1.5">Tên chủ đề</label>
            <input
              type="text"
              value={monitoringForm.topic_name}
              onChange={(e) => setMonitoringForm({ ...monitoringForm, topic_name: e.target.value })}
              className="w-full rounded-xl border border-slate-200 px-4 py-2.5 text-sm focus:ring-2 focus:ring-indigo-300 focus:border-indigo-400 transition-all bg-slate-50/50"
              placeholder="VD: iPhone 16, Vinfast VF8, Samsung Galaxy..."
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-600 uppercase tracking-wider mb-1.5">Chu kỳ Auto-crawl</label>
            <div className="relative">
              <Settings2 size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
              <select
                value={monitoringForm.auto_monitor_interval_minutes}
                onChange={(e) => setMonitoringForm({ ...monitoringForm, auto_monitor_interval_minutes: Number(e.target.value) })}
                className="w-full rounded-xl border border-slate-200 pl-9 pr-4 py-2.5 text-sm focus:ring-2 focus:ring-indigo-300 focus:border-indigo-400 transition-all bg-slate-50/50 appearance-none"
              >
                <option value={1}>Mỗi 1 phút</option>
                <option value={2}>Mỗi 2 phút</option>
                <option value={3}>Mỗi 3 phút</option>
                <option value={5}>Mỗi 5 phút</option>
                <option value={10}>Mỗi 10 phút</option>
                <option value={15}>Mỗi 15 phút</option>
                <option value={20}>Mỗi 20 phút</option>
                <option value={30}>Mỗi 30 phút</option>
              </select>
            </div>
            <p className="mt-1.5 text-[11px] text-slate-400">Lần đầu thiết lập có thể mất 1–3 phút (crawl báo + bình luận). Chu kỳ 2–3 phút phù hợp theo dõi nóng.</p>
          </div>
        </div>

        <div>
          <label className="block text-xs font-semibold text-slate-600 uppercase tracking-wider mb-1.5">Mô tả chủ đề quan tâm</label>
          <textarea
            rows={3}
            value={monitoringForm.topic_query}
            onChange={(e) => setMonitoringForm({ ...monitoringForm, topic_query: e.target.value })}
            className="w-full rounded-xl border border-slate-200 px-4 py-3 text-sm focus:ring-2 focus:ring-indigo-300 focus:border-indigo-400 transition-all bg-slate-50/50 resize-none"
            placeholder="VD: Theo dõi dư luận về iPhone 16 Pro Max, quan tâm giá bán, lỗi thường gặp, so sánh với Samsung Galaxy S24..."
          />
        </div>

        <div>
          <label className="block text-xs font-semibold text-slate-600 uppercase tracking-wider mb-2.5">Nền tảng Giám sát</label>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            {PLATFORMS.map((platform) => {
              const Icon = platform.icon
              const selected = monitoringForm.platforms.includes(platform.id)
              return (
                <button
                  key={platform.id}
                  type="button"
                  onClick={() => togglePlatform(platform.id)}
                  className={`relative flex flex-col items-center gap-2 p-4 rounded-xl border-2 transition-all duration-200 ${
                    selected
                      ? 'border-indigo-400 bg-indigo-50/80 shadow-sm shadow-indigo-100'
                      : 'border-slate-200 bg-white hover:border-slate-300 hover:bg-slate-50'
                  }`}
                >
                  {selected && (
                    <div className="absolute top-2 right-2 w-4 h-4 rounded-full bg-indigo-500 flex items-center justify-center">
                      <svg width="8" height="8" viewBox="0 0 8 8" fill="none"><path d="M1 4L3 6L7 2" stroke="white" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/></svg>
                    </div>
                  )}
                  {platform.reliable && (
                    <div className="absolute top-2 left-2">
                      <span className="px-1.5 py-0.5 rounded text-[8px] font-bold bg-emerald-100 text-emerald-700 uppercase tracking-wider">API</span>
                    </div>
                  )}
                  <Icon size={22} className={selected ? 'text-indigo-600' : 'text-slate-400'} />
                  <span className={`text-sm font-semibold ${selected ? 'text-indigo-700' : 'text-slate-600'}`}>{platform.label}</span>
                  <span className="text-[10px] text-slate-400 text-center leading-tight">{platform.desc}</span>
                </button>
              )
            })}
          </div>
        </div>

        {newsSelected && (
          <div>
            <label className="block text-xs font-semibold text-slate-600 uppercase tracking-wider mb-2">Nguồn báo (mặc định Tuổi Trẻ — bật thêm nguồn khác nếu cần)</label>
            <NewsSourceCombobox
              options={newsSourceOptions}
              selectedValues={sortNewsHostsSelected(
                monitoringForm.news_sources?.length
                  ? monitoringForm.news_sources
                  : [...DEFAULT_NEWS_SOURCES_FOR_MONITORING],
              )}
              onChange={(next) => setMonitoringForm({ ...monitoringForm, news_sources: sortNewsHostsSelected(next) })}
              placeholder="Tất cả nguồn"
              multi
              minSelected={1}
              storageKey="crawl_form_selected_sources_v1"
            />
          </div>
        )}

        <div className="flex items-center justify-between pt-2">
          <label className="inline-flex items-center gap-2.5 cursor-pointer group">
            <div className="relative">
              <input
                type="checkbox"
                checked={monitoringForm.crawl_comments}
                onChange={(e) => setMonitoringForm({ ...monitoringForm, crawl_comments: e.target.checked })}
                className="sr-only peer"
              />
              <div className="w-9 h-5 bg-slate-200 peer-focus:ring-2 peer-focus:ring-indigo-300 rounded-full peer peer-checked:after:translate-x-full peer-checked:bg-indigo-500 after:content-[''] after:absolute after:top-0.5 after:left-[2px] after:bg-white after:rounded-full after:h-4 after:w-4 after:transition-all after:shadow-sm" />
            </div>
            <div className="flex items-center gap-1.5">
              <MessageSquare size={14} className="text-slate-400" />
              <span className="text-sm text-slate-700 font-medium">Thu thập bình luận</span>
            </div>
          </label>

          <button
            type="submit"
            disabled={isRunning}
            className={`flex items-center gap-2 px-6 py-2.5 rounded-xl font-semibold text-sm transition-all duration-200 shadow-md ${
              isRunning
                ? 'bg-slate-300 text-slate-500 cursor-not-allowed'
                : 'bg-gradient-to-r from-indigo-600 to-blue-600 text-white hover:shadow-lg hover:shadow-indigo-200 hover:-translate-y-0.5 active:translate-y-0'
            }`}
          >
            {isRunning ? (
              <><Loader2 size={16} className="animate-spin" /> Đang thiết lập...</>
            ) : (
              <><Zap size={16} /> Bắt đầu Giám sát</>
            )}
          </button>
        </div>
      </form>
    </div>
  )
}
