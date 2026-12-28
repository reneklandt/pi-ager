# Version history of the rewrite

Newest version first. The version number is based on Pi-Ager 4.1.3 by the Pi-Ager team, “mod” stands for this rewrite.

## 4.1.3-mod 1.8.15 (28.12.2026)
- New: groundwork for a ready-made SD card image. With it the Pi-Ager starts without installation and opens its own Wi-Fi right away
- New: the image detects a connected Nextion display by itself, transfers the matching firmware and switches the display on. Without a display it tries again at every power-on. Other displays are not written to
- New: home network, passwords, host name and SSH can be entered in the file `pi-ager.txt` on the SD card before the first start. The Pi-Ager then removes the passwords from the file
- Existing installations do not change

## 4.1.3-mod 1.8.14 (23.12.2026)
- Operation: while control is running, “Start control” is greyed out. While it is off, “Stop control” is greyed out. Previously both buttons could always be clicked. If the control service does not respond, both remain usable

## 4.1.3-mod 1.8.13 (23.12.2026)
- Control: if the outside temperature moves into a range for which nothing has been learned yet, the values of the nearest range apply. Previously the control started from zero there, the compressor switched on and off too late and the temperature swung more

## 4.1.3-mod 1.8.12 (23.12.2026)
- Cabinet calibration: the start values now take the “Offset by target temperature” (curve) into account. It already shifts the switching points by a fixed amount, which was not subtracted before. After a calibration the compressor therefore switched on too late at first until the control had unlearned it
- Cabinet calibration: the humidifier test waits until the humidity is steady and subtracts any remaining rise. The compressor dries the cabinet strongly, afterwards the humidity rises again by itself; this used to count as humidifier run-on
- Cabinet calibration: the swing in the table only counts from the first counted cycle, the drop after approaching is no longer included

## 4.1.3-mod 1.8.11 (22.12.2026)
- Sensors: in the list of Bluetooth devices found, the button “Firmware and settings” was cut off on the right since 1.8.3. The buttons are now below the respective MiThermometer, also on the phone
- MiThermometer: if the firmware is already up to date, the flash button stays visible, greyed out with “Firmware is up to date”, instead of disappearing

## 4.1.3-mod 1.8.10 (22.12.2026)
- Cabinet calibration: the order depends on the outside temperature. If it is colder outside than most of the temperatures, it measures from cold to warm. The temperatures close to normal operation come first, and what the heater cannot reach is at the end instead of the beginning. If it is warm outside or there is no outside sensor, it stays warm to cold
- Cabinet calibration: from cold to warm the heating test at the end is skipped if the heater run-on was already measured while holding

## 4.1.3-mod 1.8.9 (22.12.2026)
- Cabinet calibration: the run-on from approaching no longer counts for the start values. Compressor or heater run for a long time without a break there, so the run-on is larger than in normal operation. It is still shown in the log and table, and one more normal cycle is measured instead. If there are not yet two counted cycles at the maximum duration, the step runs up to twice as long
- Cabinet calibration: if the compressor cools down to a temperature that the heater then holds (or vice versa), the first cycle no longer counts because it still contains the run-on of the other device

## 4.1.3-mod 1.8.8 (22.12.2026)
- Cabinet calibration: if the cabinet holds a temperature by itself because it is almost equally warm outside, this step ends early (everything off for one hour, and no switching foreseeable from the outside temperature or the trend). The humidifier test is still done first. Messages, log and table show “holds by itself”. Previously the Pi-Ager waited there up to the maximum duration (4 hours) for cooling cycles that never come
- Cabinet calibration: for such steps a single run-on from approaching is no longer applied as a start value, because it is larger than during normal cycling

## 4.1.3-mod 1.8.7 (22.12.2026)
- Cabinet calibration: if the cabinet makes no further progress while approaching a temperature (less than 0.5 °C in 30 minutes, after 45 minutes at the earliest), it moves on to the next reachable temperature by itself. Further temperatures that the same device cannot reach either are skipped right away. This is shown in the messages, the log and as “not reachable” in the table; it does not affect the start values. Previously the Pi-Ager waited up to the maximum duration (4 hours) per temperature

