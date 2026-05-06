import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { getTopics, createTopic, updateTopic, deleteTopic, getApiErrorMessage, toggleTopicAutopilot } from '../services/api'
import { useCommandCenter } from '../contexts/CommandCenterContext'
import { PageHeader, JourneyLinks, EmptyState, SkeletonList } from '../components/product/ProductPrimitives'
import Modal from '../components/Modal'
import {
  BarChart3, FileText, LineChart, Plus, Tags, Trash2, Pencil,
  PlayCircle, PauseCircle,
} from 'lucide-react'

function TopicMetric({ label, value, compact = false }) {
  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
      <p className="text-[11px] font-black uppercase tracking-wide text-slate-400">{label}</p>
      <p className={`mt-1 font-black text-slate-900 ${compact ? 'truncate text-base' : 'text-2xl'}`}>{value}</p>
    </div>
  )
}

const EMPTY_FORM = {
  name: '',
  main_keyword: '',
  related_keywords: '',
  exclude_keywords: '',
  category: '',
  description: '',
}

export default function Topics() {
  const [topics, setTopics] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [showModal, setShowModal] = useState(false)
  const [editingTopic, setEditingTopic] = useState(null)
  const [formData, setFormData] = useState(EMPTY_FORM)
  const { buildUrl, setTopicId } = useCommandCenter()

  const loadTopics = async () => {
    try {
      setError('')
      const data = await getTopics()
      setTopics(data || [])
    } catch (err) {
      setError(getApiErrorMessage(err, 'Có lỗi xảy ra khi tải chủ đề.'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { loadTopics() }, [])

  const resetForm = () => setFormData(EMPTY_FORM)

  const openCreate = () => {
    resetForm()
    setEditingTopic(null)
    setShowModal(true)
  }

  const handleEdit = (topic) => {
    setEditingTopic(topic)
    setFormData({
      name: topic.name || '',
      main_keyword: topic.main_keyword || '',
      related_keywords: (topic.related_keywords || []).join(', '),
      exclude_keywords: (topic.exclude_keywords || []).join(', '),
      category: topic.category || '',
      description: topic.description || '',
    })
    setShowModal(true)
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    try {
      setNotice('')
      const topicData = {
        ...formData,
        related_keywords: formData.related_keywords ? formData.related_keywords.split(',').map(k => k.trim()).filter(Boolean) : [],
        exclude_keywords: formData.exclude_keywords ? formData.exclude_keywords.split(',').map(k => k.trim()).filter(Boolean) : [],
      }
      if (editingTopic) {
        await updateTopic(editingTopic.id, topicData)
        setNotice('Cập nhật chủ đề thành công.')
      } else {
        await createTopic(topicData)
        setNotice('Tạo chủ đề thành công.')
      }
      setShowModal(false)
      setEditingTopic(null)
      resetForm()
      loadTopics()
    } catch (err) {
      setError(err.response?.data?.detail || 'Có lỗi xảy ra khi lưu chủ đề.')
    }
  }

  const handleDelete = async (topicId) => {
    if (!window.confirm('Bạn có chắc muốn xóa chủ đề này?')) return
    try {
      await deleteTopic(topicId)
      setNotice('Xóa chủ đề thành công.')
      loadTopics()
    } catch (err) {
      setError(err.response?.data?.detail || 'Có lỗi xảy ra khi xóa chủ đề.')
    }
  }

  if (loading) {
    return (
      <div className="space-y-4 animate-fade-in">
        <div className="h-32 animate-pulse rounded-3xl bg-slate-200/80" />
        <SkeletonList count={4} />
      </div>
    )
  }

  const totalArticles = topics.reduce((sum, t) => sum + Number(t.news_count || 0), 0)
  const activeTopics = topics.filter(t => t.is_active !== false).length
  const autopilotOn = topics.filter(t => t.auto_monitor_enabled).length
  const topTopic = [...topics].sort((a, b) => Number(b.news_count || 0) - Number(a.news_count || 0))[0]

  const handleToggleAutopilot = async (topicId, e) => {
    e?.preventDefault?.()
    e?.stopPropagation?.()
    try {
      setError('')
      await toggleTopicAutopilot(topicId)
      setNotice('Đã cập nhật chế độ crawl tự động cho chủ đề.')
      loadTopics()
    } catch (err) {
      setError(getApiErrorMessage(err, 'Không đổi được auto-pilot.'))
    }
  }

  return (
    <div className="space-y-6 animate-fade-in">
      <PageHeader
        eyebrow={(
          <span className="inline-flex items-center gap-2">
            <Tags size={14} className="text-indigo-500" />
            Chủ đề & dư luận
          </span>
        )}
        title="Chủ đề & xu hướng dư luận"
        description="Quản lý các topic theo thương hiệu, chiến dịch hoặc đối thủ; mở feed, timeline và báo cáo để ra quyết định nhanh hơn. Crawl định kỳ (auto-pilot) bật trên từng chủ đề tại đây hoặc trang Crawl."
        actions={(
          <button
            type="button"
            onClick={openCreate}
            className="inline-flex items-center gap-2 rounded-2xl bg-indigo-600 px-5 py-3 text-sm font-bold text-white shadow-lg shadow-indigo-200 hover:bg-indigo-700"
          >
            <Plus size={16} /> Tạo chủ đề mới
          </button>
        )}
      >
        <JourneyLinks
          items={[
            { to: buildUrl('/crawl'), label: 'Crawl &amp; auto-pilot' },
            { to: buildUrl('/news-monitor'), label: 'Giám sát báo điện tử' },
            { to: buildUrl('/digest'), label: 'Brief hằng ngày' },
            { to: buildUrl('/alerts'), label: 'Cảnh báo' },
          ]}
        />
      </PageHeader>

      <div className="grid gap-4 md:grid-cols-5">
        <TopicMetric label="Tổng chủ đề" value={topics.length} />
        <TopicMetric label="Đang hoạt động" value={activeTopics} />
        <TopicMetric label="Auto-pilot bật" value={autopilotOn} />
        <TopicMetric label="Bài đã lưu" value={totalArticles} />
        <TopicMetric label="Nhiều dữ liệu nhất" value={topTopic?.name || 'Chưa có'} compact />
      </div>

      {notice && <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2 text-sm font-semibold text-emerald-700">{notice}</div>}
      {error && <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-2 text-sm font-semibold text-rose-700">{error}</div>}

      {topics.length === 0 ? (
        <EmptyState
          title="Chưa có chủ đề nào"
          description="Tạo chủ đề để thu thập bài, bình luận, sentiment và rủi ro theo từng hướng dư luận cần theo dõi."
          action={
            <button onClick={openCreate} className="btn btn-primary" type="button">Tạo chủ đề đầu tiên</button>
          }
        />
      ) : (
        <div className="grid gap-5 md:grid-cols-2 xl:grid-cols-3">
          {topics.map((topic) => {
            const related = Array.isArray(topic.related_keywords) ? topic.related_keywords : []
            return (
              <article key={topic.id} className="rounded-3xl border border-slate-200 bg-white p-5 shadow-sm transition hover:-translate-y-0.5 hover:shadow-md">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <p className="text-[11px] font-black uppercase tracking-wide text-indigo-500">{topic.category || 'Topic'}</p>
                    <h3 className="mt-1 text-lg font-black text-slate-950">{topic.name}</h3>
                    <p className="mt-1 line-clamp-2 text-sm leading-6 text-slate-500">
                      {topic.description || 'Chưa có mô tả. Hãy thêm mô tả để team hiểu phạm vi theo dõi.'}
                    </p>
                  </div>
                <div className="flex shrink-0 flex-col items-end gap-1">
                  <span
                    className={`rounded-full border px-2.5 py-1 text-[10px] font-black uppercase ${
                      topic.auto_monitor_enabled
                        ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                        : 'border-amber-200 bg-amber-50 text-amber-800'
                    }`}
                  >
                    {topic.auto_monitor_enabled ? 'Auto-pilot' : 'Thủ công'}
                  </span>
                  <span className="rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-[10px] font-black uppercase text-emerald-700">
                    {topic.is_active === false ? 'Tạm dừng' : 'Đang theo dõi'}
                  </span>
                </div>
                </div>

                <div className="mt-4 grid grid-cols-2 gap-3">
                  <div className="rounded-2xl bg-slate-50 p-3">
                    <p className="text-[11px] font-bold uppercase text-slate-400">Từ khóa chính</p>
                    <p className="mt-1 text-sm font-black text-slate-900">{topic.main_keyword || 'Chưa đặt'}</p>
                  </div>
                  <div className="rounded-2xl bg-indigo-50 p-3">
                    <p className="text-[11px] font-bold uppercase text-indigo-400">Bài đã lưu</p>
                    <p className="mt-1 text-sm font-black text-indigo-800">{topic.news_count || 0}</p>
                  </div>
                </div>

                <div className="mt-4 flex flex-wrap gap-1.5">
                  {related.slice(0, 6).map((kw) => (
                    <span key={kw} className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-semibold text-slate-600">#{kw}</span>
                  ))}
                  {related.length === 0 && <span className="text-xs font-semibold text-slate-400">Chưa có từ khóa liên quan</span>}
                </div>

                <div className="mt-5 grid grid-cols-2 gap-2">
                  <Link
                    to={buildUrl(`/topics/${topic.id}/news`, { topicId: topic.id })}
                    onClick={() => setTopicId(topic.id)}
                    className="inline-flex items-center justify-center gap-1 rounded-xl bg-indigo-600 px-3 py-2 text-xs font-bold text-white hover:bg-indigo-700"
                  >
                    <FileText size={13} /> Feed bài viết
                  </Link>
                  <Link
                    to={buildUrl(`/topics/${topic.id}/timeline`, { topicId: topic.id })}
                    onClick={() => setTopicId(topic.id)}
                    className="inline-flex items-center justify-center gap-1 rounded-xl border border-slate-200 px-3 py-2 text-xs font-bold text-slate-700 hover:bg-slate-50"
                  >
                    <LineChart size={13} /> Timeline
                  </Link>
                  <Link
                    to={buildUrl('/reports', { topicId: topic.id })}
                    className="inline-flex items-center justify-center gap-1 rounded-xl border border-indigo-200 bg-indigo-50 px-3 py-2 text-xs font-bold text-indigo-700 hover:bg-indigo-100"
                  >
                    <BarChart3 size={13} /> Báo cáo
                  </Link>
                  <button
                    type="button"
                    onClick={(e) => handleToggleAutopilot(topic.id, e)}
                    className="col-span-2 inline-flex items-center justify-center gap-2 rounded-xl border border-indigo-200 bg-indigo-50 px-3 py-2 text-xs font-black text-indigo-800 hover:bg-indigo-100"
                  >
                    {topic.auto_monitor_enabled ? <PauseCircle size={14} /> : <PlayCircle size={14} />}
                    {topic.auto_monitor_enabled ? 'Tạm dừng crawl tự động' : 'Bật crawl tự động'}
                  </button>
                  <div className="col-span-2 flex gap-2">
                    <button onClick={() => handleEdit(topic)} className="flex-1 rounded-xl border border-slate-200 px-3 py-2 text-xs font-bold text-slate-600 hover:bg-slate-50">
                      <Pencil size={13} className="inline" /> Sửa
                    </button>
                    <button onClick={() => handleDelete(topic.id)} className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-bold text-rose-700 hover:bg-rose-100">
                      <Trash2 size={13} />
                    </button>
                  </div>
                </div>
              </article>
            )
          })}
        </div>
      )}

      <Modal
        isOpen={showModal}
        onClose={() => {
          setShowModal(false)
          setEditingTopic(null)
          resetForm()
        }}
        title={editingTopic ? 'Chỉnh sửa chủ đề' : 'Tạo chủ đề mới'}
      >
        <form onSubmit={handleSubmit} className="space-y-4">
          <TopicInput label="Tên chủ đề *" value={formData.name} onChange={(value) => setFormData({ ...formData, name: value })} required />
          <TopicInput label="Từ khóa chính *" value={formData.main_keyword} onChange={(value) => setFormData({ ...formData, main_keyword: value })} required />
          <TopicInput label="Từ khóa liên quan" value={formData.related_keywords} onChange={(value) => setFormData({ ...formData, related_keywords: value })} placeholder="VD: sản phẩm A, CEO, thương hiệu" />
          <TopicInput label="Từ khóa loại trừ" value={formData.exclude_keywords} onChange={(value) => setFormData({ ...formData, exclude_keywords: value })} placeholder="VD: tuyển dụng, nội bộ" />
          <TopicInput label="Nhóm / danh mục" value={formData.category} onChange={(value) => setFormData({ ...formData, category: value })} placeholder="Brand, competitor, campaign..." />
          <div>
            <label className="mb-1 block text-sm font-medium text-gray-700">Mô tả</label>
            <textarea
              value={formData.description}
              onChange={(e) => setFormData({ ...formData, description: e.target.value })}
              rows={3}
              className="w-full rounded-lg border border-gray-300 px-4 py-2 focus:ring-2 focus:ring-primary-500"
            />
          </div>
          <div className="flex justify-end gap-3 pt-2">
            <button type="button" onClick={() => setShowModal(false)} className="btn btn-secondary">Hủy</button>
            <button type="submit" className="btn btn-primary">{editingTopic ? 'Cập nhật' : 'Tạo chủ đề'}</button>
          </div>
        </form>
      </Modal>
    </div>
  )
}

function TopicInput({ label, value, onChange, placeholder = '', required = false }) {
  return (
    <div>
      <label className="mb-1 block text-sm font-medium text-gray-700">{label}</label>
      <input
        type="text"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        required={required}
        className="w-full rounded-lg border border-gray-300 px-4 py-2 focus:ring-2 focus:ring-primary-500"
      />
    </div>
  )
}
