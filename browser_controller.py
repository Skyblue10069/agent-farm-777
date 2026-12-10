"""
Browser Controller - gives agents full browser capability.
Uses Playwright headless. Can click, type, scroll, screenshot,
fill forms, upload files, handle popups — everything a phone can do.
"""
import os, logging, time, random
from pathlib import Path

log = logging.getLogger(__name__)

# Temp dir for downloads per agent
DOWNLOADS = Path('/tmp/agent_downloads')
DOWNLOADS.mkdir(exist_ok=True)


class BrowserController:
    def __init__(self, agent_id: str, headless: bool = True):
        self.agent_id = agent_id
        self.headless = headless
        self._playwright = None
        self._browser = None
        self._context = None
        self.page = None
        self._start()

    def _start(self):
        try:
            from playwright.sync_api import sync_playwright
            self._playwright = sync_playwright().start()
            self._browser = self._playwright.chromium.launch(
                headless=self.headless,
                args=[
                    '--no-sandbox',
                    '--disable-setuid-sandbox',
                    '--disable-dev-shm-usage',
                    '--disable-accelerated-2d-canvas',
                    '--disable-gpu',
                    '--window-size=390,844',  # iPhone size
                ]
            )
            self._context = self._browser.new_context(
                viewport={'width': 390, 'height': 844},
                user_agent='Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36',
                accept_downloads=True,
                locale='en-US',
                timezone_id='Africa/Douala',
            )
            self.page = self._context.new_page()
            # Stealth: hide webdriver flag
            self.page.add_init_script("""
                Object.defineProperty(navigator, 'webdriver', { get: () => false });
                Object.defineProperty(navigator, 'plugins', { get: () => [1,2,3] });
            """)
            log.info(f"[{self.agent_id}] Browser started")
        except Exception as e:
            log.error(f"[{self.agent_id}] Browser start failed: {e}")
            self.page = None

    # ── Navigation ───────────────────────────────────────────────────────────

    def goto(self, url: str, wait: str = 'domcontentloaded', timeout: int = 30000):
        if not self.page: return False
        try:
            self.page.goto(url, wait_until=wait, timeout=timeout)
            self._human_pause()
            return True
        except Exception as e:
            log.warning(f"[{self.agent_id}] goto {url} failed: {e}")
            return False

    def wait_for(self, selector: str, timeout: int = 10000):
        if not self.page: return False
        try:
            self.page.wait_for_selector(selector, timeout=timeout)
            return True
        except:
            return False

    # ── Interaction ──────────────────────────────────────────────────────────

    def click(self, selector: str):
        if not self.page: return False
        try:
            self.page.click(selector, timeout=8000)
            self._human_pause(0.3, 0.8)
            return True
        except Exception as e:
            log.warning(f"[{self.agent_id}] click {selector}: {e}")
            return False

    def type(self, selector: str, text: str, clear: bool = True):
        """Type like a human — not instant."""
        if not self.page: return False
        try:
            self.page.click(selector, timeout=8000)
            if clear:
                self.page.fill(selector, '')
            # Type character by character with small delay
            for char in text:
                self.page.keyboard.type(char)
                time.sleep(random.uniform(0.04, 0.12))
            self._human_pause(0.2, 0.6)
            return True
        except Exception as e:
            log.warning(f"[{self.agent_id}] type {selector}: {e}")
            return False

    def fill(self, selector: str, text: str):
        """Fast fill — for forms where speed doesn't matter."""
        if not self.page: return False
        try:
            self.page.fill(selector, text, timeout=8000)
            return True
        except Exception as e:
            log.warning(f"[{self.agent_id}] fill {selector}: {e}")
            return False

    def select(self, selector: str, value: str):
        if not self.page: return False
        try:
            self.page.select_option(selector, value=value, timeout=8000)
            return True
        except Exception as e:
            log.warning(f"[{self.agent_id}] select {selector}: {e}")
            return False

    def scroll_down(self, times: int = 3):
        if not self.page: return
        for _ in range(times):
            self.page.keyboard.press('PageDown')
            time.sleep(random.uniform(0.4, 0.9))

    def scroll_to_bottom(self):
        if not self.page: return
        self.page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        time.sleep(0.5)

    def upload_file(self, selector: str, file_path: str):
        if not self.page: return False
        try:
            self.page.set_input_files(selector, file_path, timeout=10000)
            return True
        except Exception as e:
            log.warning(f"[{self.agent_id}] upload {file_path}: {e}")
            return False

    def press(self, key: str):
        if not self.page: return
        self.page.keyboard.press(key)

    # ── Reading ──────────────────────────────────────────────────────────────

    def get_text(self, selector: str) -> str:
        if not self.page: return ''
        try:
            return self.page.inner_text(selector, timeout=5000).strip()
        except:
            return ''

    def get_value(self, selector: str) -> str:
        if not self.page: return ''
        try:
            return self.page.input_value(selector, timeout=5000)
        except:
            return ''

    def page_text(self) -> str:
        if not self.page: return ''
        try:
            return self.page.inner_text('body')
        except:
            return ''

    def current_url(self) -> str:
        if not self.page: return ''
        try:
            return self.page.url
        except:
            return ''

    def has_element(self, selector: str) -> bool:
        if not self.page: return False
        try:
            return self.page.locator(selector).count() > 0
        except:
            return False

    def screenshot(self, name: str = '') -> str:
        """Take a screenshot, return path."""
        if not self.page: return ''
        try:
            path = str(DOWNLOADS / f"{self.agent_id}_{name or 'screen'}.png")
            self.page.screenshot(path=path, full_page=False)
            return path
        except:
            return ''

    # ── Cookies / storage ────────────────────────────────────────────────────

    def save_session(self, platform: str):
        """Save cookies so agent stays logged in."""
        if not self._context: return
        try:
            path = DOWNLOADS / f"{self.agent_id}_{platform}_session.json"
            cookies = self._context.cookies()
            path.write_text(__import__('json').dumps(cookies))
        except Exception as e:
            log.warning(f"[{self.agent_id}] save session {platform}: {e}")

    def load_session(self, platform: str) -> bool:
        """Load saved cookies — stay logged in between cycles."""
        if not self._context: return False
        try:
            path = DOWNLOADS / f"{self.agent_id}_{platform}_session.json"
            if not path.exists(): return False
            cookies = __import__('json').loads(path.read_text())
            self._context.add_cookies(cookies)
            return True
        except:
            return False

    # ── Email via temp mail ──────────────────────────────────────────────────

    def get_temp_email(self) -> dict:
        """Get a free temp email address for signups."""
        import urllib.request
        try:
            with urllib.request.urlopen('https://api.guerrillamail.com/ajax.php?f=get_email_address', timeout=10) as r:
                data = __import__('json').loads(r.read().decode())
                return {
                    'email': data.get('email_addr', ''),
                    'sid_token': data.get('sid_token', '')
                }
        except Exception as e:
            log.warning(f"Temp email failed: {e}")
            # Fallback: Mailinator (public inbox, no signup needed)
            import uuid
            addr = f"agentfarm{uuid.uuid4().hex[:8]}@mailinator.com"
            return {'email': addr, 'sid_token': ''}

    def check_temp_email(self, sid_token: str, timeout: int = 60) -> str:
        """Poll for verification email, return body text."""
        import urllib.request
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                url = f'https://api.guerrillamail.com/ajax.php?f=check_email&sid_token={sid_token}&seq=0'
                with urllib.request.urlopen(url, timeout=10) as r:
                    data = __import__('json').loads(r.read().decode())
                    emails = data.get('list', [])
                    if emails:
                        mail_id = emails[0].get('mail_id')
                        fetch_url = f'https://api.guerrillamail.com/ajax.php?f=fetch_email&id={mail_id}&sid_token={sid_token}'
                        with urllib.request.urlopen(fetch_url, timeout=10) as r2:
                            mail = __import__('json').loads(r2.read().decode())
                            return mail.get('mail_body', '')
            except:
                pass
            time.sleep(5)
        return ''

    # ── Utils ────────────────────────────────────────────────────────────────

    def _human_pause(self, min_s: float = 0.5, max_s: float = 1.5):
        time.sleep(random.uniform(min_s, max_s))

    def close(self):
        try:
            if self._browser: self._browser.close()
            if self._playwright: self._playwright.stop()
        except:
            pass
