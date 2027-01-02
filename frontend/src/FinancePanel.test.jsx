import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import FinancePanel from "./FinancePanel.jsx";

const SALE = { id: 7, customer_name: "Ravi", total_paise: 5000, voided_at: null };
const EXPENSE_ACTION = { id: 41, kind: "expense", preview: "Expense on 2027-01-02: Rent Rs 8000.00." };
const REMINDER = {
  customer_id: 3,
  name: "Ravi",
  phone: "9876543210",
  balance_paise: 5000,
  days_waiting: 9,
  waiting_since: "first credit",
  message: "Hello Ravi, this is a reminder from the shop. Your Khata balance is Rs 50.00.",
  whatsapp_url: "https://wa.me/919876543210?text=Hello",
};

function reply(body, status = 200) {
  return { ok: status < 400, status, json: async () => body, text: async () => String(body) };
}

// Routes by method and path. Anything not listed fails the test loudly.
function mockApi(routes) {
  const fetchMock = vi.fn(async (url, init = {}) => {
    const path = String(url).replace(/^https?:\/\/[^/]+/, "");
    const key = `${init.method || "GET"} ${path}`;
    if (!(key in routes)) throw new Error(`Unmocked request: ${key}`);
    const { status = 200, body } = routes[key];
    return reply(body, status);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

const BASE_ROUTES = {
  "GET /api/sales?limit=10": { body: [SALE] },
  "GET /api/expenses": { body: { day: "2027-01-02", total_paise: 0, expenses: [] } },
  "GET /api/khata/reminders?min_days=0&lang=en": { body: [REMINDER] },
};

describe("FinancePanel", () => {
  it("opens a receipt as plain text", async () => {
    const receipt = "BILL #7\nTotal: Rs 50.00\n";
    mockApi({
      ...BASE_ROUTES,
      "GET /api/sales/7/receipt": { body: receipt },
    });
    render(<FinancePanel lang="en" />);
    fireEvent.click(await screen.findByRole("button", { name: "Receipt" }));
    expect(await screen.findByText((text) => text.includes("Total: Rs 50.00"))).toBeInTheDocument();
  });

  it("does not save an expense until it is confirmed", async () => {
    const fetchMock = mockApi({
      ...BASE_ROUTES,
      "POST /api/expenses": { status: 200, body: { status: "awaiting_confirmation", action: EXPENSE_ACTION } },
      "POST /api/expenses/actions/41/confirm": { body: { result: { expense_id: 1 } } },
    });
    render(<FinancePanel lang="en" />);
    await screen.findByText("No expenses for this day.");

    fireEvent.change(screen.getByLabelText("What for"), { target: { value: "Rent" } });
    fireEvent.change(screen.getByLabelText("Amount (Rs)"), { target: { value: "8000" } });
    fireEvent.click(screen.getByRole("button", { name: "Add expense" }));

    expect(await screen.findByText(EXPENSE_ACTION.preview)).toBeInTheDocument();
    const calls = fetchMock.mock.calls.map(([url, init]) => `${init?.method || "GET"} ${url}`);
    expect(calls.some((c) => c.includes("/api/expenses/actions/41/confirm"))).toBe(false);

    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    expect(await screen.findByText("Expense saved.")).toBeInTheDocument();
    const confirmed = fetchMock.mock.calls.some(([url, init]) =>
      init?.method === "POST" && String(url).endsWith("/api/expenses/actions/41/confirm"));
    expect(confirmed).toBe(true);
  });

  it("shows a WhatsApp link that opens in a new tab", async () => {
    mockApi(BASE_ROUTES);
    render(<FinancePanel lang="en" />);
    const link = await screen.findByRole("link", { name: "Open in WhatsApp" });
    expect(link).toHaveAttribute("href", REMINDER.whatsapp_url);
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
  });

  it("says when a customer has no phone number, with no link", async () => {
    mockApi({
      ...BASE_ROUTES,
      "GET /api/khata/reminders?min_days=0&lang=en": {
        body: [{ ...REMINDER, phone: null, whatsapp_url: null }],
      },
    });
    render(<FinancePanel lang="en" />);
    expect(await screen.findByText("No phone number saved for this customer.")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Open in WhatsApp" })).toBeNull();
  });

  it("asks for a new list when the minimum days changes", async () => {
    const fetchMock = mockApi({
      ...BASE_ROUTES,
      "GET /api/khata/reminders?min_days=7&lang=en": { body: [] },
    });
    render(<FinancePanel lang="en" />);
    await screen.findByRole("link", { name: "Open in WhatsApp" });
    fireEvent.change(screen.getByLabelText("Show those waiting at least (days)"), { target: { value: "7" } });
    await waitFor(() => expect(screen.getByText("No one owes money right now.")).toBeInTheDocument());
    expect(fetchMock.mock.calls.some(([url]) => String(url).includes("min_days=7"))).toBe(true);
  });

  it("refuses an expense with no name or amount before asking the server", async () => {
    const fetchMock = mockApi(BASE_ROUTES);
    render(<FinancePanel lang="en" />);
    await screen.findByText("No expenses for this day.");
    fireEvent.click(screen.getByRole("button", { name: "Add expense" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Type what the expense was for and the amount.");
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === "POST")).toBe(false);
  });
});