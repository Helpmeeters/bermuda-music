// Helpmeet: Bermuda Music dashboard card. Served and loaded by the integration itself.

const CARD_TYPE = "bermuda-music-card";
const DOMAIN = "bermuda_music";
const WS_SET_DETAILS_EXPANDED = "bermuda_music/set_details_expanded";
const WS_SET_PLAYER_MUTED = "bermuda_music/set_player_muted";

const ROLE_LABELS = {
  area: "Room",
  floor: "Floor",
  backup: "Backup",
};

const SVG_SPEAKER_ACTIVE = `
  <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor" aria-hidden="true">
    <path d="M14,3.23V5.29C16.89,6.15 19,8.83 19,12C19,15.17 16.89,17.84 14,18.7V20.77C18,19.86 21,16.28 21,12C21,7.72 18,4.14 14,3.23M16.5,12C16.5,10.23 15.5,8.71 14,7.97V16C15.5,15.29 16.5,13.76 16.5,12M3,9V15H7L12,20V4L7,9H3Z"/>
  </svg>
`;

const SVG_SPEAKER_OFF = `
  <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor" aria-hidden="true">
    <path d="M12,4L9.91,6.09L12,8.18M4.27,3L3,4.27L7.73,9H3V15H7L12,20V13.27L16.25,17.53C15.58,18.04 14.83,18.46 14,18.7V20.77C15.38,20.45 16.63,19.82 17.68,18.96L19.73,21L21,19.73L12,10.73M19,12C19,12.94 18.8,13.82 18.46,14.64L19.97,16.15C20.62,14.91 21,13.5 21,12C21,7.72 18,4.14 14,3.23V5.29C16.89,6.15 19,8.83 19,12M16.5,12C16.5,10.23 15.5,8.71 14,7.97V10.18L16.45,12.63C16.5,12.43 16.5,12.21 16.5,12Z"/>
  </svg>
`;

const SVG_SPEAKER_CABINET = `
  <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor" aria-hidden="true">
    <path d="M12,12A3,3 0 0,0 9,15A3,3 0 0,0 12,18A3,3 0 0,0 15,15A3,3 0 0,0 12,12M12,20A5,5 0 0,1 7,15A5,5 0 0,1 12,10A5,5 0 0,1 17,15A5,5 0 0,1 12,20M12,4A2,2 0 0,1 14,6A2,2 0 0,1 12,8C10.89,8 10,7.1 10,6C10,4.89 10.89,4 12,4M17,2H7C5.89,2 5,2.89 5,4V20A2,2 0 0,0 7,22H17A2,2 0 0,0 19,20V4C19,2.89 18.1,2 17,2Z"/>
  </svg>
`;

const SVG_SPEAKER_MUTED = `
  <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor" aria-hidden="true">
    <path d="M5,9V15H9L14,20V4L9,9M18.5,12C18.5,10.23 17.5,8.71 16,7.97V16C17.5,15.29 18.5,13.76 18.5,12Z"/>
  </svg>
`;

const SVG_CHEVRON_DOWN = `
  <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor" aria-hidden="true">
    <path d="M7.41,8.58L12,13.17L16.59,8.58L18,10L12,16L6,10L7.41,8.58Z"/>
  </svg>
`;

