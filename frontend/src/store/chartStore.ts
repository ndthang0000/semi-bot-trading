import { create } from "zustand";
import { persist } from "zustand/middleware";
import { allowedAddEntityKinds } from "../lib/playbookEntities";
import type {
  AddEntityKind,
  PlaybookKey,
  PriceZone,
  SelectedEntity,
  SetupCandidate,
  TradeOrder,
  TradeFocusRequest,
  TradeVisibilityMode,
  Timeframe,
  ZoneFocusRequest,
  ZoneTypeVisibility,
  ZoneVisibilityKey,
} from "../types";

export const defaultZoneTypeVisibility: ZoneTypeVisibility = {
  support: true,
  resistance: true,
  order_block: true,
  fvg: true,
  liquidity_pool: true,
  consolidation: true,
};

// Temporary focus mode: keep this single source in sync with backend playbook
// switches. Persisted selections are normalized through this set on startup.
export const enabledPlaybookKeys = new Set<PlaybookKey>(["line_reaction_v1", "quick_order_v1", "m15_recovery_v1"]);
export const defaultSelectedPlaybooks: PlaybookKey[] = ["line_reaction_v1"];

export type InspectorTab = "zones" | "recovery" | "setups" | "trades" | "analyst";

export const playbookLayerRequirements: Record<
  PlaybookKey,
  { zones: ZoneVisibilityKey[]; structure: boolean; structureDefaultOn?: boolean }
> = {
  quick_order_v1: { zones: [], structure: false },
  zone_reaction_v2: { zones: ["support", "resistance", "fvg"], structure: true },
  sr_breakout_v1: { zones: ["support", "resistance"], structure: true },
  manual_ai_v1: { zones: [], structure: true },
  line_reaction_v1: { zones: [], structure: true },
  m15_recovery_v1: { zones: [], structure: false },
  liquidity_sweep_reclaim_v1: { zones: ["liquidity_pool"], structure: true },
  h1_impulse_retest_v1: { zones: [], structure: false, structureDefaultOn: true },
};

type ChartState = {
  symbol: string;
  timeframe: Timeframe;
  limit: number;
  startIndex: number | null;
  activeZonesOnly: boolean;
  showHistoricalLiquiditySweeps: boolean;
  showZones: boolean;
  zoneTypeVisibility: ZoneTypeVisibility;
  showStructure: boolean;
  showEma: boolean;
  showVolumeProfiles: boolean;
  showNotes: boolean;
  showIntradayLevels: boolean;
  showBrokenIntradayLevels: boolean;
  showH1ImpulseCandidates: boolean;
  h1ImpulseEligibleOnly: boolean;
  tradeVisibilityMode: TradeVisibilityMode;
  tradeAccountLabel: string | null;
  importantZonesOnly: boolean;
  maxVisibleZones: number;
  autoRefreshEnabled: boolean;
  selectedPlaybooks: PlaybookKey[];
  inspectorTab: InspectorTab;
  addEntityKind: AddEntityKind | null;
  selected: SelectedEntity | null;
  selectedSetupId: string | null;
  manualAiEditSetupId: string | null;
  h1ImpulsePreviews: SetupCandidate[];
  zoneFocusRequest: ZoneFocusRequest | null;
  tradeFocusRequest: TradeFocusRequest | null;
  setTimeframe: (timeframe: Timeframe) => void;
  setLimit: (limit: number) => void;
  setStartIndex: (startIndex: number | null) => void;
  shiftStartIndex: (delta: number) => void;
  setActiveZonesOnly: (activeZonesOnly: boolean) => void;
  setShowHistoricalLiquiditySweeps: (show: boolean) => void;
  setShowZones: (showZones: boolean) => void;
  setZoneTypeVisible: (zoneType: ZoneVisibilityKey, visible: boolean) => void;
  setAllZoneTypesVisible: (visible: boolean) => void;
  setShowStructure: (showStructure: boolean) => void;
  setShowEma: (showEma: boolean) => void;
  setShowVolumeProfiles: (show: boolean) => void;
  setShowNotes: (show: boolean) => void;
  setShowIntradayLevels: (showIntradayLevels: boolean) => void;
  setShowBrokenIntradayLevels: (show: boolean) => void;
  setShowH1ImpulseCandidates: (show: boolean) => void;
  setH1ImpulseEligibleOnly: (eligibleOnly: boolean) => void;
  setTradeVisibilityMode: (mode: TradeVisibilityMode) => void;
  setTradeAccountLabel: (accountLabel: string | null) => void;
  setImportantZonesOnly: (importantZonesOnly: boolean) => void;
  setMaxVisibleZones: (maxVisibleZones: number) => void;
  setAutoRefreshEnabled: (autoRefreshEnabled: boolean) => void;
  setSelectedPlaybooks: (playbooks: PlaybookKey[]) => void;
  toggleSelectedPlaybook: (playbook: PlaybookKey, enabled: boolean) => void;
  setInspectorTab: (tab: InspectorTab) => void;
  setAddEntityKind: (kind: AddEntityKind | null) => void;
  setSelected: (selected: SelectedEntity | null) => void;
  selectSetup: (setupId: string | null) => void;
  setManualAiEditSetupId: (setupId: string | null) => void;
  addH1ImpulsePreview: (candidate: SetupCandidate) => void;
  removeH1ImpulsePreview: (setupId: string) => void;
  updateH1ImpulsePreviewLevels: (setupId: string, entry: number, stopLoss: number, takeProfit: number, entrySource: string, targetMode?: string, targetRewardDistance?: number | null) => void;
  focusZone: (zone: PriceZone) => void;
  focusTrade: (trade: TradeOrder) => void;
};

