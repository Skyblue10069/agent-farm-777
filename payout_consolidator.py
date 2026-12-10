"""
Payout Consolidator - sweeps earnings from all agent accounts to your main MTN MoMo.
Flow: Agent earns on Gumroad/Fiverr → USD → converted to XAF → sent to your +237 number.
"""
import logging, os, json, time
import urllib.request, urllib.parse

log = logging.getLogger(__name__)

# Rough XAF/USD rate (update via env or live API)
XAF_PER_USD = float(os.getenv('XAF_PER_USD', '610'))

# Minimum to trigger a payout (avoid micro-transfers)
MIN_PAYOUT_XAF = int(os.getenv('MIN_PAYOUT_XAF', '1000'))


class PayoutConsolidator:
    def __init__(self, mtn_payout, main_account: str):
        self.mtn = mtn_payout
        self.main_account = main_account

    def consolidate(self, agents: list):
        """Check all agents, pull balances, send to main account."""
        if not self.main_account:
            log.warning("No main MTN account set. Set PAYOUT_MOBILE_MONEY_MSISDN.")
            return

        total_xaf = 0

        for agent in agents:
            if not agent.alive:
                continue

            agent_total_usd = sum(
                v for k, v in agent.earnings.items() if k == 'USD'
            )
            agent_total_xaf = sum(
                v for k, v in agent.earnings.items() if k == 'XAF'
            )

            # Convert USD to XAF
            converted = int(agent_total_usd * XAF_PER_USD) + agent_total_xaf
            total_xaf += converted

        log.info(f"Consolidation: total pending {total_xaf} XAF across {len(agents)} agents")

        if total_xaf >= MIN_PAYOUT_XAF:
            self._send_to_main(total_xaf)
            # Reset agent earnings after consolidation
            for agent in agents:
                agent.earnings = {}
        else:
            log.info(f"Below minimum ({MIN_PAYOUT_XAF} XAF), holding funds.")

    def _send_to_main(self, amount_xaf: int):
        """Execute MTN MoMo transfer to main account."""
        log.info(f"Sending {amount_xaf} XAF to {self.main_account[-4:]}")
        try:
            result = self.mtn.send(
                amount=amount_xaf,
                currency='XAF',
                recipient=self.main_account,
                note='Agent Farm consolidation'
            )
            log.info(f"Payout result: {result}")
        except Exception as e:
            log.error(f"Payout failed: {e}")
