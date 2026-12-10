# Build Plan — Helpmeet: Bermuda Music

## 1. Context & Findings from Treetop

Before designing the integration, we inspected the live Home Assistant instance on `treetop` to answer two key questions: (1) whether the person-location helper is native to Bermuda or custom-built, and (2) how follow-me music currently works and why it cuts out.

### Finding 1: The person-room helper is custom-built (not native to Bermuda)

- **Native Bermuda** creates per-device entities (`platform: bermuda`):
  - `sensor.<device>_area` (e.g. `sensor.drew_s_apple_watch_ble_area`, `sensor.drew_s_iphone_ble_area`, `sensor.drew_s_ipad_ble_area`) with `state = "<Area Name>"` and attributes `area_id`, `area_name`, `floor_id`, `floor_name`.
  - `sensor.<device>_distance` (e.g. `sensor.drew_s_apple_watch_ble_distance`).
  - `device_tracker.<device>_bermuda_tracker` (`home` / `not_home`).
- **Custom-built on treetop**: `sensor.drew_current_area` and `sensor.drew_current_area_details` are **Template helper config entries** (`domain: template`) that fuse Drew's Watch, iPhone, and iPad into a single room estimate using weighted scoring (device priority, distance, recency, staleness, and charging penalty), falling back to `Away` if `person.* != 'home'`, else `Unknown`.

**Takeaway**: Multi-device person-room fusion has been split out into a separate sibling integration, **Helpmeet: Bermuda Fusion** (`https://github.com/Helpmeeters/bermuda-fusion`). `Helpmeet: Bermuda Music` stays focused on zero-cutout follow-me audio and assumes a room/area sensor already exists — either:
1. A native Bermuda `sensor.*_area` entity (for single-device users), **or**
2. A room-fusion helper such as **Helpmeet: Bermuda Fusion** (`https://github.com/Helpmeeters/bermuda-fusion`) or a custom template helper (like `sensor.drew_current_area`),

plus an optional `person.*` entity for Away detection.

### Finding 2: Why the current treetop setup cuts out

- Treetop currently uses `input_boolean.follow_me` + `automation.music_follow_me_transfer_playback` (with a 10s `for:` trigger on `sensor.drew_current_area`) + `automation.music_follow_me_voice_commands`.
- The automation maps room names to a hardcoded dictionary of Music Assistant speakers (`manlydoot`, `sleepydoot`, `yummydoot`, `comfydoot`, `house_audio`, `andrews_mac_mini`) and calls `music_assistant.transfer_queue`.
- `transfer_queue` tears down the stream on the old player and starts it on the new player, producing an audible cutout and buffering delay on every room transition.
- All of treetop's room speakers are Music Assistant players (`platform: music_assistant`, `supported_features: 8320575`) that natively support `MediaPlayerEntityFeature.GROUPING` (`media_player.join` / `media_player.unjoin`, exposing `group_members`).

---

## 2. Architecture & Design Decisions

### Integration Identity

- **Domain**: `bermuda_music` (`custom_components/bermuda_music/`)
- **Name**: `Helpmeet: Bermuda Music`
- **Config entries**: Multiple instances allowed (`single_config_entry: false`, `integration_type: "hub"` or `"service"` — each config entry creates one virtual `media_player` + companion diagnostic `sensor`).
- **Bermuda dependency**:
  - `manifest.json` declares `"after_dependencies": ["bermuda", "frontend", "http", "media_player"]`.
  - `config_flow.py` verifies that Bermuda is installed/loaded (`"bermuda" in hass.config.components` or at least one `bermuda` config entry exists); if not, aborts with a clear `bermuda_not_installed` message directing the user to install Bermuda BLE Trilateration first. (Using `after_dependencies` + config-flow verification avoids hard-blocking HA startup if Bermuda takes a moment to initialize and keeps unit tests clean.)

### Configuration Model (Config Flow + Options Flow)

Each instance stores:

