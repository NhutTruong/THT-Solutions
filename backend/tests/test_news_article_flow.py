"""Tests for ordered article body extraction (news DOM flow)."""

from backend.utils.news_article_flow import extract_article_flow_from_html


def test_flow_preserves_paragraph_figure_paragraph_order():
    html = """
    <div id="adm_article">
      <div class="cms-body">
        <p class="detail-sapo">Sapo đậm cho bài báo phải đủ dài để qua ngưỡng.</p>
        <p>Đoạn thân bài thứ nhất đủ mười hai ký tự.</p>
        <figure>
          <img src="https://cdn1.tuoitre.vn/zoom/800_500/x.jpg" />
          <figcaption>Chú thích minh họa.</figcaption>
        </figure>
        <p>Đoạn sau ảnh vẫn phải đủ độ dài tối thiểu.</p>
      </div>
    </div>
    """
    flow = extract_article_flow_from_html(html, "https://tuoitre.vn/a.htm")
    types = [b["type"] for b in flow]
    assert types[:4] == ["paragraph", "paragraph", "image", "paragraph"]
    assert flow[0].get("variant") == "sapo"
    img = next(b for b in flow if b["type"] == "image")
    assert "tuoitre" in img["url"]
    assert img.get("caption") == "Chú thích minh họa."


def test_flow_skips_junk_toolbar_image():
    html = """
    <div id="adm_article"><div class="cms-body">
      <div class="top-detail tool-detail">
        <img src="https://cdn1.tuoitre.vn/zoom/80_80/avatar.jpg" />
      </div>
      <p>Nội dung thân bài thật sự đủ dài ở đây cho unit test.</p>
    </div></div>
    """
    flow = extract_article_flow_from_html(html, "https://tuoitre.vn/b.htm")
    assert not any(b["type"] == "image" for b in flow)


def test_flow_skips_related_widget_and_teaser_line():
    html = """
    <div id="adm_article"><div class="cms-body">
      <p>Đoạn thân bài chính về vụ việc tại địa phương, đủ dài cho bài test.</p>
      <div class="tin-lien-quan box-relative-news">
        <img src="https://cdn1.tuoitre.vn/zoom/400_300/teaser.jpg" />
        <p>Xe khách cháy trên cao tốc kẹt xe ĐỌC NGAY</p>
      </div>
      <p>Tiếp tục phần thân bài sau khối quảng cáo tin khác.</p>
    </div></div>
    """
    flow = extract_article_flow_from_html(html, "https://tuoitre.vn/c.htm")
    texts = [b["text"] for b in flow if b["type"] == "paragraph"]
    assert any("thân bài chính" in x for x in texts)
    assert not any("Xe khách cháy" in x for x in texts)
    assert not any(b["type"] == "image" for b in flow)


def test_flow_image_from_srcset_when_src_empty():
    html = """
    <div id="adm_article"><div class="cms-body">
      <p>Đoạn dẫn đủ dài cho unit test trích srcset từ thẻ img.</p>
      <figure>
        <img alt="x" src=""
          srcset="https://cdn1.tuoitre.vn/zoom/100_100/x.jpg 100w,
                  https://cdn1.tuoitre.vn/zoom/800_500/y.jpg 800w" />
      </figure>
    </div></div>
    """
    flow = extract_article_flow_from_html(html, "https://tuoitre.vn/d.htm")
    imgs = [b for b in flow if b["type"] == "image"]
    assert len(imgs) == 1
    assert "800_500" in imgs[0]["url"]


def test_flow_extracts_youtube_iframe_and_caption():
    html = """
    <div id="adm_article"><div class="cms-body">
      <p>Đoạn mở đủ dài cho unit test nhúng video YouTube trong figure.</p>
      <figure>
        <iframe src="https://www.youtube.com/embed/abcXYZ123"></iframe>
        <figcaption>Caption video minh họa.</figcaption>
      </figure>
    </div></div>
    """
    flow = extract_article_flow_from_html(html, "https://vnexpress.net/a.htm")
    vids = [b for b in flow if b["type"] == "video"]
    assert len(vids) == 1
    assert "youtube.com/embed" in vids[0]["url"]
    assert vids[0].get("embed_kind") == "iframe"
    assert vids[0].get("caption") == "Caption video minh họa."


def test_flow_extracts_twitter_embed_iframe():
    html = """
    <div id="adm_article"><div class="cms-body">
      <p>Tiếp theo là tweet nhúng đủ dài đoạn chữ cho unit test hiện đại.</p>
      <div class="embed-responsive article-video">
        <iframe src="https://platform.twitter.com/embed/Tweet.html?id=123"></iframe>
      </div>
    </div></div>
    """
    flow = extract_article_flow_from_html(html, "https://tuoitre.vn/e.htm")
    vids = [b for b in flow if b["type"] == "video"]
    assert len(vids) == 1
    assert "platform.twitter.com" in vids[0]["url"]


