import html
import json
import os
import re
import socket
import time
from collections import Counter, defaultdict
from urllib.parse import urlsplit
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path("public")
HISTORY_FILE = ROOT / "articles.json"
ARTICLES_DIR = ROOT / "articles"
INDEX_FILE = ROOT / "index.html"
LIST_FILE = ROOT / "articles.html"
IMAGE_DIR = ROOT / "images" / "articles"

UNSPLASH_IDS = [
    "photo-1535378273068-9bb67d5beacd",
    "photo-1635070041078-e363dbe005cb",
    "photo-1451187580459-43490279c0fa",
    "photo-1523961131990-5ea7c61b2107",
    "photo-1535223289827-42f1e9919769",
    "photo-1535378620166-273708d44e4c",
    "photo-1618005182384-a83a8bd57fbe",
    "photo-1527443224154-c4a3942d3acf",
    "photo-1581091226825-a6a2a5aee158",
    "photo-1581092160562-40aa08e78837",
    "photo-1526374965328-7f61d4dc18c5",
    "photo-1550751827-4bd374c3f58b",
    "photo-1563013544-824ae1b704d3",
    "photo-1510511459019-5dda7724fd87",
    "photo-1558494949-ef010cbdcc31",
    "photo-1550439062-609e1531270e",
    "photo-1516321318423-f06f85e504b3",
    "photo-1581092795360-fd1ca04f0952",
    "photo-1515879218367-8466d910aaa4",
    "photo-1518770660439-4636190af475",
    "photo-1591799264318-7e6ef8ddb7ea",
    "photo-1587202372775-e229f172b9d7",
    "photo-1591405351990-4726e331f141",
    "photo-1550745165-9bc0b252726f",
    "photo-1581092580497-e0d23cbdf1dc",
    "photo-1581092335878-2d9ff86ca2bf",
    "photo-1581092921461-eab62e97a780",
    "photo-1597733336794-12d05021d510",
    "photo-1485827404703-89b55fcc595e",
    "photo-1521737711867-e3b97375f902",
    "photo-1531482615713-2afd69097998",
    "photo-1522071820081-009f0129c71c",
    "photo-1531297484001-80022131f5a1",
    "photo-1677442136019-21780ecad995",
    "photo-1620712943543-bcc4688e7485",
    "photo-1676299081847-824916de030a",
    "photo-1498050108023-c5249f4df085",
    "photo-1519389950473-47ba0277781c",
    "photo-1504384308090-c894fdcc538d",
    "photo-1504639725590-34d0984388bd",
    "photo-1516321497487-e288fb19713f",
    "photo-1517245386807-bb43f82c33c4",
    "photo-1522542550221-31fd19575a2d",
    "photo-1551288049-bebda4e38f71",
    "photo-1555949963-ff9fe0c870eb",
    "photo-1560472354-b33ff0c44a43",
    "photo-1563206767-5b18f218e8de",
    "photo-1553877522-43269d4ea984",
    "photo-1573164713714-d95e436ab8d6",
    "photo-1573496359142-b8d87734a5a2",
    "photo-1581092334651-ddf26d9a09d0",
    "photo-1581092918056-0c4c3acd3789",
    "photo-1581092160607-ee22621dd758",
    "photo-1593508512255-86ab42a8e620",
    "photo-1593642632823-8f785ba67e45",
]
UNSPLASH_PARAMS = "?auto=format&fit=crop&w=1200&h=675&q=82"
HEADERS = {
    "User-Agent": "TechPulseBot/1.0 (https://techpulseon.site)",
    "Accept": "image/avif,image/webp,image/jpeg,image/*;q=0.9,*/*;q=0.8",
}
API_HEADERS = {
    "User-Agent": "TechPulseBot/1.0 (https://techpulseon.site)",
    "Accept": "application/json",
}

def unsplash_url(photo_id):
    return "https://images.unsplash.com/" + photo_id + UNSPLASH_PARAMS