| Field | Required | Description |
| --- | --- | --- |
| `name` | Yes | Friendly name for the virtual player (e.g., `Drew's Bermuda Music`). |
| `media_players` | Yes (≥1, warn if <2) | List of `media_player.*` entities. Validated against HA Entity/Device Registry for Area assignments; players without an Area trigger a clear validation error. Non-groupable players trigger a warning. |
| `location_sensor` | Yes | Any `sensor.*` entity whose state or `area_id`/`area_name` attribute resolves to a Home Assistant Area (a native Bermuda `sensor.*_area`, a **Helpmeet: Bermuda Fusion** sensor from `https://github.com/Helpmeeters/bermuda-fusion`, or a custom room helper like `sensor.drew_current_area`). |
| `person_entity` | Optional | `person.*` entity used for `Away` detection when the person leaves home (`state != "home"`). |
| `dwell_seconds` | Optional (default `3`) | Minimum time a new room must hold before shifting audio (prevents doorway bounce; much shorter than 10s now that switching is silent and instant). |
| `unmapped_room_behavior` | Optional (default `keep_last`) | What to do when the resolved room has no configured speaker: `keep_last` (stay on previous room while walking through hallways) or `silence_all` (set all speakers to `0.0`). |
| `away_behavior` | Optional (default `pause_after_timeout`) | What to do when person is `Away` / `not_home`: `silence_all`, `pause_immediately`, or `pause_after_timeout`. |
| `away_timeout_seconds` | Optional (default `300`) | Seconds to wait before pausing playback when `away_behavior` is `pause_after_timeout`. |
| `volume_ramp_ms` | Optional (default `500`) | Optional short stepped fade (in ms, `0` for instant) when bringing a room up from `0.0` or down to `0.0`. |
| `restore_volumes_on_stop` | Optional (default `true`) | Restore each speaker's pre-session volume and mute state when playback stops or the virtual player turns off. |
| `floor_media_players` | Optional (Options → Floor Media Players) | Map of `floor_id` → list of `media_player` entity IDs kept active whenever the resolved area is on that floor. |
| `area_backup_players` | Optional (Options → Non-audio room targets) | Map of `area_id` → fallback `media_player` entity ID for non-audio rooms with a Bermuda BLE proxy (areas without their own dedicated speaker). |

### Room Resolution (`room_resolver.py`)

1. **Area Matching**: Subscribes to `location_sensor` state changes and resolves its state/attributes to a canonical Home Assistant `area_id` using the same priority order proven in `area-card/src/bermuda.ts`:
   - Priority 1: `attributes.area_id` (exact match against HA Area Registry).
   - Priority 2: `attributes.area_name` / `attributes.area` (case-insensitive match against `area.id` or `area.name`).
   - Priority 3: `state` string (ignoring `unknown`, `unavailable`, `none`, `""`, `Away`, `Unknown`).
   - Works identically with native Bermuda `sensor.*_area` entities, **Helpmeet: Bermuda Fusion** sensors (`https://github.com/Helpmeeters/bermuda-fusion`), or custom template helpers.
2. **Away Detection**:
   - Subscribes to the optional `person_entity` (`person.*`) and monitors `location_sensor` for `"Away"`.
   - When `person_entity` transitions away from `"home"` (or `location_sensor` reports `"Away"`), triggers the configured `away_behavior`.
3. **Debounce / Dwell**:
   - When the resolved `area_id` changes, starts a cancellable timer for `dwell_seconds` (if `dwell_seconds > 0`). Only commits the room transition once the new room holds for the full dwell period.

### Zero-Cutout Grouped-Volume Playback Engine (`volume_controller.py` + `media_player.py`)

#### Area-to-Players Mapping
- Dynamically resolves each configured `media_player`'s effective `area_id` from `entity_registry.async_get(entity_id).area_id`, falling back to `device_registry.async_get(entry.device_id).area_id`.
- Listens to `EVENT_ENTITY_REGISTRY_UPDATED` and `EVENT_DEVICE_REGISTRY_UPDATED` so moving a speaker to a different Area in Home Assistant automatically updates routing without reconfiguring the integration.
- Supports **multiple players in the same Area** (all players in the active area play at volume together).

