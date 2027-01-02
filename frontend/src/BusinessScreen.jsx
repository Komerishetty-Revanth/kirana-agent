import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import "./business.css";
import { api, downloadFile, errorText } from "./api.js";
import { COPY } from "./copy.js";
import { BIZ, rupees, toNumber } from "./businessCopy.js";
import AlertsPanel, { alertsLabel } from "./AlertsPanel.jsx";
import OwnerOnly from "./OwnerOnly.jsx";
import FinancePanel from "./FinancePanel.jsx";

const SECTIONS = ["bill", "alerts", "stock", "khata", "dues", "reports", "settings"];

// Shared text for this screen and the shop-wide error messages in the current language.
const LangContext = createContext({ b: BIZ.en, t: COPY.en });
const useLang = () => useContext(LangContext);

export default function BusinessScreen({ lang }) {
  const value = { b: BIZ[lang] || BIZ.en, t: COPY[lang] || COPY.en };
  const [section, setSection] = useState("bill");
  const [attention, setAttention] = useState(0);
  const { b } = value;

  // Open alerts are counted on the Alerts tab, so the owner sees them without opening it.
  useEffect(() => {
    let active = true;
    api("/api/alerts")
      .then((data) => {
        if (active) setAttention(Object.values(data.counts || {}).reduce((sum, n) => sum + n, 0));
      })
      .catch(() => {
        if (active) setAttention(0);
      });
    return () => {
      active = false;
    };
  }, [section]);
  return (
    <LangContext.Provider value={value}>
      <section className="biz-screen" aria-label={b.title}>
        <h2>{b.title}</h2>
        <div className="biz-sections" role="group" aria-label={b.title}>
          {SECTIONS.map((key) => (
            <button
              key={key}
              type="button"
              className={section === key ? "active" : ""}
              aria-pressed={section === key}
              onClick={() => setSection(key)}
            >
              {key === "alerts"
                ? (attention ? `${alertsLabel(lang)} (${attention})` : alertsLabel(lang))
                : b.sections[key]}
            </button>
          ))}
        </div>
        {section === "bill" && <BillPanel />}
        {section === "alerts" && <AlertsPanel lang={lang} />}
        {section === "stock" && <PurchasePanel />}
        {section === "khata" && <KhataPanel />}
        {section === "dues" && <DuesPanel />}
        {section === "reports" && <ReportsPanel />}
        {section === "settings" && <SettingsPanel />}
        {section === "khata" && <FinancePanel lang={lang} />}
      </section>
    </LangContext.Provider>
  );
}

// Loads one GET path. Pass null to load nothing yet.
function useData(path) {
  const { t } = useLang();
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const reload = useCallback(async () => {
    if (!path) return;
    try {
      setError("");
      setData(await api(path));
    } catch (err) {
      setError(errorText(err, t));
    }
  }, [path, t]);
  useEffect(() => {
    reload();
  }, [reload]);
  return { data, error, reload };
}

// Error text for a failed request, in the current language.
function useFail() {
  const { t } = useLang();
  return useCallback((err) => errorText(err, t), [t]);
}

function Notice({ text, kind = "" }) {
  if (!text) return null;
  return <p className={`notice ${kind}`.trim()} role={kind === "error" ? "alert" : "status"}>{text}</p>;
}

