import re
from html.parser import HTMLParser
from datetime import datetime

class Node:
    def __init__(self, tag="", attrs=()):
        self.tag, self.a, self.children = tag, dict(attrs), []
    def has(self, name):
        return name in self.a.get("class", "").split()
    def walk(self):
        for c in self.children:
            if isinstance(c, Node):
                yield c
                yield from c.walk()
    def all(self, tag=None, cls=None):
        return [n for n in self.walk() if (tag is None or n.tag == tag) and (cls is None or n.has(cls))]
    def first(self, tag=None, cls=None):
        return next(iter(self.all(tag, cls)), None)
    def byid(self, id_):
        return next((n for n in self.walk() if n.a.get("id") == id_), None)
    def text(self, skip=()):
        if self.tag in skip or self.tag in ("script", "style"):
            return ""
        return "".join(c.text(skip) if isinstance(c, Node) else c for c in self.children)

class Tree(HTMLParser):
    VOID = set("area base br col embed hr img input link meta param source track wbr".split())
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node()
        self.stack = [self.root]
    def handle_starttag(self, tag, attrs):
        if tag in ("td", "th", "tr", "li", "p") and self.stack[-1].tag == tag:
            self.stack.pop()
        n = Node(tag, attrs)
        self.stack[-1].children.append(n)
        if tag not in self.VOID:
            self.stack.append(n)
    def handle_startendtag(self, tag, attrs):
        self.stack[-1].children.append(Node(tag, attrs))
    def handle_endtag(self, tag):
        for i in range(len(self.stack)-1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                break
    def handle_data(self, data):
        self.stack[-1].children.append(data)

def parse(html):
    t = Tree()
    t.feed(html)
    return t.root

def clean(value):
    return re.sub(r"\s+", " ", value or "").strip()

def txt(n, skip=()):
    return clean(n.text(skip)) if n else ""

def money(s):
    m = re.search(r"[-−]?\s*\d[\d\s]*,\d{2}", s or "")
    if not m:
        return None
    return float(re.sub(r"\s+", "", m.group()).replace("−", "-").replace(",", "."))

def date_iso(s):
    try:
        return datetime.strptime(clean(s), "%d.%m.%Y").date().isoformat()
    except ValueError:
        return None

def quantity(s):
    m = re.search(r"(\d+)\s*ks", s)
    return int(m.group(1)) if m else None

def login_form(root):
    return {n.a["name"]: n.a.get("value", "") for n in root.all("input")
            if n.a.get("name") in ("_csrf", "terminal", "targetUrl")}

def signed_in(root):
    return root.byid("Kredit") is not None and not any(
        n.a.get("name") == "j_password" for n in root.all("input"))

def account(root):
    n = root.byid("Kredit")
    title = n.a.get("title", "") if n else ""
    credit = re.search(r"Aktuální stav kreditu je\s*(.*?)Kč", title)
    limit = re.search(r"limit účtu je\s*(.*?)Kč", title)
    c = money(credit.group(1)) if credit else None
    l = money(limit.group(1)) if limit else None
    if c is None or l is None:
        raise ValueError("Chybi kredit nebo limit")
    return {"credit": c, "limit": l, "remaining": round(c-l,2),
            "ordered_until": txt(root.byid("PoslObj")) or None}

def menu(root):
    result = {}
    for item in root.all(cls="jidelnicekItem"):
        b = next((n for n in item.all("a") if re.fullmatch(
            r"orderBtn-\d+-\d{4}-\d{2}-\d{2}", n.a.get("id",""))), None)
        m = item.first(cls="jidWrapCenter")
        if not b or not m:
            continue
        day = b.a["id"][-10:]
        try:
            price = float(b.a.get("data-price",""))
        except ValueError:
            price = None
        name = txt(b.first(cls="smallBoldTitle"))
        if not name:
            continue
        status = txt(b.first(cls="bt-state"))
        action = re.search(r"[?&]type=(make|delete)(?:&|\'|$)", b.a.get("onclick") or "")
        op = action.group(1) if action else None
        ordered = True if b.has("has-order") else (False if status.casefold() in ("neobjednáno", "odhlášeno") or op == "make" else None)
        allergens = sorted({int(txt(n)) for n in m.all(cls="alg-no") if txt(n).isdigit()})
        food = re.sub(r"\s+([,.;])", r"\1", txt(m, ("sub",))).strip(" ,")
        timings = [txt(n) for n in item.all(cls="timing-row")]
        result.setdefault(day, []).append({
            "meal_id": b.a["id"].split("-")[1],
            "day_action": op,
            "name": name, "food": food, "price": price,
            "allergens": allergens, "status": status or ("objednáno" if ordered is True else "neobjednáno" if ordered is False else "nezjištěno"),
            "ordered": ordered, "quantity": quantity(txt(b.first(cls="warning"))),
            "can_change": not b.has("disabled") and b.a.get("aria-disabled") != "true",
            "reason": b.a.get("data-reason-text",""), "timings": [t for t in timings if t],
        })
    return result

def rows(root):
    for table in root.all("table", "tableDataShow"):
        for tr in table.all("tr"):
            yield [txt(n) for n in tr.children if isinstance(n, Node) and n.tag in ("td","th")]

def parse_orders(root):
    result = []
    for r in rows(root):
        if len(r) < 8 or not date_iso(r[0]):
            continue
        # The diagnostic header: date, variant, description, order date, counter, ordered, issued, price.
        result.append({"date": date_iso(r[0]), "name": r[1], "food": r[2],
                       "ordered_at": r[3], "counter": r[4], "ordered": quantity(r[5]),
                       "issued": quantity(r[6]), "price": money(r[7])})
    return result

def parse_payments(root):
    return [{"date": date_iso(r[0]), "method": r[1], "type": r[2],
             "amount": money(r[3]), "note": r[4] if len(r)>4 else ""}
            for r in rows(root) if len(r)>=4 and date_iso(r[0]) and money(r[3]) is not None]

def parse_history(root):
    return [{"date": date_iso(r[0]), "description": r[1], "amount": money(r[2])}
            for r in rows(root) if len(r)>=3 and date_iso(r[0]) and money(r[2]) is not None]