#### Session Lifecycle
- **Idle / Off**: The virtual player holds no active group. Member speakers behave completely normally on their own.
- **Session Start** (triggered by `play_media`, `media_play`, or `turn_on` on the virtual player):
  1. Filter configured players to those currently available (`state not in (UNAVAILABLE, UNKNOWN)`).
  2. Snapshot each available member's pre-session `volume_level` and `is_volume_muted` (persisted via `Store` so a Home Assistant crash/restart mid-session can still restore volumes cleanly on next boot).
  3. **Leader election**: Prefer an available player in the user's current `area_id`; otherwise pick the first available member.
  4. **Group formation**: Collect all available members that advertise `MediaPlayerEntityFeature.GROUPING` (excluding the leader). Call `media_player.join` targeting the leader with `group_members=[...]`.
  5. **Initial volume routing**: Immediately set all non-active-area members to `volume_level = 0.0` (and unmute if muted, or leave muted? Set `volume_level = 0.0` so unmuting later isn't needed and hardware mute LEDs don't flash), and set active-area member(s) to their remembered room volume (or current virtual player volume, falling back to their snapshotted volume).
  6. **Playback**: Forward the triggering `play_media` / `media_play` command to the leader.
- **Room Transition** (while session is active, Area A → Area B):
  1. Verify group membership (`leader.attributes.group_members`); re-join any available member that drifted out of the group.
  2. Bring Area B's player(s) from `0.0` → target volume for Area B (remembered room volume, or current virtual volume if Area B has no remembered volume yet).
  3. Drop Area A's player(s) from current volume → `0.0`.
  4. If `volume_ramp_ms > 0`, step both ramps concurrently (e.g. 5–10 steps over `volume_ramp_ms`) so the handoff feels like a smooth crossfade rather than a hard click.
  5. Update the virtual player's `volume_level` and `extra_state_attributes` (`current_area_id`, `current_area_name`, `active_players`, `leader_player`, `grouped_players`).
- **Volume Control & Echo Suppression**:
  - `async_set_volume_level` / `volume_up` / `volume_down` / `mute_volume` on the virtual player writes only to the **active area's** player(s) and updates `remembered_volumes[area_id]`.
  - Programmatic volume writes record `(entity_id, target_volume, monotonic_expiry)` in an echo-suppression table so incoming `state_changed` events from our own writes are ignored.
  - External user volume changes on an active-area speaker (e.g., physical buttons or Music Assistant UI) are captured and synced to both `remembered_volumes[area_id]` and the virtual player's displayed volume.
- **Session End** (`media_stop`, `turn_off`, or away pause timeout):
  1. Call `media_player.media_stop` on the leader (unless already idle/off).
  2. Call `media_player.unjoin` on each grouped member (or leader, per HA `media_player.unjoin` semantics — unjoin non-leader members cleanly).
  3. If `restore_volumes_on_stop` is enabled, restore every member's snapshotted `volume_level` and `is_volume_muted`.
  4. Clear the active session snapshot.

#### Edge Cases & Safeguards
- **Leader goes unavailable mid-session**: Elect a new leader from remaining available members; if the group broke, re-join remaining members around the new leader.
- **Member comes back online mid-session**: Automatically `join` it into the active group and set its volume (`0.0` if non-active room, target volume if active room).
- **Non-groupable players**: Players without `MediaPlayerEntityFeature.GROUPING` are flagged in the config flow and skipped from `join`. (Optional future fallback: allow `transfer_queue` / pause+play for non-groupable players.)
- **Multi-instance speaker contention**: Maintain a lightweight speaker-ownership registry in `hass.data[DOMAIN]` so two Bermuda Music instances don't fight over the same speaker's volume if two people share a room or overlap speaker lists.
- **HA Shutdown**: Register an `EVENT_HOMEASSISTANT_STOP` listener to ungroup and restore snapshotted volumes cleanly so speakers are never left stuck at `0.0`.

### Proxied Media Player Features

