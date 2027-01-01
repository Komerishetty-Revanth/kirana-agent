import React, { useCallback, useEffect, useState } from "react";
import { api, errorText } from "./api.js";

// Owner-only: lists the shop's accounts and lets the owner add people, change roles,
// turn accounts off or on, and reset passwords. Anyone else sees nothing here.
const TEAM = {
  en: {
    title: "Team",
    help: "Only the owner sees this. Staff can make bills, update stock and record Khata, but cannot manage accounts, backups, voids or deletions.",
    username: "Username",
    password: "Password",
    role: "Role",
    owner: "Owner",
    staff: "Staff",
    add: "Add person",
    active: "Active",
    off: "Turned off",
    turnOff: "Turn off",
    turnOn: "Turn on",
    makeOwner: "Make owner",
    makeStaff: "Make staff",
    resetPassword: "Reset password",
    newPassword: "New password",
    save: "Save",
    cancel: "Cancel",
    added: "Person added.",
    saved: "Saved.",
    needPassword: "Type a new password first.",
    empty: "No one else has an account yet.",
    networkError: "Cannot reach the stock service. Check the internet.",
    invalidResponse: "The service sent an unreadable reply.",
    requestFailed: "That did not work. Try again.",
    duplicateRecord: "This name already exists.",
  },
  hi: {
    title: "टीम",
    help: "यह सिर्फ़ मालिक को दिखता है। स्टाफ़ बिल बना सकता है, स्टॉक और खाता दर्ज कर सकता है, लेकिन खाते, बैकअप, वॉइड या डिलीट नहीं कर सकता।",
    username: "यूज़रनेम",
    password: "पासवर्ड",
    role: "भूमिका",
    owner: "मालिक",
    staff: "स्टाफ़",
    add: "व्यक्ति जोड़ें",
    active: "चालू",
    off: "बंद",
    turnOff: "बंद करें",
    turnOn: "चालू करें",
    makeOwner: "मालिक बनाएँ",
    makeStaff: "स्टाफ़ बनाएँ",
    resetPassword: "पासवर्ड बदलें",
    newPassword: "नया पासवर्ड",
    save: "सेव करें",
    cancel: "रद्द करें",
    added: "व्यक्ति जोड़ा गया।",
    saved: "सेव हो गया।",
    needPassword: "पहले नया पासवर्ड डालें।",
    empty: "अभी और किसी का खाता नहीं है।",
    networkError: "सेवा तक नहीं पहुँच पा रहे। इंटरनेट जाँचें।",
    invalidResponse: "सेवा का जवाब समझ नहीं आया।",
    requestFailed: "यह काम नहीं हुआ। फिर कोशिश करें।",
    duplicateRecord: "यह नाम पहले से है।",
  },
  te: {
    title: "టీమ్",
    help: "ఇది యజమానికి మాత్రమే కనిపిస్తుంది. స్టాఫ్ బిల్లులు, స్టాక్, ఖాతా చేయగలరు, కానీ ఖాతాలు, బ్యాకప్, వాయిడ్ లేదా తొలగింపులు చేయలేరు.",
    username: "యూజర్‌నేమ్",
    password: "పాస్‌వర్డ్",
    role: "పాత్ర",
    owner: "యజమాని",
    staff: "స్టాఫ్",
    add: "వ్యక్తిని జోడించండి",
    active: "చురుకు",
    off: "ఆఫ్ చేయబడింది",
    turnOff: "ఆఫ్ చేయండి",
    turnOn: "ఆన్ చేయండి",
    makeOwner: "యజమానిగా చేయండి",
    makeStaff: "స్టాఫ్‌గా చేయండి",
    resetPassword: "పాస్‌వర్డ్ మార్చండి",
    newPassword: "కొత్త పాస్‌వర్డ్",
    save: "సేవ్ చేయండి",
    cancel: "రద్దు చేయండి",
    added: "వ్యక్తి జోడించబడ్డారు.",
    saved: "సేవ్ అయింది.",
    needPassword: "ముందు కొత్త పాస్‌వర్డ్ ఇవ్వండి.",
    empty: "ఇంకా ఎవరికీ ఖాతా లేదు.",
    networkError: "స్టాక్ సేవను చేరలేకపోతున్నాను. ఇంటర్నెట్ చూడండి.",
    invalidResponse: "సేవ నుంచి చదవలేని జవాబు వచ్చింది.",
    requestFailed: "అది పని చేయలేదు. మళ్లీ ప్రయత్నించండి.",
    duplicateRecord: "ఈ పేరు ఇప్పటికే ఉంది.",
  },
};

const EMPTY_FORM = { username: "", password: "", role: "staff" };

