/** Pure helpers + normalizeResult dùng chung UrlAnalyzer và ArticleDetail (crawl tự động). */

/** Teaser sidebar Kinh doanh phổ biến — lọc thêm client nếu HTML vẫn lẫn. */
export function isFinanceSidebarTeaser(txt) {
  const t = String(txt || '').trim()
  if (t.length > 320) return false
  const low = t.toLowerCase()
  if (low.includes('giá vàng miếng')) return true
  if (low.includes('phú mỹ hưng')) return true
  if (low.includes('vng') && low.includes('lãi')) return true
  return false
}

export function sentimentLabel(value) {
  const v = String(value || 'neutral').toLowerCase()
  if (v === 'positive') return 'Tích cực'
  if (v === 'negative') return 'Tiêu cực'
  return 'Trung lập'
}

export function articleParagraphs(raw) {
  if (!raw || !String(raw).trim()) return []
  const t = String(raw).trim()
  let blocks = t.split(/\n{2,}/).map((s) => s.trim()).filter(Boolean)
  if (blocks.length <= 1 && t.includes('\n')) {
    blocks = t.split('\n').map((s) => s.trim()).filter(Boolean)
  }
  return blocks.length ? blocks : [t]
}

export function refineHeadline(raw) {
  if (!raw || typeof raw !== 'string') return ''
  let s = raw.split(/\n/)[0].replace(/\s+/g, ' ').trim()
  const cutUi = s.search(/\bNghe đọc\b/i)
  if (cutUi > 10) s = s.slice(0, cutUi).trim()
  const cutSpeed = s.search(/\b0\.\d+x\b|\b1\.(?:00|25|5)x\b/i)
  if (cutSpeed > 10) s = s.slice(0, cutSpeed).trim()
  s = s.replace(/^\d{1,2}\/\d{1,2}\/\d{4}\s+\d{1,2}:\d{2}\s*(GMT\+7|GMT)?\s*/i, '')
  s = s.replace(
    /\s+\d{1,4}\s+(?:[A-ZÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬĐÈÉẺẼẸÊỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢÙÚỦŨỤƯỪỨỬỮỰỲÝỶỸỴ][a-zàáảãạăằắẳẵặâầấẩẫậđèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵA-ZÀÁẢÃẠĂ\s]{2,42})$/u,
    '',
  )
  return s.replace(/\s{2,}/g, ' ').trim()
}

export function sourceSiteLabel(url) {
  if (!url) return ''
  try {
    const h = new URL(url).hostname.replace(/^www\./i, '')
    if (h.includes('tuoitre')) return 'Tuổi Trẻ Online'
    if (h.includes('vnexpress')) return 'VnExpress'
    if (h.includes('dantri')) return 'Dân trí'
    if (h.includes('thanhnien')) return 'Thanh Niên'
    if (h.includes('vietnamnet')) return 'VietNamNet'
    if (h.includes('cafef')) return 'CafeF'
    return h.replace(/\.\w+$/, '').replace(/-/g, ' ')
  } catch {
    return ''
  }
}

export function filterNoiseParagraphs(paras) {
  const noiseStart = /^(Admicro|Menu|Đăng nhập|Đăng ký|Bình luận của bạn|Xem thêm|Cookie|Quảng cáo)/i
  const ttsNoise =
    /Nghe đọc|Đọc bài|\b0\.\d+x\b|\b1\.(?:00|25|5)x\b|Nữ miền Nam|Nam miền Bắc|Nữ miền Bắc|Nam miền Nam|Tối đa:\s*\d+\s*ký tự/i
  return paras.filter((p) => {
    const s = p.trim()
    if (!s) return false
    if (noiseStart.test(s) && s.length < 120) return false
    if (ttsNoise.test(s) && s.length < 400) return false
    if (s.length < 18 && !/[.!?…]/.test(s)) return false
    if ((s.match(/·| \| /g) || []).length >= 4 && s.length < 220) return false
    return true
  })
}

