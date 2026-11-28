"""Steam 价格监控：关注列表持久化、名称解析、降价/目标价判定。

设计边界：
- 只使用 Steam 商店公开接口（国区 CNY），不需要账号或 API Key。
- 每个 AppID 只保留一条关注记录；价格基线来自加入时或上一次成功检查。
- 通知事件先写入 ``pending``，推送成功后由插件确认清除；推送失败下轮重试，
  不会因为一次网络抖动丢掉降价。
- 所有文件操作都在锁内完成，并通过临时文件 + ``os.replace`` 原子替换。
"""

from __future__ import annotations

import copy
import json
import logging
import os
import re
import threading
import unicodedata
import uuid
from datetime import datetime, timezone

try:  # 宿主按包加载；pytest 直接收集插件根目录时退化为顶层模块
    from . import steam
except ImportError:  # pragma: no cover - 仅测试收集模式
    import steam  # type: ignore[no-redef]

_logger = logging.getLogger("N.E.K.O.Plugin_steam_manager.price_watch")

SCHEMA_VERSION = 1
DEFAULT_INTERVAL_MINUTES = 10
MIN_INTERVAL_MINUTES = 2
MAX_INTERVAL_MINUTES = 1440
MAX_WATCHES = 50
_PRICE_EPSILON = 0.005


class PriceWatchError(Exception):
    """可直接转成工具结果的领域错误。"""

    def __init__(self, code: str, message: str, *, candidates: list[dict] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.candidates = candidates or []


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def normalize_title(value: object) -> str:
    """用于名称精确匹配：全半角归一、去空格与商标符号、大小写不敏感。"""
    text = re.sub(r"[™®©]", "", str(value or ""))
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"\s+", " ", text).strip().casefold()
    return text


def effective_price(info: dict | None) -> float | None:
    """返回可用于比较的现价；免费为 0.0，未知为 None。"""
    if not isinstance(info, dict):
        return None
    if info.get("free"):
        return 0.0
    raw = info.get("price_cny")
    if raw is None:
        return None
    try:
        price = float(raw)
    except (TypeError, ValueError):
        return None
    return price if price >= 0 else None


def clamp_interval_minutes(value: object) -> int:
    try:
        minutes = int(value)
    except (TypeError, ValueError):
        return DEFAULT_INTERVAL_MINUTES
    return max(MIN_INTERVAL_MINUTES, min(minutes, MAX_INTERVAL_MINUTES))


def data_dir() -> str:
    """与凭证相同的用户数据目录；测试可通过 STEAM_MANAGER_DATA_DIR 覆盖。"""
    return steam.data_dir()


def default_store_path() -> str:
    return os.path.join(data_dir(), "price_watches.json")


def resolve_game(
    game: str,
    *,
    search=steam.search_store,
    fetch=steam.app_price,
) -> dict:
    """把名称或 AppID 解析成商店价格信息；名称有歧义时要求用户指定。"""
    query = " ".join(str(game or "").split())[:200]
    if not query:
        raise PriceWatchError("NO_GAME", "请提供要监控的游戏名称或 AppID。")

    if query.isascii() and query.isdigit():
        info = fetch(query)
        if not info:
            raise PriceWatchError("NOT_FOUND", f"未找到 AppID {query} 的价格信息（可能不存在或商店接口无数据）。")
        return info

    results = search(query, 8) or []
    results = [r for r in results if isinstance(r, dict) and str(r.get("app_id") or "").isdigit()]
    if not results:
        raise PriceWatchError("NOT_FOUND", f"在 Steam 商店未搜到「{query}」。")

    wanted = normalize_title(query)
    exact = [r for r in results if normalize_title(r.get("name")) == wanted]
    if len(exact) == 1:
        chosen = exact[0]
    elif len(results) == 1:
        chosen = results[0]
    else:
        candidates = [
            {
                "app_id": str(r.get("app_id") or ""),
                "name": str(r.get("name") or ""),
                "price_cny": r.get("price_cny"),
            }
            for r in results[:8]
        ]
        names = "、".join(f"「{c['name']}」（AppID {c['app_id']}）" for c in candidates)
        raise PriceWatchError(
            "AMBIGUOUS",
            f"「{query}」匹配到多个商店结果，请指定其中一个：{names}",
            candidates=candidates,
        )

    app_id = str(chosen.get("app_id") or "").strip()
    info = fetch(app_id)
    if info:
        if not info.get("name"):
            info["name"] = chosen.get("name") or query
        return info
    if chosen.get("price_cny") is not None or chosen.get("free"):
        price = _as_float(chosen.get("price_cny"))
        free = bool(chosen.get("free")) or price == 0.0
        return {
            "app_id": app_id,
            "name": chosen.get("name") or query,
            "price_cny": chosen.get("price_cny"),
            "original_cny": chosen.get("original_cny"),
            "discount": int(chosen.get("discount") or 0),
            "free": free,
            "price_known": price is not None or free,
        }
    raise PriceWatchError("NOT_FOUND", f"找到「{chosen.get('name') or query}」，但商店没有返回价格数据。")


