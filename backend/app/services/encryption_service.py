"""
Streaming authenticated encryption (AES-256-GCM) for database backup archives.

Supports two backward-compatible formats:
  - "SFDENC01" (single-key legacy header):
      magic(8) || salt(16) || nonce_prefix(8) || frames...
  - "SFDENC02" (multi-key rotation header):
      magic(8) || key_id_len(1) || key_id(K) || salt(16) || nonce_prefix(8) || frames...

Frames:
  uint32 BE ciphertext length (includes 16-byte GCM tag) || AES-256-GCM ciphertext + tag
  AAD = header_prefix || salt(16) || chunk_index(4 BE) || is_final(1: 0x01 or 0x00)
"""
import hashlib
import os
import struct
from typing import Optional

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.services.keyring import parse_keyring

MAGIC = b"SFDENC01"
MAGIC_V2 = b"SFDENC02"
_SALT_LEN = 16
_NONCE_PREFIX_LEN = 8
_V1_HEADER_LEN = len(MAGIC) + _SALT_LEN + _NONCE_PREFIX_LEN
_CHUNK_SIZE = 64 * 1024  # 64 KiB plaintext chunks


def _master_key_bytes(key_material: str) -> bytes:
    return hashlib.sha256(key_material.encode("utf-8")).digest()


def _derive_file_key(salt: bytes, key_material: str) -> bytes:
    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        info=b"safedump-backup-archive-v1",
    )
    return hkdf.derive(_master_key_bytes(key_material))


def _chunk_nonce(nonce_prefix: bytes, chunk_index: int) -> bytes:
    return nonce_prefix + struct.pack(">I", chunk_index)


def _chunk_aad(header_prefix: bytes, salt: bytes, chunk_index: int, is_final: bool) -> bytes:
    return header_prefix + salt + struct.pack(">IB", chunk_index, 1 if is_final else 0)


def _candidate_keys(key_id: Optional[str]) -> list[str]:
    _, _, all_keys, _ = parse_keyring()
    if key_id is not None:
        if key_id not in all_keys:
            raise ValueError(f"Unknown encryption key id '{key_id}'. Add it to ENCRYPTION_KEYS.")
        return [all_keys[key_id]]
    return list(all_keys.values())


def encrypt_file(input_path: str, output_path: str, chunk_size: int = _CHUNK_SIZE) -> None:
    """Stream-encrypt input_path to output_path (uses SFDENC02 when ENCRYPTION_KEYS is set)."""
    primary_id, primary_key, _, rotation_enabled = parse_keyring()
    salt = os.urandom(_SALT_LEN)
    nonce_prefix = os.urandom(_NONCE_PREFIX_LEN)
    aesgcm = AESGCM(_derive_file_key(salt, primary_key))

    if rotation_enabled:
        key_id_bytes = primary_id.encode("utf-8")
        header_prefix = MAGIC_V2 + struct.pack("B", len(key_id_bytes)) + key_id_bytes
    else:
        header_prefix = MAGIC

    with open(input_path, "rb") as f_in, open(output_path, "wb") as f_out:
        f_out.write(header_prefix + salt + nonce_prefix)

        chunk_index = 0
        current = f_in.read(chunk_size)
        if not current:
            ct = aesgcm.encrypt(
                _chunk_nonce(nonce_prefix, 0),
                b"",
                _chunk_aad(header_prefix, salt, 0, True),
            )
            f_out.write(struct.pack(">I", len(ct)) + ct)
            return

        while current:
            nxt = f_in.read(chunk_size)
            is_final = len(nxt) == 0
            ct = aesgcm.encrypt(
                _chunk_nonce(nonce_prefix, chunk_index),
                current,
                _chunk_aad(header_prefix, salt, chunk_index, is_final),
            )
            f_out.write(struct.pack(">I", len(ct)) + ct)
            current = nxt
            chunk_index += 1


def _parse_header_from_file(f_in) -> tuple[bytes, bytes, bytes, Optional[str]]:
    magic = f_in.read(8)
    if magic == MAGIC:
        rest = f_in.read(_SALT_LEN + _NONCE_PREFIX_LEN)
        if len(rest) != _SALT_LEN + _NONCE_PREFIX_LEN:
            raise ValueError("Invalid or truncated SFDENC01 header.")
        return MAGIC, rest[:_SALT_LEN], rest[_SALT_LEN:], None
    if magic == MAGIC_V2:
        klen_raw = f_in.read(1)
        if len(klen_raw) != 1:
            raise ValueError("Invalid or truncated SFDENC02 header.")
        (klen,) = struct.unpack("B", klen_raw)
        if klen < 1 or klen > 32:
            raise ValueError("Invalid key id length in SFDENC02 header.")
        kid_bytes = f_in.read(klen)
        rest = f_in.read(_SALT_LEN + _NONCE_PREFIX_LEN)
        if len(kid_bytes) != klen or len(rest) != _SALT_LEN + _NONCE_PREFIX_LEN:
            raise ValueError("Invalid or truncated SFDENC02 header.")
        header_prefix = MAGIC_V2 + klen_raw + kid_bytes
        return header_prefix, rest[:_SALT_LEN], rest[_SALT_LEN:], kid_bytes.decode("utf-8")
    raise ValueError("Invalid encrypted backup header (expected SFDENC01 or SFDENC02).")


