import React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi, beforeEach } from "vitest";
import BusinessScreen from "./BusinessScreen.jsx";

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

beforeEach(() => {
  vi.unstubAllGlobals();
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