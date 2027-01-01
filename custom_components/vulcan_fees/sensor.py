from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfCurrency
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([VulcanFeesSensor(coordinator, entry)])


class VulcanFeesSensor(CoordinatorEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = UnitOfCurrency.PLN
    _attr_icon = "mdi:cash"
    _attr_has_entity_name = True
    _attr_name = "Kwota do zapłaty"

    def __init__(self, coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_amount"

    @property
    def native_value(self):
        return self.coordinator.data["amount"]

    @property
    def extra_state_attributes(self):
        data = self.coordinator.data
        return {
            "rachunek": data.get("account"),
            "tytul": data.get("title"),
            "operacja": data.get("operation"),
            "data_synchronizacji": data.get("synchronized"),
            "uczen": data.get("student"),
        }