## 4.1.3-mod 1.8.6 (22.12.2026)
- Measure maximum humidity: the last result stays on the page permanently, with date and time, highest value, average, temperature and applied saturation. Previously it was gone after a restart

## 4.1.3-mod 1.8.5 (22.12.2026)
- Maximum humidity measurement: message and page now state the highest measured value and the average of the last 15 minutes separately. Previously the average was labelled “at most”

## 4.1.3-mod 1.8.4 (22.12.2026)
- Home Assistant: button “Neues Webcam-Bild” (new webcam picture). It sends a command to `<Name>/webcam/neu` via MQTT; the Pi-Ager briefly switches on the light, takes a picture and sends it back. Only with the webcam enabled and Home Assistant being set up automatically
- Locked buttons are visibly greyed out in every layout. Previously “Start calibration” and “Start measurement” were locked but looked as usual. A page that is already open now follows within 5 seconds

## 4.1.3-mod 1.8.3 (22.12.2026)
- MiThermometer inside as well: separate field for name or MAC directly below “Sensor in the cabinet” and below “Outside sensor”. Two MiThermometers (inside and outside) work at the same time; the device search offers “As outside sensor” and “As inside sensor”. An existing setting is carried over
- Flashing the MiThermometer: the Pi first asks the vendor (pvvx on GitHub) for the latest firmware, checks it and transfers it. Without internet it uses the included 5.9
- Flashing the MiThermometer: the message “ATT error: 0x0e” appeared although the firmware had been transferred completely, because the sensor restarts immediately on the final command. Now the version query afterwards decides. If the connection drops midway, a second attempt follows
- The footer sits at the bottom of the window on short pages
- English: missing translations for “Reset learned values” and “Calibration running”

## 4.1.3-mod 1.8.2 (22.12.2026)
- Maximum humidity measurement: compressor and heater rest meanwhile, because cooling dehumidifies and locks out the humidifier. They only step in if the temperature deviates from the setpoint by more than 2 °C. Previously temperature control continued normally and pushed the measured value down
- Overview: during a calibration temperature and humidity show “Setpoint –”, the control heading shows “Calibration running”
- Calibration: “Start calibration” and “Start measurement” are greyed out while a measurement or calibration is running, and locked after a click until the page reloads. The control service also rejects simultaneous or repeated starts
- “Reset learned values” only after two confirmations
- Scales: zero point and reference value can be saved with any number of decimals. Previously the browser rejected the three decimals written by tare
- Messages now also show operating steps and sequences: control started/stopped, curing schedule, start, end and result of the humidity measurement, relay test per device, light/UV by hand, scale tared, operating hours and learned values reset, and changed settings (passwords only as “changed”)
- Webcam: “New picture” is only available when logged in; without login the overview shows the last picture
- MQTT: Home Assistant sets up the Pi-Ager as a device automatically (autodiscovery), with all available values and the webcam picture. If you already created the values by hand, choose “webcam picture only” or “off” under Settings → MQTT
- MQTT: every new webcam picture goes to `<Name>/webcam/bild`

## 4.1.3-mod 1.8.1 (21.12.2026)
- Settings: the help “i” always sits right after the field name, even when the name wraps. So far it slipped onto its own line or to the right edge for long names

## 4.1.3-mod 1.8.0 (21.12.2026)
- Clearer settings:
  - New start page with tiles per area (control, equipment, notifications and data, system). For accessories the tile shows whether it is on or off
  - Search across all settings and controls (e.g. “hysteresis”, “tare”). A hit jumps straight to the field and highlights it
  - MQTT, webcam and Nextion display are separate pages instead of a shared one. The settings file stays the same
  - Every tool sits with its settings: calibration (calibrate chamber, maximum humidity, reset learned values) under control, camera search with the webcam, firmware with the Nextion display, Bluetooth search with sensors, tare and wizard with scales
  - Help for a field via a small “i” next to the label instead of a link under every field
- System on separate pages: device, system load, maintenance (operating hours, relay test), update and backup, log, database, access (password). “Accessories” and duplicate cards are gone, “About” is in the footer of every page
- Old bookmarks keep working: `/system#update`, `#kalibrierung` etc. and `/einstellungen/anbindung` lead to the new pages
- On phones, tabs and the page navigation scroll the active entry into view

