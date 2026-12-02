import re
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType


class ICanteenConfigFlow(config_entries.ConfigFlow, domain="icanteen"):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            base = user_input["url"].strip().rstrip("/")
            if base.endswith("/login"):
                base = base[:-6]
            if not re.fullmatch(r"https://strav\.nasejidelna\.cz/\d+", base):
                errors["url"] = "invalid_url"
            else:
                user_input["url"] = base
                user_input["username"] = user_input["username"].strip()
                await self.async_set_unique_id(base + ":" + user_input["username"])
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title="iCanteen", data=user_input)
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({
                vol.Required("url"): str,
                vol.Required("username"): str,
                vol.Required("password"): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
            }),
            errors=errors,
        )
