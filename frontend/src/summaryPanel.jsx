import React, { useCallback, useEffect, useState } from "react";
import "./business.css";
import { api, errorText } from "./api.js";
import { COPY } from "./copy.js";
import { rupees } from "./businessCopy.js";

// Morning and closing summaries: read-only. Nothing here changes stock, money or Khata balances.
const SUMMARY_COPY = {
  en: {
    morning: "Morning",
    closing: "Closing",
    yesterday: "Yesterday",
    today: "Today",
    bills: "Bills",
    total: "Total",
    byMode: "By payment",
    cash: "Cash",
    upi: "UPI",
    credit: "Credit",
    profit: "Gross profit",
    revenue: "Sales",
    cost: "Cost",
    profitEstimate: "Estimate: some sold items have no cost price, so this may be understated.",
    attention: "Needs attention",
    lowStock: "Low stock",
    expiring: "Expiring stock",
    dues: "Supplier dues",
    khata: "Customers who owe",
    loading: "Loading…",
  },
  hi: {
    morning: "सुबह",
    closing: "दिन का अंत",
    yesterday: "कल",
    today: "आज",
    bills: "बिल",
    total: "कुल",
    byMode: "भुगतान के अनुसार",
    cash: "नकद",
    upi: "UPI",
    credit: "उधार",
    profit: "सकल लाभ",
    revenue: "बिक्री",
    cost: "लागत",
    profitEstimate: "अनुमान: कुछ बिके सामान की लागत नहीं है, इसलिए यह कम दिख सकता है।",
    attention: "ध्यान देने लायक",
    lowStock: "कम स्टॉक",
    expiring: "जल्द खत्म होने वाला स्टॉक",
    dues: "डिस्ट्रीब्यूटर बकाया",
    khata: "जिन ग्राहकों पर उधार है",
    loading: "लोड हो रहा है…",
  },
  te: {
    morning: "ఉదయం",
    closing: "ముగింపు",
    yesterday: "నిన్న",
    today: "ఈరోజు",
    bills: "బిల్లులు",
    total: "మొత్తం",
    byMode: "చెల్లింపు రకం ప్రకారం",
    cash: "నగదు",
    upi: "UPI",
    credit: "క్రెడిట్",
    profit: "స్థూల లాభం",
    revenue: "అమ్మకాలు",
    cost: "ఖర్చు",
    profitEstimate: "అంచనా: అమ్మిన కొన్ని వస్తువులకు ధర నమోదు కాలేదు, కాబట్టి ఇది తక్కువగా ఉండవచ్చు.",
    attention: "దృష్టి పెట్టాల్సినవి",
    lowStock: "తక్కువ సరుకు",
    expiring: "గడువు ముగిసే సరుకు",
    dues: "సరఫరాదారు బాకీ",
    khata: "బాకీ ఉన్న కస్టమర్లు",
    loading: "లోడ్ అవుతోంది…",
  },
};

const copyFor = (lang) => SUMMARY_COPY[lang] || SUMMARY_COPY.en;

function Day({ title, summary }) {
  const s = copyFor(summary.lang);
  return (
    <article className="biz-card">
      <h3>{title}</h3>
      <p>{s.bills}: {summary.bills} · {s.total}: {rupees(summary.total_paise)}</p>
      <p>
        {s.byMode}: {s.cash} {rupees(summary.by_mode_paise.cash)} · {s.upi} {rupees(summary.by_mode_paise.upi)} · {s.credit} {rupees(summary.by_mode_paise.credit)}
      </p>
    </article>
  );
}

export default function SummaryPanel({ lang = "en", day }) {
  const s = copyFor(lang);
  const t = COPY[lang] || COPY.en;
  const [kind, setKind] = useState("morning");
  const [data, setData] = useState(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      setError("");
      setData(null);
      const query = day ? `?day=${encodeURIComponent(day)}` : "";
      setData(await api(`/api/summaries/${kind}${query}`));
    } catch (err) {
      setError(errorText(err, t));
    }
  }, [kind, day, t]);

  useEffect(() => {
    load();
  }, [load]);

  const attention = data?.attention?.counts;

  return (
    <section className="biz-summary" aria-label={s.morning}>
      <div className="biz-sections" role="group" aria-label={s.morning}>
        {["morning", "closing"].map((key) => (
          <button key={key} type="button" className={kind === key ? "active" : ""}
            aria-pressed={kind === key} onClick={() => setKind(key)}>
            {s[key]}
          </button>
        ))}
      </div>

      {error && <p className="notice error" role="alert">{error}</p>}
      {!data && !error && <p>{s.loading}</p>}

      {data && data.kind === "morning" && (
        <Day title={s.yesterday} summary={{ ...data.yesterday, lang }} />
      )}

      {data && data.kind === "closing" && (
        <>
          <Day title={s.today} summary={{ ...data.today, lang }} />
          <article className="biz-card">
            <h3>{s.profit}</h3>
            <p><strong>{rupees(data.profit.gross_profit_paise)}</strong></p>
            <p>{s.revenue}: {rupees(data.profit.revenue_paise)} · {s.cost}: {rupees(data.profit.cost_paise)}</p>
            {data.profit.estimated && <p className="notice">{s.profitEstimate}</p>}
          </article>
        </>
      )}

      {data && attention && (
        <article className="biz-card">
          <h3>{s.attention}</h3>
          <p>{s.lowStock}: {attention.low_stock} · {s.expiring}: {attention.expiring}</p>
          <p>{s.dues}: {attention.supplier_dues} · {s.khata}: {attention.khata}</p>
        </article>
      )}
    </section>
  );
}