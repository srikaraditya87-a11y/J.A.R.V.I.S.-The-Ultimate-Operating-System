from __future__ import annotations

import asyncio
import base64
from dataclasses import dataclass
from datetime import UTC, datetime
import hashlib
import hmac
from pathlib import Path
import secrets
import sqlite3
from uuid import uuid4

try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # type: ignore[import-not-found]

    _HAS_AESGCM = True
except ImportError:
    AESGCM = None
    _HAS_AESGCM = False


class VaultSecurityError(RuntimeError):
    """Raised on authentication tag mismatch, bad key, or policy violation."""


@dataclass(frozen=True)
class VaultRecordMeta:
    vault_key_id: str
    label: str
    cipher_suite: str
    created_at: str
    rotated_at: str | None = None


class CredentialVault:
    """Isolated encrypted secret store producing opaque vault_key_id references."""

    def __init__(
        self,
        vault_path: Path | str,
        master_key: str,
        *,
        production_mode: bool = False,
        allow_stdlib_fallback: bool = True,
    ) -> None:
        if not master_key or len(master_key.strip()) < 16:
            raise VaultSecurityError("JARVIS_MASTER_KEY must be at least 16 characters.")
        if not _HAS_AESGCM and (production_mode or not allow_stdlib_fallback):
            raise VaultSecurityError(
                "AES-256-GCM ('cryptography' package) is required in production mode."
            )

        self._vault_path = str(vault_path)
        self._master_secret = master_key.encode("utf-8")
        self._cipher_suite = "aes-256-gcm" if _HAS_AESGCM else "dev-hmac-sha256-ctr"
        self._conn: sqlite3.Connection | None = None
        self._lock = asyncio.Lock()

    @property
    def cipher_suite(self) -> str:
        return self._cipher_suite

    async def open(self) -> None:
        if self._conn is not None:
            return
        if self._vault_path != ":memory:":
            Path(self._vault_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = await asyncio.to_thread(self._init_db, self._vault_path)

    @staticmethod
    def _init_db(path: str) -> sqlite3.Connection:
        conn = sqlite3.connect(path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS vault_secrets (
                vault_key_id TEXT PRIMARY KEY,
                label TEXT NOT NULL,
                cipher_suite TEXT NOT NULL,
                salt_b64 TEXT NOT NULL,
                nonce_b64 TEXT NOT NULL,
                ciphertext_b64 TEXT NOT NULL,
                tag_b64 TEXT NOT NULL,
                created_at TEXT NOT NULL,
                rotated_at TEXT
            );
            """
        )
        conn.commit()
        return conn

    async def close(self) -> None:
        if self._conn is None:
            return
        async with self._lock:
            conn = self._conn
            self._conn = None
            await asyncio.to_thread(conn.close)

    def _derive_keys(self, salt: bytes) -> tuple[bytes, bytes]:
        material = hashlib.pbkdf2_hmac("sha256", self._master_secret, salt, 120_000, dklen=64)
        return material[:32], material[32:]

    @staticmethod
    def _ctr_keystream(enc_key: bytes, nonce: bytes, length: int) -> bytes:
        chunks: list[bytes] = []
        counter = 0
        produced = 0
        while produced < length:
            block = hashlib.sha256(enc_key + nonce + counter.to_bytes(8, "big")).digest()
            chunks.append(block)
            produced += len(block)
            counter += 1
        return b"".join(chunks)[:length]

    def _encrypt(self, plaintext: bytes, aad: bytes) -> tuple[str, bytes, bytes, bytes, bytes]:
        salt = secrets.token_bytes(16)
        enc_key, mac_key = self._derive_keys(salt)

        if self._cipher_suite == "aes-256-gcm" and AESGCM is not None:
            nonce = secrets.token_bytes(12)
            ct_with_tag = AESGCM(enc_key).encrypt(nonce, plaintext, aad)
            ciphertext, tag = ct_with_tag[:-16], ct_with_tag[-16:]
            return self._cipher_suite, salt, nonce, ciphertext, tag

        nonce = secrets.token_bytes(16)
        stream = self._ctr_keystream(enc_key, nonce, len(plaintext))
        ciphertext = bytes(a ^ b for a, b in zip(plaintext, stream, strict=True))
        tag = hmac.new(mac_key, aad + nonce + ciphertext, hashlib.sha256).digest()
        return self._cipher_suite, salt, nonce, ciphertext, tag

    def _decrypt(
        self,
        cipher_suite: str,
        salt: bytes,
        nonce: bytes,
        ciphertext: bytes,
        tag: bytes,
        aad: bytes,
    ) -> bytes:
        enc_key, mac_key = self._derive_keys(salt)

        if cipher_suite == "aes-256-gcm":
            if AESGCM is None:
                raise VaultSecurityError("Cannot decrypt AES-256-GCM secret without 'cryptography'.")
            try:
                return AESGCM(enc_key).decrypt(nonce, ciphertext + tag, aad)
            except Exception as exc:
                raise VaultSecurityError("AES-256-GCM decryption/authentication failed.") from exc

        if cipher_suite == "dev-hmac-sha256-ctr":
            expected_tag = hmac.new(mac_key, aad + nonce + ciphertext, hashlib.sha256).digest()
            if not hmac.compare_digest(expected_tag, tag):
                raise VaultSecurityError("Ciphertext integrity check failed (tampered or wrong key).")
            stream = self._ctr_keystream(enc_key, nonce, len(ciphertext))
            return bytes(a ^ b for a, b in zip(ciphertext, stream, strict=True))

        raise VaultSecurityError(f"Unsupported cipher suite '{cipher_suite}'.")

    def _require_conn(self) -> sqlite3.Connection:
        if self._conn is None:
            raise RuntimeError("CredentialVault is not open.")
        return self._conn

    async def store_secret(
        self, label: str, secret_value: str, *, vault_key_id: str | None = None
    ) -> VaultRecordMeta:
        key_id = vault_key_id or f"vlt_{uuid4().hex}"
        aad = f"{key_id}:{label}".encode("utf-8")
        suite, salt, nonce, ciphertext, tag = self._encrypt(secret_value.encode("utf-8"), aad)
        now = datetime.now(UTC).isoformat()

        async with self._lock:
            conn = self._require_conn()

            def _write() -> VaultRecordMeta:
                existing = conn.execute(
                    "SELECT created_at FROM vault_secrets WHERE vault_key_id = ?;", (key_id,)
                ).fetchone()
                created_at = str(existing["created_at"]) if existing else now
                rotated_at = now if existing else None
                conn.execute(
                    """
                    INSERT INTO vault_secrets (
                        vault_key_id, label, cipher_suite, salt_b64, nonce_b64,
                        ciphertext_b64, tag_b64, created_at, rotated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(vault_key_id) DO UPDATE SET
                        label = excluded.label,
                        cipher_suite = excluded.cipher_suite,
                        salt_b64 = excluded.salt_b64,
                        nonce_b64 = excluded.nonce_b64,
                        ciphertext_b64 = excluded.ciphertext_b64,
                        tag_b64 = excluded.tag_b64,
                        rotated_at = excluded.rotated_at;
                    """,
                    (
                        key_id,
                        label,
                        suite,
                        base64.b64encode(salt).decode("ascii"),
                        base64.b64encode(nonce).decode("ascii"),
                        base64.b64encode(ciphertext).decode("ascii"),
                        base64.b64encode(tag).decode("ascii"),
                        created_at,
                        rotated_at,
                    ),
                )
                conn.commit()
                return VaultRecordMeta(
                    vault_key_id=key_id,
                    label=label,
                    cipher_suite=suite,
                    created_at=created_at,
                    rotated_at=rotated_at,
                )

            return await asyncio.to_thread(_write)

    async def retrieve_secret(self, vault_key_id: str) -> str:
        async with self._lock:
            conn = self._require_conn()

            def _read() -> sqlite3.Row | None:
                return conn.execute(
                    "SELECT * FROM vault_secrets WHERE vault_key_id = ?;", (vault_key_id,)
                ).fetchone()

            row = await asyncio.to_thread(_read)

        if row is None:
            raise KeyError(f"Secret '{vault_key_id}' not found in vault.")

        aad = f"{row['vault_key_id']}:{row['label']}".encode("utf-8")
        plaintext = self._decrypt(
            cipher_suite=str(row["cipher_suite"]),
            salt=base64.b64decode(row["salt_b64"]),
            nonce=base64.b64decode(row["nonce_b64"]),
            ciphertext=base64.b64decode(row["ciphertext_b64"]),
            tag=base64.b64decode(row["tag_b64"]),
            aad=aad,
        )
        return plaintext.decode("utf-8")

    async def delete_secret(self, vault_key_id: str) -> bool:
        async with self._lock:
            conn = self._require_conn()

            def _del() -> bool:
                cur = conn.execute(
                    "DELETE FROM vault_secrets WHERE vault_key_id = ?;", (vault_key_id,)
                )
                conn.commit()
                return cur.rowcount > 0

            return await asyncio.to_thread(_del)

    async def health_check(self) -> tuple[bool, str]:
        if self._conn is None:
            return False, "CredentialVault is closed."
        return True, f"CredentialVault open ({self._cipher_suite})."
