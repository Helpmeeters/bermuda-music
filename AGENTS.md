# Agent notes

Helpmeet: Bermuda Music is a Python Home Assistant custom component (`custom_components/bermuda_music/`, domain `bermuda_music`) distributed via Home Assistant Marketplace / HACS. Product behavior is in `README.md`. The implementation blueprint is in `PLAN.md`. This file is the operational path so you do not rediscover it.

Repo: `https://github.com/Helpmeeters/bermuda-music`.

## Home Assistant (`treetop`)

`HASS_URL` and `HASS_TOKEN` are in `/Users/andrewreutter/.hermes/.env`. Read them in the process. Never print the token, log it, or write it into the repo.

Talk to treetop over the websocket (`HASS_URL` with `http` swapped to `ws`, path `/api/websocket`). Node on this machine has a global `WebSocket`. Do not pip-install a client. SSH to treetop does not work. Registries, states, config entries, and Marketplace/HACS are websocket commands.

Handshake: the first message is `auth_required`. Send `{ "type": "auth", "access_token": "<token>" }` and wait for `auth_ok`. Every command needs a numeric `id`. Match the reply with that `id`. A reply is `{ "id", "type": "result", "success", "result" }`.

Registries and `get_states` are large. Write the raw `result` to `/tmp` and print a summary.

```bash
node --input-type=module << 'EOF'
import { readFileSync, writeFileSync } from "node:fs";

const env = Object.fromEntries(
  readFileSync("/Users/andrewreutter/.hermes/.env", "utf8")
    .split("\n")
    .flatMap((line) => {
      const trimmed = line.trim();
      if (!trimmed || trimmed.startsWith("#")) return [];
      const i = trimmed.indexOf("=");
      if (i < 1) return [];
      let value = trimmed.slice(i + 1);
      if (
        (value.startsWith('"') && value.endsWith('"')) ||
        (value.startsWith("'") && value.endsWith("'"))
      ) {
        value = value.slice(1, -1);
      }
      return [[trimmed.slice(0, i), value]];
    }),
);

const base = env.HASS_URL.replace(/\/$/, "");
const ws = new WebSocket(base.replace(/^http/, "ws") + "/api/websocket");
const pending = new Map();
let nextId = 1;

function call(type, fields = {}) {
  const id = nextId++;
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error(`timeout ${type}`)), 90_000);
    pending.set(id, (msg) => {
      clearTimeout(timer);
      resolve(msg);
    });
    ws.send(JSON.stringify({ id, type, ...fields }));
  });
}

await new Promise((resolve, reject) => {
  const timer = setTimeout(() => reject(new Error("timeout auth")), 15_000);
  ws.addEventListener("message", (event) => {
    const msg = JSON.parse(event.data);
    if (msg.type === "auth_required") {
      ws.send(JSON.stringify({ type: "auth", access_token: env.HASS_TOKEN }));
      return;
    }
    if (msg.type === "auth_ok") {
      clearTimeout(timer);
      resolve();
      return;
    }
    if (msg.type === "auth_invalid") {
      clearTimeout(timer);
      reject(new Error("auth_invalid"));
      return;
    }
    pending.get(msg.id)?.(msg);
  });
});

const msg = await call("get_states");
writeFileSync("/tmp/treetop-states.json", JSON.stringify(msg.result));
console.log(msg.success, msg.result?.length);
ws.close();
EOF
```

Useful websocket commands:

- Registries: `config/area_registry/list`, `config/floor_registry/list`, `config/entity_registry/list`, `config/device_registry/list`, `config_entries/get`, `get_states`
- Automation configs (REST): `GET $HASS_URL/api/config/automation/config/<id>` with `Authorization: Bearer <token>`

### Live treetop reference setup

As of repo creation, treetop has the following relevant integrations and entities:

