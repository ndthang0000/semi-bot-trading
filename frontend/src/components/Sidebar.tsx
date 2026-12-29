import { useState } from "react";
import { BarChart2, BookHeart, BookOpen, LineChart, PanelLeftClose, PanelLeftOpen, Wind } from "lucide-react";
import { AppPage, useNavigationStore } from "../store/navigationStore";
import { remainingTime, useRecoveryClock, useRecoverySettings } from "./inspector/M15RecoveryPanel";

function RecoveryShortcut({ targets: allTargets, isError, disabled, onOpen }: {
  targets: { account: string; expires_at: string }[]; isError: boolean; disabled: boolean; onOpen: () => void;
}) {
  const now = useRecoveryClock();
  const targets = allTargets.filter(t => Date.parse(t.expires_at) > now);
  const expiry = targets.map(t => t.expires_at).sort().at(-1);
  const time = expiry ? remainingTime(expiry, now).replace(" remaining", "").replace(" ", "") : "—";
  const label = isError ? "M15 Recovery · Chưa xác minh trạng thái"
    : expiry ? `M15 Recovery · ARMED · ${time} · ${targets.map(t => t.account).join(", ")}`
    : "M15 Recovery · Đã hết hạn";
  return <button type="button" aria-label={label} title={label} disabled={disabled} onClick={onOpen}
    className="relative h-9 w-9 shrink-0 rounded-md border border-amber-400/50 bg-amber-400/10 text-[11px] font-bold text-amber-300 transition hover:bg-amber-400/20">
    {expiry && !isError && <span aria-hidden="true" className="pointer-events-none absolute -inset-px rounded-md border border-amber-200 shadow-[0_0_12px_rgba(251,191,36,0.65)] motion-safe:animate-pulse motion-safe:[animation-duration:1.6s]" />}
    M15
  </button>;
}

interface NavItem {
  page: AppPage;
  icon: React.ReactNode;
  label: string;
}

const NAV_ITEMS: NavItem[] = [
  { page: "chart", icon: <LineChart size={18} />, label: "Chart" },
  { page: "dashboard", icon: <BarChart2 size={18} />, label: "Dashboard" },
  { page: "journal", icon: <BookOpen size={18} />, label: "Journal" },
  { page: "weekly-journal", icon: <BookHeart size={18} />, label: "Weekly Journal" },
  { page: "calm", icon: <Wind size={18} />, label: "Calm" },
];

export function Sidebar({ reviewLocked = false }: { reviewLocked?: boolean }) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const activePage = useNavigationStore((s) => s.activePage);
  const setPage = useNavigationStore((s) => s.setPage);
  const reflectionPage = activePage === "calm" || activePage === "weekly-journal";
  const displayedActivePage = reviewLocked && !reflectionPage ? "journal" : activePage;
  const { data, isError } = useRecoverySettings();
  const armed = !!data?.armed;
  const menuColor = armed || isError
    ? "border-amber-400/35 bg-amber-400/10 text-amber-300 hover:bg-amber-400/15"
    : "border-blue-400/35 bg-ink-900/95 text-blue-300 hover:border-cyan-300/50 hover:text-cyan-200";

  return (
    <>
      {!mobileOpen ? (
        <button
          aria-label="Mở menu điều hướng"
          className={`fixed left-3 z-[60] grid h-10 w-10 place-items-center rounded-xl border ${menuColor} shadow-[0_8px_30px_rgba(0,0,0,0.45)] backdrop-blur transition md:hidden ${
            activePage === "chart"
              ? "bottom-[calc(4.5rem+env(safe-area-inset-bottom))]"
              : "bottom-[max(1rem,env(safe-area-inset-bottom))]"
          }`}
          title="Mở menu"
          type="button"
          onClick={() => setMobileOpen(true)}
        >
          <PanelLeftOpen size={19} />
        </button>
      ) : null}

      <aside
        className={[
          "absolute inset-y-0 left-0 z-[70] flex h-full w-16 flex-col items-center border-r border-ink-700 bg-ink-900/95 pt-3 shadow-2xl shadow-black/35 backdrop-blur transition-transform duration-200",
          activePage === "chart"
            ? "pb-[calc(4.75rem+env(safe-area-inset-bottom))]"
            : "pb-[max(1rem,env(safe-area-inset-bottom))]",
          mobileOpen ? "translate-x-0" : "-translate-x-full",
          "md:static md:z-auto md:w-12 md:translate-x-0 md:bg-ink-900 md:py-3 md:shadow-none md:backdrop-blur-none",
        ].join(" ")}
      >
        <img className="mb-4 h-8 w-8" src="/favicon.svg" alt="Semi Bot Trading" title="Semi Bot Trading" />

        <nav className="flex min-h-0 flex-1 flex-col items-center gap-1">
          {NAV_ITEMS.map(({ page, icon, label }) => {
            const isActive = displayedActivePage === page;
            const disabled = reviewLocked && page !== "journal" && page !== "weekly-journal" && page !== "calm";
            return (
              <button
                key={page}
                aria-label={label}
                title={disabled ? "Weekly review required" : label}
                disabled={disabled}
                onClick={() => {
                  if (!disabled) {
                    setPage(page);
                    setMobileOpen(false);
                  }
                }}
                className={[
                  "group relative flex h-9 w-9 items-center justify-center rounded-md transition-colors",
                  disabled ? "cursor-not-allowed opacity-35" : "",
                  isActive
                    ? "bg-blue-600/20 text-blue-400"
                    : "text-slate-500 hover:bg-ink-700 hover:text-slate-300",
                ].join(" ")}
              >
                {icon}
                {/* Tooltip */}
                <span className="pointer-events-none absolute left-full ml-2 whitespace-nowrap rounded bg-ink-700 px-2 py-1 text-xs text-slate-200 opacity-0 shadow-lg transition-opacity group-hover:opacity-100">
                  {label}
                </span>
              </button>
            );
          })}
          {(armed || isError) && <RecoveryShortcut
            targets={data?.targets ?? []} isError={isError}
            disabled={reviewLocked || window.location.pathname === "/replay-chart" || new URLSearchParams(window.location.search).get("practice") === "1"}
            onOpen={() => {
              useNavigationStore.setState({ activePage: "chart", recoveryRequested: true });
              setMobileOpen(false);
            }}
          />}
        </nav>

        <button
          aria-label="Đóng menu điều hướng"
          className={`grid h-12 w-12 flex-shrink-0 place-items-center rounded-xl border ${menuColor} shadow-[0_8px_24px_rgba(0,0,0,0.4)] transition md:hidden`}
          title="Đóng menu"
          type="button"
          onClick={() => setMobileOpen(false)}
        >
          <PanelLeftClose size={24} />
        </button>
      </aside>
    </>
  );
}
