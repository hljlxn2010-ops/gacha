# -*- coding: utf-8 -*-
"""
从 Bangumi (bgm.tv) 抓取【游戏角色】，生成抽卡游戏可用的角色数据 + 图片
用法:
    pip install requests beautifulsoup4
    python scrape_bgm_characters.py --max 30
输出:
    images/char_<id>.jpg     角色大图
    characters.js            游戏角色列表（名字+图片路径）
    characters.json          同内容的 JSON 备份
"""
import argparse, json, os, re, sys, time
import requests
from bs4 import BeautifulSoup

BASES = ["https://bgm.tv", "https://bangumi.tv", "https://chii.in"]
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"}
DELAY = 1.5          # 每次请求间隔（秒），别给服务器压力
s = requests.Session(); s.headers.update(UA)

def get(url, **kw):
    for attempt in range(3):
        try:
            r = s.get(url, timeout=20, **kw)
            if r.status_code == 200:
                time.sleep(DELAY)
                return r.text
        except requests.RequestException:
            pass
        time.sleep(3)
    print(f"  ! 获取失败: {url}")
    return None

def find_working_base():
    for b in BASES:
        html = get(b + "/character")
        if html and ("角色" in html or "character" in html.lower()):
            print(f"使用站点: {b}")
            return b, html
    sys.exit("无法访问 Bangumi，请检查网络或稍后重试")

def find_game_filter_url(base, html):
    """在角色页自动找到『游戏』分类筛选链接"""
    soup = BeautifulSoup(html, "html.parser")
    for a in soup.find_all("a", href=True):
        text = a.get_text(strip=True)
        href = a["href"]
        if text in ("游戏", "游戏角色") and "character" in href:
            return requests.compat.urljoin(base, href)
    # 常见 URL 形式兜底
    for guess in ("/character?filter=game", "/character?cat=game",
                  "/character/game", "/character/type/game"):
        u = base + guess
        h = get(u)
        if h and re.search(r"/character/\d+", h):
            print(f"  (通过猜测路径找到游戏筛选页: {guess})")
            return u
    sys.exit("页面上没找到『游戏』分类链接，请把 /character 页面源码发给作者适配")

def parse_characters(html):
    """从列表页解析角色：详情链接 + 缩略图 + 名字"""
    out = {}
    soup = BeautifulSoup(html, "html.parser")
    for a in soup.find_all("a", href=re.compile(r"^/character/\d+")):
        m = re.match(r"^/character/(\d+)", a["href"])
        cid = m.group(1)
        if cid in out:
            continue
        img = a.find("img")
        src = img["src"] if img and img.has_attr("src") else ""
        if src.startswith("//"):
            src = "https:" + src
        name = (img.get("alt", "") if img else "") or a.get_text(strip=True)
        if src or name:
            out[cid] = {"id": cid, "name": name.strip(), "img_small": src}
    return out

def large_img(url):
    """lain.bgm.tv 图片把尺寸段 s/m/g 换成 l 即大图"""
    return re.sub(r"(/pic/crt/)[smg](/)", r"\1l\2", url)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max", type=int, default=30, help="最多抓取角色数")
    ap.add_argument("--pages", type=int, default=10, help="最多翻页数")
    args = ap.parse_args()

    os.makedirs("images", exist_ok=True)
    base, html = find_working_base()
    start = find_game_filter_url(base, html)
    print(f"游戏角色筛选页: {start}")

    chars, seen_pages = {}, set()
    url = start
    for page in range(1, args.pages + 1):
        if url in seen_pages:
            break
        seen_pages.add(url)
        print(f"第 {page} 页: {url}")
        h = get(url)
        if not h:
            break
        found = parse_characters(h)
        chars.update(found)
        print(f"  累计角色: {len(chars)}")
        if len(chars) >= args.max:
            break
        # 找下一页
        soup = BeautifulSoup(h, "html.parser")
        nxt = soup.find("a", string=re.compile(r"下一页|Next", re.I)) \
             or soup.find("a", rel="next")
        if not (nxt and nxt.has_attr("href")):
            break
        url = requests.compat.urljoin(base, nxt["href"])

    chars = dict(list(chars.items())[:args.max])
    print(f"\n共解析到 {len(chars)} 个游戏角色，开始下载图片...")

    result = []
    for i, (cid, c) in enumerate(chars.items(), 1):
        detail = get(f"{base}/character/{cid}")
        if detail:
            soup = BeautifulSoup(detail, "html.parser")
            og = soup.find("meta", property="og:image") \
                 or soup.find("meta", attrs={"name": "og:image"})
            if og and og.has_attr("content"):
                c["img_large"] = og["content"]
                if c["img_large"].startswith("//"):
                    c["img_large"] = "https:" + c["img_large"]
        img_url = c.get("img_large") or large_img(c.get("img_small", ""))
        fname = f"images/char_{cid}.jpg"
        ok = False
        if img_url:
            try:
                r = s.get(img_url, timeout=30)
                if r.status_code == 200 and len(r.content) > 1000:
                    with open(fname, "wb") as f:
                        f.write(r.content)
                    ok = True
                    time.sleep(DELAY)
            except requests.RequestException:
                pass
        if not ok:  # 小图兜底
            fname = c.get("img_small", "")
        # 名字：详情页 <h1>
        if detail:
            soup = BeautifulSoup(detail, "html.parser")
            h1 = soup.find("h1")
            if h1 and h1.get_text(strip=True):
                c["name"] = h1.get_text(strip=True)
        name = re.sub(r"\s+", " ", c.get("name", f"角色{cid}")).strip() or f"角色{cid}"
        result.append({"name": name, "img": fname})
        print(f"  [{i}/{len(chars)}] {name} -> {fname}")

    with open("characters.json", "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    with open("characters.js", "w", encoding="utf-8") as f:
        f.write("// 由 scrape_bgm_characters.py 自动生成\n")
        f.write("const BGM_CHARACTERS = " + json.dumps(result, ensure_ascii=False, indent=2) + ";\n")
    print(f"\n完成！生成 characters.js / characters.json，图片在 images/ 目录")
    print("把这两个产物放到游戏 HTML 旁边，并在 <script> 里加载 characters.js 即可")

if __name__ == "__main__":
    main()
