// Helpmeet: Bermuda Music dashboard card. Served and loaded by the integration itself.

const CARD_TYPE = "bermuda-music-card";
const DOMAIN = "bermuda_music";

const ROLE_LABELS = {
  area: "Room",
  floor: "Floor",
  backup: "Backup",
};

const STYLES = `
  :host {
    display: block;
  }

  ha-card {
    overflow: hidden;
    background: var(--ha-card-background, var(--card-background-color, #fff));
  }

  .card-title {
    padding: 14px 16px 4px;
    font-size: 1.05rem;
    font-weight: 500;
    line-height: 1.3;
    color: var(--primary-text-color);
  }

  .native-player {
    --ha-card-border-width: 0;
    --ha-card-box-shadow: none;
    --ha-card-border-radius: 0;
  }

  .native-player > * {
    display: block;
  }

  .empty-state {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 18px 16px;
    color: var(--secondary-text-color);
    font-size: 0.92rem;
  }

  .empty-state ha-icon {
    --mdc-icon-size: 20px;
    color: var(--disabled-text-color);
    flex-shrink: 0;
  }

  .allocations-section {
    border-top: 1px solid var(--divider-color);
    padding: 12px 16px 14px;
    display: flex;
    flex-direction: column;
    gap: 10px;
  }

  .allocations-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    flex-wrap: wrap;
  }

  .location-pill {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    min-width: 0;
    padding: 4px 10px 4px 8px;
    border-radius: 999px;
    background: var(--secondary-background-color);
    color: var(--primary-text-color);
    font-size: 0.82rem;
    font-weight: 500;
    line-height: 1.25;
  }

  .location-pill ha-icon {
    --mdc-icon-size: 15px;
    color: var(--primary-color);
    flex-shrink: 0;
  }

  .location-pill.away ha-icon,
  .location-pill.unknown ha-icon {
    color: var(--secondary-text-color);
  }

  .location-pill.unknown {
    color: var(--secondary-text-color);
  }

  .location-text {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .status-badge {
    display: inline-flex;
    align-items: center;
    padding: 3px 9px;
    border-radius: 999px;
    font-size: 0.75rem;
    font-weight: 600;
    letter-spacing: 0.01em;
    line-height: 1.3;
    white-space: nowrap;
  }

  .status-badge.playing {
    background: var(--primary-color);
    color: var(--text-primary-color, #fff);
  }

  .status-badge.preview {
    background: var(--secondary-background-color);
    color: var(--secondary-text-color);
    font-weight: 500;
  }

  .speaker-list {
    display: flex;
    flex-direction: column;
    gap: 4px;
  }

  .speaker-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 8px 10px;
    margin: 0 -6px;
    border-radius: 10px;
    cursor: pointer;
    transition: background-color 140ms ease;
    outline: none;
  }

  .speaker-row:hover {
    background: var(--secondary-background-color);
  }

  .speaker-row:focus-visible {
    box-shadow: 0 0 0 2px var(--primary-color);
  }

  .speaker-row.offline {
    opacity: 0.65;
  }

  .speaker-main {
    display: flex;
    align-items: center;
    gap: 10px;
    min-width: 0;
    flex: 1;
  }

  .speaker-icon {
    --mdc-icon-size: 18px;
    flex-shrink: 0;
    color: var(--disabled-text-color);
  }

  .speaker-row.will-play .speaker-icon {
    color: var(--primary-color);
  }

  .speaker-row.offline .speaker-icon {
    color: var(--error-color);
  }

  .speaker-info {
    display: flex;
    flex-direction: column;
    min-width: 0;
    gap: 2px;
  }

  .speaker-title-line {
    display: flex;
    align-items: center;
    gap: 6px;
    min-width: 0;
  }

  .speaker-name {
    font-size: 0.9rem;
    font-weight: 500;
    color: var(--primary-text-color);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .speaker-row.silent .speaker-name {
    color: var(--secondary-text-color);
    font-weight: 400;
  }

  .speaker-subtitle {
    font-size: 0.78rem;
    color: var(--secondary-text-color);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .role-chip {
    display: inline-flex;
    align-items: center;
    padding: 1px 6px;
    border-radius: 6px;
    font-size: 0.68rem;
    font-weight: 600;
    letter-spacing: 0.02em;
    line-height: 1.35;
    flex-shrink: 0;
    background: var(--secondary-background-color);
    background: color-mix(in srgb, var(--primary-color) 14%, transparent);
    color: var(--primary-color);
  }

  .offline-badge {
    display: inline-flex;
    align-items: center;
    padding: 1px 6px;
    border-radius: 6px;
    font-size: 0.68rem;
    font-weight: 600;
    line-height: 1.35;
    flex-shrink: 0;
    background: var(--secondary-background-color);
    background: color-mix(in srgb, var(--error-color) 14%, transparent);
    color: var(--error-color);
  }

  .volume-group {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-shrink: 0;
    width: 112px;
  }

  .volume-track {
    position: relative;
    flex: 1;
    height: 6px;
    border-radius: 999px;
    background: var(--secondary-background-color);
    overflow: hidden;
  }

  .volume-fill {
    height: 100%;
    border-radius: 999px;
    background: var(--disabled-text-color);
    transition: width 180ms ease, background-color 180ms ease;
  }

  .speaker-row.will-play .volume-fill {
    background: var(--primary-color);
  }

  .speaker-row.offline .volume-fill {
    background: var(--disabled-text-color);
  }

  .volume-pct {
    width: 34px;
    text-align: right;
    font-size: 0.78rem;
    font-variant-numeric: tabular-nums;
    color: var(--secondary-text-color);
  }

  .speaker-row.will-play .volume-pct {
    color: var(--primary-text-color);
    font-weight: 600;
  }

  .allocations-empty {
    font-size: 0.85rem;
    color: var(--secondary-text-color);
    padding: 4px 0;
  }

  @media (max-width: 380px) {
    .volume-group {
      width: 90px;
    }
  }
`;

