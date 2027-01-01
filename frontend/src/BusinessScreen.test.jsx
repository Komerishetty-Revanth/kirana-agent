import React from "react";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi, beforeEach } from "vitest";
import BusinessScreen from "./BusinessScreen.jsx";
import { forgetRole } from "./OwnerOnly.jsx";

// Route value: data (returned as-is) or a function(body) returning data.
function mockApi(routes) {
  const fetchMock = vi.fn(async (url, options = {}) => {
    const key = `${options.method || "GET"} ${url.replace(/^https?:\/\/[^/]+/, "")}`;
    if (!(key in routes)) throw new Error(`Unmocked request: ${key}`);
    const body = options.body ? JSON.parse(options.body) : undefined;
    const value = typeof routes[key] === "function" ? await routes[key](body) : routes[key];
    return { ok: true, status: 200, json: async () => value };
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

// The owner sees the void and backup controls. The staff test gives its own role.
const AS_OWNER = { "GET /api/auth/role": { id: 1, username: "owner", role: "owner" } };

// Lets the pending role lookup finish before the screen is checked.
const settle = () => act(() => new Promise((resolve) => setTimeout(resolve, 20)));

beforeEach(() => {
  vi.unstubAllGlobals();
  forgetRole();
});

describe("Sales screen", () => {
  it("lists Khata customers with what they owe in rupees", async () => {
    mockApi({
      "GET /api/customers": [{ id: 1, name: "Ramesh", phone: null, balance_paise: 7000 }],
    });
    render(<BusinessScreen lang="en" />);
    await userEvent.click(screen.getByRole("button", { name: "Khata" }));
    expect(await screen.findByRole("button", { name: "Ramesh" })).toBeInTheDocument();
    expect(screen.getByText("Owes Rs 70.00")).toBeInTheDocument();
  });

  it("proposes a bill, then saves it only after Confirm", async () => {
    const fetchMock = mockApi({
      "GET /api/products": [{ id: 1, name: "milk", unit: "packet" }],
      "GET /api/customers": [],
      "POST /api/bills": {
        status: "awaiting_confirmation",
        action: { id: 5, preview: "Bill: 2 packet milk = Rs 50.00. Total Rs 50.00. Paid by cash." },
      },
      "POST /api/business/actions/5/confirm": { action: { id: 5 }, result: { sale_id: 1 } },
    });
    render(<BusinessScreen lang="en" />);

    await userEvent.selectOptions(await screen.findByLabelText("Product"), "milk");
    await userEvent.type(screen.getByLabelText("Quantity"), "2");
    await userEvent.click(screen.getByRole("button", { name: "+ Add item" }));
    await userEvent.click(screen.getByRole("button", { name: "Review bill" }));

    expect(await screen.findByText(/Total Rs 50.00/)).toBeInTheDocument();
    const billCalls = fetchMock.mock.calls.filter(([url]) => url.endsWith("/api/bills"));
    expect(billCalls).toHaveLength(1);
    const confirmCalls = fetchMock.mock.calls.filter(([url]) => url.endsWith("/confirm"));
    expect(confirmCalls).toHaveLength(0);

    await userEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(screen.getByText("Saved.")).toBeInTheDocument());
    expect(fetchMock.mock.calls.filter(([url]) => url.endsWith("/confirm"))).toHaveLength(1);
  });
});
describe("Alerts tab count", () => {
  it("shows how many alerts need attention on the Alerts tab", async () => {
    mockApi({
      "GET /api/alerts": { counts: { low_stock: 2, expiring: 1, supplier_dues: 0, khata: 0 } },
    });
    render(<BusinessScreen lang="en" />);
    expect(await screen.findByRole("button", { name: /\(3\)/ })).toBeInTheDocument();
  });
});
describe("Void a sale", () => {
  it("proposes a void from Reports and reverses only after Confirm", async () => {
    const fetchMock = mockApi({
      ...AS_OWNER,
      "GET /api/sales/summary": { bills: 1, total_paise: 5000, by_mode_paise: { cash: 5000, upi: 0, credit: 0 }, outstanding_credit_paise: 0, discount_paise: 0 },
      "GET /api/reports/profit": { gross_profit_paise: 0, estimated: false },
      "GET /api/reports/top-products": [],
      "GET /api/reports/slow-moving": [],
      "GET /api/expiry/soon?days=7": [],
      "GET /api/sales?limit=20": [{
        id: 9, created_at: "2026-12-30 10:00:00", customer_name: null, total_paise: 5000,
        payment_mode: "cash", items: [{ product: "milk", qty: 2 }], voided_at: null,
      }],
      "POST /api/sales/9/void": { status: "awaiting_confirmation", action: { id: 12, preview: "Void sale #9: 2 milk. Stock goes back." } },
      "POST /api/business/actions/12/confirm": { action: { id: 12 }, result: { sale_id: 9, voided: true } },
    });
    render(<BusinessScreen lang="en" />);
    await userEvent.click(screen.getByRole("button", { name: "Reports" }));
    await userEvent.click(await screen.findByRole("button", { name: "Void sale" }));
    expect(await screen.findByText(/Void sale #9/)).toBeInTheDocument();
    expect(fetchMock.mock.calls.filter(([url]) => url.endsWith("/confirm"))).toHaveLength(0);

    await userEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(screen.getByText("Saved.")).toBeInTheDocument());
    expect(fetchMock.mock.calls.filter(([url]) => url.endsWith("/confirm"))).toHaveLength(1);
  });
});

describe("Khata statement after a void", () => {
  it("marks a voided credit line and shows no running balance for it", async () => {
    mockApi({
      "GET /api/alerts": { counts: {} },
      "GET /api/customers": [{ id: 4, name: "Ravi", phone: null, balance_paise: 0 }],
      "GET /api/customers/4/statement": {
        customer: { id: 4, name: "Ravi" },
        balance_paise: 0,
        entries: [
          { id: 1, kind: "credit", amount_paise: 3000, sale_id: 9, note: "Bill on credit", voided: 1, running_balance_paise: 3000 },
        ],
      },
    });
    render(<BusinessScreen lang="en" />);
    await userEvent.click(screen.getByRole("button", { name: "Khata" }));
    await userEvent.click(await screen.findByRole("button", { name: "Ravi" }));
    expect(await screen.findByText(/VOID/)).toBeInTheDocument();
    expect(screen.getByText("—")).toBeInTheDocument();
  });
});

describe("Undo a Khata payment", () => {
  it("proposes the undo and changes the statement only after Confirm", async () => {
    const fetchMock = mockApi({
      ...AS_OWNER,
      "GET /api/alerts": { counts: {} },
      "GET /api/customers": [{ id: 4, name: "Ravi", phone: null, balance_paise: 3000 }],
      "GET /api/customers/4/statement": {
        customer: { id: 4, name: "Ravi" },
        balance_paise: 3000,
        entries: [
          { id: 1, kind: "credit", amount_paise: 5000, sale_id: 9, note: "Bill on credit", voided: 0, running_balance_paise: 5000 },
          { id: 2, kind: "payment", amount_paise: 2000, sale_id: null, note: null, voided: 0, running_balance_paise: 3000 },
        ],
      },
      "POST /api/khata/entries/2/void": { status: "awaiting_confirmation", action: { id: 21, preview: "Void Khata payment #2 from Ravi: Rs 20.00." } },
      "POST /api/business/actions/21/confirm": { action: { id: 21 }, result: { entry_id: 2, owed_paise: 5000 } },
    });
    render(<BusinessScreen lang="en" />);
    await userEvent.click(screen.getByRole("button", { name: "Khata" }));
    await userEvent.click(await screen.findByRole("button", { name: "Ravi" }));
    await userEvent.click(await screen.findByRole("button", { name: "Undo payment" }));
    expect(await screen.findByText(/Void Khata payment #2/)).toBeInTheDocument();
    expect(fetchMock.mock.calls.filter(([url]) => url.endsWith("/confirm"))).toHaveLength(0);
    await userEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(screen.getByText("Saved.")).toBeInTheDocument());
    expect(fetchMock.mock.calls.filter(([url]) => url.endsWith("/confirm"))).toHaveLength(1);
  });
});

describe("Void a stock-in purchase", () => {
  it("proposes a void from Stock in and reverses only after Confirm", async () => {
    const fetchMock = mockApi({
      ...AS_OWNER,
      "GET /api/alerts": { counts: {} },
      "GET /api/products": [],
      "GET /api/customers": [],
      "GET /api/purchases/recent?limit=10": [{
        id: 5, supplier: "Wholesale", lines: [{ product: "rice", qty: 10, unit: "kg" }],
        voided_at: null, created_at: "2026-12-31 10:00:00",
      }],
      "POST /api/purchases/5/void": { status: "awaiting_confirmation", action: { id: 31, preview: "Void purchase #5 from Wholesale: 10 kg rice." } },
      "POST /api/business/actions/31/confirm": { action: { id: 31 }, result: { purchase_id: 5, voided: true } },
    });
    render(<BusinessScreen lang="en" />);
    await userEvent.click(screen.getByRole("button", { name: "Stock in" }));
    await userEvent.click(await screen.findByRole("button", { name: "Void purchase" }));
    expect(await screen.findByText(/Void purchase #5/)).toBeInTheDocument();
    expect(fetchMock.mock.calls.filter(([url]) => url.endsWith("/confirm"))).toHaveLength(0);
    await userEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(screen.getByText("Saved.")).toBeInTheDocument());
    expect(fetchMock.mock.calls.filter(([url]) => url.endsWith("/confirm"))).toHaveLength(1);
  });
});

describe("Owner-only controls on the sales screen", () => {
  it("hides the void and backup controls from staff", async () => {
    mockApi({
      "GET /api/alerts": { counts: {} },
      "GET /api/auth/role": { id: 2, username: "helper", role: "staff" },
      "GET /api/products": [],
      "GET /api/customers": [],
      "GET /api/purchases/recent?limit=10": [{
        id: 5, supplier: "Wholesale", lines: [{ product: "rice", qty: 10, unit: "kg" }],
        voided_at: null, created_at: "2026-12-31 10:00:00",
      }],
      "GET /api/prices": [],
      "GET /api/aliases": [],
      "GET /api/unit-conversions": [],
    });
    render(<BusinessScreen lang="en" />);
    await userEvent.click(screen.getByRole("button", { name: "Stock in" }));
    expect(await screen.findByText(/#5 · Wholesale/)).toBeInTheDocument();
    await settle();
    expect(screen.queryByRole("button", { name: "Void purchase" })).toBeNull();

    await userEvent.click(screen.getByRole("button", { name: "Prices" }));
    await settle();
    expect(screen.queryByRole("button", { name: "Download backup" })).toBeNull();
  });

  it("shows the backup button to the owner", async () => {
    mockApi({
      "GET /api/alerts": { counts: {} },
      ...AS_OWNER,
      "GET /api/products": [],
      "GET /api/prices": [],
      "GET /api/aliases": [],
      "GET /api/unit-conversions": [],
    });
    render(<BusinessScreen lang="en" />);
    await userEvent.click(screen.getByRole("button", { name: "Prices" }));
    expect(await screen.findByRole("button", { name: "Download backup" })).toBeInTheDocument();
  });
});