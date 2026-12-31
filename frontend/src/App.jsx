import React, { useEffect, useMemo, useRef, useState } from "react";
import "./styles.css";
import { COPY, LANGS, fill } from "./copy.js";
import { api, errorText, isNetworkError } from "./api.js";
import BusinessScreen from "./BusinessScreen.jsx";
import ProfileScreen from "./ProfileScreen.jsx";
import {
  buildReply,
  localizedProduct,
  localizedUnit,
  looksLikeAnswer,
  readQueue,
  resolveClarification,
  speak,
  whatsappLink,
  writeQueue,
} from "./voice.js";
import {
  ConfirmBox,
  GroupRow,
  Onboarding,
  PendingCard,
  ProductReport,
  ProductRow,
  QuantityChoices,
  Stepper,
  StockBar,
} from "./components.jsx";

const STEP_KEYS = ["check", "add", "order", "receive", "sell"];
const TABS = ["home", "stock", "sales", "orders", "shop", "profile"];
const TAB_ICONS = { home: "🛖", stock: "📦", sales: "💰", orders: "🧾", shop: "⚙️", profile: "👤" };
const PHOTO_LIMIT = 8 * 1024 * 1024;

function readStorage(key, fallback) {
  try {
    return JSON.parse(localStorage.getItem(key) || "null") ?? fallback;
  } catch {
    return fallback;
  }
}

