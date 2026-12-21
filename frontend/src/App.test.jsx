import React from "react";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";

const DEFAULT_ROUTES = {
  "GET /api/stock": [],
  "GET /api/distributors": [],
  "GET /api/products": [],
  "GET /api/categories": [],
  "GET /api/orders": [],
  "GET /api/stock/history": [],
};

// Route value: data (returned as-is), a function(body) returning data, or fail(status, detail).
const fail = (status, detail) => ({ __fail: { status, detail } });

function mockApi(routes = {}) {
  const table = { ...DEFAULT_ROUTES, ...routes };
  const fetchMock = vi.fn(async (url, options = {}) => {
    const key = `${options.method || "GET"} ${url.replace(/^https?:\/\/[^/]+/, "")}`;
    if (!(key in table)) throw new Error(`Unmocked request: ${key}`);
    const body = options.body ? JSON.parse(options.body) : undefined;
    const value = typeof table[key] === "function" ? await table[key](body) : table[key];
    if (value?.__fail) {
      return { ok: false, status: value.__fail.status, json: async () => ({ detail: value.__fail.detail }) };
    }
    return { ok: true, status: 200, json: async () => value };
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

const callsTo = (fetchMock, key) =>
  fetchMock.mock.calls.filter(([url, options = {}]) =>
    `${options.method || "GET"} ${url.replace(/^https?:\/\/[^/]+/, "")}` === key);

const bodyOf = ([, options]) => JSON.parse(options.body);

const milkAction = (id = 7, qty = 5) => ({
  id,
  kind: "add",
  preview: `Add ${qty} milk`,
  payload: { items: [{ product: "milk", qty, unit: "packet" }], language: "en" },
});

function startShop(lang = "en") {
  localStorage.setItem("kirana-lang", lang);
  localStorage.setItem("kirana-onboarded", "1");
  localStorage.setItem("kirana-shop-name", "Lakshmi Stores");
}

async function typeAndSend(text) {
  await userEvent.type(screen.getByLabelText("Or type here"), text);
  await userEvent.click(screen.getByRole("button", { name: "Send" }));
}

beforeEach(() => {
  localStorage.clear();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  Object.defineProperty(window, "SpeechRecognition", { configurable: true, value: undefined });
  Object.defineProperty(window, "webkitSpeechRecognition", { configurable: true, value: undefined });
  Object.defineProperty(window.navigator, "onLine", { configurable: true, value: true });
});

describe("first-time setup", () => {
  it("asks for the language first, then an optional shop name, then opens Home", async () => {
    mockApi();
    render(<App />);
    await userEvent.click(screen.getByRole("button", { name: "English" }));
    await userEvent.type(screen.getByPlaceholderText("e.g. Lakshmi General Store"), "Lakshmi Stores");
    await userEvent.click(screen.getByRole("button", { name: "Start" }));

    expect(await screen.findByRole("button", { name: "Tap and speak" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Lakshmi Stores" })).toBeInTheDocument();
    expect(localStorage.getItem("kirana-onboarded")).toBe("1");
  });

  it("shows the five store operations as big buttons on Home", async () => {
    startShop();
    mockApi();
    render(<App />);
    for (const name of ["Check stock", "Add stock", "Order", "Receive stock", "Record sale"]) {
      expect(screen.getByRole("button", { name })).toBeInTheDocument();
    }
  });
});

describe("voice and typed requests", () => {
  it("shows a confirmation card with a before and after bar, then saves only after Confirm", async () => {
    startShop();
    const fetchMock = mockApi({
      "GET /api/stock": [{ product: "milk", quantity: 20, reorder_level: 10, unit: "packet", status: "ok" }],
      "POST /api/voice": { status: "awaiting_confirmation", action: milkAction(7, 5) },
      "POST /api/actions/7/confirm": { action: { ...milkAction(7, 5), status: "confirmed" }, result: {} },
    });
    render(<App />);
    await typeAndSend("milk 5 packets add");

    expect(await screen.findByText("Is this correct?")).toBeInTheDocument();
    expect(screen.getByText("Add to stock")).toBeInTheDocument();
    expect(screen.getByLabelText("milk Now 20, After 25")).toBeInTheDocument();
    expect(bodyOf(callsTo(fetchMock, "POST /api/voice")[0])).toMatchObject({ language: "en" });
    expect(callsTo(fetchMock, "POST /api/actions/7/confirm")).toHaveLength(0);

    await userEvent.click(screen.getByRole("button", { name: "✔ Confirm" }));
    expect(await screen.findByText("Saved. Stock is updated.")).toBeInTheDocument();
    expect(callsTo(fetchMock, "POST /api/actions/7/confirm")).toHaveLength(1);
  });

  it("edits one product in a two-product change without touching the other", async () => {
    startShop();
    const twoItems = {
      id: 9,
      kind: "add",
      payload: {
        items: [
          { product: "milk", qty: 5, unit: "packet" },
          { product: "bread", qty: 2, unit: "packet" },
        ],
      },
    };
    const fetchMock = mockApi({
      "POST /api/voice": { status: "awaiting_confirmation", action: twoItems },
      "POST /api/actions/9/edit": (body) => ({
        ...twoItems,
        payload: { items: [twoItems.payload.items[0], { ...twoItems.payload.items[1], qty: body.qty }] },
      }),
    });
    render(<App />);
    await typeAndSend("milk 5 add and bread 2 add");
    await screen.findByText("Is this correct?");

    await userEvent.click(screen.getAllByRole("button", { name: "✎ Edit" })[1]);
    fireEvent.change(screen.getByRole("spinbutton", { name: "bread" }), { target: { value: "3" } });
    await userEvent.click(screen.getByRole("button", { name: "Save change" }));

    await waitFor(() => expect(callsTo(fetchMock, "POST /api/actions/9/edit")).toHaveLength(1));
    expect(bodyOf(callsTo(fetchMock, "POST /api/actions/9/edit")[0])).toEqual({ item_index: 1, qty: 3 });
  });

  it("cancels a pending change and reports that nothing changed", async () => {
    startShop();
    const fetchMock = mockApi({
      "POST /api/voice": { status: "awaiting_confirmation", action: milkAction(7) },
      "POST /api/actions/7/cancel": { ...milkAction(7), status: "cancelled" },
    });
    render(<App />);
    await typeAndSend("milk 5 add");
    await userEvent.click(await screen.findByRole("button", { name: "✖ Cancel" }));

    expect(await screen.findByText("Cancelled. Nothing changed.")).toBeInTheDocument();
    expect(screen.queryByText("Is this correct?")).not.toBeInTheDocument();
    expect(callsTo(fetchMock, "POST /api/actions/7/cancel")).toHaveLength(1);
    expect(callsTo(fetchMock, "POST /api/actions/7/confirm")).toHaveLength(0);
  });

  it("turns an unclear quantity into tap-able choices and resolves the answer", async () => {
    startShop();
    const fetchMock = mockApi({
      "POST /api/voice": (body) => body.text === "2 or 3 milk add"
        ? {
          status: "needs_verification",
          question: "Did you say 2 or 3 milk? Please say one number.",
          choices: [{ label: "2", value: 2 }, { label: "3", value: 3 }],
        }
        : { status: "awaiting_confirmation", action: milkAction(8, 3) },
    });
    render(<App />);
    await typeAndSend("2 or 3 milk add");

    expect(await screen.findByText("Did you say 2 or 3 milk? Please say one number.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "3" }));

    expect(await screen.findByText("Is this correct?")).toBeInTheDocument();
    const second = callsTo(fetchMock, "POST /api/voice")[1];
    expect(bodyOf(second).text).toBe("3 milk add");
  });

  it("treats a new request as new, not as an answer to an earlier unclear question", async () => {
    startShop();
    const fetchMock = mockApi({
      "POST /api/voice": (body) => body.text === "2 or 3 milk add"
        ? {
          status: "needs_verification",
          question: "Did you say 2 or 3 milk? Please say one number.",
          choices: [{ label: "2", value: 2 }, { label: "3", value: 3 }],
        }
        : { status: "awaiting_confirmation", action: milkAction(12, 4) },
    });
    render(<App />);
    await typeAndSend("2 or 3 milk add");
    await screen.findByText("Did you say 2 or 3 milk? Please say one number.");
    await typeAndSend("sugar 4 kg add");

    expect(await screen.findByText("Is this correct?")).toBeInTheDocument();
    expect(bodyOf(callsTo(fetchMock, "POST /api/voice")[1]).text).toBe("sugar 4 kg add");
  });

  it("keeps typed words while offline and sends them once when the connection returns", async () => {
    startShop();
    Object.defineProperty(window.navigator, "onLine", { configurable: true, value: false });
    const fetchMock = mockApi({
      "POST /api/voice": { status: "awaiting_confirmation", action: milkAction(4) },
    });
    render(<App />);
    await typeAndSend("milk 5 add");

    expect(await screen.findByText("Offline")).toBeInTheDocument();
    expect(JSON.parse(localStorage.getItem("kirana-offline-queue"))).toEqual([
      { text: "milk 5 add", language: "en" },
    ]);
    expect(callsTo(fetchMock, "POST /api/voice")).toHaveLength(0);

    Object.defineProperty(window.navigator, "onLine", { configurable: true, value: true });
    window.dispatchEvent(new Event("online"));

    expect(await screen.findByText("Is this correct?")).toBeInTheDocument();
    expect(callsTo(fetchMock, "POST /api/voice")).toHaveLength(1);
    expect(localStorage.getItem("kirana-offline-queue")).toBe("[]");
  });

  it("shows each product's status and bar for a stock check", async () => {
    startShop();
    mockApi({
      "POST /api/voice": {
        status: "answer",
        answers: [{ product: "curd", quantity: 2, unit: "packet", reorder_level: 6, status: "low" }],
      },
    });
    render(<App />);
    await userEvent.click(screen.getByRole("button", { name: "Check stock" }));

    expect(await screen.findByText("Stock now")).toBeInTheDocument();
    expect(screen.getByText("curd")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "curd: 2 packets" })).toBeInTheDocument();
    expect(screen.getByText("Low", { selector: ".status-chip" })).toBeInTheDocument();
  });

  it("reports a blocked microphone and never sends a request", async () => {
    startShop();
    class BlockedRecognition {
      start() { setTimeout(() => this.onerror?.({ error: "not-allowed" }), 0); }
    }
    Object.defineProperty(window, "SpeechRecognition", { configurable: true, value: BlockedRecognition });
    const fetchMock = mockApi();
    render(<App />);
    await userEvent.click(screen.getByRole("button", { name: "Tap and speak" }));

    expect(await screen.findByText("Microphone is blocked. Allow it for this site and try again.")).toBeInTheDocument();
    expect(callsTo(fetchMock, "POST /api/voice")).toHaveLength(0);
  });
});

describe("stock, orders and shop tabs", () => {
  it("lists low items on the Stock tab and adds stock only through a confirmation", async () => {
    startShop();
    const fetchMock = mockApi({
      "GET /api/stock": [
        { product: "curd", quantity: 2, reorder_level: 6, unit: "packet", status: "low" },
        { product: "milk", quantity: 20, reorder_level: 10, unit: "packet", status: "ok" },
      ],
      "POST /api/stock/adjust": { status: "awaiting_confirmation", action: { ...milkAction(21), payload: { items: [{ product: "curd", qty: 1, unit: "packet" }] } } },
    });
    render(<App />);
    await userEvent.click(screen.getByRole("button", { name: "Stock" }));

    expect(screen.getByText("Needs stock: 1")).toBeInTheDocument();
    await userEvent.click(screen.getAllByRole("button", { name: "+ Add" })[0]);

    expect(await screen.findByText("Is this correct?")).toBeInTheDocument();
    expect(bodyOf(callsTo(fetchMock, "POST /api/stock/adjust")[0])).toEqual({
      product: "curd", quantity: 1, direction: "add", language: "en",
    });
  });

  it("shows WhatsApp only for confirmed orders that have a phone number", async () => {
    startShop();
    mockApi({
      "GET /api/orders": [
        { id: 1, distributor_name: "Sri Lakshmi Traders", distributor_phone: "9100000001", status: "placed", items: [{ product: "milk", qty: 10, unit: "packet" }] },
        { id: 2, distributor_name: "No phone", distributor_phone: null, status: "placed", items: [{ product: "rice", qty: 5, unit: "kg" }] },
      ],
    });
    render(<App />);
    await userEvent.click(screen.getByRole("button", { name: "Orders" }));

    const links = await screen.findAllByRole("link", { name: "Send on WhatsApp" });
    expect(links).toHaveLength(1);
    expect(links[0]).toHaveAttribute("href", expect.stringContaining("https://wa.me/9100000001?text="));
  });

  it("saves a distributor only after review and confirmation", async () => {
    startShop();
    const fetchMock = mockApi({
      "POST /api/distributors": { id: 3 },
    });
    render(<App />);
    await userEvent.click(screen.getByRole("button", { name: "Shop" }));
    await userEvent.type(screen.getByLabelText("Distributor name"), "Sri Venkateswara");
    await userEvent.click(screen.getAllByRole("button", { name: "Review" })[0]);

    expect(screen.getByText("Save this distributor?")).toBeInTheDocument();
    expect(callsTo(fetchMock, "POST /api/distributors")).toHaveLength(0);

    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(callsTo(fetchMock, "POST /api/distributors")).toHaveLength(1));
    expect(bodyOf(callsTo(fetchMock, "POST /api/distributors")[0])).toEqual({ name: "Sri Venkateswara", phone: null });
  });

  it("switches the whole interface language from the Shop tab", async () => {
    startShop();
    mockApi();
    render(<App />);
    await userEvent.click(screen.getByRole("button", { name: "Shop" }));
    await userEvent.click(screen.getByRole("button", { name: "हिन्दी" }));
    expect(await screen.findByRole("heading", { name: "दुकान सेटिंग" })).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "होम" }));
    expect(screen.getByRole("button", { name: "बोलने के लिए दबाएँ" })).toBeInTheDocument();
  });

  it("reports a stock loading failure without calling it offline", async () => {
    startShop();
    mockApi({ "GET /api/stock": fail(500, "Stock database is busy") });
    render(<App />);

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Stock data could not load. Pull down or refresh to try again.",
    );
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });
});