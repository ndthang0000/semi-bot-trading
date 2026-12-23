// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { fetchNonRetiredAccountLabels } from "../../api/accounts";
import { previewQuickOrder } from "../../api/quickOrder";
import { useQuickOrderStore } from "../../store/quickOrderStore";
import { QuickOrderOverlay } from "./QuickOrderOverlay";

vi.mock("../../api/accounts", () => ({ fetchNonRetiredAccountLabels: vi.fn() }));
vi.mock("../../api/quickOrder", () => ({ createQuickOrder: vi.fn(), previewQuickOrder: vi.fn() }));

(globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

it("allows dragging all Limit levels when the initial preview cannot load ATR", async () => {
  vi.mocked(fetchNonRetiredAccountLabels).mockResolvedValue(["FTMO 10K"]);
  vi.mocked(previewQuickOrder).mockRejectedValue(new Error("Buy Limit must be below the quote"));
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  const client = new QueryClient();

  try {
    await act(async () => {
      useQuickOrderStore.getState().setOpen(true);
      root.render(
        <QueryClientProvider client={client}>
          <QuickOrderOverlay symbol="XAUUSD" chartPrice={3000} plotWidth={500}
            priceToY={(price) => 3100 - price} clientYToPrice={(y) => 3100 - y} />
        </QueryClientProvider>,
      );
    });
    expect(vi.mocked(previewQuickOrder)).toHaveBeenCalledTimes(1);
    for (const [level, y] of [["ENTRY", 105], ["SL", 115], ["TP", 85]] as const) {
      const line = host.querySelector(`[title^="Kéo để chỉnh ${level}"]`);
      expect(line).not.toBeNull();
      await act(async () => {
        line?.dispatchEvent(new MouseEvent("pointerdown", { bubbles: true }));
        window.dispatchEvent(new MouseEvent("pointermove", { clientY: y }));
        window.dispatchEvent(new MouseEvent("pointerup"));
      });
    }
    const review = Array.from(host.querySelectorAll("button")).find((button) => button.textContent === "REVIEW ORDER");
    expect(review?.disabled).toBe(false);
    await act(async () => review?.click());
    expect(previewQuickOrder).toHaveBeenLastCalledWith(expect.objectContaining({
      order_type: "limit", entry_price: 2995, stop_loss: 2985, risk_reward: 2,
    }));
  } finally {
    await act(async () => root.unmount());
    useQuickOrderStore.getState().setOpen(false);
    client.clear();
    host.remove();
  }
});
