import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin

URL = "https://news.naver.com/section/105"
BASE = "https://news.naver.com"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8",
    "Referer": "https://news.naver.com/",
}

def fetch_html(url: str) -> str:
    with requests.Session() as s:
        res = s.get(url, headers=HEADERS, timeout=10)
        res.raise_for_status()
        return res.text

def find_headline_container(soup: BeautifulSoup):
    """'헤드라인 뉴스' 텍스트가 포함된 제목 요소를 찾아 주변 컨테이너(div/section)를 반환."""
    heading = soup.find(
        lambda t: t.name in ("h2", "h3", "strong", "span")
        and "헤드라인" in t.get_text(strip=True)
    )
    if not heading:
        return None
    return heading.find_parent(["div", "section"])

def parse_items(container: BeautifulSoup):
    """컨테이너 안에서 기사 아이템 블록을 선택자로 찾아 반환(fallback 포함)."""
    selectors = [
        "li.sa_item",
        "div.sa_itm_flex",
        "div.sa_item_flex",
    ]
    for sel in selectors:
        items = container.select(sel)
        if items:
            return items
    return []

def extract_headline(item):
    """기사 아이템에서 제목/링크/신문사/이미지 URL을 안전하게 추출."""
    # 제목 요소(여러 케이스 대응)
    title_el = (
        item.select_one(".sa_text_strong")
        or item.select_one("a.sa_text_title")
        or item.select_one("a")
    )
    title = title_el.get_text(strip=True) if title_el else ""

    # 링크(안전하게)
    link = ""
    if title_el and title_el.name == "a":
        link = title_el.get("href", "")
    else:
        a = item.select_one("a")
        link = a.get("href", "") if a else ""
    link = urljoin(BASE, link)

    # 신문사(언론사)
    press_el = (
        item.select_one(".sa_text_press")
        or item.select_one("em.sa_text_press")
        or item.select_one(".press")
    )
    press = press_el.get_text(strip=True) if press_el else ""

    # 이미지 URL(lazy-load 대응)
    img_el = item.select_one("img")
    img_url = ""
    if img_el:
        img_url = (
            img_el.get("data-src")
            or img_el.get("data-original")
            or img_el.get("src")
            or ""
        )
        img_url = urljoin(BASE, img_url)

    return {
        "title": title,
        "press": press,
        "image": img_url,
        "link": link,
    }

def crawl_headlines(limit: int = 10):
    html = fetch_html(URL)
    soup = BeautifulSoup(html, "html.parser")

    # 1) 헤드라인 섹션 컨테이너를 먼저 찾기
    container = find_headline_container(soup)
    items = parse_items(container) if container else []

    # 2) 헤드라인 섹션을 못 찾으면: 페이지 전체에서 상단 기사 일부를 fallback
    if not items:
        items = soup.select("li.sa_item, div.sa_itm_flex, div.sa_item_flex")

    results = []
    for item in items:
        data = extract_headline(item)
        if data["title"]:  # 제목이 있는 것만
            results.append(data)
        if len(results) >= limit:
            break
    return results

if __name__ == "__main__":
    headlines = crawl_headlines(limit=10)
    print("수집 개수:", len(headlines))
    for i, h in enumerate(headlines, 1):
        print(f"{i}. {h['title']}")
        print(f"   - press: {h['press']}")
        print(f"   - image: {h['image']}")
        print(f"   - link : {h['link']}\n")
