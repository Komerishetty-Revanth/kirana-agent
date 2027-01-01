import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import TeamPanel from "./TeamPanel.jsx";

const OWNER = { id: 1, username: "owner", role: "owner", disabled: false, created_at: "" };
const HELPER = { id: 2, username: "helper", role: "staff", disabled: false, created_at: "" };
const OWNER_ROLE = { "GET /api/auth/role": { body: { id: 1, username: "owner", role: "owner" } } };
const EMPTY_LOG = { "GET /api/auth/audit?limit=50": { body: [] } };

// Routes by method and path. Anything not listed fails the test loudly.
function mockApi(routes) {
  const fetchMock = vi.fn(async (url, init = {}) => {
    const path = String(url).replace(/^https?:\/\/[^/]+/, "");
    const key = `${init.method || "GET"} ${path}`;
    if (!(key in routes)) throw new Error(`Unmocked request: ${key}`);
    const { status = 200, body } = routes[key];
    return { ok: status < 400, status, json: async () => body };
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("TeamPanel", () => {
  it("shows nothing to staff", async () => {
    mockApi({ "GET /api/auth/role": { body: { id: 2, username: "helper", role: "staff" } } });
    const { container } = render(<TeamPanel lang="en" />);
    await waitFor(() => expect(container.querySelector(".team-panel")).toBeNull());
    expect(screen.queryByText("Team")).toBeNull();
  });

  it("lists accounts for the owner and adds a staff member", async () => {
    const fetchMock = mockApi({
      ...OWNER_ROLE,
      ...EMPTY_LOG,
      "GET /api/auth/users": { body: [OWNER, HELPER] },
      "POST /api/auth/users": { status: 201, body: { id: 3, username: "newbie", role: "staff" } },
    });
    render(<TeamPanel lang="en" />);
    await screen.findByText(/helper · Staff · Active/);

    fireEvent.change(screen.getByLabelText("Username"), { target: { value: " newbie " } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "staff-pass-123" } });
    fireEvent.click(screen.getByRole("button", { name: "Add person" }));

    await screen.findByText("Person added.");
    const post = fetchMock.mock.calls.find(([, init]) => init?.method === "POST");
    expect(JSON.parse(post[1].body)).toEqual({
      username: "newbie", password: "staff-pass-123", role: "staff",
    });
  });

  it("turns an account off with a PATCH", async () => {
    const fetchMock = mockApi({
      ...OWNER_ROLE,
      ...EMPTY_LOG,
      "GET /api/auth/users": { body: [OWNER, HELPER] },
      "PATCH /api/auth/users/2": { body: { ...HELPER, disabled: true } },
    });
    render(<TeamPanel lang="en" />);
    await screen.findByText(/helper · Staff · Active/);
    const row = screen.getByText(/helper · Staff · Active/).closest(".profile-row");
    fireEvent.click(row.querySelector("button:nth-of-type(2)")); // "Turn off"

    await screen.findByText("Saved.");
    const patch = fetchMock.mock.calls.find(([, init]) => init?.method === "PATCH");
    expect(JSON.parse(patch[1].body)).toEqual({ disabled: true });
  });

  it("shows the server's reason when a change is refused", async () => {
    mockApi({
      ...OWNER_ROLE,
      ...EMPTY_LOG,
      "GET /api/auth/users": { body: [OWNER] },
      "POST /api/auth/users": { status: 400, body: { detail: "That username is already taken." } },
    });
    render(<TeamPanel lang="en" />);
    await screen.findByText(/owner · Owner · Active/);
    fireEvent.change(screen.getByLabelText("Username"), { target: { value: "owner" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "staff-pass-123" } });
    fireEvent.click(screen.getByRole("button", { name: "Add person" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("That username is already taken.");
  });

  it("shows the account log to the owner, with the reason for refused changes", async () => {
    mockApi({
      ...OWNER_ROLE,
      "GET /api/auth/users": { body: [OWNER, HELPER] },
      "GET /api/auth/audit?limit=50": {
        body: [
          { id: 2, actor_name: "owner", action: "role", target_name: "helper", outcome: "done", detail: "staff -> owner", created_at: "2027-01-01 10:00:00" },
          { id: 1, actor_name: "owner", action: "create", target_name: "helper", outcome: "refused", detail: "That username is already taken.", created_at: "2027-01-01 09:00:00" },
        ],
      },
    });
    render(<TeamPanel lang="en" />);
    expect(await screen.findByText("2027-01-01 10:00 · owner · Role changed · helper · Done")).toBeInTheDocument();
    expect(screen.getByText("staff -> owner")).toBeInTheDocument();
    expect(screen.getByText("2027-01-01 09:00 · owner · Added person · helper · Refused")).toBeInTheDocument();
    expect(screen.getByText("That username is already taken.")).toBeInTheDocument();
  });
});