def decrypt_file(input_path: str, output_path: str) -> None:
    """Stream-decrypt an SFDENC01 or SFDENC02 archive from input_path to output_path."""
    with open(input_path, "rb") as f_in:
        header_prefix, salt, nonce_prefix, key_id = _parse_header_from_file(f_in)
        data_offset = f_in.tell()

    candidates = _candidate_keys(key_id)
    last_exc: Optional[Exception] = None

    for key_material in candidates:
        aesgcm = AESGCM(_derive_file_key(salt, key_material))
        try:
            with open(input_path, "rb") as f_in, open(output_path, "wb") as f_out:
                f_in.seek(data_offset)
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

                    peek = f_in.read(1)
                    is_final = len(peek) == 0
                    if peek:
                        f_in.seek(-1, os.SEEK_CUR)

                    pt = aesgcm.decrypt(
                        _chunk_nonce(nonce_prefix, chunk_index),
                        ct,
                        _chunk_aad(header_prefix, salt, chunk_index, is_final),
                    )
                    f_out.write(pt)
                    chunk_index += 1
                    if is_final:
                        saw_final = True
                        break

                if not saw_final:
                    raise ValueError("Encrypted backup archive ended unexpectedly (missing final chunk).")
            return
        except InvalidTag as exc:
            last_exc = exc
            continue

    raise last_exc or InvalidTag()


def decrypt_stream(chunks):
    """
    Generator that decrypts an SFDENC01 or SFDENC02 byte iterator on the fly.
    Tries all keyring keys on SFDENC01 headers when authenticating the first frame.
    """
    buf = bytearray()
    header_parsed = False
    header_prefix = b""
    salt = b""
    nonce_prefix = b""
    candidate_aes: list[AESGCM] = []
    aesgcm: Optional[AESGCM] = None
    chunk_index = 0
    saw_final = False

    def _try_drain(is_eof: bool):
        nonlocal header_parsed, header_prefix, salt, nonce_prefix, candidate_aes, aesgcm, chunk_index, saw_final
        out = []

        if not header_parsed:
            if len(buf) < 8:
                if is_eof:
                    raise ValueError("Invalid or truncated encrypted backup header.")
                return out
            magic = bytes(buf[:8])
            if magic == MAGIC:
                if len(buf) < _V1_HEADER_LEN:
                    if is_eof:
                        raise ValueError("Invalid or truncated SFDENC01 header.")
                    return out
                header_prefix = MAGIC
                salt = bytes(buf[8 : 8 + _SALT_LEN])
                nonce_prefix = bytes(buf[8 + _SALT_LEN : _V1_HEADER_LEN])
                del buf[:_V1_HEADER_LEN]
                candidate_aes = [AESGCM(_derive_file_key(salt, k)) for k in _candidate_keys(None)]
                header_parsed = True
            elif magic == MAGIC_V2:
                if len(buf) < 9:
                    if is_eof:
                        raise ValueError("Invalid or truncated SFDENC02 header.")
                    return out
                klen = buf[8]
                total_hdr = 9 + klen + _SALT_LEN + _NONCE_PREFIX_LEN
                if klen < 1 or klen > 32:
                    raise ValueError("Invalid key id length in SFDENC02 header.")
                if len(buf) < total_hdr:
                    if is_eof:
                        raise ValueError("Invalid or truncated SFDENC02 header.")
                    return out
                header_prefix = bytes(buf[: 9 + klen])
                key_id = bytes(buf[9 : 9 + klen]).decode("utf-8")
                salt = bytes(buf[9 + klen : 9 + klen + _SALT_LEN])
                nonce_prefix = bytes(buf[9 + klen + _SALT_LEN : total_hdr])
                del buf[:total_hdr]
                candidate_aes = [AESGCM(_derive_file_key(salt, k)) for k in _candidate_keys(key_id)]
                header_parsed = True
            else:
                raise ValueError("Invalid encrypted backup header (expected SFDENC01 or SFDENC02).")

        while len(buf) >= 4:
            (frame_len,) = struct.unpack(">I", buf[:4])
            needed = 4 + frame_len
            if len(buf) < needed or (not is_eof and len(buf) == needed):
                break
            ct = bytes(buf[4:needed])
            del buf[:needed]
            is_final = is_eof and len(buf) == 0
            nonce = _chunk_nonce(nonce_prefix, chunk_index)
            aad = _chunk_aad(header_prefix, salt, chunk_index, is_final)

            if aesgcm is None:
                pt = None
                for cand in candidate_aes:
                    try:
                        pt = cand.decrypt(nonce, ct, aad)
                        aesgcm = cand
                        break
                    except InvalidTag:
                        continue
                if pt is None:
                    raise InvalidTag()
            else:
                pt = aesgcm.decrypt(nonce, ct, aad)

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