def _clean_text(value: object, limit: int = 120) -> str:
    text = "".join(ch for ch in str(value or "") if ch >= " " and ch != "\x7f")
    return " ".join(text.split())[:limit]


def _as_float(value: object) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


class PriceWatchStore:
    """关注列表的内存状态 + 原子 JSON 持久化。"""

    def __init__(self, path: str | None = None):
        self.path = path or default_store_path()
        self._lock = threading.RLock()
        self._watches: dict[str, dict] = {}
        self._write_blocked = False
        self._load()

    # ---- 持久化 ----

    def _backup_unreadable(self, reason: object) -> None:
        """读取失败时先备份原文件；备份也失败则禁止后续写盘，避免覆盖旧数据。"""
        try:
            os.replace(self.path, self.path + ".bak")
        except OSError as exc:
            self._write_blocked = True
            _logger.warning("备份无法读取的价格关注列表失败，已禁止写盘：%s（原因：%s）", exc, reason)

    def _load(self) -> None:
        if not os.path.isfile(self.path):
            return
        try:
            with open(self.path, encoding="utf-8", errors="replace") as fh:
                raw = json.load(fh)
        except ValueError as exc:
            # 损坏的关注列表不能静默当空表：先备份，下一次保存才覆盖。
            _logger.warning("价格关注列表 JSON 损坏，尝试备份为 .bak：%s", exc)
            self._backup_unreadable(exc)
            return
        except OSError as exc:
            _logger.warning("读取价格关注列表失败，尝试备份为 .bak：%s", exc)
            self._backup_unreadable(exc)
            return
        items = raw.get("watches") if isinstance(raw, dict) else raw
        if not isinstance(items, list):
            _logger.warning("价格关注列表结构无效，忽略本次加载")
            return
        for item in items:
            cleaned = self._normalize_entry(item)
            if cleaned:
                self._watches[cleaned["app_id"]] = cleaned

    @staticmethod
    def _normalize_entry(item: object) -> dict | None:
        if not isinstance(item, dict):
            return None
        app_id = str(item.get("app_id") or "").strip()
        if not (app_id.isascii() and app_id.isdigit()):
            return None
        entry = {
            "app_id": app_id,
            "name": _clean_text(item.get("name")),
            "active": item.get("active") is not False,
            "created_at": str(item.get("created_at") or ""),
            "initial_price_cny": _as_float(item.get("initial_price_cny")),
            "last_price_cny": _as_float(item.get("last_price_cny")),
            "last_original_cny": _as_float(item.get("last_original_cny")),
            "last_discount": int(_as_float(item.get("last_discount")) or 0),
            "lowest_price_cny": _as_float(item.get("lowest_price_cny")),
            "target_price_cny": _as_float(item.get("target_price_cny")),
            "target_notified": bool(item.get("target_notified")),
            "last_checked_at": str(item.get("last_checked_at") or ""),
            "last_error": _clean_text(item.get("last_error"), 180),
            "last_notified_at": str(item.get("last_notified_at") or ""),
            "pending": copy.deepcopy(item.get("pending")) if isinstance(item.get("pending"), dict) else None,
        }
        if entry["target_price_cny"] is not None and entry["target_price_cny"] <= 0:
            entry["target_price_cny"] = None
        return entry

    def _save_locked(self) -> None:
        if getattr(self, "_write_blocked", False):
            raise OSError("价格关注列表读取失败且无法备份，已阻止写盘以免覆盖旧数据")
        directory = os.path.dirname(self.path) or "."
        os.makedirs(directory, exist_ok=True)
        payload = {
            "version": SCHEMA_VERSION,
            "updated_at": _iso_now(),
            "watches": sorted(self._watches.values(), key=lambda w: (w.get("created_at") or "", w["app_id"])),
        }
        temp_path = self.path + ".new"
        with open(temp_path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.replace(temp_path, self.path)
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    def _save_entry_locked(self, app_id: str, snapshot: dict | None) -> None:
        """写盘失败时回滚这一条内存记录，避免内存与磁盘不一致。"""
        try:
            self._save_locked()
        except OSError:
            if snapshot is None:
                self._watches.pop(app_id, None)
            else:
                self._watches[app_id] = snapshot
            raise

    # ---- 查询/变更 ----

    def list(self) -> list[dict]:
        with self._lock:
            return copy.deepcopy(list(self._watches.values()))

    def get(self, app_id: str) -> dict | None:
        with self._lock:
            item = self._watches.get(str(app_id).strip())
            return copy.deepcopy(item) if item else None

    def count(self) -> int:
        with self._lock:
            return len(self._watches)

    def add(self, info: dict, target_price: float | None = None) -> tuple[dict, bool]:
        """加入或更新一条关注，返回 (记录, 是否新建)。"""
        app_id = str(info.get("app_id") or "").strip()
        if not (app_id.isascii() and app_id.isdigit()):
            raise PriceWatchError("NOT_FOUND", "商店没有返回有效 AppID。")
        price = effective_price(info)
        if price is None and not info.get("free"):
            raise PriceWatchError("NO_PRICE", f"「{info.get('name') or app_id}」当前没有可查询的价格，无法监控。")
        with self._lock:
            existing = self._watches.get(app_id)
            if existing is not None:
                snapshot = copy.deepcopy(existing)
                if target_price is not None:
                    existing["target_price_cny"] = float(target_price)
                    existing["target_notified"] = False
                existing["active"] = True
                self._save_entry_locked(app_id, snapshot)
                return copy.deepcopy(existing), False
            if len(self._watches) >= MAX_WATCHES:
                raise PriceWatchError("WATCH_LIMIT", f"最多同时监控 {MAX_WATCHES} 个游戏，请先移除不需要的。")
            now = _iso_now()
            entry = {
                "app_id": app_id,
                "name": _clean_text(info.get("name") or app_id),
                "active": True,
                "created_at": now,
                "initial_price_cny": price,
                "last_price_cny": price,
                "last_original_cny": _as_float(info.get("original_cny")),
                "last_discount": int(info.get("discount") or 0),
                "lowest_price_cny": price,
                "target_price_cny": float(target_price) if target_price is not None else None,
                "target_notified": False,
                "last_checked_at": now,
                "last_error": "",
                "last_notified_at": "",
                "pending": None,
            }
            self._watches[app_id] = entry
            self._save_entry_locked(app_id, None)
            return copy.deepcopy(entry), True

    def set_target(self, app_id: str, target_price: float | None) -> dict | None:
        with self._lock:
            entry = self._watches.get(str(app_id).strip())
            if entry is None:
                return None
            snapshot = copy.deepcopy(entry)
            entry["target_price_cny"] = float(target_price) if target_price is not None else None
            entry["target_notified"] = False
            self._save_entry_locked(entry["app_id"], snapshot)
            return copy.deepcopy(entry)

    def record_error(self, app_id: str, message: str) -> None:
        with self._lock:
            entry = self._watches.get(str(app_id).strip())
            if entry is None:
                return
            snapshot = copy.deepcopy(entry)
            entry["last_checked_at"] = _iso_now()
            entry["last_error"] = _clean_text(message, 180)
            self._save_entry_locked(entry["app_id"], snapshot)

    def record_check(self, app_id: str, info: dict) -> dict | None:
        """记录一次成功查询；产生降价/目标价事件时返回事件并挂起待通知。"""
        with self._lock:
            entry = self._watches.get(str(app_id).strip())
            if entry is None:
                return None
            pending = entry.get("pending")
            if isinstance(pending, dict) and pending.get("event_id"):
                return copy.deepcopy(pending)

            snapshot = copy.deepcopy(entry)
            current = effective_price(info)
            if current is None and not info.get("free"):
                entry["last_checked_at"] = _iso_now()
                entry["last_error"] = "NO_PRICE"
                self._save_entry_locked(entry["app_id"], snapshot)
                return None

            previous = entry.get("last_price_cny")
            target = entry.get("target_price_cny")
            reason = ""
            if target is not None and current is not None and current <= target and not entry.get("target_notified"):
                reason = "target"
            elif previous is not None and current is not None and current < previous - _PRICE_EPSILON:
                reason = "drop"

            entry["last_checked_at"] = _iso_now()
            entry["last_error"] = ""
            entry["last_price_cny"] = current
            entry["last_original_cny"] = _as_float(info.get("original_cny"))
            entry["last_discount"] = int(_as_float(info.get("discount")) or 0)
            lowest = entry.get("lowest_price_cny")
            if current is not None and (lowest is None or current < lowest):
                entry["lowest_price_cny"] = current
            if not reason:
                self._save_entry_locked(entry["app_id"], snapshot)
                return None

            event = {
                "event_id": uuid.uuid4().hex,
                "app_id": entry["app_id"],
                "name": entry["name"],
                "reason": reason,
                "price_cny": current,
                "original_cny": _as_float(info.get("original_cny")),
                "discount": int(_as_float(info.get("discount")) or 0),
                "previous_price_cny": previous,
                "target_price_cny": target,
                "free": bool(info.get("free")),
                "at": entry["last_checked_at"],
            }
            entry["pending"] = event
            self._save_entry_locked(entry["app_id"], snapshot)
            return copy.deepcopy(event)

    def acknowledge(self, events: list[dict]) -> None:
        """通知推送成功后清除 pending，并更新已通知状态。"""
        if not events:
            return
        with self._lock:
            now = _iso_now()
            snapshot = copy.deepcopy(self._watches)
            for event in events:
                if not isinstance(event, dict):
                    continue
                entry = self._watches.get(str(event.get("app_id") or ""))
                pending = entry.get("pending") if entry else None
                if not entry or not isinstance(pending, dict):
                    continue
                if pending.get("event_id") != event.get("event_id"):
                    continue
                entry["pending"] = None
                entry["last_notified_at"] = now
                if event.get("reason") == "target":
                    entry["target_notified"] = True
            try:
                self._save_locked()
            except OSError:
                self._watches = snapshot
                raise

    def remove(self, query: str) -> tuple[dict | None, list[dict]]:
        """按 AppID / 精确名称 / 唯一子串移除；多个命中时返回候选不删除。"""
        text = " ".join(str(query or "").split())
        if not text:
            return None, []
        with self._lock:
            app_id = text if text.isascii() and text.isdigit() else ""
            if app_id and app_id in self._watches:
                return self._pop_locked(app_id), []
            wanted = normalize_title(text)
            exact = [w for w in self._watches.values() if normalize_title(w.get("name")) == wanted]
            if len(exact) == 1:
                return self._pop_locked(exact[0]["app_id"]), []
            partial = [w for w in self._watches.values() if wanted and wanted in normalize_title(w.get("name"))]
            if len(partial) == 1:
                return self._pop_locked(partial[0]["app_id"]), []
            candidates = [
                {"app_id": w["app_id"], "name": w.get("name") or w["app_id"]}
                for w in (exact or partial)[:8]
            ]
            return None, candidates

    def _pop_locked(self, app_id: str) -> dict | None:
        entry = self._watches.pop(app_id, None)
        if entry is not None:
            try:
                self._save_locked()
            except OSError:
                self._watches[app_id] = entry
                raise
            return copy.deepcopy(entry)
        return None
