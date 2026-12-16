# My Honda+ for Home Assistant (unofficial)

[![GitHub Release][releases-shield]][releases]
[![GitHub Activity][commits-shield]][commits]
[![hacs_badge](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Unofficial Home Assistant custom component for Honda Connect Europe vehicles (My Honda+ app).

> **Europe only** — this integration uses the Honda Connect Europe API (My Honda+ app). It does **not** work with HondaLink (North America), Honda Connect (Japan/Asia), or any non-European Honda connected service.

Tested on Honda e. Should work with other Honda Connect Europe vehicles (e:Ny1, ZR-V, CR-V, Civic, HR-V, Jazz 2020+) but these are untested — contributions welcome!

## Disclaimer

This project is **unofficial** and **not affiliated with, endorsed by, or connected to Honda Motor Co., Ltd.** in any way.

- Use at your own risk. The authors accept no responsibility for any damage to your vehicle, account, or warranty.
- Honda may change their API at any time, which could break this integration without notice.
- Sending remote commands (lock, unlock, climate, charging) to your vehicle is your responsibility.
- This integration does not store or transmit your credentials to any third party. Authentication is performed directly with Honda's servers.

## Installation

### Prerequisites

- A supported Honda Connect Europe / My Honda+ vehicle
- A working My Honda+ account with email and password
- Access to the verification email Honda sends during first setup
- Home Assistant with access to the Marketplace (2026.11 and later), HACS (earlier versions), or manual custom-component installation

### Marketplace or HACS (recommended)

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=enricobattocchi&repository=myhondaplus-homeassistant&category=integration)

**Home Assistant 2026.11 and later (Marketplace)**

1. Click the button above to open this repository in the Marketplace
2. If the Marketplace asks for a GitHub connection, approve it. Custom repositories require this connection
3. Install "My Honda+" and complete the setup flow that opens. This step doesn't require a restart

Updates appear under **Settings > Updates**. After an update, a repair tells you when to restart Home Assistant.

If you installed the integration through HACS, Home Assistant migrates it to the Marketplace when it starts after the upgrade to 2026.11.

**Earlier Home Assistant versions (HACS)**

1. Click the button above to open this repository in HACS
2. Install "My Honda+"
3. Restart Home Assistant
4. Add the integration via Settings > Integrations > Add Integration > "My Honda+"

HACS tracks updates automatically.

### Manual installation

<details>
<summary>More details</summary>

1. Download the source code zip from the [latest release](https://github.com/enricobattocchi/myhondaplus-homeassistant/releases/latest)
2. Extract the `custom_components/myhondaplus` folder into your Home Assistant `config/custom_components/` directory
3. Restart Home Assistant
4. Add the integration via Settings > Integrations > Add Integration > "My Honda+"

</details>

## Removal

To remove the integration cleanly:

1. In Home Assistant, go to **Settings > Devices & Services > Integrations**
2. Open **My Honda+**
3. Use the menu and choose **Delete**
4. Restart Home Assistant if you installed the integration manually and want to remove the files from disk

If you installed through the Marketplace or HACS, uninstall it from there after removing the integration entry.
If you installed manually, delete the `custom_components/myhondaplus` directory from your Home Assistant `config/custom_components/` folder.

## Configuration

The integration will ask for:
- **Email**: Your My Honda+ account email
- **Password**: Your My Honda+ account password
- **Update interval**: How often to poll Honda's cached data (default: 600 seconds / 10 minutes)
- **Refresh from car interval**: How often to wake the TCU for fresh data (default: 43200 seconds / 12 hours, 0 to disable)

These refresh settings are stored as integration options and can be changed later from **Settings > Integrations > My Honda+ > Configure**.

All vehicles on your account are auto-detected and set up as separate devices under a single integration entry. Each vehicle's Honda+ nickname is used as its device name in Home Assistant.

On first setup, Honda will send a verification email. Copy the link URL (don't click it) and paste it in the verification step.

Installation parameters summary:
- **Integration source**: Marketplace, HACS, or manual installation
- **Verification link**: Required only when Honda asks to register the device authenticator

## Translations

The integration is fully translated in all Honda Connect Europe languages: Czech, Danish, Dutch, English, French, German, Hungarian, Italian, Norwegian, Polish, Slovak, Spanish, and Swedish.

## Entities

Entities are filtered based on the vehicle's capabilities — only features the vehicle actually supports are created (e.g., no EV charging entities on petrol cars, no climate controls if remote climate is not available). Honda's UI configuration hints are also respected (e.g., hiding window status or interior temperature where applicable).

Climate entities are created only for vehicles that support remote climate, since other vehicles report placeholder values. Vehicles that use remote engine start for climate control get no climate duration sensor and no climate temp, duration or defrost settings. The settings also respect Honda's hint to hide climate settings, which does not hide the sensors. The climate schedule sensor requires climate scheduling support. If a vehicle lost climate entities after an update, remove the leftovers from Settings > Devices & services > Entities, where they show as no longer provided.

Units are dynamic — the integration uses whatever the vehicle reports (km/miles, °C/°F).

Remote commands update the entity state only after the car confirms success. The lock entity shows "Locking..."/"Unlocking..." while waiting for confirmation. If a command times out, a persistent notification is created.

### Sensors
- **Battery & charging**: Battery level, Range (climate on), Range (climate off), Total range, Charge status, Plug status, Charge mode, Time to full charge
- **Climate**: Climate temperature (preset vehicles), Target temperature (vehicles with numeric climate control), Climate duration, Cabin temperature, Interior temperature
- **Vehicle**: Odometer, Speed, Home / Away, Ignition, Headlights, Parking lights
- **Other**: Warning lamps, Last updated
- **Trips**: Trips this month, Distance this month, Driving time this month, Avg consumption this month
- **Schedules**: Charge schedule (active rules count + full rules in attributes), Climate schedule (active rules count + full rules in attributes)
- **Geofence**: Geofence status (state, plus centre/radius/name in attributes)

The integration creates the Home/away, Ignition, and Interior temperature sensors only for BEVs and PHEVs. If you set up a non-plug-in hybrid or petrol vehicle on an earlier release, remove the three leftover entities from Settings > Devices & services > Entities, where they show as no longer provided.

Warning lamps expose the complete list of active indicator codes in the `indicators` attribute. The state is the number of active indicators: `0` when there are no warnings, or unknown when warning data is missing. The complete list is preserved even when it exceeds Home Assistant's 255-character state limit. Automations can read the full list with `state_attr('sensor.your_vehicle_warning_lamps', 'indicators')`.

### Binary Sensors
- **Climate active**: running/not running
- **Climate defrost**: on/off
- **Doors locked**: locked/unlocked
- **Doors** — open/closed
- **Windows** — open/closed
- **Hood** — open/closed
- **Trunk** — open/closed
- **Lights** — on/off

### Device Tracker
- **Location** — vehicle GPS position, shown on the HA map

### Lock
- **Doors** — lock/unlock with state from vehicle

### Switches
- **Climate** — start/stop pre-conditioning, with the defrost setting the vehicle reports (auto defrost off if it reports none)
- **Charging** — start/stop charging (reflects both manually and externally started charging)
- **Climate defrost** — enable/disable defrost setting on the vehicle
- **Auto refresh from car** — enable/disable the recurring refresh from car

### Selects
- **Climate temperature** — cooler / normal / hotter
- **Climate duration** — 10 / 20 / 30 minutes

### Buttons
- **Horn & lights** — flash lights and honk horn
- **Refresh** — re-fetch cached data from Honda's servers (instant, no car wake-up)
- **Refresh from car** — request fresh data from the vehicle (wakes the TCU)

### Numbers
- **Charge limit (home)** — 80-100% in steps of 5
- **Charge limit (away)** — 80-100% in steps of 5
- **Climate temperature**: temperature in degrees that Home Assistant sends at the next climate start, on vehicles with numeric climate control that report their temperature limits

## Services

Each service call requires selecting the vehicle to control via the **device** field, shown as a **Vehicle** dropdown in the Home Assistant UI.

### `myhondaplus.climate_on`

Start climate control on the vehicle with the requested settings.

```yaml
service: myhondaplus.climate_on
data:
  device: "<vehicle_device_id>"
  temp: "normal"      # cooler, normal, hotter
  duration: 30         # 10, 20, 30
  defrost: true
```

Vehicles with numeric climate control use `temperature` in degrees Celsius and `defrost`, and ignore `temp` and `duration`. If you leave `temperature` empty, the vehicle uses the **Climate temperature** number, then the target it reports, then its default.

```yaml
service: myhondaplus.climate_on
data:
  device: "<vehicle_device_id>"
  temperature: 21.5
  defrost: true
```

### `myhondaplus.set_charge_schedule`

Update the charge prohibition schedule (up to 2 rules). All rule fields are required. Pass `rules: []` to clear all rules.

Days must be a comma-separated list of `mon,tue,wed,thu,fri,sat,sun`. Times must be in `HH:MM` format (24-hour).

```yaml
service: myhondaplus.set_charge_schedule
data:
  device: "<vehicle_device_id>"
  rules:
    - days: "mon,tue,wed,thu,fri"
      location: "home"       # home, all
      start_time: "22:00"
      end_time: "06:00"
```

### `myhondaplus.set_climate_schedule`

Update the climate pre-conditioning schedule (up to 7 rules). `days` and `start_time` are required. Pass `rules: []` to clear all rules.

Days must be a comma-separated list of `mon,tue,wed,thu,fri,sat,sun`. Times must be in `HH:MM` format (24-hour).

```yaml
service: myhondaplus.set_climate_schedule
data:
  device: "<vehicle_device_id>"
  rules:
    - days: "mon,tue,wed,thu,fri"
      start_time: "07:00"
```

### `myhondaplus.car_finder_location`

Wake the TCU and request a fresh GPS fix from Honda's Car Finder endpoint. Returns the coordinates **and** the truthful moment the TCU acquired the fix — distinct from the dashboard-derived device tracker, whose timestamp is the server response time and gets regenerated on every poll.

Returns a service response (does not modify any sensor). Slow: ~30–90s, wakes a sleeping car, costs one command-quota slot. The reported coordinates may differ from the device tracker — TCU-side GPS can drift while the dashboard-cached fix is server-smoothed.

```yaml
service: myhondaplus.car_finder_location
data:
  device: "<vehicle_device_id>"
response_variable: fix
```

The response object has `latitude`, `longitude`, `timestamp` (the real TCU fix-time), `speed`, `speed_unit` (`km/h`), `course_heading`, and `ignition`.

### `myhondaplus.set_geofence`

Create or update the geofence, centred on the car's current location (from the dashboard), matching the official app. Pick a radius preset in kilometres or miles; miles are converted to kilometres before sending. The name is fixed to "Geofence".

The geofence sensor moves to `activating`, then `active` once Honda confirms (this can take a couple of minutes). If the dashboard has no GPS fix, the call fails with "Location unknown".

```yaml
service: myhondaplus.set_geofence
data:
  device: "<vehicle_device_id>"
  radius: "5 km"
```

`radius` is one of `1 km`, `5 km`, `10 km`, `20 km`, `30 km`, `0.5 mi`, `1 mi`, `5 mi`, `10 mi`, `20 mi` (default `1 km`). It is always stored in kilometres, so a miles preset is reported converted (for example `10 mi` becomes `16.1`).

### `myhondaplus.clear_geofence`

Delete the geofence. The geofence sensor moves to `deactivating`, then `inactive`.

```yaml
service: myhondaplus.clear_geofence
data:
  device: "<vehicle_device_id>"
```

## Upgrading to 5.6.0

Climate active, Climate defrost, and Doors locked have moved from `sensor` to `binary_sensor`, with states translated by Home Assistant. Update dashboards, scripts, and automations to use the new `binary_sensor` entity IDs and `on`/`off` states instead of `True`/`False`. For Doors locked, `off` means locked and `on` means unlocked, following Home Assistant's lock binary sensor convention. Check the actual new entity IDs in Home Assistant, especially if you customized the old ones.

The new entities are created automatically when the integration loads. No reauthentication or reconfiguration is needed. After updating references, remove the old, unavailable sensor entities from Home Assistant's entity settings. Historical states remain associated with the old sensor IDs.

Warning lamps now always report a count instead of indicator text or `none`; the entity ID stays the same. Update automations that compare the state to `none` to compare it to `0`. To match a specific indicator, use membership in `state_attr('sensor.your_vehicle_warning_lamps', 'indicators') or []` instead of searching the state text.

## Troubleshooting

<details>
<summary><strong>Verification email never arrives</strong></summary>

Honda sends the verification email to the address on your My Honda+ account. Check your spam folder. If it still doesn't arrive, try removing and re-adding the integration — Honda sometimes takes a few minutes to send it.
</details>

<details>
<summary><strong>"Account locked" error</strong></summary>

Honda locks accounts after several failed login attempts. Wait 15–30 minutes and try again. Make sure your credentials work in the My Honda+ mobile app first.
</details>

<details>
<summary><strong>Entities show "unavailable" after setup</strong></summary>

The first data fetch can take up to a minute. If entities remain unavailable, check the Home Assistant logs under **Settings > System > Logs** and filter for `myhondaplus`. Common causes: expired session (triggers automatic reauth), or Honda's servers returning errors temporarily.
</details>

<details>
<summary><strong>Session expired and reauthentication</strong></summary>

When Honda ends the session, Home Assistant asks you to re-authenticate My Honda+. Enter your email and password. If Home Assistant already has a registered device, that's all it needs, and the integration reconnects by itself, without a restart.

If Honda sends a verification email anyway, don't click the button in it: opening the link uses it up. Right-click the button, copy the link address, and paste it in the verification step. Always use the link from the latest email.
</details>

<details>
<summary><strong>Remote commands (lock, climate, charging) time out</strong></summary>

Remote commands require the car's TCU (telematics unit) to be reachable. Commands may fail if the car is in an underground garage, has poor cellular reception, or if the 12V battery is low. A persistent notification is created when a command times out.
</details>

<details>
<summary><strong>Location not updating</strong></summary>

GPS updates depend on the "Refresh from car" interval in the integration options. The car must have cellular reception for the TCU to respond. If the dashboard-derived location (the device tracker) is stale, try the **Refresh from car** button. For a fresh on-demand GPS fix straight from the TCU (with the truthful fix-time), call the `myhondaplus.car_finder_location` service.
</details>

<details>
<summary><strong>Multiple vehicles</strong></summary>

All vehicles on your account are automatically detected and added as separate devices under a single integration entry. If you add a new vehicle to your Honda+ account, remove and re-add the integration to pick it up.
</details>

## Related projects

- [pymyhondaplus](https://github.com/enricobattocchi/pymyhondaplus): Python client library and CLI for the Honda Connect Europe API
- [myhondaplus-desktop](https://github.com/enricobattocchi/myhondaplus-desktop): Desktop GUI application

### Community projects

Third-party projects built on this integration. They're maintained by their own authors, not by this project; report issues in their repositories.

- [myhondaplus-vehicle-card](https://github.com/Danieldiazi/myhondaplus-vehicle-card): Unofficial Lovelace card for My Honda+ vehicles in Home Assistant, with automatic entity discovery and HACS support

---

[releases-shield]: https://img.shields.io/github/release/enricobattocchi/myhondaplus-homeassistant.svg
[releases]: https://github.com/enricobattocchi/myhondaplus-homeassistant/releases
[commits-shield]: https://img.shields.io/github/commit-activity/y/enricobattocchi/myhondaplus-homeassistant.svg
[commits]: https://github.com/enricobattocchi/myhondaplus-homeassistant/commits/main
