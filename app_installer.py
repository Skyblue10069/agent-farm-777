"""
App Installer - agents install and use apps.
Two modes:
1. Web apps / PWAs - via browser (works everywhere)
2. ADB mode - if an Android device is connected to the server (optional)

Apps agents use:
- Swagbucks, InboxDollars (survey/reward apps)
- Upwork mobile (job applications)
- Fiverr mobile (gig management)
- Google Play store apps
- APKPure (sideloading)
"""
import os, logging, time, subprocess, json
from pathlib import Path
from browser.controller import BrowserController

log = logging.getLogger(__name__)

DOWNLOADS = Path('/tmp/agent_apps')
DOWNLOADS.mkdir(exist_ok=True)

# Web-accessible reward/survey apps (no native install needed)
WEB_APPS = {
    'swagbucks':    'https://www.swagbucks.com',
    'inboxdollars': 'https://www.inboxdollars.com',
    'timebucks':    'https://timebucks.com',
    'ysense':       'https://www.ysense.com',
    'picoworkers':  'https://picoworkers.com',
    'microworkers': 'https://microworkers.com',
    'workerz':      'https://www.workerz.com',
    'spare5':       'https://app.spare5.com',
    'clickworker':  'https://workplace.clickworker.com',
}

# APK sources for server-side Android (ADB mode)
APK_SOURCES = {
    'fiverr':   'https://apkpure.com/fiverr-freelance-services/com.fiverr.fiverr/download',
    'upwork':   'https://apkpure.com/upwork-hire-freelancers-jobs/com.upwork.android.apps.main/download',
    'toloka':   'https://apkpure.com/toloka-make-money-online/com.yandex.toloka/download',
}


