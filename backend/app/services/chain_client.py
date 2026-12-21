import hashlib
import json
import time
from dataclasses import dataclass
from typing import Any

from web3 import Web3
from web3.exceptions import ContractLogicError

from app.config import Settings

VERDICT_TO_UINT: dict[str, int] = {
    "UNVERIFIED_LIKELY_GENUINE": 0,
    "VERIFIED_AUTHENTIC": 1,
    "SYNTHETIC_DEEPFAKE": 2,
    "TAMPERED": 3,
}
UINT_TO_VERDICT: dict[int, str] = {v: k for k, v in VERDICT_TO_UINT.items()}


class DuplicateMediaHashError(Exception):
    """Raised when SignetRegistry.sealMedia reverts with AlreadyRegistered."""


@dataclass
class ChainSealResult:
    tx_hash: str
    block_number: int | None
    contract_address: str | None
    chain_id: int | None
    on_chain_timestamp: int
    chain_mode: str


@dataclass
class ChainVerifyResult:
    anchored: bool
    media_hash: str
    report_hash: str | None
    ai_spoof_score_bps: int | None
    verdict: str | None
    timestamp: int | None
    submitter: str | None
    revoked: bool
    contract_address: str | None
    chain_mode: str


@dataclass
class ChainRevokeResult:
    tx_hash: str
    revoked: bool
    chain_mode: str