function formatSpeakerSubtitle(item) {
  const areaName = typeof item.area_name === "string" ? item.area_name.trim() : "";
  const floorNames = Array.isArray(item.floor_names)
    ? item.floor_names.filter((f) => typeof f === "string" && f.trim())
    : [];

  if (item.role === "floor" && floorNames.length > 0) {
    return areaName ? `${areaName} · Floor: ${floorNames[0]}` : `Floor: ${floorNames[0]}`;
  }
  if (areaName) {
    return areaName;
  }
  if (floorNames.length > 0) {
    return `Floor: ${floorNames[0]}`;
  }
  return "No area assigned";
}

class BermudaMusicCard extends HTMLElement {
  constructor() {
    super();
    this._shadow = this.attachShadow({ mode: "open" });
    this._config = null;
    this._hass = null;
    this._nativeCard = null;
    this._nativeEntity = null;
    this._nativeRequestId = 0;
    this._els = null;
    this._lastStateObj = undefined;
    this._lastConfigSig = null;
  }

  static getStubConfig(hass) {
    const states = hass?.states ?? {};
    const withAllocations = Object.keys(states).find(
      (entityId) =>
        entityId.startsWith("media_player.") &&
        Array.isArray(states[entityId]?.attributes?.room_allocations),
    );
    if (withAllocations) {
      return { entity: withAllocations, show_inactive: true };
    }

    const fromRegistry = Object.values(hass?.entities ?? {}).find(
      (entry) =>
        entry?.platform === DOMAIN &&
        typeof entry?.entity_id === "string" &&
        entry.entity_id.startsWith("media_player."),
    )?.entity_id;
    if (fromRegistry) {
      return { entity: fromRegistry, show_inactive: true };
    }

    const fallback = Object.keys(states).find(
      (entityId) =>
        entityId.startsWith("media_player.") && entityId.includes("bermuda"),
    );
    return {
      entity: fallback || "media_player.bermuda_music",
      show_inactive: true,
    };
  }

