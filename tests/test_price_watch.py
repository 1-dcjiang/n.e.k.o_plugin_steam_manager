"""v0.5.0 价格监控：关注列表持久化、事件判定、名称解析与插件接线。"""

from __future__ import annotations

import asyncio
import json
import os

import pytest


def _store(tmp_path):
    from plugin.plugins.steam_manager.price_watch import PriceWatchStore

    return PriceWatchStore(str(tmp_path / "price_watches.json"))


def _info(price=80.0, *, app_id="1145360", name="Hades", free=False, original=None, discount=0):
    return {
        "app_id": app_id,
        "name": name,
        "price_cny": price,
        "original_cny": original,
        "discount": discount,
        "free": free,
    }


def _plugin(tmp_path, *, push_ok=True):
    from plugin.plugins.steam_manager import SteamManagerPlugin
    from plugin.plugins.steam_manager.price_watch import PriceWatchStore

    inst = SteamManagerPlugin.__new__(SteamManagerPlugin)
    inst._price_watches = PriceWatchStore(str(tmp_path / "price_watches.json"))
    inst._price_watch_enabled = True
    inst._price_watch_interval_minutes = 10
    inst._price_task = None
    inst._price_stop = None
    inst._price_check_lock = None
    inst._price_pushes = []

    def _push_message(**kwargs):
        inst._price_pushes.append(kwargs)
        return {"submitted": push_ok}

    inst.push_message = _push_message
    inst._ensure_price_task = lambda: True
    return inst


def _run(coro):
    return asyncio.run(coro)


def test_store_roundtrip_and_atomic_file(tmp_path) -> None:
    store = _store(tmp_path)
    entry, created = store.add(_info(), target_price=50.0)
    assert created is True
    assert entry["name"] == "Hades"
    assert entry["last_price_cny"] == 80.0
    path = tmp_path / "price_watches.json"
    assert path.is_file()
    assert not (tmp_path / "price_watches.json.new").exists()
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["version"] == 1
    assert payload["watches"][0]["app_id"] == "1145360"

    reloaded = _store(tmp_path)
    assert reloaded.count() == 1
    assert reloaded.get("1145360")["target_price_cny"] == 50.0


def test_store_corrupt_json_is_ignored(tmp_path) -> None:
    path = tmp_path / "price_watches.json"
    path.write_text("{not json", encoding="utf-8")
    store = _store(tmp_path)
    assert store.count() == 0
    assert (tmp_path / "price_watches.json.bak").read_text(encoding="utf-8") == "{not json"
    assert not path.exists()
    entry, created = store.add(_info())
    assert created is True
    assert json.loads(path.read_text(encoding="utf-8"))["watches"][0]["app_id"] == "1145360"


def test_store_limit_and_remove(tmp_path) -> None:
    from plugin.plugins.steam_manager.price_watch import MAX_WATCHES, PriceWatchError

    store = _store(tmp_path)
    for index in range(MAX_WATCHES):
        store.add(_info(app_id=str(1000 + index), name=f"Game {index}"))
    with pytest.raises(PriceWatchError) as excinfo:
        store.add(_info(app_id="9999", name="Overflow"))
    assert excinfo.value.code == "WATCH_LIMIT"

    removed, candidates = store.remove("Game 0")
    assert removed and removed["app_id"] == "1000"
    assert candidates == []
    missing, _ = store.remove("Game 0")
    assert missing is None


def test_drop_event_is_pending_until_acknowledged(tmp_path) -> None:
    store = _store(tmp_path)
    store.add(_info())
    event = store.record_check("1145360", _info(40.0, original=80.0, discount=50))
    assert event and event["reason"] == "drop"
    assert event["previous_price_cny"] == 80.0
    assert store.get("1145360")["pending"]["event_id"] == event["event_id"]

    again = store.record_check("1145360", _info(30.0))
    assert again["event_id"] == event["event_id"], "pending 未确认前不应重复生成事件"

    store.acknowledge([event])
    assert store.get("1145360")["pending"] is None
    assert store.get("1145360")["last_price_cny"] == 40.0
    assert store.get("1145360")["last_notified_at"]