const STYLES = `
  :host {
    display: block;
  }

  [hidden] {
    display: none !important;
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

  .empty-icon {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 20px;
    height: 20px;
    color: var(--disabled-text-color, var(--secondary-text-color));
    flex-shrink: 0;
  }

  .allocations-section {
    border-top: 1px solid var(--divider-color, rgba(0, 0, 0, 0.12));
    display: flex;
    flex-direction: column;
  }

  .summary-bar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 10px 14px;
    cursor: pointer;
    user-select: none;
    outline: none;
    transition: background-color 140ms ease;
  }

  .summary-bar:hover {
    background: var(--secondary-background-color, rgba(0, 0, 0, 0.04));
  }

  .summary-bar:focus-visible {
    box-shadow: inset 0 0 0 2px var(--primary-color);
  }

  .summary-main {
    display: flex;
    align-items: center;
    gap: 10px;
    min-width: 0;
    flex: 1;
  }

  .summary-icon {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 20px;
    height: 20px;
    flex-shrink: 0;
    color: var(--primary-color);
  }

  .summary-bar.no-speaker .summary-icon {
    color: var(--secondary-text-color);
  }

  .summary-text {
    display: flex;
    flex-direction: column;
    min-width: 0;
    gap: 1px;
  }

  .summary-speakers {
    font-size: 0.9rem;
    font-weight: 600;
    line-height: 1.25;
    color: var(--primary-text-color);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .summary-bar.no-speaker .summary-speakers {
    color: var(--secondary-text-color);
    font-weight: 500;
  }

  .summary-location {
    font-size: 0.76rem;
    line-height: 1.25;
    color: var(--secondary-text-color);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .summary-meta {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-shrink: 0;
  }

  .status-badge {
    display: inline-flex;
    align-items: center;
    padding: 3px 8px;
    border-radius: 999px;
    font-size: 0.72rem;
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
    background: var(--secondary-background-color, rgba(0, 0, 0, 0.06));
    color: var(--secondary-text-color);
    font-weight: 500;
  }

  .summary-volume {
    font-size: 0.8rem;
    font-weight: 600;
    font-variant-numeric: tabular-nums;
    color: var(--primary-text-color);
    min-width: 32px;
    text-align: right;
  }

  .summary-chevron {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 20px;
    height: 20px;
    flex-shrink: 0;
    color: var(--secondary-text-color);
    transition: transform 180ms ease;
  }

  .summary-bar.expanded .summary-chevron {
    transform: rotate(180deg);
  }

  .details-panel {
    border-top: 1px solid var(--divider-color, rgba(0, 0, 0, 0.08));
    padding: 8px 16px 12px;
    display: flex;
    flex-direction: column;
    gap: 6px;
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
    background: var(--secondary-background-color, rgba(0, 0, 0, 0.04));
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
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 18px;
    height: 18px;
    flex-shrink: 0;
    color: var(--disabled-text-color, var(--secondary-text-color));
  }

  .speaker-row.will-play .speaker-icon {
    color: var(--primary-color);
  }

  .speaker-row.offline .speaker-icon {
    color: var(--error-color, #db4437);
  }

  .speaker-row.muted .speaker-icon {
    color: var(--error-color, #db4437);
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
    background: var(--secondary-background-color, rgba(0, 0, 0, 0.06));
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
    background: var(--secondary-background-color, rgba(0, 0, 0, 0.06));
    background: color-mix(in srgb, var(--error-color, #db4437) 14%, transparent);
    color: var(--error-color, #db4437);
  }

  .muted-badge {
    display: inline-flex;
    align-items: center;
    padding: 1px 6px;
    border-radius: 6px;
    font-size: 0.68rem;
    font-weight: 600;
    line-height: 1.35;
    flex-shrink: 0;
    background: var(--secondary-background-color, rgba(0, 0, 0, 0.06));
    background: color-mix(in srgb, var(--warning-color, #ffa600) 20%, transparent);
    color: color-mix(in srgb, var(--warning-color, #ffa600) 65%, var(--primary-text-color));
  }

  .mute-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 30px;
    height: 30px;
    padding: 0;
    border: none;
    border-radius: 999px;
    background: transparent;
    color: var(--secondary-text-color);
    cursor: pointer;
    flex-shrink: 0;
    transition: background-color 140ms ease, color 140ms ease;
  }

  .mute-btn:hover {
    background: var(--secondary-background-color, rgba(0, 0, 0, 0.08));
    color: var(--primary-text-color);
  }

  .mute-btn:focus-visible {
    outline: none;
    box-shadow: 0 0 0 2px var(--primary-color);
  }

  .mute-btn--muted {
    background: color-mix(in srgb, var(--error-color, #db4437) 14%, transparent);
    color: var(--error-color, #db4437);
  }

  .mute-btn--muted:hover {
    background: color-mix(in srgb, var(--error-color, #db4437) 22%, transparent);
    color: var(--error-color, #db4437);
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
    background: var(--secondary-background-color, rgba(0, 0, 0, 0.08));
    overflow: hidden;
  }

  .volume-fill {
    height: 100%;
    border-radius: 999px;
    background: var(--disabled-text-color, rgba(0, 0, 0, 0.25));
    transition: width 180ms ease, background-color 180ms ease;
  }

  .speaker-row.will-play .volume-fill {
    background: var(--primary-color);
  }

  .speaker-row.offline .volume-fill {
    background: var(--disabled-text-color, rgba(0, 0, 0, 0.25));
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

function formatLocationSubtitle(attrs, isAway) {
  const areaName =
    typeof attrs.current_area_name === "string" ? attrs.current_area_name.trim() : "";
  const floorName =
    typeof attrs.current_floor_name === "string" ? attrs.current_floor_name.trim() : "";

  if (isAway) {
    return "Away";
  }
  if (areaName && floorName) {
    return `${areaName} · ${floorName}`;
  }
  if (areaName) {
    return areaName;
  }
  if (floorName) {
    return floorName;
  }
  return "Location unknown";
}

function clampPct(value) {
  return Math.max(0, Math.min(100, Math.round((Number(value) || 0) * 100)));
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
    this._lastExpanded = undefined;
    this._pendingExpanded = null;
    this._pendingMutes = new Map();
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

    const nextEntity = typeof config.entity === "string" ? config.entity.trim() : "";
    if (this._config && this._config.entity !== nextEntity) {
      this._pendingExpanded = null;
      this._pendingMutes.clear();
    }

    this._config = {
      ...config,
      entity: nextEntity,
      show_inactive: config.show_inactive !== false,
      title: typeof config.title === "string" ? config.title.trim() : "",
    };

    if (!this._els) {
      this._build();
    }

    this._syncNativeCard();
    this._render(true);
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
    const expanded = this._getEffectiveExpanded(stateObj);
    if (!expanded) {
      return 4;
    }
    const raw = stateObj?.attributes?.room_allocations;
    const allocations = Array.isArray(raw) ? raw : [];
    const visibleCount =
      this._config?.show_inactive === false
        ? allocations.filter(
            (item) =>
              (!this._isItemMuted(item) && (item?.will_play || item?.is_active)) ||
              (this._isItemMuted(item) && item?.role && item.role !== "inactive"),
          ).length
        : allocations.length;
    return 4 + Math.ceil(visibleCount / 2);
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6, rows: "auto" };
  }

  _getServerExpanded(stateObj) {
    const serverVal = stateObj?.attributes?.details_expanded;
    return typeof serverVal === "boolean" ? serverVal : true;
  }

  _getEffectiveExpanded(stateObj) {
    if (this._pendingExpanded !== null) {
      return this._pendingExpanded;
    }
    return this._getServerExpanded(stateObj);
  }

  _isItemMuted(item) {
    if (item?.entity_id && this._pendingMutes.has(item.entity_id)) {
      return this._pendingMutes.get(item.entity_id);
    }
    return Boolean(item?.muted);
  }

  _build() {
    this._shadow.innerHTML = `
      <style>${STYLES}</style>
      <ha-card>
        <div class="card-title" hidden></div>
        <div class="native-player" hidden></div>
        <div class="empty-state" hidden>
          <span class="empty-icon">${SVG_SPEAKER_OFF}</span>
          <span class="empty-text"></span>
        </div>
        <div class="allocations-section" hidden>
          <div class="summary-bar" role="button" tabindex="0" aria-expanded="true">
            <div class="summary-main">
              <span class="summary-icon">${SVG_SPEAKER_ACTIVE}</span>
              <div class="summary-text">
                <div class="summary-speakers"></div>
                <div class="summary-location"></div>
              </div>
            </div>
            <div class="summary-meta">
              <span class="status-badge"></span>
              <span class="summary-volume" hidden></span>
              <span class="summary-chevron">${SVG_CHEVRON_DOWN}</span>
            </div>
          </div>
          <div class="details-panel">
            <div class="speaker-list"></div>
            <div class="allocations-empty" hidden></div>
          </div>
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
      summaryBar: $(".summary-bar"),
      summaryIcon: $(".summary-icon"),
      summarySpeakers: $(".summary-speakers"),
      summaryLocation: $(".summary-location"),
      statusBadge: $(".status-badge"),
      summaryVolume: $(".summary-volume"),
      detailsPanel: $(".details-panel"),
      speakerList: $(".speaker-list"),
      allocationsEmpty: $(".allocations-empty"),
    };

    this._els.summaryBar.addEventListener("click", () => {
      this._toggleDetails();
    });
    this._els.summaryBar.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") {
        ev.preventDefault();
        this._toggleDetails();
      }
    });
  }

  async _toggleDetails() {
    const entityId = this._config?.entity;
    const stateObj = entityId ? this._hass?.states?.[entityId] ?? null : null;
    const currentExpanded = this._getEffectiveExpanded(stateObj);
    const nextExpanded = !currentExpanded;

    this._pendingExpanded = nextExpanded;
    this._render(true);

    if (this._hass && entityId && typeof this._hass.callWS === "function") {
      try {
        await this._hass.callWS({
          type: WS_SET_DETAILS_EXPANDED,
          entity_id: entityId,
          expanded: nextExpanded,
        });
      } catch {
        if (this._pendingExpanded === nextExpanded) {
          this._pendingExpanded = null;
          this._render(true);
        }
      }
    }
  }

  async _toggleMute(playerEntityId, nextMuted) {
    const entityId = this._config?.entity;
    if (!playerEntityId) return;

    this._pendingMutes.set(playerEntityId, nextMuted);
    this._render(true);

    if (this._hass && entityId && typeof this._hass.callWS === "function") {
      try {
        await this._hass.callWS({
          type: WS_SET_PLAYER_MUTED,
          entity_id: entityId,
          player_entity_id: playerEntityId,
          muted: nextMuted,
        });
      } catch {
        if (this._pendingMutes.get(playerEntityId) === nextMuted) {
          this._pendingMutes.delete(playerEntityId);
          this._render(true);
        }
      }
    }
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
    const isMuted = this._isItemMuted(item);
    const willPlay = !isMuted && Boolean(item.will_play);
    const pct = isAvailable && !isMuted ? clampPct(item.target_volume) : 0;

    const row = document.createElement("div");
    row.className = "speaker-row";
    if (willPlay && isAvailable) {
      row.classList.add("will-play");
    } else if (!isAvailable) {
      row.classList.add("offline");
    } else {
      row.classList.add("silent");
    }
    if (isMuted) {
      row.classList.add("muted");
    }
    row.setAttribute("role", "button");
    row.setAttribute("tabindex", "0");

    const main = document.createElement("div");
    main.className = "speaker-main";

    const icon = document.createElement("span");
    icon.className = "speaker-icon";
    icon.innerHTML = !isAvailable || isMuted
      ? SVG_SPEAKER_OFF
      : willPlay
        ? SVG_SPEAKER_CABINET
        : SVG_SPEAKER_MUTED;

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

    if (isMuted) {
      const mutedBadge = document.createElement("span");
      mutedBadge.className = "muted-badge";
      mutedBadge.textContent = "Muted";
      titleLine.appendChild(mutedBadge);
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

    const entityId = item.entity_id;
    const speakerLabel = item.name || entityId || "speaker";
    const muteBtn = document.createElement("button");
    muteBtn.type = "button";
    muteBtn.className = isMuted ? "mute-btn mute-btn--muted" : "mute-btn";
    muteBtn.setAttribute(
      "aria-label",
      isMuted ? `Unmute ${speakerLabel}` : `Mute ${speakerLabel}`,
    );
    muteBtn.setAttribute("aria-pressed", isMuted ? "true" : "false");
    muteBtn.title = isMuted ? `Unmute ${speakerLabel}` : `Mute ${speakerLabel}`;
    muteBtn.innerHTML = isMuted ? SVG_SPEAKER_OFF : SVG_SPEAKER_ACTIVE;
    muteBtn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      this._toggleMute(entityId, !isMuted);
    });
    muteBtn.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") {
        ev.stopPropagation();
      }
    });

    row.appendChild(main);
    row.appendChild(volumeGroup);
    row.appendChild(muteBtn);

    row.addEventListener("click", () => this._openMoreInfo(entityId));
    row.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") {
        ev.preventDefault();
        this._openMoreInfo(entityId);
      }
    });

    return row;
  }

  _render(force = false) {
    if (!this._els || !this._config) return;

    const entityId = this._config.entity;
    const stateObj = entityId ? this._hass?.states?.[entityId] ?? null : null;

    if (
      this._pendingExpanded !== null &&
      typeof stateObj?.attributes?.details_expanded === "boolean" &&
      stateObj.attributes.details_expanded === this._pendingExpanded
    ) {
      this._pendingExpanded = null;
    }

    const expanded = this._getEffectiveExpanded(stateObj);
    const configSig = `${entityId}|${this._config.show_inactive}|${this._config.title}`;

    if (
      !force &&
      this._lastStateObj === stateObj &&
      this._lastConfigSig === configSig &&
      this._lastExpanded === expanded
    ) {
      return;
    }
    this._lastStateObj = stateObj;
    this._lastConfigSig = configSig;
    this._lastExpanded = expanded;

    const {
      title,
      nativePlayer,
      emptyState,
      emptyText,
      allocationsSection,
      summaryBar,
      summaryIcon,
      summarySpeakers,
      summaryLocation,
      statusBadge,
      summaryVolume,
      detailsPanel,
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
    const isAway = attrs.away === true;
    const rawAllocations = Array.isArray(attrs.room_allocations)
      ? attrs.room_allocations
      : [];

    for (const item of rawAllocations) {
      if (
        item?.entity_id &&
        this._pendingMutes.has(item.entity_id) &&
        typeof item.muted === "boolean" &&
        item.muted === this._pendingMutes.get(item.entity_id)
      ) {
        this._pendingMutes.delete(item.entity_id);
      }
    }

    const isActive =
      stateObj?.state === "playing" ||
      stateObj?.state === "paused" ||
      rawAllocations.some((item) => Boolean(item?.is_active) && !this._isItemMuted(item));

    const activeTargets = rawAllocations.filter(
      (item) => Boolean(item?.is_active) && !this._isItemMuted(item),
    );
    const projectedTargets = rawAllocations.filter(
      (item) => Boolean(item?.will_play) && !this._isItemMuted(item),
    );
    const targetSpeakers = isAway
      ? []
      : isActive && activeTargets.length > 0
        ? activeTargets
        : projectedTargets;

    const hasTargets = targetSpeakers.length > 0;
    summaryBar.classList.toggle("expanded", expanded);
    summaryBar.classList.toggle("no-speaker", !hasTargets);
    summaryBar.setAttribute("aria-expanded", expanded ? "true" : "false");

    summaryIcon.innerHTML = hasTargets ? SVG_SPEAKER_ACTIVE : SVG_SPEAKER_OFF;
    summarySpeakers.textContent = hasTargets
      ? targetSpeakers.map((item) => item.name || item.entity_id || "Speaker").join(" + ")
      : "No active speaker";
    summaryLocation.textContent = formatLocationSubtitle(attrs, isAway);

    statusBadge.className = `status-badge ${isActive ? "playing" : "preview"}`;
    statusBadge.textContent = isActive ? "Playing" : "Preview";

    if (hasTargets) {
      const primary =
        targetSpeakers.find((item) => item.role === "area") || targetSpeakers[0];
      const pct = clampPct(primary.target_volume);
      summaryVolume.textContent = `${pct}%`;
      summaryVolume.hidden = false;
    } else {
      summaryVolume.textContent = "";
      summaryVolume.hidden = true;
    }

    detailsPanel.hidden = !expanded;

    if (!expanded) {
      return;
    }

    const filtered =
      this._config.show_inactive === false
        ? rawAllocations.filter(
            (item) =>
              (!this._isItemMuted(item) && (item?.will_play || item?.is_active)) ||
              (this._isItemMuted(item) && item?.role && item.role !== "inactive"),
          )
        : rawAllocations.slice();

    const sorted = filtered.sort((a, b) => {
      const mutedA = this._isItemMuted(a);
      const mutedB = this._isItemMuted(b);
      const scoreA =
        !mutedA && a?.will_play
          ? 3
          : !mutedA && a?.is_active
            ? 2
            : mutedA && a?.role && a.role !== "inactive"
              ? 1
              : 0;
      const scoreB =
        !mutedB && b?.will_play
          ? 3
          : !mutedB && b?.is_active
            ? 2
            : mutedB && b?.role && b.role !== "inactive"
              ? 1
              : 0;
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