The virtual `MediaPlayerEntity` dynamically computes `supported_features` from the leader (plus volume/mute/turn_on/turn_off) and proxies:
- Playback: `media_play`, `media_pause`, `media_stop`, `media_next_track`, `media_previous_track`, `media_seek`, `play_media`, `browse_media`
- Modes: `shuffle_set`, `repeat_set`, `select_source`, `select_sound_mode`
- Metadata: `state`, `media_content_id`, `media_content_type`, `media_title`, `media_artist`, `media_album_name`, `media_album_artist`, `media_track`, `media_duration`, `media_position`, `media_position_updated_at`, `media_image_url`, `entity_picture`, `app_id`, `app_name`

---

## 3. Repository & Module Structure

```text
bermuda-music/
├── AGENTS.md
├── PLAN.md
├── README.md
├── LICENSE
├── hacs.json
├── pyproject.toml
├── .github/
│   └── workflows/
│       └── ci.yml                  # pytest + ruff + hassfest/hacs validation
├── custom_components/
│   └── bermuda_music/
│       ├── __init__.py             # Setup/unload config entry, shared ownership registry, shutdown hook
│       ├── const.py                # Domain, config keys, defaults
│       ├── config_flow.py          # ConfigFlow + OptionsFlow (Bermuda check, players, location_sensor, person_entity)
│       ├── coordinator.py          # Per-instance runtime coordinator tying resolver + volume controller + entity state
│       ├── room_resolver.py        # Location sensor area matching + person Away detection + dwell timer
│       ├── volume_controller.py    # Grouping (join/unjoin), volume snapshot/restore, ramping, echo suppression
│       ├── media_player.py         # Virtual BermudaMusicMediaPlayer (MediaPlayerEntity + RestoreEntity)
│       ├── sensor.py               # Diagnostic BermudaMusicRoomSensor (current room + active speaker details)
│       ├── diagnostics.py          # Redacted config & runtime diagnostics download
│       ├── manifest.json
│       ├── strings.json
│       └── translations/
│           └── en.json
└── tests/
    ├── conftest.py
    ├── test_config_flow.py
    ├── test_room_resolver.py
    ├── test_volume_controller.py
    ├── test_media_player.py
    └── test_init.py
```

---

## 4. Phased Build Plan

### Phase 1 — Repo Scaffolding & Config Flow
- Initialize git repo, `.gitignore`, `LICENSE` (MIT), `hacs.json`, `pyproject.toml`, and GitHub Actions CI (`pytest` + `ruff`).
- Create `manifest.json`, `const.py`, `strings.json`, `translations/en.json`.
- Implement `config_flow.py` and `options_flow`:
  - Verify Bermuda is installed/loaded.
  - Single-step user setup for `name`, `media_players` (with Area-assignment validation and grouping capability check), `location_sensor` (any native Bermuda `sensor.*_area` or room-fusion sensor such as **Helpmeet: Bermuda Fusion** / `sensor.drew_current_area`), and optional `person_entity` for Away detection.
  - Options flow for `media_players`, `location_sensor`, `person_entity`, `dwell_seconds`, `unmapped_room_behavior`, `away_behavior`, `away_timeout_seconds`, `volume_ramp_ms`, and `restore_volumes_on_stop`.
- Write `tests/test_config_flow.py`.

### Phase 2 — Room Resolver & Diagnostic Sensor
- Implement `room_resolver.py`:
  - Canonical `area_id` matching (`area_id` → `area_name` → `state`) from `location_sensor`.
  - Optional `person.*` Away detection (`state != "home"` or sensor `"Away"`).
  - Dwell/debounce timer with clean cancellation on teardown.
  - (Multi-device BLE fusion lives in the sibling `bermuda-fusion` repo: `https://github.com/Helpmeeters/bermuda-fusion`.)
- Implement `sensor.py` (`sensor.<name>_current_room`) exposing resolved area name/id, source `location_sensor` info, Away status, and active speaker list.
- Write `tests/test_room_resolver.py` covering native Bermuda `sensor.*_area` entities, fused/template sensors, `person.*` Away fallback, invalid/unknown states, and dwell cancellation.

### Phase 3 — Grouped-Volume Engine & Virtual Media Player
- Implement `volume_controller.py`:
  - Dynamic Area → `media_player` registry resolution + registry update listeners.
  - Snapshot/restore persistence via HA `Store`.
  - Leader election, `media_player.join` / `media_player.unjoin`, volume `0.0` routing, optional stepped volume ramp, and echo suppression.