// Confirm / cancel card for a pending bill, payment, supplier payment or purchase.
function ProposalCard({ action, onDone, onError }) {
  const { b } = useLang();
  const fail = useFail();
  const [busy, setBusy] = useState(false);

  const run = async (kind) => {
    setBusy(true);
    try {
      if (kind === "confirm") {
        const result = await api(`/api/business/actions/${action.id}/confirm`, { method: "POST" });
        onDone(result, "saved");
      } else {
        await api(`/api/business/actions/${action.id}/cancel`, { method: "POST" });
        onDone(null, "cancelled");
      }
    } catch (err) {
      onError(fail(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="biz-proposal" role="group" aria-label={b.confirm}>
      <p className="biz-preview">{action.preview}</p>
      <div className="biz-actions">
        <button type="button" className="primary" disabled={busy} onClick={() => run("confirm")}>
          {b.confirm}
        </button>
        <button type="button" disabled={busy} onClick={() => run("cancel")}>
          {b.cancel}
        </button>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ bill
function BillPanel() {
  const { b } = useLang();
  const fail = useFail();
  const products = useData("/api/products");
  const customers = useData("/api/customers");
  const [product, setProduct] = useState("");
  const [qty, setQty] = useState("");
  const [price, setPrice] = useState("");
  const [lines, setLines] = useState([]);
  const [discount, setDiscount] = useState("");
  const [mode, setMode] = useState("cash");
  const [customerId, setCustomerId] = useState("");
  const [paidNow, setPaidNow] = useState("");
  const [proposal, setProposal] = useState(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const addLine = (event) => {
    event.preventDefault();
    const quantity = toNumber(qty);
    if (!product) {
      setError(b.pickProduct);
      return;
    }
    if (!(quantity > 0)) {
      setError(b.needQty);
      return;
    }
    const line = { product, qty: quantity };
    const unitPrice = toNumber(price);
    if (!Number.isNaN(unitPrice)) line.price = unitPrice;
    setLines((current) => [...current, line]);
    setQty("");
    setPrice("");
    setError("");
  };

  const review = async () => {
    if (!lines.length) return;
    setError("");
    setMessage("");
    try {
      const result = await api("/api/bills", {
        method: "POST",
        body: {
          lines,
          discount: toNumber(discount) || 0,
          payment_mode: mode,
          customer_id: customerId ? Number(customerId) : null,
          paid: mode === "credit" ? toNumber(paidNow) || 0 : null,
        },
      });
      setProposal(result.action);
    } catch (err) {
      setError(fail(err));
    }
  };

  const finish = (result, outcome) => {
    setProposal(null);
    if (outcome === "saved") {
      setLines([]);
      setDiscount("");
      setPaidNow("");
      setMessage(b.saved);
    } else {
      setMessage(b.cancelled);
    }
  };

  return (
    <div className="biz-panel">
      <form className="biz-form" onSubmit={addLine}>
        <select aria-label={b.product} value={product} onChange={(e) => setProduct(e.target.value)}>
          <option value="">—</option>
          {(products.data || []).map((p) => (
            <option key={p.id} value={p.name}>{p.name}</option>
          ))}
        </select>
        <input aria-label={b.qty} inputMode="decimal" placeholder={b.qty} value={qty}
          onChange={(e) => setQty(e.target.value)} />
        <input aria-label={b.price} inputMode="decimal" placeholder={b.price} value={price}
          onChange={(e) => setPrice(e.target.value)} />
        <button type="submit">{b.addLine}</button>
      </form>

      <h3>{b.lines}</h3>
      {lines.length === 0 && <p>{b.noLines}</p>}
      <ul className="biz-list">
        {lines.map((line, index) => (
          <li key={`${line.product}-${index}`}>
            <span>{line.qty} {line.product}{line.price !== undefined ? ` @ ${line.price}` : ""}</span>
            <button type="button" onClick={() => setLines((current) => current.filter((_, i) => i !== index))}>
              {b.remove}
            </button>
          </li>
        ))}
      </ul>

      <div className="biz-form">
        <input aria-label={b.discount} inputMode="decimal" placeholder={b.discount} value={discount}
          onChange={(e) => setDiscount(e.target.value)} />
        <select aria-label={b.payment} value={mode} onChange={(e) => setMode(e.target.value)}>
          <option value="cash">{b.cash}</option>
          <option value="upi">{b.upi}</option>
          <option value="credit">{b.credit}</option>
        </select>
        <select aria-label={b.customer} value={customerId} onChange={(e) => setCustomerId(e.target.value)}>
          <option value="">—</option>
          {(customers.data || []).map((c) => (
            <option key={c.id} value={c.id}>{c.name}</option>
          ))}
        </select>
        {mode === "credit" && (
          <input aria-label={b.paidNow} inputMode="decimal" placeholder={b.paidNow} value={paidNow}
            onChange={(e) => setPaidNow(e.target.value)} />
        )}
      </div>

      <button type="button" className="primary" disabled={!lines.length} onClick={review}>
        {b.reviewBill}
      </button>

      <Notice text={error} kind="error" />
      <Notice text={message} />
      {proposal && <ProposalCard action={proposal} onDone={finish} onError={setError} />}
    </div>
  );
}

// ------------------------------------------------------------------ stock in (supplier bill)
const MAX_PHOTO_BYTES = 8 * 1024 * 1024;

const blankLine = () => ({ product: "", qty: "", unit: "", rate: "", sellingPrice: "", status: "manual", note: "" });

// A line the bill reader found. Its numbers are shown for checking, never saved on their own.
const lineFromBill = (line) => ({
  product: line.product || "",
  qty: line.qty != null ? String(line.qty) : "",
  unit: "",
  rate: line.rate != null ? String(line.rate) : "",
  sellingPrice: line.selling_price != null ? String(line.selling_price) : "",
  status: line.status,
  note: (line.reasons || []).join("; "),
});

function PurchasePanel() {
  const { b } = useLang();
  const fail = useFail();
  const products = useData("/api/products");
  const [lines, setLines] = useState([]);
  const [supplier, setSupplier] = useState("");
  const [reading, setReading] = useState(false);
  const [readText, setReadText] = useState("");
  const [proposal, setProposal] = useState(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const recent = useData("/api/purchases/recent?limit=10");
  const [voidProposal, setVoidProposal] = useState(null);
  const [voidMessage, setVoidMessage] = useState("");
  const [voidError, setVoidError] = useState("");

  const askVoidPurchase = async (purchaseId) => {
    setVoidError("");
    setVoidMessage("");
    try {
      const result = await api(`/api/purchases/${purchaseId}/void`, { method: "POST" });
      setVoidProposal(result.action);
    } catch (err) {
      setVoidError(fail(err));
    }
  };

  const finishVoid = (result, outcome) => {
    setVoidProposal(null);
    if (outcome === "saved") {
      setVoidMessage(b.saved);
      recent.reload();
    } else {
      setVoidMessage(b.cancelled);
    }
  };

  const updateLine = (index, change) =>
    setLines((current) => current.map((line, i) => (i === index ? { ...line, ...change } : line)));

  const removeLine = (index) => setLines((current) => current.filter((_, i) => i !== index));

  const onPhoto = (event) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    if (!file.type.startsWith("image/")) {
      setError(b.photoReadError);
      return;
    }
    if (file.size > MAX_PHOTO_BYTES) {
      setError(b.photoTooLarge);
      return;
    }
    const reader = new FileReader();
    reader.onerror = () => setError(b.photoReadError);
    reader.onload = async () => {
      setError("");
      setMessage("");
      setProposal(null);
      setReading(true);
      try {
        const result = await api("/api/purchases/read", {
          method: "POST",
          body: { image_base64: String(reader.result || "") },
        });
        setReadText(result.text || "");
        const found = (result.lines || []).map(lineFromBill);
        setLines((current) => [...current, ...found]);
        setMessage(b.readDone.replace("{count}", String(found.length)));
      } catch (err) {
        setError(fail(err));
      } finally {
        setReading(false);
      }
    };
    reader.readAsDataURL(file);
  };

  // Turns the editable rows into the API shape. Blank cost or selling price means "not given".
  const review = async () => {
    setError("");
    setMessage("");
    const payload = [];
    for (const [index, line] of lines.entries()) {
      const label = index + 1;
      if (!line.product.trim()) {
        setError(`${b.lineNeedsProduct} (${label})`);
        return;
      }
      const quantity = toNumber(line.qty);
      if (!(quantity > 0)) {
        setError(`${b.needQty} (${label})`);
        return;
      }
      const item = { product: line.product.trim(), qty: quantity };
      const rate = toNumber(line.rate);
      if (!Number.isNaN(rate)) item.rate = rate;
      const selling = toNumber(line.sellingPrice);
      if (!Number.isNaN(selling)) item.selling_price = selling;
      if (line.unit.trim()) item.unit = line.unit.trim();
      payload.push(item);
    }
    if (!payload.length) {
      setError(b.noPurchaseLines);
      return;
    }
    try {
      const result = await api("/api/purchases", {
        method: "POST",
        body: { lines: payload, supplier: supplier.trim() || null },
      });
      setProposal(result.action);
    } catch (err) {
      setError(fail(err));
    }
  };

  const finish = (result, outcome) => {
    setProposal(null);
    if (outcome === "saved") {
      setLines([]);
      setSupplier("");
      setReadText("");
      setMessage(b.saved);
      recent.reload();
    } else {
      setMessage(b.cancelled);
    }
  };

  return (
    <div className="biz-panel">
      <div className="biz-form">
        <input type="file" accept="image/*" aria-label={b.choosePhoto} disabled={reading} onChange={onPhoto} />
        <input aria-label={b.supplier} placeholder={b.supplier} value={supplier}
          onChange={(e) => setSupplier(e.target.value)} />
        <button type="button" onClick={() => setLines((current) => [...current, blankLine()])}>
          {b.addLine}
        </button>
      </div>
      {reading && <p>{b.reading}</p>}
      <Notice text={message} />
      <datalist id="biz-product-names">
        {(products.data || []).map((p) => <option key={p.id} value={p.name} />)}
      </datalist>

      {lines.length === 0 && <p>{b.noPurchaseLines}</p>}
      <ul className="biz-list biz-purchase-lines">
        {lines.map((line, index) => {
          const n = index + 1;
          return (
            <li key={index} className="biz-purchase-row">
              <div className="biz-form">
                <input aria-label={`${b.product} ${n}`} list="biz-product-names" placeholder={b.product}
                  value={line.product} onChange={(e) => updateLine(index, { product: e.target.value })} />
                <input aria-label={`${b.qty} ${n}`} inputMode="decimal" placeholder={b.qty} value={line.qty}
                  onChange={(e) => updateLine(index, { qty: e.target.value })} />
                <input aria-label={`${b.unitOptional} ${n}`} placeholder={b.unitOptional} value={line.unit}
                  onChange={(e) => updateLine(index, { unit: e.target.value })} />
                <input aria-label={`${b.rate} ${n}`} inputMode="decimal" placeholder={b.rate} value={line.rate}
                  onChange={(e) => updateLine(index, { rate: e.target.value })} />
                <input aria-label={`${b.sellingPrice} ${n}`} inputMode="decimal" placeholder={b.sellingPrice}
                  value={line.sellingPrice} onChange={(e) => updateLine(index, { sellingPrice: e.target.value })} />
                <button type="button" onClick={() => removeLine(index)}>{b.remove}</button>
              </div>
              {line.status === "check" && <small>{b.checkLine}{line.note ? ` (${line.note})` : ""}</small>}
              {line.status === "new_product" && <small>{b.newProductLine}</small>}
            </li>
          );
        })}
      </ul>

      {readText && (
        <details>
          <summary>{b.readTextToggle}</summary>
          <pre className="biz-read-text">{readText}</pre>
        </details>
      )}

      <p className="muted">{b.purchaseHint}</p>
      <button type="button" className="primary" disabled={!lines.length || reading} onClick={review}>
        {b.reviewPurchase}
      </button>
      <Notice text={error} kind="error" />
      {proposal && <ProposalCard action={proposal} onDone={finish} onError={setError} />}

      <Block title={b.recentPurchases} state={recent}>
        {(recent.data || []).length === 0 && <p>{b.none}</p>}
        <ul className="biz-list">
          {(recent.data || []).map((p) => (
            <li key={p.id}>
              <span>
                {`#${p.id} · ${p.supplier || "—"} · ${p.lines.map((l) => `${l.product} ${l.qty} ${l.unit}`).join(", ")}`}
                {p.voided_at ? ` · ${b.voided}` : ""}
              </span>
              {!p.voided_at && (
                <OwnerOnly>
                  <button type="button" onClick={() => askVoidPurchase(p.id)}>{b.voidPurchase}</button>
                </OwnerOnly>
              )}
            </li>
          ))}
        </ul>
        <Notice text={voidError} kind="error" />
        <Notice text={voidMessage} />
        {voidProposal && <ProposalCard action={voidProposal} onDone={finishVoid} onError={setVoidError} />}
      </Block>
    </div>
  );
}

// ------------------------------------------------------------------ khata
function KhataPanel() {
  const { b } = useLang();
  const fail = useFail();
  const customers = useData("/api/customers");
  const [selected, setSelected] = useState(null);
  const statement = useData(selected ? `/api/customers/${selected}/statement` : null);
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");
  const [proposal, setProposal] = useState(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const addCustomer = async (event) => {
    event.preventDefault();
    if (!name.trim()) {
      setError(b.customerName);
      return;
    }
    setError("");
    try {
      await api("/api/customers", {
        method: "POST",
        body: { name: name.trim(), phone: phone.trim() || null },
      });
      setName("");
      setPhone("");
      setMessage(b.saved);
      customers.reload();
    } catch (err) {
      setError(fail(err));
    }
  };

  const takePayment = async () => {
    const value = toNumber(amount);
    if (!selected) {
      setError(b.noCustomers);
      return;
    }
    if (!(value > 0)) {
      setError(b.needAmount);
      return;
    }
    setError("");
    try {
      const result = await api("/api/khata/payments", {
        method: "POST",
        body: { customer_id: selected, amount: value, note: note.trim() || null },
      });
      setProposal(result.action);
    } catch (err) {
      setError(fail(err));
    }
  };

  const askVoidPayment = async (entryId) => {
    setError("");
    setMessage("");
    try {
      const result = await api(`/api/khata/entries/${entryId}/void`, { method: "POST" });
      setProposal(result.action);
    } catch (err) {
      setError(fail(err));
    }
  };

  const finish = (result, outcome) => {
    setProposal(null);
    if (outcome === "saved") {
      setAmount("");
      setNote("");
      setMessage(b.saved);
      customers.reload();
      statement.reload();
    } else {
      setMessage(b.cancelled);
    }
  };

  return (
    <div className="biz-panel">
      <form className="biz-form" onSubmit={addCustomer}>
        <input aria-label={b.customerName} placeholder={b.customerName} value={name}
          onChange={(e) => setName(e.target.value)} />
        <input aria-label={b.phone} inputMode="tel" placeholder={b.phone} value={phone}
          onChange={(e) => setPhone(e.target.value)} />
        <button type="submit">{b.addCustomer}</button>
      </form>

      <Notice text={customers.error} kind="error" />
      {customers.data && customers.data.length === 0 && <p>{b.noCustomers}</p>}
      <ul className="biz-list">
        {(customers.data || []).map((c) => (
          <li key={c.id}>
            <button type="button" className={selected === c.id ? "active" : ""}
              onClick={() => setSelected(c.id)}>
              {c.name}
            </button>
            <span>{c.balance_paise > 0 ? `${b.owes} ${rupees(c.balance_paise)}` : b.balanceNone}</span>
          </li>
        ))}
      </ul>

      {selected && (
        <div className="biz-card">
          <h3>{b.statement}</h3>
          <Notice text={statement.error} kind="error" />
          {statement.data && (
            <>
              <p>{b.running}: <strong>{rupees(statement.data.balance_paise)}</strong></p>
              <ul className="biz-list">
                {statement.data.entries.map((e) => (
                  <li key={e.id} className={e.voided ? "biz-voided" : undefined}>
                    <span>
                      {e.kind === "credit" ? "+" : "−"} {rupees(e.amount_paise)}
                      {e.voided ? ` · ${b.voided}` : ""}
                    </span>
                    <span>{e.voided ? "—" : rupees(e.running_balance_paise)}</span>
                    {e.kind === "payment" && !e.voided && (
                      <OwnerOnly>
                        <button type="button" onClick={() => askVoidPayment(e.id)}>{b.voidPayment}</button>
                      </OwnerOnly>
                    )}
                  </li>
                ))}
              </ul>
            </>
          )}
          <div className="biz-form">
            <input aria-label={b.amount} inputMode="decimal" placeholder={b.amount} value={amount}
              onChange={(e) => setAmount(e.target.value)} />
            <input aria-label={b.note} placeholder={b.note} value={note}
              onChange={(e) => setNote(e.target.value)} />
            <button type="button" onClick={takePayment}>{b.takePayment}</button>
          </div>
        </div>
      )}

      <Notice text={error} kind="error" />
      <Notice text={message} />
      {proposal && <ProposalCard action={proposal} onDone={finish} onError={setError} />}
    </div>
  );
}

// ------------------------------------------------------------------ supplier dues
function DuesPanel() {
  const { b } = useLang();
  const fail = useFail();
  const dues = useData("/api/supplier-dues");
  const [amounts, setAmounts] = useState({});
  const [proposal, setProposal] = useState(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const pay = async (distributorId) => {
    const value = toNumber(amounts[distributorId]);
    if (!(value > 0)) {
      setError(b.needAmount);
      return;
    }
    setError("");
    try {
      const result = await api("/api/supplier-payments", {
        method: "POST",
        body: { distributor_id: distributorId, amount: value },
      });
      setProposal(result.action);
    } catch (err) {
      setError(fail(err));
    }
  };

  const finish = (result, outcome) => {
    setProposal(null);
    if (outcome === "saved") {
      setAmounts({});
      setMessage(b.saved);
      dues.reload();
    } else {
      setMessage(b.cancelled);
    }
  };

  return (
    <div className="biz-panel">
      <Notice text={dues.error} kind="error" />
      {dues.data && dues.data.length === 0 && <p>{b.noDues}</p>}
      <ul className="biz-list biz-dues">
        {(dues.data || []).map((d) => (
          <li key={d.distributor_id}>
            <div>
              <strong>{d.name}</strong>
              <div>{b.dueTo}: {rupees(d.due_paise)}</div>
              {d.items_without_cost > 0 && <small>{b.noCost}</small>}
            </div>
            <div className="biz-form">
              <input aria-label={`${b.amount} ${d.name}`} inputMode="decimal" placeholder={b.amount}
                value={amounts[d.distributor_id] ?? ""}
                onChange={(e) => setAmounts({ ...amounts, [d.distributor_id]: e.target.value })} />
              <button type="button" onClick={() => pay(d.distributor_id)}>{b.payDistributor}</button>
            </div>
          </li>
        ))}
      </ul>

      <Notice text={error} kind="error" />
      <Notice text={message} />
      {proposal && <ProposalCard action={proposal} onDone={finish} onError={setError} />}
    </div>
  );
}

// ------------------------------------------------------------------ reports
function Block({ title, state, children }) {
  const { b } = useLang();
  return (
    <article className="biz-card">
      <h3>{title}</h3>
      <Notice text={state.error} kind="error" />
      {!state.data && !state.error && <p>{b.loading}</p>}
      {state.data && children}
    </article>
  );
}

function Rows({ rows, render }) {
  const { b } = useLang();
  if (!rows || rows.length === 0) return <p>{b.none}</p>;
  return (
    <ul className="biz-list">
      {rows.map((row, index) => <li key={index}>{render(row)}</li>)}
    </ul>
  );
}

function ReportsPanel() {
  const { b } = useLang();
  const fail = useFail();
  const summary = useData("/api/sales/summary");
  const profit = useData("/api/reports/profit");
  const top = useData("/api/reports/top-products");
  const slow = useData("/api/reports/slow-moving");
  const expiring = useData("/api/expiry/soon?days=7");
  const recent = useData("/api/sales?limit=20");
  const [voidProposal, setVoidProposal] = useState(null);
  const [voidMessage, setVoidMessage] = useState("");
  const [voidError, setVoidError] = useState("");

  const askVoid = async (saleId) => {
    setVoidError("");
    setVoidMessage("");
    try {
      const result = await api(`/api/sales/${saleId}/void`, { method: "POST" });
      setVoidProposal(result.action);
    } catch (err) {
      setVoidError(fail(err));
    }
  };

  const finishVoid = (result, outcome) => {
    setVoidProposal(null);
    if (outcome === "saved") {
      setVoidMessage(b.saved);
      summary.reload();
      profit.reload();
      top.reload();
      slow.reload();
      recent.reload();
    } else {
      setVoidMessage(b.cancelled);
    }
  };

  return (
    <div className="biz-reports">
      <Block title={b.today} state={summary}>
        {summary.data && (
          <>
            <p>{b.bills}: {summary.data.bills} · {b.total}: {rupees(summary.data.total_paise)}</p>
            <p>{b.byMode}: {b.cash} {rupees(summary.data.by_mode_paise.cash)} · {b.upi} {rupees(summary.data.by_mode_paise.upi)} · {b.credit} {rupees(summary.data.by_mode_paise.credit)}</p>
            <p>{b.outstanding}: {rupees(summary.data.outstanding_credit_paise)}</p>
          </>
        )}
      </Block>

      <Block title={b.profit} state={profit}>
        {profit.data && (
          <>
            <p><strong>{rupees(profit.data.gross_profit_paise)}</strong></p>
            {profit.data.estimated && <Notice text={b.profitEstimate} />}
          </>
        )}
      </Block>

      <Block title={b.top} state={top}>
        <Rows rows={top.data} render={(r) => `${r.product} · ${r.qty} ${r.unit} · ${rupees(r.revenue_paise)}`} />
      </Block>

      <Block title={b.slow} state={slow}>
        <Rows rows={slow.data} render={(r) => `${r.product} · ${r.quantity} ${r.unit}`} />
      </Block>

      <Block title={b.expiring} state={expiring}>
        <Rows rows={expiring.data} render={(r) => `${r.product} · ${r.expires_on} · ${r.status === "expired" ? b.expired : b.expiring}`} />
      </Block>

      <Block title={b.recentSales} state={recent}>
        {(recent.data || []).length === 0 && <p>{b.none}</p>}
        <ul className="biz-list">
          {(recent.data || []).map((r) => (
            <li key={r.id}>
              <span>
                {`${(r.created_at || "").slice(0, 16)} · ${r.customer_name || "—"} · ${rupees(r.total_paise)} · ${r.payment_mode} · ${(r.items || []).map((i) => `${i.product} ${i.qty}`).join(", ")}`}
                {r.voided_at ? ` · ${b.voided}` : ""}
              </span>
              {!r.voided_at && (
                <OwnerOnly>
                  <button type="button" onClick={() => askVoid(r.id)}>{b.voidSale}</button>
                </OwnerOnly>
              )}
            </li>
          ))}
        </ul>
        <Notice text={voidError} kind="error" />
        <Notice text={voidMessage} />
        {voidProposal && <ProposalCard action={voidProposal} onDone={finishVoid} onError={setVoidError} />}
      </Block>
    </div>
  );
}

// ------------------------------------------------------------------ prices and settings
function SettingsPanel() {
  const { b } = useLang();
  const products = useData("/api/products");
  const prices = useData("/api/prices");
  const aliases = useData("/api/aliases");
  const units = useData("/api/unit-conversions");
  const [message, setMessage] = useState("");

  const saved = () => {
    setMessage(b.saved);
    prices.reload();
    aliases.reload();
    units.reload();
  };

  const productList = products.data || [];
  return (
    <div className="biz-panel">
      <Notice text={message} />
      <OwnerOnly>
        <BackupButton />
      </OwnerOnly>
      <PriceForm products={productList} onSaved={saved} />
      <Rows rows={prices.data} render={(p) =>
        `${p.product}: ${p.price_paise == null ? "—" : rupees(p.price_paise)}${p.cost_paise == null ? "" : ` · ${b.setCost}: ${rupees(p.cost_paise)}`}`} />

      <AliasForm products={productList} onSaved={saved} />
      <Rows rows={aliases.data} render={(a) => `${a.alias} ${b.aliasOf} ${a.product}`} />

      <UnitForm products={productList} onSaved={saved} />
      <Rows rows={units.data} render={(u) => `${u.product}: 1 ${u.from_unit} = ${u.factor} ${u.base_unit}`} />

      <ExpiryForm products={productList} onSaved={saved} />
    </div>
  );
}

// Saves a copy of the whole database to the owner's downloads. Changes nothing in the shop.
function BackupButton() {
  const { b } = useLang();
  const fail = useFail();
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const download = async () => {
    setError("");
    setMessage("");
    const day = new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
    try {
      await downloadFile("/api/backup", `kirana-backup-${day}.db`);
      setMessage(b.backupDone);
    } catch (err) {
      setError(fail(err));
    }
  };

  return (
    <div className="biz-form">
      <button type="button" onClick={download}>{b.backupButton}</button>
      <Notice text={message} />
      <Notice text={error} kind="error" />
    </div>
  );
}

function ProductSelect({ products, value, onChange }) {
  const { b } = useLang();
  return (
    <select aria-label={b.product2} value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">—</option>
      {products.map((p) => <option key={p.id} value={p.name}>{p.name}</option>)}
    </select>
  );
}

function PriceForm({ products, onSaved }) {
  const { b } = useLang();
  const fail = useFail();
  const [product, setProduct] = useState("");
  const [price, setPrice] = useState("");
  const [cost, setCost] = useState("");
  const [error, setError] = useState("");

  const save = async (kind) => {
    const value = toNumber(kind === "price" ? price : cost);
    if (!product) {
      setError(b.pickProduct);
      return;
    }
    if (!(value >= 0)) {
      setError(b.needAmount);
      return;
    }
    setError("");
    try {
      await api(kind === "price" ? "/api/prices" : "/api/costs", {
        method: "POST",
        body: kind === "price" ? { product, price: value } : { product, cost: value },
      });
      setPrice("");
      setCost("");
      onSaved();
    } catch (err) {
      setError(fail(err));
    }
  };

  return (
    <div className="biz-form">
      <ProductSelect products={products} value={product} onChange={setProduct} />
      <input aria-label={b.setPrice} inputMode="decimal" placeholder={b.setPrice} value={price}
        onChange={(e) => setPrice(e.target.value)} />
      <button type="button" onClick={() => save("price")}>{b.setPrice}</button>
      <input aria-label={b.setCost} inputMode="decimal" placeholder={b.setCost} value={cost}
        onChange={(e) => setCost(e.target.value)} />
      <button type="button" onClick={() => save("cost")}>{b.setCost}</button>
      <Notice text={error} kind="error" />
    </div>
  );
}

function AliasForm({ products, onSaved }) {
  const { b } = useLang();
  const fail = useFail();
  const [alias, setAlias] = useState("");
  const [product, setProduct] = useState("");
  const [error, setError] = useState("");

  const save = async (event) => {
    event.preventDefault();
    if (!alias.trim()) {
      setError(b.alias);
      return;
    }
    if (!product) {
      setError(b.pickProduct);
      return;
    }
    setError("");
    try {
      await api("/api/aliases", { method: "POST", body: { alias: alias.trim(), product } });
      setAlias("");
      onSaved();
    } catch (err) {
      setError(fail(err));
    }
  };

  return (
    <form className="biz-form" onSubmit={save}>
      <input aria-label={b.alias} placeholder={b.alias} value={alias}
        onChange={(e) => setAlias(e.target.value)} />
      <ProductSelect products={products} value={product} onChange={setProduct} />
      <button type="submit">{b.save}</button>
      <Notice text={error} kind="error" />
    </form>
  );
}

function UnitForm({ products, onSaved }) {
  const { b } = useLang();
  const fail = useFail();
  const [product, setProduct] = useState("");
  const [unit, setUnit] = useState("");
  const [factor, setFactor] = useState("");
  const [error, setError] = useState("");

  const save = async (event) => {
    event.preventDefault();
    const value = toNumber(factor);
    if (!product) {
      setError(b.pickProduct);
      return;
    }
    if (!unit.trim()) {
      setError(b.unitName);
      return;
    }
    if (!(value > 0)) {
      setError(b.needAmount);
      return;
    }
    setError("");
    try {
      await api("/api/unit-conversions", {
        method: "POST",
        body: { product, from_unit: unit.trim(), factor: value },
      });
      setUnit("");
      setFactor("");
      onSaved();
    } catch (err) {
      setError(fail(err));
    }
  };

  return (
    <form className="biz-form" onSubmit={save}>
      <ProductSelect products={products} value={product} onChange={setProduct} />
      <input aria-label={b.unitName} placeholder={b.unitName} value={unit}
        onChange={(e) => setUnit(e.target.value)} />
      <input aria-label={b.unitFactor} inputMode="decimal" placeholder={b.unitFactor} value={factor}
        onChange={(e) => setFactor(e.target.value)} />
      <button type="submit">{b.save}</button>
      <Notice text={error} kind="error" />
    </form>
  );
}

function ExpiryForm({ products, onSaved }) {
  const { b } = useLang();
  const fail = useFail();
  const [product, setProduct] = useState("");
  const [date, setDate] = useState("");
  const [error, setError] = useState("");

  const save = async (event) => {
    event.preventDefault();
    if (!product) {
      setError(b.pickProduct);
      return;
    }
    if (!date) {
      setError(b.expiryDate);
      return;
    }
    setError("");
    try {
      await api("/api/expiry", { method: "POST", body: { product, expires_on: date } });
      setDate("");
      onSaved();
    } catch (err) {
      setError(fail(err));
    }
  };

  return (
    <form className="biz-form" onSubmit={save}>
      <ProductSelect products={products} value={product} onChange={setProduct} />
      <input aria-label={b.expiryDate} type="date" value={date}
        onChange={(e) => setDate(e.target.value)} />
      <button type="submit">{b.save}</button>
      <Notice text={error} kind="error" />
    </form>
  );
}