export function stripInlineNoise(text) {
  if (!text) return ''
  const lines = String(text)
    .split(/\n/)
    .map((ln) => ln.trim())
    .filter((ln) => {
      if (!ln) return false
      if (/^Nghe đọc|^Đọc bài$/i.test(ln)) return false
      if (/^\d\.\d+x$/i.test(ln)) return false
      if (/^(Nữ|Nam)\s+miền\s+(Nam|Bắc)$/i.test(ln)) return false
      if (/^[A-ZÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬĐÈÉẺẼẸÊỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢÙÚỦŨỤƯỪỨỬỮỰỲÝỶỸỴ]{2,}\s+[A-ZÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬĐÈÉẺẼẸÊỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢÙÚỦŨỤƯỪỨỬỮỰỲÝỶỸỴ]{2,}$/u.test(ln) && ln.length < 48)
        return false
      return true
    })
  let joined = lines.join('\n').trim()
  joined = joined.replace(/^\d{1,2}\/\d{1,2}\/\d{4}\s+\d{1,2}:\d{2}\s*(GMT\+7|GMT)?\s*/i, '')
  return joined
}

export function isLikelyNewsSubhead(p, index) {
  if (index === 0) return false
  const s = p.trim()
  if (s.length < 12 || s.length > 130) return false
  if (/[.!?…]["']?\s*$/.test(s)) return false
  if ((s.match(/,/g) || []).length >= 3) return false
  return true
}

export function looksLikeUrl(s) {
  if (!s || typeof s !== 'string') return false
  const t = s.trim()
  if (/^https?:\/\//i.test(t)) return true
  if (/^www\.[^ ]+\.[a-z]{2,}/i.test(t)) return true
  if (/^[a-z0-9.-]+\.[a-z]{2,}\/[^ ]+\.htm(l)?$/i.test(t)) return true
  return false
}

export function commentDominantLabel(pos, neu, neg) {
  const p = Number(pos) || 0
  const n = Number(neu) || 0
  const g = Number(neg) || 0
  const t = p + n + g
  if (t === 0) return null
  const max = Math.max(p, n, g)
  if (max === p && p >= g && p >= n) return { key: 'positive', label: 'Nghiêng về tích cực / đồng thuận', tone: 'emerald' }
  if (max === g && g >= p && g >= n) return { key: 'negative', label: 'Có phần tiêu cực hoặc tranh luận nổi bật', tone: 'rose' }
  return { key: 'neutral', label: 'Trung lập và đa dạng ý kiến', tone: 'amber' }
}

export function formatAnalyzeUrlError(err) {
  const status = err?.response?.status
  const data = err?.response?.data
  let detail = data?.detail
  if (Array.isArray(detail)) {
    detail = detail
      .map((x) => (typeof x === 'object' && x?.msg ? x.msg : String(x)))
      .filter(Boolean)
      .join(' ')
  } else if (detail && typeof detail === 'object') {
    detail = detail.message || JSON.stringify(detail)
  }
  if (typeof detail === 'string' && detail.trim()) {
    return detail.trim()
  }
  const code = err?.code
  if (code === 'ECONNABORTED' || err?.message?.toLowerCase?.().includes('timeout')) {
    return 'Hết thời gian chờ (quá 4 phút). Máy chủ có thể vẫn đang xử lý — thử lại sau hoặc kiểm tra backend.'
  }
  if (!err?.response) {
    return 'Không kết nối được máy chủ hoặc hết thời gian chờ. Kiểm tra mạng và thử lại.'
  }
  if (status >= 500) {
    return 'Lỗi máy chủ khi phân tích URL. Vui lòng thử lại sau ít phút.'
  }
  return 'Không thể phân tích URL này. Nguồn có thể bị chặn, bài private hoặc crawler timeout.'
}

/** Bỏ dòng chỉ có menu/ngăn chủ đề crawl — tránh làm điểm nhấn bị lan man. */
export function looksLikeNoiseHighlightLine(line) {
  const s = String(line || '').trim()
  if (!s || s.length < 12) return true
  if (
    /\bTải ứng dụng\b|\bTải app\b|^\s*Đăng nhập\b|\bĐăng ký\b|^\s*Menu\b|^Cookie\b|Quảng cáo|đăng nhập hoặc tạo tài khoản|gửi bình luận|đăng nhập để bình luận|Hãy đăng nhập/i.test(
      s,
    ) &&
    s.length < 240
  ) {
    return true
  }
  if (/Video\s+[A-Za-zÀ-ỹ]+\s+Nhạc|^Xem thêm$|^Chứng khoán$|^Giải trí$/i.test(s) && s.length < 140) return true
  const pipeSep = (s.match(/\s·\s|\s\|\s|,\s+[A-Za-zÀ-ỹ]{2,},\s+[A-Za-zÀ-ỹ]{2,},\s+[A-Za-zÀ-ỹ]{2,},/g) || []).length
  if (pipeSep >= 6 && s.length < 560) return true
  const httpCount = (s.match(/https?:\/\//g) || []).length
  if (httpCount >= 2 || looksLikeUrl(s)) return true
  return false
}

/** Chuẩn hóa câu thành “chìa khóa” nhẹ để gom gần trùng. */
function canonicalBulletKey(line) {
  return String(line || '')
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[^a-z0-9À-ỹ\s]/gi, '')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, 120)
}

/**
 * Gom bullets tối đa max - ưu tiên key_points, sau đó summary_lines/ cắt câu tóm tắt.
 */
export function buildExecutiveBullets(view, opts = {}) {
  const max = Math.min(opts.maxBullets ?? 7, 12)
  const minLen = opts.minBulletLen ?? 14
  const maxLen = opts.maxBulletLen ?? 220
  if (!view) return { bullets: [], source: '' }
  const keyPts = Array.isArray(view.keyPoints) ? [...view.keyPoints] : []
  const ai = view.ai || {}
  const summaryLines =
    Array.isArray(ai.summary_lines) && ai.summary_lines.length ? ai.summary_lines : Array.isArray(view.summary_lines) ? view.summary_lines : []
  let rawCandidates = [...keyPts]
  if (!rawCandidates.length && summaryLines.length) {
    rawCandidates = summaryLines.map((x) => String(x).trim()).filter(Boolean)
  }
  const pushFromText = (text) => {
    const chunks = String(text || '')
      .split(/\n+/)
      .map((s) => s.replace(/\s+/g, ' ').trim())
      .filter((s) => s.length >= minLen && !looksLikeNoiseHighlightLine(s))
    for (const c of chunks) {
      rawCandidates.push(c)
    }
  }
  const summary = typeof view.summary === 'string' ? view.summary : ''
  const looksLikeGarbageSummary =
    summary &&
    (/Xem thêm|Tải ứng dụng|^Menu|^Kinh doanh|^NetZero|·\s*Chứng khoán|Video Phim Nhạc/i.test(summary) || summary.length > 1800)
  if (!rawCandidates.length && summary && !looksLikeGarbageSummary) {
    pushFromText(summary)
  } else if (!rawCandidates.length && summary && looksLikeGarbageSummary) {
    const split = summary.split(/\n+/).map((x) => x.trim()).filter((x) => x.length >= minLen)
    for (const line of split) {
      if (!looksLikeNoiseHighlightLine(line)) rawCandidates.push(line)
    }
  }
  const out = []
  const seen = new Set()
  let sourceFlag = ''
  if (keyPts.length) sourceFlag = 'key_points'
  else if (summaryLines.length) sourceFlag = 'summary_lines'
  else if (summary) sourceFlag = 'summary'
  for (const cand of rawCandidates) {
    if (out.length >= max) break
    let x = cand.replace(/^[-–•*\d.]+\s*/, '').trim()
    if (!x || x.length < minLen || looksLikeNoiseHighlightLine(x)) continue
    if (x.length > maxLen) x = `${x.slice(0, maxLen - 1).trim()}…`
    const k = canonicalBulletKey(x)
    if (!k || seen.has(k)) continue
    const nearDup = [...seen].some((prev) => {
      if (!prev.length) return false
      return k.includes(prev.slice(0, 40)) || prev.includes(k.slice(0, 40))
    })
    if (nearDup && k.length < 50) continue
    seen.add(k)
    out.push(x)
  }
  return { bullets: out, source: sourceFlag }
}

/**
 * TL;DR 2–4 câu hiển thị riêng (không gộp mớ điểm nhấn).
 */
export function buildTldrParagraphs(view, max = 4) {
  if (!view) return []
  const lines = Array.isArray(view.ai?.summary_lines) ? view.ai.summary_lines : Array.isArray(view.summary_lines) ? view.summary_lines : []
  let parts = []
  if (lines.length) {
    parts = lines.slice(0, max).map((s) => String(s).trim()).filter((x) => x.length >= 20 && !looksLikeNoiseHighlightLine(x))
  }
  if (parts.length) return parts.slice(0, max)
  const { bullets } = buildExecutiveBullets(view, { maxBullets: max + 2 })
  return bullets.slice(0, max)
}

export function dedupeRoughStrings(strings) {
  const out = []
  const seen = new Set()
  for (const raw of strings) {
    const s = String(raw || '').trim()
    if (!s) continue
    const k = canonicalBulletKey(s)
    if (seen.has(k)) continue
    seen.add(k)
    out.push(s)
  }
  return out
}

export function normalizeResult(raw) {
  if (!raw) return null
  const ai = raw.ai_analysis || {}
  const source = raw.source_info || {}
  const content = raw.content || {}
  const metrics = raw.metrics || {}
  const dq = raw.data_quality || {}
  const comments = Array.isArray(raw.comments)
    ? raw.comments.map((c) => ({
        ...c,
        displayText: (c.text ?? c.comment_text ?? '').trim(),
        displayAuthor: (c.author_name ?? c.username ?? 'Ẩn danh').trim(),
        like_count: c.like_count ?? 0,
        sentiment: c.sentiment ?? 'neutral',
      }))
    : []
  return {
    ...raw,
    ai,
    source,
    article: raw.article || {},
    contentBlock: content,
    metricsBlock: metrics,
    commentsMeta: raw.comments_meta || {},
    comments,
    summary: ai.summary || raw.ai_summary || 'Chưa có tóm tắt AI.',
    keyPoints: ai.key_points || [],
    actions:
      ai.suggested_actions_llm?.length > 0
        ? ai.suggested_actions_llm
        : ai.suggested_actions || (raw.ai_recommendation ? raw.ai_recommendation.split('\n').filter(Boolean) : []),
    publicReaction: ai.public_reaction || {},
    reply: ai.suggested_reply || {},
    claims: ai.claims_to_check || [],
    audience: ai.audience_impact || [],
    followUps: ai.follow_up_questions || [],
    quality: dq,
    qualityTier: dq.tier || source.data_quality_tier || dq.status || '',
    partialNote: raw.comments_meta?.partial_note || '',
    sentimentCommentsAi: ai.sentiment_comments_overview || '',
    riskNoteAi: ai.risk_note_llm || '',
    actionsLlm: ai.suggested_actions_llm || [],
    sentimentMainAi: ai.sentiment_main_llm || '',
    socialCrawl: source.social_crawl || null,
    summary_lines: Array.isArray(ai.summary_lines)
      ? ai.summary_lines
      : Array.isArray(raw.summary_lines)
        ? raw.summary_lines
        : [],
  }
}
