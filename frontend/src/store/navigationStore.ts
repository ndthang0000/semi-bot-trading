import { create } from "zustand";

export type AppPage = "chart" | "dashboard" | "journal" | "weekly-journal" | "calm";

interface NavigationState {
  recoveryRequested: boolean;
  activePage: AppPage;
  setPage: (page: AppPage) => void;
  journalAccount: string | null;
  openAccountJournal: (account: string) => void;
  clearJournalAccount: () => void;
}

export const useNavigationStore = create<NavigationState>((set) => ({
  recoveryRequested: false,
  activePage: "chart",
  setPage: (page) => set({ activePage: page }),
  journalAccount: null,
  openAccountJournal: (account) => set({ activePage: "journal", journalAccount: account }),
  clearJournalAccount: () => set({ journalAccount: null }),
}));
