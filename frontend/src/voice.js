import { COPY, LANGS } from "./copy.js";

export const QUEUE_KEY = "kirana-offline-queue";

export function speak(text, lang) {
  if (!text || !("speechSynthesis" in window) || !LANGS[lang]) return;
  window.speechSynthesis.cancel();
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = LANGS[lang].speech;
  window.speechSynthesis.speak(utterance);
}

// Offline requests are stored with the language they were spoken in.
export function readQueue(language = "en") {
  try {
    const saved = JSON.parse(localStorage.getItem(QUEUE_KEY) || "[]");
    if (!Array.isArray(saved)) return [];
    return saved
      .map((entry) => {
        if (typeof entry === "string") return { text: entry, language };
        if (typeof entry?.text !== "string") return null;
        return { text: entry.text, language: LANGS[entry.language] ? entry.language : language };
      })
      .filter(Boolean);
  } catch {
    return [];
  }
}

export function writeQueue(queue) {
  localStorage.setItem(QUEUE_KEY, JSON.stringify(queue));
}

const PRODUCT_NAMES = {
  milk: { hi: "दूध", te: "పాలు" },
  bread: { hi: "ब्रेड", te: "బ్రెడ్" },
  "cool drink": { hi: "कोल्ड ड्रिंक", te: "కూల్ డ్రింక్" },
  eggs: { hi: "अंडे", te: "గుడ్లు" },
  sugar: { hi: "चीनी", te: "చక్కెర" },
  rice: { hi: "चावल", te: "బియ్యం" },
  oil: { hi: "तेल", te: "నూనె" },
  biscuits: { hi: "बिस्कुट", te: "బిస్కెట్లు" },
  curd: { hi: "दही", te: "పెరుగు" },
};

export function localizedProduct(product, lang) {
  return PRODUCT_NAMES[product]?.[lang] || product;
}

const UNIT_NAMES = {
  packet: { hi: "पैकेट", te: "ప్యాకెట్" },
  kg: { hi: "किलो", te: "కిలో" },
  g: { hi: "ग्राम", te: "గ్రాము" },
  l: { hi: "लीटर", te: "లీటరు" },
  ml: { hi: "मिलीलीटर", te: "మిల్లీలీటరు" },
  piece: { hi: "नग", te: "ముక్క" },
  bottle: { hi: "बोतल", te: "సీసా" },
  box: { hi: "डिब्बा", te: "పెట్టె" },
  dozen: { hi: "दर्जन", te: "డజను" },
};

const TELUGU_PLURALS = {
  packet: "ప్యాకెట్లు", bottle: "సీసాలు", box: "పెట్టెలు", piece: "ముక్కలు",
  kg: "కిలోలు", g: "గ్రాములు", l: "లీటర్లు", ml: "మిల్లీలీటర్లు",
};

const ENGLISH_PLURALS = { box: "boxes", loaf: "loaves" };

export function localizedUnit(unit, lang, quantity) {
  const plural = quantity !== undefined && Number(quantity) !== 1;
  if (lang === "te" && plural && TELUGU_PLURALS[unit]) return TELUGU_PLURALS[unit];
  const localized = UNIT_NAMES[unit]?.[lang];
  if (localized) return localized;
  if (lang === "en" && plural && unit) return ENGLISH_PLURALS[unit] || (["g", "kg", "l", "ml", "dozen"].includes(unit) ? unit : `${unit}s`);
  return unit || "";
}

// Stock status used by both the bars and the status labels.
export function statusFor(quantity, reorderLevel) {
  if (Number(quantity) <= 0) return "out";
  if (Number(quantity) <= Number(reorderLevel || 0)) return "low";
  return "ok";
}

export function describeItems(action, lang) {
  return (action.payload?.items || [])
    .map((item) => `${localizedProduct(item.product, lang)} ${item.qty} ${localizedUnit(item.unit, lang, item.qty)}`.trim())
    .join(", ");
}

// Turns a server response into what the screen shows and what is spoken.
// Shown and spoken after a reminder is saved from voice. The reminder is already saved,
// so this is a plain confirmation, not a question.
const REMINDER_SAVED = {
  en: (text, date) => `Reminder saved: ${text}, due ${date}.`,
  hi: (text, date) => `रिमाइंडर सेव हुआ: ${text}, तारीख ${date}।`,
  te: (text, date) => `రిమైండర్ సేవ్ అయింది: ${text}, గడువు ${date}.`,
};

// Turns a server response into what the screen shows and what is spoken.
export function buildReply(data, lang) {
  const t = COPY[lang] || COPY.en;
  if (data.status === "needs_verification") {
    return { kind: "question", title: data.question, spoken: data.question, choices: data.choices || [] };
  }
  if (data.status === "reminder_saved") {
    const write = REMINDER_SAVED[lang] || REMINDER_SAVED.en;
    const message = write(data.reminder.text, data.reminder.due_on);
    return { kind: "info", title: message, spoken: message };
  }
  if (data.status === "awaiting_confirmation") {
    const action = data.action;
    const spoken = `${t.kindLabels[action.kind] || action.kind}: ${describeItems(action, lang)}. ${t.confirmQuestion}`;
    return { kind: "confirm", title: t.confirmQuestion, spoken, action };
  }
  if (data.status === "answer") {
    const answers = data.answers || [];
    if (!answers.length) return { kind: "info", title: t.noProducts, spoken: t.noProducts };
    const spoken = answers
      .map((row) => `${localizedProduct(row.product, lang)} ${row.quantity} ${localizedUnit(row.unit, lang, row.quantity)}`)
      .join(", ");
    return { kind: "answer", title: t.checkResult, spoken: `${t.checkResult}: ${spoken}`, answers };
  }
  if (data.status === "report") return { kind: "info", title: data.message, spoken: data.message };
  if (data.status === "nothing_low") return { kind: "info", title: t.noLow, spoken: t.noLow };
  return { kind: "info", title: t.unknown, spoken: t.unknown };
}
  

// A short reply with a number ("3", "2 kg") answers the open question.
// Anything longer is a new request and must not be merged with the old one.
export function looksLikeAnswer(text) {
  const words = text.trim().split(/\s+/).filter(Boolean);
  return words.length > 0 && words.length <= 3 && /[0-9०-९౦-౯]/.test(text);
}

// "2 or 3 milk add" + a tapped "3" becomes "3 milk add" (or appends a typed answer).
export function resolveClarification(original, answer) {
  const alternatives = /(\S+)\s+(?:or|ya|या|లేదా)\s+(\S+)/iu;
  return alternatives.test(original)
    ? original.replace(alternatives, answer)
    : `${original} ${answer}`;
}

export function whatsappLink(order, lang) {
  const labels = { en: "Kirana order", hi: "किराना ऑर्डर", te: "కిరాణా ఆర్డర్" };
  const lines = order.items.map((item) =>
    `${localizedProduct(item.product, lang)}: ${item.qty} ${localizedUnit(item.unit, lang, item.qty)}`);
  const text = `${labels[lang] || labels.en}\n${lines.join("\n")}`;
  const number = String(order.distributor_phone).replace(/\D/g, "");
  return `https://wa.me/${number}?text=${encodeURIComponent(text)}`;
}