HTTP_TIMEOUT = 8
API_TIMEOUT = 12
SUPPORTED_MIME_TYPES = {"image/jpeg", "image/png", "image/webp", "image/avif", "image/gif"}
FAILED_URLS = set()
FAILED_DOMAINS = set()
DOMAIN_FAILURES = defaultdict(int)
DROP_COUNTS = Counter()
SOURCE_COUNTS = Counter()

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 TechPulseImageRepair/1.0"
    ),
    "Accept": "image/avif,image/webp,image/apng,image/*;q=0.9,*/*;q=0.8",
}
API_HEADERS = {
    "User-Agent": "TechPulseImageRepair/1.1 (https://techpulseon.site)",
    "Accept": "application/json",
}


def _domain(url):
    return (urlsplit(url).hostname or "").lower()


def _failure_reason(status=None, error=None):
    if status in (403, 404, 429, 503):
        return str(status)
    if status is not None:
        return f"HTTP {status}"
    if isinstance(error, (TimeoutError, socket.timeout)):
        return "timeout"
    if isinstance(error, urllib.error.URLError):
        return "timeout" if isinstance(error.reason, (TimeoutError, socket.timeout)) else "connection"
    return "connection"


def _remember_failed_url(url, reason):
    FAILED_URLS.add(url)
    host = _domain(url)
    if host:
        DOMAIN_FAILURES[host] += 1
        if reason in ("429", "503") or DOMAIN_FAILURES[host] >= 3:
            FAILED_DOMAINS.add(host)


def _mime_supported(content_type):
    return (content_type or "").lower().split(";", 1)[0].strip() in SUPPORTED_MIME_TYPES


def _is_image_signature(data):
    if not data:
        return False
    return (
        data.startswith(b"\xff\xd8\xff")
        or data.startswith(b"\x89PNG\r\n\x1a\n")
        or data.startswith((b"GIF87a", b"GIF89a"))
        or (data.startswith(b"RIFF") and data[8:12] == b"WEBP")
        or (len(data) >= 12 and data[4:8] == b"ftyp" and data[8:12] in (b"avif", b"avis"))
    )


def _request_image(url, method):
    headers = dict(HEADERS)
    if method == "GET":
        headers["Range"] = "bytes=0-2048"
    request = urllib.request.Request(url, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT) as response:
            status = getattr(response, "status", 200)
            mime = response.headers.get("Content-Type", "")
            prefix = response.read(2049) if method == "GET" else b""
            return status, mime, prefix, None
    except urllib.error.HTTPError as exc:
        return exc.code, (exc.headers or {}).get("Content-Type", ""), b"", exc
    except (urllib.error.URLError, TimeoutError, socket.timeout) as exc:
        return None, "", b"", exc
    except Exception as exc:
        return None, "", b"", exc


def is_live_image(url, provider="image"):
    """HEAD first, then a small ranged GET for 403/405/timeouts."""
    if not isinstance(url, str) or not url.startswith("https://"):
        DROP_COUNTS["invalid_url"] += 1
        return False
    if url in FAILED_URLS:
        DROP_COUNTS["cached_url"] += 1
        return False
    host = _domain(url)
    if host in FAILED_DOMAINS:
        DROP_COUNTS["cached_domain"] += 1
        return False

    status, mime, _prefix, error = _request_image(url, "HEAD")
    if status == 200 and _mime_supported(mime):
        return True

    fallback_to_get = (
        status in (403, 405, 501, 503)
        or status is None
        or (status == 200 and not _mime_supported(mime))
    )
    if not fallback_to_get:
        reason = _failure_reason(status, error)
        DROP_COUNTS[reason] += 1
        _remember_failed_url(url, reason)
        return False

    get_status, _get_mime, prefix, get_error = _request_image(url, "GET")
    if get_status in (200, 206) and _is_image_signature(prefix):
        return True

    reason = _failure_reason(get_status, get_error)
    if get_status in (200, 206):
        reason = "invalid_image"
    DROP_COUNTS[reason] += 1
    _remember_failed_url(url, reason)
    print(f"Невалиден {provider} кадър ({reason}): {url}")
    return False


