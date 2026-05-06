import React from 'react'

export default class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props)
    this.state = { hasError: false, message: '' }
  }

  static getDerivedStateFromError(error) {
    return { hasError: true, message: error?.message || 'Lỗi không xác định' }
  }

  componentDidCatch(error, errorInfo) {
    console.error('UI runtime error:', error, errorInfo)
  }

  handleReload = () => {
    window.location.reload()
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="min-h-screen flex items-center justify-center bg-slate-100 p-4">
          <div className="max-w-xl w-full bg-white rounded-2xl border border-slate-200 shadow-sm p-6 text-center">
            <h2 className="text-lg font-bold text-slate-800 mb-2">Ứng dụng gặp lỗi hiển thị</h2>
            <p className="text-sm text-slate-600 mb-4">
              Đã chặn lỗi runtime để tránh màn hình trắng.
            </p>
            <p className="text-xs text-slate-500 mb-5 break-all">{this.state.message}</p>
            <button
              type="button"
              onClick={this.handleReload}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-indigo-600 text-white text-sm font-medium hover:bg-indigo-700"
            >
              Tải lại trang
            </button>
          </div>
        </div>
      )
    }

    return this.props.children
  }
}
