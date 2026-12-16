from datetime import datetime, timedelta, timezone

import pytest

from actuator_control import (
    Actuator,
    ActuatorControlService,
    ActuatorEventRecorder,
    ActuatorNotFoundError,
    ActuatorState,
    InMemoryEventStore,
    JsonLinesEventStore,
    PortBasedHardware,
)
from fakes import FakeHardware, FakeLink, FakePortMapping, FakeRegistry

PUMP = Actuator(id="PUMP01", type="water_pump", greenhouse_id="GH001")
FAN = Actuator(id="FAN01", type="fan", greenhouse_id="GH001")
PORTS = {"PUMP01": "GPIO_17", "FAN01": "GPIO_22"}


class Clock:
    """Deterministic clock that advances one minute on every call."""

    def __init__(self) -> None:
        self.now = datetime(2026, 10, 2, 10, 32, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        value = self.now
        self.now += timedelta(minutes=1)
        return value


@pytest.fixture
def link():
    return FakeLink()


@pytest.fixture
def store():
    return InMemoryEventStore()


@pytest.fixture
def service(link, store):
    return ActuatorControlService(
        FakeRegistry(PUMP, FAN),
        PortBasedHardware(FakePortMapping(PORTS), link),
        ActuatorEventRecorder(store, Clock()),
    )


# --- US-10: turn on / turn off ---------------------------------------------
def test_turn_on_drives_the_mapped_port_high(service, link):
    result = service.turn_on("PUMP01")
    assert result.success and result.error is None
    assert link.writes == [("GPIO_17", True)]


def test_turn_off_drives_the_port_low(service, link):
    service.turn_on("PUMP01")
    service.turn_off("PUMP01")
    assert link.writes[-1] == ("GPIO_17", False)


def test_command_only_touches_the_requested_actuator(service, link):
    service.turn_on("FAN01")
    assert link.writes == [("GPIO_22", True)]


def test_unknown_actuator_is_reported_and_nothing_is_sent(service, link):
    result = service.turn_on("NOPE")
    assert not result.success
    assert "NOPE" in result.error
    assert link.writes == []


def test_actuator_without_a_port_is_reported(link):
    service = ActuatorControlService(
        FakeRegistry(PUMP, FAN), PortBasedHardware(FakePortMapping({"PUMP01": "GPIO_17"}), link)
    )
    result = service.turn_on("FAN01")
    assert not result.success and "FAN01" in result.error
    assert link.writes == []


def test_hardware_failure_is_reported(service, link):
    link.fail = True
    result = service.turn_on("PUMP01")
    assert not result.success
    assert "link down" in result.error


def test_service_works_with_any_hardware_layer():
    hardware = FakeHardware()
    service = ActuatorControlService(FakeRegistry(PUMP), hardware)
    assert service.turn_on("PUMP01").success
    assert service.turn_off("PUMP01").success
    assert hardware.calls == [("on", "PUMP01"), ("off", "PUMP01")]


# --- US-11: read state ----------------------------------------------------
def test_state_reflects_what_the_hardware_reports(service, link):
    assert service.get_state("PUMP01") is ActuatorState.OFF
    link.levels["GPIO_17"] = True  # changed on the hardware, not by us
    assert service.get_state("PUMP01") is ActuatorState.ON


def test_state_is_error_when_the_hardware_cannot_be_read(service, link):
    link.fail = True
    assert service.get_state("PUMP01") is ActuatorState.ERROR


def test_reading_an_unknown_actuator_raises(service):
    with pytest.raises(ActuatorNotFoundError):
        service.get_state("NOPE")


def test_get_state_works_with_any_hardware_layer():
    service = ActuatorControlService(FakeRegistry(PUMP), FakeHardware())
    service.turn_on("PUMP01")
    assert service.get_state("PUMP01") is ActuatorState.ON


# --- US-12: record state changes -------------------------------------------
def test_unsuccessful_command_is_not_recorded(service, link, store):
    link.fail = True
    service.turn_on("PUMP01")
    service.turn_on("NOPE")
    assert store.all() == []


def test_event_record_has_the_agreed_format(service, store):
    service.turn_on("PUMP01")
    assert store.all() == [
        {
            "greenhouse_id": "GH001",
            "actuator_id": "PUMP01",
            "actuator_type": "water_pump",
            "timestamp": "2026-10-02T10:32:00Z",
            "state": "ON",
        }
    ]


def test_history_is_kept_and_never_overwritten(service, store):
    service.turn_on("PUMP01")
    service.turn_off("PUMP01")
    service.turn_on("PUMP01")
    states = [r["state"] for r in store.all()]
    times = [r["timestamp"] for r in store.all()]
    assert states == ["ON", "OFF", "ON"]
    assert times == sorted(set(times))


def test_repeating_the_current_state_is_not_a_change(service, store):
    service.turn_on("PUMP01")
    service.turn_on("PUMP01")
    assert len(store.all()) == 1


def test_each_actuator_is_tracked_separately(service, store):
    service.turn_on("PUMP01")
    service.turn_on("FAN01")
    assert [r["actuator_id"] for r in store.all()] == ["PUMP01", "FAN01"]


def test_jsonl_store_appends_one_line_per_event_and_keeps_history(tmp_path):
    path = tmp_path / "data" / "actuator_events.jsonl"
    service = ActuatorControlService(
        FakeRegistry(PUMP),
        FakeHardware(),
        ActuatorEventRecorder(JsonLinesEventStore(str(path)), Clock()),
    )
    service.turn_on("PUMP01")
    service.turn_off("PUMP01")

    assert len(path.read_text(encoding="utf-8").splitlines()) == 2
    # a new store instance reads the same history: nothing was overwritten
    assert [r["state"] for r in JsonLinesEventStore(str(path)).all()] == ["ON", "OFF"]


def test_returned_records_are_copies(store):
    store.append({"state": "ON"})
    store.all()[0]["state"] = "OFF"
    assert store.all()[0]["state"] == "ON"
