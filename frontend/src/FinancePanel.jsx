import React, { useCallback, useEffect, useState } from "react";
import { API, api, clearToken, errorText, LOGIN_REQUIRED_EVENT, savedToken } from "./api.js";
import { COPY } from "./copy.js";
import { rupees } from "./businessCopy.js";
import { FINANCE } from "./financeCopy.js";

const REMINDER_LANGS = ["en", "hi", "te"];
const EMPTY_EXPENSE = { category: "", amount: "", date: "", note: "" };

// Reads a receipt. The API sends plain text, so this does not use the JSON helper.
async function receiptText(id) {
  const headers = {};
  const token = savedToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  const response = await fetch(`${API}/api/sales/${id}/receipt`, { headers });
  if (response.status === 401) {
    clearToken();
    window.dispatchEvent(new Event(LOGIN_REQUIRED_EVENT));
  }
  if (!response.ok) {
    const error = new Error(`HTTP ${response.status}`);
    error.status = response.status;
    throw error;
  }
  return response.text();
}

// Receipts, shop expenses and payment reminders. Shown on the Khata tab.
export default function FinancePanel({ lang }) {
  const t = FINANCE[lang] || FINANCE.en;
  const errors = COPY[lang] || COPY.en;
  return (
    <section className="finance-panel" aria-label={t.receiptsTitle}>
      <ReceiptsBlock t={t} errors={errors} />
      <ExpensesBlock t={t} errors={errors} />
      <RemindersBlock t={t} errors={errors} lang={lang} />
    </section>
  );
}

function ReceiptsBlock({ t, errors }) {
  const [sales, setSales] = useState([]);
  const [openId, setOpenId] = useState(null);
  const [text, setText] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    api("/api/sales?limit=10")
      .then((rows) => {
        if (active) setSales(rows);
      })
      .catch((err) => {
        if (active) setError(errorText(err, errors));
      });
    return () => {
      active = false;
    };
  }, [errors]);

  async function open(id) {
    setError("");
    setMessage("");
    try {
      setText(await receiptText(id));
      setOpenId(id);
    } catch (err) {
      setError(errorText(err, errors));
    }
  }

  async function copyReceipt() {
    setError("");
    try {
      await navigator.clipboard.writeText(text);
      setMessage(t.copied);
    } catch {
      setError(t.copyFailed);
    }
  }

  return (
    <div className="biz-form finance-block">
      <h3>{t.receiptsTitle}</h3>
      <p className="biz-preview">{t.receiptsHelp}</p>
      {error && <p role="alert" className="notice error">{error}</p>}
      {sales.length === 0 && !error && <p>{t.noSales}</p>}
      <ul className="finance-list">
        {sales.map((sale) => (
          <li key={sale.id}>
            <span>
              {`#${sale.id} · ${sale.customer_name || "—"} · ${rupees(sale.total_paise)}`}
              {sale.voided_at ? " · VOIDED" : ""}
            </span>
            <button type="button" onClick={() => open(sale.id)}>{t.receipt}</button>
          </li>
        ))}
      </ul>
      {openId !== null && (
        <div className="finance-receipt">
          <pre>{text}</pre>
          <button type="button" onClick={copyReceipt}>{t.copy}</button>
        </div>
      )}
      {message && <p role="status" className="notice">{message}</p>}
    </div>
  );
}

