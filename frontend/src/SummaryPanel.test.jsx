import React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi, beforeEach } from "vitest";
import SummaryPanel from "./summaryPanel.jsx";

const ATTENTION = {
  day: "2026-12-28",
  has_alerts: false,
  counts: { low_stock: 2, expiring: 1, supplier_dues: 0, khata: 3 },
  low_stock: [],
  expiring: [],
  supplier_dues: [],
  khata: [],
  today: { bills: 0, total_paise: 0, outstanding_credit_paise: 0 },
};

const DAY = (bills, total) => ({
  day: "x",
  bills,
  total_paise: total,
  discount_paise: 0,
  by_mode_paise: { cash: total, upi: 0, credit: 0 },
  outstanding_credit_paise: 0,
});

function mockSummaries(routes) {
  const fetchMock = vi.fn(async (url) => {
    const path = String(url).replace(/^https?:\/\/[^/]+/, "").split("?")[0];
    if (!(path in routes)) throw new Error(`Unmocked request: ${path}`);
    return { ok: true, status: 200, json: async () => routes[path] };
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

beforeEach(() => {
  vi.unstubAllGlobals();
});

describe("Summary panel", () => {
  it("shows yesterday's sales and the attention counts in the morning", async () => {
    const fetchMock = mockSummaries({
      "/api/summaries/morning": {
        kind: "morning",
        day: "2026-12-28",
        yesterday: { ...DAY(4, 12500), day: "2026-12-27" },
        attention: ATTENTION,
      },
    });
    render(<SummaryPanel lang="en" day="2026-12-28" />);
    expect(await screen.findByText("Bills: 4 · Total: Rs 125.00")).toBeTruthy();
    expect(screen.getByText("Low stock: 2 · Expiring stock: 1")).toBeTruthy();
    expect(String(fetchMock.mock.calls[0][0])).toContain("/api/summaries/morning?day=2026-12-28");
  });

  it("switches to the closing summary with profit and the estimate note", async () => {
    mockSummaries({
      "/api/summaries/morning": {
        kind: "morning",
        day: "2026-12-28",
        yesterday: DAY(0, 0),
        attention: ATTENTION,
      },
      "/api/summaries/closing": {
        kind: "closing",
        day: "2026-12-28",
        today: DAY(2, 5000),
        profit: {
          revenue_paise: 5000,
          cost_paise: 3000,
          gross_profit_paise: 2000,
          lines_without_cost: 1,
          estimated: true,
        },
        attention: ATTENTION,
      },
    });
    render(<SummaryPanel lang="en" day="2026-12-28" />);
    await screen.findByText("Bills: 0 · Total: Rs 0.00");
    await userEvent.click(screen.getByRole("button", { name: "Closing" }));

    expect(await screen.findByText("Rs 20.00")).toBeTruthy();
    expect(screen.getByText("Sales: Rs 50.00 · Cost: Rs 30.00")).toBeTruthy();
    expect(
      screen.getByText("Estimate: some sold items have no cost price, so this may be understated."),
    ).toBeTruthy();
  });

  it("shows a readable error when the summary cannot be loaded", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => {
      throw new TypeError("network down");
    }));
    render(<SummaryPanel lang="en" />);
    await waitFor(() => expect(screen.getByRole("alert")).toBeTruthy());
  });
});