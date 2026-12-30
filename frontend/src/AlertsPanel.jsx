import React, { useCallback, useEffect, useState } from "react";
import "./business.css";
import { api, errorText } from "./api.js";
import { COPY } from "./copy.js";
import { rupees } from "./businessCopy.js";
import SummaryPanel from "./SummaryPanel.jsx";
import RemindersPanel from "./RemindersPanel.jsx";

// Shop alerts: read-only. Nothing here changes stock, money or Khata balances.
const ALERT_COPY = {
  en: {
    tab: "Alerts",
    title: "Alerts",
    refresh: "Refresh",
    loading: "Loading…",
    none: "Nothing needs attention right now.",
    nothing: "None",
    lowStock: "Low stock",
    reorderAt: "reorder at",
    expiring: "Expiring and expired stock",
    expired: "expired",
    soon: "expires soon",
    dues: "Supplier dues",
    noCost: "Some items have no cost price, so this is understated.",
    khata: "Customers who owe",
    today: "Today",
    bills: "Bills",
    total: "Total",
    outstanding: "Outstanding credit",
  },
  hi: {
    tab: "अलर्ट",
    title: "अलर्ट",
    refresh: "ताज़ा करें",
    loading: "लोड हो रहा है…",
    none: "अभी कुछ भी ध्यान देने लायक नहीं है।",
    nothing: "कुछ नहीं",
    lowStock: "कम स्टॉक",
    reorderAt: "इस पर दोबारा मंगाएँ",
    expiring: "जल्द खत्म होने वाला और खत्म हो चुका स्टॉक",
    expired: "खत्म हो चुका",
    soon: "जल्द खत्म",
    dues: "डिस्ट्रीब्यूटर बकाया",
    noCost: "कुछ सामान की लागत नहीं है, इसलिए यह कम दिख सकता है।",
    khata: "जिन ग्राहकों पर उधार है",
    today: "आज",
    bills: "बिल",
    total: "कुल",
    outstanding: "बकाया उधार",
  },
  te: {
    tab: "హెచ్చరికలు",
    title: "హెచ్చరికలు",
    refresh: "రిఫ్రెష్",
    loading: "లోడ్ అవుతోంది…",
    none: "ప్రస్తుతం దృష్టి పెట్టాల్సినవి ఏమీ లేవు.",
    nothing: "ఏమీ లేదు",
    lowStock: "తక్కువ సరుకు",
    reorderAt: "దీని వద్ద మళ్లీ ఆర్డర్ చేయండి",
    expiring: "త్వరలో గడువు ముగిసే మరియు ముగిసిన సరుకు",
    expired: "గడువు ముగిసింది",
    soon: "త్వరలో గడువు",
    dues: "సరఫరాదారు బాకీ",
    noCost: "కొన్ని వస్తువులకు ధర నమోదు కాలేదు, కాబట్టి ఇది తక్కువగా ఉండవచ్చు.",
    khata: "బాకీ ఉన్న కస్టమర్లు",
    today: "ఈరోజు",
    bills: "బిల్లులు",
    total: "మొత్తం",
    outstanding: "బాకీ క్రెడిట్",
  },
};

const copyFor = (lang) => ALERT_COPY[lang] || ALERT_COPY.en;

// The section button label, in the current language.
export const alertsLabel = (lang) => copyFor(lang).tab;

function Section({ title, empty, items, render }) {
  return (
    <article className="biz-card">
      <h3>{title}</h3>
      {items.length === 0 ? (
        <p>{empty}</p>
      ) : (
        <ul className="biz-list">
          {items.map((item, index) => (
            <li key={index}>{render(item)}</li>
          ))}
        </ul>
      )}
    </article>
  );
}

export default function AlertsPanel({ lang = "en", day }) {
  const a = copyFor(lang);
  const t = COPY[lang] || COPY.en;
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setError("");
      const query = day ? `?day=${encodeURIComponent(day)}` : "";
      setData(await api(`/api/alerts${query}`));
    } catch (err) {
      setError(errorText(err, t));
    } finally {
      setLoading(false);
    }
  }, [day, t]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <div className="biz-panel biz-alerts" aria-label={a.title}>
      <SummaryPanel lang={lang} day={day} />
      <RemindersPanel lang={lang} day={day} />
      <div className="biz-form">
        <button type="button" onClick={load} disabled={loading}>{a.refresh}</button>
      </div>
      {error && <p className="notice error" role="alert">{error}</p>}
      {loading && !data && <p>{a.loading}</p>}

      {data && (
        <>
          {!data.has_alerts && <p>{a.none}</p>}

          <Section
            title={`${a.lowStock} (${data.counts.low_stock})`}
            empty={a.nothing}
            items={data.low_stock}
            render={(row) => `${row.product} · ${row.quantity} ${row.unit} (${a.reorderAt} ${row.reorder_level})`}
          />

          <Section
            title={`${a.expiring} (${data.counts.expiring})`}
            empty={a.nothing}
            items={data.expiring}
            render={(row) => `${row.product} · ${row.expires_on} · ${row.status === "expired" ? a.expired : a.soon}`}
          />

          <article className="biz-card">
            <h3>{`${a.dues} (${data.counts.supplier_dues})`}</h3>
            {data.supplier_dues.length === 0 ? (
              <p>{a.nothing}</p>
            ) : (
              <ul className="biz-list">
                {data.supplier_dues.map((due) => (
                  <li key={due.distributor_id}>
                    <span>{due.name}: {rupees(due.due_paise)}</span>
                    {due.items_without_cost > 0 && <small>{a.noCost}</small>}
                  </li>
                ))}
              </ul>
            )}
          </article>

          <Section
            title={`${a.khata} (${data.counts.khata})`}
            empty={a.nothing}
            items={data.khata}
            render={(row) => `${row.name}: ${rupees(row.balance_paise)}`}
          />

          <article className="biz-card">
            <h3>{a.today}</h3>
            <p>{a.bills}: {data.today.bills} · {a.total}: {rupees(data.today.total_paise)}</p>
            <p>{a.outstanding}: {rupees(data.today.outstanding_credit_paise)}</p>
          </article>
        </>
      )}
    </div>
  );
}