function ExpensesBlock({ t, errors }) {
  const [form, setForm] = useState(EMPTY_EXPENSE);
  const [proposal, setProposal] = useState(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [today, setToday] = useState(null);

  const loadToday = useCallback(async () => {
    try {
      setToday(await api("/api/expenses"));
    } catch (err) {
      setError(errorText(err, errors));
    }
  }, [errors]);

  useEffect(() => {
    loadToday();
  }, [loadToday]);

  async function propose(event) {
    event.preventDefault();
    setError("");
    setMessage("");
    if (!form.category.trim() || !(Number(form.amount) > 0)) {
      setError(t.needDetails);
      return;
    }
    setBusy(true);
    try {
      const data = await api("/api/expenses", {
        method: "POST",
        body: {
          category: form.category.trim(),
          amount: Number(form.amount),
          expense_on: form.date || null,
          note: form.note.trim() || null,
        },
      });
      setProposal(data.action);
    } catch (err) {
      setError(errorText(err, errors));
    } finally {
      setBusy(false);
    }
  }

  async function decide(kind) {
    if (!proposal) return;
    setBusy(true);
    setError("");
    setMessage("");
    try {
      if (kind === "confirm") {
        await api(`/api/expenses/actions/${proposal.id}/confirm`, { method: "POST" });
        setMessage(t.saved);
      } else {
        await api(`/api/business/actions/${proposal.id}/cancel`, { method: "POST" });
        setMessage(t.dropped);
      }
      setProposal(null);
      setForm(EMPTY_EXPENSE);
      await loadToday();
    } catch (err) {
      setError(errorText(err, errors));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="biz-form finance-block">
      <h3>{t.expensesTitle}</h3>
      <p className="biz-preview">{t.expensesHelp}</p>
      {error && <p role="alert" className="notice error">{error}</p>}
      <form onSubmit={propose} className="finance-form">
        <label>
          {t.category}
          <input
            value={form.category}
            maxLength={40}
            onChange={(event) => setForm({ ...form, category: event.target.value })}
          />
        </label>
        <label>
          {t.amount}
          <input
            type="number"
            min="0"
            step="0.01"
            value={form.amount}
            onChange={(event) => setForm({ ...form, amount: event.target.value })}
          />
        </label>
        <label>
          {t.date}
          <input
            type="date"
            value={form.date}
            onChange={(event) => setForm({ ...form, date: event.target.value })}
          />
        </label>
        <label>
          {t.note}
          <input
            value={form.note}
            maxLength={200}
            onChange={(event) => setForm({ ...form, note: event.target.value })}
          />
        </label>
        <button type="submit" disabled={busy || proposal !== null}>{t.add}</button>
      </form>
      {proposal && (
        <div className="biz-proposal" role="group" aria-label={t.confirm}>
          <p className="biz-preview">{proposal.preview}</p>
          <div className="biz-actions">
            <button type="button" className="primary" disabled={busy} onClick={() => decide("confirm")}>
              {t.confirm}
            </button>
            <button type="button" disabled={busy} onClick={() => decide("cancel")}>{t.cancel}</button>
          </div>
        </div>
      )}
      {message && <p role="status" className="notice">{message}</p>}
      {today && (
        <>
          <p>{`${t.todayTotal} (${today.day}): ${rupees(today.total_paise)}`}</p>
          {today.expenses.length === 0 && <p>{t.noExpenses}</p>}
          <ul className="finance-list">
            {today.expenses.map((row) => (
              <li key={row.id}>
                {`${row.category} · ${rupees(row.amount_paise)}${row.note ? ` · ${row.note}` : ""}`}
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}

function RemindersBlock({ t, errors, lang }) {
  const [minDays, setMinDays] = useState(0);
  const [rows, setRows] = useState(null);
  const [error, setError] = useState("");
  const reminderLang = REMINDER_LANGS.includes(lang) ? lang : "en";

  useEffect(() => {
    let active = true;
    api(`/api/khata/reminders?min_days=${minDays}&lang=${reminderLang}`)
      .then((data) => {
        if (active) {
          setRows(data);
          setError("");
        }
      })
      .catch((err) => {
        if (active) setError(errorText(err, errors));
      });
    return () => {
      active = false;
    };
  }, [minDays, reminderLang, errors]);

  return (
    <div className="biz-form finance-block">
      <h3>{t.remindersTitle}</h3>
      <p className="biz-preview">{t.remindersHelp}</p>
      <label>
        {t.minDays}
        <input
          type="number"
          min="0"
          max="3650"
          value={minDays}
          onChange={(event) => setMinDays(Math.max(0, Math.min(3650, Number(event.target.value) || 0)))}
        />
      </label>
      {error && <p role="alert" className="notice error">{error}</p>}
      {rows && rows.length === 0 && <p>{t.noReminders}</p>}
      <ul className="finance-list">
        {(rows || []).map((row) => (
          <li key={row.customer_id}>
            <span>
              {`${row.name} · ${t.owes} ${rupees(row.balance_paise)} · ${row.days_waiting} ${t.waiting} ${
                row.waiting_since === "last payment" ? t.lastPayment : t.firstCredit}`}
            </span>
            <small>{row.message}</small>
            {row.whatsapp_url ? (
              <a href={row.whatsapp_url} target="_blank" rel="noopener noreferrer">{t.openWhatsapp}</a>
            ) : (
              <small>{t.noPhone}</small>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}