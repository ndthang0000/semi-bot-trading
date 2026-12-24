// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { authFetch } from "../../api/auth";
import { M15RecoveryPanel } from "./M15RecoveryPanel";

vi.mock("../../api/auth", () => ({ authFetch: vi.fn() }));
(globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

it("arms both selected accounts with a single shared draft", async () => {
  const container = document.createElement("div");
  document.body.append(container);
  const root = createRoot(container);
  const client = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity } } });
  client.setQueryData(["m15-recovery-accounts"], [{label:"A"}, {label:"B"}]);
  const cases = Object.fromEntries(["long_buy","long_sell","short_buy","short_sell"].map(key =>
    [key, {enabled:false,entry_mode:"market",config:{trade_sessions:[],risk_reward:2}}]));
  client.setQueryData(["m15-recovery-settings"], {
    profile:{ cases,duration_minutes:240 }, armed:false, updated_at:null, attempts:[], sessions:[], targets:[], decisions:[],
  });
  try {
    await act(async () => root.render(<QueryClientProvider client={client}><M15RecoveryPanel/></QueryClientProvider>));
    const [a,b] = container.querySelectorAll<HTMLInputElement>('input[type="checkbox"]');
    const button = (name: string) => Array.from(container.querySelectorAll("button")).find(x=>x.textContent===name)!;
    await act(async () => button("BUY ONLY").click());
    expect(button("Arm (0)").disabled).toBe(true);
    expect(button("Lưu Draft").disabled).toBe(false);
    await act(async () => b.click());
    await act(async () => b.click());
    expect(container.querySelectorAll("input:checked")).toHaveLength(2);
    await act(async () => a.click());
    await act(async () => b.click());
    expect(container.querySelectorAll("button[aria-label^='Settings']")).toHaveLength(4);
    expect(container.querySelectorAll("input:checked")).toHaveLength(4);
    expect(container.textContent).not.toMatch(/Worker ·|Draft · chưa chạy|Thiếu|Chưa có nến/);
    expect(authFetch).not.toHaveBeenCalled();
    vi.mocked(authFetch).mockImplementationOnce(async (_,init) => {
      const {profile} = JSON.parse(String(init?.body));
      const row = {profile, armed:true, attempts:[], sessions:[], targets:[], decisions:[], updated_at:"now"};
      return new Response(JSON.stringify(row));
    });
    await act(async () => button("Arm (2)").click());
    expect(authFetch).toHaveBeenCalledTimes(1);
    const payload = JSON.parse(String(vi.mocked(authFetch).mock.calls[0][1]?.body));
    expect(payload).toMatchObject({action:"arm",updated_at:null,accounts:["A","B"],
      profile:{cases:{long_buy:{enabled:true},short_buy:{enabled:true},long_sell:{enabled:false}}}});
    await act(async () => root.render(null));
    client.setQueryData(["m15-recovery-settings"], {
      profile: payload.profile, armed:false, selected_accounts:["B"], targets:[],
      updated_at:"stopped", attempts:[], sessions:[], decisions:[],
    });
    await act(async () => root.render(<QueryClientProvider client={client}><M15RecoveryPanel/></QueryClientProvider>));
    const restored = container.querySelectorAll<HTMLInputElement>('input[type="checkbox"]');
    expect(restored[0].checked).toBe(false);
    expect(restored[1].checked).toBe(true);
    expect(button("Arm (1)").disabled).toBe(false);
    await act(async () => root.render(null));
    client.setQueryData(["m15-recovery-settings"], {
      profile: payload.profile, armed:false, selected_accounts:["B"], targets:[],
      updated_at:"stopped", sessions:[], decisions:[], attempts:[{
        account_label:"B", status:"cancelling", limit_deadline:"2026-12-24T22:15:00Z",
      }],
    });
    await act(async () => root.render(<QueryClientProvider client={client}><M15RecoveryPanel/></QueryClientProvider>));
    expect(button("Arm (1)").disabled).toBe(true);
    expect(container.textContent).toContain("2026-12-24 22:15:00 UTC");
    expect(container.querySelector('[role="alert"]')?.textContent).toContain("MT5");
    await act(async () => container.querySelectorAll<HTMLInputElement>('input[type="checkbox"]')[1].click());
    expect(button("Arm (0)").disabled).toBe(true);
    expect(authFetch).toHaveBeenCalledTimes(1);
  } finally {
    await act(async () => root.unmount());
    container.remove();
    client.clear();
  }
});