## 4.1.3-mod 1.7.4 (21.12.2026)
- Services sandboxed (systemd): the web interface may only write to its own directories (`/var/lib/pi-ager`, `/etc/pi-ager`, `/run/pi-ager`), the rest of the system is read-only for it, plus its own `/tmp`, no access to home directories, kernel settings, modules, clock and hostname. Rating of `systemd-analyze security`: 9.1 (“unsafe”) → 3.6 (“OK”)
- The control service stays root (GPIO, I²C, SPI, shutdown on an empty UPS battery) but also gets its own `/tmp` and no access to home directories, kernel modules, clock and hostname: 9.6 → 6.7

## 4.1.3-mod 1.7.3 (21.12.2026)
- Watchdog for the control service: it reports to systemd in every control cycle. If it hangs without crashing (e.g. a blocked I²C or SPI bus), systemd restarts it after 90 seconds, and on start all relays go off. So far the relays then stayed as they were, possibly with heating or cooling on for good
- Hardware watchdog (install.sh): if the whole Pi hangs, it restarts by itself after 15 seconds. Uninstalling undoes this
- Memory protection: the control service has priority when memory runs short. The web interface (at most 200 MB), MiThermometer reception (120 MB) and the display service (100 MB) are limited so that a memory leak never pushes out the control

## 4.1.3-mod 1.7.2 (21.12.2026)
- Fewer writes to the SD card (so far about 2 GB a day while idle):
  - The web interface no longer writes every page request to the system journal, only errors. With the overview open that was more than 200 lines an hour
  - The control service keeps its connection to the readings database open and writes with `synchronous=NORMAL` (WAL). So far every save forced a sync with the card on closing. A power cut loses at most the last reading, the database stays intact
  - If the Monitor64 push keeps failing the same way, the error is logged once instead of every minute. Reachable again is logged once as well
- Outgoing requests (Monitor64, Gotify, Pushover, Telegram, webcam) identify as `Pi-Ager/<version>`. Cloudflare rejected the former default “Python-urllib” with 403
- The overview and live displays stop polling while the tab is hidden and update at once when you come back
- Easter egg: a small game in the web interface. How to find it is not told here

## 4.1.3-mod 1.7.1 (21.12.2026)
- Webcam enlarged like the pictures in the manual: the large picture lies over the dimmed page. A click anywhere (beside it or on the picture), ✕ at the top right, Esc or the back button close it, and the page stays where it was. So far the picture almost filled the black screen, and a click on the picture did nothing
- Database: “1 row” for a single result row

## 4.1.3-mod 1.7.0 (21.12.2026)
- New: System → Database – like “database administration” (phpLiteAdmin) in the original, view and change the stored data directly:
  - Readings (`verlauf.sqlite3`): page through, filter by time range, change single rows (values and relays) or delete them, delete the rows of a time range (e.g. wrong readings while the door was open). Before the first change of the day a copy `verlauf.sqlite3.vor-bearbeitung` is made
  - Settings (`settings.json`, the table config in the original): every value on its own, expert values included, with the same checks as the settings pages; passwords are not shown, an empty field leaves them unchanged
  - Runtime data (operation, operating hours, learned values, active messages) read only
  - SQL query on the readings, read only (at most 500 rows, stopped after 5 seconds)
- The readings database is now writable for the group www-data (so far read only), so that the web interface can change rows. Set when the control service restarts

## 4.1.3-mod 1.6.9 (2026-12-21)
- Backups on the Pi can only be downloaded with the password of the web interface and are then encrypted with it (`.tar.gz.enc`, as on the NAS; decrypt under Settings → Backup to NAS or by command). Previously being logged in was enough and the file was unencrypted, although it contains credentials
- The ZIP export of the settings also requires the password (stays unencrypted so it can be imported directly on another Pi)
- The session key of the web interface is no longer part of any backup, including those on the Pi (previously only left out on the NAS). It could be used to forge a login. After restoring a backup, log in again once

