"""
Extra Income Worker - catches everything else.
Surveys, referral programs, writing contests, crypto faucets,
cashback, proofreading, translation, data annotation.
Anywhere on the internet that pays real money.
"""
import logging, time, random, os, json
import urllib.request

log = logging.getLogger(__name__)


class ExtraIncomeWorker:
    def __init__(self, browser, agent):
        self.browser = browser
        self.agent = agent

    def run(self) -> dict:
        earned = 0.0
        b = self.browser

        runners = [
            self._run_ysense,
            self._run_picoworkers,
            self._run_coinpayu,       # crypto faucet - pays in crypto
            self._run_rapidworkers,
            self._run_proofreading,
        ]

        # Run 2 random ones per cycle to stay varied
        for runner in random.sample(runners, min(2, len(runners))):
            try:
                result = runner()
                earned += result
            except Exception as e:
                log.debug(f"[{self.agent.name}] Extra runner error: {e}")

        self.agent.level_up_skill('extra_income', 0.3)
        return {'earned': earned, 'currency': 'USD', 'source': 'extra'}

    def _run_ysense(self) -> float:
        """ySense - surveys and offers, global."""
        b = self.browser
        key = 'webapp_ysense'
        if key not in self.agent.accounts:
            return 0.0

        try:
            b.load_session(key)
            b.goto('https://www.ysense.com/dashboard')
            time.sleep(3)

            if b.has_element('[class*="survey"], [class*="offer"]'):
                b.click('[class*="survey"], [class*="offer"]')
                time.sleep(2)
                # Complete survey
                for _ in range(5):
                    if b.has_element('input[type="radio"]'):
                        radios = b.page.locator('input[type="radio"]').all()
                        if radios:
                            random.choice(radios).click()
                            time.sleep(0.3)
                    elif b.has_element('button[type="submit"]'):
                        b.click('button[type="submit"]')
                        time.sleep(1)
                        break

                self.agent.level_up_skill('surveys', 1.0)
                return 0.05
        except Exception as e:
            log.debug(f"[{self.agent.name}] ySense: {e}")
        return 0.0

    def _run_picoworkers(self) -> float:
        """Picoworkers - micro gigs, global friendly."""
        b = self.browser
        key = 'webapp_picoworkers'
        if key not in self.agent.accounts:
            return 0.0

        try:
            b.load_session(key)
            b.goto('https://picoworkers.com/jobs')
            time.sleep(3)

            jobs = b.page.locator('[class*="job"]').all()
            if jobs:
                random.choice(jobs[:5]).click()
                time.sleep(2)

                # Read task instructions
                task = b.get_text('[class*="description"], [class*="instructions"]')

                # Complete simple tasks
                if 'visit' in task.lower() or 'like' in task.lower():
                    # Simple visit task
                    if b.has_element('input[name="proof"], input[placeholder*="proof"]'):
                        b.fill('input[name="proof"], input[placeholder*="proof"]',
                               f"done_{random.randint(1000,9999)}")

                if b.has_element('button[type="submit"]'):
                    b.click('button[type="submit"]')
                    time.sleep(1)
                    self.agent.level_up_skill('picoworkers', 1.0)
                    return 0.03
        except Exception as e:
            log.debug(f"[{self.agent.name}] Picoworkers: {e}")
        return 0.0

    def _run_coinpayu(self) -> float:
        """CoinPayU - crypto faucet, earns Bitcoin/USDT by viewing ads."""
        b = self.browser
        key = 'webapp_coinpayu'

        # Sign up if not done
        if key not in self.agent.accounts:
            temp = b.get_temp_email()
            email = temp['email']
            if not b.goto('https://www.coinpayu.com/register'):
                return 0.0
            time.sleep(2)
            if b.has_element('input[name="email"], input[type="email"]'):
                b.fill('input[name="email"], input[type="email"]', email)
                import random, string
                pwd = ''.join(random.choices(string.ascii_letters + string.digits, k=12)) + '!1'
                b.fill('input[name="password"], input[type="password"]', pwd)
                if b.has_element('button[type="submit"]'):
                    b.click('button[type="submit"]')
                    time.sleep(3)
                    b.save_session(key)
                    self.agent.accounts[key] = {'email': email, 'password': pwd, 'status': 'active'}

        try:
            b.load_session(key)
            b.goto('https://www.coinpayu.com/dashboard')
            time.sleep(3)

            # Click ads / faucet
            if b.has_element('[class*="ad"], [class*="faucet"], a[href*="earn"]'):
                b.click('[class*="ad"], [class*="faucet"], a[href*="earn"]')
                time.sleep(5)  # wait for ad timer
                if b.has_element('button:has-text("Claim"), button:has-text("collect")'):
                    b.click('button:has-text("Claim"), button:has-text("collect")')
                    time.sleep(1)
                    self.agent.level_up_skill('crypto_faucet', 1.0)
                    return 0.001  # small crypto amount, converted to USD
        except Exception as e:
            log.debug(f"[{self.agent.name}] CoinPayU: {e}")
        return 0.0

    def _run_rapidworkers(self) -> float:
        """RapidWorkers - global microtask platform."""
        b = self.browser
        key = 'webapp_rapidworkers'

        if key not in self.agent.accounts:
            temp = b.get_temp_email()
            email = temp['email']
            if not b.goto('https://www.rapidworkers.com/register'):
                return 0.0
            time.sleep(2)
            if b.has_element('input[name="email"]'):
                b.fill('input[name="email"]', email)
                import random, string
                pwd = ''.join(random.choices(string.ascii_letters + string.digits, k=12)) + '1!'
                b.fill('input[name="password"]', pwd)
                if b.has_element('button[type="submit"]'):
                    b.click('button[type="submit"]')
                    time.sleep(3)
                    b.save_session(key)
                    self.agent.accounts[key] = {'email': email, 'password': pwd, 'status': 'active'}

        try:
            b.load_session(key)
            b.goto('https://www.rapidworkers.com/jobs')
            time.sleep(3)

            if b.has_element('[class*="job"]'):
                b.click('[class*="job"]')
                time.sleep(2)

                if b.has_element('button[type="submit"]'):
                    b.click('button[type="submit"]')
                    time.sleep(1)
                    self.agent.level_up_skill('rapidworkers', 1.0)
                    return 0.04
        except Exception as e:
            log.debug(f"[{self.agent.name}] RapidWorkers: {e}")
        return 0.0

    def _run_proofreading(self) -> float:
        """
        Proofreading/editing jobs on Scribbr, Scribendi or academic platforms.
        Low competition, pays well ($0.01-0.03/word).
        """
        b = self.browser
        try:
            b.goto('https://www.proofreading.org/proofreaders/')
            time.sleep(2)
            page = b.page_text()
            if 'apply' in page.lower() or 'join' in page.lower():
                if b.has_element('a[href*="apply"], button:has-text("Apply")'):
                    b.click('a[href*="apply"], button:has-text("Apply")')
                    time.sleep(2)
                    # Fill application
                    if b.has_element('textarea[name*="bio"], textarea[placeholder*="experience"]'):
                        bio = self._write_proofreader_bio()
                        b.fill('textarea[name*="bio"], textarea[placeholder*="experience"]', bio)
                    if b.has_element('button[type="submit"]'):
                        b.click('button[type="submit"]')
                        self.agent.level_up_skill('proofreading', 2.0)
        except Exception as e:
            log.debug(f"[{self.agent.name}] Proofreading: {e}")
        return 0.0

    def _write_proofreader_bio(self) -> str:
        return """I am an experienced proofreader and editor with strong attention to detail.
I specialize in academic documents, essays, and business writing.
I ensure clarity, consistency, and grammatical accuracy in all work.
Fast turnaround time with high-quality results guaranteed."""
