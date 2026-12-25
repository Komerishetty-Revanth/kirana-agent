import React from "react";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import AuthGate from "./AuthGate.jsx";
import { LOGIN_REQUIRED_EVENT } from "./api.js";

const reply = (status, data) => ({ ok: status < 400, status, json: async () => data });

beforeEach(() => {
  sessionStorage.clear();
  localStorage.clear();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("AuthGate", () => {
  it("leaves the app alone when no sign-in is needed", () => {
    render(<AuthGate reload={vi.fn()}><p>Shop home</p></AuthGate>);
    expect(screen.getByText("Shop home")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.queryByRole("button", { name: "Log out" })).toBeNull();
  });

  it("shows the sign-in form over the app when the API asks for it", async () => {
    render(<AuthGate reload={vi.fn()}><p>Shop home</p></AuthGate>);
    act(() => {
      window.dispatchEvent(new Event(LOGIN_REQUIRED_EVENT));
    });
    expect(await screen.findByRole("dialog")).toBeInTheDocument();
    expect(screen.getByText("Shop home")).toBeInTheDocument();
  });

  it("shows the wrong-password message and keeps the user out", async () => {
    const fetchMock = vi.fn(async () => reply(401, { detail: "Wrong username or password." }));
    vi.stubGlobal("fetch", fetchMock);
    const reload = vi.fn();
    render(<AuthGate reload={reload}><p>Shop home</p></AuthGate>);
    act(() => {
      window.dispatchEvent(new Event(LOGIN_REQUIRED_EVENT));
    });

    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Username"), "owner");
    await user.type(screen.getByLabelText("Password"), "not-right");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Wrong username or password.");
    expect(sessionStorage.getItem("kirana.session")).toBeNull();
    expect(reload).not.toHaveBeenCalled();
    expect(fetchMock.mock.calls[0][0]).toMatch(/\/api\/auth\/login$/);
  });

  it("saves the session token and reloads after a correct sign-in", async () => {
    const fetchMock = vi.fn(async () =>
      reply(200, { token: "session-abc", user: { id: 1, username: "owner" } }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const reload = vi.fn();
    render(<AuthGate reload={reload}><p>Shop home</p></AuthGate>);
    act(() => {
      window.dispatchEvent(new Event(LOGIN_REQUIRED_EVENT));
    });

    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Username"), " owner ");
    await user.type(screen.getByLabelText("Password"), "right-pass-1");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    await waitFor(() => expect(reload).toHaveBeenCalledTimes(1));
    expect(sessionStorage.getItem("kirana.session")).toBe("session-abc");
    const [, options] = fetchMock.mock.calls[0];
    expect(JSON.parse(options.body)).toEqual({ username: "owner", password: "right-pass-1" });
    expect(options.headers.Authorization).toBeUndefined();
  });

  it("logs out, clears the saved session and reloads", async () => {
    sessionStorage.setItem("kirana.session", "session-abc");
    const fetchMock = vi.fn(async () => reply(200, { ok: true }));
    vi.stubGlobal("fetch", fetchMock);
    const reload = vi.fn();
    render(<AuthGate reload={reload}><p>Shop home</p></AuthGate>);

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Log out" }));

    await waitFor(() => expect(reload).toHaveBeenCalledTimes(1));
    expect(sessionStorage.getItem("kirana.session")).toBeNull();
    expect(fetchMock.mock.calls[0][1].method).toBe("POST");
  });
});