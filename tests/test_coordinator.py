"""Exercise the HA coordinator against a simulated BLE panel."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

pytest.importorskip("homeassistant")
from custom_components.mitsubishi_matouch import coordinator as module
from custom_components.mitsubishi_matouch.btmatouch.const import (
    MAFanMode,
    MAOperationMode,
    MAVaneMode,
)
from custom_components.mitsubishi_matouch.btmatouch.exceptions import (
    MAConnectionException,
    MAControlRequestFailedException,
    MAException,
    MATimeoutException,
)
from custom_components.mitsubishi_matouch.btmatouch.models import Status

HEAT = MAOperationMode.HEAT
OFF = MAOperationMode.OFF


def status(mode=HEAT, temperature=23.5):
    return Status(
        31,
        16,
        31,
        16,
        31,
        16,
        25,
        temperature,
        19.5,
        MAFanMode.AUTO,
        MAVaneMode.AUTO,
        False,
        mode,
    )


@pytest.fixture
def coordinator(monkeypatch):
    monkeypatch.setattr(module, "CONTROL_DEBOUNCE_SECONDS", 0)
    monkeypatch.setattr(module, "VERIFY_DELAY", 0)
    device = SimpleNamespace(address="AA:BB:CC:DD:EE:FF")
    monkeypatch.setattr(
        module.bluetooth, "async_ble_device_from_address", lambda *a, **kw: device
    )
    monkeypatch.setattr(
        module.bluetooth,
        "async_last_service_info",
        lambda *a, **kw: SimpleNamespace(rssi=-60, source="proxy"),
    )
    entry = SimpleNamespace(
        options={"persistent_connection": False},
        async_create_task=lambda hass, coro, name: asyncio.create_task(coro),
        async_on_unload=lambda fn: None,
        runtime_data=SimpleNamespace(
            config=SimpleNamespace(mac_address=device.address)
        ),
    )
    obj = module.MACoordinator(
        SimpleNamespace(is_stopping=False), entry, "0000", 10, device
    )
    entry.runtime_data.coordinator = obj
    panel = obj._thermostat = MagicMock()
    panel.capabilities = panel.uptime = None
    panel.single_auto = False
    panel.info_state = "disabled"
    panel.sessions = panel.keepalive_failures = panel.link_losses = 0
    panel.__aenter__.return_value = panel
    panel.__aexit__.return_value = False
    panel.async_apply_controls = AsyncMock()
    panel.async_get_status = AsyncMock(return_value=status())
    panel.firmware_version = panel.software_version = "1"
    obj.data = status(OFF)
    return obj


@pytest.mark.asyncio
async def test_recovered_connection_ignores_previous_timeout(coordinator):
    panel = coordinator._thermostat
    panel.__aenter__.side_effect = [MAConnectionException("BLE timeout"), panel]
    await coordinator.async_refresh()
    assert coordinator.failures == 1
    await coordinator.async_set_operation_mode(HEAT)
    assert coordinator.last_update_success and coordinator.last_control == "confirmed"
    assert coordinator.failures == 0 and coordinator.last_error is None
    assert coordinator.update_interval.total_seconds() == 10


@pytest.mark.asyncio
async def test_current_timeout_is_reported_to_both_callers(coordinator):
    panel = coordinator._thermostat
    panel.__aenter__.side_effect = MAConnectionException("BLE timeout")
    results = await asyncio.gather(
        coordinator.async_set_operation_mode(HEAT),
        coordinator.async_set_heat_setpoint(23.5),
        return_exceptions=True,
    )
    assert all(isinstance(error, MAConnectionException) for error in results)
    assert coordinator.last_control == "not_sent"
    assert coordinator.data.operation_mode == OFF
    panel.__aenter__.assert_awaited_once()
    panel.__aenter__.side_effect = None
    await coordinator.async_refresh()
    panel.async_apply_controls.assert_not_awaited()


@pytest.mark.asyncio
async def test_new_control_during_refresh_gets_own_result(coordinator):
    panel = coordinator._thermostat
    started, finish = asyncio.Event(), asyncio.Event()

    async def write(**kwargs):
        if "operation_mode" in kwargs:
            started.set()
            await finish.wait()
            raise MAControlRequestFailedException("rejected")

    panel.async_apply_controls.side_effect = write
    first = asyncio.create_task(coordinator.async_set_operation_mode(HEAT))
    await asyncio.wait_for(started.wait(), 2)
    second = asyncio.create_task(coordinator.async_set_heat_setpoint(23.5))
    await asyncio.sleep(0)
    finish.set()
    with pytest.raises(MAControlRequestFailedException):
        await first
    await second
    assert panel.async_apply_controls.await_count == 2
    assert "operation_mode" not in panel.async_apply_controls.await_args.kwargs


@pytest.mark.asyncio
async def test_rapid_controls_merge_and_verify(coordinator):
    panel = coordinator._thermostat
    panel.async_get_status.side_effect = [status(OFF), status()]
    await asyncio.gather(
        coordinator.async_set_operation_mode(HEAT),
        coordinator.async_set_heat_setpoint(22),
        coordinator.async_set_heat_setpoint(23.5),
    )
    panel.async_apply_controls.assert_awaited_once_with(
        current_operation_mode=OFF, operation_mode=HEAT, heat_setpoint=23.5
    )
    assert panel.async_get_status.await_count == 2
    assert coordinator.last_control == "confirmed"


@pytest.mark.asyncio
@pytest.mark.parametrize("lost", ["write", "read"])
async def test_unconfirmed_reconnect_only_reads(coordinator, lost):
    panel = coordinator._thermostat
    if lost == "write":
        panel.async_apply_controls.side_effect = MATimeoutException()
    else:
        panel.async_get_status.side_effect = [MATimeoutException(), status()]
    await coordinator.async_set_operation_mode(HEAT)
    assert panel.__aenter__.await_count == 2
    panel.async_apply_controls.assert_awaited_once()
    assert coordinator.last_control == "confirmed"


@pytest.mark.asyncio
async def test_unknown_result_not_replayed(coordinator):
    panel = coordinator._thermostat
    panel.async_get_status.side_effect = MATimeoutException()
    with pytest.raises(MAException, match="unknown"):
        await coordinator.async_set_operation_mode(HEAT)
    assert coordinator.last_control == "unknown_result"
    panel.async_get_status.side_effect = None
    await coordinator.async_refresh()
    panel.async_apply_controls.assert_awaited_once()
    assert coordinator.data.operation_mode == HEAT


@pytest.mark.asyncio
async def test_mismatch_publishes_panel_value(coordinator):
    with pytest.raises(MAControlRequestFailedException, match="heat_setpoint"):
        await coordinator.async_set_heat_setpoint(25)
    assert coordinator.data.heat_setpoint == 23.5
    assert coordinator.last_update_success and coordinator.last_control == "mismatch"


@pytest.mark.asyncio
async def test_poll_deadline_and_backoff(coordinator, monkeypatch):
    monkeypatch.setattr(module, "POLL_TIMEOUT", 0.01)

    async def stuck():
        await asyncio.Event().wait()

    panel = coordinator._thermostat
    panel.__aenter__.side_effect = stuck
    for delay in (5, 10, 20, 40, 80, 160, 300, 300):
        await coordinator.async_refresh()
        assert coordinator.update_interval.total_seconds() == delay
    panel.__aenter__.side_effect = None
    await coordinator.async_set_operation_mode(HEAT)
    assert (
        coordinator.failures == 0 and coordinator.update_interval.total_seconds() == 10
    )


@pytest.mark.asyncio
async def test_background_poll_cannot_consume_command(coordinator):
    panel = coordinator._thermostat
    original = coordinator.async_refresh

    async def interleave():
        await asyncio.create_task(original())
        panel.async_apply_controls.assert_not_awaited()
        await original()

    coordinator.async_refresh = interleave
    await coordinator.async_set_operation_mode(HEAT)
    panel.async_apply_controls.assert_awaited_once()


@pytest.mark.asyncio
async def test_native_climate_and_diagnostic_sensors(coordinator):
    import json

    from custom_components.mitsubishi_matouch import climate, diagnostics, sensor
    from custom_components.mitsubishi_matouch.config_flow import (
        MAConfigFlow,
        validate_mac,
        validate_pin,
    )

    entry = coordinator.config_entry
    await coordinator.async_refresh()
    entity = climate.MAClimate(coordinator)
    assert entity.native_current_temperature == 19.5
    assert entity.native_target_temperature == 23.5
    assert entity.hvac_mode == climate.HVACMode.HEAT
    await entity.async_set_temperature(temperature=23.4)
    assert (
        coordinator._thermostat.async_apply_controls.await_args.kwargs["heat_setpoint"]
        == 23.5
    )
    sensors = []
    await sensor.async_setup_entry(coordinator.hass, entry, sensors.extend)
    assert len(sensors) == len({s.unique_id for s in sensors}) == 12
    assert all(
        s.device_info["connections"] == entity.device_info["connections"]
        for s in sensors
    )
    values = {s.translation_key: s.native_value for s in sensors}
    assert values["rssi"] == -60 and values["last_control"] == "confirmed"
    assert values["source"] == "proxy" and values["failures"] == 0
    assert not next(
        s for s in sensors if s.translation_key == "source"
    ).entity_registry_enabled_default
    assert all(s.entity_category.value == "diagnostic" for s in sensors)
    exported = json.dumps(
        await diagnostics.async_get_config_entry_diagnostics(coordinator.hass, entry)
    )
    assert "AA:BB" not in exported and "proxy" not in exported and "pin" not in exported
    assert validate_mac("aa:bb:cc:dd:ee:ff") and not validate_mac("zz:bb:cc:dd:ee:ff")
    assert not validate_pin("１２３４") and validate_pin("0012")
    flow = MAConfigFlow()
    flow._async_current_ids = lambda: {"AA:BB:CC:DD:EE:FF"}
    assert flow._panel_id("aa-bb-cc-dd-ee-ff") == "AA:BB:CC:DD:EE:FF"


@pytest.mark.asyncio
async def test_unauthorized_login_does_not_retry(coordinator):
    panel = coordinator._thermostat
    panel.__aenter__.side_effect = module.MAAuthException("bad PIN")
    with pytest.raises(module.MAAuthException):
        await coordinator.async_set_operation_mode(HEAT)
    panel.__aenter__.assert_awaited_once()
    panel.async_apply_controls.assert_not_awaited()


@pytest.mark.asyncio
async def test_deadline_during_logout_preserves_verified_result(
    coordinator, monkeypatch
):
    monkeypatch.setattr(module, "POLL_TIMEOUT", 0.05)

    async def stuck(*args):
        await asyncio.Event().wait()

    coordinator._thermostat.__aexit__.side_effect = stuck
    await coordinator.async_set_operation_mode(HEAT)
    assert coordinator.last_update_success and coordinator.last_control == "confirmed"
    coordinator._thermostat.async_apply_controls.assert_awaited_once()


@pytest.mark.asyncio
async def test_backoff_diagnostics_continue_when_unavailable(coordinator):
    from custom_components.mitsubishi_matouch.sensor import SENSORS, PanelDiagnostic

    sensor = PanelDiagnostic(
        coordinator, next(d for d in SENSORS if d.key == "failures")
    )
    panel = coordinator._thermostat
    panel.__aenter__.side_effect = MAConnectionException("offline")
    coordinator.config_entry.pref_disable_polling = True
    updates = []
    unsub = coordinator.async_add_listener(lambda: updates.append(sensor.native_value))
    try:
        await coordinator.async_refresh()
        await coordinator.async_refresh()
        assert updates == [1, 2] and sensor.available
    finally:
        unsub()


@pytest.mark.asyncio
async def test_setup_and_unload_existing_entry(monkeypatch):
    from homeassistant.config_entries import ConfigEntryState
    from homeassistant.const import Platform

    import custom_components.mitsubishi_matouch as integration

    device = SimpleNamespace(address="AA:BB:CC:DD:EE:FF")
    monkeypatch.setattr(
        module.bluetooth, "async_ble_device_from_address", lambda *a, **kw: device
    )
    monkeypatch.setattr(
        module.bluetooth, "async_last_service_info", lambda *a, **kw: None
    )
    panel = MagicMock()
    panel.__aenter__.return_value = panel
    panel.async_get_status = AsyncMock(return_value=status())
    monkeypatch.setattr(module, "Thermostat", lambda **kw: panel)
    hass = SimpleNamespace(
        is_stopping=False,
        config_entries=SimpleNamespace(
            async_forward_entry_setups=AsyncMock(),
            async_unload_platforms=AsyncMock(return_value=True),
        ),
    )
    entry = SimpleNamespace(
        options={"persistent_connection": False},
        unique_id=device.address.lower(),
        data={"pin": "0000"},
        async_on_unload=lambda fn: None,
        add_update_listener=lambda fn: None,
        state=ConfigEntryState.SETUP_IN_PROGRESS,
    )
    assert await integration.async_setup_entry(hass, entry)
    hass.config_entries.async_forward_entry_setups.assert_awaited_once_with(
        entry, [Platform.CLIMATE, Platform.SENSOR, Platform.BINARY_SENSOR]
    )
    assert entry.runtime_data.coordinator.data.operation_mode == HEAT
    assert await integration.async_unload_entry(hass, entry)


@pytest.mark.asyncio
async def test_persistent_read_recovers_without_replaying_writes(
    coordinator, monkeypatch
):
    coordinator.persistent = True
    panel = coordinator._thermostat
    panel.ready = True
    panel.async_get_status.side_effect = [MAConnectionException("stale"), status()]
    monkeypatch.setattr(
        module.bluetooth, "async_ble_device_from_address", lambda *a, **kw: None
    )
    await coordinator.async_refresh()
    assert coordinator.last_update_success
    panel.async_apply_controls.assert_not_awaited()
    panel.async_close = AsyncMock()
    await coordinator.async_shutdown()
    panel.async_close.assert_awaited_once_with(shutdown=True)


@pytest.mark.asyncio
async def test_connection_options_preserve_existing_settings():
    from voluptuous import Invalid

    from custom_components.mitsubishi_matouch.config_flow import PanelOptions

    class Flow(PanelOptions):
        config_entry = SimpleNamespace(options={"other": 1})

    flow = Flow()
    form = await flow.async_step_init()
    schema = form["data_schema"]
    assert schema({})["persistent_connection"] is True
    assert schema({})["poll_interval"] == 10
    assert not schema({})["hybrid_connection"]
    assert not schema({})["adaptive_polling"]
    with pytest.raises(Invalid):
        schema({"poll_interval": 0})
    saved = await flow.async_step_init(
        {"poll_interval": 30, "persistent_connection": True}
    )
    assert saved["data"]["other"] == 1 and saved["data"]["persistent_connection"]


@pytest.mark.asyncio
async def test_idle_interval_recovery_and_control(coordinator, monkeypatch):
    co = coordinator
    co.hass.data = {}
    panel = co._thermostat
    panel.async_get_status.return_value = status(OFF)
    await co.async_refresh()
    assert co.update_interval.total_seconds() == 10
    co.adaptive = True
    monkeypatch.setattr(module, "POLL_SPACING", 0)
    for delay in [30] * 4:
        await co.async_refresh()
        assert co.update_interval.total_seconds() == delay
    panel.async_get_status.return_value = status(HEAT)
    await co.async_set_operation_mode(HEAT)
    assert co.update_interval.total_seconds() == 5
    await co.async_refresh()
    assert co.update_interval.total_seconds() == 10
    panel.async_get_status.side_effect = [
        status(OFF),
        MAConnectionException(),
        status(OFF),
    ]
    for delay in [30, 5, 30]:
        await co.async_refresh()
        assert co.update_interval.total_seconds() == delay
    assert co.success_rate == 90


@pytest.mark.asyncio
async def test_shared_stagger_skips_controls(coordinator, monkeypatch):
    coordinator.hass.data = {}
    coordinator.adaptive = True
    monkeypatch.setattr(module, "monotonic", lambda: 10)
    wait = AsyncMock()
    monkeypatch.setattr(coordinator._control_pending, "wait", wait)
    await coordinator.async_refresh()
    await coordinator.async_refresh()
    wait.assert_awaited_once_with()
    await coordinator.async_set_operation_mode(HEAT)
    assert coordinator.hass.data["mitsubishi_matouch_next_poll"] == 11


@pytest.mark.asyncio
async def test_source_requires_unique_live_slot(coordinator, monkeypatch):
    import habluetooth

    slots = []
    manager = SimpleNamespace(async_current_allocations=lambda: slots)
    monkeypatch.setattr(habluetooth, "get_manager", lambda: manager)
    for names, expected in [(["a"], "a"), (["a", "b"], None), ([], None), (["b"], "b")]:
        slots[:] = [
            SimpleNamespace(source=n, slots=3, allocated=["aa:bb:cc:dd:ee:ff"])
            for n in names
        ]
        await coordinator.async_refresh()
        assert coordinator.connection_source == expected
        assert coordinator.source == "proxy"
    assert coordinator.source_changes == 1


@pytest.mark.asyncio
async def test_single_setpoint_and_capability_filter(coordinator):
    from custom_components.mitsubishi_matouch.btmatouch.capabilities import (
        parse_device_info,
    )
    from custom_components.mitsubishi_matouch.climate import (
        ClimateEntityFeature,
        MAClimate,
    )

    frame = bytearray(82)
    frame[0], frame[7], frame[29] = 5, 0x2F, 0x0A
    panel = coordinator._thermostat
    panel.capabilities = parse_device_info(frame)
    panel.single_auto = True
    coordinator.data = status(MAOperationMode.AUTO)
    entity = MAClimate(coordinator)
    assert "quiet" not in entity.fan_modes and "position_5" in entity.swing_modes
    assert entity.native_target_temperature == 25
    assert entity.native_target_temperature_low is None
    assert not entity.supported_features & ClimateEntityFeature.TARGET_TEMPERATURE_RANGE
    panel.async_get_status.return_value = coordinator.data
    await entity.async_set_temperature(temperature=25)
    assert panel.async_apply_controls.await_args.kwargs["cool_setpoint"] == 25


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("state", "action"),
    [
        (1, "preheating"),
        (2, "defrosting"),
        (4, "idle"),
        (5, "cooling"),
        (6, "heating"),
        (7, "idle"),
        (11, None),
    ],
)
async def test_reported_status_beats_temperature_estimates(coordinator, state, action):
    from custom_components.mitsubishi_matouch.climate import MAClimate

    data = status()
    data.unit_state = state
    data.room_temperature = None
    coordinator.data = data
    entity = MAClimate(coordinator)
    assert entity.hvac_action == action
    assert entity.extra_state_attributes["unit_state_raw"] == state
    assert entity.extra_state_attributes["action_source"] == (
        "panel" if action else "unknown"
    )


@pytest.mark.asyncio
async def test_device_fault_needs_repeated_replies_and_clears(coordinator, monkeypatch):
    from custom_components.mitsubishi_matouch.binary_sensor import PanelProblem
    from custom_components.mitsubishi_matouch.climate import MAClimate

    panel = coordinator._thermostat
    coordinator.data = None
    now = 0
    monkeypatch.setattr(module, "monotonic", lambda: now)
    panel.async_get_status.side_effect = module.MAPanelError(9, 0x78)
    await coordinator.async_refresh()
    sensor = PanelProblem(coordinator)
    assert (
        sensor.available
        and sensor.is_on is False
        and coordinator.panel_response == "0x09/0x78"
    )
    assert not MAClimate(coordinator).available
    now = 181
    await coordinator.async_refresh()
    assert sensor.is_on
    panel.async_get_status.side_effect = MAConnectionException("offline")
    await coordinator.async_refresh()
    assert not sensor.available and coordinator.panel_response is None
    panel.async_get_status.side_effect = module.MAPanelError(9, 0x78)
    now = 400
    await coordinator.async_refresh()
    assert not sensor.is_on
    now = 600
    panel.async_get_status.side_effect = module.MAPanelError(9, 0x12)
    await coordinator.async_refresh()
    assert not sensor.is_on
    panel.async_get_status.side_effect = None
    await coordinator.async_refresh()
    assert (
        sensor.available and not sensor.is_on and coordinator.panel_response == "0x00"
    )
    assert coordinator.reported_state == "normal"


@pytest.mark.asyncio
async def test_renamed_bluetooth_panel_guard():
    from custom_components.mitsubishi_matouch.config_flow import MAConfigFlow

    flow = MAConfigFlow()
    flow.context = {}  # Home Assistant sets a mutable context when starting a flow.
    info = SimpleNamespace(
        address="AA:BB:CC:DD:EE:FF", name="M/RC_OTHER", service_uuids=[]
    )
    result = await flow.async_step_bluetooth(info)
    assert result["reason"] == "not_supported"
    flow.async_set_unique_id = AsyncMock()
    flow._async_current_ids = lambda: set()
    flow._abort_if_unique_id_configured = lambda: None
    flow.async_step_bluetooth_confirm = AsyncMock(return_value="confirm")
    info.address = "28:E9:8E:DD:EE:FF"
    assert await flow.async_step_bluetooth(info) == "confirm"
    assert flow.context["title_placeholders"] == {"name": info.name}
    flow.async_set_unique_id.assert_awaited_once_with("28:e9:8e:dd:ee:ff")


@pytest.mark.asyncio
async def test_upgrade_enables_persistent_once():
    import custom_components.mitsubishi_matouch as integration
    from custom_components.mitsubishi_matouch.config_flow import MAConfigFlow

    options = {
        "persistent_connection": False,
        "poll_interval": 20,
        "adaptive_polling": True,
        "custom": 7,
    }
    entry = SimpleNamespace(version=1, minor_version=1, options=options)
    update = MagicMock()
    hass = SimpleNamespace(config_entries=SimpleNamespace(async_update_entry=update))
    assert await integration.async_migrate_entry(hass, entry)
    update.assert_called_once_with(
        entry, minor_version=2, options={**options, "persistent_connection": True}
    )
    entry.minor_version = MAConfigFlow.MINOR_VERSION
    assert await integration.async_migrate_entry(hass, entry)
    assert update.call_count == 1


@pytest.mark.asyncio
async def test_control_wakes_staggered_poll(coordinator):
    co = coordinator
    co.adaptive = True
    co.hass.data = {"mitsubishi_matouch_next_poll": module.monotonic() + 20}
    poll = asyncio.create_task(co.async_refresh())
    await asyncio.sleep(0)
    assert not poll.done()
    await asyncio.wait_for(asyncio.gather(poll, co.async_set_operation_mode(HEAT)), 1)
    assert not co._control_pending.is_set()
    co._thermostat.async_get_status.assert_awaited_once()
    co._thermostat.async_apply_controls.assert_awaited_once()
    assert co.last_control == "confirmed"


@pytest.mark.asyncio
async def test_transient_cache_only_once(coordinator):
    from custom_components.mitsubishi_matouch.climate import MAClimate

    co = coordinator
    await co.async_refresh()
    entity = MAClimate(co)
    co._thermostat.async_get_status.side_effect = MAConnectionException()
    await co.async_refresh()
    assert entity.available and entity.extra_state_attributes["state_cached"]
    assert not co.last_update_success and co.update_interval.total_seconds() == 5
    await co.async_refresh()
    assert not entity.available
    co._thermostat.async_get_status.side_effect = None
    await co.async_refresh()
    assert entity.available and not co.cached_after_failure


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error", [module.MAPanelError(9), module.MAAuthException(), MAConnectionException()]
)
async def test_fault_or_stale_read_unavailable(coordinator, error):
    from custom_components.mitsubishi_matouch.climate import MAClimate

    await coordinator.async_refresh()
    if isinstance(error, MAConnectionException):
        coordinator._last_read_at -= 91
    coordinator._thermostat.async_get_status.side_effect = error
    await coordinator.async_refresh()
    assert not MAClimate(coordinator).available


@pytest.mark.asyncio
async def test_off_polls_and_first_control_share_authenticated_session(
    coordinator, monkeypatch
):
    from custom_components.mitsubishi_matouch.btmatouch import thermostat

    co = coordinator
    clock = 1000
    monkeypatch.setattr(thermostat, "monotonic", lambda: clock)
    monkeypatch.setattr(module, "monotonic", lambda: clock)
    co.hass.data = {}
    co.adaptive = True
    panel = co._thermostat = thermostat.Thermostat(
        0, SimpleNamespace(address=co._mac_address)
    )
    panel.persistent = co.persistent = True

    async def connect():
        panel._conn = SimpleNamespace(is_connected=True, disconnect=AsyncMock())

    panel.async_connect = AsyncMock(side_effect=connect)
    panel.async_login = AsyncMock()
    panel.async_logout = AsyncMock()
    panel.async_get_status = AsyncMock(return_value=status(OFF))
    panel.async_apply_controls = AsyncMock()
    try:
        for _ in range(121):
            await co.async_refresh()
            assert co.update_interval.total_seconds() == 30
            assert panel.ready
            clock += 30
        panel.async_apply_controls.assert_not_awaited()
        panel.async_get_status.return_value = status(HEAT)
        await co.async_set_operation_mode(HEAT)
        panel.async_apply_controls.assert_awaited_once()
        panel.async_connect.assert_awaited_once()
        panel.async_login.assert_awaited_once()
        assert co.last_control == "confirmed"
        assert co.update_interval.total_seconds() == 5
    finally:
        await co.async_shutdown()
    assert not panel.ready
