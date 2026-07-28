"""Sensor platform for Powermeter V2."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfPower,
    UnitOfReactivePower,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import PowermeterV2ConfigEntry
from .const import (
    CONF_LLAVE,
    CONF_MEDIDOR_ID,
    CONF_NOMBRE,
    DOMAIN,
    MANUFACTURER,
    MODEL,
    SENSOR_CLOUD_ENERGY_DAILY,
    SENSOR_CLOUD_ENERGY_MONTHLY,
    SENSOR_CLOUD_ENERGY_YEARLY,
    SENSOR_CURRENT,
    SENSOR_FORECAST_DELTA_PERCENT,
    SENSOR_FORECAST_KWH,
    SENSOR_FORECAST_PREVIOUS_KWH,
    SENSOR_POWER,
    SENSOR_POWER_FACTOR,
    SENSOR_REACTIVE_POWER,
    SENSOR_VOLTAGE,
)
from .coordinator import PhaseReading, PowermeterV2Coordinator, PowermeterV2Data
from .history import CloudHistoryData, PowermeterV2HistoryCoordinator


@dataclass(frozen=True, kw_only=True)
class PowermeterV2SensorDescription(SensorEntityDescription):
    """Realtime WS sensor description."""

    value_fn: Callable[[PhaseReading], float | None]


@dataclass(frozen=True, kw_only=True)
class CloudSensorDescription(SensorEntityDescription):
    """Cloud history sensor description."""

    value_fn: Callable[[CloudHistoryData], float | None]


SENSORS: tuple[PowermeterV2SensorDescription, ...] = (
    PowermeterV2SensorDescription(
        key=SENSOR_VOLTAGE,
        translation_key=SENSOR_VOLTAGE,
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        suggested_display_precision=1,
        value_fn=lambda p: p.voltage,
    ),
    PowermeterV2SensorDescription(
        key=SENSOR_CURRENT,
        translation_key=SENSOR_CURRENT,
        device_class=SensorDeviceClass.CURRENT,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        suggested_display_precision=3,
        value_fn=lambda p: p.current,
    ),
    PowermeterV2SensorDescription(
        key=SENSOR_POWER,
        translation_key=SENSOR_POWER,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
        suggested_display_precision=1,
        value_fn=lambda p: p.power,
    ),
    PowermeterV2SensorDescription(
        key=SENSOR_REACTIVE_POWER,
        translation_key=SENSOR_REACTIVE_POWER,
        device_class=SensorDeviceClass.REACTIVE_POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfReactivePower.VOLT_AMPERE_REACTIVE,
        suggested_display_precision=1,
        value_fn=lambda p: p.reactive_power,
    ),
)

# No state_class on energy series: statistics are imported by history.py, so
# letting the recorder also compile them would write the same statistic_id twice.
CLOUD_SENSORS: tuple[CloudSensorDescription, ...] = (
    CloudSensorDescription(
        key=SENSOR_CLOUD_ENERGY_DAILY,
        translation_key=SENSOR_CLOUD_ENERGY_DAILY,
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        value_fn=lambda d: d.energy_daily,
    ),
    CloudSensorDescription(
        key=SENSOR_CLOUD_ENERGY_MONTHLY,
        translation_key=SENSOR_CLOUD_ENERGY_MONTHLY,
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        value_fn=lambda d: d.energy_monthly,
    ),
    CloudSensorDescription(
        key=SENSOR_CLOUD_ENERGY_YEARLY,
        translation_key=SENSOR_CLOUD_ENERGY_YEARLY,
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        value_fn=lambda d: d.energy_yearly,
    ),
    CloudSensorDescription(
        key=SENSOR_FORECAST_KWH,
        translation_key=SENSOR_FORECAST_KWH,
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        value_fn=lambda d: d.forecast_kwh,
    ),
    CloudSensorDescription(
        key=SENSOR_FORECAST_PREVIOUS_KWH,
        translation_key=SENSOR_FORECAST_PREVIOUS_KWH,
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        value_fn=lambda d: d.forecast_previous_kwh,
    ),
    CloudSensorDescription(
        key=SENSOR_FORECAST_DELTA_PERCENT,
        translation_key=SENSOR_FORECAST_DELTA_PERCENT,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=2,
        icon="mdi:chart-timeline-variant",
        value_fn=lambda d: d.forecast_delta_percent,
    ),
    CloudSensorDescription(
        key=SENSOR_POWER_FACTOR,
        translation_key=SENSOR_POWER_FACTOR,
        device_class=SensorDeviceClass.POWER_FACTOR,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=3,
        value_fn=lambda d: d.power_factor,
    ),
)


def _device_info(entry: PowermeterV2ConfigEntry) -> DeviceInfo:
    nombre = entry.data.get(CONF_NOMBRE) or "Powermeter"
    medidor_id = entry.data[CONF_MEDIDOR_ID]
    return DeviceInfo(
        identifiers={(DOMAIN, str(medidor_id))},
        name=nombre,
        manufacturer=MANUFACTURER,
        model=MODEL,
        serial_number=entry.data.get(CONF_LLAVE),
    )


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PowermeterV2ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up sensors."""
    coordinator = entry.runtime_data.coordinator
    history = entry.runtime_data.history_coordinator
    entities: list[SensorEntity] = [
        PowermeterV2Sensor(coordinator, entry, description)
        for description in SENSORS
    ]
    entities.extend(
        PowermeterV2CloudSensor(history, entry, description)
        for description in CLOUD_SENSORS
    )
    async_add_entities(entities)


