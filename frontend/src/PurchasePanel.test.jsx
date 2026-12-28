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

describe("Stock in (supplier bills)", () => {
  it("adds a line by hand, proposes it, and saves only after Confirm", async () => {
    const fetchMock = mockApi({
      "GET /api/products": [{ id: 1, name: "rice", unit: "kg" }],
      "GET /api/customers": [],
      "POST /api/purchases": { status: "awaiting_confirmation",
        action: { id: 9, preview: "Receive stock: 50 kg rice at Rs 40.00 each." } },
      "POST /api/business/actions/9/confirm": { action: { id: 9 }, result: { received: 1 } },
    });
    render(<BusinessScreen lang="en" />);

    await userEvent.click(screen.getByRole("button", { name: "Stock in" }));
    await userEvent.click(screen.getByRole("button", { name: "+ Add item" }));
    await userEvent.type(screen.getByLabelText("Product 1"), "rice");
    await userEvent.type(screen.getByLabelText("Quantity 1"), "50");
    await userEvent.type(screen.getByLabelText("Cost per unit (optional) 1"), "40");
    await userEvent.click(screen.getByRole("button", { name: "Review stock in" }));

    expect(await screen.findByText(/Receive stock: 50 kg rice/)).toBeInTheDocument();
    const purchaseCall = fetchMock.mock.calls.find(([url]) => url.endsWith("/api/purchases"));
    expect(JSON.parse(purchaseCall[1].body).lines).toEqual([{ product: "rice", qty: 50, rate: 40 }]);
    expect(fetchMock.mock.calls.filter(([url]) => url.endsWith("/confirm"))).toHaveLength(0);

    await userEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(screen.getByText("Saved.")).toBeInTheDocument());
    expect(fetchMock.mock.calls.filter(([url]) => url.endsWith("/confirm"))).toHaveLength(1);
  });

  it("reads a bill photo into editable lines and flags the ones it could not read", async () => {
    mockApi({
      "GET /api/products": [{ id: 1, name: "milk", unit: "packet" }],
      "GET /api/customers": [],
      "POST /api/purchases/read": {
        text: "Milk 2 x 25 = 50",
        lines: [
          { raw: "Milk 2 x 25 = 50", product: "milk", qty: 2, rate: 25, selling_price: null,
            status: "ok", reasons: [] },
          { raw: "Tea ??", product: null, qty: null, rate: null, selling_price: null,
            status: "check", reasons: ["quantity, rate and amount do not agree"] },
        ],
        ok: 1, new_product: 0, check: 1,
      },
    });
    render(<BusinessScreen lang="en" />);
    await userEvent.click(screen.getByRole("button", { name: "Stock in" }));

    const photo = new File(["fake-image-bytes"], "bill.jpg", { type: "image/jpeg" });
    await userEvent.upload(screen.getByLabelText("Photo of supplier bill"), photo);

    expect(await screen.findByText("Read 2 lines. Check each one before you review.")).toBeInTheDocument();
    expect(screen.getByLabelText("Quantity 1")).toHaveValue("2");
    expect(screen.getByLabelText("Cost per unit (optional) 1")).toHaveValue("25");
    expect(screen.getByLabelText("Quantity 2")).toHaveValue("");
    expect(
      screen.getByText("Check this line (quantity, rate and amount do not agree)"),
    ).toBeInTheDocument();
  });

  it("refuses to review a line without a product name", async () => {
    const fetchMock = mockApi({
      "GET /api/products": [],
      "GET /api/customers": [],
    });
    render(<BusinessScreen lang="en" />);
    await userEvent.click(screen.getByRole("button", { name: "Stock in" }));
    await userEvent.click(screen.getByRole("button", { name: "+ Add item" }));
    await userEvent.type(screen.getByLabelText("Quantity 1"), "3");
    await userEvent.click(screen.getByRole("button", { name: "Review stock in" }));

    expect(await screen.findByText("Every line needs a product name. (1)")).toBeInTheDocument();
    expect(fetchMock.mock.calls.filter(([url]) => url.endsWith("/api/purchases"))).toHaveLength(0);
  });
});