# naver_scrape_csv_images.py
import csv
import hashlib
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse, parse_qs

import requests
from bs4 import BeautifulSoup

# =========================
# 설정
# =========================
OUT_DIR = Path("naver_scrap_site")  # 결과 폴더
BASE = "https://news.naver.com"

SECTION_URLS: Dict[str, str] = {
    "101_경제": "https://news.naver.com/section/101",
    "102_사회": "https://news.naver.com/section/102",
    "103_생활문화": "https://news.naver.com/section/103",
    "104_세계": "https://news.naver.com/section/104",
    "105_IT과학": "https://news.naver.com/section/105",
}

ITEMS_PER_SECTION = 12
SLEEP_BETWEEN_REQUESTS = 0.35  # 과도한 요청 방지(조정 가능)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8",
}

# =========================
# 데이터 구조
# =========================
@dataclass
class ArticleItem:
    section: str
    rank: int
    title: str
    press: str
    article_url: str
    image_url: str
    image_file: str  # HTML에서 쓸 상대경로 (예: images/101_경제/001_123.jpg)
    scraped_at: str


# =========================
# 유틸
# =========================
def http_get(url: str, referer: Optional[str] = None, timeout: int = 10) -> requests.Response:
    h = dict(HEADERS)
    if referer:
        h["Referer"] = referer
    resp = requests.get(url, headers=h, timeout=timeout)
    resp.raise_for_status()
    return resp


def safe_slug(text: str) -> str:
    # 폴더명/파일명에 쓰기 좋은 형태로 최소 정리 (한글은 그대로 두고, 문제될 문자만 제거)
    text = text.strip()
    text = re.sub(r"[\\/:*?\"<>|]", "_", text)
    return text


def pick_extension(image_url: str, content_type: Optional[str]) -> str:
    # URL 기반
    path = urlparse(image_url).path
    ext = Path(path).suffix.lower()
    if ext in [".jpg", ".jpeg", ".png", ".gif", ".webp"]:
        return ext

    # Content-Type 기반
    if content_type:
        ct = content_type.lower()
        if "jpeg" in ct:
            return ".jpg"
        if "png" in ct:
            return ".png"
        if "gif" in ct:
            return ".gif"
        if "webp" in ct:
            return ".webp"
    return ".jpg"


def make_image_basename(article_url: str, fallback_seed: str) -> str:
    """
    가능하면 oid/aid로 파일명 만들고, 없으면 해시 사용
    """
    try:
        u = urlparse(article_url)
        qs = parse_qs(u.query or "")
        oid = (qs.get("oid") or [None])[0]
        aid = (qs.get("aid") or [None])[0]
        if oid and aid:
            return f"{oid}_{aid}"
    except Exception:
        pass

    h = hashlib.sha1(fallback_seed.encode("utf-8")).hexdigest()[:12]
    return f"img_{h}"


# =========================
# 파싱 로직
# =========================
def parse_section_list(section_url: str, limit: int) -> List[Tuple[str, str]]:
    """
    섹션 페이지에서 기사 (title, url) 리스트 추출
    """
    resp = http_get(section_url)
    soup = BeautifulSoup(resp.text, "html.parser")

    items: List[Tuple[str, str]] = []

    # (가장 흔한) 섹션 카드 링크
    for a in soup.select("a.sa_text_title"):
        href = a.get("href")
        title = a.get_text(strip=True)
        if not href or not title:
            continue
        full = urljoin(section_url, href)
        items.append((title, full))
        if len(items) >= limit:
            break

    # 혹시 위 선택자가 실패하면 보조 선택자
    if not items:
        for a in soup.select("a[href*='read.naver'], a[href*='mnews/article'], a[href*='article/']"):
            href = a.get("href")
            title = a.get_text(strip=True)
            if not href or not title:
                continue
            if len(title) < 10:
                continue
            full = urljoin(section_url, href)
            items.append((title, full))
            if len(items) >= limit:
                break

    return items[:limit]