def test_target_event_notifies_once(tmp_path) -> None:
    store = _store(tmp_path)
    store.add(_info(), target_price=50.0)
    event = store.record_check("1145360", _info(49.0))
    assert event["reason"] == "target"
    store.acknowledge([event])
    assert store.get("1145360")["target_notified"] is True
    # 价格没有再降、目标也已提醒：不产生新事件
    assert store.record_check("1145360", _info(49.0)) is None


def test_free_price_counts_as_zero(tmp_path) -> None:
    store = _store(tmp_path)
    store.add(_info(price=30.0))
    event = store.record_check("1145360", _info(price=None, free=True))
    assert event["reason"] == "drop"
    assert event["free"] is True
    assert event["price_cny"] == 0.0


def test_store_rolls_back_memory_when_save_fails(tmp_path, monkeypatch) -> None:
    store = _store(tmp_path)
    store.add(_info())

    def _fail():
        raise OSError("disk full")

    monkeypatch.setattr(store, "_save_locked", _fail)
    with pytest.raises(OSError):
        store.record_check("1145360", _info(price=40.0))
    entry = store.get("1145360")
    assert entry["last_price_cny"] == 80.0
    assert entry["pending"] is None

    with pytest.raises(OSError):
        store.add(_info(), target_price=50.0)
    assert store.get("1145360")["target_price_cny"] is None

    with pytest.raises(OSError):
        store.remove("Hades")
    assert store.count() == 1


def test_store_acknowledge_rolls_back_when_save_fails(tmp_path, monkeypatch) -> None:
    store = _store(tmp_path)
    store.add(_info())
    event = store.record_check("1145360", _info(price=40.0))

    monkeypatch.setattr(store, "_save_locked", lambda: (_ for _ in ()).throw(OSError("disk full")))
    with pytest.raises(OSError):
        store.acknowledge([event])
    assert store.get("1145360")["pending"]["event_id"] == event["event_id"]


def test_resolve_game_exact_and_ambiguous() -> None:
    from plugin.plugins.steam_manager.price_watch import PriceWatchError, resolve_game

    def _search(query, limit=8):
        assert limit == 8
        return [
            {"app_id": "1", "name": "Hades", "price_cny": 80.0},
            {"app_id": "2", "name": "Hades II", "price_cny": 100.0},
        ]

    def _fetch(app_id):
        assert app_id == "1"
        return _info(name="Hades", app_id="1")

    info = resolve_game(" hades™ ", search=_search, fetch=_fetch)
    assert info["app_id"] == "1"

    with pytest.raises(PriceWatchError) as excinfo:
        resolve_game("Had", search=_search, fetch=_fetch)
    assert excinfo.value.code == "AMBIGUOUS"
    assert [c["app_id"] for c in excinfo.value.candidates] == ["1", "2"]


def test_resolve_game_app_id_and_not_found() -> None:
    from plugin.plugins.steam_manager.price_watch import PriceWatchError, resolve_game

    info = resolve_game("1145360", search=lambda *a, **k: [], fetch=lambda app_id: _info())
    assert info["name"] == "Hades"

    with pytest.raises(PriceWatchError) as excinfo:
        resolve_game("1145360", search=lambda *a, **k: [], fetch=lambda app_id: None)
    assert excinfo.value.code == "NOT_FOUND"


def test_plugin_add_list_remove(tmp_path, monkeypatch) -> None:
    from plugin.plugins.steam_manager import price_watch

    monkeypatch.setattr(price_watch, "resolve_game", lambda game: _info())
    inst = _plugin(tmp_path)

    added = _run(inst.steam_price_watch(action="add", game="Hades", target_price=50))
    assert added["is_error"] is False and added["created"] is True
    assert "80.00 元" in added["output"] and "目标价 50.00 元" in added["output"]

    listed = _run(inst.steam_price_watch(action="list"))
    assert listed["is_error"] is False
    assert "Hades" in listed["output"] and "80.00 元" in listed["output"]

    removed = _run(inst.steam_price_watch(action="remove", game="Hades"))
    assert removed["is_error"] is False
    assert inst._price_watches.count() == 0


