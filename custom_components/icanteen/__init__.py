import re
from datetime import date

import voluptuous as vol
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.service import async_register_admin_service
from homeassistant.util import dt as dt_util

from .orders import change_day
from .parser import menu

DOMAIN = "icanteen"

async def async_setup_entry(hass, entry):
    if not hass.services.has_service(DOMAIN, "set_day"):
        async def handle(call):
            clients = hass.data.get("icanteen_clients", {})
            pair = clients.get(call.data["account_id"])
            if pair is None:
                raise HomeAssistantError("Účet není dostupný.")
            client, coordinator = pair
            day = call.data["day"]
            try:
                selected = date.fromisoformat(day)
            except ValueError:
                raise HomeAssistantError("Neplatné datum.") from None
            if selected.isoformat() != day or selected < dt_util.now().date():
                raise HomeAssistantError("Nelze měnit minulý den.")
            ids = call.data["meal_ids"]
            if not ids or len(ids) != len(set(ids)) or any(not re.fullmatch(r"\d+", i) for i in ids):
                raise HomeAssistantError("Neplatný seznam jídel.")
            error = None
            async with client.lock:
                try:
                    root = await change_day(client.entry, day, ids, call.data["ordered"])
                    parsed = menu(root)
                    if day in parsed:
                        client.cache[day] = parsed[day]
                    else:
                        client.cache.pop(day, None)
                        client.cache_at = None
                except ValueError as exc:
                    error = str(exc)
                    client.cache.pop(day, None)
                    client.cache_at = None
                except Exception:
                    error = "Spojení selhalo. Zkontrolujte skutečný stav v jídelně."
                    client.cache.pop(day, None)
                    client.cache_at = None
            await coordinator.async_refresh()
            if error:
                raise HomeAssistantError(error)
            if not coordinator.last_update_success:
                raise HomeAssistantError("Změna potvrzena jídelnou, ale aktualizace senzorů selhala.")
        async_register_admin_service(hass, DOMAIN, "set_day", handle, schema=vol.Schema({
            vol.Required("account_id"): str,
            vol.Required("day"): str,
            vol.Required("meal_ids"): [str],
            vol.Required("ordered"): bool,
            vol.Required("confirm"): vol.In([True]),
        }))
    await hass.config_entries.async_forward_entry_setups(entry, ["sensor"])
    return True


async def async_unload_entry(hass, entry):
    ok = await hass.config_entries.async_unload_platforms(entry, ["sensor"])
    if ok:
        hass.data.get("icanteen_clients", {}).pop(entry.entry_id, None)
    return ok
