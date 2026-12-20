import React, { useState } from "react";
import { COPY, LANGS } from "./copy.js";
import { localizedProduct, localizedUnit, statusFor } from "./voice.js";

// Big, simple controls. Every number has a bar so it can be read at a glance.
export function StockBar({ quantity, reorder = 0, status, label }) {
  const scale = Math.max(Number(reorder) * 2, Number(quantity), 1);
  const fillPercent = Math.min(100, (Math.max(Number(quantity), 0) / scale) * 100);
  const markerPercent = Math.min(100, (Number(reorder) / scale) * 100);
  return (
    <div className={`stock-bar ${status || statusFor(quantity, reorder)}`} role="img" aria-label={label}>
      <span className="stock-bar-fill" style={{ width: `${fillPercent}%` }} />
      {Number(reorder) > 0 && <span className="stock-bar-marker" style={{ left: `${markerPercent}%` }} />}
    </div>
  );
}

// − [amount] + control. Works with taps and with typing.
export function Stepper({ label, value, onChange, step = 1 }) {
  const number = Number(value) || 0;
  const nudge = (direction) => {
    const next = Math.max(step, Number((number + direction * step).toFixed(2)));
    onChange(next);
  };
  return (
    <div className="stepper">
      <button type="button" aria-label={`− ${label}`} onClick={() => nudge(-1)}>−</button>
      <input
        type="number"
        inputMode="decimal"
        min="0.01"
        step="any"
        aria-label={label}
        value={value}
        onChange={(event) => onChange(event.target.value)}
      />
      <button type="button" aria-label={`+ ${label}`} onClick={() => nudge(1)}>+</button>
    </div>
  );
}

export function ConfirmBox({ title, question, busy, onYes, onNo, t }) {
  return (
    <section className="confirm-box" aria-label={question}>
      <strong>{title}</strong>
      <p>{question}</p>
      <div className="row-buttons">
        <button type="button" className="primary" disabled={busy} onClick={onYes}>{t.save}</button>
        <button type="button" disabled={busy} onClick={onNo}>{t.cancel}</button>
      </div>
    </section>
  );
}

// The one place where a pending stock change is shown and decided.
export function PendingCard({ action, stock, lang, t, busy, onConfirm, onSaveItem, onCancel }) {
  const [editing, setEditing] = useState(null); // { index, value }
  const items = action.payload?.items || [];
  const kind = action.kind;

  return (
    <section className="pending-card" aria-labelledby="pending-title">
      <p className="pending-kind">{t.kindLabels[kind] || kind}</p>
      <h2 id="pending-title">{t.confirmQuestion}</h2>
      <ul className="pending-items">
        {items.map((item, index) => {
          const name = localizedProduct(item.product, lang);
          const unit = localizedUnit(item.unit, lang, item.qty);
          const current = stock.find((row) => row.product === item.product);
          const before = current ? Number(current.quantity) : null;
          const reorder = current ? Number(current.reorder_level) : 0;
          const qty = Number(item.qty);
          let after = null;
          if (before !== null && kind !== "order") {
            after = kind === "sale" ? before - qty : before + qty;
          }
          return (
            <li key={`${item.product}-${index}`} className="pending-item">
              <div className="pending-item-head">
                <strong>{name}</strong>
                <span className="pending-qty">{item.qty} {unit}</span>
              </div>
              {kind === "receive" && (
                <p className="receive-line">
                  {t.ordered}: {item.ordered ?? "—"} · {t.got}: {item.received ?? item.qty} · {t.short}: {item.short ?? 0}
                </p>
              )}
              {after !== null && (
                <div className="change-report" aria-label={`${name} ${t.now} ${before}, ${t.after} ${after}`}>
                  <div>
                    <span>{t.now}</span>
                    <b>{before} {localizedUnit(item.unit, lang, before)}</b>
                    <StockBar quantity={before} reorder={reorder} label={`${t.now}: ${before}`} />
                  </div>
                  <div>
                    <span>{t.after}</span>
                    <b>{after} {localizedUnit(item.unit, lang, after)}</b>
                    <StockBar quantity={after} reorder={reorder} label={`${t.after}: ${after}`} />
                  </div>
                </div>
              )}
              {editing?.index === index ? (
                <div className="edit-row">
                  <Stepper label={name} value={editing.value} onChange={(value) => setEditing({ index, value })} />
                  <div className="row-buttons">
                    <button
                      type="button"
                      className="primary"
                      disabled={busy}
                      onClick={() => {
                        const next = Number(editing.value);
                        if (next > 0) {
                          onSaveItem(index, next);
                          setEditing(null);
                        }
                      }}
                    >
                      {t.saveChange}
                    </button>
                    <button type="button" disabled={busy} onClick={() => setEditing(null)}>{t.cancel}</button>
                  </div>
                </div>
              ) : (
                <button
                  type="button"
                  className="small-button"
                  disabled={busy}
                  onClick={() => setEditing({ index, value: item.qty })}
                >
                  {t.edit}
                </button>
              )}
            </li>
          );
        })}
      </ul>
      <div className="pending-actions">
        <button type="button" className="confirm-button" disabled={busy} onClick={onConfirm}>{t.confirm}</button>
        <button type="button" className="cancel-button" disabled={busy} onClick={onCancel}>{t.cancel}</button>
      </div>
    </section>
  );
}