def test_plugin_add_rejects_disabled_and_bad_target(tmp_path) -> None:
    inst = _plugin(tmp_path)
    inst._price_watch_enabled = False
    result = _run(inst.steam_price_watch(action="add", game="Hades"))
    assert result["error"] == "WATCH_DISABLED"

    inst._price_watch_enabled = True
    result = _run(inst.steam_price_watch(action="add", game="Hades", target_price=-1))
    assert result["error"] == "BAD_TARGET"


def test_plugin_check_pushes_then_acknowledges(tmp_path, monkeypatch) -> None:
    from plugin.plugins.steam_manager import price_watch

    inst = _plugin(tmp_path)
    inst._price_watches.add(_info())

    calls = {"price": 80.0}

    def _price(app_id):
        assert app_id == "1145360"
        return _info(price=calls["price"], original=80.0, discount=50)

    monkeypatch.setattr(price_watch.steam, "app_price", _price)

    first = _run(inst.steam_price_watch(action="check"))
    assert first["check"]["events"] == 0  # 价格没变
    assert len(inst._price_pushes) == 0

    calls["price"] = 40.0
    second = _run(inst.steam_price_watch(action="check"))
    assert second["check"]["events"] == 1
    assert second["check"]["delivered"] is True
    assert len(inst._price_pushes) == 1
    text = inst._price_pushes[0]["parts"][0]["text"]
    assert "【Steam 价格监控】" in text and "降了 40.00 元" in text
    assert inst._price_watches.get("1145360")["pending"] is None


def test_plugin_check_push_failure_keeps_pending_for_retry(tmp_path, monkeypatch) -> None:
    from plugin.plugins.steam_manager import price_watch

    inst = _plugin(tmp_path, push_ok=False)
    inst._price_watches.add(_info())
    monkeypatch.setattr(price_watch.steam, "app_price", lambda app_id: _info(price=40.0))

    first = _run(inst.steam_price_watch(action="check"))
    assert first["check"]["events"] == 1
    assert first["check"]["delivered"] is False
    assert inst._price_watches.get("1145360")["pending"] is not None

    # 第二轮直接复用 pending，推送成功后清除；不会重复查价
    inst.push_message = lambda **kwargs: (inst._price_pushes.append(kwargs) or {"submitted": True})
    second = _run(inst.steam_price_watch(action="check"))
    assert second["check"]["events"] == 1
    assert second["check"]["delivered"] is True
    assert inst._price_watches.get("1145360")["pending"] is None


def test_entry_run_price_watch_and_alias(tmp_path, monkeypatch) -> None:
    from plugin.plugins.steam_manager import price_watch

    inst = _plugin(tmp_path)
    monkeypatch.setattr(price_watch, "resolve_game", lambda game: _info())

    added = _run(inst.entry_run(action="price_watch", watch_action="add", game="Hades", parameters={}))
    assert added["is_error"] is False
    assert inst._price_watches.count() == 1

    listed = _run(inst.entry_run(action="track_price", watch_action="list", parameters={}))
    assert listed["is_error"] is False
    assert "Hades" in listed["output"]


def test_load_failure_blocks_writes_when_backup_fails(tmp_path, monkeypatch) -> None:
    from plugin.plugins.steam_manager import price_watch

    path = tmp_path / "price_watches.json"
    path.write_text("{not json", encoding="utf-8")
    monkeypatch.setattr(price_watch.os, "replace", lambda *a, **k: (_ for _ in ()).throw(OSError("locked")))
    store = price_watch.PriceWatchStore(str(path))
    assert store._write_blocked is True
    with pytest.raises(OSError):
        store.add(_info())
    assert path.exists(), "写盘被阻止时不得覆盖原文件"


def test_plugin_check_ack_failure_reports_delivered(tmp_path, monkeypatch) -> None:
    from plugin.plugins.steam_manager import price_watch

    inst = _plugin(tmp_path)
    inst._price_watches.add(_info())
    monkeypatch.setattr(price_watch.steam, "app_price", lambda app_id: _info(price=40.0))
    monkeypatch.setattr(
        inst._price_watches, "acknowledge", lambda events: (_ for _ in ()).throw(OSError("disk full"))
    )
    result = _run(inst.steam_price_watch(action="check"))
    assert result["is_error"] is False
    assert result["check"]["delivered"] is True
    assert result["check"]["ack_error"]
    assert "重复提醒" in result["output"]
    assert inst._price_watches.get("1145360")["pending"] is not None