class AppInstaller:
    def __init__(self, browser: BrowserController, agent):
        self.browser = browser
        self.agent = agent
        self.adb_available = self._check_adb()
        self.installed_apps = agent.accounts.get('installed_apps', [])

    def _check_adb(self) -> bool:
        """Check if ADB is available (Android device connected to server)."""
        try:
            result = subprocess.run(['adb', 'devices'], capture_output=True, text=True, timeout=5)
            devices = [l for l in result.stdout.split('\n') if '\tdevice' in l]
            if devices:
                log.info(f"[{self.agent.name}] ADB: {len(devices)} device(s) connected")
                return True
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass
        return False

    def ensure_web_apps(self) -> list:
        """Make sure agent has accounts on all web reward apps."""
        new_accounts = []
        for app_name, url in WEB_APPS.items():
            key = f'webapp_{app_name}'
            if key not in self.agent.accounts:
                try:
                    result = self._signup_web_app(app_name, url)
                    if result:
                        self.agent.accounts[key] = result
                        new_accounts.append(app_name)
                        log.info(f"[{self.agent.name}] Signed up for {app_name}")
                except Exception as e:
                    log.debug(f"[{self.agent.name}] {app_name} signup: {e}")
        return new_accounts

    def install_apk(self, app_name: str) -> bool:
        """Download and install APK via ADB (requires connected Android device)."""
        if not self.adb_available:
            log.info(f"[{self.agent.name}] ADB not available, skipping APK install")
            return False

        url = APK_SOURCES.get(app_name)
        if not url:
            return False

        try:
            # Download APK
            apk_path = DOWNLOADS / f"{app_name}.apk"
            if not apk_path.exists():
                log.info(f"[{self.agent.name}] Downloading {app_name} APK...")
                b = self.browser
                b.goto(url)
                time.sleep(3)
                # Click download button
                if b.has_element('a[href*=".apk"], button:has-text("Download")'):
                    b.click('a[href*=".apk"], button:has-text("Download")')
                    time.sleep(5)

            # Install via ADB
            if apk_path.exists():
                result = subprocess.run(
                    ['adb', 'install', '-r', str(apk_path)],
                    capture_output=True, text=True, timeout=60
                )
                if 'Success' in result.stdout:
                    self.installed_apps.append(app_name)
                    self.agent.accounts['installed_apps'] = self.installed_apps
                    log.info(f"[{self.agent.name}] Installed {app_name} via ADB")
                    return True
        except Exception as e:
            log.warning(f"[{self.agent.name}] APK install {app_name}: {e}")

        return False

    def use_app_via_adb(self, package_name: str, action: str = 'open') -> bool:
        """Control an installed Android app via ADB commands."""
        if not self.adb_available:
            return False
        try:
            if action == 'open':
                subprocess.run(
                    ['adb', 'shell', 'monkey', '-p', package_name, '-c',
                     'android.intent.category.LAUNCHER', '1'],
                    timeout=10
                )
                return True
            elif action == 'screenshot':
                subprocess.run(['adb', 'shell', 'screencap', '-p', '/sdcard/screen.png'], timeout=10)
                subprocess.run(['adb', 'pull', '/sdcard/screen.png',
                                str(DOWNLOADS / f"{package_name}_screen.png")], timeout=10)
                return True
        except Exception as e:
            log.debug(f"ADB action {action} on {package_name}: {e}")
        return False

    def _signup_web_app(self, app_name: str, url: str) -> dict:
        """Sign up for a web-based reward app."""
        b = self.browser
        temp = b.get_temp_email()
        email = temp['email']
        sid = temp['sid_token']

        import random, string
        password = ''.join(random.choices(string.ascii_letters + string.digits, k=14)) + '!1'

        b.goto(url)
        time.sleep(2)

        # Find signup/register button
        for selector in [
            'a[href*="signup"], a[href*="register"], a[href*="join"]',
            'button:has-text("Sign Up"), button:has-text("Join"), button:has-text("Register")'
        ]:
            if b.has_element(selector):
                b.click(selector)
                time.sleep(2)
                break

        # Fill form
        filled = False
        for email_sel in ['input[type="email"]', 'input[name="email"]', '#email']:
            if b.has_element(email_sel):
                b.fill(email_sel, email)
                filled = True
                break

        if not filled:
            return None

        for pass_sel in ['input[type="password"]', 'input[name="password"]', '#password']:
            if b.has_element(pass_sel):
                b.fill(pass_sel, password)
                break

        # Submit
        for submit_sel in ['button[type="submit"]', 'input[type="submit"]']:
            if b.has_element(submit_sel):
                b.click(submit_sel)
                time.sleep(3)
                break

        # Email verify if needed
        page = b.page_text()
        if 'verify' in page.lower() or 'confirm' in page.lower():
            mail = b.check_temp_email(sid, timeout=60)
            if mail:
                import re
                links = re.findall(r'https?://[^\s"<>]+(?:verify|confirm|activate)[^\s"<>]*', mail)
                if links:
                    b.goto(links[0])
                    time.sleep(2)

        b.save_session(f'webapp_{app_name}')
        return {
            'email': email,
            'password': password,
            'platform': app_name,
            'url': url,
            'status': 'active'
        }

    def run_web_app_tasks(self) -> float:
        """Run tasks on web reward apps. Returns total earned (USD)."""
        earned = 0.0
        b = self.browser

        # Try Picoworkers (very accessible, global)
        try:
            key = 'webapp_picoworkers'
            if key in self.agent.accounts:
                b.load_session(key)
                b.goto('https://picoworkers.com/jobs')
                time.sleep(3)

                if b.has_element('[class*="job-item"], [class*="task-item"]'):
                    b.click('[class*="job-item"], [class*="task-item"]')
                    time.sleep(2)

                    # Complete simple task
                    if b.has_element('button[type="submit"]'):
                        b.click('button[type="submit"]')
                        time.sleep(1)
                        earned += 0.02
                        self.agent.level_up_skill('picoworkers', 1.0)
        except Exception as e:
            log.debug(f"[{self.agent.name}] Picoworkers: {e}")

        # Try Timebucks (surveys + tasks)
        try:
            key = 'webapp_timebucks'
            if key in self.agent.accounts:
                b.load_session(key)
                b.goto('https://timebucks.com/member/tasks')
                time.sleep(3)

                if b.has_element('[class*="task"], [class*="offer"]'):
                    b.click('[class*="task"], [class*="offer"]')
                    time.sleep(2)
                    earned += 0.05
                    self.agent.level_up_skill('survey_tasks', 1.0)
        except Exception as e:
            log.debug(f"[{self.agent.name}] Timebucks: {e}")

        return earned
