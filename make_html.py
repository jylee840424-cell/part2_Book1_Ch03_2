import importlib.util
import html
from pathlib import Path


def load_module_from_file(module_name: str, file_path: str):
    """quotes_work.py 같은 파일을 '모듈'로 로드해서 import처럼 쓰게 해줌"""
    file_path = str(Path(file_path).resolve())
    spec = importlib.util.spec_from_file_location(module_name, file_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"모듈 로드 실패: {file_path}")

    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def build_html_page(headlines, source_url: str, page_title="Naver IT/과학 헤드라인"):
    cards = []
    for h in headlines:
        title = html.escape(h.get("title", ""))
        press = html.escape(h.get("press", ""))
        link = html.escape(h.get("link", ""))
        img = html.escape(h.get("image", ""))

        img_tag = f'<img src="{img}" alt="thumbnail">' if img else '<div class="noimg">No Image</div>'

        cards.append(f"""
        <article class="card">
          <a class="thumb" href="{link}" target="_blank" rel="noopener noreferrer">
            {img_tag}
          </a>
          <div class="meta">
            <a class="title" href="{link}" target="_blank" rel="noopener noreferrer">{title}</a>
            <div class="press">{press}</div>
            <div class="link">{link}</div>
          </div>
        </article>
        """)

    return f"""<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(page_title)}</title>
  <style>
    body {{ font-family: system-ui, -apple-system, Segoe UI, Roboto, Arial, sans-serif; margin: 24px; background:#0b0f14; color:#e8eef6; }}
    h1 {{ margin: 0 0 8px; font-size: 22px; }}
    .sub {{ margin: 0 0 20px; color:#9fb0c3; font-size: 13px; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); gap: 14px; }}
    .card {{ display:flex; gap: 12px; padding: 12px; background:#121a24; border:1px solid #1f2a38; border-radius: 14px; }}
    .thumb {{ width: 120px; height: 80px; border-radius: 10px; overflow:hidden; flex: 0 0 auto; background:#0f1620; display:flex; align-items:center; justify-content:center; }}
    .thumb img {{ width: 100%; height: 100%; object-fit: cover; display:block; }}
    .noimg {{ font-size: 12px; color:#7e8fa3; }}
    .meta {{ min-width: 0; }}
    .title {{ display:block; color:#e8eef6; text-decoration:none; font-weight:700; line-height:1.25; }}
    .title:hover {{ text-decoration: underline; }}
    .press {{ margin-top: 8px; font-size: 12px; color:#9fb0c3; }}
    .link {{ margin-top: 6px; font-size: 11px; color:#6f859e; white-space: nowrap; overflow:hidden; text-overflow: ellipsis; max-width: 100%; }}
  </style>
</head>
<body>
  <h1>{html.escape(page_title)}</h1>
  <p class="sub">출처: {html.escape(source_url)} / 링크 클릭 시 새 탭으로 열립니다.</p>

  <section class="grid">
    {''.join(cards)}
  </section>
</body>
</html>
"""


def save_html(filename: str, html_content: str):
    Path(filename).write_text(html_content, encoding="utf-8")


if __name__ == "__main__":
    # 1) quotes_work.py 로드
    q = load_module_from_file("quotes_work", "quotes_work.py")

    # 2) quotes_work.py 안에 crawl_headlines()가 있어야 함
    if not hasattr(q, "crawl_headlines"):
        raise RuntimeError("quotes_work.py 안에 crawl_headlines(limit=...) 함수가 없습니다.")

    # 3) 크롤링 실행 (quotes_work.py가 title/press/image/link를 반환하도록 작성되어 있어야 함)
    headlines = q.crawl_headlines(limit=10)

    # 4) quotes_work.py에 URL 변수가 있으면 사용, 없으면 기본값
    source_url = getattr(q, "URL", "https://news.naver.com/section/105")

    # 5) HTML 만들고 저장
    page = build_html_page(headlines, source_url=source_url, page_title="Naver 헤드라인 모아보기")
    save_html("naver_headlines.html", page)

    print("완료: naver_headlines.html 생성됨 (더블클릭해서 브라우저로 열기)")