def test_vnexpress_fck_detail_excludes_sibling_sidebar():
    html = """
    <body>
      <div id="adm_article" class="wrapper">
        <div class="sidebar_1 noise">
          <p>Giá vàng miếng SJC tăng và VNG lãi đậm cùng dự án Phú Mỹ Hưng không thuộc thân bài.</p>
        </div>
        <div class="fck_detail">
          <p class="Normal detail-sapo">Sapo bài báo phải đủ rõ ràng và dài ít nhất mười hai ký tự để không bị bỏ qua sai.</p>
          <p>Đây là nội dung chính thân bài VnExpress phải giữ được khi crawler chọn khối fck_detail thay cho wrapper chứa sidebar kinh doanh.</p>
        </div>
      </div>
    </body>
    """
    flow = extract_article_flow_from_html(html, "https://vnexpress.net/kinh-doanh/test-4829103.html")
    texts = [(b.get("text") or "") for b in flow if b["type"] == "paragraph"]
    blob = "\n".join(texts).lower()
    assert "nội dung chính" in blob
    assert "giá vàng miếng" not in blob
    assert "vng lãi" not in blob
    assert "phú mỹ hưng" not in blob


def test_finance_sidebar_tickers_inside_root_are_dropped_if_short():
    html = """
    <div id="adm_article"><div class="cms-body">
      <p>Đoạn thân bài hợp lệ không liên quan giá vàng hay cổ phiếu ngân hàng ở đây chỉ là chữ đệm đủ dài để không bị bỏ sót sai.</p>
      <p>Giá vàng miếng hôm nay tạm được khi thị trường chứng kiến các thanh khoản mở.</p>
      <p>Tiếp tục thân sau đoạn ticker ngắn phải còn lại và đủ dài không bị lọt ra ngoài.</p>
    </div></div>
    """
    flow = extract_article_flow_from_html(html, "https://tuoitre.vn/vne-style-test.htm")
    texts = [(b.get("text") or "") for b in flow if b["type"] == "paragraph"]
    assert len(texts) >= 2
    assert all("giá vàng miếng" not in x.lower() for x in texts)


def test_flow_meta_links_variant_and_extracts_hrefs():
    html = """
    <div id="adm_article"><div class="cms-body">
      <p>Nội dung chính của bài báo đủ dài để không bị lọc mất nhầm.</p>
      <p class="detail-tags article-tags">
        <a href="https://vnexpress.net/tag/a">tag a</a>
        <a href="https://vnexpress.net/tag/b">tag b</a>
        <a href="https://vnexpress.net/tag/c">tag c</a>
        <a href="https://vnexpress.net/tag/d">tag d</a>
      </p>
    </div></div>
    """
    flow = extract_article_flow_from_html(html, "https://vnexpress.net/x.htm")
    tags = [b for b in flow if b.get("variant") == "meta_links"]
    assert len(tags) == 1
    assert len(tags[0].get("links") or []) >= 4


def test_flow_html5_video_from_source():
    html = """
    <div id="adm_article"><div class="cms-body">
      <p>Đoạn chữ đủ dài cho unit test video HTML5 trong figure.</p>
      <figure>
        <video controls><source src="https://cdn.example.com/media/clip.mp4" type="video/mp4" /></video>
      </figure>
    </div></div>
    """
    flow = extract_article_flow_from_html(html, "https://example.com/z.htm")
    vids = [b for b in flow if b["type"] == "video"]
    assert len(vids) == 1
    assert vids[0]["url"].endswith(".mp4")
    assert vids[0].get("embed_kind") == "html5"


def test_flow_strips_co_the_ban_quan_tam_box():
    html = """
    <div id="adm_article"><div class="cms-body">
      <p>Nội dung chính của bài báo phải đủ dài không bị nhầm với khối tin khác.</p>
      <div class="box-news">
        <h3>Có thể bạn quan tâm</h3>
        <p>Viettel Global báo kết quả lãi quý không thuộc thân bài.</p>
      </div>
      <p>Đoạn kết thân bài vẫn được giữ sau khi widget đã bị strip khỏi DOM.</p>
    </div></div>
    """
    flow = extract_article_flow_from_html(html, "https://tuoitre.vn/widget-strip.htm")
    texts = [(b.get("text") or "") for b in flow if b["type"] == "paragraph"]
    assert any("Nội dung chính" in x for x in texts)
    assert any("Đoạn kết thân bài" in x for x in texts)
    assert not any("Viettel Global" in x for x in texts)


def test_flow_drops_pr_sponsor_credit_line():
    html = """
    <div id="adm_article"><div class="cms-body">
      <p>Đoạn thực của bài viết báo không được trộn dòng QC tài trợ chen giữa nội dung.</p>
      <p>Ra mắt The Vista demo | Tài trợ The Vista Văn La</p>
      <p>Kết thân bài vẫn còn lại và đủ chiều dài nhờ bộ lọc dòng tài trợ.</p>
    </div></div>
    """
    flow = extract_article_flow_from_html(html, "https://vnexpress.net/pr-strip.htm")
    texts = [(b.get("text") or "") for b in flow if b["type"] == "paragraph"]
    assert not any("Tài trợ" in x or "Tai tro" in x for x in texts)
    assert any("Kết thân bài" in x for x in texts)
