# Actuator control (Team 4, Epic 5)

Implements US-10 (turn on/off), US-11 (read state) and US-12 (record state changes).

## Architecture

```
application logic -> ActuatorControlService   turn_on(id) / turn_off(id) / get_state(id)
                     -> ActuatorHardware       generic interface, agreed with the electronics team
                        -> PortBasedHardware   our adapter: PortMapping (Team 1) + MicrocontrollerLink (Team 2)
```

The application logic never sees ports, pins or protocols. Changing the microcontroller or the
wiring only means providing another `ActuatorHardware` (or updating the mapping and the link);
the service and its callers stay the same.

## Usage

```python
from actuator_control import ActuatorControlService, PortBasedHardware

hardware = PortBasedHardware(port_mapping, microcontroller_link)   # or any ActuatorHardware
service = ActuatorControlService(actuator_registry, hardware, recorder)

result = service.turn_on("PUMP01")    # CommandResult(success, error)
state = service.get_state("PUMP01")    # ON, OFF or ERROR
```

## Run the tests

```
cd greenhouse-controller
python -m pytest actuator_control/tests
```

## Dependencies on other teams (interfaces in `interfaces.py`)

| Interface | Provided by | Story |
|---|---|---|
| `ActuatorRegistry.get_actuator(id)` | Team 1 | US-03 |
| `PortMapping.get_port(id)` | Team 1 | US-14 |
| `MicrocontrollerLink.write_port / read_port` | Team 2 | US-13 |
| `ActuatorHardware.turn_on / turn_off / get_state` | agreed with the electronics team | |
| `EventStore.append(record)` | Team 3 | US-06 |

These modules are not ready yet, so the tests use fakes (`tests/fakes.py`). Method names are
provisional and must be aligned with the real APIs before integration.

## Behavior

- `turn_on` sends port HIGH and `turn_off` sends port LOW (example: `PUMP01` on gives `GPIO_17` HIGH).
- A failed command (unknown actuator, no port mapped, hardware error) is reported in `CommandResult`.
- `get_state` returns what the hardware reports, not the last command sent. An unknown
  actuator raises `ActuatorNotFoundError`; a hardware failure gives `ERROR`.
- A state change is recorded only when the state differs from the last recorded one for that
  actuator. Repeating the current state is not a change. The first command is always recorded.
  After a restart the recorder starts empty, so the first command is recorded again.
- A failed command is not recorded, because no state change happened.
- Records are append-only; there is no update or delete. Timestamps are UTC (`YYYY-MM-DDTHH:MM:SSZ`).

## Event record format (shared with Team 3 and Team 5)

```json
{
  "greenhouse_id": "GH001",
  "actuator_id": "PUMP01",
  "actuator_type": "water_pump",
  "timestamp": "2026-10-02T10:32:00Z",
  "state": "ON"
}
```