- Implement `media_player.py` (`BermudaMusicMediaPlayer`) and `coordinator.py`:
  - Full `MediaPlayerEntity` command & metadata proxying.
  - Per-room volume memory persisted across HA restarts via `RestoreEntity`.
  - Reactive room transitions when `room_resolver` commits a new area.
- Write `tests/test_volume_controller.py` and `tests/test_media_player.py`.

### Phase 4 — Resilience, Edge Cases & Diagnostics
- Handle unavailable members, dynamic member re-join on recovery, and leader failover.
- Handle unmapped rooms (`keep_last` vs `silence_all`) and `Away` pause timeout.
- Handle multi-instance speaker contention in `hass.data[DOMAIN]`.
- Add HA shutdown volume-restore hook and `diagnostics.py`.
- Emit a Home Assistant Repair issue if a configured media player is deleted or loses its Area assignment.

### Phase 5 — Live Testing on Treetop & v0.1.0 Release
- Verify on `treetop` with Music Assistant players (`manlydoot`, `sleepydoot`, `yummydoot`, `comfydoot`, `house_audio`) using `location_sensor` (both native Bermuda `sensor.*_area` and `sensor.drew_current_area` / **Helpmeet: Bermuda Fusion** from `https://github.com/Helpmeeters/bermuda-fusion`) plus optional `person_entity` Away detection.
- Confirm zero audio cutout when walking between Man Cave, Kitchen, Den, and Master Bedroom, plus clean volume restore on stop.
- Tag and publish `v0.1.0` on GitHub for Marketplace / HACS installation.

### Phase 6 — v0.2.0: Floor Speakers, Area Backups & Bundled Dashboard Card
- Added **Floor Media Players** (`floor_media_players`) and **Non-audio room targets** (`area_backup_players`, filtered to rooms with a Bermuda BLE proxy and no assigned speaker in `v0.2.2`) in the multi-step options flow (`Options → Floor Media Players`, `Options → Non-audio room targets`).
- Added live `room_allocations` and floor attributes (`current_floor_id`, `current_floor_name`) on the virtual `media_player`, computed even while idle so users can preview speaker routing before pressing Play.
- Added `frontend.py` and `frontend/bermuda-music-card.js` (`custom:bermuda-music-card`), automatically registered at `/bermuda_music/bermuda-music-card.js` to wrap `media-control` with live speaker allocations.

### Phase 7 — Future: Continuous Distance-Weighted Crossfading
- Extend `room_resolver.py` to optionally subscribe to Bermuda's per-scanner distance sensors (`sensor.<device>_distance_to_<scanner>`), mapping each scanner's HA Area to the nearest configured room speaker(s).
- Replace discrete room switching with a continuous spatial gain curve (e.g., inverse-distance / softmax weighting with a hysteresis deadband and rate limiter, max ~2–4 volume updates/sec per speaker so players aren't flooded).
- Expose as an opt-in **Spatial Crossfade** mode in the options flow once discrete grouped-volume switching is rock-solid.

---

## 5. Verification & Testing Strategy

- **Unit tests** (fast, deterministic, no live HA server required):
  - Room resolution (`area_id` / `area_name` / `state` matching), `person.*` Away detection, and dwell timer.
  - Echo suppression window and per-room volume memory.
- **Integration tests** (`pytest-homeassistant-custom-component`):
  - Full config flow & options flow with mocked Bermuda entities and HA Area/Entity/Device registries.
  - End-to-end playback session with 3+ mock groupable media players: verify `media_player.join`, initial `volume_set` (`0.0` on non-active rooms), room change volume swap without `media_stop`/`join` teardown, user volume adjustment memory, and `media_player.unjoin` + volume restoration on stop.
  - Failure modes: leader goes `unavailable`, member reconnects mid-playback, person goes `not_home`, HA shutdown mid-session.
- **Linting & Static Checks**: `ruff check` and `ruff format --check` in CI.
