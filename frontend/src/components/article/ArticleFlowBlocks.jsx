import { Fragment } from 'react'
import { isFinanceSidebarTeaser } from '../../utils/urlAnalyzerView'

/** Đoạn ngắn, không kết bằng dấu câu dài — thường là tiểu mục báo. */
function isLikelyNewsSubhead(p, index) {
  if (index === 0) return false
  const s = p.trim()
  if (s.length < 12 || s.length > 130) return false
  if (/[.!?…]["']?\s*$/.test(s)) return false
  if ((s.match(/,/g) || []).length >= 3) return false
  return true
}

/**
 * Luồng đọc bài từ API (article_flow) — cùng cấu trúc với trang phân tích URL.
 */
export default function ArticleFlowBlocks({ blocks, onImageClick }) {
  if (!Array.isArray(blocks) || !blocks.length) return null

  const open = (url) => {
    if (onImageClick && url) onImageClick(url)
  }

  return (
    <div className="mx-auto mt-6 max-w-[42rem] space-y-7 text-[1.06rem] leading-[1.7] tracking-normal text-slate-800 antialiased sm:text-[1.08rem] sm:leading-[1.72]">
      {blocks.map((bl, idx) => {
        if (bl.type === 'heading' && bl.text) {
          return (
            <h3
              key={`flow-h-${idx}`}
              className="scroll-mt-24 pt-2 font-sans text-[1.15rem] font-extrabold leading-snug tracking-normal text-slate-950 sm:text-[1.25rem]"
            >
              {bl.text}
            </h3>
          )
        }
        if (bl.type === 'image' && bl.url) {
          return (
            <figure
              key={`flow-img-${idx}`}
              className="overflow-hidden rounded-xl border border-slate-200/80 bg-slate-50/40 shadow-sm"
            >
              <button
                type="button"
                onClick={() => open(bl.url)}
                className="block w-full text-left"
                aria-label="Ảnh trong bài — xem lớn"
              >
                <img
                  src={bl.url}
                  alt=""
                  className="max-h-[min(520px,65vh)] w-full object-cover sm:max-h-[min(480px,60vh)]"
                  loading="lazy"
                />
              </button>
              {bl.caption ? (
                <figcaption className="border-t border-slate-100 px-1 py-3 text-left text-[13px] italic leading-relaxed text-slate-500 sm:px-2">
                  {bl.caption}
                </figcaption>
              ) : null}
            </figure>
          )
        }
        if (bl.type === 'video' && bl.url) {
          const ek = bl.embed_kind || 'iframe'
          return (
            <figure
              key={`flow-v-${idx}`}
              className="overflow-hidden rounded-xl border border-slate-200/80 bg-slate-950 shadow-sm"
            >
              <div className="aspect-video w-full bg-black">
                {ek === 'html5' ? (
                  <video controls className="h-full w-full object-contain" src={bl.url} preload="metadata" />
                ) : (
                  <iframe
                    src={bl.url}
                    title="Video hoặc nội dung nhúng trong bài"
                    className="h-full w-full border-0"
                    allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share"
                    allowFullScreen
                    loading="lazy"
                    referrerPolicy="no-referrer-when-downgrade"
                  />
                )}
              </div>
              {bl.caption ? (
                <figcaption className="border-t border-slate-700 bg-slate-900 px-1 py-3 text-left text-[13px] italic leading-relaxed text-slate-400 sm:px-2">
                  {bl.caption}
                </figcaption>
              ) : null}
            </figure>
          )
        }
        if (bl.type === 'paragraph' && bl.text) {
          const isLoginChunk =
            bl.variant !== 'sapo' &&
            bl.text.length < 220 &&
            /\b(?:đăng\s+nhập|tài\s+khoản|gửi\s+bình\s+luận|hãy\s+đăng)\b/i.test(bl.text)
          if (isLoginChunk) return null
          if (
            bl.variant !== 'sapo' &&
            bl.variant !== 'quote' &&
            bl.variant !== 'meta_links' &&
            isFinanceSidebarTeaser(bl.text)
          ) {
            return null
          }
          if (bl.variant === 'meta_links') {
            const links = Array.isArray(bl.links) ? bl.links : []
            if (links.length > 0) {
              return (
                <details key={`flow-ml-${idx}`} className="group border-t border-slate-200 pt-4">
                  <summary className="cursor-pointer list-none text-xs font-semibold text-slate-600 [&::-webkit-details-marker]:hidden">
                    <span className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 group-open:bg-white">
                      Liên kết &amp; điều hướng trang báo ({links.length}) — chủ yếu từ chân bài crawl
                    </span>
                  </summary>
                  <nav
                    aria-label="Liên kết và từ khóa cuối bài"
                    className="mt-3 rounded-xl border border-slate-100 bg-slate-50/80 p-3"
                  >
                    <div className="flex flex-wrap gap-x-2 gap-y-1.5 text-[11px] font-normal leading-snug text-slate-500">
                      {links.map((l, li) => (
                        <Fragment key={`${idx}-lnk-${li}`}>
                          {li > 0 ? <span className="select-none text-slate-300">·</span> : null}
                          <a
                            href={l.href}
                            target="_blank"
                            rel="noreferrer"
                            className="text-slate-600 underline decoration-slate-300 underline-offset-2 hover:text-indigo-600 hover:decoration-indigo-300"
                          >
                            {l.label}
                          </a>
                        </Fragment>
                      ))}
                    </div>
                  </nav>
                </details>
              )
            }
            return (
              <p key={`flow-ml-${idx}`} className="border-t border-slate-200 pt-5 text-[11px] leading-relaxed text-slate-500">
                {bl.text}
              </p>
            )
          }
          const paraIndex = blocks.slice(0, idx).filter((b) => b.type === 'paragraph').length
          const isSapo = bl.variant === 'sapo'
          const isQuote = bl.variant === 'quote'
          const isLead = paraIndex === 0 && !bl.variant
          if (isQuote) {
            return (
              <blockquote
                key={`flow-p-${idx}`}
                className="border-l-4 border-slate-300 pl-4 text-[1.02rem] italic leading-relaxed text-slate-700"
              >
                {bl.text}
              </blockquote>
            )
          }
          if (isSapo) {
            return (
              <p
                key={`flow-p-${idx}`}
                className="text-justify text-[1.12rem] font-semibold leading-[1.78] text-slate-900 sm:text-[1.2rem]"
              >
                {bl.text}
              </p>
            )
          }
          if (isLikelyNewsSubhead(bl.text, paraIndex)) {
            return (
              <h3
                key={`flow-p-${idx}`}
                className="scroll-mt-24 pt-2 font-sans text-[1.15rem] font-extrabold leading-snug tracking-normal text-slate-950 sm:text-[1.25rem]"
              >
                {bl.text}
              </h3>
            )
          }
          return (
            <p
              key={`flow-p-${idx}`}
              className={`text-justify antialiased ${
                isLead ? 'text-[1.15rem] font-medium leading-[1.85] text-slate-900 sm:text-[1.22rem]' : ''
              }`}
            >
              {bl.text}
            </p>
          )
        }
        return null
      })}
    </div>
  )
}
