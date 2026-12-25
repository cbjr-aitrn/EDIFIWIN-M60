"""Lifecycle safety tests for EdifierBleClient (mocked BleakClient — zero hardware I/O)."""

from __future__ import annotations

import asyncio
from unittest.mock import patch

from edifier_m60 import ble_client as bc
from edifier_m60.protocol import CHAR_NOTIFY_UUID, CHAR_WRITE_UUID, GATT_SERVICE_UUID


class _FakeChar:
    def __init__(self, uuid: str, properties: list[str] | None = None) -> None:
        self.uuid = uuid
        self.properties = properties or ["write-without-response", "notify"]


class _FakeService:
    def __init__(self, uuid: str, chars: list[_FakeChar]) -> None:
        self.uuid = uuid
        self._chars = {c.uuid.lower(): c for c in chars}

    def get_characteristic(self, uuid: str):
        return self._chars.get(uuid.lower())


class _FakeServices:
    def __init__(self, services: list[_FakeService]) -> None:
        self._services = services

    def get_service(self, uuid: str):
        for s in self._services:
            if s.uuid.lower() == uuid.lower():
                return s
        return None

    def __iter__(self):
        return iter(self._services)


class _FakeBleakClient:
    def __init__(
        self,
        address: str,
        *,
        disconnected_callback=None,
        timeout=12.0,
        services=None,
        fail_start_notify: bool = False,
    ) -> None:
        self.address = address
        self.disconnected_callback = disconnected_callback
        self.is_connected = False
        self.services = services if services is not None else _FakeServices([])
        self.fail_start_notify = fail_start_notify
        self.events: list[str] = []

    async def connect(self) -> None:
        self.is_connected = True
        self.events.append("connect")

    async def start_notify(self, uuid: str, _cb) -> None:
        self.events.append(f"start_notify:{uuid}")
        if self.fail_start_notify:
            raise RuntimeError("WinRT notify subscribe failed")

    async def stop_notify(self, uuid: str) -> None:
        self.events.append(f"stop_notify:{uuid}")

    async def disconnect(self) -> None:
        self.events.append("disconnect")
        self.is_connected = False


def test_connect_disconnects_when_service_missing():
    holder: list[_FakeBleakClient] = []

    def factory(addr, disconnected_callback=None, timeout=12.0):
        c = _FakeBleakClient(addr, disconnected_callback=disconnected_callback, timeout=timeout)
        holder.append(c)
        return c

    client = bc.EdifierBleClient()
    with patch.object(bc, "HAS_BLEAK", True), patch.object(bc, "BleakClient", side_effect=factory):
        ok = asyncio.run(client.connect("6C:16:20:C8:C5:83", silent_errors=True))
    assert ok is False
    assert len(holder) == 1
    assert "disconnect" in holder[0].events
    assert client.is_connected is False


def test_connect_disconnects_when_start_notify_raises():
    svc = _FakeService(
        GATT_SERVICE_UUID,
        [_FakeChar(CHAR_NOTIFY_UUID, ["notify"]), _FakeChar(CHAR_WRITE_UUID, ["write-without-response"])],
    )
    holder: list[_FakeBleakClient] = []

    def factory(addr, disconnected_callback=None, timeout=12.0):
        c = _FakeBleakClient(
            addr,
            disconnected_callback=disconnected_callback,
            timeout=timeout,
            services=_FakeServices([svc]),
            fail_start_notify=True,
        )
        holder.append(c)
        return c

    client = bc.EdifierBleClient()
    with patch.object(bc, "HAS_BLEAK", True), patch.object(bc, "BleakClient", side_effect=factory):
        ok = asyncio.run(client.connect("6C:16:20:C8:C5:83", silent_errors=True))
    assert ok is False
    assert len(holder) == 1
    assert f"stop_notify:{CHAR_NOTIFY_UUID}" not in holder[0].events
    assert "disconnect" in holder[0].events


def test_disconnect_stops_notify_before_disconnect():
    fake = _FakeBleakClient("6C:16:20:C8:C5:83")
    fake.is_connected = True
    client = bc.EdifierBleClient()
    client._client = fake
    client.state.connected = True

    asyncio.run(client.disconnect())
    assert fake.events == [f"stop_notify:{CHAR_NOTIFY_UUID}", "disconnect"]
    assert client.is_connected is False


def test_stale_disconnect_callback_ignored():
    old_client = _FakeBleakClient("6C:16:20:C8:C5:83")
    new_client = _FakeBleakClient("6C:16:20:C8:C5:83")
    new_client.is_connected = True

    client = bc.EdifierBleClient()
    client._client = new_client
    client.state.connected = True

    # Stale callback referencing old_client must NOT tear down new_client.
    client._handle_disconnect_on_loop(old_client)
    assert client._client is new_client
    assert client.state.connected is True

    # Real callback for active client DOES clean up.
    client._handle_disconnect_on_loop(new_client)
    assert client._client is None
    assert client.state.connected is False