export const useChartStore = create<ChartState>()(
  persist(
    (set) => ({
      symbol: "XAUUSD",
      timeframe: "H1",
      limit: 300,
      startIndex: null,
      activeZonesOnly: false,
      showHistoricalLiquiditySweeps: false,
      showZones: true,
      zoneTypeVisibility: defaultZoneTypeVisibility,
      showStructure: true,
      showEma: false,
      showVolumeProfiles: true,
      showNotes: true,
      showIntradayLevels: true,
      showBrokenIntradayLevels: false,
      showH1ImpulseCandidates: true,
      h1ImpulseEligibleOnly: false,
      tradeVisibilityMode: "visible",
      tradeAccountLabel: null,
      importantZonesOnly: true,
      maxVisibleZones: 8,
      autoRefreshEnabled: true,
      selectedPlaybooks: defaultSelectedPlaybooks,
      inspectorTab: "zones",
      addEntityKind: null,
      selected: null,
      selectedSetupId: null,
      manualAiEditSetupId: null,
      h1ImpulsePreviews: [],
      zoneFocusRequest: null,
      tradeFocusRequest: null,
      // Manual zone drawing is H1-only (the API rejects M15 zone creation), so
      // leaving H1 must cancel any in-progress "add entity" draw mode.
      setTimeframe: (timeframe) =>
        set((state) => ({
          timeframe,
          selected: null,
          selectedSetupId: null,
          manualAiEditSetupId: null,
          addEntityKind: timeframe === "H1" ? state.addEntityKind : null,
        })),
      setLimit: (limit) => set({ limit: Math.min(Math.max(limit, 1), 15000) }),
      setStartIndex: (startIndex) => set({
        startIndex: startIndex === null ? null : Math.max(0, Math.floor(startIndex)),
        selected: null,
        selectedSetupId: null,
        manualAiEditSetupId: null,
      }),
      shiftStartIndex: (delta) =>
        set((state) => ({
          startIndex: Math.max(0, (state.startIndex ?? 0) + delta),
          selected: null,
          selectedSetupId: null,
          manualAiEditSetupId: null,
        })),
      setActiveZonesOnly: (activeZonesOnly) =>
        set({
          activeZonesOnly,
          ...(activeZonesOnly ? { showHistoricalLiquiditySweeps: false } : {}),
        }),
      setShowHistoricalLiquiditySweeps: (showHistoricalLiquiditySweeps) =>
        set({
          showHistoricalLiquiditySweeps,
          ...(showHistoricalLiquiditySweeps ? { activeZonesOnly: false } : {}),
        }),
      setShowZones: (showZones) =>
        set((state) => ({
          showZones: requiredZoneTypesForPlaybooks(state.selectedPlaybooks).size > 0 ? true : showZones,
        })),
      setZoneTypeVisible: (zoneType, visible) =>
        set((state) => ({
          zoneTypeVisibility: {
            ...state.zoneTypeVisibility,
            [zoneType]: requiredZoneTypesForPlaybooks(state.selectedPlaybooks).has(zoneType) ? true : visible,
          },
          showZones: visible ? true : state.showZones,
        })),
      setAllZoneTypesVisible: (visible) =>
        set((state) => {
          const requiredZoneTypes = requiredZoneTypesForPlaybooks(state.selectedPlaybooks);
          return {
            zoneTypeVisibility: {
            support: visible,
            resistance: visible,
            order_block: visible,
            fvg: visible,
            liquidity_pool: visible,
            consolidation: visible,
            ...Object.fromEntries(Array.from(requiredZoneTypes).map((zoneType) => [zoneType, true])),
            },
            showZones: visible || requiredZoneTypes.size > 0,
          };
        }),
      setShowStructure: (showStructure) =>
        set((state) => ({
          showStructure: requiresStructureForPlaybooks(state.selectedPlaybooks) ? true : showStructure,
        })),
      setShowEma: (showEma) => set({ showEma }),
      setShowVolumeProfiles: (showVolumeProfiles) => set({ showVolumeProfiles }),
      setShowNotes: (showNotes) => set({ showNotes }),
      setShowIntradayLevels: (showIntradayLevels) => set({ showIntradayLevels }),
      setShowBrokenIntradayLevels: (showBrokenIntradayLevels) => set({ showBrokenIntradayLevels }),
      setShowH1ImpulseCandidates: (showH1ImpulseCandidates) => set({ showH1ImpulseCandidates }),
      setH1ImpulseEligibleOnly: (h1ImpulseEligibleOnly) => set({ h1ImpulseEligibleOnly }),
      setTradeVisibilityMode: (tradeVisibilityMode) => set({ tradeVisibilityMode }),
      setTradeAccountLabel: (tradeAccountLabel) =>
        set((state) => {
          const normalized = tradeAccountLabel?.trim() || null;
          const selectedBelongsToAccount =
            state.selected?.kind !== "trade"
            || normalized === null
            || state.selected.entity.account_label === normalized;
          return {
            tradeAccountLabel: normalized,
            ...(selectedBelongsToAccount ? {} : { selected: null }),
            ...(normalized !== null && state.tradeFocusRequest?.trade.account_label !== normalized
              ? { tradeFocusRequest: null }
              : {}),
          };
        }),
      setImportantZonesOnly: (importantZonesOnly) => set({ importantZonesOnly }),
      setMaxVisibleZones: (maxVisibleZones) => set({ maxVisibleZones: Math.min(Math.max(maxVisibleZones, 1), 40) }),
      setAutoRefreshEnabled: (autoRefreshEnabled) => set({ autoRefreshEnabled }),
      setSelectedPlaybooks: (selectedPlaybooks) =>
        set((state) => applyPlaybookLayerRequirements({ ...state, selectedPlaybooks: uniquePlaybooks(selectedPlaybooks) })),
      toggleSelectedPlaybook: (playbook, enabled) =>
        set((state) => {
          const selectedPlaybooks = enabled
            ? uniquePlaybooks([...state.selectedPlaybooks, playbook])
            : state.selectedPlaybooks.filter((item) => item !== playbook);
          return applyPlaybookLayerRequirements({ ...state, selectedPlaybooks });
        }),
      setInspectorTab: (inspectorTab) => set({ inspectorTab }),
      setAddEntityKind: (addEntityKind) =>
        set((state) => ({
          addEntityKind:
            addEntityKind === null || allowedAddEntityKinds(state.selectedPlaybooks).has(addEntityKind)
              ? addEntityKind
              : null,
          selected: null,
          selectedSetupId: null,
          manualAiEditSetupId: null,
        })),
      setSelected: (selected) => set({
        selected,
        ...(selected ? { selectedSetupId: null, manualAiEditSetupId: null } : {}),
      }),
      selectSetup: (selectedSetupId) => set((state) => setupSelectionState(state.manualAiEditSetupId, selectedSetupId)),
      setManualAiEditSetupId: (manualAiEditSetupId) => set({
        manualAiEditSetupId,
        ...(manualAiEditSetupId ? { selectedSetupId: manualAiEditSetupId, selected: null } : {}),
      }),
      addH1ImpulsePreview: (candidate) => set((state) => ({
        h1ImpulsePreviews: [
          candidate,
          ...state.h1ImpulsePreviews.filter((item) => item.id !== candidate.id),
        ].slice(0, 30),
      })),
      removeH1ImpulsePreview: (setupId) => set((state) => ({
        h1ImpulsePreviews: state.h1ImpulsePreviews.filter((item) => item.id !== setupId),
        ...(state.selectedSetupId === setupId ? { selectedSetupId: null } : {}),
      })),
      updateH1ImpulsePreviewLevels: (setupId, entry, stopLoss, takeProfit, entrySource, targetMode, targetRewardDistance) => set((state) => ({
        h1ImpulsePreviews: state.h1ImpulsePreviews.map((candidate) => {
          if (candidate.id !== setupId) return candidate;
          const risk = Math.abs(entry - stopLoss);
          return {
            ...candidate,
            entry,
            stop_loss: stopLoss,
            take_profit: [takeProfit],
            risk_reward: risk > 0 ? Math.abs(takeProfit - entry) / risk : null,
            zone_reaction_state: "MODIFIED",
            reason: [`Entry source: ${entrySource}`, ...candidate.reason.filter((reason) => !reason.startsWith("Entry source:"))],
            metadata: {
              ...candidate.metadata,
              entry_source: entrySource,
              target_mode: targetMode ?? "custom",
              target_reward_distance: targetMode?.startsWith("wave_")
                ? targetRewardDistance ?? candidate.metadata.target_reward_distance
                : null,
              target_warning: null,
              human_modified: true,
              outcome: {
                status: "modified",
                result_r: null,
                bars_to_fill: null,
                bars_held: null,
              },
            },
          };
        }),
      })),
      focusZone: (zone) =>
        set((state) => ({
          zoneFocusRequest: {
            id: (state.zoneFocusRequest?.id ?? 0) + 1,
            zone,
          },
        })),
      focusTrade: (trade) =>
        set((state) => ({
          tradeFocusRequest: {
            id: (state.tradeFocusRequest?.id ?? 0) + 1,
            trade,
          },
        })),
    }),
    {
      name: "semi-bot-chart-layer-settings",
      partialize: (state) => ({
        activeZonesOnly: state.activeZonesOnly,
        showHistoricalLiquiditySweeps: state.showHistoricalLiquiditySweeps,
        showZones: state.showZones,
        zoneTypeVisibility: state.zoneTypeVisibility,
        showStructure: state.showStructure,
        showEma: state.showEma,
        showVolumeProfiles: state.showVolumeProfiles,
        showNotes: state.showNotes,
        showIntradayLevels: state.showIntradayLevels,
        showBrokenIntradayLevels: state.showBrokenIntradayLevels,
        showH1ImpulseCandidates: state.showH1ImpulseCandidates,
        h1ImpulseEligibleOnly: state.h1ImpulseEligibleOnly,
        tradeVisibilityMode: state.tradeVisibilityMode,
        tradeAccountLabel: state.tradeAccountLabel,
        importantZonesOnly: state.importantZonesOnly,
        maxVisibleZones: state.maxVisibleZones,
        autoRefreshEnabled: state.autoRefreshEnabled,
        selectedPlaybooks: state.selectedPlaybooks,
        h1ImpulsePreviews: state.h1ImpulsePreviews,
        startIndex: state.startIndex,
      }),
      merge: (persisted, current) => {
        const layerSettings = persisted as (Partial<ChartState> & { showEma34?: boolean; showEma200?: boolean }) | undefined;
        const selectedPlaybooks = uniquePlaybooks(layerSettings?.selectedPlaybooks ?? current.selectedPlaybooks);
        const showEma = layerSettings?.showEma ?? Boolean(layerSettings?.showEma34 || layerSettings?.showEma200);
        const merged = {
          ...current,
          ...layerSettings,
          showEma,
          selectedPlaybooks,
          zoneTypeVisibility: {
            ...defaultZoneTypeVisibility,
            ...(layerSettings?.zoneTypeVisibility ?? {}),
          },
          maxVisibleZones: Math.min(Math.max(Number(layerSettings?.maxVisibleZones ?? current.maxVisibleZones), 1), 40),
          tradeVisibilityMode: normalizeTradeVisibilityMode(layerSettings?.tradeVisibilityMode),
          tradeAccountLabel: normalizeTradeAccountLabel(layerSettings?.tradeAccountLabel),
          startIndex:
            layerSettings?.startIndex === null || layerSettings?.startIndex === undefined
              ? null
              : Math.max(0, Math.floor(Number(layerSettings.startIndex) || 0)),
          selected: null,
          inspectorTab: "zones" as InspectorTab,
          addEntityKind: null,
          zoneFocusRequest: null,
          tradeFocusRequest: null,
        };
        return {
          ...merged,
          ...applyPlaybookLayerRequirements(merged),
        };
      },
    },
  ),
);

