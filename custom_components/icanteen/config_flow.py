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
                for existing in self._async_current_entries():
                    if (existing.data.get("url", "").rstrip("/").removesuffix("/login") == base
                            and existing.data.get("username") == user_input["username"]):
                        return self.async_abort(reason="already_configured")
                await self.async_set_unique_id(base + ":" + user_input["username"])
                self._abort_if_unique_id_configured()
                label = user_input.get("account_name", "").strip()
                user_input["account_name"] = label
                return self.async_create_entry(title=label or "iCanteen", data=user_input)
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({
                vol.Optional("account_name"): str,
                vol.Required("url"): str,
                vol.Required("username"): str,
                vol.Required("password"): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
            }),
            errors=errors,
        )