def parse_article_page(article_url: str) -> Tuple[str, str, str]:
    """
    기사 페이지에서 (title, press, og_image_url) 추출
    실패 시 빈 문자열 반환
    """
    resp = http_get(article_url, referer=BASE)
    soup = BeautifulSoup(resp.text, "html.parser")

    # title: og:title → h2#title_area → fallback
    title = ""
    og_title = soup.select_one("meta[property='og:title']")
    if og_title and og_title.get("content"):
        title = og_title["content"].strip()

    if not title:
        h2 = soup.select_one("h2#title_area span") or soup.select_one("h2#title_area")
        if h2:
            title = h2.get_text(strip=True)

    if not title:
        t = soup.select_one("title")
        title = (t.get_text(strip=True) if t else "").replace(" : 네이버 뉴스", "").strip()

    # press: 로고 이미지 alt / 텍스트 / fallback
    press = ""
    logo_img = soup.select_one("a.media_end_head_top_logo img")
    if logo_img and logo_img.get("alt"):
        press = logo_img["alt"].strip()

    if not press:
        press_span = soup.select_one(".media_end_head_top_logo_text") or soup.select_one(".press_logo span")
        if press_span:
            press = press_span.get_text(strip=True)

    if not press:
        # 아주 최후: og:site_name 등(정확도가 떨어질 수 있음)
        site = soup.select_one("meta[property='og:site_name']")
        press = (site["content"].strip() if site and site.get("content") else "")

    # image: og:image (대표이미지로 가장 안정적)
    image_url = ""
    og_img = soup.select_one("meta[property='og:image']")
    if og_img and og_img.get("content"):
        image_url = og_img["content"].strip()

    return title, press, image_url


def download_image(image_url: str, save_dir: Path, article_url: str) -> str:
    """
    대표이미지를 다운로드하고, HTML에서 사용할 '상대경로'를 반환
    실패하면 "" 반환
    """
    if not image_url:
        return ""

    save_dir.mkdir(parents=True, exist_ok=True)

    base_name = make_image_basename(article_url, fallback_seed=image_url + article_url)

    try:
        resp = http_get(image_url, referer=article_url)
        ct = resp.headers.get("Content-Type")
        ext = pick_extension(image_url, ct)

        file_path = save_dir / f"{base_name}{ext}"
        # 이미 있으면 재다운로드 생략
        if file_path.exists() and file_path.stat().st_size > 0:
            return str(file_path).replace("\\", "/")

        with open(file_path, "wb") as f:
            f.write(resp.content)

        return str(file_path).replace("\\", "/")

    except Exception:
        return ""


# =========================
# CSV / HTML 생성
# =========================
def write_csv(csv_path: Path, rows: List[ArticleItem]) -> None:
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    # Excel 호환을 위해 utf-8-sig 권장
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["section", "rank", "title", "press", "article_url", "image_url", "image_file", "scraped_at"])
        for r in rows:
            w.writerow([r.section, r.rank, r.title, r.press, r.article_url, r.image_url, r.image_file, r.scraped_at])