## 4.1.3-mod 1.6.8 (2026-12-21)
- Backup to NAS in one place: Settings → Backup to NAS now holds, besides the settings, the last result, the encryption, “Back up to NAS now” and decryption. System → Update and backup keeps the backups on the Pi (“Back up now” backs up on the Pi only) with a link to the NAS page

## 4.1.3-mod 1.6.7 (2026-12-21)
- Overview: when operation is off, the start page no longer shows sensor readings (inside, outside, meat probes, current, scales show “–”), only set values and settings – like the original. During a calibration the values stay visible
- System → Log → “Relays (switching events)”: every switching event with set and actual values, dew point, absolute humidity, outside values and the state of all relays, the switched ones in red – like logfile.txt of the original Pi-Ager. The download uses its text layout (blocks with `****************`, changed relays marked with `*`)

## 4.1.3-mod 1.6.6 (2026-12-21)
- System → Device: the “Raspberry Pi” card spans the full width, the values are side by side, restart, shutdown and log at the top right
- System load: history and process list can be collapsed (remembered in the browser); the current values stay visible. Collapsed, the page does not fetch what it does not show

## 4.1.3-mod 1.6.5 (2026-12-21)
- The backup on the NAS is encrypted with the password of the web interface (AES-256-GCM, key derived with scrypt). It contains entered credentials (e-mail, Telegram, MQTT, hotspot), and an NFS share is often readable for the whole home network. The key is created on login and when the password is set and stays on the Pi only (`/etc/pi-ager/sicherung.key`, never part of a backup). After the update log out and in again once; until then the NAS backup is unencrypted, but only readable for its owner
- Decrypt under System → Update and backup → Data backup (upload file, enter password) or with `python3 -m piager.werkzeuge.verschluesselung entschluesseln`. After a password change older backups need the old password; without the password a backup cannot be opened
- Backups on the NAS (including the SD image) are only readable for their owner (previously for everyone); encrypted and old unencrypted copies are rotated together
- The NAS backup no longer contains the session key of the web interface
- Note on the ZIP export: the archive contains entered credentials

## 4.1.3-mod 1.6.4 (2026-12-21)
- System → Device → “System load”: CPU, memory and load as history (1, 6 or 24 hours, measured every 30 seconds), plus the current values including swap and the processes with the highest load (program, service, user, CPU and memory, sortable). Measured by the web interface itself from /proc only, without extra packages; the history survives a restart of the web interface, but not of the Pi
- Gotify help: example address from the documentation range (192.0.2.10)

## 4.1.3-mod 1.6.3 (2026-12-20)
- The web interface shows the Pi-Ager logo as icon in the browser tab, in bookmarks and on the home screen of phones and tablets (previously no icon). `/favicon.ico` is available without login

## 4.1.3-mod 1.6.2 (2026-12-20)
- install.sh slims down the operating system for the Pi Zero 2 W (can be skipped with `--ohne-entschlacken`):
  - Off: daily download of the package lists (about 150 MB, minutes of full load; only when no automatic updates are set up), manual page index, e2scrub, pNFS block layout, Bluetooth media control, cloud-init after the first setup
  - Sound off, graphics memory 64 instead of 256 MB, camera detection off when no camera is attached
  - System log kept permanently (at most 20 MB), so errors can still be traced after a restart
- deinstallieren.sh reverts this and also removes the hotspot service piager-wlan (1.6.0), which it forgot before

## 4.1.3-mod 1.6.1 (2026-12-20)
- Bluetooth (MiThermometer): with every scan, i.e. every minute, the service left a connection to the system D-Bus open. dbus-daemon queued all Bluetooth messages from the surroundings for it and after almost two days used more than 250 MB, over half the memory of the Pi Zero. Now it stays at one connection
- Scanning runs continuously instead of restarting every minute. It only restarts when the sensor has sent nothing for 5 minutes, another sensor is selected or a device search is requested. The constant starting and stopping made the Pi's Bluetooth chip hang (“Unable to disable scanning”); after that no readings arrived at all
- If the Bluetooth chip hangs anyway, the service resets it itself after three failed attempts in a row (before, only a restart helped)
- Wi-Fi hotspot service: checks every 30 instead of every 10 seconds while the Wi-Fi is stable and so needs about two thirds less CPU time