export function QuantityChoices({ choices, t, busy, onPick }) {
  return (
    <div className="choice-row" role="group" aria-label={t.chooseQuantity}>
      <p>{t.chooseQuantity}</p>
      {choices.map((choice) => (
        <button key={choice.label} type="button" className="choice-button" disabled={busy} onClick={() => onPick(choice)}>
          {choice.label}
        </button>
      ))}
    </div>
  );
}

// Per-product report for a stock check: quantity, status and a bar.
export function ProductReport({ answers, stock, lang, t }) {
  return (
    <ul className="product-report">
      {answers.map((row) => {
        const known = stock.find((item) => item.product === row.product);
        const reorder = row.reorder_level ?? known?.reorder_level ?? 0;
        const status = row.status || statusFor(row.quantity, reorder);
        const name = localizedProduct(row.product, lang);
        const unit = localizedUnit(row.unit, lang, row.quantity);
        return (
          <li key={row.product} className={`report-row ${status}`}>
            <div className="report-head">
              <strong>{name}</strong>
              <span className="report-qty">{row.quantity} {unit}</span>
            </div>
            <StockBar quantity={row.quantity} reorder={reorder} status={status} label={`${name}: ${row.quantity} ${unit}`} />
            <span className={`status-chip ${status}`}>{t.statusLabel[status] || status}</span>
          </li>
        );
      })}
    </ul>
  );
}

export function GroupRow({ group, distributors, t, onSave }) {
  const [distributorId, setDistributorId] = useState(group.distributor_id ? String(group.distributor_id) : "");
  return (
    <li className="setup-row">
      <strong>{group.name}</strong>
      <span className="muted">{group.product_count} · {group.distributor_name || t.unassigned}</span>
      <label>
        {t.groupDistributor}
        <select value={distributorId} onChange={(event) => setDistributorId(event.target.value)}>
          <option value="">{t.unassigned}</option>
          {distributors.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
        </select>
      </label>
      <button type="button" onClick={() => onSave(group, distributorId)}>{t.save}</button>
    </li>
  );
}

export function ProductRow({ product, lang, categories, distributors, t, onSave }) {
  const [reorderLevel, setReorderLevel] = useState(String(product.reorder_level ?? 0));
  const [categoryId, setCategoryId] = useState(product.category_id ? String(product.category_id) : "");
  const [distributorId, setDistributorId] = useState(product.distributor_id ? String(product.distributor_id) : "");
  const [otherIds, setOtherIds] = useState((product.distributor_ids || []).map(String));
  const name = localizedProduct(product.name, lang);
  const toggle = (id) => setOtherIds((ids) => (ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id]));
  return (
    <li className="setup-row">
      <strong>{name}</strong>
      <label>
        {t.reorderLevel}
        <input type="number" min="0" step="any" value={reorderLevel} onChange={(e) => setReorderLevel(e.target.value)} />
      </label>
      <label>
        {t.group}
        <select value={categoryId} onChange={(e) => setCategoryId(e.target.value)}>
          <option value="">{t.noGroup}</option>
          {categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </select>
      </label>
      <label>
        {t.mainDistributor}
        <select value={distributorId} onChange={(e) => setDistributorId(e.target.value)}>
          <option value="">{t.useGroup}</option>
          {distributors.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
        </select>
      </label>
      <details>
        <summary>{t.otherDistributors}</summary>
        <small>{t.otherHint}</small>
        {distributors.map((d) => (
          <label key={d.id} className="check-row">
            <input type="checkbox" checked={otherIds.includes(String(d.id))} onChange={() => toggle(String(d.id))} />
            {d.name}
          </label>
        ))}
      </details>
      <button
        type="button"
        onClick={() => onSave(product, { reorderLevel, categoryId, distributorId, otherIds })}
      >
        {t.save}
      </button>
    </li>
  );
}

export function Onboarding({ lang, shopName, onChooseLanguage, onBack, onFinish }) {
  const [name, setName] = useState(shopName || "");
  const t = COPY[lang] || COPY.en;

  if (!lang) {
    return (
      <main className="onboarding">
        <p className="brand-icon" aria-hidden="true">🛒</p>
        <h1>{COPY.en.chooseLanguage}</h1>
        <p className="muted">{COPY.hi.chooseLanguage} · {COPY.te.chooseLanguage}</p>
        <div className="language-cards">
          {Object.entries(LANGS).map(([code, info]) => (
            <button key={code} type="button" className="language-card" onClick={() => onChooseLanguage(code)}>
              {info.label}
            </button>
          ))}
        </div>
      </main>
    );
  }

  return (
    <main className="onboarding">
      <h1>{t.shopNameQuestion}</h1>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          onFinish(name.trim());
        }}
      >
        <input
          className="big-input"
          value={name}
          onChange={(event) => setName(event.target.value)}
          placeholder={t.shopNamePlaceholder}
          aria-label={t.shopNameQuestion}
          maxLength={80}
        />
        <h2>{t.examplesTitle}</h2>
        <ul className="examples">
          {t.examples.map((example) => <li key={example}>“{example}”</li>)}
        </ul>
        <button type="submit" className="primary big-button">{t.start}</button>
        <button type="button" className="link-button" onClick={onBack}>{t.back}</button>
      </form>
    </main>
  );
}
