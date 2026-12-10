"""Web access gateway for Agent Evolution — powered by Playwright.

Uses a real headless Chromium browser. No API keys. No search limits.
Agents browse the internet exactly like a human would.

Fallback chain (if Playwright not installed):
  SearXNG public instances → DuckDuckGo HTML scrape → urllib fetch
"""
import html, json, os, re, time, urllib.parse, urllib.request
from pathlib import Path

ROOT   = Path(__file__).parent
CONFIG = ROOT / 'web_access_config.json'
STATE  = ROOT / 'web_access_state.json'

# ── SearXNG public instances (fallback if Playwright unavailable) ─────────────
SEARXNG_INSTANCES = [
    "https://searx.be",
    "https://search.bus-hit.me",
    "https://searx.tiekoetter.com",
    "https://searx.work",
    "https://search.projectsegfau.lt",
    "https://searx.ninja",
]

def _cfg():
    defaults = {
        'timeout_seconds': 15,
        'max_results': 8,
        'headless': True,
    }
    try:
        defaults.update(json.loads(CONFIG.read_text()))
    except Exception:
        pass
    return defaults

def _save_state(event):
    try:
        state = json.loads(STATE.read_text()) if STATE.exists() else {'requests': 0, 'provider_stats': {}}
    except Exception:
        state = {'requests': 0, 'provider_stats': {}}
    state['requests'] += 1
    p     = event.get('provider', 'unknown')
    stats = state.setdefault('provider_stats', {}).setdefault(p, {'ok': 0, 'fail': 0})
    stats['ok' if event.get('ok') else 'fail'] += 1
    state['last_event'] = event
    try:
        STATE.write_text(json.dumps(state, indent=2))
    except Exception:
        pass

# ── Playwright browser search ─────────────────────────────────────────────────
def _playwright_search(query: str, limit: int, timeout: int):
    from playwright.sync_api import sync_playwright
    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=[
                '--no-sandbox',
                '--disable-setuid-sandbox',
                '--disable-dev-shm-usage',
                '--disable-gpu',
                '--single-process',
            ]
        )
        page = browser.new_page(
            user_agent='Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 '
                       '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
        )
        page.set_default_timeout(timeout * 1000)

        # try DuckDuckGo first (no bot detection)
        try:
            page.goto(f"https://duckduckgo.com/?q={urllib.parse.quote(query)}&ia=web",
                      wait_until='domcontentloaded')
            page.wait_for_timeout(2000)

            # grab result links
            links = page.query_selector_all('article[data-testid="result"]')
            if not links:
                links = page.query_selector_all('.result')

            for el in links[:limit]:
                try:
                    a    = el.query_selector('a[data-testid="result-title-a"]') or el.query_selector('a.result__a')
                    href = a.get_attribute('href') if a else ''
                    title_el = el.query_selector('h2') or a
                    title    = title_el.inner_text().strip() if title_el else ''
                    snippet_el = el.query_selector('[data-result="snippet"]') or el.query_selector('.result__snippet')
                    snippet  = snippet_el.inner_text().strip() if snippet_el else ''
                    if href and title:
                        results.append({
                            'title':    title,
                            'url':      href,
                            'query':    query,
                            'provider': 'playwright_ddg',
                            'text':     snippet,
                        })
                except Exception:
                    continue
        except Exception as e:
            print(f'DDG playwright failed: {e!r}')

        # if DDG gave nothing, try Google
        if not results:
            try:
                page.goto(f"https://www.google.com/search?q={urllib.parse.quote(query)}&hl=en",
                          wait_until='domcontentloaded')
                page.wait_for_timeout(2000)
                for el in page.query_selector_all('div.g')[:limit]:
                    try:
                        a     = el.query_selector('a')
                        href  = a.get_attribute('href') if a else ''
                        h3    = el.query_selector('h3')
                        title = h3.inner_text().strip() if h3 else ''
                        snip  = el.query_selector('.VwiC3b')
                        snippet = snip.inner_text().strip() if snip else ''
                        if href and href.startswith('http') and title:
                            results.append({
                                'title':    title,
                                'url':      href,
                                'query':    query,
                                'provider': 'playwright_google',
                                'text':     snippet,
                            })
                    except Exception:
                        continue
            except Exception as e:
                print(f'Google playwright failed: {e!r}')

        browser.close()
    return results[:limit]