def test_plugin_check_isolation_handles_record_check_value_error(tmp_path, monkeypatch) -> None:
    from plugin.plugins.steam_manager import price_watch

    inst = _plugin(tmp_path)
    inst._price_watches.add(_info())
    monkeypatch.setattr(price_watch.steam, "app_price", lambda app_id: _info(price=40.0))
    monkeypatch.setattr(
        inst._price_watches, "record_check", lambda *a: (_ for _ in ()).throw(ValueError("bad discount"))
    )
    result = _run(inst.steam_price_watch(action="check"))
    assert result["is_error"] is False
    assert result["check"]["events"] == 0
    assert len(result["check"]["failures"]) == 1


def test_plugin_civ6_lock_rechecked_before_push(tmp_path, monkeypatch) -> None:
    from plugin.plugins.steam_manager import price_watch

    inst = _plugin(tmp_path)
    inst._price_watches.add(_info())
    monkeypatch.setattr(price_watch.steam, "app_price", lambda app_id: _info(price=40.0))
    calls = {"n": 0}

    def _yield_late():
        calls["n"] += 1
        if calls["n"] == 1:
            return None
        return {"output": "civ6", "is_error": True, "error": "CIV6_OPS_ACTIVE_YIELD"}

    monkeypatch.setattr(inst, "_civ6_ops_yield", _yield_late)
    result = _run(inst._check_price_watches())
    assert result["civ6_yielded"] is True
    assert result["delivered"] is False
    assert result["pending"] == 1
    assert len(inst._price_pushes) == 0
    assert inst._price_watches.get("1145360")["pending"] is not None


def test_price_interval_is_clamped_and_data_dir_env(tmp_path, monkeypatch) -> None:
    from plugin.plugins.steam_manager import steam
    from plugin.plugins.steam_manager.price_watch import clamp_interval_minutes, default_store_path

    assert clamp_interval_minutes(1) == 2
    assert clamp_interval_minutes("bad") == 10
    assert clamp_interval_minutes(99999) == 1440

    monkeypatch.setattr(steam, "_data_dir", lambda: str(tmp_path))
    assert default_store_path() == os.path.join(str(tmp_path), "price_watches.json")


def test_plugin_check_isolates_attribute_error(tmp_path, monkeypatch) -> None:
    from plugin.plugins.steam_manager import price_watch

    inst = _plugin(tmp_path)
    inst._price_watches.add(_info(app_id="1", name="Bad JSON"))
    inst._price_watches.add(_info(app_id="2", name="Good Game"))

    def _price(app_id):
        if app_id == "1":
            raise AttributeError("'NoneType' object has no attribute 'get'")
        return _info(app_id="2", name="Good Game", price=40.0)

    monkeypatch.setattr(price_watch.steam, "app_price", _price)
    result = _run(inst.steam_price_watch(action="check"))
    assert result["check"]["checked"] == 1
    assert result["check"]["events"] == 1
    assert result["check"]["delivered"] is True
    assert len(result["check"]["failures"]) == 1
    assert "NoneType" in result["check"]["failures"][0]["error"]
    assert inst._price_watches.get("2")["pending"] is None


def test_plugin_civ6_lock_yields_and_keeps_pending(tmp_path, monkeypatch) -> None:
    inst = _plugin(tmp_path)
    inst._price_watches.add(_info())
    event = inst._price_watches.record_check("1145360", _info(price=40.0))
    assert event and inst._price_watches.get("1145360")["pending"]

    monkeypatch.setattr(
        inst, "_civ6_ops_yield", lambda: {"output": "civ6", "is_error": True, "error": "CIV6_OPS_ACTIVE_YIELD"}
    )
    result = _run(inst.steam_price_watch(action="check"))
    assert result["error"] == "CIV6_OPS_ACTIVE_YIELD"
    assert inst._price_watches.get("1145360")["pending"]["event_id"] == event["event_id"]
    assert len(inst._price_pushes) == 0


