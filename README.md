# Helpmeet: Bermuda Music

![Home Assistant Marketplace / HACS](https://img.shields.io/badge/Marketplace%20%2F%20HACS-Custom-41BDF5.svg?style=flat-square)
![GitHub Release](https://img.shields.io/github/v/release/Helpmeeters/bermuda-music?style=flat-square)
![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg?style=flat-square)

A [Home Assistant Marketplace](https://www.home-assistant.io/integrations/marketplace/) / [HACS](https://hacs.xyz/) integration that creates virtual **follow-me media players** powered by [Bermuda BLE Trilateration](https://github.com/agittins/bermuda). Walk from room to room and your music moves with you — with **zero audio cutout**.

## How It Works

Traditional follow-me automations transfer or restart playback on a new speaker whenever you change rooms, causing a jarring pause and reconnection delay.

**Bermuda Music** takes a different approach:

1. **Synchronized Group Playback** — When you start playing on a Bermuda Music virtual `media_player`, it groups all of your configured room speakers together (`media_player.join`) so they play the exact same stream in lockstep.
2. **Silent Volume Routing** — Every speaker outside your current room is set to volume `0`, while the speaker(s) in your current room play at your normal volume.
3. **Instant, Cutout-Free Room Transitions** — As Bermuda detects you entering a new room, Bermuda Music brings that room's speaker up to volume and drops the previous room's speaker to `0`. Playback never stops or rebuffers.
4. **Clean Restore on Stop** — Before starting a session, Bermuda Music snapshots every speaker's existing volume. When you stop or turn off the virtual player, it ungroups the speakers and restores their original volumes.

## Features

- **Unlimited Virtual Players** — Create as many Bermuda Music instances as you want (e.g., one per person, or separate downstairs/whole-home instances). Each instance is a standard Home Assistant `media_player` entity.
- **Zero-Cutout Grouped Audio** — Keeps groupable speakers (Music Assistant, Sonos, AirPlay, Squeezebox, Linkplay, etc.) synchronized and routes audio purely through volume, eliminating queue-transfer gaps.
- **Flexible Room Sensor Support** — Point an instance at any native Bermuda area sensor (`sensor.*_area`) or a multi-device room-fusion helper — such as the companion [**Helpmeet: Bermuda Fusion**](https://github.com/Helpmeeters/bermuda-fusion) integration or a custom template helper — plus an optional `person` entity for Away detection.
- **Per-Room Volume Memory** — Adjust volume on the virtual player (or directly on the active room's speaker) and Bermuda Music remembers that level for that room when you leave and return.
- **Floor Media Players & Non-audio room targets** — Keep whole-floor speakers active whenever you are on a given floor, and route non-audio rooms with a Bermuda BLE proxy to one of your standard area speakers.
- **Bundled Bermuda Music Card** — Automatically registers `custom:bermuda-music-card`, wrapping the native Home Assistant media player with live `room_allocations` so you can see exactly which speakers will play even before hitting Play.
- **Smart Unmapped Room & Away Handling** — Walk through a hallway without a speaker and keep audio steady, or silence/pause playback automatically when you leave home.
- **Full Media Player Proxy** — Play, pause, stop, seek, next/previous track, shuffle, repeat, browse media, artwork, and now-playing metadata all work through the virtual `media_player` entity.

## Requirements

- Home Assistant **2026.9** or newer.
- [Bermuda BLE Trilateration](https://github.com/agittins/bermuda) installed and configured with at least one tracked device (and optionally [Helpmeet: Bermuda Fusion](https://github.com/Helpmeeters/bermuda-fusion) if you want multi-device room fusion).
- Two or more `media_player` entities assigned to **Home Assistant Areas** that support grouping (`MediaPlayerEntityFeature.GROUPING`, such as Music Assistant or Sonos players).

## Installation

### Marketplace / HACS (Recommended)

#### Home Assistant Marketplace (2026.11+)

1. Go to **Settings → Marketplace**.
2. In the upper-right corner, select **Add from link**.
3. Enter `https://github.com/Helpmeeters/bermuda-music` and select **Add** (type: **Integration**).
4. Open **Helpmeet: Bermuda Music** and select **Install**.
5. Restart Home Assistant.

#### HACS (2026.10 and earlier)

1. Open **HACS** in Home Assistant.
2. Click the three-dot menu in the top right and select **Custom repositories**.
3. Enter `https://github.com/Helpmeeters/bermuda-music` and select **Integration** as the category.
4. Click **Add**, then search for **Helpmeet: Bermuda Music** and click **Download**.
5. Restart Home Assistant.

### Manual Installation

1. Download the latest release and copy `custom_components/bermuda_music` into your Home Assistant `/config/custom_components/` directory.
2. Restart Home Assistant.

## Configuration

1. Go to **Settings → Devices & services → Add integration → Helpmeet: Bermuda Music**.
2. Give the virtual player a name (for example, `Drew's Bermuda Music`).
3. Select the **Room Media Players** you want this instance to control. Each player should be assigned to a Home Assistant Area.
4. Select your **Room location sensor** — any native Bermuda area sensor (`sensor.*_area`) or multi-device room-fusion helper (such as the companion [**Helpmeet: Bermuda Fusion**](https://github.com/Helpmeeters/bermuda-fusion) integration or a custom template helper) whose state or `area_id`/`area_name` attribute resolves to a Home Assistant Area.
5. Optionally select a **Person entity** (`person.*`) for Away detection so Bermuda Music knows when you leave home.
6. Optionally tune **Room switch dwell time**, **Volume transition**, and **Unmapped room / Away behavior** in the integration's **Configure** options.

To create additional virtual players, click **Add Hub** / **Add Entry** on the **Helpmeet: Bermuda Music** integration page.

### Options (v0.2.0+)

Open **Configure** on any Bermuda Music entry to access:

- **General & Room Tracking** — Adjust speakers, location sensor, person entity, dwell time, unmapped room behavior, Away behavior, volume ramp, and stop volume restoration.
- **Floor Media Players** (**Options → Floor Media Players**) — Assign one or more media players to any Home Assistant Floor. Whenever your resolved room belongs to that floor, those floor speakers stay active alongside any room or backup speakers.
- **Non-audio room targets** (**Options → Non-audio room targets**) — Automatically lists only Home Assistant Areas with a Bermuda BLE proxy and no assigned speaker, allowing you to route those rooms to one of your configured area speakers.

### Bermuda Music Dashboard Card

Bermuda Music automatically registers the custom Lovelace card `type: custom:bermuda-music-card` (served at `/bermuda_music/bermuda-music-card.js`) with no separate frontend installation required.

It wraps the native Home Assistant `media-control` card with a clickable active/projected speaker summary bar (showing the current speaker(s), room/floor, status, and target volume) that expands or collapses the live room-allocation panel—persisted server-side across reloads—with per-speaker mute/unmute buttons for any room, floor, or backup speaker driven by the player's `room_allocations`, `muted_players`, and `details_expanded` attributes so you can see and control where audio will play even before hitting **Play**.

Muting a speaker on the card keeps it in the group at volume `0`. During playback, Bermuda Music resets that volume to `0` after room changes, regrouping, or an unexpected volume increase. The mute preference persists across sessions, but it doesn't control the speaker when Bermuda Music is off.

Example YAML:

```yaml
type: custom:bermuda-music-card
entity: media_player.drew_s_bermuda_music
show_inactive: true
```

Or pick **Bermuda Music Card** directly from the Home Assistant dashboard card picker.

### Entities Created

Each configured instance creates a device with:

- `media_player.<name>` — The virtual follow-me media player (exposing `room_allocations`, `muted_players`, `details_expanded`, `current_area_id`, `current_area_name`, `current_floor_id`, `current_floor_name`, `active_players`, `leader_player`, `grouped_players`, and `away` attributes).
- `sensor.<name>_current_room` — Diagnostic sensor reporting the resolved room (with source sensor and active speaker details in its attributes).

## Roadmap

- **Distance-Weighted Crossfading** — Continuously fade volume between adjacent rooms as you walk from one speaker to the next using Bermuda's per-scanner distance readings.
- **Assist Voice Helpers** — Built-in intent/service helpers for "follow me" and "stop following me" voice commands.

## Contributing

Bug reports and pull requests are welcome. See `PLAN.md` for the architecture and build plan.

## Written with AI assistance

Much of this integration's code, tests, and documentation was written with the help of AI coding assistants, then reviewed, tested, and directed by a human maintainer. If something looks wrong, please [open an issue](https://github.com/Helpmeeters/bermuda-music/issues).

## License

[MIT](LICENSE). Bermuda Music is part of Helpmeet, a family of Home Assistant integrations.
