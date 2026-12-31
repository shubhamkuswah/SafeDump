"""
Zero-dependency Redis backup/restore/verify adapter using RESP2 over TCP.

Exports portable `DUMP`/`PTTL` JSON snapshots (`safedump-redis-v1`) so backups and
restores work identically over TCP against local Docker Redis, Valkey, and managed
Redis services where replication (`--rdb`) is disabled.
"""
import base64
import json
import socket
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple

REDIS_SNAPSHOT_FORMAT = "safedump-redis-v1"


def parse_redis_db_index(database_name: str | int | None) -> int:
    """Parse a Redis logical DB index (0..15+). Defaults to 0 when blank."""
    raw = str(database_name or "0").strip()
    if not raw:
        return 0
    if raw.lower().startswith("db"):
        raw = raw[2:].strip()
    try:
        idx = int(raw)
    except ValueError as exc:
        raise ValueError(f"Redis database must be a numeric DB index (e.g. '0'), got '{database_name}'.") from exc
    if idx < 0:
        raise ValueError(f"Redis DB index must be >= 0, got {idx}.")
    return idx


class RespClient:
    """Minimal binary-safe RESP2 TCP client using only the Python standard library."""

    def __init__(self, host: str, port: int = 6379, timeout: int = 15):
        self.sock = socket.create_connection((host, int(port)), timeout=timeout)
        self.sock.settimeout(timeout)
        self._buf = bytearray()

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass

    def __enter__(self) -> "RespClient":
        return self

    def __exit__(self, *_args) -> None:
        self.close()

    def _read_exact(self, n: int) -> bytes:
        while len(self._buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ConnectionError("Unexpected EOF from Redis server.")
            self._buf.extend(chunk)
        data = bytes(self._buf[:n])
        del self._buf[:n]
        return data

    def _read_line(self) -> bytes:
        while True:
            idx = self._buf.find(b"\r\n")
            if idx != -1:
                line = bytes(self._buf[:idx])
                del self._buf[: idx + 2]
                return line
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ConnectionError("Unexpected EOF from Redis server.")
            self._buf.extend(chunk)

    def _read_reply(self) -> Any:
        line = self._read_line()
        if not line:
            raise ConnectionError("Empty reply from Redis server.")
        prefix = chr(line[0])
        payload = line[1:]

        if prefix == "+":
            return payload.decode("utf-8", errors="replace")
        if prefix == "-":
            raise RuntimeError(f"Redis error: {payload.decode('utf-8', errors='replace')}")
        if prefix == ":":
            return int(payload)
        if prefix == "$":
            length = int(payload)
            if length < 0:
                return None
            data = self._read_exact(length)
            self._read_exact(2)  # CRLF
            return data
        if prefix == "*":
            count = int(payload)
            if count < 0:
                return None
            return [self._read_reply() for _ in range(count)]
        raise RuntimeError(f"Unsupported RESP reply prefix: {prefix!r}")

    def execute(self, *args: Any) -> Any:
        parts = [f"*{len(args)}\r\n".encode("ascii")]
        for arg in args:
            raw = arg if isinstance(arg, (bytes, bytearray)) else str(arg).encode("utf-8")
            parts.append(f"${len(raw)}\r\n".encode("ascii"))
            parts.append(raw)
            parts.append(b"\r\n")
        self.sock.sendall(b"".join(parts))
        return self._read_reply()

    def authenticate_and_select(self, username: str = "", password: str = "", db_index: int = 0) -> None:
        if password:
            user = (username or "").strip()
            if user and user.lower() != "default":
                self.execute("AUTH", user, password)
            elif user.lower() == "default":
                self.execute("AUTH", "default", password)
            else:
                self.execute("AUTH", password)
        if db_index:
            self.execute("SELECT", db_index)


def test_redis_connection(
    host: str,
    port: int,
    database_name: str,
    username: str = "",
    password: str = "",
    timeout: int = 10,
) -> Dict[str, Any]:
    """Verify Redis connectivity, authentication, DB selection, and key count."""
    db_index = parse_redis_db_index(database_name)
    with RespClient(host, port, timeout=timeout) as client:
        client.authenticate_and_select(username=username, password=password, db_index=db_index)
        pong = client.execute("PING")
        dbsize = client.execute("DBSIZE")
        version = ""
        try:
            info_raw = client.execute("INFO", "server")
            info_text = info_raw.decode("utf-8", errors="replace") if isinstance(info_raw, bytes) else str(info_raw)
            for line in info_text.splitlines():
                if line.startswith("redis_version:"):
                    version = line.split(":", 1)[1].strip()
                    break
        except Exception:
            pass
        if str(pong).upper() != "PONG":
            return {"success": False, "message": f"Unexpected Redis PING response: {pong}"}
        label = f"Redis {version}" if version else "Redis"
        return {
            "success": True,
            "message": f"Connection successful ({label} · db{db_index} · {dbsize} key(s))",
            "server_version": version or None,
        }


def dump_redis_database(
    host: str,
    port: int,
    database_name: str,
    output_file: str,
    username: str = "",
    password: str = "",
    timeout: int = 60,
) -> int:
    """Snapshot all keys in a Redis DB using SCAN + TYPE + PTTL + DUMP into a JSON file."""
    db_index = parse_redis_db_index(database_name)
    keys_data: List[Dict[str, Any]] = []
    type_counts: Dict[str, int] = {}

    with RespClient(host, port, timeout=timeout) as client:
        client.authenticate_and_select(username=username, password=password, db_index=db_index)
        cursor = b"0"
        seen: set[bytes] = set()
        while True:
            reply = client.execute("SCAN", cursor, "COUNT", 500)
            if not reply or len(reply) != 2:
                break
            cursor = reply[0]
            batch = reply[1] or []
            for raw_key in batch:
                if raw_key in seen:
                    continue
                seen.add(raw_key)
                dump_payload = client.execute("DUMP", raw_key)
                if dump_payload is None:
                    # Key expired or deleted between SCAN and DUMP
                    continue
                pttl = client.execute("PTTL", raw_key)
                key_type = client.execute("TYPE", raw_key)
                key_type_str = key_type.decode("utf-8", errors="replace") if isinstance(key_type, bytes) else str(key_type)
                type_counts[key_type_str] = type_counts.get(key_type_str, 0) + 1
                keys_data.append(
                    {
                        "key_b64": base64.b64encode(raw_key).decode("ascii"),
                        "type": key_type_str,
                        "pttl_ms": int(pttl) if isinstance(pttl, int) and pttl > 0 else 0,
                        "dump_b64": base64.b64encode(dump_payload).decode("ascii"),
                    }
                )
            if cursor in (b"0", "0"):
                break

    snapshot = {
        "format": REDIS_SNAPSHOT_FORMAT,
        "db_index": db_index,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "key_count": len(keys_data),
        "types": type_counts,
        "keys": keys_data,
    }
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(snapshot, f)
    return len(keys_data)


def parse_redis_snapshot_summary(snapshot_path: str) -> Dict[str, Any]:
    """Validate structure and payload integrity of a SafeDump Redis snapshot."""
    try:
        with open(snapshot_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as exc:
        return {"valid": False, "error": f"Invalid JSON snapshot: {exc}", "tables": 0, "keys": 0}

    if not isinstance(data, dict) or data.get("format") != REDIS_SNAPSHOT_FORMAT:
        return {"valid": False, "error": "Missing or unrecognized Redis snapshot format header.", "tables": 0, "keys": 0}

    keys = data.get("keys")
    if not isinstance(keys, list):
        return {"valid": False, "error": "Snapshot 'keys' field is missing or malformed.", "tables": 0, "keys": 0}

    type_counts: Dict[str, int] = {}
    for entry in keys:
        if not isinstance(entry, dict) or "key_b64" not in entry or "dump_b64" not in entry:
            return {"valid": False, "error": "Snapshot contains a malformed key entry.", "tables": 0, "keys": 0}
        try:
            base64.b64decode(entry["key_b64"], validate=True)
            payload = base64.b64decode(entry["dump_b64"], validate=True)
            if len(payload) < 10:
                return {"valid": False, "error": "Serialized RDB value payload is too short.", "tables": 0, "keys": 0}
        except Exception as exc:
            return {"valid": False, "error": f"Corrupted base64 payload in snapshot: {exc}", "tables": 0, "keys": 0}
        ktype = str(entry.get("type", "unknown"))
        type_counts[ktype] = type_counts.get(ktype, 0) + 1

    return {
        "valid": True,
        "format": REDIS_SNAPSHOT_FORMAT,
        "db_index": data.get("db_index", 0),
        "keys": len(keys),
        "tables": len(keys),
        "types": type_counts,
    }


def restore_redis_database(
    snapshot_path: str,
    host: str,
    port: int,
    target_database: str,
    username: str = "",
    password: str = "",
    timeout: int = 60,
) -> int:
    """Restore keys from a SafeDump Redis snapshot via `RESTORE ... REPLACE`."""
    summary = parse_redis_snapshot_summary(snapshot_path)
    if not summary.get("valid"):
        raise RuntimeError(f"Invalid Redis snapshot: {summary.get('error')}")

    with open(snapshot_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    db_index = parse_redis_db_index(target_database)
    restored = 0
    with RespClient(host, port, timeout=timeout) as client:
        client.authenticate_and_select(username=username, password=password, db_index=db_index)
        for entry in data["keys"]:
            raw_key = base64.b64decode(entry["key_b64"])
            raw_dump = base64.b64decode(entry["dump_b64"])
            pttl = int(entry.get("pttl_ms") or 0)
            client.execute("RESTORE", raw_key, pttl if pttl > 0 else 0, raw_dump, "REPLACE")
            restored += 1
    return restored


def count_redis_keys(
    host: str,
    port: int,
    database_name: str,
    username: str = "",
    password: str = "",
    timeout: int = 15,
) -> int:
    db_index = parse_redis_db_index(database_name)
    with RespClient(host, port, timeout=timeout) as client:
        client.authenticate_and_select(username=username, password=password, db_index=db_index)
        return int(client.execute("DBSIZE") or 0)


def parse_redis_host_port(host: str, port: int) -> Tuple[str, int]:
    return host.strip(), int(port or 6379)
