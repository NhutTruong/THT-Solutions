from pathlib import Path

path = Path('frontend/src/pages/Crawl.jsx')
text = path.read_text(encoding='utf-8')

# Remove duplicate comment card (second occurrence before results card)
first_comment = text.find('BÃƒÂ¬nh luÃ¡ÂºÂ­n')
if first_comment != -1:
    dup_start = text.find('<div className="card">', first_comment + 1)
    results_start = text.find('<div className="card">', dup_start + 1)
    # results card contains Káº¿t quáº£ crawl which is still ok in file
    if dup_start != -1 and results_start != -1:
        text = text[:dup_start] + text[results_start:]

start = text.find('      {commentSummary && (')
if start == -1:
    raise SystemExit('commentSummary start not found')

end = text.find('<div className="card">', start + 1)
if end == -1:
    raise SystemExit('next card not found')

new_block = (
"      {commentSummary && (\n"
"        <div className=\"card\">\n"
"          <div className=\"flex flex-wrap items-center justify-between gap-4 mb-4\">\n"
"            <h3 className=\"text-lg font-semibold text-gray-800\">B\u00ecnh lu\u1eadn ng\u01b0\u1eddi d\u00f9ng</h3>\n"
"            <div className=\"flex items-center gap-3 text-sm text-gray-600\">\n"
"              <span>T\u1ed5ng b\u00ecnh lu\u1eadn: <span className=\"font-semibold\">{commentSummary.total_comments}</span></span>\n"
"              <span className={`px-2 py-1 rounded-full text-xs font-semibold ${\n"
"                commentSummary.alert_level === 'alert'\n"
"                  ? 'bg-red-100 text-red-700'\n"
"                  : commentSummary.alert_level === 'watch'\n"
"                  ? 'bg-yellow-100 text-yellow-700'\n"
"                  : 'bg-green-100 text-green-700'\n"
"              }`}>\n"
"                {commentSummary.alert_level === 'alert'\n"
"                  ? 'C\u1ea3nh b\u00e1o b\u00ecnh lu\u1eadn'\n"
"                  : commentSummary.alert_level === 'watch'\n"
"                  ? 'Theo d\u00f5i b\u00ecnh lu\u1eadn'\n"
"                  : 'B\u00ecnh lu\u1eadn \u1ed5n \u0111\u1ecbnh'}\n"
"              </span>\n"
"            </div>\n"
"          </div>\n"
"          <div className=\"grid grid-cols-1 md:grid-cols-2 gap-4\">\n"
"            <div>\n"
"              <h4 className=\"text-sm font-semibold text-gray-700 mb-2\">Sentiment b\u00ecnh lu\u1eadn</h4>\n"
"              {['positive', 'neutral', 'negative'].map((key) => {\n"
"                const total = commentSummary.total_comments || 1\n"
"                const value = commentSummary.sentiment_counts?.[key] || 0\n"
"                const pct = Math.round((value / total) * 100)\n"
"                const color = key === 'positive' ? 'bg-green-500' : key === 'negative' ? 'bg-red-500' : 'bg-yellow-500'\n"
"                return (\n"
"                  <div key={key} className=\"mb-2\">\n"
"                    <div className=\"flex items-center justify-between text-xs text-gray-600 mb-1\">\n"
"                      <span>{key}</span>\n"
"                      <span>{pct}%</span>\n"
"                    </div>\n"
"                    <div className=\"h-2 w-full bg-gray-100 rounded\">\n"
"                      <div className={`h-2 rounded ${color}`} style={{ width: `${pct}%` }} />\n"
"                    </div>\n"
"                  </div>\n"
"                )\n"
"              })}\n"
"            </div>\n"
"            <div>\n"
"              <h4 className=\"text-sm font-semibold text-gray-700 mb-2\">Top 5 b\u00ecnh lu\u1eadn ti\u00eau c\u1ef1c</h4>\n"
"              {commentSummary.negative_top?.length ? (\n"
"                <div className=\"space-y-2\">\n"
"                  {commentSummary.negative_top.map((item, idx) => (\n"
"                    <div key={idx} className=\"p-3 border border-red-100 bg-red-50 rounded-lg text-sm text-gray-700\">\n"
"                      <div className=\"flex items-center justify-between text-xs text-red-700 mb-1\">\n"
"                        <span>{item.source}</span>\n"
"                        <span>{Math.round(item.sentiment_score * 100)}%</span>\n"
"                      </div>\n"
"                      {item.comment_text}\n"
"                    </div>\n"
"                  ))}\n"
"                </div>\n"
"              ) : (\n"
"                <p className=\"text-sm text-gray-500\">Ch\u01b0a c\u00f3 b\u00ecnh lu\u1eadn ti\u00eau c\u1ef1c.</p>\n"
"              )}\n"
"            </div>\n"
"          </div>\n"
"\n"
"          <div className=\"mt-4\">\n"
"            <h4 className=\"text-sm font-semibold text-gray-700 mb-2\">Danh s\u00e1ch b\u00ecnh lu\u1eadn</h4>\n"
"            {commentSummary.items?.length ? (\n"
"              <div className=\"space-y-2\">\n"
"                {commentSummary.items.slice(0, 10).map((item, idx) => (\n"
"                  <div key={idx} className=\"p-3 border border-gray-200 bg-white rounded-lg text-sm text-gray-700\">\n"
"                    <div className=\"flex items-center justify-between text-xs text-gray-500 mb-1\">\n"
"                      <span>{item.username || '\u1ea8n danh'} â€¢ {item.source}</span>\n"
"                      <span className={`px-2 py-0.5 rounded-full text-xs font-semibold ${\n"
"                        item.sentiment === 'positive'\n"
"                          ? 'bg-green-100 text-green-700'\n"
"                          : item.sentiment === 'negative'\n"
"                          ? 'bg-red-100 text-red-700'\n"
"                          : 'bg-yellow-100 text-yellow-700'\n"
"                      }`}>\n"
"                        {item.sentiment} ({Math.round(item.sentiment_score * 100)}%)\n"
"                      </span>\n"
"                    </div>\n"
"                    <div>{item.comment_text}</div>\n"
"                  </div>\n"
"                ))}\n"
"              </div>\n"
"            ) : (\n"
"              <p className=\"text-sm text-gray-500\">Ch\u01b0a c\u00f3 b\u00ecnh lu\u1eadn.</p>\n"
"            )}\n"
"          </div>\n"
"        </div>\n"
"      )}\n\n"
)

text = text[:start] + new_block + text[end:]

path.write_text(text, encoding='utf-8')
print('comment block fixed')