def test_startup_and_config_change_apply_price_config(tmp_path, monkeypatch) -> None:
    from plugin.plugins.steam_manager import steam

    inst = _plugin(tmp_path)
    inst._game_process = ""
    inst._game_window_title = ""
    inst._require_friend_confirm = False
    calls = []
    inst._ensure_price_task = lambda: calls.append("start") or True
    monkeypatch.setattr(steam, "find_steam_path", lambda: None)

    class _Config:
        def __init__(self, enabled, minutes, **extra):
            self.enabled = enabled
            self.minutes = minutes
            self.extra = extra

        async def dump(self, **_kwargs):
            return {
                "steam": {
                    "price_watch_enabled": self.enabled,
                    "price_watch_interval_minutes": self.minutes,
                    **self.extra,
                }
            }

    inst.config = _Config(
        True, 2, game_process="factorio.exe", game_window_title="factorio", require_friend_confirm=True
    )
    result = _run(inst.on_startup())
    assert result["status"] == "ready"
    assert inst._price_watch_enabled is True
    assert inst._price_watch_interval_minutes == 2
    assert inst._game_process == "factorio.exe"
    assert inst._game_window_title == "factorio"
    assert inst._require_friend_confirm is True
    assert calls == ["start"]

    inst.config = _Config(
        False, 5, game_process="eldenring.exe", game_window_title="", require_friend_confirm=False
    )
    result = _run(inst.on_config_change())
    assert result["price_watch_enabled"] is False
    assert result["price_watch_interval_minutes"] == 5
    assert inst._game_process == "eldenring.exe"
    assert inst._game_window_title == ""
    assert inst._require_friend_confirm is False
    assert calls == ["start"]

    # 只带价格字段的 config_change 不应把已有游戏配置清空。
    inst.config = _Config(True, 7)
    result = _run(inst.on_config_change())
    assert result["price_watch_interval_minutes"] == 7
    assert inst._game_process == "eldenring.exe"
    assert inst._game_window_title == ""
    assert inst._require_friend_confirm is False


def test_config_change_rebuilds_real_price_task(tmp_path, monkeypatch) -> None:
    from plugin.plugins.steam_manager import steam

    inst = _plugin(tmp_path)
    inst._ensure_price_task = type(inst)._ensure_price_task.__get__(inst)
    monkeypatch.setattr(steam, "find_steam_path", lambda: None)

    class _Config:
        def __init__(self, minutes):
            self.minutes = minutes

        async def dump(self, **_kwargs):
            return {"steam": {"price_watch_enabled": True, "price_watch_interval_minutes": self.minutes}}

    async def _scenario():
        inst.config = _Config(2)
        assert inst._ensure_price_task() is True
        first = inst._price_task
        assert first is not None
        await asyncio.sleep(0)
        result = await inst.on_config_change()
        assert result["status"] == "reloaded"
        second = inst._price_task
        assert second is not None and second is not first
        assert first.done(), "旧轮询任务应被取消"
        await asyncio.sleep(0)
        assert not second.done(), "新轮询任务应仍在运行"
        second.cancel()
        try:
            await second
        except asyncio.CancelledError:
            pass

    _run(_scenario())


def test_price_watch_loop_runs_and_stops(tmp_path) -> None:
    inst = _plugin(tmp_path)
    counts = {"check": 0}

    class _Store:
        def list(self):
            return [{"app_id": "1"}]

    async def _check(**_kwargs):
        counts["check"] += 1

    inst._price_store = lambda: _Store()
    inst._check_price_watches = _check
    inst._price_interval_seconds = lambda: 0.01
    inst._price_stop = asyncio.Event()
    inst._price_watch_enabled = True

    async def _run_loop():
        task = asyncio.create_task(inst._price_watch_loop())
        await asyncio.sleep(0.05)
        inst._price_stop.set()
        await asyncio.wait_for(task, timeout=1.0)

    _run(_run_loop())
    assert counts["check"] >= 1
