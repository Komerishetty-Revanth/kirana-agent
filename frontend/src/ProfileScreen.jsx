import React, { useCallback, useEffect, useState } from "react";
import "./profile.css";
import { api, clearToken, errorText, LOGIN_REQUIRED_EVENT } from "./api.js";
import { PROFILE } from "./profileCopy.js";
import TeamPanel from "./TeamPanel.jsx";
import OwnerOnly from "./OwnerOnly.jsx";

const SECTIONS = ["distributors", "customers", "products", "categories"];
const LIST_PATH = {
  distributors: "/api/distributors",
  customers: "/api/customers",
  products: "/api/products",
  categories: "/api/categories",
};
// Only these can be edited; products and categories can be deleted but not renamed here.
const EDIT_PATH = { distributors: "/api/profile/distributors", customers: "/api/profile/customers" };
const DELETE_PATH = {
  distributors: "/api/profile/distributors",
  customers: "/api/profile/customers",
  products: "/api/profile/products",
  categories: "/api/profile/categories",
};

export default function ProfileScreen({ lang }) {
  const t = PROFILE[lang] || PROFILE.en;
  const [me, setMe] = useState(null);
  const [lists, setLists] = useState({});
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [editing, setEditing] = useState(null); // { section, id, name, phone, terms }
  const [askingDelete, setAskingDelete] = useState(null); // { section, id }
  const [askingAccount, setAskingAccount] = useState(false);
  const [password, setPassword] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const profile = await api("/api/profile");
      const results = await Promise.all(SECTIONS.map((section) => api(LIST_PATH[section])));
      setMe(profile);
      setLists(Object.fromEntries(SECTIONS.map((section, i) => [section, results[i] || []])));
    } catch (err) {
      setError(errorText(err, t));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    load();
  }, [load]);

  async function saveEdit() {
    if (!editing.name.trim()) {
      setError(t.nameRequired);
      return;
    }
    const body = { name: editing.name.trim(), phone: editing.phone.trim() || null };
    if (editing.section === "distributors") body.payment_terms = editing.terms.trim() || null;
    try {
      await api(`${EDIT_PATH[editing.section]}/${editing.id}`, { method: "PUT", body });
      setEditing(null);
      setMessage(t.saved);
      await load();
    } catch (err) {
      setError(errorText(err, t));
    }
  }

  async function confirmDelete() {
    try {
      await api(`${DELETE_PATH[askingDelete.section]}/${askingDelete.id}`, { method: "DELETE" });
      setAskingDelete(null);
      setMessage(t.deleted);
      await load();
    } catch (err) {
      setError(errorText(err, t));
    }
  }

  async function deleteAccount() {
    if (!password) {
      setError(t.accountNeedPassword);
      return;
    }
    try {
      await api("/api/profile/account/delete", {
        method: "POST",
        body: { password, confirm: "DELETE" },
      });
      setPassword("");
      clearToken();
      window.dispatchEvent(new Event(LOGIN_REQUIRED_EVENT));
    } catch (err) {
      setError(errorText(err, t));
    }
  }

  return (
    <section className="profile-screen" aria-label={t.title}>
      <h2>{t.title}</h2>
      {me?.username && <p>{t.signedInAs} <strong>{me.username}</strong></p>}
      {loading && <p>{t.loading}</p>}
      {error && <p role="alert" className="profile-error">{error}</p>}
      <p aria-live="polite" className="profile-message">{message}</p>

      {SECTIONS.map((section) => {
        const rows = lists[section] || [];
        return (
          <div className="profile-section" key={section}>
            <h3>{t.sections[section]} ({rows.length})</h3>
            {rows.length === 0 && !loading && <p>{t.empty}</p>}
            <ul className="profile-rows">
              {rows.map((row) => {
                const label = row.name ?? row.product ?? "";
                const isEditing = editing?.section === section && editing.id === row.id;
                const isAsking = askingDelete?.section === section && askingDelete.id === row.id;
                return (
                  <li key={row.id}>
                    {isEditing ? (
                      <form
                        className="profile-edit"
                        onSubmit={(event) => {
                          event.preventDefault();
                          saveEdit();
                        }}
                      >
                        <label>
                          {t.name}
                          <input value={editing.name} onChange={(e) => setEditing({ ...editing, name: e.target.value })} />
                        </label>
                        {section !== "categories" && (
                          <label>
                            {t.phone}
                            <input value={editing.phone} onChange={(e) => setEditing({ ...editing, phone: e.target.value })} />
                          </label>
                        )}
                        {section === "distributors" && (
                          <label>
                            {t.terms}
                            <input value={editing.terms} onChange={(e) => setEditing({ ...editing, terms: e.target.value })} />
                          </label>
                        )}
                        <button type="submit">{t.save}</button>
                        <button type="button" onClick={() => setEditing(null)}>{t.cancel}</button>
                      </form>
                    ) : isAsking ? (
                      <div className="profile-ask" role="alertdialog" aria-label={`${t.delete}: ${label}`}>
                        <p>{label}: {t.askDelete}</p>
                        <p className="profile-note">{t.askDeleteNote}</p>
                        <button type="button" className="danger" onClick={confirmDelete}>{t.confirmDelete}</button>
                        <button type="button" onClick={() => setAskingDelete(null)}>{t.cancel}</button>
                      </div>
                    ) : (
                      <div className="profile-row">
                        <span>{label}{row.phone ? ` · ${row.phone}` : ""}</span>
                        {EDIT_PATH[section] && (
                          <button
                            type="button"
                            onClick={() => setEditing({
                              section,
                              id: row.id,
                              name: row.name ?? "",
                              phone: row.phone ?? "",
                              terms: row.payment_terms ?? "",
                            })}
                          >
                            {t.edit}
                          </button>
                        )}
                        {/* Deleting is owner-only on the server, so staff do not see the button. */}
                        <OwnerOnly>
                          <button
                            type="button"
                            className="danger"
                            onClick={() => setAskingDelete({ section, id: row.id })}
                          >
                            {t.delete}
                          </button>
                        </OwnerOnly>
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          </div>
        );
      })}

      <TeamPanel lang={lang} />

      <div className="profile-section profile-account">
        <h3>{t.accountTitle}</h3>
        <p className="profile-note">{t.accountNote}</p>
        {!askingAccount ? (
          <button type="button" className="danger" onClick={() => setAskingAccount(true)}>
            {t.accountDelete}
          </button>
        ) : (
          <div className="profile-ask">
            <label>
              {t.password}
              <input type="password" autoComplete="current-password" value={password}
                onChange={(e) => setPassword(e.target.value)} />
            </label>
            <button type="button" className="danger" onClick={deleteAccount}>{t.accountConfirm}</button>
            <button type="button" onClick={() => { setAskingAccount(false); setPassword(""); }}>{t.cancel}</button>
          </div>
        )}
      </div>
    </section>
  );
}