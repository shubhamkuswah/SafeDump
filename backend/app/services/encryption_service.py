"""
Streaming authenticated encryption (AES-256-GCM) for database backup archives.

File format ("SFDENC01"):
  - 8 bytes:  magic header b"SFDENC01"
  - 16 bytes: random HKDF salt (unique 256-bit key derived per file)
  - 8 bytes:  random nonce prefix (combined with 4-byte chunk counter -> 96-bit GCM nonce)
  - Repeated frames until EOF:
      - 4 bytes: big-endian uint32 ciphertext length (includes 16-byte GCM tag)
      - N bytes: AES-256-GCM ciphertext + tag
        AAD = magic (8) || salt (16) || chunk_index (4 BE) || is_final (1 byte: 0x01 or 0x00)

Uses constant ~64 KiB memory regardless of dump size and protects against
bit-flipping, chunk reordering, truncation, and substitution.
"""
import hashlib
import os
import struct

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.config import settings

MAGIC = b"SFDENC01"
_SALT_LEN = 16
_NONCE_PREFIX_LEN = 8
_HEADER_LEN = len(MAGIC) + _SALT_LEN + _NONCE_PREFIX_LEN
_CHUNK_SIZE = 64 * 1024  # 64 KiB plaintext chunks


def _master_key_bytes() -> bytes:
    """Derive a 32-byte master key from ENCRYPTION_KEY (or SECRET_KEY in dev)."""
    source = (settings.ENCRYPTION_KEY or settings.SECRET_KEY).encode("utf-8")
    return hashlib.sha256(source).digest()


def _derive_file_key(salt: bytes) -> bytes:
    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        info=b"safedump-backup-archive-v1",
    )
    return hkdf.derive(_master_key_bytes())


def _chunk_nonce(nonce_prefix: bytes, chunk_index: int) -> bytes:
    return nonce_prefix + struct.pack(">I", chunk_index)


def _chunk_aad(salt: bytes, chunk_index: int, is_final: bool) -> bytes:
    return MAGIC + salt + struct.pack(">IB", chunk_index, 1 if is_final else 0)


def encrypt_file(input_path: str, output_path: str, chunk_size: int = _CHUNK_SIZE) -> None:
    """Stream-encrypt input_path to output_path using chunked AES-256-GCM."""
    salt = os.urandom(_SALT_LEN)
    nonce_prefix = os.urandom(_NONCE_PREFIX_LEN)
    aesgcm = AESGCM(_derive_file_key(salt))

    with open(input_path, "rb") as f_in, open(output_path, "wb") as f_out:
        f_out.write(MAGIC + salt + nonce_prefix)

        chunk_index = 0
        current = f_in.read(chunk_size)
        if not current:
            # Write a single authenticated empty final chunk for 0-byte files.
            ct = aesgcm.encrypt(
                _chunk_nonce(nonce_prefix, 0),
                b"",
                _chunk_aad(salt, 0, True),
            )
            f_out.write(struct.pack(">I", len(ct)) + ct)
            return

        while current:
            nxt = f_in.read(chunk_size)
            is_final = len(nxt) == 0
            ct = aesgcm.encrypt(
                _chunk_nonce(nonce_prefix, chunk_index),
                current,
                _chunk_aad(salt, chunk_index, is_final),
            )
            f_out.write(struct.pack(">I", len(ct)) + ct)
            current = nxt
            chunk_index += 1


def decrypt_file(input_path: str, output_path: str) -> None:
    """Stream-decrypt an SFDENC01 archive from input_path to output_path."""
    with open(input_path, "rb") as f_in, open(output_path, "wb") as f_out:
        header = f_in.read(_HEADER_LEN)
        if len(header) != _HEADER_LEN or header[: len(MAGIC)] != MAGIC:
            raise ValueError("Invalid encrypted backup header (expected SFDENC01).")

        salt = header[len(MAGIC) : len(MAGIC) + _SALT_LEN]
        nonce_prefix = header[len(MAGIC) + _SALT_LEN : _HEADER_LEN]
        aesgcm = AESGCM(_derive_file_key(salt))

        chunk_index = 0
        saw_final = False

        while True:
            len_bytes = f_in.read(4)
            if not len_bytes:
                break
            if len(len_bytes) != 4:
                raise ValueError("Encrypted backup archive is truncated.")

            (frame_len,) = struct.unpack(">I", len_bytes)
            ct = f_in.read(frame_len)
            if len(ct) != frame_len:
                raise ValueError("Encrypted backup frame is truncated.")

            # Peek ahead by 1 byte to know whether this is the final chunk.
            peek = f_in.read(1)
            is_final = len(peek) == 0
            if peek:
                f_in.seek(-1, os.SEEK_CUR)

            pt = aesgcm.decrypt(
                _chunk_nonce(nonce_prefix, chunk_index),
                ct,
                _chunk_aad(salt, chunk_index, is_final),
            )
            f_out.write(pt)
            chunk_index += 1
            if is_final:
                saw_final = True
                break

        if not saw_final:
            raise ValueError("Encrypted backup archive ended unexpectedly (missing final chunk).")


def decrypt_stream(chunks):
    """
    Generator that decrypts an SFDENC01 byte iterator on the fly.
    Suitable for FastAPI StreamingResponse without buffering the whole file.
    """
    buf = bytearray()
    header_parsed = False
    salt = b""
    nonce_prefix = b""
    aesgcm = None
    chunk_index = 0
    saw_final = False

    def _try_drain(is_eof: bool):
        nonlocal header_parsed, salt, nonce_prefix, aesgcm, chunk_index, saw_final
        out = []

        if not header_parsed:
            if len(buf) < _HEADER_LEN:
                if is_eof:
                    raise ValueError("Invalid or truncated encrypted backup header.")
                return out
            header = bytes(buf[:_HEADER_LEN])
            del buf[:_HEADER_LEN]
            if header[: len(MAGIC)] != MAGIC:
                raise ValueError("Invalid encrypted backup header (expected SFDENC01).")
            salt = header[len(MAGIC) : len(MAGIC) + _SALT_LEN]
            nonce_prefix = header[len(MAGIC) + _SALT_LEN : _HEADER_LEN]
            aesgcm = AESGCM(_derive_file_key(salt))
            header_parsed = True

        while len(buf) >= 4:
            (frame_len,) = struct.unpack(">I", buf[:4])
            needed = 4 + frame_len
            # Wait for at least 1 extra byte (or EOF) so we can verify is_final AAD.
            if len(buf) < needed or (not is_eof and len(buf) == needed):
                break
            ct = bytes(buf[4:needed])
            del buf[:needed]
            is_final = is_eof and len(buf) == 0
            pt = aesgcm.decrypt(
                _chunk_nonce(nonce_prefix, chunk_index),
                ct,
                _chunk_aad(salt, chunk_index, is_final),
            )
            out.append(pt)
            chunk_index += 1
            if is_final:
                saw_final = True
                break

        if is_eof and len(buf) > 0:
            raise ValueError("Encrypted backup archive is truncated.")
        if is_eof and not saw_final:
            raise ValueError("Encrypted backup archive is missing its final frame.")
        return out

    for chunk in chunks:
        if chunk:
            buf.extend(chunk)
            for plaintext in _try_drain(is_eof=False):
                yield plaintext

    for plaintext in _try_drain(is_eof=True):
        yield plaintext
