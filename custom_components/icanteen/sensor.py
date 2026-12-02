import asyncio
import calendar
import logging
from datetime import timedelta
import aiohttp

from homeassistant.components.sensor import SensorEntity
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, CoordinatorEntity, UpdateFailed
from homeassistant.util import dt as dt_util

from .parser import parse, signed_in, login_form, account, menu, parse_orders, parse_payments, parse_history, date_iso, txt
import re

_LOGGER = logging.getLogger(__name__)
DAYS = ["Pondělí","Úterý","Středa","Čtvrtek","Pátek","Sobota","Neděle"]
SECURED = "/faces/secured/"

def month_dates(today):
    return [today.replace(day=i) for i in range(1,calendar.monthrange(today.year,today.month)[1]+1)]

def build_days(dates, menus, orders):
    result = []
    for d in dates:
        key = d.isoformat()
        day_orders = [o for o in (orders or []) if o["date"] == key]
        meals = [dict(m) for m in menus.get(key, [])]
        for o in day_orders:
            meal = next((m for m in meals if m["name"] == o["name"]), None)
            if meal is None:
                meal = {"name": o["name"], "food": o["food"], "allergens": [],
                        "timings": [], "reason": "", "can_change": None, "price": None}
                meals.append(meal)
            meal.update(ordered=o["ordered"] > 0 if o["ordered"] is not None else None,
                        quantity=o["ordered"], issued=o["issued"], order_total=o["price"])
            if o["ordered"] is not None:
                meal["status"] = "objednáno" if o["ordered"] else "neobjednáno"
        result.append({"date": key, "label": DAYS[d.weekday()]+" "+d.strftime("%d.%m."),
                       "meals": meals, "menu_loaded": key in menus})
    return result

def summarize(orders, dates):
    if orders is None:
        return None
    keys = {d.isoformat() for d in dates}
    selected = [o for o in orders if o["date"] in keys and (o["ordered"] or 0)>0]
    if any(o["price"] is None for o in selected):
        return None
    return round(sum(o["price"] for o in selected),2)

class Client:
    def __init__(self, entry):
        self.entry = entry
        self.cache = {}
        self.cache_at = None
        self.cache_day = None
        self.lock = asyncio.Lock()

    async def fetch(self):
        now = dt_util.now()
        today = now.date()
        tomorrow = today+timedelta(days=1)
        monday = today-timedelta(days=today.weekday())
        week = [monday+timedelta(days=i) for i in range(5)]
        next_week = [monday+timedelta(days=i+7) for i in range(5)]
        month = month_dates(today)
        base = self.entry.data["url"].rstrip("/")
        if not re.fullmatch(r"https://strav\.nasejidelna\.cz/\d+", base):
            raise ValueError("Neplatna adresa iCanteen")
        errors = []
        timeout = aiohttp.ClientTimeout(total=15)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async def get(path, params=None, auth=True):
                async with session.get(base+path, params=params) as response:
                    response.raise_for_status()
                    root = parse(await response.text())
                if auth and not signed_in(root):
                    raise ValueError("Prihlaseni vyprselo")
                return root

            login = await get("/login", auth=False)
            fields = login_form(login)
            if not fields.get("_csrf"):
                raise ValueError("Chybi CSRF")
            async with session.post(base+"/j_spring_security_check", data={
                **fields, "j_username": self.entry.data["username"],
                "j_password": self.entry.data["password"]
            }) as response:
                response.raise_for_status()
                root = parse(await response.text())
            if not signed_in(root):
                raise ValueError("Prihlaseni selhalo")
            data = account(root)
            if today.isoformat() in (fresh := menu(root)):
                self.cache[today.isoformat()] = fresh[today.isoformat()]
            for key, path, parser in (
                ("orders","objednavky.jsp",parse_orders),
                ("payments","platby.jsp",parse_payments),
                ("history","historie.jsp",parse_history)
            ):
                try:
                    page = await get(SECURED+path)
                    if not page.all("table","tableDataShow"):
                        raise ValueError("Tabulka nenalezena")
                    data[key] = parser(page)
                    if key == "orders":
                        scope = re.search(r"od:\s*(\d{2}\.\d{2}\.\d{4})\s*do:\s*(\d{2}\.\d{2}\.\d{4})", txt(page))
                        data["order_scope"] = [date_iso(x) for x in scope.groups()] if scope else None
                    # No valid data: do not claim a zero balance or a zero meal count.
                    if not data[key]:
                        data[key] = None
                        errors.append(key+": prazdna nebo neznama tabulka")
                except Exception:
                    data[key] = None
                    errors.append(key+": nedostupne")

            if self.cache_day != today or self.cache_at is None or now-self.cache_at >= timedelta(hours=2):
                wanted = sorted(set(month+week+next_week+[today,tomorrow]))
                # Month uses lazy placeholders. Read only requested days, not unrelated endpoints.
                try:
                    monthpage = await get(SECURED+"month.jsp")
                    advertised = {n.a.get("id","")[4:] for n in monthpage.walk()
                                  if n.a.get("id","").startswith("day-")}
                except Exception:
                    advertised = set()
                    errors.append("mesicni prehled nedostupny")
                fail = 0
                for d in wanted:
                    key = d.isoformat()
                    if d.weekday()>=5 or (d<today and key in self.cache):
                        continue
                    if d>=today and advertised and key not in advertised and d in month:
                        continue
                    if key == today.isoformat() and key in fresh:
                        continue
                    try:
                        await asyncio.sleep(.2)
                        daypage = await get(SECURED+"main.jsp", {"day":key})
                        parsed = menu(daypage)
                        if key in parsed:
                            self.cache[key] = parsed[key]
                        else:
                            self.cache.pop(key,None)
                        fail = 0
                    except Exception:
                        self.cache.pop(key,None)
                        errors.append("menu "+key+" nedostupne")
                        fail += 1
                        if fail >=3:
                            errors.append("dalsi pozadavky na menu zastaveny")
                            break
                self.cache_day, self.cache_at = today, now
                keep = {d.isoformat() for d in wanted}
                self.cache = {k:v for k,v in self.cache.items() if k in keep}

        orders = data["orders"]
        for key, dates in (("menu_today",[today]),("menu_tomorrow",[tomorrow]),("menu_week",week),
                           ("menu_next_week",next_week),("menu_month",month)):
            data[key] = build_days(dates,self.cache,orders)
        for key, dates in (("cost_today",[today]),("cost_week",week),("cost_next_week",next_week),("cost_month",month)):
            scope = data.get("order_scope")
            covered = scope and all(scope) and scope[0] <= min(dates).isoformat() and scope[1] >= max(dates).isoformat()
            data[key] = summarize(orders,dates) if covered else None
        payments = data["payments"]
        for key, predicate in (("last_food_payment",lambda t:t=="stravné"),
                               ("last_school_payment",lambda t:t=="školné - platba")):
            matches = [p for p in (payments or []) if p["amount"]>0 and predicate(p["type"].casefold())]
            data[key] = max(matches,key=lambda p:p["date"]) if matches else None
        data["sync"] = now.isoformat()
        data["menu_sync"] = self.cache_at.isoformat() if self.cache_at else None
        data["errors"] = errors
        return data

