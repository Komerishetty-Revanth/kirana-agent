import React, { useCallback, useEffect, useState } from "react";
import "./business.css";
import { api, errorText } from "./api.js";
import { COPY } from "./copy.js";

// Manual reminders. Saving or marking done changes no stock, money or Khata balances.
const REMINDER_COPY = {
  en: {
    title: "Reminders",
    text: "What to remember",
    due: "Due date",
    add: "Add reminder",
    none: "No open reminders.",
    done: "Done",
    overdue: "Overdue",
    dueLabel: "Due",
    needText: "Write what to remember.",
    needDate: "Choose a due date.",
    added: "Reminder added.",
    completed: "Marked done.",
    loading: "Loading…",
  },
  hi: {
    title: "रिमाइंडर",
    text: "क्या याद रखना है",
    due: "तारीख",
    add: "रिमाइंडर जोड़ें",
    none: "कोई खुला रिमाइंडर नहीं है।",
    done: "हो गया",
    overdue: "समय निकल गया",
    dueLabel: "तारीख",
    needText: "लिखें कि क्या याद रखना है।",
    needDate: "तारीख चुनें।",
    added: "रिमाइंडर जोड़ा गया।",
    completed: "पूरा हुआ।",
    loading: "लोड हो रहा है…",
  },
  te: {
    title: "గుర్తుచేయి",
    text: "ఏమి గుర్తుంచుకోవాలి",
    due: "గడువు తేదీ",
    add: "రిమైండర్ జోడించు",
    none: "తెరిచి ఉన్న రిమైండర్లు లేవు.",
    done: "పూర్తయింది",
    overdue: "గడువు దాటింది",
    dueLabel: "గడువు",
    needText: "ఏమి గుర్తుంచుకోవాలో రాయండి.",
    needDate: "గడువు తేదీ ఎంచుకోండి.",
    added: "రిమైండర్ జోడించబడింది.",
    completed: "పూర్తయినట్లు గుర్తించబడింది.",
    loading: "లోడ్ అవుతోంది…",
  },
};

const copyFor = (lang) => REMINDER_COPY[lang] || REMINDER_COPY.en;

export default function RemindersPanel({ lang = "en", day }) {
  const r = copyFor(lang);
  const t = COPY[lang] || COPY.en;
  const [items, setItems] = useState(null);
  const [text, setText] = useState("");
  const [dueOn, setDueOn] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      setError("");
      const query = day ? `?day=${encodeURIComponent(day)}` : "";
      const result = await api(`/api/reminders${query}`);
      setItems(result.reminders);
    } catch (err) {
      setError(errorText(err, t));
    }
  }, [day, t]);

  useEffect(() => {
    load();
  }, [load]);

  const add = async (event) => {
    event.preventDefault();
    if (!text.trim()) {
      setError(r.needText);
      return;
    }
    if (!dueOn) {
      setError(r.needDate);
      return;
    }
    setError("");
    setMessage("");
    try {
      await api("/api/reminders", { method: "POST", body: { text: text.trim(), due_on: dueOn } });
      setText("");
      setDueOn("");
      setMessage(r.added);
      await load();
    } catch (err) {
      setError(errorText(err, t));
    }
  };

  const markDone = async (id) => {
    setError("");
    setMessage("");
    try {
      await api(`/api/reminders/${id}/done`, { method: "POST" });
      setMessage(r.completed);
      await load();
    } catch (err) {
      setError(errorText(err, t));
    }
  };

  return (
    <section className="biz-reminders" aria-label={r.title}>
      <h3>{r.title}</h3>
      <form className="biz-form" onSubmit={add}>
        <input aria-label={r.text} placeholder={r.text} value={text} maxLength={200}
          onChange={(e) => setText(e.target.value)} />
        <input aria-label={r.due} type="date" value={dueOn}
          onChange={(e) => setDueOn(e.target.value)} />
        <button type="submit">{r.add}</button>
      </form>

      {error && <p className="notice error" role="alert">{error}</p>}
      {message && <p className="notice" role="status">{message}</p>}
      {items === null && !error && <p>{r.loading}</p>}
      {items && items.length === 0 && <p>{r.none}</p>}

      {items && items.length > 0 && (
        <ul className="biz-list">
          {items.map((item) => (
            <li key={item.id}>
              <span>
                {item.text} · {r.dueLabel} {item.due_on}{item.overdue ? ` · ${r.overdue}` : ""}
              </span>
              <button type="button" onClick={() => markDone(item.id)}>{r.done}</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}