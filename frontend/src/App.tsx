import { useQuery } from "@tanstack/react-query";
import { lazy, Suspense, useEffect } from "react";
import { clearStoredRefreshToken, getStoredRefreshToken, refreshAccessToken } from "./api/auth";
import { fetchJournalTrades, JOURNAL_TRADE_QUERY_KEY } from "./api/chart";
import { BlackoutBanner, useNewsData } from "./components/NewsWidget";
import { AppHotkeys } from "./components/AppHotkeys";
import { CalmResetMonitor } from "./components/CalmResetMonitor";
import { LoginPage } from "./components/LoginPage";
import { Sidebar } from "./components/Sidebar";
import { buildWeeklyReviewGate } from "./lib/weeklyReview";
import { AccountDashboardPage } from "./pages/AccountDashboardPage";
import { CalmPage } from "./pages/CalmPage";
import { ChartPage } from "./pages/ChartPage";
import { JournalPage } from "./pages/JournalPage";
import { useAuthStore } from "./store/authStore";
import { useNavigationStore } from "./store/navigationStore";

const WeeklyJournalPage = lazy(() =>
  import("./pages/WeeklyJournalPage").then((module) => ({ default: module.WeeklyJournalPage })),
);

export function App() {
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);
  const isInitializing = useAuthStore((s) => s.isInitializing);
  const setTokens = useAuthStore((s) => s.setTokens);
  const clearAuth = useAuthStore((s) => s.clearAuth);

  // Restore session from stored refresh token on page load
  useEffect(() => {
    const stored = getStoredRefreshToken();
    if (!stored) {
      clearAuth();
      return;
    }
    refreshAccessToken(stored)
      .then((data) => setTokens(data.access_token, data.username))
      .catch(() => {
        clearStoredRefreshToken();
        clearAuth();
      });
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  if (isInitializing) {
    return (
      <div className="grid h-dvh place-items-center bg-ink-950 text-sm text-slate-500">
        Loading…
      </div>
    );
  }

  if (!isAuthenticated) {
    return <LoginPage />;
  }

  return <AppShell />;
}
function AppShell() {
  const activePage = useNavigationStore((s) => s.activePage);
  const setPage = useNavigationStore((s) => s.setPage);
  const newsData = useNewsData();
  const { data: journal } = useQuery({
    queryKey: JOURNAL_TRADE_QUERY_KEY,
    queryFn: ({ signal }) => fetchJournalTrades(signal),
    refetchInterval: 60_000,
    staleTime: 15_000,
  });
  const weeklyReviewGate = buildWeeklyReviewGate(journal?.trades ?? []);

  useEffect(() => {
    if (weeklyReviewGate.active && activePage !== "journal" && activePage !== "calm" && activePage !== "weekly-journal") {
      setPage("journal");
    }
  }, [activePage, setPage, weeklyReviewGate.active]);

  const reflectionPage = activePage === "calm" || activePage === "weekly-journal";
  const renderedPage = weeklyReviewGate.active && !reflectionPage ? "journal" : activePage;

  return (
    <div className="flex h-dvh flex-col overflow-hidden">
      <AppHotkeys activePage={renderedPage} reviewLocked={weeklyReviewGate.active} />
      <CalmResetMonitor />
      {newsData?.active_blackout && <BlackoutBanner event={newsData.active_blackout} />}
      <div className="relative flex flex-1 min-h-0 overflow-hidden">
        <Sidebar reviewLocked={weeklyReviewGate.active} />
        <div className="flex-1 min-w-0">
          {renderedPage === "chart" && <ChartPage newsData={newsData} />}
          {renderedPage === "dashboard" && <AccountDashboardPage />}
          {renderedPage === "journal" && <JournalPage weeklyReviewGate={weeklyReviewGate} />}
          {renderedPage === "weekly-journal" && (
            <Suspense fallback={<div className="grid h-full place-items-center bg-ink-950 text-sm text-slate-500">Loading journal editor…</div>}>
              <WeeklyJournalPage />
            </Suspense>
          )}
          {renderedPage === "calm" && <CalmPage />}
        </div>
      </div>
    </div>
  );
}