export default function TeamPanel({ lang }) {
  const t = TEAM[lang] || TEAM.en;
  const [role, setRole] = useState(null); // null until we know who is signed in
  const [users, setUsers] = useState([]);
  const [form, setForm] = useState(EMPTY_FORM);
  const [resetFor, setResetFor] = useState(null); // { id, username }
  const [resetValue, setResetValue] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const me = await api("/api/auth/role");
      setRole(me.role);
      if (me.role === "owner") setUsers(await api("/api/auth/users"));
    } catch (err) {
      setRole("staff"); // hide the panel when we cannot confirm the owner role
      setError(errorText(err, t));
    }
  }, [t]);

  useEffect(() => {
    load();
  }, [load]);

  // Runs one change, shows the outcome, and reloads the list. Returns true on success.
  async function run(action, successText) {
    setError("");
    setMessage("");
    try {
      await action();
      setMessage(successText);
      await load();
      return true;
    } catch (err) {
      setError(errorText(err, t));
      return false;
    }
  }

  async function addPerson(event) {
    event.preventDefault();
    const ok = await run(
      () => api("/api/auth/users", {
        method: "POST",
        body: { username: form.username.trim(), password: form.password, role: form.role },
      }),
      t.added,
    );
    if (ok) setForm(EMPTY_FORM);
  }

  async function setAccountRole(user, nextRole) {
    await run(
      () => api(`/api/auth/users/${user.id}`, { method: "PATCH", body: { role: nextRole } }),
      t.saved,
    );
  }

  async function setAccountOff(user, disabled) {
    await run(
      () => api(`/api/auth/users/${user.id}`, { method: "PATCH", body: { disabled } }),
      t.saved,
    );
  }

  async function resetPassword(event) {
    event.preventDefault();
    if (!resetValue) {
      setError(t.needPassword);
      return;
    }
    const ok = await run(
      () => api(`/api/auth/users/${resetFor.id}/password`, {
        method: "POST",
        body: { password: resetValue },
      }),
      t.saved,
    );
    if (ok) {
      setResetFor(null);
      setResetValue("");
    }
  }

  if (role !== "owner") return null;

  return (
    <section className="profile-section team-panel" aria-label={t.title}>
      <h3>{t.title}</h3>
      <p className="profile-note">{t.help}</p>
      {error && <p role="alert" className="profile-error">{error}</p>}
      <p aria-live="polite" className="profile-message">{message}</p>

      {users.length === 0 && <p>{t.empty}</p>}
      <ul className="profile-rows">
        {users.map((user) => (
          <li key={user.id}>
            {resetFor?.id === user.id ? (
              <form className="profile-edit" onSubmit={resetPassword}>
                <label>
                  {t.newPassword}
                  <input
                    type="password"
                    autoComplete="new-password"
                    value={resetValue}
                    onChange={(event) => setResetValue(event.target.value)}
                  />
                </label>
                <button type="submit">{t.save}</button>
                <button type="button" onClick={() => { setResetFor(null); setResetValue(""); }}>
                  {t.cancel}
                </button>
              </form>
            ) : (
              <div className="profile-row">
                <span>
                  {user.username} · {user.role === "owner" ? t.owner : t.staff} · {user.disabled ? t.off : t.active}
                </span>
                <button
                  type="button"
                  onClick={() => setAccountRole(user, user.role === "owner" ? "staff" : "owner")}
                >
                  {user.role === "owner" ? t.makeStaff : t.makeOwner}
                </button>
                <button type="button" onClick={() => setAccountOff(user, !user.disabled)}>
                  {user.disabled ? t.turnOn : t.turnOff}
                </button>
                <button type="button" onClick={() => setResetFor({ id: user.id, username: user.username })}>
                  {t.resetPassword}
                </button>
              </div>
            )}
          </li>
        ))}
      </ul>

      <form className="profile-edit" onSubmit={addPerson}>
        <label>
          {t.username}
          <input
            autoCapitalize="none"
            spellCheck={false}
            value={form.username}
            onChange={(event) => setForm({ ...form, username: event.target.value })}
          />
        </label>
        <label>
          {t.password}
          <input
            type="password"
            autoComplete="new-password"
            value={form.password}
            onChange={(event) => setForm({ ...form, password: event.target.value })}
          />
        </label>
        <label>
          {t.role}
          <select value={form.role} onChange={(event) => setForm({ ...form, role: event.target.value })}>
            <option value="staff">{t.staff}</option>
            <option value="owner">{t.owner}</option>
          </select>
        </label>
        <button type="submit" disabled={!form.username.trim() || !form.password}>{t.add}</button>
      </form>
    </section>
  );
}