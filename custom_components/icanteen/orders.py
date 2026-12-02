"""Conservative, explicit whole-day changes using fresh server-generated actions."""
import re
from urllib.parse import urlsplit, parse_qs

import aiohttp

from .parser import parse, signed_in, login_form, txt

ACTION_RE = re.compile(r"ajaxOrder\(this,\s*'([^']+)'\s*,\s*'(\d{4}-\d{2}-\d{2})'\s*,\s*'([^']+)'\s*\)")
BUTTON_RE = re.compile(r"orderBtn-(\d+)-(\d{4}-\d{2}-\d{2})")

def buttons(root, day):
    result = {}
    for b in root.all("a"):
        match = BUTTON_RE.fullmatch(b.a.get("id", ""))
        if not match or match[2] != day:
            continue
        key = match[1]
        if key in result:
            raise ValueError("Duplicitní jídlo")
        action = ACTION_RE.search(b.a.get("onclick") or b.a.get("onClick") or "")
        url = None
        op = None
        if action and action[2] == day and action[3] != "disabled":
            candidate = urlsplit(action[1])
            q = parse_qs(candidate.query, keep_blank_values=True)
            if (not candidate.scheme and not candidate.netloc and not candidate.fragment
                    and candidate.path == "db/dbProcessOrder.jsp"
                    and q.get("ID") == [key] and q.get("day") == [day]
                    and len(q.get("token", [])) == 1 and q["token"][0]
                    and len(q.get("time", [])) == 1
                    and re.fullmatch(r"\d{13}", q["time"][0])
                    and q.get("type") in (["make"], ["delete"])):
                url, op = action[1], q["type"][0]
        ordered = b.has("has-order")
        state = txt(b.first(cls="bt-state")).casefold()
        # Unordered status must be explicit or come from a server-generated make action.
        known = ordered or state in ("neobjednáno", "odhlášeno") or op == "make"
        name = txt(b.first(cls="smallBoldTitle"))
        quantity = re.search(r"(\d+)\s*ks", txt(b.first(cls="warning")))
        result[key] = {
            "id": key, "name": name, "ordered": ordered if known else None,
            "quantity": int(quantity[1]) if quantity else None,
            "enabled": not b.has("disabled") and b.a.get("aria-disabled") != "true",
            "op": op, "url": url,
            "can_cancel": b.has("has-cancel"),
        }
    return result

def plan(items, expected_ids, desired):
    if not items or set(items) != set(expected_ids) or len(expected_ids) != len(items):
        raise ValueError("Nabídka jídel se změnila. Obnovte přehled.")
    if any(not item["name"] or item["ordered"] is None for item in items.values()):
        raise ValueError("Stav některého jídla není jednoznačný.")
    # Do not order multiple alternatives or alter multiple portions.
    if desired:
        names = [item["name"].casefold().strip() for item in items.values()]
        if len(set(names)) != len(names) or not set(names) <= {"přesnídávka", "snídaně", "oběd", "svačina", "večeře"}:
            raise ValueError("Jídelna nabízí nejednoznačné varianty. Použijte její web.")
    if desired and any(item["ordered"] and item["quantity"] != 1 for item in items.values()):
        raise ValueError("Nejednoznačný počet porcí. Použijte web jídelny.")
    pending = [i for i in items.values() if i["ordered"] != desired]
    op = "make" if desired else "delete"
    if any(not i["enabled"] or i["op"] != op or not i["url"]
           or (not desired and (not i["can_cancel"] or i["quantity"] != 1)) for i in pending):
        raise ValueError("Některé jídlo nelze změnit (uzávěrka, kredit nebo neověřená akce).")
    return pending

async def change_day(entry, day, expected_ids, desired):
    base = entry.data["url"].rstrip("/")
    if not re.fullmatch(r"https://strav\.nasejidelna\.cz/\d+", base):
        raise ValueError("Neplatná adresa jídelny.")
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15),
                                      connector=aiohttp.TCPConnector(force_close=True)) as session:
        async with session.get(base + "/login") as response:
            response.raise_for_status()
            fields = login_form(parse(await response.text()))
        if not fields.get("_csrf"):
            raise ValueError("Chybí přihlašovací token.")
        async with session.post(base + "/j_spring_security_check", data={
            **fields, "j_username": entry.data["username"], "j_password": entry.data["password"]
        }) as response:
            response.raise_for_status()
            if not signed_in(parse(await response.text())):
                raise ValueError("Přihlášení selhalo.")

        async def read_day():
            async with session.get(base + "/faces/secured/main.jsp", params={"day": day}) as response:
                response.raise_for_status()
                root = parse(await response.text())
            if not signed_in(root):
                raise ValueError("Přihlášení vypršelo.")
            return root, buttons(root, day)

        root, current = await read_day()
        pending = plan(current, expected_ids, desired)
        initial = {k: v["ordered"] for k, v in current.items()}
        completed = []
        for target in pending:
            # Fetch a fresh token and recheck all remaining operations before each write.
            try:
                root, current = await read_day()
                ready = plan(current, expected_ids, desired)
                expected_state = {k: desired if k in completed else v for k, v in initial.items()}
                if any(current[k]["ordered"] != v for k, v in expected_state.items()):
                    raise ValueError("Objednávky se mezitím změnily.")
                item = next((i for i in ready if i["id"] == target["id"]), None)
                if item is None:
                    raise ValueError("Stav jídla se změnil.")
                async with session.get(base + "/faces/secured/" + item["url"],
                                       allow_redirects=False,
                                       headers={"X-Requested-With": "XMLHttpRequest",
                                                "Referer": base + "/faces/secured/main.jsp?day=" + day}) as response:
                    if response.status != 200:
                        raise ValueError("Server odmítl změnu.")
                    body = await response.text()
                if body.lstrip().startswith("{") or parse(body).byid("kreditInclude") is None:
                    raise ValueError("Server nepotvrdil změnu.")
                root, current = await read_day()
                if set(current) != set(expected_ids) or current[item["id"]]["ordered"] != desired:
                    raise ValueError("Výsledek změny není potvrzen.")
                completed.append(item["id"])
            except Exception:
                # A timed-out request may have succeeded. Never retry a write blindly.
                raise ValueError(f"Změna zastavena. Potvrzeno {len(completed)} z {len(pending)} změn; zbytek ověřte v jídelně. Požadavek se automaticky neopakuje.") from None
        root, current = await read_day()
        if set(current) != set(expected_ids) or any(i["ordered"] != desired for i in current.values()):
            raise ValueError("Celodenní stav nebyl potvrzen. Ověřte jídelnu.")
        return root