function applyPlaybookLayerRequirements(state: ChartState): Partial<ChartState> {
  const layers = playbookControlledLayers(state.selectedPlaybooks, state.tradeVisibilityMode);
  const allowedEntities = allowedAddEntityKinds(state.selectedPlaybooks);
  const liquiditySelected = state.selectedPlaybooks.includes("liquidity_sweep_reclaim_v1");
  const manualAiSelected = state.selectedPlaybooks.includes("manual_ai_v1");
  const h1ImpulseSelected = state.selectedPlaybooks.includes("h1_impulse_retest_v1");
  return {
    selectedPlaybooks: state.selectedPlaybooks,
    addEntityKind: state.addEntityKind && allowedEntities.has(state.addEntityKind) ? state.addEntityKind : null,
    showHistoricalLiquiditySweeps: liquiditySelected ? state.showHistoricalLiquiditySweeps : false,
    selectedSetupId: manualAiSelected || h1ImpulseSelected ? state.selectedSetupId : null,
    manualAiEditSetupId: manualAiSelected ? state.manualAiEditSetupId : null,
    ...layers,
  };
}

export function playbookControlledLayers(
  playbooks: PlaybookKey[],
  currentTradeVisibility: TradeVisibilityMode = "visible",
): Pick<ChartState, "showZones" | "zoneTypeVisibility" | "showStructure" | "tradeVisibilityMode"> {
  const requiredZoneTypes = requiredZoneTypesForPlaybooks(playbooks);
  const liquidityOnly = playbooks.length === 1 && playbooks[0] === "liquidity_sweep_reclaim_v1";
  const manualAiOnly = playbooks.length === 1 && playbooks[0] === "manual_ai_v1";
  const h1ImpulseOnly = playbooks.length === 1 && playbooks[0] === "h1_impulse_retest_v1";
  return {
    showZones: requiredZoneTypes.size > 0,
    zoneTypeVisibility: {
      support: requiredZoneTypes.has("support"),
      resistance: requiredZoneTypes.has("resistance"),
      order_block: requiredZoneTypes.has("order_block"),
      fvg: requiredZoneTypes.has("fvg"),
      liquidity_pool: requiredZoneTypes.has("liquidity_pool"),
      consolidation: requiredZoneTypes.has("consolidation"),
    },
    showStructure: requiresStructureForPlaybooks(playbooks) || defaultsStructureOnForPlaybooks(playbooks),
    tradeVisibilityMode: liquidityOnly || manualAiOnly || h1ImpulseOnly ? "off" : currentTradeVisibility,
  };
}

