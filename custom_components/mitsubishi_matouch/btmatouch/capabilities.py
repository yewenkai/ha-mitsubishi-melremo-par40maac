"""Session 3 read-only capabilities. Layout based on cyaneous 1b4f851 (MIT)."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Capabilities:
    modes: tuple[str, ...]
    auto_kind: int
    fan_steps: int
    fan_auto: bool
    vertical_vane: int
    horizontal_steps: int
    display_unit: str
    step_c: float
    indoor_units: int

    @property
    def speeds(self) -> tuple[str, ...]:
        fixed = {
            2: ("low", "high"),
            3: ("low", "medium", "high"),
            4: ("quiet", "low", "medium", "high"),
        }.get(self.fan_steps, ())
        return (("auto",) if self.fan_auto else ()) + fixed


def parse_device_info(response: bytes) -> Capabilities:
    """Accept only the known 6-byte success header and 76/77-byte layouts."""
    if len(response) not in (82, 83) or response[:6] != bytes.fromhex("050000000000"):
        raise ValueError("Unsupported device information frame")
    data = response[6:]
    mode, airflow = data[1], data[23]
    auto = (mode >> 5) & 3
    fan = airflow & 7
    vane = (airflow >> 4) & 7
    horizontal = (data[25] >> 4) & 3
    if (
        data[0] & 31
        or data[2]
        or auto == 3
        or fan > 3
        or vane > 4
        or horizontal == 3
        or not mode & 0x6F
    ):
        raise ValueError("Unrecognized capability flags")
    modes = tuple(
        name
        for i, name in enumerate(("cool", "dry", "fan_only", "heat"))
        if mode & (1 << i)
    )
    unit = (data[24] >> 1) & 3
    return Capabilities(
        modes=modes + (("auto",) if auto else ()),
        auto_kind=auto,
        fan_steps=(0, 2, 3, 4)[fan],
        fan_auto=bool(airflow & 8),
        vertical_vane=vane,
        horizontal_steps=(0, 3, 7)[horizontal],
        display_unit="F" if unit >= 2 else "C",
        step_c=1.0 if unit == 1 else 0.5,
        indoor_units=sum(value & 1 for value in data[28:76:3]),
    )