def common_css() -> str:
    return """
:root{
  --bg:#0b0f14; --panel:#121a24; --panel2:#0f1620; --border:#1f2a38;
  --text:#e8eef6; --muted:#9fb0c3; --accent:#7dd3fc;
  --r16:16px;
}
*{box-sizing:border-box}
body{
  margin:0; font-family:system-ui,-apple-system,Segoe UI,Roboto,Arial,sans-serif;
  background:var(--bg); color:var(--text);
}
a{color:inherit; text-decoration:none}
a:hover{text-decoration:underline}
.container{max-width:1100px; margin:0 auto; padding:22px}
.header{
  border-bottom:1px solid rgba(31,42,56,.8);
  background:rgba(11,15,20,.88);
  position:sticky; top:0; z-index:10;
  backdrop-filter: blur(10px);
}
.header-inner{max-width:1100px; margin:0 auto; padding:14px 22px; display:flex; justify-content:space-between; align-items:center; gap:12px; flex-wrap:wrap;}
h1{margin:0; font-size:18px}
.sub{margin:4px 0 0; color:var(--muted); font-size:12px}
.btn{
  display:inline-block; padding:10px 12px; border-radius:999px;
  border:1px solid rgba(31,42,56,.9); background:rgba(18,26,36,.7);
  font-size:12px;
}
.btn:hover{border-color: rgba(125,211,252,.35); text-decoration:none}
.grid-btns{display:grid; grid-template-columns: repeat(auto-fill, minmax(200px,1fr)); gap:12px; margin-top:18px;}
.bigbtn{
  padding:16px 14px; border-radius:16px; border:1px solid rgba(31,42,56,.9);
  background:rgba(18,26,36,.86);
  display:flex; flex-direction:column; gap:8px;
}
.bigbtn .t{font-weight:800}
.bigbtn .d{color:var(--muted); font-size:12px}
.bigbtn:hover{border-color: rgba(125,211,252,.35); text-decoration:none}

.cards{display:grid; grid-template-columns: repeat(auto-fill, minmax(320px,1fr)); gap:14px; margin-top:16px;}
.card{
  border:1px solid rgba(31,42,56,.9); border-radius:16px; overflow:hidden;
  background:rgba(18,26,36,.86);
}
.thumb{
  height:170px; background:rgba(15,22,32,.85);
  display:flex; align-items:center; justify-content:center;
}
.thumb img{width:100%; height:100%; object-fit:cover; display:block}
.noimg{color:var(--muted); font-size:12px}
.body{padding:12px 12px 14px; display:flex; flex-direction:column; gap:10px}
.title{
  font-weight:800; font-size:14px; line-height:1.35;
  display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; overflow:hidden;
}
.meta{display:flex; justify-content:space-between; align-items:center; gap:10px}
.press{
  color:var(--muted); font-size:12px; max-width:70%;
  white-space:nowrap; overflow:hidden; text-overflow:ellipsis;
  border:1px solid rgba(31,42,56,.8); background:rgba(15,22,32,.6);
  padding:4px 10px; border-radius:999px;
}
.badge{ font-size:11px; color:var(--accent); }
.note{color:var(--muted); font-size:12px; margin-top:14px}
"""

def render_index_html(out_path: Path, generated_at: str, section_counts: Dict[str, int]) -> None:
    btns = []
    for section_name in SECTION_URLS.keys():
        code = section_name.split("_")[0]
        count = section_counts.get(section_name, 0)
        btns.append(f"""
        <a class="bigbtn" href="section_{code}.html">
          <div class="t">{section_name}</div>
          <div class="d">스크랩 {count}건 보기</div>
        </a>
        """.rstrip())

    html = f"""<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>네이버 섹션 스크랩(101~105)</title>
  <style>{common_css()}</style>
</head>
<body>
  <div class="header">
    <div class="header-inner">
      <div>
        <h1>네이버 섹션 스크랩 (101~105)</h1>
        <div class="sub">생성: {generated_at} · 섹션별 CSV + 로컬 대표이미지 다운로드</div>
      </div>
      <div style="display:flex; gap:8px; flex-wrap:wrap;">
        <a class="btn" href="https://news.naver.com/" target="_blank" rel="noopener noreferrer">네이버 뉴스</a>
      </div>
    </div>
  </div>

  <div class="container">
    <div class="grid-btns">
      {''.join(btns)}
    </div>
    <div class="note">
      * CSV는 data/ 폴더에 저장됩니다. 대표이미지는 images/ 폴더에 다운로드되며, 섹션 HTML은 로컬 이미지를 &lt;img&gt;로 태그해 표시합니다.
    </div>
  </div>
</body>
</html>
"""
    out_path.write_text(html, encoding="utf-8")