def api_json(url, source="api", retries=1):
    """Retry Wikimedia Commons 429/503 with short exponential backoff."""
    host = _domain(url)
    if host in FAILED_DOMAINS:
        DROP_COUNTS["cached_domain"] += 1
        return {}

    for attempt in range(max(1, retries)):
        request = urllib.request.Request(url, headers=API_HEADERS)
        try:
            with urllib.request.urlopen(request, timeout=API_TIMEOUT) as response:
                if getattr(response, "status", 200) != 200:
                    return {}
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            reason = str(exc.code) if exc.code in (403, 404, 429, 503) else f"HTTP {exc.code}"
            if source == "wikimedia" and exc.code in (429, 503) and attempt + 1 < retries:
                retry_after = (exc.headers or {}).get("Retry-After", "")
                try:
                    delay = min(max(float(retry_after), 0.5), 3.0)
                except (TypeError, ValueError):
                    delay = min(0.75 * (2 ** attempt), 3.0)
                print(
                    f"Wikimedia Commons върна {exc.code}. "
                    f"Повторен опит {attempt + 2}/{retries} след {delay:.1f} сек."
                )
                time.sleep(delay)
                continue
            DROP_COUNTS[reason] += 1
            if source == "wikimedia" and exc.code in (403, 429, 503):
                FAILED_DOMAINS.add(host)
            print(f"{source} API грешка ({reason}): {url}")
            return {}
        except (urllib.error.URLError, TimeoutError, socket.timeout) as exc:
            reason = _failure_reason(error=exc)
            DROP_COUNTS[reason] += 1
            if source == "wikimedia":
                DOMAIN_FAILURES[host] += 1
                if DOMAIN_FAILURES[host] >= 2:
                    FAILED_DOMAINS.add(host)
            print(f"{source} API грешка ({reason}): {exc}")
            return {}
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            DROP_COUNTS["invalid_json"] += 1
            print(f"{source} API върна невалиден JSON: {exc}")
            return {}
    return {}


def recent_image_urls(items):
    """Return URLs only from the supplied repair window, not the full history."""
    return {
        item.get("img")
        for item in items
        if isinstance(item, dict) and isinstance(item.get("img"), str) and item.get("img")
    }


def pixabay_candidates(query):
    key = os.environ.get("PIXABAY_API_KEY", "").strip()
    if not key:
        return []
    endpoint = "https://pixabay.com/api/?" + urllib.parse.urlencode({
        "key": key, "q": query, "image_type": "photo", "orientation": "horizontal",
        "safesearch": "true", "per_page": 50,
    })
    data = api_json(endpoint, source="Pixabay")
    hits = data.get("hits", []) if isinstance(data, dict) else []
    candidates = [
        hit.get("largeImageURL") or hit.get("webformatURL")
        for hit in hits
        if hit.get("imageWidth", 0) >= 800 and hit.get("imageWidth", 0) > hit.get("imageHeight", 0)
    ]
    SOURCE_COUNTS["pixabay_api"] += len(candidates)
    return [url for url in candidates if isinstance(url, str)]


def download_pixabay(url, slug):
    IMAGE_DIR.mkdir(parents=True, exist_ok=True)
    safe_slug = re.sub(r"[^a-zA-Z0-9._-]+", "-", slug).strip(".-") or "article"
    path = IMAGE_DIR / (safe_slug + ".jpg")
    temp_path = path.with_suffix(".jpg.part")
    request = urllib.request.Request(url, headers=HEADERS)
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            status = getattr(response, "status", 200)
            mime = response.headers.get("Content-Type", "")
            data = response.read()
        if status != 200 or not _mime_supported(mime) or not _is_image_signature(data[:32]):
            reason = _failure_reason(status=status) if status != 200 else "invalid_image"
            DROP_COUNTS[reason] += 1
            _remember_failed_url(url, reason)
            raise RuntimeError(f"Pixabay файлът не е валидно изображение ({reason}).")
        temp_path.write_bytes(data)
        temp_path.replace(path)
    except urllib.error.HTTPError as exc:
        reason = _failure_reason(status=exc.code)
        DROP_COUNTS[reason] += 1
        _remember_failed_url(url, reason)
        raise
    except (urllib.error.URLError, TimeoutError, socket.timeout) as exc:
        reason = _failure_reason(error=exc)
        DROP_COUNTS[reason] += 1
        _remember_failed_url(url, reason)
        raise
    finally:
        if temp_path.exists():
            temp_path.unlink()
    return "/" + path.relative_to(ROOT).as_posix()


