// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it } from "vitest";
import { Sidebar } from "./Sidebar";
import { useNavigationStore } from "../store/navigationStore";

(globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

it("marks both mobile controls while armed and opens the recovery inspector", async () => {
  const el = document.createElement("div");
  const root = createRoot(el);
  const client = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity } } });
  const key = ["m15-recovery-settings"];
  const initial = useNavigationStore.getState();
  client.setQueryData(key, { armed: true, targets: [{ account: "Demo", expires_at: new Date(Date.now()+3600000).toISOString() }] });
  const button = (title: string) => el.querySelector<HTMLButtonElement>(`button[title="${title}"]`)!;
  try {
    await act(async () => root.render(<QueryClientProvider client={client}><Sidebar /></QueryClientProvider>));
    expect(button("Mở menu").classList.contains("bg-amber-400/10")).toBe(true);
    await act(async () => button("Mở menu").click());
    expect(button("Đóng menu").classList.contains("bg-amber-400/10")).toBe(true);
    const shortcut = el.querySelector<HTMLButtonElement>('button[aria-label^="M15 Recovery"]')!;
    expect(shortcut.textContent).toBe("M15");
    expect(shortcut.previousElementSibling?.getAttribute("aria-label")).toBe("Calm");
    expect(shortcut.classList.contains("mt-auto")).toBe(false);
    expect(shortcut.querySelector("span")?.className).toContain("motion-safe:animate-pulse");
    expect(shortcut.querySelector("span")?.className).toContain("motion-safe:[animation-duration:1.6s]");
    await act(async () => shortcut.click());
    expect(useNavigationStore.getState().recoveryRequested).toBe(true);
    await act(async () => {
      client.setQueryData(key, { armed: false, targets: [] });
      await new Promise(resolve => setTimeout(resolve, 10));
    });
    expect(button("Mở menu").className).not.toContain("bg-amber-400");
    expect(el.textContent).not.toContain("M15");
  } finally {
    await act(async () => root.unmount());
    useNavigationStore.setState(initial);
    client.clear();
  }
});
