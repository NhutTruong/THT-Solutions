import { useState, useEffect, useCallback, useRef } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { useAuth } from '../hooks/useAuth'
import { useCommandCenter } from '../contexts/CommandCenterContext'
import {
  LayoutDashboard, Tags, BarChart2, Clock,
  BellRing, FileText, LogOut, Menu, X, Activity, ChevronRight,
  Zap, Sparkles, Bell, Check, AlertTriangle, Info, CheckCircle, Radar, Newspaper, Bot,
  Search,
  Hash,
  ListVideo,
} from 'lucide-react'
import { getUnreadNotificationCount, getNotifications, markNotificationRead, markAllNotificationsRead } from '../services/api'
import FloatingChatWidget from './FloatingChatWidget'

const SEVERITY_CONFIG = {
  critical: { bg: 'bg-red-50', border: 'border-red-200', text: 'text-red-700', icon: AlertTriangle, dot: 'bg-red-500' },
  high: { bg: 'bg-orange-50', border: 'border-orange-200', text: 'text-orange-700', icon: AlertTriangle, dot: 'bg-orange-500' },
  warning: { bg: 'bg-amber-50', border: 'border-amber-200', text: 'text-amber-700', icon: Info, dot: 'bg-amber-500' },
  info: { bg: 'bg-blue-50', border: 'border-blue-200', text: 'text-blue-700', icon: Info, dot: 'bg-blue-500' },
}

