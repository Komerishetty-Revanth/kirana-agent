import React from "react";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";

beforeEach(() => {
  localStorage.clear();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  Object.defineProperty(window, "SpeechRecognition", { configurable: true, value: undefined });
  Object.defineProperty(window, "webkitSpeechRecognition", { configurable: true, value: undefined });
  Object.defineProperty(window.navigator, "onLine", { configurable: true, value: true });
});

describe("Kirana Voice Stock", () => {
  it("shows language selection and selects English", async () => {
    vi.stubGlobal("fetch", vi.fn(async (url) => ({
      ok: true,
      json: async () => url.includes("/api/stock") ? [] :
        url.includes("/api/distributors") ? [] :
        url.includes("/api/products") ? [] : [],
    })));
    render(<App />);
    await userEvent.click(screen.getByRole("button", { name: "English" }));
    expect(screen.getByRole("heading", { name: "Kirana Voice Stock" })).toBeInTheDocument();
  });

  it("switches the main interface language", async () => {
    localStorage.setItem("kirana-lang", "en");
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, json: async () => [] })));
    render(<App />);
    fireEvent.change(screen.getByLabelText("Language"), { target: { value: "hi" } });
    expect(await screen.findByRole("heading", { name: "किराना स्टॉक" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "🎤 बोलने के लिए दबाएँ" })).toBeInTheDocument();
  });

  it.each([
    ["en", "Tell me what you need…", "Send", "✔ Confirm",
      "Add milk: 5 packets to stock? Review it, then choose Confirm, Edit, or Cancel."],
    ["hi", "बताएं, आपको क्या करना है…", "भेजें", "✔ पुष्टि",
      "क्या दूध: 5 पैकेट स्टॉक में जोड़ दूँ? देख लें, फिर पुष्टि, बदलाव या रद्द करें चुनें।"],
    ["te", "మీకు ఏమి కావాలో చెప్పండి…", "పంపండి", "✔ నిర్ధారించండి",
      "పాలు: 5 ప్యాకెట్లు స్టాక్‌లో చేర్చనా? చూసి, నిర్ధారించండి, మార్చండి లేదా రద్దు చేయండి."],
  ])("previews and confirms an add request in %s", async (language, placeholder, sendLabel, confirmLabel, preview) => {
    localStorage.setItem("kirana-lang", language);
    const fetchMock = vi.fn(async (url, options) => {
      if (url.endsWith("/api/voice") && options?.method === "POST") {
        return { ok: true, json: async () => ({
          status: "awaiting_confirmation",
          action: {
            id: 91, kind: "add", preview: "Add 5 packet milk",
            payload: { items: [{ product: "milk", qty: 5, unit: "packet" }] },
          },
        }) };
      }
      return { ok: true, json: async () => [] };
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<App />);

    await userEvent.type(screen.getByPlaceholderText(placeholder), "milk add");
    await userEvent.click(screen.getByRole("button", { name: sendLabel }));

    expect(await screen.findByText(preview)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: confirmLabel })).toBeInTheDocument();
    const voiceRequest = fetchMock.mock.calls.find(([url, options]) =>
      url.endsWith("/api/voice") && options?.method === "POST");
    expect(JSON.parse(voiceRequest[1].body).language).toBe(language);
  });

  it("shows confirm, edit and cancel for a pending action", async () => {
    localStorage.setItem("kirana-lang", "en");
    vi.stubGlobal("fetch", vi.fn(async (url, options) => {
      if (url.endsWith("/api/voice") && options?.method === "POST") {
        return {
          ok: true,
          json: async () => ({
            status: "awaiting_confirmation",
            action: { id: 7, kind: "add", preview: "Add 20 packet milk", payload: {} },
          }),
        };
      }
      return { ok: true, json: async () => url.includes("/api/stock") ? [] : [] };
    }));
    render(<App />);
    await userEvent.type(screen.getByPlaceholderText("Tell me what you need…"), "20 packets of milk add");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByRole("button", { name: "✔ Confirm" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "✎ Edit" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "✖ Cancel" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "✎ Edit" }));
    expect(screen.getByRole("button", { name: "Save edit" })).toBeInTheDocument();
  });

  it("keeps one chat composer available and resolves a quantity follow-up in context", async () => {
    localStorage.setItem("kirana-lang", "en");
    localStorage.setItem("kirana-last-step", "generate_orders");
    const voiceTexts = [];
    vi.stubGlobal("fetch", vi.fn(async (url, options) => {
      if (url.endsWith("/api/voice") && options?.method === "POST") {
        const request = JSON.parse(options.body);
        voiceTexts.push(request.text);
        return {
          ok: true,
          json: async () => voiceTexts.length === 1
            ? { status: "needs_verification", question: "How many milk?" }
            : {
              status: "awaiting_confirmation",
              action: {
                id: 8, kind: "add", preview: "Add 4 packet milk",
                payload: { items: [{ product: "milk", qty: 4, unit: "packet" }] },
              },
            },
        };
      }
      return { ok: true, json: async () => [] };
    }));
    render(<App />);

    const composer = screen.getByPlaceholderText("Tell me what you need…");
    await userEvent.type(composer, "milk add");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByText("How many milk?")).toBeInTheDocument();
    await userEvent.type(screen.getByPlaceholderText("Tell me what you need…"), "4");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));

    expect(await screen.findByRole("button", { name: "✔ Confirm" })).toBeInTheDocument();
    expect(screen.getByText(
      "Add milk: 4 packets to stock? Review it, then choose Confirm, Edit, or Cancel.",
    )).toBeInTheDocument();
    expect(voiceTexts).toEqual(["milk add", "milk add 4"]);
    expect(screen.getByText("milk add")).toBeInTheDocument();
    expect(screen.getByText("4", { selector: ".chat-message.user p" })).toBeInTheDocument();
  });

  it("renders stock and the reorder marker", async () => {
    localStorage.setItem("kirana-lang", "en");
    localStorage.setItem("kirana-last-stock", JSON.stringify([
      { product: "milk", quantity: 5, reorder_level: 10, unit: "packet", status: "low" },
    ]));
    vi.stubGlobal("fetch", vi.fn(async (url) => ({
      ok: true,
      json: async () => url.includes("/api/stock")
        ? [{ product: "milk", quantity: 5, reorder_level: 10, unit: "packet", status: "low" }]
        : [],
    })));
    render(<App />);
    expect(await screen.findByText("milk")).toBeInTheDocument();
    expect(document.querySelector(".reorder-marker")).toBeInTheDocument();
  });

  it("keeps a typed utterance in the offline queue", async () => {
    localStorage.setItem("kirana-lang", "en");
    localStorage.setItem("kirana-last-stock", JSON.stringify([
      { product: "rice", quantity: 8, reorder_level: 3, unit: "kg", status: "ok" },
    ]));
    vi.stubGlobal("navigator", { ...navigator, onLine: false });
    const fetchMock = vi.fn(async () => { throw new Error("offline"); });
    vi.stubGlobal("fetch", fetchMock);
    render(<App />);
    await waitFor(() => expect(screen.getByText(/Offline/)).toBeInTheDocument());
    expect(await screen.findByText("rice")).toBeInTheDocument();
    expect(screen.getByText(/saved stock is shown/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "🎤 Tap to speak" }));
    expect(screen.getByText("Voice may need internet in this browser. You can type while offline."))
      .toBeInTheDocument();
    await userEvent.type(screen.getByPlaceholderText("Tell me what you need…"), "milk stock");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(JSON.parse(localStorage.getItem("kirana-offline-queue"))).toEqual([
      { text: "milk stock", language: "en" },
    ]);
    expect(fetchMock).not.toHaveBeenCalledWith(
      expect.stringContaining("/api/voice"),
      expect.objectContaining({ method: "POST" }),
    );
  });

  it("sends queued utterances one at a time after reconnecting", async () => {
    localStorage.setItem("kirana-lang", "en");
    localStorage.setItem("kirana-offline-queue", JSON.stringify(["milk stock", "rice stock"]));
    const fetchMock = vi.fn(async (_url, options) => {
      if (options?.method === "POST") {
        return { ok: true, json: async () => ({ status: "answer", answers: [] }) };
      }
      return { ok: true, json: async () => [] };
    });
    vi.stubGlobal("fetch", fetchMock);
    Object.defineProperty(window.navigator, "onLine", { configurable: true, value: true });
    render(<App />);
    window.dispatchEvent(new Event("online"));
    await waitFor(() => expect(JSON.parse(localStorage.getItem("kirana-offline-queue"))).toEqual([]));
    const sentBodies = fetchMock.mock.calls
      .filter(([, options]) => options?.method === "POST")
      .map(([, options]) => JSON.parse(options.body));
    expect(sentBodies).toEqual([
      { text: "milk stock", user_id: "shop-1", language: "en" },
      { text: "rice stock", user_id: "shop-1", language: "en" },
    ]);
  });

  it("keeps the original language for offline utterances after the UI language changes", async () => {
    localStorage.setItem("kirana-lang", "hi");
    localStorage.setItem("kirana-offline-queue", JSON.stringify([
      { text: "milk add", language: "te" },
    ]));
    Object.defineProperty(window.navigator, "onLine", { configurable: true, value: true });
    const fetchMock = vi.fn(async (_url, options) => options?.method === "POST"
      ? { ok: true, json: async () => ({
        status: "needs_verification",
        question: "పాలు ఎంత పరిమాణం కావాలి?",
      }) }
      : { ok: true, json: async () => [] });
    vi.stubGlobal("fetch", fetchMock);
    render(<App />);

    window.dispatchEvent(new Event("online"));

    expect(await screen.findByText("పాలు ఎంత పరిమాణం కావాలి?")).toBeInTheDocument();
    const request = fetchMock.mock.calls.find(([, options]) => options?.method === "POST");
    expect(JSON.parse(request[1].body)).toMatchObject({ text: "milk add", language: "te" });
    expect(JSON.parse(localStorage.getItem("kirana-offline-queue"))).toEqual([]);
  });

  it("does not submit or answer a queued utterance twice when reconnect events overlap", async () => {
    localStorage.setItem("kirana-lang", "en");
    localStorage.setItem("kirana-offline-queue", JSON.stringify(["show stock"]));
    Object.defineProperty(window.navigator, "onLine", { configurable: true, value: true });
    let resolveVoice;
    const fetchMock = vi.fn(async (_url, options) => {
      if (options?.method === "POST") {
        return new Promise((resolve) => {
          resolveVoice = () => resolve({
            ok: true,
            json: async () => ({ status: "answer", answers: [] }),
          });
        });
      }
      return { ok: true, json: async () => [] };
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<App />);

    window.dispatchEvent(new Event("online"));
    window.dispatchEvent(new Event("online"));
    await waitFor(() => expect(fetchMock.mock.calls.filter(([, options]) =>
      options?.method === "POST")).toHaveLength(1));
    resolveVoice();
    await waitFor(() => expect(JSON.parse(localStorage.getItem("kirana-offline-queue"))).toEqual([]));

    expect(fetchMock.mock.calls.filter(([, options]) => options?.method === "POST")).toHaveLength(1);
    expect(within(screen.getByRole("log")).getAllByText(
      "No stock tracked yet. Say “add [quantity] [product]” to begin.",
    ))
      .toHaveLength(1);
  });

  it("answers a general stock request with every product and its stock status", async () => {
    localStorage.setItem("kirana-lang", "en");
    vi.stubGlobal("fetch", vi.fn(async (_url, options) => {
      if (options?.method === "POST") {
        return { ok: true, json: async () => ({
          status: "answer",
          answers: [
            { product: "milk", quantity: 5, unit: "packet", status: "low" },
            { product: "rice", quantity: 8, unit: "kg", status: "ok" },
          ],
        }) };
      }
      return { ok: true, json: async () => [] };
    }));
    render(<App />);

    await userEvent.type(screen.getByPlaceholderText("Tell me what you need…"), "show stock");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));

    expect(await screen.findByText(
      "Current stock: milk: 5 packets (Low); rice: 8 kg (OK)",
    )).toBeInTheDocument();
  });

  it("sends a confirmation only once while its request is pending", async () => {
    localStorage.setItem("kirana-lang", "en");
    Object.defineProperty(window.navigator, "onLine", { configurable: true, value: true });
    let resolveConfirmation;
    const fetchMock = vi.fn(async (url, options) => {
      if (url.endsWith("/api/voice") && options?.method === "POST") {
        return { ok: true, json: async () => ({
          status: "awaiting_confirmation",
          action: {
            id: 44, kind: "add", preview: "Add 2 packet milk",
            payload: { items: [{ product: "milk", qty: 2, unit: "packet" }] },
          },
        }) };
      }
      if (url.endsWith("/api/actions/44/confirm")) {
        return new Promise((resolve) => {
          resolveConfirmation = () => resolve({ ok: true, json: async () => ({}) });
        });
      }
      return { ok: true, json: async () => [] };
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<App />);
    await userEvent.type(screen.getByPlaceholderText("Tell me what you need…"), "add 2 packet milk");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));

    const confirmButton = await screen.findByRole("button", { name: "✔ Confirm" });
    fireEvent.click(confirmButton);
    fireEvent.click(confirmButton);
    await waitFor(() => expect(fetchMock.mock.calls.filter(([url]) =>
      url.endsWith("/api/actions/44/confirm"))).toHaveLength(1));
    resolveConfirmation();
    expect(await screen.findByText("Stock was updated and saved. Ask for the latest stock or open history."))
      .toBeInTheDocument();
    expect(fetchMock.mock.calls.filter(([url]) =>
      url.endsWith("/api/actions/44/confirm"))).toHaveLength(1);
  });

  it("shows a local photo reference and asks for manually reviewed quantities", async () => {
    localStorage.setItem("kirana-lang", "en");
    const fetchMock = vi.fn(async () => ({ ok: true, json: async () => [] }));
    vi.stubGlobal("fetch", fetchMock);
    const { container } = render(<App />);
    const imageInput = container.querySelector('input[type="file"]');

    await userEvent.upload(imageInput, new File(["shelf"], "shelf.png", { type: "image/png" }));

    expect(await screen.findByAltText("Attached stock photo")).toBeInTheDocument();
    expect(await screen.findByText(/This photo stays on this screen and is not uploaded/))
      .toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([, options]) => options?.method === "POST")).toBe(false);
  });

  it("reports microphone permission errors and allows retry", async () => {
    localStorage.setItem("kirana-lang", "en");
    let recognition;
    class MockRecognition {
      start() {
        recognition = this;
        this.onstart();
      }
    }
    Object.defineProperty(window, "SpeechRecognition", {
      configurable: true,
      value: MockRecognition,
    });
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, json: async () => [] })));
    render(<App />);

    await userEvent.click(screen.getByRole("button", { name: "🎤 Tap to speak" }));
    expect(screen.getByRole("button", { name: "Listening…" })).toBeInTheDocument();
    recognition.onerror({ error: "not-allowed" });

    expect(await screen.findByText(
      "Microphone access was blocked. Allow it for this site, then try again.",
    )).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "🎤 Tap to speak" })).toBeEnabled();
  });

  it("sends the recognized phrase once and clears it from the composer", async () => {
    localStorage.setItem("kirana-lang", "en");
    let recognition;
    class MockRecognition {
      start() {
        recognition = this;
        this.onstart();
      }
    }
    Object.defineProperty(window, "SpeechRecognition", {
      configurable: true,
      value: MockRecognition,
    });
    const fetchMock = vi.fn(async (_url, options) => {
      if (options?.method === "POST") {
        return { ok: true, json: async () => ({ status: "answer", answers: [] }) };
      }
      return { ok: true, json: async () => [] };
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<App />);

    await userEvent.click(screen.getByRole("button", { name: "🎤 Tap to speak" }));
    recognition.onresult({ results: [[{ transcript: "add 12 curd" }]] });

    await waitFor(() => expect(fetchMock.mock.calls.some(([, options]) =>
      options?.method === "POST"
      && JSON.parse(options.body).text === "add 12 curd")).toBe(true));
    expect(screen.getByText("add 12 curd", { selector: ".chat-message.user p" })).toBeInTheDocument();
    expect(screen.getByPlaceholderText("Tell me what you need…")).toHaveValue("");
  });

  it("offers confirmed stock adjustments for each listed product", async () => {
    localStorage.setItem("kirana-lang", "en");
    const stock = [
      { product: "milk", quantity: 5, reorder_level: 3, unit: "packet", status: "ok" },
      { product: "rice", quantity: 8, reorder_level: 4, unit: "kg", status: "ok" },
    ];
    const fetchMock = vi.fn(async (url, options) => {
      if (url.endsWith("/api/stock/adjust")) {
        return { ok: true, json: async () => ({
          status: "awaiting_confirmation",
          action: {
            id: 23, kind: "sale", preview: "Sale 2 kg rice",
            payload: { items: [{ product: "rice", qty: 2, unit: "kg" }] },
          },
        }) };
      }
      if (url.endsWith("/api/actions/23/confirm")) {
        return { ok: true, json: async () => ({}) };
      }
      if (url.endsWith("/api/stock")) {
        return { ok: true, json: async () => stock };
      }
      return { ok: true, json: async () => [] };
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<App />);

    await screen.findByText("rice");
    await userEvent.click(screen.getAllByText("Update this product's stock")[1]);
    const riceQuantity = screen.getByLabelText("Quantity rice");
    await userEvent.type(riceQuantity, "2");
    await userEvent.click(within(riceQuantity.parentElement).getByRole("button", { name: "Remove" }));
    expect(await screen.findByRole("button", { name: "✔ Confirm" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "✔ Confirm" }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/api/actions/23/confirm"),
      expect.objectContaining({ method: "POST" }),
    ));
    expect(fetchMock.mock.calls.some(([url]) => url.endsWith("/api/stock/adjust"))).toBe(true);
  });

  it("shows stock history with before and after quantities", async () => {
    localStorage.setItem("kirana-lang", "en");
    vi.stubGlobal("fetch", vi.fn(async (url) => ({
      ok: true,
      json: async () => url.endsWith("/api/stock/history")
        ? [{
          product: "milk", unit: "packet", change: -2, reason: "sale",
          created_at: "2026-11-28 10:00:00", previous_quantity: 5, quantity: 3,
        }]
        : url.endsWith("/api/stock")
          ? [{ product: "milk", quantity: 3, reorder_level: 2, unit: "packet", status: "ok" }]
          : [],
    })));
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: "View history" }));
    expect(await screen.findByText("Before: 5 packets → After: 3 packets")).toBeInTheDocument();
    expect(screen.getByText("Removed / sale: -2 packets")).toBeInTheDocument();
  });

  it("creates an item through the chat only after stock confirmation", async () => {
    localStorage.setItem("kirana-lang", "en");
    const fetchMock = vi.fn(async (url, options) => {
      if (url.endsWith("/api/voice") && options?.method === "POST") {
        return { ok: true, json: async () => ({
          status: "awaiting_confirmation",
          action: {
            id: 42, kind: "add", preview: "Add 10 bottle mango juice",
            payload: { items: [{ product: "mango juice", qty: 10, unit: "bottle" }] },
          },
        }) };
      }
      return { ok: true, json: async () => [] };
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<App />);
    expect(screen.queryByPlaceholderText("Product name")).not.toBeInTheDocument();
    await userEvent.type(screen.getByPlaceholderText("Tell me what you need…"), "add 10 bottles of mango juice");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
    await screen.findByText("Add mango juice: 10 bottles to stock? Review it, then choose Confirm, Edit, or Cancel.");
    expect(fetchMock.mock.calls.some(([, options]) => options?.method === "POST"
      && options?.body?.includes("mango juice"))).toBe(true);
    expect(fetchMock.mock.calls.some(([url]) => url.includes("/api/actions/42/confirm"))).toBe(false);
    await userEvent.click(await screen.findByRole("button", { name: "✔ Confirm" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/api/actions/42/confirm"),
      expect.objectContaining({ method: "POST" }),
    ));
  });

  it("only creates a distributor after reviewing and confirming it", async () => {
    localStorage.setItem("kirana-lang", "en");
    const fetchMock = vi.fn(async () => ({ ok: true, json: async () => [] }));
    vi.stubGlobal("fetch", fetchMock);
    render(<App />);

    await userEvent.click(screen.getByText("Shop setup"));
    await userEvent.type(screen.getByPlaceholderText("Distributor name"), "Sharma Traders");
    await userEvent.type(screen.getByPlaceholderText("WhatsApp number"), "9000000000");
    await userEvent.click(screen.getByRole("button", { name: "Review distributor" }));

    expect(fetchMock.mock.calls.some(([, options]) => options?.method === "POST")).toBe(false);
    expect(screen.getByText("This distributor will be saved to your shop setup.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Confirm distributor" }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/api/distributors"),
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ name: "Sharma Traders", phone: "9000000000" }),
      }),
    ));
  });

  it("only creates a product group after confirming its supplier assignment", async () => {
    localStorage.setItem("kirana-lang", "en");
    const fetchMock = vi.fn(async () => ({ ok: true, json: async () => [] }));
    vi.stubGlobal("fetch", fetchMock);
    render(<App />);

    await userEvent.click(screen.getByText("Shop setup"));
    await userEvent.type(screen.getByPlaceholderText("Group name"), "Dairy");
    await userEvent.click(screen.getByRole("button", { name: "Review group" }));

    expect(fetchMock.mock.calls.some(([, options]) => options?.method === "POST")).toBe(false);
    expect(screen.getByText(/Products in this group will use this distributor/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Confirm group" }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/api/categories"),
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ name: "Dairy", distributor_id: null }),
      }),
    ));
  });

  it("assigns a shared category and multiple preferred supplier options to a product", async () => {
    localStorage.setItem("kirana-lang", "en");
    const fetchMock = vi.fn(async (url, options) => {
      if (url.endsWith("/api/distributors")) {
        return { ok: true, json: async () => [
          { id: 1, name: "Dairy supplier" },
          { id: 2, name: "Alternate supplier" },
        ] };
      }
      if (url.endsWith("/api/categories")) {
        return { ok: true, json: async () => [
          { id: 5, name: "Dairy", distributor_id: 1, product_count: 2 },
        ] };
      }
      if (url.endsWith("/api/products")) {
        return { ok: true, json: async () => [{
          id: 9, name: "milk", unit: "packet", quantity: 3, reorder_level: 5,
          category_id: null, distributor_id: null, distributor_ids: [],
        }] };
      }
      return { ok: true, json: async () => [] };
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<App />);

    await userEvent.click(screen.getByText("Shop setup"));
    await userEvent.selectOptions(screen.getByLabelText("Product group"), "5");
    await userEvent.selectOptions(
      screen.getByLabelText("Preferred distributor for this product"),
      "2",
    );
    await userEvent.selectOptions(
      screen.getByLabelText(/Other distributors for this product/),
      ["1", "2"],
    );
    await userEvent.click(screen.getByRole("button", { name: "Confirm changes: milk" }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/api/products/9"),
      expect.objectContaining({
        method: "PUT",
        body: JSON.stringify({
          reorder_level: 5,
          distributor_id: 2,
          category_id: 5,
          distributor_ids: [1, 2],
        }),
      }),
    ));
  });

  it("renders validation errors as readable chat text", async () => {
    localStorage.setItem("kirana-lang", "en");
    vi.stubGlobal("fetch", vi.fn(async (url, options) => {
      if (url.endsWith("/api/voice") && options?.method === "POST") {
        return {
          ok: false,
          status: 422,
          json: async () => ({ detail: [{ msg: "Text must not be empty." }] }),
        };
      }
      return { ok: true, json: async () => [] };
    }));
    render(<App />);

    await userEvent.type(screen.getByPlaceholderText("Tell me what you need…"), "add");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));

    expect(await screen.findByText("Text must not be empty.")).toBeInTheDocument();
  });

  it("reports inventory loading errors without mislabeling the API as offline", async () => {
    localStorage.setItem("kirana-lang", "en");
    vi.stubGlobal("fetch", vi.fn(async (url) => {
      if (url.endsWith("/api/stock")) {
        return { ok: false, status: 500, json: async () => ({ detail: "database error" }) };
      }
      return { ok: true, json: async () => [] };
    }));
    render(<App />);

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Inventory data could not be loaded. Refresh to try again.",
    );
    expect(document.querySelector(".connection-status")).not.toBeInTheDocument();
  });

  it("generates orders through chat and shows WhatsApp only after confirmation", async () => {
    localStorage.setItem("kirana-lang", "en");
    let orderConfirmed = false;
    vi.stubGlobal("fetch", vi.fn(async (url, options) => {
      if (url.endsWith("/api/voice") && options?.method === "POST") {
        return { ok: true, json: async () => ({
          status: "awaiting_confirmation",
          action: {
            id: 31, kind: "order", preview: "Order 4 packet milk",
            payload: { items: [{ product: "milk", qty: 4, unit: "packet" }] },
          },
        }) };
      }
      if (url.endsWith("/api/actions/31/confirm")) {
        orderConfirmed = true;
        return { ok: true, json: async () => ({}) };
      }
      if (url.endsWith("/api/orders")) {
        return { ok: true, json: async () => orderConfirmed ? [{
          id: 9, status: "sent", distributor_name: "Supplier",
          distributor_phone: "9000000000",
          items: [{ product: "milk", qty: 4, unit: "packet" }],
        }] : [] };
      }
      return { ok: true, json: async () => [] };
    }));
    render(<App />);
    await userEvent.type(screen.getByPlaceholderText("Tell me what you need…"), "order low stock");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
    await userEvent.click(await screen.findByRole("button", { name: "✔ Confirm" }));
    const whatsapp = await screen.findByRole("link", { name: "WhatsApp" });
    expect(whatsapp.getAttribute("href")).toContain("https://wa.me/9000000000?text=");
    expect(new URL(whatsapp.getAttribute("href")).searchParams.get("text"))
      .toBe("Kirana order\nmilk: 4 packets");
    expect(screen.getByText(/tap Send in WhatsApp/)).toBeInTheDocument();
  });
});
