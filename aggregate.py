import json, re, sys, urllib.request

SOURCES = [
    ("肥猫", "http://xn--z7x900a.net/tv"),
    ("饭太硬", "http://www.xn--sss604efuw.net/tv"),
    ("王二小", "https://d.kstore.dev/download/9280/wex.json"),
    ("老刘备", "https://raw.liucn.cc/box/m.json"),
    ("小盒子4K", "http://xhztv.top/4k.json"),
    ("小盒子单仓", "http://xhztv.top/xhz"),
    ("嗷呜", "https://9763.kstore.vip/aowu.json"),
    ("Easy", "https://15318.kstore.space/easytv.jpg"),
]

def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "okhttp/3.15"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.read()

def extract_json(raw):
    # strip JPEG wrapper / leading comments: find first { that parses
    text = raw.decode("utf-8", "ignore")
    text = re.sub(r"(?m)^\s*//[^\n]*$", "", text)
    text = re.sub(r",\s*([}\]])", r"\1", text)
    for m in re.finditer(r"\{", text):
        try:
            obj, _ = json.JSONDecoder().raw_decode(text[m.start():])
            if isinstance(obj, dict) and ("sites" in obj or "spider" in obj):
                return obj
        except Exception:
            continue
    return None

def main():
    merged_sites, seen, lives, seen_live = [], set(), [], set()
    main_spider, report = None, []
    for name, url in SOURCES:
        try:
            cfg = extract_json(fetch(url))
            if not cfg:
                report.append(f"{name}: 解析失败"); continue
        except Exception as e:
            report.append(f"{name}: 拉取失败 {e}"); continue
        spider = cfg.get("spider")
        if name == "肥猫" and spider:
            main_spider = spider
        n = 0
        for s in cfg.get("sites", []):
            key = s.get("key") or s.get("name")
            if not key or key in seen:
                continue
            seen.add(key)
            s = dict(s)
            s["name"] = f"[{name}] {s.get('name', key)}"
            if spider and "jar" not in s:
                s["jar"] = spider
            merged_sites.append(s); n += 1
        for lv in cfg.get("lives", []):
            lk = lv.get("name") or lv.get("url")
            if lk and lk not in seen_live:
                seen_live.add(lk); lives.append(lv)
        report.append(f"{name}: +{n} 站")
    out = {"spider": main_spider, "sites": merged_sites, "lives": lives,
           "wallpaper": "https://深色壁纸.xxooo.cf/"}
    with open(sys.argv[1] if len(sys.argv) > 1 else "merged.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)
    print("\n".join(report))
    print(f"合计 {len(merged_sites)} 站, {len(lives)} 组直播")

if __name__ == "__main__":
    main()
