import React from "react";
import { act, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import OwnerOnly, { forgetRole } from "./OwnerOnly.jsx";

// Answers the role question only. Anything else fails the test loudly.
function mockRole(role, { networkDown = false } = {}) {
  const fetchMock = vi.fn(async (url) => {
    if (!String(url).endsWith("/api/auth/role")) throw new Error(`Unmocked request: ${url}`);
    if (networkDown) throw new TypeError("Failed to fetch");
    return { ok: true, status: 200, json: async () => ({ id: 1, username: "someone", role }) };
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

// Lets the pending role lookup finish before we look at the screen.
const settle = () => act(() => new Promise((resolve) => setTimeout(resolve, 10)));

beforeEach(() => {
  vi.unstubAllGlobals();
  forgetRole();
});

describe("OwnerOnly", () => {
  it("shows its controls to the owner", async () => {
    mockRole("owner");
    render(<OwnerOnly><button type="button">Void sale</button></OwnerOnly>);
    expect(await screen.findByRole("button", { name: "Void sale" })).toBeInTheDocument();
  });

  it("hides its controls from staff", async () => {
    const fetchMock = mockRole("staff");
    render(<OwnerOnly><button type="button">Void sale</button></OwnerOnly>);
    await settle();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("button", { name: "Void sale" })).toBeNull();
  });

  it("hides its controls when the role cannot be checked", async () => {
    mockRole("owner", { networkDown: true });
    render(<OwnerOnly><button type="button">Void sale</button></OwnerOnly>);
    await settle();
    expect(screen.queryByRole("button", { name: "Void sale" })).toBeNull();
  });

  it("asks the server once, however many controls are on the screen", async () => {
    const fetchMock = mockRole("owner");
    render(
      <>
        <OwnerOnly><button type="button">Void 1</button></OwnerOnly>
        <OwnerOnly><button type="button">Void 2</button></OwnerOnly>
        <OwnerOnly><button type="button">Void 3</button></OwnerOnly>
      </>,
    );
    expect(await screen.findByRole("button", { name: "Void 3" })).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});