export default function Layout({ children }) {
  const location = useLocation()
  const { user, logout } = useAuth()
  const { buildUrl } = useCommandCenter()
  const [sidebarOpen, setSidebarOpen] = useState(true)
  const [autoPilotPulse, setAutoPilotPulse] = useState(true)
  const [unreadCount, setUnreadCount] = useState(0)
  const [notifications, setNotifications] = useState([])
  const [showNotifPanel, setShowNotifPanel] = useState(false)
  const [chatWidgetOpen, setChatWidgetOpen] = useState(false)
  const [globalQuery, setGlobalQuery] = useState('')
  const notifRef = useRef(null)

  useEffect(() => {
    const interval = setInterval(() => setAutoPilotPulse(prev => !prev), 2000)
    return () => clearInterval(interval)
  }, [])

  const fetchUnread = useCallback(async () => {
    try {
      const data = await getUnreadNotificationCount()
      setUnreadCount(data.count || 0)
    } catch { /* silent */ }
  }, [])

  useEffect(() => {
    fetchUnread()
    const interval = setInterval(fetchUnread, 30000)
    return () => clearInterval(interval)
  }, [fetchUnread])

  useEffect(() => {
    const handleClickOutside = (e) => {
      if (notifRef.current && !notifRef.current.contains(e.target)) {
        setShowNotifPanel(false)
      }
    }
    document.addEventListener('mousedown', handleClickOutside)
    return () => document.removeEventListener('mousedown', handleClickOutside)
  }, [])

  const handleOpenNotifs = async () => {
    setShowNotifPanel(prev => !prev)
    if (!showNotifPanel) {
      try {
        const data = await getNotifications({ limit: 15 })
        setNotifications(data || [])
      } catch { /* silent */ }
    }
  }

  const handleMarkRead = async (id) => {
    try {
      await markNotificationRead(id)
      setNotifications(prev => prev.map(n => n.id === id ? { ...n, is_read: true } : n))
      setUnreadCount(prev => Math.max(0, prev - 1))
    } catch { /* silent */ }
  }

  const handleMarkAllRead = async () => {
    try {
      await markAllNotificationsRead()
      setNotifications(prev => prev.map(n => ({ ...n, is_read: true })))
      setUnreadCount(0)
    } catch { /* silent */ }
  }

  const isActive = (path) => location.pathname === path || location.pathname.startsWith(path + '/')

  const navSections = [
    {
      title: 'Trung tâm điều hành',
      items: [
        { to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
        { to: '/digest', label: 'Brief hằng ngày', icon: Sparkles },
        { to: '/alerts', label: 'Cảnh báo nóng', icon: BellRing },
      ],
    },
    {
      title: 'Theo dõi & thu thập',
      items: [
        { to: '/monitor', label: 'Mạng xã hội', icon: Radar },
        { to: '/listen-youtube', label: 'YouTube', icon: ListVideo },
        { to: '/news-monitor', label: 'Báo điện tử', icon: Newspaper },
        { to: '/crawl', label: 'Giám sát từ khóa', icon: Hash },
        { to: '/url-analyzer', label: 'Phân tích URL', icon: Zap },
      ],
    },
    {
      title: 'Phân tích dữ liệu',
      items: [
        { to: '/topics', label: 'Chủ đề & phân tích từ khóa', icon: Tags },
        { to: '/analyze', label: 'Phân tích văn bản', icon: BarChart2 },
        { to: '/rag-chat', label: 'Hỏi AI', icon: Bot, action: 'chat' },
      ],
    },
    {
      title: 'Hành động & báo cáo',
      items: [
        { to: '/reports', label: 'Báo cáo điều hành', icon: FileText },
        { to: '/history', label: 'Lịch sử hoạt động', icon: Clock },
      ],
    },
  ]
  const quickMatches = navSections
    .flatMap(section => section.items.map(item => ({ ...item, section: section.title })))
    .filter(item => item.action !== 'chat')
    .filter(item => {
      const q = globalQuery.trim().toLowerCase()
      if (!q) return false
      return `${item.label} ${item.section}`.toLowerCase().includes(q)
    })
    .slice(0, 5)

  return (
    <div className="flex h-screen bg-slate-50 font-sans overflow-hidden">
      {/* SIDEBAR */}
      <aside 
        className={`fixed inset-y-0 left-0 z-50 flex flex-col w-[260px] bg-slate-950 text-slate-300 transition-transform transform ${
          sidebarOpen ? 'translate-x-0' : '-translate-x-full'
        } lg:relative lg:translate-x-0`}
      >
        {/* Logo */}
        <div className="flex items-center justify-between h-[72px] px-5 border-b border-white/5">
          <Link to="/dashboard" className="flex items-center gap-3 group">
            <div className="relative flex items-center justify-center w-9 h-9 rounded-xl bg-gradient-to-br from-indigo-500 to-blue-600 shadow-lg shadow-indigo-500/20 group-hover:shadow-indigo-500/40 transition-shadow">
              <Activity className="w-5 h-5 text-white" />
            </div>
            <div className="flex flex-col">
              <span className="text-base font-bold text-white tracking-wide leading-tight">THT Solutions</span>
              <span className="text-[9px] font-medium text-indigo-400/80 uppercase tracking-[0.15em]">Giám sát dư luận</span>
            </div>
          </Link>
          <button className="lg:hidden text-slate-500 hover:text-white" onClick={() => setSidebarOpen(false)}>
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Auto Pilot */}
        <div className="px-4 pt-4 pb-3">
          <div className="flex items-center gap-3 bg-white/[0.04] rounded-xl px-3.5 py-2.5 border border-white/[0.06]">
            <div className="relative flex h-2.5 w-2.5">
              {autoPilotPulse && <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-60"></span>}
              <span className="relative inline-flex rounded-full h-2.5 w-2.5 bg-emerald-500 shadow-sm shadow-emerald-500/50"></span>
            </div>
            <div>
              <p className="text-[10px] font-bold text-emerald-400 uppercase tracking-widest leading-none">Đang giám sát</p>
              <p className="text-[9px] text-slate-500 mt-0.5">Đang giám sát liên tục</p>
            </div>
          </div>
        </div>

        {/* Navigation */}
        <div className="flex-1 overflow-y-auto py-2 scrollbar-thin scrollbar-thumb-slate-800 scrollbar-track-transparent">
          <nav className="px-3 space-y-5">
            {navSections.map((section) => (
              <div key={section.title} className="space-y-1">
                <p className="px-3 text-[10px] font-black uppercase tracking-[0.18em] text-slate-600">
                  {section.title}
                </p>
                {section.items.map((item) => {
                  const Icon = item.icon
                  const active = isActive(item.to)
                  if (item.action === 'chat') {
                    return (
                      <button
                        key={`${section.title}-${item.to}`}
                        type="button"
                        onClick={() => {
                          setChatWidgetOpen(true)
                          window.innerWidth < 1024 && setSidebarOpen(false)
                        }}
                        className={`group flex w-full items-center justify-between px-3 py-2.5 rounded-xl transition-all duration-200 ${
                          active || chatWidgetOpen
                            ? 'bg-indigo-500/10 text-indigo-400'
                            : 'text-slate-400 hover:bg-white/[0.04] hover:text-slate-200'
                        }`}
                      >
                        <div className="flex items-center gap-2.5">
                          <Icon className={`w-[18px] h-[18px] ${active || chatWidgetOpen ? 'text-indigo-400' : 'text-slate-500 group-hover:text-slate-400'}`} />
                          <span className="font-medium text-[13px]">{item.label}</span>
                        </div>
                        {(active || chatWidgetOpen) && <ChevronRight size={14} className="text-indigo-400/60" />}
                      </button>
                    )
                  }
                  return (
                    <Link
                      key={`${section.title}-${item.to}`}
                      to={item.to}
                      onClick={() => window.innerWidth < 1024 && setSidebarOpen(false)}
                      className={`group flex items-center justify-between px-3 py-2.5 rounded-xl transition-all duration-200 ${
                        active 
                          ? 'bg-indigo-500/10 text-indigo-400' 
                          : 'text-slate-400 hover:bg-white/[0.04] hover:text-slate-200'
                      }`}
                    >
                      <div className="flex items-center gap-2.5">
                        <Icon className={`w-[18px] h-[18px] ${active ? 'text-indigo-400' : 'text-slate-500 group-hover:text-slate-400'}`} />
                        <span className="font-medium text-[13px]">{item.label}</span>
                      </div>
                      {active && <ChevronRight size={14} className="text-indigo-400/60" />}
                    </Link>
                  )
                })}
              </div>
            ))}
          </nav>
        </div>

        {/* Notification Bell + User */}
        <div className="p-3 border-t border-white/5">
          {/* Notification Bell */}
          <div className="relative mb-2" ref={notifRef}>
            <button
              onClick={handleOpenNotifs}
              className="flex items-center w-full gap-2.5 px-3 py-2.5 text-xs font-medium text-slate-400 rounded-xl hover:bg-white/[0.06] hover:text-slate-200 transition-colors"
            >
              <div className="relative">
                <Bell className="w-4 h-4" />
                {unreadCount > 0 && (
                  <span className="absolute -top-1.5 -right-1.5 min-w-[16px] h-4 flex items-center justify-center px-1 text-[9px] font-bold text-white bg-red-500 rounded-full animate-pulse">
                    {unreadCount > 99 ? '99+' : unreadCount}
                  </span>
                )}
              </div>
              <span>Thông báo</span>
              {unreadCount > 0 && (
                <span className="ml-auto text-[10px] font-bold text-red-400">{unreadCount} mới</span>
              )}
            </button>

            {/* Notification Dropdown */}
            {showNotifPanel && (
              <div className="absolute bottom-full left-0 mb-2 w-[320px] max-h-[420px] bg-white rounded-2xl shadow-2xl border border-slate-200 overflow-hidden z-[100]">
                <div className="flex items-center justify-between px-4 py-3 border-b border-slate-100 bg-slate-50/80">
                  <h3 className="text-sm font-bold text-slate-800">Thông báo</h3>
                  {unreadCount > 0 && (
                    <button onClick={handleMarkAllRead} className="text-[11px] font-medium text-indigo-600 hover:text-indigo-800">
                      <Check size={12} className="inline mr-1" />Đọc tất cả
                    </button>
                  )}
                </div>
                <div className="overflow-y-auto max-h-[340px]">
                  {notifications.length === 0 ? (
                    <div className="flex flex-col items-center justify-center py-10 text-slate-400">
                      <CheckCircle size={28} className="mb-2 text-slate-300" />
                      <p className="text-xs">Không có thông báo</p>
                    </div>
                  ) : (
                    notifications.map((n) => {
                      const cfg = SEVERITY_CONFIG[n.severity] || SEVERITY_CONFIG.info
                      const SevIcon = cfg.icon
                      return (
                        <div
                          key={n.id}
                          onClick={() => !n.is_read && handleMarkRead(n.id)}
                          className={`flex gap-3 px-4 py-3 border-b border-slate-50 cursor-pointer transition-colors ${
                            n.is_read ? 'bg-white opacity-60' : 'bg-white hover:bg-slate-50'
                          }`}
                        >
                          <div className={`w-8 h-8 rounded-lg ${cfg.bg} ${cfg.border} border flex items-center justify-center shrink-0`}>
                            <SevIcon size={14} className={cfg.text} />
                          </div>
                          <div className="flex-1 min-w-0">
                            <div className="flex items-center gap-2">
                              <p className="text-xs font-semibold text-slate-800 truncate">{n.title}</p>
                              {!n.is_read && <span className={`w-2 h-2 rounded-full ${cfg.dot} shrink-0`} />}
                            </div>
                            <p className="text-[11px] text-slate-500 mt-0.5 line-clamp-2">{n.message}</p>
                            <p className="text-[10px] text-slate-400 mt-1">
                              {n.created_at ? new Date(n.created_at).toLocaleString('vi-VN') : ''}
                            </p>
                          </div>
                        </div>
                      )
                    })
                  )}
                </div>
                <Link
                  to={buildUrl('/alerts', { extra: { tab: 'notifications' } })}
                  onClick={() => setShowNotifPanel(false)}
                  className="block text-center py-2.5 text-xs font-semibold text-indigo-600 hover:bg-indigo-50 border-t border-slate-100 transition-colors"
                >
                  Xem tất cả thông báo
                </Link>
                <Link
                  to={buildUrl('/alerts')}
                  onClick={() => setShowNotifPanel(false)}
                  className="block text-center py-2 text-[11px] font-medium text-slate-500 hover:bg-slate-50 border-t border-slate-100 transition-colors"
                >
                  Mở trung tâm cảnh báo rủi ro
                </Link>
              </div>
            )}
          </div>

          {user && (
            <div className="flex items-center gap-2.5 px-3 py-2.5 mb-1.5 rounded-xl bg-white/[0.03] border border-white/[0.04]">
              <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-indigo-500 to-blue-500 flex items-center justify-center text-white font-bold text-xs shadow-sm">
                {user.email ? user.email.charAt(0).toUpperCase() : 'U'}
              </div>
              <div className="flex-1 min-w-0">
                <p className="text-xs font-semibold text-slate-200 truncate">{user.full_name || 'Admin'}</p>
                <p className="text-[10px] text-slate-500 truncate">{user.email}</p>
              </div>
            </div>
          )}
          <button
            onClick={logout}
            className="flex items-center w-full gap-2.5 px-3 py-2.5 text-xs font-medium text-slate-500 rounded-xl hover:bg-rose-500/10 hover:text-rose-400 transition-colors"
          >
            <LogOut className="w-4 h-4" />
            Đăng xuất
          </button>
        </div>
      </aside>

      {/* Overlay */}
      {sidebarOpen && (
        <div 
          className="fixed inset-0 bg-black/40 z-40 lg:hidden backdrop-blur-sm"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      {/* MAIN CONTENT */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Mobile Header */}
        <header className="lg:hidden flex items-center justify-between h-14 px-4 bg-white border-b border-slate-200 shadow-sm z-30">
          <button className="text-slate-600 hover:text-slate-900" onClick={() => setSidebarOpen(true)}>
            <Menu className="w-5 h-5" />
          </button>
          <div className="flex items-center gap-2">
            <div className="w-7 h-7 rounded-lg bg-gradient-to-br from-indigo-500 to-blue-600 flex items-center justify-center">
              <Activity className="w-3.5 h-3.5 text-white" />
            </div>
            <span className="font-bold text-sm text-slate-900">THT Solutions</span>
          </div>
          <button onClick={handleOpenNotifs} className="relative text-slate-600 hover:text-slate-900">
            <Bell className="w-5 h-5" />
            {unreadCount > 0 && (
              <span className="absolute -top-1 -right-1 min-w-[14px] h-3.5 flex items-center justify-center px-0.5 text-[8px] font-bold text-white bg-red-500 rounded-full">
                {unreadCount > 9 ? '9+' : unreadCount}
              </span>
            )}
          </button>
        </header>

        <header className="hidden lg:flex h-16 items-center justify-between gap-4 border-b border-slate-200 bg-white/80 px-7 backdrop-blur-xl">
          <div className="relative w-full max-w-xl">
            <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              value={globalQuery}
              onChange={(e) => setGlobalQuery(e.target.value)}
              placeholder="Tìm nhanh trang, nguồn, cảnh báo, báo cáo..."
              className="w-full rounded-2xl border border-slate-200 bg-slate-50 py-2.5 pl-10 pr-4 text-sm font-semibold text-slate-700 outline-none transition focus:border-indigo-300 focus:bg-white focus:ring-4 focus:ring-indigo-100"
            />
            {quickMatches.length > 0 && (
              <div className="absolute left-0 right-0 top-full z-50 mt-2 overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xl">
                {quickMatches.map((item) => {
                  const Icon = item.icon
                  return (
                    <Link
                      key={`search-${item.to}`}
                      to={item.to}
                      onClick={() => setGlobalQuery('')}
                      className="flex items-center gap-3 border-b border-slate-50 px-4 py-3 text-sm font-semibold text-slate-700 last:border-b-0 hover:bg-indigo-50 hover:text-indigo-700"
                    >
                      <Icon className="h-4 w-4 text-indigo-500" />
                      <span>{item.label}</span>
                      <span className="ml-auto text-[11px] font-bold text-slate-400">{item.section}</span>
                    </Link>
                  )
                })}
              </div>
            )}
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setChatWidgetOpen(true)}
              className="rounded-2xl bg-slate-950 px-4 py-2.5 text-sm font-bold text-white hover:bg-slate-800"
            >
              Hỏi AI
            </button>
            <Link to="/alerts" className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-sm font-bold text-rose-700 hover:bg-rose-100">
              Cảnh báo
            </Link>
          </div>
        </header>

        {/* Page Content */}
        <main className="flex-1 overflow-y-auto bg-slate-50 p-4 lg:p-7 relative scrollbar-thin scrollbar-thumb-slate-200 scrollbar-track-transparent">
          <div className="absolute top-0 right-0 w-[500px] h-[500px] bg-indigo-400/[0.03] rounded-full blur-3xl pointer-events-none" />
          <div className="absolute bottom-0 left-0 w-[400px] h-[400px] bg-blue-400/[0.03] rounded-full blur-3xl pointer-events-none" />
          
          <div className="relative z-10 w-full max-w-[min(1920px,100%)] mx-auto">
            {children}
          </div>
          <FloatingChatWidget open={chatWidgetOpen} onOpenChange={setChatWidgetOpen} />
        </main>
      </div>
    </div>
  )
}