class ChainClient:
    """Web3.py client for SignetRegistry.sol with graceful offline fallback."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._abi, self._artifact_address, self._artifact_chain_id = self._load_artifact()
        self.contract_address = settings.signet_contract_address or self._artifact_address
        req_kwargs: dict[str, Any] = {"timeout": 3}
        if "127.0.0.1" in settings.signet_rpc_url or "localhost" in settings.signet_rpc_url:
            req_kwargs["proxies"] = {"http": "", "https": ""}
        self.w3 = Web3(Web3.HTTPProvider(settings.signet_rpc_url, request_kwargs=req_kwargs))

    def _load_artifact(self) -> tuple[list[dict[str, Any]], str | None, int | None]:
        path = self.settings.signet_contract_artifact_path
        if not path.exists():
            return [], None, None
        data = json.loads(path.read_text(encoding="utf-8"))
        return data.get("abi", []), data.get("address"), data.get("chainId")

    def is_connected(self) -> bool:
        try:
            return bool(self.w3.is_connected())
        except Exception:
            return False

    def _get_contract(self):
        if not self._abi or not self.contract_address:
            return None
        checksum = Web3.to_checksum_address(self.contract_address)
        if not self.w3.eth.get_code(checksum):
            return None
        return self.w3.eth.contract(address=checksum, abi=self._abi)

    def _send_tx(self, fn_call) -> tuple[str, int, int]:
        pk = self.settings.signet_private_key.strip()
        if pk:
            acct = self.w3.eth.account.from_key(pk)
            nonce = self.w3.eth.get_transaction_count(acct.address)
            tx = fn_call.build_transaction(
                {
                    "from": acct.address,
                    "nonce": nonce,
                    "chainId": self.w3.eth.chain_id,
                }
            )
            signed = self.w3.eth.account.sign_transaction(tx, private_key=pk)
            tx_hash = self.w3.eth.send_raw_transaction(signed.raw_transaction)
        else:
            accounts = self.w3.eth.accounts
            if not accounts:
                raise RuntimeError("No unlocked accounts or SIGNET_PRIVATE_KEY configured")
            tx_hash = fn_call.transact({"from": accounts[0]})

        receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash)
        block = self.w3.eth.get_block(receipt["blockNumber"])
        return receipt["transactionHash"].hex(), int(receipt["blockNumber"]), int(block["timestamp"])

    def seal_on_chain(
        self,
        media_hash: str,
        report_hash: str,
        ai_spoof_score_bps: int,
        verdict: str,
    ) -> ChainSealResult:
        verdict_uint = VERDICT_TO_UINT.get(verdict, 0)
        if self.is_connected():
            contract = self._get_contract()
            if contract is not None:
                try:
                    m_bytes = bytes.fromhex(media_hash.removeprefix("0x"))
                    r_bytes = bytes.fromhex(report_hash.removeprefix("0x"))
                    fn_call = contract.functions.sealMedia(
                        m_bytes, r_bytes, int(ai_spoof_score_bps), verdict_uint
                    )
                    tx_hash, block_num, ts = self._send_tx(fn_call)
                    return ChainSealResult(
                        tx_hash=tx_hash if tx_hash.startswith("0x") else f"0x{tx_hash}",
                        block_number=block_num,
                        contract_address=self.contract_address,
                        chain_id=int(self.w3.eth.chain_id),
                        on_chain_timestamp=ts,
                        chain_mode="on_chain",
                    )
                except ContractLogicError as exc:
                    if "AlreadyRegistered" in str(exc):
                        raise DuplicateMediaHashError(media_hash) from exc
                    raise

        # Offline fallback so unit tests and local demos work without a live Hardhat node
        fallback_seed = f"{media_hash}:{report_hash}:{ai_spoof_score_bps}:{verdict}".encode("utf-8")
        synthetic_tx = "0x" + hashlib.sha256(fallback_seed).hexdigest()
        return ChainSealResult(
            tx_hash=synthetic_tx,
            block_number=None,
            contract_address=self.contract_address,
            chain_id=self._artifact_chain_id,
            on_chain_timestamp=int(time.time()),
            chain_mode="offline_fallback",
        )

    def verify_on_chain(self, media_hash: str) -> ChainVerifyResult:
        if self.is_connected():
            contract = self._get_contract()
            if contract is not None:
                m_bytes = bytes.fromhex(media_hash.removeprefix("0x"))
                rec = contract.functions.verifyMedia(m_bytes).call()
                # MediaRecord tuple: (mediaHash, reportHash, aiSpoofScoreBps, verdict, timestamp, submitter, revoked, exists)
                exists = bool(rec[7])
                if not exists:
                    return ChainVerifyResult(
                        anchored=False,
                        media_hash=media_hash,
                        report_hash=None,
                        ai_spoof_score_bps=None,
                        verdict=None,
                        timestamp=None,
                        submitter=None,
                        revoked=False,
                        contract_address=self.contract_address,
                        chain_mode="on_chain",
                    )
                return ChainVerifyResult(
                    anchored=True,
                    media_hash="0x" + rec[0].hex(),
                    report_hash="0x" + rec[1].hex(),
                    ai_spoof_score_bps=int(rec[2]),
                    verdict=UINT_TO_VERDICT.get(int(rec[3]), "UNVERIFIED_LIKELY_GENUINE"),
                    timestamp=int(rec[4]),
                    submitter=str(rec[5]),
                    revoked=bool(rec[6]),
                    contract_address=self.contract_address,
                    chain_mode="on_chain",
                )

        return ChainVerifyResult(
            anchored=False,
            media_hash=media_hash,
            report_hash=None,
            ai_spoof_score_bps=None,
            verdict=None,
            timestamp=None,
            submitter=None,
            revoked=False,
            contract_address=self.contract_address,
            chain_mode="offline_fallback",
        )

    def revoke_on_chain(self, media_hash: str, reason: str) -> ChainRevokeResult:
        if self.is_connected():
            contract = self._get_contract()
            if contract is not None:
                m_bytes = bytes.fromhex(media_hash.removeprefix("0x"))
                fn_call = contract.functions.revokeRecord(m_bytes, reason)
                tx_hash, _, _ = self._send_tx(fn_call)
                return ChainRevokeResult(
                    tx_hash=tx_hash if tx_hash.startswith("0x") else f"0x{tx_hash}",
                    revoked=True,
                    chain_mode="on_chain",
                )

        fallback_seed = f"revoke:{media_hash}:{reason}".encode("utf-8")
        return ChainRevokeResult(
            tx_hash="0x" + hashlib.sha256(fallback_seed).hexdigest(),
            revoked=True,
            chain_mode="offline_fallback",
        )