def commons_candidates(query, limit=50):
    endpoint = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode({
        "action": "query", "generator": "search", "gsrsearch": query,
        "gsrnamespace": 6, "gsrlimit": 50, "prop": "imageinfo",
        "iiprop": "url|size|mime", "iiurlwidth": 1200, "format": "json",
    })
    data = api_json(endpoint, source="wikimedia", retries=3)
    pages = sorted(
        data.get("query", {}).get("pages", {}).values(),
        key=lambda page: page.get("index", 999999),
    )
    found, seen = [], set()
    for page in pages:
        info = (page.get("imageinfo") or [{}])[0]
        mime = info.get("mime", "").lower()
        width, height = info.get("width", 0), info.get("height", 0)
        url = info.get("thumburl") or info.get("url")
        if mime not in SUPPORTED_MIME_TYPES or width < 800 or width <= height:
            continue
        if not isinstance(url, str) or not url.startswith("https://") or url in seen:
            continue
        seen.add(url)
        found.append({"url": url, "mime": mime, "width": width, "height": height})
        if len(found) >= limit:
            break
    SOURCE_COUNTS["wikimedia"] += len(found)
    return found

def replace_meta(content, name, url, prop=False):
    attr = "property" if prop else "name"
    pattern = rf'<meta\s+{attr}=["\']{re.escape(name)}["\']\s+content=["\'][^"\']*["\']\s*/?>'
    tag = f'<meta {attr}="{name}" content="{html.escape(url, quote=True)}">'
    if re.search(pattern, content, re.I):
        return re.sub(pattern, tag, content, count=1, flags=re.I)
    return re.sub(r"</head>", tag + "</head>", content, count=1, flags=re.I)


def local_path_from_url(url):
    if not isinstance(url, str) or not url.startswith("/"):
        return None
    relative = url.split("?", 1)[0].split("#", 1)[0].lstrip("/")
    candidate = (ROOT / relative).resolve()
    try:
        candidate.relative_to(ROOT.resolve())
    except ValueError:
        return None
    return candidate


def is_valid_local_image(path):
    try:
        if not path.is_file() or path.stat().st_size < 16:
            return False
        with path.open("rb") as image_file:
            return _is_image_signature(image_file.read(32))
    except OSError:
        return False


def local_image_candidates():
    if not IMAGE_DIR.exists():
        return []
    candidates = []
    for path in sorted(IMAGE_DIR.rglob("*")):
        if path.is_file() and is_valid_local_image(path):
            candidates.append("/" + path.relative_to(ROOT).as_posix())
    SOURCE_COUNTS["pixabay_local"] += len(candidates)
    return candidates


def _article_slug(item, index):
    return Path(item.get("url", "")).stem or f"article-{index + 1}"


def _source_for_url(url, fallback=""):
    if url.startswith("/images/articles/"):
        return "pixabay_local"
    if "wikimedia" in url or "wikipedia" in url:
        return "wikimedia_commons"
    if "images.unsplash.com" in url:
        return "unsplash_fallback"
    return fallback or "existing_validated"


def _assign_next(pending, assignments, used, url, source):
    while pending and pending[0] in assignments:
        pending.pop(0)
    if not pending:
        return False
    if url in used:
        DROP_COUNTS["duplicate"] += 1
        return False
    index = pending.pop(0)
    assignments[index] = (url, source)
    used.add(url)
    return True


