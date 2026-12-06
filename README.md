# Pixelwall — Home Assistant integration

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://github.com/hacs/integration)
[![Validate](https://github.com/PixelWall-nl/pixelwall-homeassistant/actions/workflows/validate.yml/badge.svg)](https://github.com/PixelWall-nl/pixelwall-homeassistant/actions/workflows/validate.yml)

Bedien je [Pixelwall](https://pixelwall.nl)-scherm vanuit Home Assistant en stuur er meldingen naartoe.
Home Assistant praat alleen met het scherm in je eigen netwerk. Het scherm haalt zijn beelden wel
van pixelwall.nl en geeft daarom door wat je stuurt (meldingen, helderheid, pagina's en de waarden
erop) aan pixelwall.nl, dat de beelden tekent.

## Wat krijg je?

Per scherm één apparaat met:

| Entiteit | Wat |
|---|---|
| `light.<scherm>` | Aan/uit en helderheid. Geldt tot het helderheidsschema de volgende keer verandert. |
| `select.<scherm>_app` | De app die nu in beeld is; kies er een om hem direct te tonen. |
| `switch.<scherm>_<app>_in_rotatie` | Per app: in de rotatie of niet. Zet bijvoorbeeld Qmusic uit zolang de radio iets anders speelt. Firmware 0.13.0-beta.7+. |
| `switch.<scherm>_rotatie` | De rotatie zelf. **Uit**: het scherm houdt vast wat het nu toont (zie [Eén app of pagina vasthouden](#één-app-of-pagina-vasthouden)). Firmware 0.13.19+. |
| `update.<scherm>_firmware` | Geïnstalleerde en nieuwste firmware; **Installeren** werkt het scherm direct bij (dat doet het anders zelf binnen een paar minuten). Firmware 0.13.2+. |
| `button.<scherm>_volgende_app` / `_vorige_app` | Door de apps bladeren (of een melding wegklikken). |
| `button.<scherm>_helderheidsschema_volgen` | Terug naar het schema na een handmatige helderheid. |
| `notify.<scherm>_melding` | Werkt met `notify.send_message`. |
| `binary_sensor.<scherm>_verbonden_met_pixelwall_nl` | Of het scherm zijn beelden kan ophalen. |
| `sensor.<scherm>_wifi_signaal` | Wifi-signaal (standaard uit). |

En de actie **`pixelwall.show_message`**, met titel, icoon, kleur en duur:

```yaml
action: pixelwall.show_message
data:
  device_id: 1234abcd…           # je Pixelwall (meerdere mag)
  title: Deurbel
  message: Er staat iemand voor de deur
  icon: bell                      # bell, info, warning, check, home, door, lock, car, mail,
                                  # thermometer, water, music, heart, sun, bolt
  color: [255, 200, 0]            # kleur van de balk
  duration: 20                    # seconden
```

Meldingen komen na elkaar in beeld, tussen P2000-meldingen (gaan voor) en de gewone apps.
Kan het scherm pixelwall.nl even niet bereiken, dan tekent het de melding zelf (firmware 0.13.2+).

## Eigen pagina's

Met **`pixelwall.set_page`** zet je je eigen gegevens op het scherm. Een pagina draait mee in de
rotatie (als de app *Home Assistant*) en heeft één van zes indelingen:

| `layout` | Wat |
|---|---|
| `grid` | 2×2 tegels (of 3×2 bij 5–6 items): waarde, icoon, label |
| `value` | één grote waarde met label |
| `list` | regels "label … waarde", bijvoorbeeld een afvalkalender |
| `gauge` | één waarde met een balk tussen `min` en `max` (accu, regenton, CO2) |
| `chart` | grafiek van de laatste waarden van het eerste item |
| `media` | nu speelt: hoesje, titel, artiest en voortgang van een mediaspeler (zie [Nu speelt](#nu-speelt-spotify-sonos-)) |

```yaml
action: pixelwall.set_page
data:
  device_id: 1234abcd…
  page: thuis                     # dezelfde naam opnieuw vervangt de pagina
  title: Thuis                    # optioneel, klein bovenaan
  layout: grid
  items:                          # maximaal 6
    - entity: sensor.woonkamer_temperatuur
      label: Binnen
      icon: thermometer
    - entity: sensor.buiten_temperatuur
      label: Buiten
      color: [136, 204, 255]
    - entity: sensor.zonnepanelen_vermogen
      label: Zon
      icon: sun
    - entity: sensor.thuisaccu
      label: Accu
      unit: "%"                   # standaard de eenheid van de entiteit
```

**Items met een `entity` volgen die vanzelf.** Je hoeft de pagina maar één keer in te stellen
(bijvoorbeeld vanuit Ontwikkelhulpmiddelen → Acties). Elke wijziging gaat daarna binnen een
seconde rechtstreeks naar het scherm, dat de waarde zelf invult: snel, zonder op pixelwall.nl te
wachten, en het blijft werken als pixelwall.nl even weg is. Daarna geeft het scherm de waarden ook
door aan pixelwall.nl, dat de pagina tekent; het ontwerp van je pagina's en de stand van de
entiteiten erop komen dus ook daar terecht. De integratie onthoudt de pagina's, ook na een herstart.

Items zonder entiteit krijgen een vaste `value`; die zet je later bij met **`pixelwall.set_values`**,
bijvoorbeeld vanuit een template:

```yaml
action: pixelwall.set_values
data:
  device_id: 1234abcd…
  page: afval
  values:
    gft: "{{ states('sensor.afval_gft') }}"
```

Eén pagina direct tonen in plaats van alle pagina's om de beurt: **`pixelwall.show_page`**, zie
[Eén app of pagina vasthouden](#één-app-of-pagina-vasthouden).

Een pagina weghalen: **`pixelwall.delete_page`** met `page`. Per scherm passen 8 pagina's.
Pagina's en lokale waarden hebben firmware 0.13.2 of nieuwer nodig.

## Nu speelt (Spotify, Sonos, …)

Met de indeling **`media`** toont het scherm wat een mediaspeler in Home Assistant speelt: hoesje,
titel, artiest, voortgang en album. Dit werkt met elke `media_player`, zoals Spotify, Sonos, Google
Cast, Apple TV en Music Assistant.

```yaml
action: pixelwall.set_page
data:
  device_id: 1234abcd…
  page: nu_speelt
  layout: media
  items:                          # één of meer mediaspelers (maximaal 6)
    - entity: media_player.spotify_robin
    - entity: media_player.woonkamer
```

- Van de spelers in `items` komt de eerste die **speelt** in beeld. Speelt er geen enkele, dan de
  eerste die gepauzeerd is: het hoesje is dan gedimd, en na 10 minuten pauze verdwijnt de pagina.
- Speelt er niets, dan slaat de pagina zijn beurt in de rotatie over. Je andere pagina's draaien
  gewoon door.
- Een nieuw nummer, pauzeren of doorspoelen gaat binnen een seconde naar het scherm. De
  voortgangsbalk loopt vanzelf door.
- Met `title` vervang je het kopje "NU SPEELT" door je eigen tekst.

Het hoesje haalt Home Assistant zelf op bij de speler, dus ook een hoesje dat alleen in je eigen
netwerk staat (Sonos). Home Assistant verkleint het tot 30×30 pixels met weinig kleuren. Het
scherm geeft titel, artiest, album, de naam van de speler, de voortgang en dat kleine hoesje
door aan pixelwall.nl, dat het beeld tekent. pixelwall.nl haalt zelf niets op uit je netwerk.
Passen lange titels en het hoesje samen niet in één bericht aan het scherm (1600 bytes), dan
worden de teksten eerst ingekort. Past het hoesje dan nog niet, dan blijft het weg.

## Eén app of pagina vasthouden

Net als bij Awtrix kun je de rotatie uitzetten: de schakelaar **`switch.<scherm>_rotatie`**. Staat
hij uit, dan blijft het scherm op de app (of pagina) die het op dat moment toont, tot je hem weer
aanzet. Heeft die app zelf meerdere pagina's, dan wisselen die gewoon door. Meldingen en
P2000-meldingen komen er nog wel tussen, en *Volgende app* / *Vorige app* of een app kiezen in
`select.<scherm>_app` werken ook: het scherm blijft daarna op de nieuwe app staan.

Met **`pixelwall.show_page`** zet je één van je eigen pagina's direct in beeld, in plaats van alle
Home Assistant-pagina's om de beurt:

```yaml
action: pixelwall.show_page
data:
  device_id: 1234abcd…
  page: energie                   # de naam van set_page
  duration: 300                   # optioneel: seconden (10–86400), standaard de duur van de app
```

Zonder `duration` staat de pagina er zo lang als bij de app Home Assistant is ingesteld; daarna gaat
de rotatie verder. Wil je hem houden, zet dan ook de rotatie uit:

```yaml
# Bij het koken: alleen de timerpagina, tot het eten op tafel staat.
actions:
  - action: pixelwall.show_page
    data:
      device_id: 1234abcd…
      page: keuken
  - action: switch.turn_off
    target:
      entity_id: switch.woonkamer_rotatie
# … en later:
  - action: switch.turn_on
    target:
      entity_id: switch.woonkamer_rotatie
```

Een pagina die (nog) niet met `set_page` is gemaakt, geeft een foutmelding. De rotatie uitzetten en
`show_page` hebben firmware 0.13.19 of nieuwer nodig (het scherm werkt zichzelf bij); op
pixelwall.nl zie je bij het scherm of de rotatie stilstaat, met een knop om hem te hervatten.

## Installatie

1. Het scherm moet firmware **0.9.0** of nieuwer hebben (werkt zichzelf automatisch bij).
2. HACS → ⋮ → *Custom repositories* → `https://github.com/PixelWall-nl/pixelwall-homeassistant`, type *Integration*.
3. Installeer **Pixelwall** en herstart Home Assistant.
4. Het scherm wordt vanzelf gevonden (*Instellingen → Apparaten & diensten*). Zo niet: *Integratie toevoegen → Pixelwall*, met `pixelwall-<id>.local` of het IP-adres.
5. Vul de **koppelsleutel** in: [pixelwall.nl](https://pixelwall.nl) → Schermen → je scherm → tab *Home Assistant*.

Maak je daar een nieuwe sleutel, dan vraagt Home Assistant vanzelf om de nieuwe.

Krijgt het scherm een ander adres, dan volgt de integratie het alleen als het scherm op het nieuwe
adres aantoont dat het de koppelsleutel kent, zonder dat Home Assistant die sleutel daarheen stuurt
(firmware 0.13.5+). Zo kan een ander apparaat in je netwerk zich niet als je scherm voordoen. Bij
oudere firmware blijft het oude adres staan; voeg het scherm dan opnieuw toe met het nieuwe adres.

## Lokale API

De integratie gebruikt de API op het scherm zelf; die kun je ook direct aanroepen (header `X-Pixelwall-Key`):

| | |
|---|---|
| `GET /api/info` | id, model, firmware, naam (zonder sleutel) |
| `GET /api/info?nonce=<32 hex>` | idem, plus `proof` = HMAC-SHA256(sleutel, `"pixelwall-proof:" + nonce`) in hex (firmware 0.13.5+) |
| `GET /api/state` | helderheid, aan/uit, huidige app, apps (met `enabled`), `rotation` (firmware 0.13.19+), wifi |
| `POST /api/brightness?value=0..100[&minutes=N]` | helderheid |
| `POST /api/power?state=on\|off\|toggle` | aan/uit |
| `POST /api/auto` | terug naar het schema |
| `POST /api/next`, `/api/previous` | volgende/vorige app |
| `POST /api/show` `{"app": "weather"}` | app tonen; met `"page"` alleen die pagina, met `"seconds"` (10–86400) zo lang (firmware 0.13.19+) |
| `POST /api/enable` `{"app": "weather", "enabled": false}` | app uit (of weer in) de rotatie |
| `POST /api/rotation` `{"enabled": false}` | rotatie pauzeren (het scherm houdt vast wat het toont) of weer laten lopen (firmware 0.13.19+) |
| `POST /api/update` | nu naar een firmware-update zoeken en installeren |
| `POST /api/page` `{page, title, layout, items}` | pagina instellen (`{page, delete: true}` haalt hem weg); `layout: media` met `items: []` en `media: {state, title, artist, album, player, duration, position, cover}` (cover: base64-PNG van max. 64×64) |
| `POST /api/values` `{page, values: {key: tekst}}` | waarden van een pagina, direct in beeld |
| `POST /api/notify` `{"title", "message", "icon", "color", "duration"}` | melding |

## Licentie

MIT
