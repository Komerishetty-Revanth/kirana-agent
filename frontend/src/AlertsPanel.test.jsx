import React from "react";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi, beforeEach } from "vitest";
import AlertsPanel from "./AlertsPanel.jsx";

const EMPTY = {
  day: "2026-12-28",
  has_alerts: false,
  counts: { low_stock: 0, expiring: 0, supplier_dues: 0, khata: 0 },
  low_stock: [],
  expiring: [],
  supplier_dues: [],
  khata: [],
  today: { bills: 0, total_paise: 0, outstanding_credit_paise: 0 },
};

// The alerts tab also loads the morning summary, so each URL gets its own body.
const SUMMARY_STUB = {
  kind: "morning",
  day: "2026-12-28",
  yesterday: { bills: 0, total_paise: 0, discount_paise: 0, by_mode_paise: { cash: 0, upi: 0, credit: 0 }, outstanding_credit_paise: 0 },
  attention: { counts: { low_stock: 0, expiring: 0, supplier_dues: 0, khata: 0 } },
};

// The alerts tab also loads reminders, which start empty in these tests.
const REMINDERS_STUB = { day: "2026-12-28", reminders: [] };

function bodyFor(url, payload) {
  const path = String(url);
  if (path.includes("/api/summaries/")) return SUMMARY_STUB;
  if (path.includes("/api/reminders")) return REMINDERS_STUB;
  return payload;
}

function mockAlerts(payload) {
  const fetchMock = vi.fn(async (url) => ({
    ok: true,
    status: 200,
    json: async () => bodyFor(url, payload),
  }));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

beforeEach(() => {
  vi.unstubAllGlobals();
});

describe("Alerts panel", () => {
  it("shows the no-alert message when nothing needs attention", async () => {
    const fetchMock = mockAlerts(EMPTY);
    render(<AlertsPanel lang="en" day="2026-12-28" />);
    expect(await screen.findByText("Nothing needs attention right now.")).toBeTruthy();
    expect(fetchMock.mock.calls.some((call) => String(call[0]).includes("/api/alerts?day=2026-12-28"))).toBe(true);
  });

  it("lists low stock, supplier dues and Khata balances with rupee amounts", async () => {
    mockAlerts({
      ...EMPTY,
      has_alerts: true,
      counts: { low_stock: 1, expiring: 0, supplier_dues: 1, khata: 1 },
      low_stock: [{ product: "milk", unit: "packet", quantity: 2, reorder_level: 5, status: "low" }],
      supplier_dues: [{ distributor_id: 1, name: "Fresh Dairy", due_paise: 48000, items_without_cost: 1 }],
      khata: [{ customer_id: 3, name: "Ramesh", balance_paise: 7000 }],
      today: { bills: 2, total_paise: 12500, outstanding_credit_paise: 7000 },
    });
    render(<AlertsPanel lang="en" />);
    expect(await screen.findByText("milk · 2 packet (reorder at 5)")).toBeTruthy();
    expect(screen.getByText("Fresh Dairy: Rs 480.00")).toBeTruthy();
    expect(screen.getByText("Some items have no cost price, so this is understated.")).toBeTruthy();
    expect(screen.getByText("Ramesh: Rs 70.00")).toBeTruthy();
    expect(screen.getByText("Bills: 2 · Total: Rs 125.00")).toBeTruthy();
    expect(screen.getByText("Low stock (1)")).toBeTruthy();
  });

  it("shows a readable error when the alerts cannot be loaded", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => {
      throw new TypeError("network down");
    }));
    render(<AlertsPanel lang="en" />);
    expect((await screen.findAllByRole("alert")).length).toBeGreaterThan(0);
  });
});