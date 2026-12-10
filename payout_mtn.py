"""
MTN MoMo Payout - sends money to any MTN Cameroon number.
Ported from the working v1 approval_system.py.
"""
import os, json, uuid, logging
import urllib.request, urllib.error, base64

log = logging.getLogger(__name__)


class MTNPayout:
    def __init__(self):
        self.client_id = os.getenv('MTN_CLIENT_ID', '')
        self.client_secret = os.getenv('MTN_CLIENT_SECRET', '')
        self.subscription_key = os.getenv('MTN_SUBSCRIPTION_KEY', '')
        self.env = os.getenv('MTN_ENV', 'sandbox').lower()
        self.live_enabled = os.getenv('MTN_LIVE_PAYOUT_ENABLED', 'false').lower() == 'true'
        self.token_url = os.getenv('MTN_TOKEN_URL',
            'https://api.mtn.com/oauth/client_credential/accesstoken?grant_type=client_credentials')
        self.withdrawal_url = os.getenv('MTN_WITHDRAWALS_URL', '')
        self.target_env = os.getenv('MTN_TARGET_ENVIRONMENT', 'mtncameroon')

    def send(self, amount: int, currency: str, recipient: str, note: str = 'Agent Farm payout') -> dict:
        """Send money via MTN MoMo."""
        if not self.client_id or not self.client_secret:
            raise RuntimeError("MTN credentials not configured")

        if self.env == 'production' and not self.live_enabled:
            log.warning(f"LIVE payout disabled. Would send {amount} {currency} to {recipient}")
            return {'status': 'simulated', 'amount': amount, 'recipient': recipient}

        if not self.withdrawal_url:
            raise RuntimeError("MTN_WITHDRAWALS_URL not set")

        # Validate recipient
        phone = str(recipient).strip().replace('+', '')
        if not (phone.startswith('237') and len(phone) == 12 and phone.isdigit()):
            raise ValueError(f"Invalid Cameroon number: {phone}")

        # Get access token
        token = self._get_token()

        # Send payout
        reference_id = str(uuid.uuid4())
        payload = json.dumps({
            'amount': str(amount),
            'currency': currency,
            'externalId': f'farm_{uuid.uuid4().hex[:8]}',
            'payee': {'partyIdType': 'MSISDN', 'partyId': phone},
            'payerMessage': note[:160],
            'payeeNote': 'Agent Farm payout'
        }).encode()

        req = urllib.request.Request(
            self.withdrawal_url,
            data=payload,
            headers={
                'Authorization': f'Bearer {token}',
                'Content-Type': 'application/json',
                'Ocp-Apim-Subscription-Key': self.subscription_key,
                'X-Target-Environment': self.target_env,
                'X-Reference-Id': reference_id,
            },
            method='POST'
        )

        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                raw = r.read().decode()
                result = json.loads(raw) if raw else {}
                log.info(f"MTN payout submitted: {amount} {currency} → {phone[-4:]}")
                return {'status': 'submitted', 'reference': reference_id, **result}
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"MTN API error {e.code}: {e.read().decode()[:300]}")

    def _get_token(self) -> str:
        credentials = base64.b64encode(
            f"{self.client_id}:{self.client_secret}".encode()
        ).decode()

        req = urllib.request.Request(
            self.token_url,
            data=b'',
            headers={
                'Authorization': f'Basic {credentials}',
                'Content-Type': 'application/x-www-form-urlencoded'
            },
            method='POST'
        )
        with urllib.request.urlopen(req, timeout=20) as r:
            data = json.loads(r.read().decode())

        token = data.get('access_token')
        if not token:
            raise RuntimeError("Failed to get MTN access token")
        return token

    def approve(self, proposal_id: str) -> dict:
        """Manual approve hook from dashboard."""
        return {'proposal_id': proposal_id, 'status': 'approved'}
