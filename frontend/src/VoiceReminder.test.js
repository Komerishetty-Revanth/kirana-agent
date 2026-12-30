import { describe, expect, it } from "vitest";
import { buildReply } from "./voice.js";

describe("Voice reply for a saved reminder", () => {
  const saved = {
    status: "reminder_saved",
    reminder: { id: 7, text: "pay Fresh Dairy", due_on: "2026-12-31", status: "open" },
  };

  it("confirms the saved reminder in English", () => {
    const reply = buildReply(saved, "en");
    expect(reply.kind).toBe("info");
    expect(reply.title).toBe("Reminder saved: pay Fresh Dairy, due 2026-12-31.");
    expect(reply.spoken).toBe(reply.title);
  });

  it("confirms the saved reminder in Hindi and Telugu", () => {
    expect(buildReply(saved, "hi").title).toContain("रिमाइंडर सेव हुआ: pay Fresh Dairy");
    expect(buildReply(saved, "te").title).toContain("రిమైండర్ సేవ్ అయింది: pay Fresh Dairy");
  });

  it("does not show the unknown-request message for a saved reminder", () => {
    const reply = buildReply(saved, "en");
    expect(reply.title).not.toBe(buildReply({ status: "unknown_status" }, "en").title);
  });
});