class PowermeterV2Sensor(
    CoordinatorEntity[PowermeterV2Coordinator],
    SensorEntity,
):
    """Powermeter V2 realtime sensor."""

    entity_description: PowermeterV2SensorDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: PowermeterV2Coordinator,
        entry: PowermeterV2ConfigEntry,
        description: PowermeterV2SensorDescription,
    ) -> None:
        """Initialize."""
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_device_info = _device_info(entry)

    @property
    def available(self) -> bool:
        """Available when coordinator succeeded or has live data."""
        if self.coordinator.data and self.coordinator.data.primary is not None:
            return True
        return super().available

    @property
    def native_value(self) -> float | None:
        """Return value."""
        data: PowermeterV2Data | None = self.coordinator.data
        if data is None or data.primary is None:
            return None
        return self.entity_description.value_fn(data.primary)

    @property
    def extra_state_attributes(self) -> dict[str, str | int | None]:
        """Extra attributes."""
        data = self.coordinator.data
        if data is None:
            return {}
        return {
            "identificator": data.identificator,
            "channel_id": data.channel_id,
            "last_update": data.timestamp,
        }


class PowermeterV2CloudSensor(
    CoordinatorEntity[PowermeterV2HistoryCoordinator],
    SensorEntity,
):
    """Powermeter V2 cloud history / forecast sensor."""

    entity_description: CloudSensorDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: PowermeterV2HistoryCoordinator,
        entry: PowermeterV2ConfigEntry,
        description: CloudSensorDescription,
    ) -> None:
        """Initialize."""
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{entry.entry_id}_cloud_{description.key}"
        # Setting entity_id pins the object id, so ids don't depend on the
        # translated name (HA only honours this for newly registered entities).
        self.entity_id = f"sensor.powermeter_v2_{description.key}"
        self._attr_device_info = _device_info(entry)

    @property
    def available(self) -> bool:
        """Available when history coordinator has data."""
        if self.coordinator.data is not None:
            return True
        return super().available

    @property
    def native_value(self) -> float | None:
        """Return value."""
        data: CloudHistoryData | None = self.coordinator.data
        if data is None:
            return None
        return self.entity_description.value_fn(data)

    @property
    def extra_state_attributes(self) -> dict[str, str | None]:
        """Extra attributes."""
        data = self.coordinator.data
        if data is None:
            return {}
        return {"last_sync": data.last_sync}
