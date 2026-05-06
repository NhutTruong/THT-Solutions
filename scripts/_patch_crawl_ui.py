from pathlib import Path

path = Path('frontend/src/pages/Crawl.jsx')
text = path.read_text(encoding='utf-8')

old_header = """          <div className=\"flex flex-wrap items-center justify-between gap-4 mb-4\">\n            <h3 className=\"text-lg font-semibold text-gray-800\">BÃ¬nh luáº­n ngÆ°á»i dÃ¹ng</h3>\n            <div className=\"text-sm text-gray-600\">\n              Tá»•ng bÃ¬nh luáº­n: <span className=\"font-semibold\">{commentSummary.total_comments}</span>\n            </div>\n          </div>\n"""

new_header = """          <div className=\"flex flex-wrap items-center justify-between gap-4 mb-4\">\n            <h3 className=\"text-lg font-semibold text-gray-800\">BÃ¬nh luáº­n ngÆ°á»i dÃ¹ng</h3>\n            <div className=\"flex items-center gap-3 text-sm text-gray-600\">\n              <span>Tá»•ng bÃ¬nh luáº­n: <span className=\"font-semibold\">{commentSummary.total_comments}</span></span>\n              <span className={`px-2 py-1 rounded-full text-xs font-semibold ${\n                commentSummary.alert_level === 'alert'\n                  ? 'bg-red-100 text-red-700'\n                  : commentSummary.alert_level === 'watch'\n                  ? 'bg-yellow-100 text-yellow-700'\n                  : 'bg-green-100 text-green-700'\n              }`}>\n                {commentSummary.alert_level === 'alert'\n                  ? 'Cáº£nh bÃ¡o bÃ¬nh luáº­n'\n                  : commentSummary.alert_level === 'watch'\n                  ? 'Theo dÃµi bÃ¬nh luáº­n'\n                  : 'BÃ¬nh luáº­n á»•n Ä‘á»‹nh'}\n              </span>\n            </div>\n          </div>\n"""

if old_header in text:
    text = text.replace(old_header, new_header)

if 'Danh sÃ¡ch bÃ¬nh luáº­n' not in text:
    marker = """          </div>\n        </div>\n      </div>\n      )}\n"""
    insert = """          </div>\n\n        <div className=\"mt-4\">\n          <h4 className=\"text-sm font-semibold text-gray-700 mb-2\">Danh sÃ¡ch bÃ¬nh luáº­n</h4>\n          {commentSummary.items?.length ? (\n            <div className=\"space-y-2\">\n              {commentSummary.items.slice(0, 10).map((item, idx) => (\n                <div key={idx} className=\"p-3 border border-gray-200 bg-white rounded-lg text-sm text-gray-700\">\n                  <div className=\"flex items-center justify-between text-xs text-gray-500 mb-1\">\n                    <span>{item.username || 'áº¨n danh'} â€¢ {item.source}</span>\n                    <span className={`px-2 py-0.5 rounded-full text-xs font-semibold ${\n                      item.sentiment === 'positive'\n                        ? 'bg-green-100 text-green-700'\n                        : item.sentiment === 'negative'\n                        ? 'bg-red-100 text-red-700'\n                        : 'bg-yellow-100 text-yellow-700'\n                    }`}>\n                      {item.sentiment} ({Math.round(item.sentiment_score * 100)}%)\n                    </span>\n                  </div>\n                  <div>{item.comment_text}</div>\n                </div>\n              ))}\n            </div>\n          ) : (\n            <p className=\"text-sm text-gray-500\">ChÆ°a cÃ³ bÃ¬nh luáº­n.</p>\n          )}\n        </div>\n        </div>\n      </div>\n      )}\n"""
    if marker in text:
        text = text.replace(marker, insert)

path.write_text(text, encoding='utf-8')
print('updated crawl ui')