def _report(recent, assignments):
    print("\nОбобщение на кандидатите за изображения:")
    print(
        "  Pixabay (локално): "
        f"{SOURCE_COUNTS['pixabay_local']} налични файла + "
        f"{SOURCE_COUNTS['pixabay_api']} кандидата от API"
    )
    print(f"  Wikimedia Commons: {SOURCE_COUNTS['wikimedia']} кандидата")
    print(f"  Unsplash каталог: {SOURCE_COUNTS['unsplash_catalog']} кандидата")
    other = sum(
        value for key, value in DROP_COUNTS.items()
        if key not in {"403", "404", "429", "duplicate", "timeout"}
    )
    print(
        "Отпаднали кандидати: "
        f"403={DROP_COUNTS['403']}, 404={DROP_COUNTS['404']}, "
        f"429={DROP_COUNTS['429']}, дубликати={DROP_COUNTS['duplicate']}, "
        f"таймаути={DROP_COUNTS['timeout']}, други={other}"
    )
    print(f"Запазени или избрани уникални изображения: {len(assignments)}/{len(recent)}")
    missing = [index for index in range(len(recent)) if index not in assignments]
    if missing:
        print("\nНяма намерен уникален кадър за следните статии. Техните текущи изображения остават непроменени:")
        for index in missing:
            item = recent[index]
            print(f"  - {item.get('title', '(без заглавие)')} | {item.get('url', '(без URL)')}")
    return missing


