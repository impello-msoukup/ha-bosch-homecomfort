# Bosch Home Comfort (Open Web API) pro Home Assistant

[English](README.md)

Integrace zobrazí topný systém Bosch v Home Assistantu. Používá oficiální [Open Web API od Bosche](https://developer.bosch-homecomfortgroup.com/developer/k40/open-web-api/) a hodnoty pouze čte. Nastavení topení změnit nemůže.

Jde o komunitní projekt, který není s Boschem nijak spojený.

## Podporované systémy

- **Brány:** K 30 RF a podle dokumentace Bosch i K 40 RF.
- **Vyzkoušeno s:** tepelným čerpadlem vzduch-voda Bosch 6000 AW s bránou K 30 RF, firmware 16.00.01.
- **Home Assistant:** 2026.11.0 nebo novější.

Fungovat by měly i další systémy s těmito bránami. Integrace vytvoří jen entity, které váš systém nabízí.

## Instalace

### HACS

1. V nabídce HACS zvolte **Vlastní repozitáře**.
2. Přidejte `https://github.com/impello-msoukup/ha-bosch-homecomfort` jako **Integraci**.
3. Stáhněte **Bosch Home Comfort (Open Web API)** a restartujte Home Assistant.

### Ručně

1. Zkopírujte složku `custom_components/bosch_homecomfort` do složky `custom_components` v konfiguraci Home Assistantu.
2. Restartujte Home Assistant.

## Nastavení

1. Na [portálu Bosch pro vývojáře](https://developer.bosch-homecomfortgroup.com/console/api-keys/) vytvořte API klíč. Přihlaste se účtem SingleKey ID, který používáte v mobilní aplikaci. Stačí klíč **jen pro čtení**.
2. V Home Assistantu otevřete **Nastavení → Zařízení a služby → Přidat integraci** a vyhledejte **Bosch Home Comfort (Open Web API)**.
3. Vložte klíč.

Pokud nezvolíte jinak, klíč platí 90 dní. Potom vás Home Assistant požádá o nový. Vyměnit ho můžete i dříve volbou **Překonfigurovat** v nabídce integrace. Entity i jejich historie zůstanou zachované.

## Entity

| Zařízení | Entity |
| --- | --- |
| Tepelné čerpadlo | Venkovní a výstupní teplota, teplota zpátečky, požadovaná výstupní teplota, potřeba tepla, stav, výkon, příkon, starty a provozní doba kompresoru, stav a příkon elektrického ohřevu, aktivní poruchy |
| Tepelné čerpadlo, energie | Spotřeba kompresoru (celkem, topení, teplá voda) a elektrického ohřevu, vyrobené teplo (celkem, topení, teplá voda), topný faktor |
| Topný okruh | Požadovaná teplota v místnosti, teplota v místnosti, režim, sezóna |
| Teplá voda | Teplota, požadovaná teplota, režim, jednorázový ohřev |

- Teplota v místnosti je vypnutá, pokud při nastavení nebylo připojené pokojové čidlo.
- Jedenáct diagnostických senzorů, hlavně teploty chladiva, je ve výchozím stavu vypnutých.
- Topný faktor platí za celou dobu od uvedení čerpadla do provozu.

Do panelu Energie přidejte **Spotřeba kompresoru** a **Spotřeba elektrického ohřevu** jako jednotlivá zařízení.

## Jak často se data čtou

Bosch povoluje 1 000 požadavků denně na bránu, společně pro všechny vaše API klíče. Integrace čte provozní hodnoty každých 5 minut a počitadla vždy ve 25. a 55. minutě každé hodiny, celkem asi 625 požadavků denně. Druhé čtení je krátce předtím, než Home Assistant uzavře hodinové statistiky, aby byly přesné. Když se čtení počitadel nepovede, zopakuje se až dvakrát, vždy po minutě. Když zapnete hodně entit, čte méně často, aby limit nepřekročila.

## Známá omezení

- Místní přístup neexistuje. Bez internetu nebo cloudu Bosch jsou entity nedostupné.
- Údaje o kompresoru se týkají jen prvního zdroje tepla. Kaskády zatím podporované nejsou.

## Odebrání

Otevřete **Nastavení → Zařízení a služby**, vyberte integraci a v její nabídce zvolte **Smazat**. Potom ji odeberte v HACS, případně smažte zkopírovanou složku, a restartujte Home Assistant. API klíč můžete zrušit na portálu Bosch pro vývojáře.

## Řešení potíží

V nabídce integrace stáhněte diagnostiku a přiložte ji k [hlášení chyby](https://github.com/impello-msoukup/ha-bosch-homecomfort/issues). API klíč ani číslo brány neobsahuje.

## Vývoj

Testy potřebují Python 3.14 a používají zaznamenané odpovědi, takže k nim API klíč potřeba není.

```bash
python3.14 -m venv .venv
.venv/bin/pip install -r requirements_test.txt
.venv/bin/pip install --no-deps pytest-homeassistant-custom-component==0.13.375
.venv/bin/python tests/run.py
```

Nový jazyk přidáte zkopírováním `translations/en.json` do souboru pojmenovaného podle kódu jazyka a překladem textů.

## Licence

[MIT](LICENSE)
