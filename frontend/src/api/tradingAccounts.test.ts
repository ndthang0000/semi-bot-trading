import { expect, it, vi } from "vitest";
import { authFetch } from "./auth";
import { fetchAccountLabels, fetchTradingAccountLabels } from "./accounts";
import { fetchLineAccounts } from "./lineReaction";

vi.mock("./auth", () => ({ authFetch: vi.fn() }));

it("uses Dashboard archive for all trading selectors while preserving journal history", async () => {
  const personal = { label: "Exness Personal", dashboard_archived: true };
  const accounts = [
    personal, { label: "Demo" },
    { label: "FTMO 10K", dashboard_archived: true, execution: { worker_status: "online" } },
    { label: "Old", execution: { worker_status: "retired" } },
  ];
  vi.mocked(authFetch).mockImplementation(async () => Response.json({ accounts }));
  for (const expected of [["Demo"], ["Demo", "Exness Personal"]]) {
    expect(await fetchTradingAccountLabels()).toEqual(expected);
    expect((await fetchLineAccounts()).map(a => a.label).sort()).toEqual(expected);
    expect(await fetchAccountLabels()).toHaveLength(4);
    personal.dashboard_archived = false;
  }
});