## 4.1.3-mod 1.6.0 (2026-12-20)
- Wi-Fi hotspot as in the original, but configurable (Settings → Wi-Fi → “Hotspot”): “only without Wi-Fi” (default) opens the wireless network “pi-ager” when no Wi-Fi is set up or the known Wi-Fi has been gone for 2 minutes. The web interface is then at http://10.0.0.1. Every 5 minutes the Pi-Ager tries to return to the Wi-Fi, but not while someone is connected to the hotspot and the Wi-Fi is out of range. “Always on” keeps the hotspot open in addition to the Wi-Fi; it then uses the home network's channel, because the Pi's Wi-Fi chip can only use one channel at a time. The original stayed on channel 6 and so disturbed the Wi-Fi connection
- Name, password (default 1234567890 as in the original, the page asks you to change it) and “share home network and internet” (default off: devices on the hotspot only reach the Pi-Ager) are configurable. The hotspot status is shown in Settings → Wi-Fi
- Wi-Fi power saving off: the Pi Zero responds faster and loses the connection less often
- New service piager-wlan (set up by the update)

## 4.1.3-mod 1.5.9 (2026-12-20)
- Display: the QR code on the info page points to a configurable address instead of always pi-ager.org (Settings → MQTT, webcam, display → “Display: QR code”, default https://piager.kloudt.de, at most 30 characters)

## 4.1.3-mod 1.5.8 (2026-12-19)
- Light and other commands from the display or the web interface take effect immediately: between two control cycles the control service checks for new commands every 0.15 s and runs them right away. Before, they only arrived with the next cycle, up to 5 s later

## 4.1.3-mod 1.5.7 (2026-12-19)
- UPS: note in the help for “Shut down when UPS battery is low” and in the installation guide: with the Adafruit PowerBoost 1000C, R16 (1 kΩ → 10 kΩ, charging current 100 mA) and R2 (→ 300 kΩ, “battery low” at about 3.6 V) must be replaced before installing it. Otherwise the charger can overheat when power returns with an empty battery and the Pi-Ager fails

## 4.1.3-mod 1.5.6 (2026-12-19)
- UPS: on a power failure all relays are released (new setting “Switch off all devices on power failure”, on by default). This saves the UPS battery, since the relay coils are powered by the PowerBoost with at most 1 A. When power returns, the compressor and devices no longer all start at once; the compressor pause counts from the return of power. Before, the relay stayed on and the compressor restarted immediately after short outages
- Protection against false signals: switching off only applies if the power signal has reported “power ok” at least once since start (not with an unconnected input), and for at most 6 hours in a row
- During the power failure, learning, defrost detection and calibration pause; a cabinet calibration continues by itself afterwards

## 4.1.3-mod 1.5.5 (2026-12-19)
- Overview, humidity in the “Cooling” mode: the note “not controlled” is shown only once in the label; below it now reads “humidifier stays off”

## 4.1.3-mod 1.5.4 (2026-12-19)
- The average no longer blinks when it is on the setpoint: it is now compared with the switching points without the learned shift. The learned shift is meant to compensate the overrun; with the shifted points, e.g. an average of 3.0 °C at a setpoint of 3 °C counted as a deviation. Also applies to the display
- Control table on phones: the current value is now shown between On and Off there as well. Before, the column was missing and the headings were shifted. Units are left out in the cells so the table fits without scrolling

## 4.1.3-mod 1.5.3 (2026-12-18)
- Less memory: the web interface runs in one process with 8 threads instead of two processes, saving about 40 MB RAM on the Pi Zero 2 W

## 4.1.3-mod 1.5.2 (2026-12-18)
- Version history: the note “newest version first” is no longer shown twice and is translated in the English view
- Tested on the device: update from the web interface while cooling (compressor pause kept, cycle continued) and returning to the previous version

## 4.1.3-mod 1.5.1 (2026-12-18)
- Version history in the software: System → Update (“Version history”), the “About” page and the version number at the bottom of every page
- Notes on a new version are shown formatted during the update instead of raw text

## 4.1.3-mod 1.5 (2026-12-18)
- The temperature control learns faster when the run-on is large: from 0.5 K error up to 0.3 K per learning interval, small errors still in 0.1 K steps
- Control table: below each device you see how far the switching points have already been shifted by learning
- Compressor statistics of the last 24 hours on the overview: duty cycle, cycles, last run and pause
- In the “Cooling” mode humidity is marked as “not controlled”
- MQTT additionally sends the averages and compressor statistics (`temperature_mean`, `humidity_mean`, `humidity_abs_mean`, `mean_hours`, `compressor_duty`, `compressor_cycles`, `compressor_last_run`)
- Nextion display: shows either the average as on the overview or the current reading, blinks slowly in red on a deviation or fault, brightness by day and night and the switch-off time are adjustable

## 4.1.3-mod 1.4.3 (2026-12-18)
- The large values on the overview are the average over 3 hours instead of one hour (adjustable 1–12 h). In the real cabinet a cooling cycle takes 2–2.5 hours, so the hourly average swung by about 2 K
- After a restart the average is built right away from the history
- If the average leaves the control range, it blinks slowly
- Control table: the current value is shown between the switch-on and switch-off point

## 4.1.3-mod 1.4.2 (2026-12-18)
- A restart of the control service while cooling (e.g. by an update) no longer turns the compressor off and on again seconds later; the minimum pause applies, then the cycle continues
- The running learning measurement is no longer lost on a restart

## 4.1.3-mod 1.4.1 (2026-12-18)
- Delete backups on the Pi one by one, the last five are kept
- One “Data backup” card instead of several buttons; the settings are backed up before every update
- Webcam: the last picture stays, tapping enlarges it
- Existing faults are not reported again after a restart
- Display firmware: longer wait per block, the display is woken up before the transfer

## 4.1.3-mod 1.4 (2026-12-18)
- First installation in the real cabinet (Raspberry Pi Zero 2 W, Raspberry Pi OS Lite 64 bit) with the old settings taken over; sensors, all relays, cooling, webcam, MQTT, display and update tested there
- Battery of the Xiaomi MiThermometer on the overview, notice when the coin cell gets weak
- System → Log with time ranges as in the original, messages stored permanently, overview with the last 10 messages
- Fixed after the test on the device: sensor bus on a fresh Raspberry Pi OS, saving settings right after installation, NAS backup tries NFS 4 first

## 4.1.3-mod 1.3 (December 2026)
- Tools right in the settings: search and add Bluetooth sensors, scales, display firmware with progress, search camera
- Wi-Fi page: search, add and forget networks, with automatic return to the previous network
- Light “Automatic”: on when the door is open and for the webcam picture
- Webcam: USB, Raspberry Pi camera, image URL or RTSP
- Charts: temperature and humidity in one chart with two axes, ranges from 1 hour to 3 months, custom point in time
- Scale wizard step by step, display firmware with its own uploader and progress in percent
- Settings in sections, dependent fields are only shown when they have an effect

## 4.1.3-mod 1.2 (December 2026)
- Guides right in the settings: Telegram bot, Pushover, e-mail, events and buzzer, meat probes and current sensor, MQTT topics, NFS share

## 4.1.3-mod 1.1 (December 2026)
- User interface in English, including notifications
- Guides for scale, Nextion display and MiThermometer, display firmware for all six types in the package
- MiThermometer also with BTHome
- Scale measures correctly right after calibration

## 4.1.3-mod 1.0 (December 2026)
- Accessories complete: meat probes, current sensor, scales, Nextion display, NAS backup, webcam, MQTT
- Online update with checksum, backup beforehand and automatic way back
- Installation on a fresh Raspberry Pi OS with boot settings
- “About” page with the original, the authors and the licence

## Development builds 2026.12.0 to 2026.12.6 (December 2026)
- New control: main direction from the outdoor temperature, learning switching points, compressor protection, separate humidity bands with switch-over lock
- Defrosting when the cooling performance drops or on continuous running, holding the defrost temperature, drip time
- Emergency mode when the cabinet sensor fails
- Cabinet calibration with log, report and pause/resume
- Notifications by e-mail, Pushover, Telegram, Gotify and Monitor64, buzzer until acknowledged
- Settings as files, import from the database of Pi-Ager 4.x
- New web interface for phone and PC, layouts, charts with switching traces
