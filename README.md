# iCanteen for Home Assistant

Neoficiální integrace českého školního stravování iCanteen. / Unofficial integration for Czech school meal portal iCanteen.

**Beta 2.2.0-beta.1** — tested by the author with one canteen and Home Assistant 2026.11.3 before generalizing the configuration. The public variant has not yet been tested end-to-end. Not affiliated with the portal vendor.

## Funkce / Features

- Kredit, limit účtu, zbývající částka a datum objednané stravy / Credit, account limit, remaining allowance and last ordered date.
- Denní, týdenní, příští týden a měsíční jídelníček včetně cen, alergenů, stavů a dostupných časů / Daily, weekly and monthly menus with available prices, allergens, statuses and timing.
- Objednávky, výdej, historie plateb, poslední stravné a školné / Orders, issued meals, payment history and latest meal and tuition payments.
- Cena objednané stravy za období / Ordered meal cost by period, not the same as actual paid amounts.
- Volitelná vlastní karta / Optional custom dashboard card.

## Instalace / Installation

### Ručně / Manual

1. Download this repository, copy `custom_components/icanteen` into Home Assistant's `/config/custom_components/`.
2. Restart Home Assistant.
3. Settings → Devices & services → Add integration → iCanteen.
4. Enter your own HTTPS canteen address (e.g. `https://strav.nasejidelna.cz/<canteen-number>`) and your credentials. A trailing `/login` is accepted.

### HACS (experimental)

Add this repository as a custom repository, category **Integration**, and select iCanteen. Restart Home Assistant and add the integration as above. HACS metadata is included, but installation has not yet been verified and this project is not in the default HACS catalog.

## Dashboard

Copy `frontend/sw-icanteen-card.js` into `/config/www/`. Add `/local/sw-icanteen-card.js?v=2.2.0` as a JavaScript module in dashboard resources. Add a manual card:

```yaml
type: custom:sw-icanteen-card
title: Školní stravování
```

Optional: set `canteen_url` to your own HTTPS iCanteen login address to show an external link. For installations with multiple accounts or changed entity IDs, the card accepts an `entities` mapping from its keys to actual sensor IDs. Default entity IDs are `sensor.icanteen_<key>`.

## Více jídelen / Multiple accounts

Přidejte integraci znovu pro každého strávníka, i pokud používá jinou jídelnu. Volitelné jméno strávníka slouží jako popisek účtu. Po aktualizaci integrace i JavaScriptové karty a restartu Home Assistantu karta automaticky seskupí senzory podle účtu, umožní přepínání a zobrazí společnou cenu objednaného stravného za aktuální měsíc, pokud jsou dostupné všechny částky. Původní identifikátory senzorů zůstávají zachovány. Dříve přidaný účet bez popisku lze označit pomocí `account_names` (mapa ID účtu na popisek).

Add the integration again for each diner, with an optional account label. Update both the integration and card, restart HA and reload your browser. The card discovers account groups, supports switching, and shows combined monthly ordered meal cost only when all accounts have valid values. Existing entity unique IDs remain unchanged. Set `account` to an exact unique label or config entry ID to pin a card to one account. The previous manual `entities` mapping remains supported.

```yaml
type: custom:sw-icanteen-card
title: Školní stravování
account: Dítě 1
```

Omit `account` to show the account switcher. Account-specific external links can be set using `canteen_urls` keyed by config entry ID. Multi-account live testing is still pending.

## Celodenní strava / Whole-day changes (experimental)

Enable the buttons explicitly by adding `enable_day_actions: true` to the dashboard card. Only administrators can call the action. Each change needs confirmation. The server is queried afresh before every change; only its own matching make/delete actions are used. The integration stops on a failure and never blindly retries. Multiple alternatives or portions and locked meals are rejected. There is no transactional rollback. Actual ordering and cancellation have not yet been live-tested. Keep the official portal available for verification.

## Omezení / Limitations

Experimental whole-day changes are available only with explicit opt-in and admin permissions. The operation is not atomic; partial changes may occur, so verify the official portal on any error. Reordering is only attempted when the portal provides an explicit supported make action and alternatives are unambiguous. Bank account information and automatic payments are not supported. Data depends on each canteen's configuration, HTML and default date filters. Missing menu information does not mean no meals are ordered. Menu cache normally refreshes every two hours; account data every 30 minutes. Manual refresh does not bypass the menu cache. Login failures may leave the config entry in a retry state. Do not rely on this beta for allergen safety, order deadlines, or accounting without checking the official portal.

Credentials are stored in the Home Assistant config entry. Keep your HA instance and backups private. Entity attributes may include meal and payment history; restrict dashboard access appropriately. Do not attach real credentials, tokens, student names or unredacted logs to issues.

## Licence / License

MIT. Contributions and anonymized compatibility reports are welcome.
