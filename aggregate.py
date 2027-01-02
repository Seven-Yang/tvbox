import hashlib, json, re, sys, urllib.parse, urllib.request

SOURCES = [
    ("肥猫", "http://xn--z7x900a.net/tv"),
    ("王二小", "https://d.kstore.dev/download/9280/wex.json"),
    ("老刘备", "https://raw.liucn.cc/box/m.json"),
]

# Jar fingerprint pinning (pinned 2027-01-02, verified against live files).
# A source whose spider md5 is not in its pinned set is isolated entirely
# (all its sites dropped, a warning site is emitted) until a human re-pins.
# Per-site jars whose md5 is not pinned are dropped with their sites.
# URL rotation with identical content (same md5) is allowed.
PINNED_SPIDER_MD5 = {
    "肥猫": {"2e31d0d5a96f6af940d1e9f6d926b169"},
    "王二小": {"a04d6d7aaf9256629c06116f457d8901"},
    "老刘备": {"3d161697458ecbcd2651a749db761ba1"},
}
PINNED_SITE_JAR_MD5 = {
    "fc692ca5f9fa2dfa443f96c37edaa81a",  # 老刘备 HCCX.jar
    "888a64f65aab54892980ded5c6da9a6e",  # 老刘备 Panda.jar / P4.jar
    "bb155c3f0133bbce4756ad52003f5968",  # 老刘备 c.jar
    "a21ea6f5dd3b5f922b3a7f54d3bd0f16",  # 老刘备 XYQH.jar
    "6120d08f4eb1edce507bfcd1b339c482",  # 老刘备 xyq.jar
    "5c5116c70e15343433c8480c3b448408",  # 老刘备 XBPQ.jar
    "332d0e5a28640ee88589390ad4a23a39",  # 老刘备 Token.jar
    "9060b67dfec8782aca6e79ba17c0979b",  # 老刘备 app.jar
}

_jar_md5_cache = {}

def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "okhttp/3.15"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()

def jar_md5(url):
    """Download a jar and return its md5, or None on failure. Cached per run."""
    if url not in _jar_md5_cache:
        try:
            _jar_md5_cache[url] = hashlib.md5(fetch(url)).hexdigest()
        except Exception:
            _jar_md5_cache[url] = None
    return _jar_md5_cache[url]

def parse_jar(spec, base_url):
    """'url;md5;xxxx' or 'url' -> (absolute_url, declared_md5_or_None)."""
    if not spec or not isinstance(spec, str):
        return None, None
    parts = spec.split(";md5;")
    url = urllib.parse.urljoin(base_url, parts[0].strip())
    declared = parts[1].strip().lower() if len(parts) > 1 else None
    return url, declared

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

        # --- spider fingerprint gate: isolate the whole source on mismatch
        spider_url, declared = parse_jar(cfg.get("spider"), url)
        actual = jar_md5(spider_url) if spider_url else None
        if (not spider_url or not declared or actual != declared
                or declared not in PINNED_SPIDER_MD5.get(name, set())):
            report.append(
                f"{name}: spider指纹未通过(declared={declared} actual={actual})，整源隔离")
            merged_sites.append({
                "key": f"__warn_{name}", "type": 1,
                "name": f"[警告] {name} jar指纹变更已隔离，待复核",
                "api": "http://127.0.0.1/",
            })
            continue
        spider = f"{spider_url};md5;{declared}"
        if main_spider is None:
            main_spider = spider

        n = dropped_jar = dropped_bad = 0
        for s in cfg.get("sites", []):
            key = s.get("key") or s.get("name")
            if not key or not s.get("api"):
                dropped_bad += 1; continue
            if key in seen:
                continue
            s = dict(s)
            if s.get("type") == 1:
                s.pop("jar", None)  # type1 = plain HTTP API, needs no jar
            else:
                jar_url, jar_declared = parse_jar(s.get("jar"), url)
                if jar_url is None:
                    s["jar"] = spider  # inherit verified source spider
                else:
                    m = jar_md5(jar_url)
                    if (m is None or m not in PINNED_SITE_JAR_MD5
                            or (jar_declared and jar_declared != m)):
                        dropped_jar += 1; continue
                    s["jar"] = f"{jar_url};md5;{m}"
            seen.add(key)
            s["name"] = f"[{name}] {s.get('name', key)}"
            merged_sites.append(s); n += 1
        if dropped_jar:
            merged_sites.append({
                "key": f"__warn_jar_{name}", "type": 1,
                "name": f"[警告] {name} {dropped_jar}站jar指纹未钉已剔除，待复核",
                "api": "http://127.0.0.1/",
            })

        n_live = dropped_live = 0
        for lv in cfg.get("lives", []):
            lv = dict(lv)
            raw_url = lv.get("url") or ""
            if raw_url and not raw_url.startswith("http"):
                # relative live URL: absolutize and verify it actually exists
                abs_url = urllib.parse.urljoin(url, raw_url)
                try:
                    fetch(abs_url)
                except Exception:
                    dropped_live += 1; continue
                lv["url"] = abs_url
            lk = lv.get("name") or lv.get("url")
            if lk and lk not in seen_live:
                seen_live.add(lk); lives.append(lv); n_live += 1
        report.append(
            f"{name}: +{n} 站 (jar剔除{dropped_jar} 坏站{dropped_bad}), "
            f"+{n_live} 直播 (失效剔除{dropped_live})")

    out = {"spider": main_spider, "sites": merged_sites, "lives": lives,
           "wallpaper": "https://深色壁纸.xxooo.cf/"}
    with open(sys.argv[1] if len(sys.argv) > 1 else "merged.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)
    print("\n".join(report))
    print(f"合计 {len(merged_sites)} 站, {len(lives)} 组直播")

if __name__ == "__main__":
    main()