  static getConfigForm() {
    const labels = {
      entity: "Bermuda Music media player",
      show_inactive: "Show inactive speakers",
      title: "Title (optional)",
    };
    return {
      schema: [
        {
          name: "entity",
          required: true,
          selector: {
            entity: {
              domain: "media_player",
              integration: DOMAIN,
            },
          },
        },
        {
          name: "show_inactive",
          default: true,
          selector: { boolean: {} },
        },
        {
          name: "title",
          selector: { text: {} },
        },
      ],
      computeLabel: (schema) => labels[schema.name] ?? schema.name,
    };
  }

  getConfigForm() {
    return BermudaMusicCard.getConfigForm();
  }

  setConfig(config) {
    if (!config || typeof config !== "object") {
      throw new Error("Invalid configuration");
    }

    this._config = {
      ...config,
      entity: typeof config.entity === "string" ? config.entity.trim() : "",
      show_inactive: config.show_inactive !== false,
      title: typeof config.title === "string" ? config.title.trim() : "",
    };

    if (!this._els) {
      this._build();
    }

    this._syncNativeCard();
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    if (this._nativeCard) {
      this._nativeCard.hass = hass;
    }
    this._render();
  }

  getCardSize() {
    const entityId = this._config?.entity;
    const stateObj = entityId ? this._hass?.states?.[entityId] : null;
    const raw = stateObj?.attributes?.room_allocations;
    const allocations = Array.isArray(raw) ? raw : [];
    const visibleCount =
      this._config?.show_inactive === false
        ? allocations.filter((item) => item?.will_play || item?.is_active).length
        : allocations.length;
    return 4 + Math.ceil(visibleCount / 2);
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6, rows: "auto" };
  }

  _build() {
    this._shadow.innerHTML = `
      <style>${STYLES}</style>
      <ha-card>
        <div class="card-title" hidden></div>
        <div class="native-player" hidden></div>
        <div class="empty-state" hidden>
          <ha-icon icon="mdi:speaker-off"></ha-icon>
          <span class="empty-text"></span>
        </div>
        <div class="allocations-section" hidden>
          <div class="allocations-header">
            <div class="location-pill">
              <ha-icon class="location-icon" icon="mdi:map-marker-radius"></ha-icon>
              <span class="location-text"></span>
            </div>
            <span class="status-badge"></span>
          </div>
          <div class="speaker-list"></div>
          <div class="allocations-empty" hidden></div>
        </div>
      </ha-card>
    `;

    const $ = (selector) => this._shadow.querySelector(selector);
    this._els = {
      title: $(".card-title"),
      nativePlayer: $(".native-player"),
      emptyState: $(".empty-state"),
      emptyText: $(".empty-text"),
      allocationsSection: $(".allocations-section"),
      locationPill: $(".location-pill"),
      locationIcon: $(".location-icon"),
      locationText: $(".location-text"),
      statusBadge: $(".status-badge"),
      speakerList: $(".speaker-list"),
      allocationsEmpty: $(".allocations-empty"),
    };
  }

  async _syncNativeCard() {
    if (!this._els) return;
    const entity = this._config?.entity || "";

    if (!entity) {
      this._nativeRequestId += 1;
      this._nativeEntity = null;
      this._nativeCard = null;
      this._els.nativePlayer.replaceChildren();
      return;
    }

    if (this._nativeEntity === entity && this._nativeCard) {
      if (this._hass) {
        this._nativeCard.hass = this._hass;
      }
      return;
    }

    const requestId = ++this._nativeRequestId;
    this._nativeEntity = entity;
    this._nativeCard = null;
    this._els.nativePlayer.replaceChildren();

    if (typeof window.loadCardHelpers !== "function") {
      return;
    }

    try {
      const helpers = await window.loadCardHelpers();
      if (requestId !== this._nativeRequestId || !this._els) {
        return;
      }
      const card = await helpers.createCardElement({
        type: "media-control",
        entity,
      });
      if (requestId !== this._nativeRequestId || !this._els) {
        return;
      }
      if (this._hass) {
        card.hass = this._hass;
      }
      this._nativeCard = card;
      this._els.nativePlayer.replaceChildren(card);
    } catch {
      if (requestId === this._nativeRequestId) {
        this._nativeCard = null;
      }
    }
  }

  _openMoreInfo(entityId) {
    if (!entityId) return;
    this.dispatchEvent(
      new CustomEvent("hass-more-info", {
        bubbles: true,
        composed: true,
        detail: { entityId },
      }),
    );
  }

  _createSpeakerRow(item) {
    const isAvailable = item.available !== false;
    const willPlay = Boolean(item.will_play);
    const pct = isAvailable
      ? Math.max(0, Math.min(100, Math.round((Number(item.target_volume) || 0) * 100)))
      : 0;

    const row = document.createElement("div");
    row.className = "speaker-row";
    if (willPlay && isAvailable) {
      row.classList.add("will-play");
    } else if (!isAvailable) {
      row.classList.add("offline");
    } else {
      row.classList.add("silent");
    }
    row.setAttribute("role", "button");
    row.setAttribute("tabindex", "0");

    const main = document.createElement("div");
    main.className = "speaker-main";

    const icon = document.createElement("ha-icon");
    icon.className = "speaker-icon";
    icon.setAttribute(
      "icon",
      !isAvailable
        ? "mdi:speaker-off"
        : willPlay
          ? "mdi:speaker"
          : "mdi:speaker-pause",
    );

    const info = document.createElement("div");
    info.className = "speaker-info";

    const titleLine = document.createElement("div");
    titleLine.className = "speaker-title-line";

    const nameEl = document.createElement("span");
    nameEl.className = "speaker-name";
    nameEl.textContent = item.name || item.entity_id || "Speaker";
    titleLine.appendChild(nameEl);

    if (willPlay && ROLE_LABELS[item.role]) {
      const roleChip = document.createElement("span");
      roleChip.className = "role-chip";
      roleChip.textContent = ROLE_LABELS[item.role];
      titleLine.appendChild(roleChip);
    }

    if (!isAvailable) {
      const offlineBadge = document.createElement("span");
      offlineBadge.className = "offline-badge";
      offlineBadge.textContent = "Offline";
      titleLine.appendChild(offlineBadge);
    }

    const subtitleEl = document.createElement("div");
    subtitleEl.className = "speaker-subtitle";
    subtitleEl.textContent = formatSpeakerSubtitle(item);

    info.appendChild(titleLine);
    info.appendChild(subtitleEl);
    main.appendChild(icon);
    main.appendChild(info);

    const volumeGroup = document.createElement("div");
    volumeGroup.className = "volume-group";

    const track = document.createElement("div");
    track.className = "volume-track";

    const fill = document.createElement("div");
    fill.className = "volume-fill";
    fill.style.width = `${pct}%`;
    track.appendChild(fill);

    const pctEl = document.createElement("span");
    pctEl.className = "volume-pct";
    pctEl.textContent = `${pct}%`;

    volumeGroup.appendChild(track);
    volumeGroup.appendChild(pctEl);

    row.appendChild(main);
    row.appendChild(volumeGroup);

    const entityId = item.entity_id;
    row.addEventListener("click", () => this._openMoreInfo(entityId));
    row.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") {
        ev.preventDefault();
        this._openMoreInfo(entityId);
      }
    });

    return row;
  }

  _render() {
    if (!this._els || !this._config) return;

    const entityId = this._config.entity;
    const stateObj = entityId ? this._hass?.states?.[entityId] ?? null : null;
    const configSig = `${entityId}|${this._config.show_inactive}|${this._config.title}`;

    if (this._lastStateObj === stateObj && this._lastConfigSig === configSig) {
      return;
    }
    this._lastStateObj = stateObj;
    this._lastConfigSig = configSig;

    const {
      title,
      nativePlayer,
      emptyState,
      emptyText,
      allocationsSection,
      locationPill,
      locationIcon,
      locationText,
      statusBadge,
      speakerList,
      allocationsEmpty,
    } = this._els;

    if (this._config.title) {
      title.textContent = this._config.title;
      title.hidden = false;
    } else {
      title.textContent = "";
      title.hidden = true;
    }

    if (!entityId) {
      nativePlayer.hidden = true;
      allocationsSection.hidden = true;
      emptyState.hidden = false;
      emptyText.textContent = "Select a Bermuda Music media player entity.";
      return;
    }

    if (this._hass && !stateObj) {
      nativePlayer.hidden = true;
      allocationsSection.hidden = true;
      emptyState.hidden = false;
      emptyText.textContent = `Entity not found: ${entityId}`;
      return;
    }

    emptyState.hidden = true;
    nativePlayer.hidden = false;
    allocationsSection.hidden = false;

    const attrs = stateObj?.attributes ?? {};
    const areaName =
      typeof attrs.current_area_name === "string" ? attrs.current_area_name.trim() : "";
    const floorName =
      typeof attrs.current_floor_name === "string" ? attrs.current_floor_name.trim() : "";
    const isAway = attrs.away === true;

    locationPill.classList.remove("away", "unknown");
    if (isAway) {
      locationPill.classList.add("away");
      locationIcon.setAttribute("icon", "mdi:home-export-outline");
      locationText.textContent = "Away";
    } else if (areaName && floorName) {
      locationIcon.setAttribute("icon", "mdi:map-marker-radius");
      locationText.textContent = `${areaName} · ${floorName}`;
    } else if (areaName) {
      locationIcon.setAttribute("icon", "mdi:map-marker-radius");
      locationText.textContent = areaName;
    } else if (floorName) {
      locationIcon.setAttribute("icon", "mdi:layers-outline");
      locationText.textContent = floorName;
    } else {
      locationPill.classList.add("unknown");
      locationIcon.setAttribute("icon", "mdi:map-marker-question-outline");
      locationText.textContent = "Location unknown";
    }

    const rawAllocations = Array.isArray(attrs.room_allocations)
      ? attrs.room_allocations
      : [];

    const isActive =
      stateObj?.state === "playing" ||
      stateObj?.state === "paused" ||
      rawAllocations.some((item) => Boolean(item?.is_active));

    statusBadge.className = `status-badge ${isActive ? "playing" : "preview"}`;
    statusBadge.textContent = isActive ? "Playing" : "Preview · If you hit play";

    const filtered =
      this._config.show_inactive === false
        ? rawAllocations.filter((item) => item?.will_play || item?.is_active)
        : rawAllocations.slice();

    const sorted = filtered.sort((a, b) => {
      const scoreA = a?.will_play ? 2 : a?.is_active ? 1 : 0;
      const scoreB = b?.will_play ? 2 : b?.is_active ? 1 : 0;
      return scoreB - scoreA;
    });

    if (sorted.length === 0) {
      speakerList.replaceChildren();
      allocationsEmpty.hidden = false;
      allocationsEmpty.textContent =
        rawAllocations.length > 0 && this._config.show_inactive === false
          ? "No active speakers for this location."
          : "No speaker allocations reported yet.";
      return;
    }

    allocationsEmpty.hidden = true;
    const rows = sorted.map((item) => this._createSpeakerRow(item));
    speakerList.replaceChildren(...rows);
  }
}

window.customCards = window.customCards || [];
if (!window.customCards.some((card) => card.type === CARD_TYPE)) {
  window.customCards.push({
    type: "bermuda-music-card",
    name: "Bermuda Music Card",
    description:
      "Wraps the native media player and shows live room volume allocations based on your current Bermuda location.",
    preview: true,
  });
}

const registerCard = () => {
  if (!customElements.get(CARD_TYPE)) {
    customElements.define("bermuda-music-card", BermudaMusicCard);
  }
};

// On browsers without native scoped element registries (Firefox), HA installs a
// customElements polyfill while booting <home-assistant>; define after it loads.
if (customElements.get("home-assistant")) {
  registerCard();
} else {
  Promise.race([
    customElements.whenDefined("home-assistant"),
    new Promise((resolve) => setTimeout(resolve, 10000)),
  ]).then(registerCard);
}