SPECS = [
    ("credit","iCanteen Kredit","mdi:wallet","CZK"),
    ("limit","iCanteen Limit","mdi:cash-lock","CZK"),
    ("remaining","iCanteen Zbyva","mdi:cash","CZK"),
    ("ordered_until","iCanteen Objednano do","mdi:calendar-check",None),
    ("menu_today","iCanteen Jidelnicek Dnes","mdi:silverware-fork-knife",None),
    ("menu_tomorrow","iCanteen Jidelnicek Zitra","mdi:silverware-fork-knife",None),
    ("menu_week","iCanteen Jidelnicek Tyden","mdi:calendar-week",None),
    ("menu_next_week","iCanteen Jidelnicek Pristi Tyden","mdi:calendar-week",None),
    ("menu_month","iCanteen Jidelnicek Mesic","mdi:calendar-month",None),
    ("orders","iCanteen Objednavky","mdi:clipboard-list",None),
    ("payments","iCanteen Platby","mdi:bank-transfer",None),
    ("history","iCanteen Historie","mdi:history",None),
    ("last_food_payment","iCanteen Posledni Platba Stravne","mdi:cash","CZK"),
    ("last_school_payment","iCanteen Posledni Platba Skolne","mdi:cash","CZK"),
    ("cost_today","iCanteen Utrata Dnes","mdi:cash","CZK"),
    ("cost_week","iCanteen Utrata Tyden","mdi:cash","CZK"),
    ("cost_next_week","iCanteen Utrata Pristi Tyden","mdi:cash","CZK"),
    ("cost_month","iCanteen Utrata Mesic","mdi:cash","CZK"),
    ("sync","iCanteen Synchronizace","mdi:sync",None),
]

async def async_setup_entry(hass, entry, async_add_entities):
    client = Client(entry)
    async def update():
        try:
            async with client.lock:
                return await client.fetch()
        except Exception as err:
            raise UpdateFailed("Nacitani iCanteen selhalo") from err
    coordinator = DataUpdateCoordinator(hass,_LOGGER,name="iCanteen",
        config_entry=entry, update_method=update, update_interval=timedelta(minutes=30))
    await coordinator.async_config_entry_first_refresh()
    hass.data.setdefault("icanteen_clients", {})[entry.entry_id] = (client, coordinator)
    async_add_entities([CanteenSensor(coordinator,entry,*s) for s in SPECS])

class CanteenSensor(CoordinatorEntity,SensorEntity):
    def __init__(self,coordinator,entry,key,name,icon,unit):
        super().__init__(coordinator)
        self.key = key
        self._account_id = entry.entry_id
        self._account_name = entry.data.get("account_name") or entry.title
        self._card_key = name.lower().replace(" ", "_").removeprefix("icanteen_")
        self._attr_name = name
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_icon = icon
        self._attr_native_unit_of_measurement = unit

    @property
    def native_value(self):
        val = self.coordinator.data.get(self.key)
        if self.key.startswith("menu_"):
            return f"{sum(bool(d['meals']) for d in val)}/{len(val)} dní" if val is not None else None
        if self.key.startswith("last_"):
            return val["amount"] if val else None
        if isinstance(val,list):
            return len(val)
        return val

    @property
    def extra_state_attributes(self):
        return {
            **self._data_attributes(),
            "icanteen_account_id": self._account_id,
            "icanteen_account_name": self._account_name,
            "icanteen_key": self._card_key,
        }

    def _data_attributes(self):
        data = self.coordinator.data
        val = data.get(self.key)
        if self.key.startswith("menu_"):
            return {"days":val or [],"menu_sync":data.get("menu_sync")}
        if self.key in ("orders","payments","history"):
            return {"rows":val or [],"source_available":val is not None,
                    "note":"Rozsah dle vychoziho filtru iCanteen"}
        if self.key.startswith("last_"):
            return {k:v for k,v in (val or {}).items() if k!="amount"}
        if self.key.startswith("cost_"):
            return {"note":"Cena objednane stravy, vcetne budoucich objednavek; nezahrnuje skolne"}
        if self.key=="sync":
            return {"errors":data.get("errors",[]),"menu_sync":data.get("menu_sync")}
        return {}
