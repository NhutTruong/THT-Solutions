from pathlib import Path

path = Path('frontend/src/pages/Crawl.jsx')
text = path.read_text(encoding='utf-8')

start = text.find('      {commentSummary && (')
if start == -1:
    raise SystemExit('start not found')

first_card = text.find('<div className="card">', start)
if first_card == -1:
    raise SystemExit('first card not found')

second_card = text.find('<div className="card">', first_card + 1)
if second_card == -1:
    raise SystemExit('second card not found')

new_block = """      {commentSummary && (
        <div className="card">
          <div className="flex flex-wrap items-center justify-between gap-4 mb-4">
            <h3 className="text-lg font-semibold text-gray-800">BÃ¬nh luáº­n ngÆ°á»i dÃ¹ng</h3>
            <div className="flex items-center gap-3 text-sm text-gray-600">
              <span>Tá»•ng bÃ¬nh luáº­n: <span className="font-semibold">{commentSummary.total_comments}</span></span>
              <span className={`px-2 py-1 rounded-full text-xs font-semibold ${
                commentSummary.alert_level === 'alert'
                  ? 'bg-red-100 text-red-700'
                  : commentSummary.alert_level === 'watch'
                  ? 'bg-yellow-100 text-yellow-700'
                  : 'bg-green-100 text-green-700'
              }`}>
                {commentSummary.alert_level === 'alert'
                  ? 'Cáº£nh bÃ¡o bÃ¬nh luáº­n'
                  : commentSummary.alert_level === 'watch'
                  ? 'Theo dÃµi bÃ¬nh luáº­n'
                  : 'BÃ¬nh luáº­n á»•n Ä‘á»‹nh'}
              </span>
            </div>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <h4 className="text-sm font-semibold text-gray-700 mb-2">Sentiment bÃ¬nh luáº­n</h4>
              {['positive', 'neutral', 'negative'].map((key) => {
                const total = commentSummary.total_comments || 1
                const value = commentSummary.sentiment_counts?.[key] || 0
                const pct = Math.round((value / total) * 100)
                const color = key === 'positive' ? 'bg-green-500' : key === 'negative' ? 'bg-red-500' : 'bg-yellow-500'
                return (
                  <div key={key} className="mb-2">
                    <div className="flex items-center justify-between text-xs text-gray-600 mb-1">
                      <span>{key}</span>
                      <span>{pct}%</span>
                    </div>
                    <div className="h-2 w-full bg-gray-100 rounded">
                      <div className={`h-2 rounded ${color}`} style={{ width: `${pct}%` }} />
                    </div>
                  </div>
                )
              })}
            </div>
            <div>
              <h4 className="text-sm font-semibold text-gray-700 mb-2">Top 5 bÃ¬nh luáº­n tiÃªu cá»±c</h4>
              {commentSummary.negative_top?.length ? (
                <div className="space-y-2">
                  {commentSummary.negative_top.map((item, idx) => (
                    <div key={idx} className="p-3 border border-red-100 bg-red-50 rounded-lg text-sm text-gray-700">
                      <div className="flex items-center justify-between text-xs text-red-700 mb-1">
                        <span>{item.source}</span>
                        <span>{Math.round(item.sentiment_score * 100)}%</span>
                      </div>
                      {item.comment_text}
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-sm text-gray-500">ChÆ°a cÃ³ bÃ¬nh luáº­n tiÃªu cá»±c.</p>
              )}
            </div>
          </div>

          <div className="mt-4">
            <h4 className="text-sm font-semibold text-gray-700 mb-2">Danh sÃ¡ch bÃ¬nh luáº­n</h4>
            {commentSummary.items?.length ? (
              <div className="space-y-2">
                {commentSummary.items.slice(0, 10).map((item, idx) => (
                  <div key={idx} className="p-3 border border-gray-200 bg-white rounded-lg text-sm text-gray-700">
                    <div className="flex items-center justify-between text-xs text-gray-500 mb-1">
                      <span>{item.username || 'áº¨n danh'} â€¢ {item.source}</span>
                      <span className={`px-2 py-0.5 rounded-full text-xs font-semibold ${
                        item.sentiment === 'positive'
                          ? 'bg-green-100 text-green-700'
                          : item.sentiment === 'negative'
                          ? 'bg-red-100 text-red-700'
                          : 'bg-yellow-100 text-yellow-700'
                      }`}>
                        {item.sentiment} ({Math.round(item.sentiment_score * 100)}%)
                      </span>
                    </div>
                    <div>{item.comment_text}</div>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-sm text-gray-500">ChÆ°a cÃ³ bÃ¬nh luáº­n.</p>
            )}
          </div>
        </div>
      )}

"""

text = text[:start] + new_block + text[second_card:]
path.write_text(text, encoding='utf-8')
print('cleaned block')