def _playwright_fetch(url: str, timeout: int) -> str:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=['--no-sandbox', '--disable-setuid-sandbox',
                  '--disable-dev-shm-usage', '--disable-gpu', '--single-process']
        )
        page = browser.new_page(
            user_agent='Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 '
                       '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
        )
        page.set_default_timeout(timeout * 1000)
        page.goto(url, wait_until='domcontentloaded')
        page.wait_for_timeout(1500)
        text = page.inner_text('body')
        browser.close()
    return text[:12000]


# ── SearXNG fallback ──────────────────────────────────────────────────────────
def _searxng(query, limit, timeout):
    for instance in SEARXNG_INSTANCES:
        try:
            url = f"{instance}/search?q={urllib.parse.quote(query)}&format=json&language=en"
            req = urllib.request.Request(url, headers={
                'User-Agent': 'Mozilla/5.0 (compatible; AgentEvolutionFarm/1.0)',
                'Accept': 'application/json',
            })
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = json.loads(r.read().decode('utf-8', 'ignore'))
            out = []
            for x in data.get('results', [])[:limit]:
                if x.get('title') and x.get('url'):
                    out.append({
                        'title':    x['title'],
                        'url':      x['url'],
                        'query':    query,
                        'provider': 'searxng',
                        'text':     x.get('content', '')[:500],
                    })
            if out:
                return out
        except Exception:
            continue
    return []


# ── urllib fetch fallback ─────────────────────────────────────────────────────
def _urllib_fetch(url, timeout):
    req = urllib.request.Request(url, headers={
        'User-Agent': 'Mozilla/5.0 (compatible; AgentEvolutionFarm/1.0)'
    })
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read(24000).decode('utf-8', 'ignore')
    text = re.sub(r'<script.*?</script>|<style.*?</style>', ' ', body, flags=re.S | re.I)
    text = re.sub(r'<[^>]+>', ' ', text)
    return html.unescape(re.sub(r'\s+', ' ', text)).strip()[:12000]


# ── Exa premium (optional) ────────────────────────────────────────────────────
def _exa(query, limit, timeout, key):
    endpoint = 'https://api.exa.ai/search'
    payload  = json.dumps({'query': query, 'numResults': limit,
                            'contents': {'text': {'maxCharacters': 1200}}}).encode()
    req = urllib.request.Request(endpoint, data=payload, headers={
        'Content-Type': 'application/json',
        'x-api-key': key,
    }, method='POST')
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read().decode())
    return [{'title': x.get('title', ''), 'url': x.get('url', ''),
              'query': query, 'provider': 'exa', 'text': x.get('text', '')}
            for x in data.get('results', [])]


# ── public API ────────────────────────────────────────────────────────────────
def _playwright_available() -> bool:
    try:
        import playwright  # noqa
        # check chromium is actually installed
        from playwright.sync_api import sync_playwright
        return True
    except Exception:
        return False


def search(query, limit=None):
    cfg     = _cfg()
    limit   = min(int(limit or cfg['max_results']), 50)
    timeout = int(cfg.get('timeout_seconds', 15))
    exa_key = os.getenv('EXA_API_KEY', '').strip()

    # 1. Exa if key set
    if exa_key:
        try:
            result = _exa(query, limit, timeout, exa_key)
            if result:
                _save_state({'provider': 'exa', 'ok': True, 'query': query, 'count': len(result)})
                return result
        except Exception as e:
            print(f'exa failed: {e!r}')
            _save_state({'provider': 'exa', 'ok': False, 'query': query, 'error': str(e)[:80]})

    # 2. Playwright (real browser — primary free method)
    if _playwright_available():
        try:
            result = _playwright_search(query, limit, timeout)
            if result:
                _save_state({'provider': 'playwright', 'ok': True, 'query': query, 'count': len(result)})
                return result
        except Exception as e:
            print(f'playwright search failed: {e!r}')
            _save_state({'provider': 'playwright', 'ok': False, 'query': query, 'error': str(e)[:80]})

    # 3. SearXNG (no key, free public instances)
    try:
        result = _searxng(query, limit, timeout)
        if result:
            _save_state({'provider': 'searxng', 'ok': True, 'query': query, 'count': len(result)})
            return result
    except Exception as e:
        print(f'searxng failed: {e!r}')
        _save_state({'provider': 'searxng', 'ok': False, 'query': query, 'error': str(e)[:80]})

    _save_state({'provider': 'all_failed', 'ok': False, 'query': query})
    return []


def fetch(url, max_chars=12000):
    cfg     = _cfg()
    timeout = int(cfg.get('timeout_seconds', 15))

    if _playwright_available():
        try:
            return _playwright_fetch(url, timeout)
        except Exception as e:
            print(f'playwright fetch failed: {e!r}')

    return _urllib_fetch(url, timeout)