function uniquePlaybooks(playbooks: PlaybookKey[]): PlaybookKey[] {
  const filtered = Array.from(new Set(playbooks)).filter(
    (playbook): playbook is PlaybookKey =>
      playbook in playbookLayerRequirements && enabledPlaybookKeys.has(playbook),
  );
  return filtered.length > 0 ? filtered : defaultSelectedPlaybooks;
}

function requiredZoneTypesForPlaybooks(playbooks: PlaybookKey[]): Set<ZoneVisibilityKey> {
  const requiredZoneTypes = new Set<ZoneVisibilityKey>();
  for (const playbook of playbooks) {
    playbookLayerRequirements[playbook].zones.forEach((zoneType) => requiredZoneTypes.add(zoneType));
  }
  return requiredZoneTypes;
}

function requiresStructureForPlaybooks(playbooks: PlaybookKey[]): boolean {
  return playbooks.some((playbook) => playbookLayerRequirements[playbook].structure);
}

function defaultsStructureOnForPlaybooks(playbooks: PlaybookKey[]): boolean {
  return playbooks.some((playbook) => playbookLayerRequirements[playbook].structureDefaultOn === true);
}

function normalizeTradeVisibilityMode(value: unknown): TradeVisibilityMode {
  return value === "hidden" || value === "all" || value === "off" ? value : "visible";
}

function normalizeTradeAccountLabel(value: unknown): string | null {
  return typeof value === "string" && value.trim() ? value.trim() : null;
}

export function setupSelectionState(
  currentEditSetupId: string | null,
  selectedSetupId: string | null,
): Pick<ChartState, "selected" | "selectedSetupId" | "manualAiEditSetupId"> {
  return {
    selected: null,
    selectedSetupId,
    manualAiEditSetupId: currentEditSetupId === selectedSetupId ? currentEditSetupId : null,
  };
}