def main():
    history = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
    if not isinstance(history, list):
        raise RuntimeError("public/articles.json трябва да съдържа JSON списък от статии.")
    recent = history[:30]
    if not recent:
        print("Няма статии за ремонт.")
        return

    # Incremental mode: preserve valid unique images inside this 30-item window.
    # Older articles do not reserve image URLs for this repair run.
    assignments, used, pending = {}, set(), []
    for index, item in enumerate(recent):
        current_url = item.get("img") if isinstance(item, dict) else None
        if isinstance(current_url, str) and current_url:
            local_path = local_path_from_url(current_url)
            if local_path is not None:
                if current_url not in used and is_valid_local_image(local_path):
                    assignments[index] = (current_url, item.get("image_source") or "pixabay_local")
                    used.add(current_url)
                    continue
                if current_url in used:
                    DROP_COUNTS["duplicate"] += 1
            elif current_url.startswith("https://"):
                if current_url in used:
                    DROP_COUNTS["duplicate"] += 1
                elif is_live_image(current_url, provider="existing"):
                    assignments[index] = (
                        current_url,
                        item.get("image_source") or _source_for_url(current_url),
                    )
                    used.add(current_url)
                    continue
        pending.append(index)

    # Reuse previously downloaded local files before making more network calls.
    for local_url in local_image_candidates():
        if not pending:
            break
        _assign_next(pending, assignments, used, local_url, "pixabay_local")

    if pending and os.environ.get("PIXABAY_API_KEY", "").strip():
        for index in list(pending):
            item = recent[index]
            query = item.get("image_query") or item.get("title", "technology")
            for candidate in pixabay_candidates(query):
                if candidate in used:
                    DROP_COUNTS["duplicate"] += 1
                    continue
                if not is_live_image(candidate, provider="Pixabay"):
                    continue
                try:
                    local_url = download_pixabay(candidate, _article_slug(item, index))
                except Exception as exc:
                    print(f"Pixabay изтеглянето е пропуснато за {_article_slug(item, index)}: {exc}")
                    continue
                if local_url in used:
                    DROP_COUNTS["duplicate"] += 1
                    continue
                assignments[index] = (local_url, "pixabay_local")
                used.add(local_url)
                pending.remove(index)
                break

    catalog = list(dict.fromkeys(unsplash_url(photo_id) for photo_id in UNSPLASH_IDS))
    SOURCE_COUNTS["unsplash_catalog"] = len(catalog)
    for url in catalog:
        if not pending:
            break
        if url in used:
            DROP_COUNTS["duplicate"] += 1
            continue
        if is_live_image(url, provider="Unsplash"):
            _assign_next(pending, assignments, used, url, "unsplash_fallback")

    if pending:
        commons_queries = [
            "technology laboratory computer science",
            "semiconductor microchip electronics",
            "artificial intelligence robotics research",
            "cybersecurity data center server",
            "quantum computing laboratory",
        ]
        for query in commons_queries:
            if not pending or "commons.wikimedia.org" in FAILED_DOMAINS:
                break
            for hit in commons_candidates(query, limit=50):
                if not pending:
                    break
                url = hit["url"]
                if url in used:
                    DROP_COUNTS["duplicate"] += 1
                    continue
                if is_live_image(url, provider="Wikimedia Commons"):
                    _assign_next(pending, assignments, used, url, "wikimedia_commons")

    missing = _report(recent, assignments)

    # Check every target HTML file before writing any file.
    updates = {}
    for index, (url, _source) in assignments.items():
        article_url = recent[index].get("url", "")
        article_path = ARTICLES_DIR / Path(article_url).name
        if not article_path.is_file():
            raise FileNotFoundError(f"Липсва HTML файлът за {article_url}: {article_path}")
        updates[article_url] = url

    for index, (url, source) in assignments.items():
        recent[index]["img"] = url
        recent[index]["image_source"] = source

    for article_url, url in updates.items():
        article_path = ARTICLES_DIR / Path(article_url).name
        content = article_path.read_text(encoding="utf-8")
        content = replace_meta(content, "og:image", url, prop=True)
        content = replace_meta(content, "twitter:image", url)
        img_pattern = r'(<img\b[^>]*?\bsrc=["\'])[^"\']+((?:["\']))'
        content, count = re.subn(
            img_pattern, lambda match: match.group(1) + url + match.group(2),
            content, count=1, flags=re.I
        )
        if not count:
            raise RuntimeError(f"Не е намерен основен img елемент в {article_path}")
        article_path.write_text(content, encoding="utf-8")

    if updates:
        page = INDEX_FILE.read_text(encoding="utf-8")

        def update_card(match):
            block = match.group(0)
            for article_url, url in updates.items():
                if article_url in block:
                    return re.sub(
                        r'(<img\b[^>]*?\bsrc=["\'])[^"\']+((?:["\']))',
                        lambda image_match: image_match.group(1) + url + image_match.group(2),
                        block, count=1, flags=re.I
                    )
            return block

        page = re.sub(r"<article\b[\s\S]*?</article>", update_card, page, flags=re.I)
        if 0 in assignments:
            page = replace_meta(page, "og:image", recent[0]["img"], prop=True)
        INDEX_FILE.write_text(page, encoding="utf-8")

        page = LIST_FILE.read_text(encoding="utf-8")
        for index, item in enumerate(recent):
            if index not in assignments:
                continue
            article_url, url = item["url"], item["img"]
            href = re.escape(article_url)
            pattern = re.compile(
                rf'(<a\b[^>]*\bhref=["\']{href}["\'][^>]*>)([\s\S]*?)(</a>)', re.I
            )
            thumb = (
                f'<img class="article-thumb" loading="lazy" width="320" height="180" '
                f'src="{html.escape(url, quote=True)}" '
                f'alt="{html.escape(item.get("title", "TechPulse"), quote=True)}">'
            )
            if pattern.search(page):
                def update_thumb(match):
                    inner = match.group(2)
                    existing = re.compile(
                        r'<img\b(?=[^>]*\bclass=["\'][^"\']*\barticle-thumb\b)[^>]*>', re.I
                    )
                    if existing.search(inner):
                        inner = existing.sub(thumb, inner, count=1)
                    else:
                        inner = thumb + inner
                    return match.group(1) + inner + match.group(3)
                page = pattern.sub(update_thumb, page, count=1)

        if ".article-thumb" not in page:
            page = page.replace(
                "</style>",
                ".article-thumb{display:block;width:100%;aspect-ratio:16/9;object-fit:cover;border-radius:6px;margin:0 0 12px}</style>",
                1
            )
        LIST_FILE.write_text(page, encoding="utf-8")

    HISTORY_FILE.write_text(json.dumps(history, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if missing:
        print(
            f"Инкременталният ремонт приключи: обработени са {len(updates)} статии; "
            f"{len(missing)} остават за следващ опит."
        )
    else:
        print(
            f"Ремонтът приключи успешно: проверени са {len(recent)} уникални снимки, "
            "HTML метаданните, началната страница и архивът са синхронизирани."
        )
if __name__ == "__main__":
    main()