def render_section_html(out_path: Path, section_name: str, generated_at: str, items: List[ArticleItem]) -> None:
    cards = []
    for it in items:
        thumb_html = (
            f'<img src="{it.image_file}" alt="대표이미지">' if it.image_file else '<div class="noimg">대표이미지 없음</div>'
        )
        cards.append(f"""
        <div class="card">
          <div class="thumb">{thumb_html}</div>
          <div class="body">
            <a class="title" href="{it.article_url}" target="_blank" rel="noopener noreferrer">{escape_html(it.title)}</a>
            <div class="meta">
              <div class="press">{escape_html(it.press)}</div>
              <div class="badge">#{it.rank}</div>
            </div>
          </div>
        </div>
        """.rstrip())

    html = f"""<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape_html(section_name)} · 네이버 스크랩</title>
  <style>{common_css()}</style>
</head>
<body>
  <div class="header">
    <div class="header-inner">
      <div>
        <h1>{escape_html(section_name)}</h1>
        <div class="sub">생성: {generated_at} · data/{csv_filename(section_name)} · images/{escape_html(section_name)}/</div>
      </div>
      <div style="display:flex; gap:8px; flex-wrap:wrap;">
        <a class="btn" href="index.html">← 전체 섹션</a>
        <a class="btn" href="{SECTION_URLS[section_name]}" target="_blank" rel="noopener noreferrer">섹션 원본</a>
      </div>
    </div>
  </div>

  <div class="container">
    <div class="cards">
      {''.join(cards)}
    </div>
    <div class="note">* 이미지는 로컬 폴더에서 로드되며, 카드를 클릭하면 원문(네이버 기사)이 새 탭에서 열립니다.</div>
  </div>
</body>
</html>
"""
    out_path.write_text(html, encoding="utf-8")


def escape_html(s: str) -> str:
    if s is None:
        return ""
    return (
        s.replace("&", "&amp;")
         .replace("<", "&lt;")
         .replace(">", "&gt;")
         .replace('"', "&quot;")
         .replace("'", "&#39;")
    )


def csv_filename(section_name: str) -> str:
    code = section_name.split("_")[0]
    return f"section_{code}.csv"


# =========================
# 메인
# =========================
def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    section_counts: Dict[str, int] = {}

    for section_name, section_url in SECTION_URLS.items():
        print(f"[{section_name}] 섹션 수집 시작: {section_url}")
        code = section_name.split("_")[0]

        # 폴더 준비
        data_dir = OUT_DIR / "data"
        img_dir = OUT_DIR / "images" / safe_slug(section_name)

        # 섹션 목록에서 링크 뽑기
        section_list = parse_section_list(section_url, ITEMS_PER_SECTION)
        time.sleep(SLEEP_BETWEEN_REQUESTS)

        rows: List[ArticleItem] = []
        for i, (_list_title, article_url) in enumerate(section_list, start=1):
            try:
                title, press, image_url = parse_article_page(article_url)
                time.sleep(SLEEP_BETWEEN_REQUESTS)

                # 대표이미지 다운로드
                image_file_abs = ""
                if image_url:
                    image_file_abs = download_image(image_url, img_dir, article_url)
                    time.sleep(SLEEP_BETWEEN_REQUESTS)

                # HTML에서 쓰는 상대경로로 변환 (OUT_DIR 기준)
                image_file_rel = ""
                if image_file_abs:
                    # file_path는 OUT_DIR 하위이므로 상대경로로 맞추기
                    try:
                        image_file_rel = str(Path(image_file_abs).relative_to(OUT_DIR)).replace("\\", "/")
                    except Exception:
                        image_file_rel = image_file_abs.replace("\\", "/")

                rows.append(
                    ArticleItem(
                        section=section_name,
                        rank=i,
                        title=title or _list_title,
                        press=press or "",
                        article_url=article_url,
                        image_url=image_url or "",
                        image_file=image_file_rel,
                        scraped_at=generated_at,
                    )
                )
                print(f"  - #{i:02d} OK: {rows[-1].title[:40]}")

            except Exception as e:
                print(f"  - #{i:02d} FAIL: {article_url} ({e})")

        # CSV 저장
        csv_path = data_dir / csv_filename(section_name)
        write_csv(csv_path, rows)
        section_counts[section_name] = len(rows)

        # 섹션 HTML 생성
        section_html_path = OUT_DIR / f"section_{code}.html"
        render_section_html(section_html_path, section_name, generated_at, rows)

        print(f"[{section_name}] 완료: CSV={csv_path} / HTML={section_html_path} / IMG={img_dir}")

    # index.html 생성
    render_index_html(OUT_DIR / "index.html", generated_at, section_counts)
    print(f"\nALL DONE ✅  →  {OUT_DIR / 'index.html'} 를 브라우저로 여세요.")


if __name__ == "__main__":
    # 필요 라이브러리:
    # pip install requests beautifulsoup4
    main()