export default function App() {
  const [lang, setLang] = useState(() => localStorage.getItem("kirana-lang") || "");
  const [onboarded, setOnboarded] = useState(() => localStorage.getItem("kirana-onboarded") === "1");
  const [shopName, setShopName] = useState(() => localStorage.getItem("kirana-shop-name") || "");
  const t = COPY[lang] || COPY.en;
  const userId = "shop-1";

  const [tab, setTab] = useState("home");
  const [text, setText] = useState("");
  const [result, setResult] = useState(null);           // what the screen says now
  const [pendingAction, setPendingAction] = useState(null); // change waiting for Confirm
  const [clarification, setClarification] = useState(null); // unclear quantity to resolve
  const [thinking, setThinking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [listening, setListening] = useState(false);
  const [hint, setHint] = useState("");
  const [photo, setPhoto] = useState(null);
  const [online, setOnline] = useState(navigator.onLine);
  const [dataLoadError, setDataLoadError] = useState("");
  const [shopMessage, setShopMessage] = useState("");

  const [stock, setStock] = useState(() => readStorage("kirana-last-stock", []));
  const [history, setHistory] = useState(() => readStorage("kirana-stock-history", []));
  const [historyOpen, setHistoryOpen] = useState(false);
  const [distributors, setDistributors] = useState([]);
  const [categories, setCategories] = useState([]);
  const [products, setProducts] = useState([]);
  const [orders, setOrders] = useState([]);
  const [amounts, setAmounts] = useState({});

  const [distForm, setDistForm] = useState({ name: "", phone: "" });
  const [pendingDistributor, setPendingDistributor] = useState(null);
  const [groupForm, setGroupForm] = useState({ name: "", distributorId: "" });
  const [pendingGroup, setPendingGroup] = useState(null);
  const [savingSetup, setSavingSetup] = useState(false);

  const recognitionRef = useRef(null);
  const queueProcessingRef = useRef(false);
  const sendInFlightRef = useRef(false);
  const actionRequestsRef = useRef(new Set());
  const photoInputRef = useRef(null);

  const lowItems = useMemo(() => stock.filter((item) => item.status !== "ok"), [stock]);

  // ---------------------------------------------------------------- loading
  function reportLoadFailure(error) {
    const disconnected = isNetworkError(error) || !navigator.onLine;
    setOnline(!disconnected);
    if (!disconnected) setDataLoadError(t.dataLoadError);
  }

  const loadStock = () =>
    api("/api/stock")
      .then((data) => {
        setStock(data);
        localStorage.setItem("kirana-last-stock", JSON.stringify(data));
        setOnline(true);
        setDataLoadError("");
      })
      .catch(reportLoadFailure);

  const loadSetup = () =>
    Promise.all([api("/api/distributors"), api("/api/products"), api("/api/categories")])
      .then(([dist, prods, groups]) => {
        setDistributors(dist);
        setProducts(prods);
        setCategories(groups);
        setOnline(true);
      })
      .catch(reportLoadFailure);

  const loadOrders = () =>
    api("/api/orders")
      .then((data) => {
        setOrders(data);
        setOnline(true);
      })
      .catch(reportLoadFailure);

  const loadHistory = () =>
    api("/api/stock/history")
      .then((data) => {
        setHistory(data);
        localStorage.setItem("kirana-stock-history", JSON.stringify(data));
        setOnline(true);
      })
      .catch(reportLoadFailure);

  const refreshAll = () => {
    loadStock();
    loadSetup();
    loadOrders();
  };

  useEffect(() => {
    if (!lang || !onboarded) return undefined;
    refreshAll();
    const handleOnline = () => {
      refreshAll();
      flushQueue();
    };
    const handleOffline = () => setOnline(false);
    window.addEventListener("online", handleOnline);
    window.addEventListener("offline", handleOffline);
    return () => {
      window.removeEventListener("online", handleOnline);
      window.removeEventListener("offline", handleOffline);
    };
  }, [lang, onboarded]);

  // ---------------------------------------------------------- voice + queue
  function speakText(message, language = lang) {
    speak(message, language);
  }

  const postVoice = (requestText, language) =>
    api("/api/voice", { method: "POST", body: { text: requestText, user_id: userId, language } });

  // Shows a server reply on screen and speaks it. A pending change waits for Confirm.
  function applyVoice(data, language, utterance) {
    const reply = buildReply(data, language);
    if (data.status === "awaiting_confirmation") {
      setPendingAction(data.action);
      setResult(null);
      setClarification(null);
    } else {
      setPendingAction(null);
      setResult(reply);
      setClarification(data.status === "needs_verification" ? { utterance, choices: reply.choices || [] } : null);
    }
    speakText(reply.spoken, language);
  }

  async function flushQueue() {
    if (queueProcessingRef.current) return;
    queueProcessingRef.current = true;
    try {
      while (navigator.onLine) {
        const [request] = readQueue(lang);
        if (!request) return;
        try {
          const data = await postVoice(request.text, request.language);
          writeQueue(readQueue(lang).slice(1));
          setOnline(true);
          applyVoice(data, request.language, request.text);
          if (data.status === "awaiting_confirmation" || data.status === "needs_verification") return;
        } catch (error) {
          if (isNetworkError(error)) {
            setOnline(false);
            return;
          }
          // The server rejected this request: drop it so the queue cannot get stuck.
          writeQueue(readQueue(lang).slice(1));
          const copy = COPY[request.language] || COPY.en;
          setResult({ kind: "error", title: copy.couldNotSave, body: errorText(error, copy) });
          return;
        }
      }
    } finally {
      queueProcessingRef.current = false;
    }
  }

  async function send(utterance) {
    const typed = utterance.trim();
    if (!typed || sendInFlightRef.current) return;
    sendInFlightRef.current = true;
    setText("");
    const isClarification = Boolean(clarification) && looksLikeAnswer(typed);
    const requestText = isClarification ? resolveClarification(clarification.utterance, typed) : typed;
    setClarification(null);
    setPendingAction(null);
    setResult(null);
    setThinking(true);
    const queued = { text: requestText, language: lang };
    try {
      const existing = readQueue(lang);
      if (existing.length || !navigator.onLine) {
        writeQueue(isClarification ? [queued, ...existing] : [...existing, queued]);
        if (!navigator.onLine) {
          setOnline(false);
          setResult({ kind: "error", title: t.offline, body: t.offlineBody });
          speakText(t.savedWords);
        } else {
          await flushQueue();
        }
        return;
      }
      const data = await postVoice(requestText, lang);
      setOnline(true);
      applyVoice(data, lang, requestText);
    } catch (error) {
      if (isNetworkError(error)) {
        writeQueue([...readQueue(lang), queued]);
        setOnline(false);
        setResult({ kind: "error", title: t.offline, body: t.offlineBody });
        speakText(t.savedWords);
      } else {
        setOnline(true);
        setResult({ kind: "error", title: t.couldNotSave, body: errorText(error, t) });
      }
    } finally {
      setThinking(false);
      sendInFlightRef.current = false;
    }
  }

  function listen() {
    if (recognitionRef.current) return;
    if (!navigator.onLine) {
      setResult({ kind: "info", title: t.voiceOffline });
      return;
    }
    const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Recognition) {
      setResult({ kind: "info", title: t.micUnavailable });
      return;
    }
    const recognition = new Recognition();
    recognitionRef.current = recognition;
    recognition.lang = LANGS[lang].speech;
    recognition.interimResults = false;
    const finish = () => {
      setListening(false);
      if (recognitionRef.current === recognition) recognitionRef.current = null;
    };
    recognition.onstart = () => setListening(true);
    recognition.onend = finish;
    recognition.onerror = (event) => {
      finish();
      const message = event.error === "not-allowed" || event.error === "service-not-allowed"
        ? t.micDenied
        : event.error === "no-speech" ? t.micNoSpeech : t.micError;
      setResult({ kind: "error", title: message });
    };
    recognition.onresult = (event) => {
      const heard = event.results?.[0]?.[0]?.transcript?.trim();
      if (!heard) {
        setResult({ kind: "info", title: t.micNoSpeech });
        return;
      }
      setText(heard);
      send(heard);
    };
    try {
      recognition.start();
    } catch (error) {
      finish();
      setResult({ kind: "error", title: t.micError, body: error instanceof Error ? error.message : "" });
    }
  }

  function chooseStep(key) {
    setTab("home");
    if (key === "check") {
      send(t.examples[1]);
      return;
    }
    if (key === "order") {
      makeLowOrder();
      return;
    }
    setHint(t.stepHints[key]);
  }

  // -------------------------------------------------------- confirm / edit
  async function act(verb, body) {
    const action = pendingAction;
    if (!action || actionRequestsRef.current.has(action.id)) return;
    actionRequestsRef.current.add(action.id);
    setBusy(true);
    try {
      if (!navigator.onLine) {
        setResult({ kind: "error", title: t.offline, body: t.reconnect });
        return;
      }
      const data = await api(`/api/actions/${action.id}/${verb}`, { method: "POST", body });
      setOnline(true);
      if (verb === "edit") {
        setPendingAction(data);
        return;
      }
      setPendingAction(null);
      if (verb === "confirm") {
        const message = action.kind === "order" ? t.orderDone
          : action.kind === "receive" ? t.receiveDone : t.changeDone;
        setResult({ kind: "done", title: message });
        speakText(message);
        loadStock();
        loadOrders();
        if (historyOpen) loadHistory();
      } else {
        setResult({ kind: "info", title: t.cancelled });
        speakText(t.cancelled);
      }
      flushQueue();
    } catch (error) {
      setOnline(!isNetworkError(error));
      setResult({ kind: "error", title: t.couldNotSave, body: errorText(error, t) });
    } finally {
      actionRequestsRef.current.delete(action.id);
      setBusy(false);
    }
  }

  async function adjustStock(product, direction) {
    const quantity = Number(amounts[product] ?? 1);
    if (!(quantity > 0)) {
      setTab("home");
      setResult({ kind: "error", title: t.amount, body: t.typeQuantity });
      return;
    }
    setTab("home");
    setResult(null);
    setPendingAction(null);
    setThinking(true);
    try {
      const data = await api("/api/stock/adjust", {
        method: "POST",
        body: { product, quantity, direction, language: lang },
      });
      setOnline(true);
      applyVoice(data, lang, `${direction} ${product}`);
    } catch (error) {
      setOnline(!isNetworkError(error));
      setResult({ kind: "error", title: t.couldNotSave, body: errorText(error, t) });
    } finally {
      setThinking(false);
    }
  }

  async function makeLowOrder() {
    setTab("home");
    setResult(null);
    setPendingAction(null);
    setThinking(true);
    try {
      const data = await api("/api/orders/suggest", { method: "POST" });
      setOnline(true);
      applyVoice(data, lang, "order low stock");
    } catch (error) {
      setOnline(!isNetworkError(error));
      setResult({ kind: "error", title: t.couldNotSave, body: errorText(error, t) });
    } finally {
      setThinking(false);
    }
  }

  function toggleHistory() {
    const opening = !historyOpen;
    setHistoryOpen(opening);
    if (opening) loadHistory();
  }

  function attachPhoto(event) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    if (!file.type.startsWith("image/")) {
      setResult({ kind: "error", title: t.photoReadError });
      return;
    }
    if (file.size > PHOTO_LIMIT) {
      setResult({ kind: "error", title: t.photoTooLarge });
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") {
        setPhoto(reader.result);
        setResult({ kind: "info", title: t.photoAttached, body: t.photoInstruction });
      }
    };
    reader.onerror = () => setResult({ kind: "error", title: t.photoReadError });
    reader.readAsDataURL(file);
  }

  // ------------------------------------------------------------- shop setup
  function chooseLanguage(code) {
    localStorage.setItem("kirana-lang", code);
    setLang(code);
  }

  function finishOnboarding(name) {
    localStorage.setItem("kirana-shop-name", name);
    localStorage.setItem("kirana-onboarded", "1");
    setShopName(name);
    setOnboarded(true);
  }

  function goBackToLanguage() {
    localStorage.removeItem("kirana-lang");
    setLang("");
  }

  function reviewDistributor(event) {
    event.preventDefault();
    const name = distForm.name.trim();
    if (!name) return;
    setPendingDistributor({ name, phone: distForm.phone.trim() || null });
  }

  async function confirmDistributor() {
    if (!pendingDistributor || savingSetup) return;
    setSavingSetup(true);
    try {
      await api("/api/distributors", { method: "POST", body: pendingDistributor });
      setPendingDistributor(null);
      setDistForm({ name: "", phone: "" });
      setShopMessage(t.distributorSaved);
      loadSetup();
    } catch (error) {
      setOnline(!isNetworkError(error));
      setShopMessage(`${t.couldNotSave}: ${errorText(error, t)}`);
    } finally {
      setSavingSetup(false);
    }
  }

  function reviewGroup(event) {
    event.preventDefault();
    const name = groupForm.name.trim();
    if (!name) return;
    setPendingGroup({ name, distributor_id: groupForm.distributorId ? Number(groupForm.distributorId) : null });
  }

  async function confirmGroup() {
    if (!pendingGroup || savingSetup) return;
    setSavingSetup(true);
    try {
      await api("/api/categories", { method: "POST", body: pendingGroup });
      setPendingGroup(null);
      setGroupForm({ name: "", distributorId: "" });
      setShopMessage(t.groupSaved);
      loadSetup();
    } catch (error) {
      setOnline(!isNetworkError(error));
      setShopMessage(`${t.couldNotSave}: ${errorText(error, t)}`);
    } finally {
      setSavingSetup(false);
    }
  }

  async function saveGroup(group, distributorId) {
    try {
      await api(`/api/categories/${group.id}`, {
        method: "PUT",
        body: { name: group.name, distributor_id: distributorId ? Number(distributorId) : null },
      });
      setShopMessage(t.saved);
      loadSetup();
    } catch (error) {
      setOnline(!isNetworkError(error));
      setShopMessage(`${t.couldNotSave}: ${errorText(error, t)}`);
    }
  }

  async function saveProduct(product, values) {
    try {
      await api(`/api/products/${product.id}`, {
        method: "PUT",
        body: {
          reorder_level: Math.max(0, Number(values.reorderLevel) || 0),
          category_id: values.categoryId ? Number(values.categoryId) : null,
          distributor_id: values.distributorId ? Number(values.distributorId) : null,
          distributor_ids: values.otherIds.map(Number),
        },
      });
      setShopMessage(t.saved);
      loadSetup();
    } catch (error) {
      setOnline(!isNetworkError(error));
      setShopMessage(`${t.couldNotSave}: ${errorText(error, t)}`);
    }
  }

  // ----------------------------------------------------------------- render
  if (!lang || !onboarded) {
    return (
      <Onboarding
        lang={lang}
        shopName={shopName}
        onChooseLanguage={chooseLanguage}
        onBack={goBackToLanguage}
        onFinish={finishOnboarding}
      />
    );
  }

  return (
    <div className="app-shell">
      <header className="top-bar">
        <span className="brand-icon" aria-hidden="true">🛒</span>
        <div>
          <h1>{shopName || t.appName}</h1>
          {shopName && <p className="muted">{t.appName}</p>}
        </div>
      </header>

      {!online && <div className="banner offline" role="status">{t.offlineBody}</div>}
      {dataLoadError && <div className="banner error" role="alert">{dataLoadError}</div>}

      <main className="screen">
        {tab === "home" && (
          <section className="home" aria-label={t.tabs.home}>
            <div className="mic-area">
              <button
                type="button"
                className={`mic-button ${listening ? "listening" : ""}`}
                onClick={listen}
                disabled={thinking}
                aria-label={listening ? t.listening : t.tapToSpeak}
              >
                <span aria-hidden="true">🎤</span>
              </button>
              <p className="mic-status" aria-live="polite">
                {thinking ? t.thinking : listening ? t.listening : hint || t.tapToSpeak}
              </p>
            </div>

            <div className="step-grid">
              {STEP_KEYS.map((key, index) => (
                <button
                  key={key}
                  type="button"
                  className="step-button"
                  onClick={() => chooseStep(key)}
                  disabled={thinking}
                >
                  <span className="step-number" aria-hidden="true">{index + 1}</span>
                  <span>{t.steps[key]}</span>
                </button>
              ))}
            </div>

            <section className="result-panel" aria-live="polite">
              {thinking && <p className="thinking">{t.thinking}</p>}

              {!thinking && pendingAction && (
                <PendingCard
                  action={pendingAction}
                  stock={stock}
                  lang={lang}
                  t={t}
                  busy={busy}
                  onConfirm={() => act("confirm")}
                  onSaveItem={(index, qty) => act("edit", { item_index: index, qty })}
                  onCancel={() => act("cancel")}
                />
              )}

              {!thinking && result && (
                <div className={`result ${result.kind}`}>
                  <p className="result-title">{result.title}</p>
                  {result.body && <p className="result-body">{result.body}</p>}
                  {result.kind === "question" && result.choices?.length > 0 && (
                    <QuantityChoices
                      choices={result.choices}
                      t={t}
                      busy={thinking}
                      onPick={(choice) => send(choice.label)}
                    />
                  )}
                  {result.answers && (
                    <ProductReport answers={result.answers} stock={stock} lang={lang} t={t} />
                  )}
                </div>
              )}

              {photo && (
                <div className="photo-preview">
                  <img src={photo} alt={t.photo} />
                  <button type="button" className="link-button" onClick={() => setPhoto(null)}>✖</button>
                </div>
              )}

              {!thinking && !pendingAction && !result && (
                <div className="examples-box">
                  <p>{t.examplesTitle}</p>
                  <div className="example-chips">
                    {t.examples.map((example) => (
                      <button key={example} type="button" className="chip" onClick={() => send(example)}>
                        {example}
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </section>

            <form
              className="composer"
              onSubmit={(event) => {
                event.preventDefault();
                send(text);
              }}
            >
              <input
                value={text}
                onChange={(event) => setText(event.target.value)}
                placeholder={clarification ? t.typeQuantity : t.typePlaceholder}
                aria-label={t.typePlaceholder}
                disabled={thinking}
              />
              <button
                type="button"
                className="icon-button"
                onClick={() => photoInputRef.current?.click()}
                disabled={thinking}
                aria-label={t.photo}
              >
                📷
              </button>
              <input
                ref={photoInputRef}
                className="visually-hidden"
                type="file"
                accept="image/*"
                tabIndex={-1}
                onChange={attachPhoto}
              />
              <button type="submit" className="primary" disabled={thinking || !text.trim()}>
                {t.send}
              </button>
            </form>
          </section>
        )}

        {tab === "profile" && <ProfileScreen lang={lang} />}
        {tab === "sales" && <BusinessScreen lang={lang} />}
        {tab === "stock" && (
          <section className="stock-screen" aria-label={t.stockTitle}>
            <h2>{t.stockTitle}</h2>
            {lowItems.length > 0 && (
              <div className="low-banner">
                <p>{fill(t.lowBanner, { count: lowItems.length })}</p>
                <button type="button" className="primary" disabled={thinking} onClick={makeLowOrder}>
                  {t.makeOrder}
                </button>
              </div>
            )}
            {stock.length === 0 ? (
              <p className="empty">{t.noProducts}</p>
            ) : (
              <ul className="stock-list">
                {stock.map((item) => {
                  const name = localizedProduct(item.product, lang);
                  const unit = localizedUnit(item.unit, lang, item.quantity);
                  return (
                    <li key={item.product} className={`stock-card ${item.status}`}>
                      <div className="stock-card-head">
                        <h3>{name}</h3>
                        <span className={`status-chip ${item.status}`}>{t.statusLabel[item.status]}</span>
                      </div>
                      <p className="stock-number">
                        {item.quantity} <span>{unit}</span>
                      </p>
                      <StockBar
                        quantity={item.quantity}
                        reorder={item.reorder_level}
                        status={item.status}
                        label={`${name}: ${item.quantity} ${unit}`}
                      />
                      <p className="reorder-note">
                        {t.reorderAt} {item.reorder_level} {localizedUnit(item.unit, lang, item.reorder_level)}
                      </p>
                      <div className="stock-controls">
                        <Stepper
                          label={`${t.amount} ${name}`}
                          value={amounts[item.product] ?? 1}
                          onChange={(value) => setAmounts((current) => ({ ...current, [item.product]: value }))}
                        />
                        <button type="button" className="primary" disabled={thinking} onClick={() => adjustStock(item.product, "add")}>
                          {t.add}
                        </button>
                        <button type="button" className="secondary" disabled={thinking} onClick={() => adjustStock(item.product, "remove")}>
                          {t.use}
                        </button>
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}

            <button type="button" className="link-button" aria-expanded={historyOpen} onClick={toggleHistory}>
              {t.history}
            </button>
            {historyOpen && (
              <section className="history" aria-label={t.history}>
                {history.length === 0 ? (
                  <p className="empty">{t.noHistory}</p>
                ) : (
                  <ol>
                    {history.map((entry, index) => (
                      <li key={`${entry.product}-${entry.created_at}-${index}`}>
                        <strong>{localizedProduct(entry.product, lang)}</strong>
                        <span>
                          {entry.change > 0 ? "+" : ""}{entry.change} {localizedUnit(entry.unit, lang, entry.change)}
                        </span>
                        <time>{entry.created_at}</time>
                      </li>
                    ))}
                  </ol>
                )}
              </section>
            )}
          </section>
        )}

        {tab === "orders" && (
          <section className="orders-screen" aria-label={t.ordersTitle}>
            <h2>{t.ordersTitle}</h2>
            <button type="button" className="primary big-button" disabled={thinking} onClick={makeLowOrder}>
              {t.makeOrder}
            </button>
            {orders.length === 0 && <p className="empty">{t.noOrders}</p>}
            <ul className="order-list">
              {orders.map((order) => (
                <li key={order.id} className="order-card">
                  <div className="order-head">
                    <h3>{order.distributor_name || t.unassigned}</h3>
                    <span className={`status-chip ${order.status}`}>
                      {t.orderStatus[order.status] || order.status}
                    </span>
                  </div>
                  <ul className="order-items">
                    {order.items.map((item, index) => (
                      <li key={`${item.product}-${index}`}>
                        {localizedProduct(item.product, lang)}: {item.qty} {localizedUnit(item.unit, lang, item.qty)}
                      </li>
                    ))}
                  </ul>
                  {order.status === "placed" && order.distributor_phone && (
                    <>
                      <a className="whatsapp-button" target="_blank" rel="noreferrer" href={whatsappLink(order, lang)}>
                        {t.whatsapp}
                      </a>
                      <p className="muted">{t.whatsappHint}</p>
                    </>
                  )}
                </li>
              ))}
            </ul>
          </section>
        )}

        {tab === "shop" && (
          <section className="shop-screen" aria-label={t.shopTitle}>
            <h2>{t.shopTitle}</h2>
            {shopMessage && <p className="notice" role="status">{shopMessage}</p>}

            <div className="card">
              <h3>{t.languageTitle}</h3>
              <div className="language-row">
                {Object.entries(LANGS).map(([code, info]) => (
                  <button
                    key={code}
                    type="button"
                    className={code === lang ? "active" : ""}
                    aria-pressed={code === lang}
                    onClick={() => chooseLanguage(code)}
                  >
                    {info.label}
                  </button>
                ))}
              </div>
            </div>

            <div className="card">
              <h3>{t.distributors}</h3>
              <form className="stack-form" onSubmit={reviewDistributor}>
                <label>
                  {t.distributorName}
                  <input
                    value={distForm.name}
                    onChange={(event) => setDistForm({ ...distForm, name: event.target.value })}
                    maxLength={120}
                    required
                  />
                </label>
                <label>
                  {t.phone}
                  <input
                    inputMode="tel"
                    value={distForm.phone}
                    onChange={(event) => setDistForm({ ...distForm, phone: event.target.value })}
                    maxLength={40}
                  />
                </label>
                <button type="submit" className="primary">{t.reviewDistributor}</button>
              </form>
              {pendingDistributor && (
                <ConfirmBox
                  title={`${pendingDistributor.name}${pendingDistributor.phone ? ` · ${pendingDistributor.phone}` : ""}`}
                  question={t.distributorPending}
                  busy={savingSetup}
                  onYes={confirmDistributor}
                  onNo={() => setPendingDistributor(null)}
                  t={t}
                />
              )}
              {distributors.length === 0 && <p className="empty">{t.emptyDistributors}</p>}
              <ul className="plain-list">
                {distributors.map((distributor) => (
                  <li key={distributor.id}>
                    <strong>{distributor.name}</strong>
                    {distributor.phone && <span>{distributor.phone}</span>}
                  </li>
                ))}
              </ul>
            </div>

            <div className="card">
              <h3>{t.groups}</h3>
              <form className="stack-form" onSubmit={reviewGroup}>
                <label>
                  {t.groupName}
                  <input
                    value={groupForm.name}
                    onChange={(event) => setGroupForm({ ...groupForm, name: event.target.value })}
                    maxLength={80}
                    required
                  />
                </label>
                <label>
                  {t.groupDistributor}
                  <select
                    value={groupForm.distributorId}
                    onChange={(event) => setGroupForm({ ...groupForm, distributorId: event.target.value })}
                  >
                    <option value="">{t.unassigned}</option>
                    {distributors.map((distributor) => (
                      <option key={distributor.id} value={distributor.id}>{distributor.name}</option>
                    ))}
                  </select>
                </label>
                <button type="submit" className="primary">{t.reviewGroup}</button>
              </form>
              {pendingGroup && (
                <ConfirmBox
                  title={pendingGroup.name}
                  question={t.groupPending}
                  busy={savingSetup}
                  onYes={confirmGroup}
                  onNo={() => setPendingGroup(null)}
                  t={t}
                />
              )}
              <ul className="plain-list">
                {categories.map((group) => (
                  <GroupRow
                    key={`${group.id}-${group.distributor_id}`}
                    group={group}
                    distributors={distributors}
                    t={t}
                    onSave={saveGroup}
                  />
                ))}
              </ul>
            </div>

            <div className="card">
              <h3>{t.products}</h3>
              <ul className="plain-list">
                {products.map((product) => (
                  <ProductRow
                    key={`${product.id}-${product.reorder_level}-${product.category_id}-${product.distributor_id}`}
                    product={product}
                    lang={lang}
                    categories={categories}
                    distributors={distributors}
                    t={t}
                    onSave={saveProduct}
                  />
                ))}
              </ul>
            </div>
          </section>
        )}
      </main>

      <nav className="bottom-nav" aria-label="Main">
        {TABS.map((key) => {
          const badge = key === "stock" ? lowItems.length : 0;
          return (
            <button
              key={key}
              type="button"
              className={tab === key ? "active" : ""}
              aria-current={tab === key ? "page" : undefined}
              onClick={() => setTab(key)}
            >
              <span className="nav-icon" aria-hidden="true">{TAB_ICONS[key]}</span>
              <span>{t.tabs[key]}</span>
              {badge > 0 && <span className="nav-badge" aria-hidden="true">{badge}</span>}
            </button>
          );
        })}
      </nav>
    </div>
  );
}