- **Bermuda BLE Trilateration** (`bermuda`, config entry `01M8TKA2BETVWGZNG9SCZ8CTHH`):
  - `sensor.drew_s_apple_watch_ble_area` / `sensor.drew_s_apple_watch_ble_distance`
  - `sensor.drew_s_iphone_ble_area` / `sensor.drew_s_iphone_ble_distance`
  - `sensor.drew_s_ipad_ble_area` / `sensor.drew_s_ipad_ble_distance`
- **Custom room-fusion template helpers** (NOT native to Bermuda — user-built templates combining the three BLE devices above with distance, recency, staleness, and charging weights):
  - `sensor.drew_current_area` (config entry `01M8TM15GH7VY8E7AT1R4XFGNB`)
  - `sensor.drew_current_area_details` (config entry `01M8TM15KCAQJ2S2ND579WXA7G`)
- **Room media players** (Music Assistant players supporting `MediaPlayerEntityFeature.GROUPING`):
  - `media_player.manlydoot` — area `office_of_drew` (Man Cave)
  - `media_player.sleepydoot` — area `bedroom` (Master Bedroom)
  - `media_player.yummydoot` — area `kitchen_austin` (Kitchen Austin)
  - `media_player.comfydoot` — area `living_room` (Den)
  - `media_player.house_audio` — area `office` (Office)
  - `media_player.andrews_mac_mini` — area `office_of_drew` (Man Cave)
- **Existing follow-me automations** (queue-transfer approach that Bermuda Music replaces):
  - `input_boolean.follow_me`
  - `automation.music_follow_me_transfer_playback` (`id: music_follow_me_transfer`)
  - `automation.music_follow_me_voice_commands` (`id: music_follow_me_voice`)

Do **not** disable, edit, or delete those existing automations or template helpers on treetop unless the user explicitly asks.

## Browse

The gstack browse binary is already built:

```bash
B="$HOME/.cursor/skills/gstack/browse/dist/browse"
```

Use that path directly. Do not run `./setup` or `cookie-import-browser` (it triggers a macOS Keychain prompt and Home Assistant does not use cookies for frontend auth). If the browser is logged out on `http://treetop:8123`, seed `localStorage.hassTokens` on the `http://treetop:8123` origin from `HASS_TOKEN` in `/Users/andrewreutter/.hermes/.env` (see `../area-card/AGENTS.md` for the exact snippet), then reload. Never print or log the token.

## Development & Testing

Once scaffolded, this repo uses Python 3.14+, `pytest` with `pytest-homeassistant-custom-component`, and `ruff` (matching sibling Python integrations `../assist-learner` and `../color-fx-for-all`).

```bash
.venv/bin/pytest
.venv/bin/ruff check .
```

Run the full test suite and linter before committing or releasing.

## Releasing

Keep version markers in sync before tagging (on the `0.1.x` line unless asked otherwise):

- `custom_components/bermuda_music/manifest.json` — `"version"`
- `pyproject.toml` — `version`

Steps:

1. `git fetch origin` and confirm the latest `v*` tag on `origin` (`git ls-remote --tags origin`).
2. Bump the version markers, update `README.md` if behavior or options changed, and run `.venv/bin/pytest` and `.venv/bin/ruff check .`.
3. Commit on `main` and create a lightweight tag `vX.Y.Z` (`git tag vX.Y.Z`).
4. Push `origin` and the tag (`git push origin HEAD && git push origin vX.Y.Z`), then publish a GitHub release:

```bash
gh release create vX.Y.Z --title "vX.Y.Z" --notes "..."
```

5. Unlike Lovelace cards, a Python custom component installed via Marketplace / HACS requires a Home Assistant restart after downloading a new version so Python modules, `manifest.json`, and translations reload.

## Do not

- Do not print, log, or commit `HASS_TOKEN` or any secrets.
- Do not commit `.venv/`, `__pycache__/`, `.pytest_cache/`, `.ruff_cache/`, or `.gstack/`.
- Do not change git config, force-push, rewrite published history, or skip hooks.
- Do not modify or disable treetop's existing `music_follow_me_*` automations or `drew_current_area*` template helpers unless explicitly asked.
