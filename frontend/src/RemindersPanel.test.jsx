import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi, beforeEach } from "vitest";
import RemindersPanel from "./RemindersPanel.jsx";

// A small in-memory stand-in for the reminders API.
function mockReminders(initial) {
  let reminders = initial.map((r) => ({ ...r }));
  let nextId = 100;
  const fetchMock = vi.fn(async (url, options = {}) => {
    const method = options.method || "GET";
    const path = String(url).replace(/^https?:\/\/[^/]+/, "").split("?")[0];
    let body;
    if (method === "GET" && path === "/api/reminders") {
      body = { day: "2026-12-28", reminders: reminders.filter((r) => r.status === "open") };
    } else if (method === "POST" && path === "/api/reminders") {
      const sent = JSON.parse(options.body);
      const created = {
        id: nextId++,
        text: sent.text,
        due_on: sent.due_on,
        status: "open",
        overdue: sent.due_on < "2026-12-28",
      };
      reminders = [...reminders, created];
      body = created;
    } else if (method === "POST" && /^\/api\/reminders\/\d+\/done$/.test(path)) {
      const id = Number(path.split("/")[3]);
      reminders = reminders.map((r) => (r.id === id ? { ...r, status: "done" } : r));
      body = { id, status: "done" };
    } else {
      throw new Error(`Unmocked request: ${method} ${path}`);
    }
    return { ok: true, status: 200, json: async () => body };
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

beforeEach(() => {
  vi.unstubAllGlobals();
});

describe("Reminders panel", () => {
  it("lists open reminders and flags the overdue ones", async () => {
    mockReminders([
      { id: 1, text: "Pay Fresh Dairy", due_on: "2026-12-20", status: "open", overdue: true },
    ]);
    render(<RemindersPanel lang="en" day="2026-12-28" />);
    expect(await screen.findByText("Pay Fresh Dairy · Due 2026-12-20 · Overdue")).toBeTruthy();
  });

  it("shows the empty message when nothing is open", async () => {
    mockReminders([]);
    render(<RemindersPanel lang="en" day="2026-12-28" />);
    expect(await screen.findByText("No open reminders.")).toBeTruthy();
  });

  it("adds a reminder with a due date and shows it in the list", async () => {
    const fetchMock = mockReminders([]);
    render(<RemindersPanel lang="en" day="2026-12-28" />);
    await screen.findByText("No open reminders.");

    await userEvent.type(screen.getByRole("textbox", { name: "What to remember" }), "Order dal");
    fireEvent.change(screen.getByLabelText("Due date"), { target: { value: "2026-12-30" } });
    await userEvent.click(screen.getByRole("button", { name: "Add reminder" }));

    expect(await screen.findByText("Order dal · Due 2026-12-30")).toBeTruthy();
    expect(screen.getByText("Reminder added.")).toBeTruthy();
    const post = fetchMock.mock.calls.find((call) => call[1]?.method === "POST");
    expect(JSON.parse(post[1].body)).toEqual({ text: "Order dal", due_on: "2026-12-30" });
  });

  it("marks a reminder done and removes it from the open list", async () => {
    mockReminders([
      { id: 1, text: "Pay Fresh Dairy", due_on: "2026-12-30", status: "open", overdue: false },
    ]);
    render(<RemindersPanel lang="en" day="2026-12-28" />);
    await screen.findByText("Pay Fresh Dairy · Due 2026-12-30");

    await userEvent.click(screen.getByRole("button", { name: "Done" }));
    expect(await screen.findByText("Marked done.")).toBeTruthy();
    await waitFor(() => expect(screen.getByText("No open reminders.")).toBeTruthy());
  });

  it("asks for text and a date before saving", async () => {
    const fetchMock = mockReminders([]);
    render(<RemindersPanel lang="en" day="2026-12-28" />);
    await screen.findByText("No open reminders.");

    await userEvent.click(screen.getByRole("button", { name: "Add reminder" }));
    expect(await screen.findByText("Write what to remember.")).toBeTruthy();

    await userEvent.type(screen.getByRole("textbox", { name: "What to remember" }), "Call Ravi");
    await userEvent.click(screen.getByRole("button", { name: "Add reminder" }));
    expect(await screen.findByText("Choose a due date.")).toBeTruthy();
    expect(fetchMock.mock.calls.some((call) => call[1]?.method === "POST")).toBe(false);
  });
});