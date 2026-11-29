import React, { useEffect, useMemo, useRef, useState } from "react";
import "./styles.css";

const API = (import.meta.env.VITE_API_URL || "http://localhost:8000").replace(/\/+$/, "");
const QUEUE_KEY = "kirana-offline-queue";

function detailText(detail) {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((issue) => typeof issue?.msg === "string" ? issue.msg : "")
      .filter(Boolean)
      .join("; ");
  }
  return "";
}

async function responseJson(response) {
  let data;
  try {
    data = await response.json();
  } catch {
    if (response.ok) {
      const error = new Error("invalid-response");
      error.kind = "invalid";
      throw error;
    }
  }
  if (!response.ok) {
    const error = new Error(detailText(data?.detail) || `HTTP ${response.status}`);
    error.status = response.status;
    throw error;
  }
  return data;
}

function errorText(error, copy) {
  if (error?.kind === "invalid") return copy.invalidResponse;
  if (error?.status === 409) return copy.duplicateRecord;
  if (error instanceof TypeError) return copy.networkError;
  return error instanceof Error && error.message
    ? error.message
    : copy.requestFailed;
}

const LANGS = {
  en: { label: "English", speech: "en-IN" },
  hi: { label: "हिन्दी", speech: "hi-IN" },
  te: { label: "తెలుగు", speech: "te-IN" },
};

const COPY = {
  en: {
    chooseLanguage: "Choose your language", title: "Kirana Voice Stock",
    workspace: "INVENTORY WORKSPACE", language: "Language",
    offlineBanner: "Offline — saved stock is shown. You can prepare entries, but nothing changes until you reconnect and confirm.",
    dataLoadError: "Inventory data could not be loaded. Refresh to try again.",
    assistantName: "Kirana assistant",
    agentWelcome: "Hello! I can check, add, remove or receive stock, and prepare orders. Tell me what you need in English, Hindi or Telugu. I’ll ask before changing anything.",
    agentHelper: "Tell me what you need. I’ll show the change and wait for your confirmation.",
    taskHint: "Try: “add 20 milk”, “received 18 milk”, “show stock”, or “order low stock”.",
    you: "You", thinking: "Thinking…",
    chatPlaceholder: "Tell me what you need…",
    saveEdit: "Save edit",
    attachPhoto: "Attach stock photo",
    photoAlt: "Attached stock photo",
    photoAttached: "Photo attached for reference.",
    photoInstruction: "This photo stays on this screen and is not uploaded. I can’t count stock from it; tell me products and quantities received, and I’ll ask before saving.",
    photoTooLarge: "Choose an image smaller than 8 MB.",
    photoReadError: "I couldn’t open that image. Please choose another one.",
    micUnavailable: "Voice input isn’t available in this browser. You can type instead.",
    voiceOffline: "Voice may need internet in this browser. You can type while offline.",
    micDenied: "Microphone access was blocked. Allow it for this site, then try again.",
    micNoSpeech: "I didn’t hear anything clearly. Please try again or type your request.",
    micError: "I couldn’t start voice input. Check your microphone and try again.",
    networkError: "I can’t reach the stock service. Check the connection and try again.",
    invalidResponse: "The stock service returned an unreadable response. Please try again.",
    requestFailed: "That request couldn’t be completed. Please try again.",
    duplicateRecord: "That name is already in your setup. Check the existing list.",
    stockResponse: "Current stock",
    stockStatus: { ok: "OK", low: "Low", out: "Out" },
    noLowStock: "No low-stock items; no order was created.",
    unknownResponse: "I’m not sure what you need. Ask to check, add, remove, receive or order stock.",
    stockUpdated: "Stock was updated and saved. Ask for the latest stock or open history.",
    receivedUpdated: "Received stock was saved; current stock and order status are updated.",
    orderReady: "Order confirmed and saved. Review it in Orders; WhatsApp sending is manual.",
    inventorySnapshot: "Inventory snapshot", inventoryHelper: "Stock on hand compared with reorder levels.",
    stockOnHand: "Stock on hand", reorderLevel: "Reorder level",
    noProducts: "No stock tracked yet. Say “add [quantity] [product]” to begin.",
    noOrders: "No confirmed orders yet.",
    speak: "🎤 Tap to speak", listening: "Listening…", type: "Or type here", send: "Send",
    cancelled: "Cancelled", offline: "Offline",
    offlineBody: "Your words are kept; Confirm was not sent.",
    reconnect: "Connect before Confirm, Edit or Cancel.", stock: "Stock",
    lowCount: "need attention", whatsapp: "WhatsApp",
    whatsappHint: "Opens a pre-filled message. Review it and tap Send in WhatsApp.",
    setup: "Shop setup", distributorName: "Distributor name",
    whatsappNumber: "WhatsApp number", addDistributor: "Review distributor",
    confirmAddDistributor: "Confirm distributor", cancelAddDistributor: "Cancel",
    distributorPending: "This distributor will be saved to your shop setup.",
    distributorAdded: "Distributor saved.",
    orders: "Orders",
    categories: "Product groups",
    categoryName: "Group name",
    categoryDistributor: "Default distributor for this group",
    reviewCategory: "Review group",
    confirmAddCategory: "Confirm group",
    categoryPending: "Products in this group will use this distributor unless you choose another for a product.",
    categoryAdded: "Product group saved.",
    category: "Product group",
    noCategory: "No group",
    useCategorySupplier: "Use group default",
    preferredDistributor: "Preferred distributor for this product",
    supplierOptions: "Other distributors for this product",
    supplierOptionsHint: "Select one or more alternatives; orders use the preferred or group default.",
    reorder: "Reorder", unassigned: "Unassigned",
    confirmChanges: "Confirm changes",
    couldNotSave: "Could not save", savedWords: "Words kept. Will send when connected.",
    orderStatus: { sent: "Confirmed", partial: "Partial", received: "Received" },
    confirmPrompt: "Review it, then choose Confirm, Edit, or Cancel.",
    actionQuestions: {
      add: "Add {items} to stock?",
      receive: "Record {items} as received?",
      sale: "Remove {items} from stock?",
      order: "Prepare an order for {items}?",
    },
    noOpenOrder: "no open order",
    newQuantity: "New quantity?", chart: "stock chart",
    updateStock: "Update this product's stock", adjustAmount: "Quantity",
    addToStock: "Add", removeFromStock: "Remove",
    history: "Stock history", showHistory: "View history", hideHistory: "Hide history",
    noHistory: "No confirmed stock changes yet.", previousStock: "Before",
    currentStock: "After", historyReasons: { stock_in: "Added", sale: "Removed / sale", receive: "Received" },
    confirm: "✔ Confirm", edit: "✎ Edit", cancel: "✖ Cancel",
  },
  hi: {
    chooseLanguage: "अपनी भाषा चुनें", title: "किराना स्टॉक",
    workspace: "इन्वेंटरी कार्यक्षेत्र", language: "भाषा",
    offlineBanner: "ऑफ़लाइन — सहेजा हुआ स्टॉक दिख रहा है। दोबारा कनेक्ट करके पुष्टि करने तक कोई बदलाव नहीं होगा।",
    dataLoadError: "स्टॉक का डेटा लोड नहीं हो सका। फिर से कोशिश करने के लिए पेज रीफ़्रेश करें।",
    assistantName: "किराना सहायक",
    agentWelcome: "नमस्ते! मैं स्टॉक देख सकता हूँ, जोड़ सकता हूँ, घटा सकता हूँ, माल दर्ज कर सकता हूँ और ऑर्डर बना सकता हूँ। हिंदी, तेलुगु या अंग्रेज़ी में बताएं। बदलाव से पहले मैं पुष्टि माँगूँगा।",
    agentHelper: "बताएं, क्या करना है। बदलाव दिखाकर आपकी पुष्टि का इंतज़ार करूँगा।",
    taskHint: "कहें: “दूध 20 जोड़ो”, “दूध 18 मिला”, “स्टॉक दिखाओ” या “कम स्टॉक ऑर्डर करो”।",
    you: "आप", thinking: "सोच रहा हूँ…",
    chatPlaceholder: "बताएं, आपको क्या करना है…",
    saveEdit: "बदलाव सहेजें",
    attachPhoto: "स्टॉक की फोटो जोड़ें",
    photoAlt: "स्टॉक की जोड़ी गई फोटो",
    photoAttached: "संदर्भ के लिए फोटो जोड़ी गई।",
    photoInstruction: "यह फोटो इसी स्क्रीन पर रहेगी, अपलोड नहीं होगी। मैं इससे स्टॉक नहीं गिन सकता। मिले सामान और मात्रा बताएं; सहेजने से पहले बदलाव दिखाऊँगा।",
    photoTooLarge: "8 MB से छोटी फोटो चुनें।",
    photoReadError: "यह फोटो नहीं खुली। दूसरी फोटो चुनें।",
    micUnavailable: "इस ब्राउज़र में आवाज़ उपलब्ध नहीं है। आप लिखकर बता सकते हैं।",
    voiceOffline: "इस ब्राउज़र में आवाज़ के लिए इंटरनेट लग सकता है। ऑफ़लाइन होने पर लिखकर बताएं।",
    micDenied: "माइक्रोफ़ोन की अनुमति नहीं मिली। इस साइट के लिए अनुमति देकर फिर कोशिश करें।",
    micNoSpeech: "आवाज़ साफ़ नहीं सुनाई दी। फिर बोलें या लिखकर बताएं।",
    micError: "आवाज़ शुरू नहीं हो सकी। माइक्रोफ़ोन जाँचकर फिर कोशिश करें।",
    networkError: "स्टॉक सेवा से संपर्क नहीं हो रहा। कनेक्शन जाँचकर फिर कोशिश करें।",
    invalidResponse: "स्टॉक सेवा का जवाब पढ़ा नहीं जा सका। फिर कोशिश करें।",
    requestFailed: "यह अनुरोध पूरा नहीं हुआ। फिर कोशिश करें।",
    duplicateRecord: "यह नाम सेटअप में पहले से है। मौजूदा सूची देखें।",
    stockResponse: "मौजूदा स्टॉक",
    stockStatus: { ok: "ठीक", low: "कम", out: "खत्म" },
    noLowStock: "कम स्टॉक वाला सामान नहीं है; ऑर्डर नहीं बनाया।",
    unknownResponse: "समझ नहीं आया। स्टॉक देखें, जोड़ें, घटाएँ, माल दर्ज करें या ऑर्डर करें।",
    stockUpdated: "स्टॉक सहेज दिया है। नया स्टॉक पूछें या इतिहास देखें।",
    receivedUpdated: "मिला हुआ स्टॉक सहेज दिया है; मौजूदा स्टॉक और ऑर्डर की स्थिति अपडेट है।",
    orderReady: "ऑर्डर की पुष्टि और सेव हो गया। ऑर्डर में देखें; WhatsApp पर भेजना आपके हाथ में है।",
    inventorySnapshot: "स्टॉक का सार", inventoryHelper: "मौजूदा स्टॉक और फिर से मंगाने का स्तर।",
    stockOnHand: "मौजूदा स्टॉक", reorderLevel: "फिर से मंगाने का स्तर",
    noProducts: "अभी स्टॉक दर्ज नहीं है। शुरू करने के लिए “दूध 10 जोड़ो” कहें।",
    noOrders: "अभी कोई पुष्ट ऑर्डर नहीं है।",
    speak: "🎤 बोलने के लिए दबाएँ", listening: "सुन रहे हैं…", type: "या यहाँ लिखें", send: "भेजें",
    cancelled: "रद्द किया", offline: "ऑफ़लाइन",
    offlineBody: "आपके शब्द सुरक्षित हैं; पुष्टि नहीं भेजी गई।",
    reconnect: "पुष्टि, बदलाव या रद्द करने के लिए कनेक्ट करें।", stock: "स्टॉक",
    lowCount: "ध्यान दें", whatsapp: "व्हाट्सऐप",
    whatsappHint: "पहले से भरा संदेश खुलेगा। देखकर WhatsApp में भेजें दबाएँ।",
    setup: "दुकान सेटअप", distributorName: "वितरक का नाम",
    whatsappNumber: "व्हाट्सऐप नंबर", addDistributor: "वितरक जाँचें",
    confirmAddDistributor: "वितरक जोड़ने की पुष्टि", cancelAddDistributor: "रद्द करें",
    distributorPending: "यह वितरक आपकी दुकान के सेटअप में सहेजा जाएगा।",
    distributorAdded: "वितरक सहेज दिया गया।",
    orders: "ऑर्डर",
    categories: "सामान के समूह",
    categoryName: "समूह का नाम",
    categoryDistributor: "इस समूह का मुख्य वितरक",
    reviewCategory: "समूह जाँचें",
    confirmAddCategory: "समूह जोड़ने की पुष्टि",
    categoryPending: "इस समूह का सामान यही वितरक इस्तेमाल करेगा, जब तक किसी सामान के लिए दूसरा न चुनें।",
    categoryAdded: "सामान का समूह सहेज दिया।",
    category: "सामान का समूह",
    noCategory: "कोई समूह नहीं",
    useCategorySupplier: "समूह का वितरक इस्तेमाल करें",
    preferredDistributor: "इस सामान का पसंदीदा वितरक",
    supplierOptions: "इस सामान के अन्य वितरक",
    supplierOptionsHint: "एक या अधिक विकल्प चुनें; ऑर्डर पसंदीदा या समूह के वितरक को जाएगा।",
    reorder: "फिर से मंगाने का स्तर", unassigned: "नहीं चुना",
    confirmChanges: "बदलाव की पुष्टि",
    couldNotSave: "सहेज नहीं सके", savedWords: "शब्द सुरक्षित हैं; कनेक्ट होने पर भेजेंगे।",
    orderStatus: { sent: "पुष्ट", partial: "आंशिक", received: "प्राप्त" },
    confirmPrompt: "देख लें, फिर पुष्टि, बदलाव या रद्द करें चुनें।",
    actionQuestions: {
      add: "क्या {items} स्टॉक में जोड़ दूँ?",
      receive: "क्या {items} प्राप्त दर्ज करूँ?",
      sale: "क्या {items} स्टॉक से घटा दूँ?",
      order: "क्या {items} का ऑर्डर तैयार करूँ?",
    },
    noOpenOrder: "कोई खुला ऑर्डर नहीं",
    newQuantity: "नई मात्रा?", chart: "स्टॉक चार्ट",
    updateStock: "इस सामान का स्टॉक बदलें", adjustAmount: "मात्रा",
    addToStock: "जोड़ें", removeFromStock: "घटाएँ",
    history: "स्टॉक इतिहास", showHistory: "इतिहास देखें", hideHistory: "इतिहास छिपाएँ",
    noHistory: "अभी तक स्टॉक में कोई पुष्ट बदलाव नहीं।", previousStock: "पहले",
    currentStock: "बाद में", historyReasons: { stock_in: "जोड़ा", sale: "घटाया / बिक्री", receive: "मिला" },
    confirm: "✔ पुष्टि", edit: "✎ बदलें", cancel: "✖ रद्द करें",
  },
  te: {
    chooseLanguage: "మీ భాషను ఎంచుకోండి", title: "కిరాణా స్టాక్",
    workspace: "ఇన్వెంటరీ వర్క్‌స్పేస్", language: "భాష",
    offlineBanner: "ఆఫ్‌లైన్ — సేవ్ చేసిన స్టాక్ చూపిస్తున్నాం. మళ్లీ కనెక్ట్ అయి నిర్ధారించే వరకు మార్పులు జరగవు.",
    dataLoadError: "స్టాక్ వివరాలు లోడ్ కాలేదు. మళ్లీ ప్రయత్నించడానికి పేజీని రిఫ్రెష్ చేయండి.",
    assistantName: "కిరాణా సహాయకుడు",
    agentWelcome: "నమస్కారం! స్టాక్ చూడటం, చేర్చటం, తీసివేయటం, వచ్చిన సరుకును నమోదు చేయటం, ఆర్డర్లు సిద్ధం చేయటం చేయగలను. తెలుగు, హిందీ లేదా ఇంగ్లీష్‌లో చెప్పండి. మార్పు ముందు నిర్ధారణ అడుగుతాను.",
    agentHelper: "ఏం కావాలో చెప్పండి. మార్పు చూపించి మీ నిర్ధారణ కోసం వేచి ఉంటాను.",
    taskHint: "చెప్పండి: “పాలు 20 చేర్చు”, “పాలు 18 వచ్చాయి”, “స్టాక్ చూపించు” లేదా “తక్కువ స్టాక్ ఆర్డర్ చేయి”.",
    you: "మీరు", thinking: "ఆలోచిస్తున్నాను…",
    chatPlaceholder: "మీకు ఏమి కావాలో చెప్పండి…",
    saveEdit: "మార్పును సేవ్ చేయండి",
    attachPhoto: "స్టాక్ ఫోటో జోడించండి",
    photoAlt: "జోడించిన స్టాక్ ఫోటో",
    photoAttached: "సూచన కోసం ఫోటో జోడించబడింది.",
    photoInstruction: "ఈ ఫోటో ఈ స్క్రీన్‌లోనే ఉంటుంది, అప్‌లోడ్ కాదు. ఫోటోతో స్టాక్ లెక్కించలేను. వచ్చిన ఉత్పత్తులు, పరిమాణాలు చెప్పండి; సేవ్ చేయడానికి ముందు మార్పులను చూపిస్తాను.",
    photoTooLarge: "8 MB కంటే చిన్న ఫోటోను ఎంచుకోండి.",
    photoReadError: "ఈ ఫోటో తెరవలేకపోయాను. మరోదాన్ని ఎంచుకోండి.",
    micUnavailable: "ఈ బ్రౌజర్‌లో వాయిస్ అందుబాటులో లేదు. టైప్ చేసి చెప్పవచ్చు.",
    voiceOffline: "ఈ బ్రౌజర్‌లో వాయిస్‌కు ఇంటర్నెట్ అవసరం కావచ్చు. ఆఫ్‌లైన్‌లో టైప్ చేయండి.",
    micDenied: "మైక్రోఫోన్ అనుమతి నిరాకరించబడింది. ఈ సైట్‌కు అనుమతి ఇచ్చి మళ్లీ ప్రయత్నించండి.",
    micNoSpeech: "స్పష్టంగా వినిపించలేదు. మళ్లీ మాట్లాడండి లేదా టైప్ చేయండి.",
    micError: "వాయిస్ ప్రారంభం కాలేదు. మైక్రోఫోన్ తనిఖీ చేసి మళ్లీ ప్రయత్నించండి.",
    networkError: "స్టాక్ సేవను చేరుకోలేకపోతున్నాను. కనెక్షన్ తనిఖీ చేసి మళ్లీ ప్రయత్నించండి.",
    invalidResponse: "స్టాక్ సేవ నుంచి చదవలేని సమాధానం వచ్చింది. మళ్లీ ప్రయత్నించండి.",
    requestFailed: "ఆ అభ్యర్థన పూర్తి కాలేదు. మళ్లీ ప్రయత్నించండి.",
    duplicateRecord: "ఈ పేరు సెటప్‌లో ఇప్పటికే ఉంది. ఉన్న జాబితాను చూడండి.",
    stockResponse: "ప్రస్తుత స్టాక్",
    stockStatus: { ok: "బాగుంది", low: "తక్కువ", out: "అయిపోయింది" },
    noLowStock: "తక్కువ స్టాక్ ఉత్పత్తులు లేవు; ఆర్డర్ చేయలేదు.",
    unknownResponse: "అర్థం కాలేదు. స్టాక్ చూడండి, చేర్చండి, తీసివేయండి, వచ్చిన సరుకును నమోదు చేయండి లేదా ఆర్డర్ చేయండి.",
    stockUpdated: "స్టాక్ సేవ్ చేయబడింది. తాజా స్టాక్ అడగండి లేదా చరిత్ర చూడండి.",
    receivedUpdated: "వచ్చిన స్టాక్ సేవ్ చేయబడింది; ప్రస్తుత స్టాక్, ఆర్డర్ స్థితి నవీకరించబడ్డాయి.",
    orderReady: "ఆర్డర్ నిర్ధారించి సేవ్ చేశాం. ఆర్డర్లలో చూడండి; WhatsAppలో పంపడం మీ చేతిలోనే ఉంటుంది.",
    inventorySnapshot: "స్టాక్ సంగ్రహం", inventoryHelper: "ప్రస్తుత స్టాక్ మరియు మళ్లీ ఆర్డర్ స్థాయి.",
    stockOnHand: "ప్రస్తుత స్టాక్", reorderLevel: "మళ్లీ ఆర్డర్ స్థాయి",
    noProducts: "ఇంకా స్టాక్ నమోదు కాలేదు. “పాలు 10 చేర్చు” అని చెప్పి మొదలుపెట్టండి.",
    noOrders: "నిర్ధారించిన ఆర్డర్లు ఇంకా లేవు.",
    speak: "🎤 మాట్లాడేందుకు నొక్కండి", listening: "వింటున్నాం…", type: "లేదా ఇక్కడ టైప్ చేయండి", send: "పంపండి",
    cancelled: "రద్దు చేయబడింది", offline: "ఆఫ్‌లైన్",
    offlineBody: "మీ మాటలు భద్రంగా ఉన్నాయి; నిర్ధారణ పంపలేదు.",
    reconnect: "నిర్ధారించడానికి, మార్చడానికి లేదా రద్దు చేయడానికి కనెక్ట్ చేయండి.",
    stock: "స్టాక్", lowCount: "గమనించాలి", whatsapp: "వాట్సాప్",
    whatsappHint: "ముందే నింపిన సందేశం తెరుచుకుంటుంది. చూసి WhatsAppలో Send నొక్కండి.",
    setup: "దుకాణం సెటప్", distributorName: "పంపిణీదారు పేరు",
    whatsappNumber: "వాట్సాప్ నంబర్", addDistributor: "పంపిణీదారుని సమీక్షించండి",
    confirmAddDistributor: "పంపిణీదారుని చేర్చడాన్ని నిర్ధారించండి", cancelAddDistributor: "రద్దు",
    distributorPending: "ఈ పంపిణీదారు మీ దుకాణం సెటప్‌లో సేవ్ అవుతారు.",
    distributorAdded: "పంపిణీదారు సేవ్ చేయబడ్డారు.",
    orders: "ఆర్డర్లు",
    categories: "ఉత్పత్తి గుంపులు",
    categoryName: "గుంపు పేరు",
    categoryDistributor: "ఈ గుంపుకు ప్రధాన పంపిణీదారు",
    reviewCategory: "గుంపును చూడండి",
    confirmAddCategory: "గుంపు చేర్పును నిర్ధారించండి",
    categoryPending: "ఈ గుంపులోని ఉత్పత్తులు వేరే పంపిణీదారుని ఎంచుకోకపోతే ఈ పంపిణీదారునే వాడతాయి.",
    categoryAdded: "ఉత్పత్తి గుంపు సేవ్ అయింది.",
    category: "ఉత్పత్తి గుంపు",
    noCategory: "గుంపు లేదు",
    useCategorySupplier: "గుంపు పంపిణీదారుని వాడండి",
    preferredDistributor: "ఈ ఉత్పత్తికి ఇష్టమైన పంపిణీదారు",
    supplierOptions: "ఈ ఉత్పత్తికి ఇతర పంపిణీదారులు",
    supplierOptionsHint: "ఒకటి లేదా ఎక్కువ ప్రత్యామ్నాయాలు ఎంచుకోండి; ఆర్డర్లు ఇష్టమైన లేదా గుంపు పంపిణీదారునికి వెళ్తాయి.",
    reorder: "మళ్లీ ఆర్డర్ స్థాయి", unassigned: "కేటాయించలేదు",
    confirmChanges: "మార్పులను నిర్ధారించండి",
    couldNotSave: "భద్రపరచలేకపోయాం", savedWords: "మాటలు భద్రంగా ఉన్నాయి; కనెక్ట్ అయినప్పుడు పంపుతాం.",
    orderStatus: { sent: "నిర్ధారించబడింది", partial: "పాక్షికం", received: "స్వీకరించబడింది" },
    confirmPrompt: "చూసి, నిర్ధారించండి, మార్చండి లేదా రద్దు చేయండి.",
    actionQuestions: {
      add: "{items} స్టాక్‌లో చేర్చనా?",
      receive: "{items} అందిన సరుకుగా నమోదు చేయనా?",
      sale: "స్టాక్ నుంచి {items} తీసివేయనా?",
      order: "{items} ఆర్డర్ సిద్ధం చేయనా?",
    },
    noOpenOrder: "తెరిచి ఉన్న ఆర్డర్ లేదు",
    newQuantity: "కొత్త పరిమాణం?", chart: "స్టాక్ చార్ట్",
    updateStock: "ఈ ఉత్పత్తి స్టాక్ మార్చండి", adjustAmount: "పరిమాణం",
    addToStock: "చేర్చండి", removeFromStock: "తీసివేయండి",
    history: "స్టాక్ చరిత్ర", showHistory: "చరిత్ర చూడండి", hideHistory: "చరిత్ర దాచండి",
    noHistory: "ఇంకా నిర్ధారించిన స్టాక్ మార్పులు లేవు.", previousStock: "ముందు",
    currentStock: "తర్వాత", historyReasons: { stock_in: "చేర్చారు", sale: "తీసివేత / అమ్మకం", receive: "వచ్చింది" },
    confirm: "✔ నిర్ధారించండి", edit: "✎ మార్చండి", cancel: "✖ రద్దు",
  },
};

function speak(text, lang) {
  if (!("speechSynthesis" in window) || !text) return;
  window.speechSynthesis.cancel();
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = LANGS[lang].speech;
  window.speechSynthesis.speak(utterance);
}

function readQueue(language = "en") {
  try {
    const saved = JSON.parse(localStorage.getItem(QUEUE_KEY) || "[]");
    if (!Array.isArray(saved)) return [];
    return saved.map((entry) => {
      if (typeof entry === "string") return { text: entry, language };
      if (typeof entry?.text !== "string") return null;
      return {
        text: entry.text,
        language: LANGS[entry.language] ? entry.language : language,
      };
    }).filter(Boolean);
  } catch {
    return [];
  }
}

function writeQueue(queue) {
  localStorage.setItem(QUEUE_KEY, JSON.stringify(queue));
}

export default function App() {
  const [lang, setLang] = useState(localStorage.getItem("kirana-lang") || "");
  const t = COPY[lang] || COPY.en;
  const [userId] = useState(() => localStorage.getItem("kirana-user") || "shop-1");
  const [text, setText] = useState("");
  const [chatMessages, setChatMessages] = useState([]);
  const [clarification, setClarification] = useState(null);
  const [thinking, setThinking] = useState(false);
  const [editingActionId, setEditingActionId] = useState(null);
  const [actingActions, setActingActions] = useState({});
  const [editQuantity, setEditQuantity] = useState("");
  const chatEndRef = useRef(null);
  const photoInputRef = useRef(null);
  const recognitionRef = useRef(null);
  const queueProcessingRef = useRef(false);
  const sendInFlightRef = useRef(false);
  const actionRequestsRef = useRef(new Set());
  const [stock, setStock] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem("kirana-last-stock") || "[]");
    } catch {
      return [];
    }
  });
  const [history, setHistory] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem("kirana-stock-history") || "[]");
    } catch {
      return [];
    }
  });
  const [historyOpen, setHistoryOpen] = useState(false);
  const [distributors, setDistributors] = useState([]);
  const [categories, setCategories] = useState([]);
  const [products, setProducts] = useState([]);
  const [orders, setOrders] = useState([]);
  const [ordersOpen, setOrdersOpen] = useState(false);
  const [online, setOnline] = useState(navigator.onLine);
  const [connectionChecked, setConnectionChecked] = useState(false);
  const [dataLoadError, setDataLoadError] = useState("");
  const [listening, setListening] = useState(false);
  const [setupName, setSetupName] = useState("");
  const [setupPhone, setSetupPhone] = useState("");
  const [pendingDistributor, setPendingDistributor] = useState(null);
  const [savingDistributor, setSavingDistributor] = useState(false);
  const distributorRequestRef = useRef(false);
  const [categoryName, setCategoryName] = useState("");
  const [categoryDistributorId, setCategoryDistributorId] = useState("");
  const [pendingCategory, setPendingCategory] = useState(null);
  const [savingCategory, setSavingCategory] = useState(false);
  const categoryRequestRef = useRef(false);
  const [adjustmentQuantities, setAdjustmentQuantities] = useState({});

  useEffect(() => {
    if (lang) {
      setChatMessages((messages) => {
        const welcome = { id: "welcome", role: "assistant", text: t.agentWelcome };
        return messages.length
          ? messages.map((message) => message.id === "welcome" ? welcome : message)
          : [welcome];
      });
    }
  }, [lang, t.agentWelcome]);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView?.({ behavior: "smooth", block: "end" });
  }, [chatMessages, thinking]);

  function reportLoadFailure(error) {
    const disconnected = error instanceof TypeError || !navigator.onLine;
    setOnline(!disconnected);
    setConnectionChecked(true);
    if (!disconnected) setDataLoadError(t.dataLoadError);
  }

  const loadStock = () =>
    fetch(`${API}/api/stock`)
      .then(responseJson)
      .then((data) => {
        setStock(data);
        localStorage.setItem("kirana-last-stock", JSON.stringify(data));
        setOnline(true);
        setConnectionChecked(true);
      })
      .catch(reportLoadFailure);

  const loadSetup = () =>
    Promise.all([
      fetch(`${API}/api/distributors`).then(responseJson),
      fetch(`${API}/api/products`).then(responseJson),
      fetch(`${API}/api/categories`).then(responseJson),
    ]).then(([dist, prods, groups]) => {
      setDistributors(dist);
      setProducts(prods);
      setCategories(groups);
      setOnline(true);
      setConnectionChecked(true);
    }).catch(reportLoadFailure);

  const loadOrders = () =>
    fetch(`${API}/api/orders`)
      .then(responseJson)
      .then((data) => {
        setOrders(data);
        setOnline(true);
        setConnectionChecked(true);
      })
      .catch(reportLoadFailure);

  const loadHistory = () =>
    fetch(`${API}/api/stock/history`)
      .then(responseJson)
      .then((data) => {
        setHistory(data);
        localStorage.setItem("kirana-stock-history", JSON.stringify(data));
        setOnline(true);
        setConnectionChecked(true);
      })
      .catch(reportLoadFailure);

  useEffect(() => {
    if (!lang) return;
    setDataLoadError("");
    loadStock();
    loadSetup();
    loadOrders();
  }, [lang]);

  useEffect(() => {
    const handleOnline = () => {
      setConnectionChecked(false);
      loadStock();
      loadSetup();
      loadOrders();
      flushQueue();
    };
    const handleOffline = () => {
      setOnline(false);
      setConnectionChecked(true);
    };
    window.addEventListener("online", handleOnline);
    window.addEventListener("offline", handleOffline);
    return () => {
      window.removeEventListener("online", handleOnline);
      window.removeEventListener("offline", handleOffline);
    };
  }, [lang, userId]);

  async function flushQueue() {
    if (queueProcessingRef.current) return;
    queueProcessingRef.current = true;
    try {
      while (navigator.onLine) {
        const current = readQueue(lang);
        if (!current.length) return;
        const request = current[0];
        let serverResponded = false;
        try {
          const response = await fetch(`${API}/api/voice`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              text: request.text,
              user_id: userId,
              language: request.language,
            }),
          });
          serverResponded = true;
          const data = await responseJson(response);
          const remaining = readQueue(lang).slice(1);
          writeQueue(remaining);
          setOnline(true);
          setConnectionChecked(true);
          if (data.status === "needs_verification") {
            setClarification({ utterance: request.text, question: data.question });
          }
          say(toReply(data, request.language), request.language);
          if (data.status === "awaiting_confirmation" || data.status === "needs_verification") {
            return;
          }
        } catch (error) {
          setOnline(serverResponded);
          setConnectionChecked(true);
          if (serverResponded) {
            const copy = COPY[request.language] || COPY.en;
            say({
              kind: "error",
              title: copy.couldNotSave,
              body: errorText(error, copy),
              spoken: null,
            }, request.language);
          } else {
            const copy = COPY[request.language] || COPY.en;
            say({ kind: "error", title: copy.offline, body: copy.offlineBody, spoken: null },
              request.language);
          }
          return;
        }
      }
    } finally {
      queueProcessingRef.current = false;
    }
  }

  const appendChatMessage = (message) => {
    setChatMessages((previous) => [
      ...previous.slice(-79),
      { id: `${Date.now()}-${Math.random()}`, ...message },
    ]);
  };

  function attachPhoto(event) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    if (!file.type.startsWith("image/")) {
      say({ kind: "error", title: t.photoReadError, spoken: null });
      return;
    }
    if (file.size > 8 * 1024 * 1024) {
      say({ kind: "error", title: t.photoTooLarge, spoken: null });
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result !== "string") {
        say({ kind: "error", title: t.photoReadError, spoken: null });
        return;
      }
      appendChatMessage({ role: "user", text: t.photoAttached, image: reader.result });
      say({ kind: "question", title: t.photoInstruction, spoken: null });
    };
    reader.onerror = () => say({ kind: "error", title: t.photoReadError, spoken: null });
    reader.readAsDataURL(file);
  }

  const say = (message, replyLang = lang) => {
    setChatMessages((previous) => {
      const current = message.action
        ? previous.map((entry) => entry.action?.id === message.action.id
          ? { ...entry, action: null }
          : entry)
        : previous;
      return [
        ...current.slice(-79),
        {
          id: `${Date.now()}-${Math.random()}`,
          role: "assistant",
          text: message.title,
          body: message.body,
          kind: message.kind,
          action: message.action,
        },
      ];
    });
    if (message.spoken && LANGS[replyLang]) speak(message.spoken, replyLang);
  };

  async function send(utterance) {
    if (!utterance.trim() || sendInFlightRef.current) return;
    sendInFlightRef.current = true;
    const userText = utterance.trim();
    setText("");
    appendChatMessage({ role: "user", text: userText });
    const isClarification = Boolean(clarification);
    const requestText = clarification
      ? resolveClarification(clarification.utterance, userText)
      : userText;
    setClarification(null);
    setThinking(true);
    const queuedRequest = { text: requestText, language: lang };
    const existingQueue = readQueue(lang);
    if (existingQueue.length || !navigator.onLine) {
      try {
        const nextQueue = isClarification
          ? [queuedRequest, ...existingQueue]
          : [...existingQueue, queuedRequest];
        writeQueue(nextQueue);
        if (!navigator.onLine) {
          setOnline(false);
          setConnectionChecked(true);
          say({ kind: "error", title: t.offline, spoken: t.savedWords, body: t.offlineBody });
        } else {
          await flushQueue();
        }
      } finally {
        setThinking(false);
        sendInFlightRef.current = false;
      }
      return;
    }
    let serverResponded = false;
    try {
      const response = await fetch(`${API}/api/voice`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: requestText, user_id: userId, language: lang }),
      });
      serverResponded = true;
      const data = await responseJson(response);
      setOnline(true);
      setConnectionChecked(true);
      if (data.status === "needs_verification") {
        setClarification({ utterance: requestText, question: data.question });
      }
      say(toReply(data, lang));
    } catch (error) {
      if (serverResponded) {
        setOnline(true);
        setConnectionChecked(true);
        say({ kind: "error", title: t.couldNotSave, body: errorText(error, t), spoken: null });
        return;
      }
      const nextQueue = [...readQueue(lang), queuedRequest];
      writeQueue(nextQueue);
      setOnline(false);
      setConnectionChecked(true);
      say({
        kind: "error",
        title: t.offline,
        spoken: t.savedWords,
        body: t.offlineBody,
      });
    } finally {
      setThinking(false);
      sendInFlightRef.current = false;
    }
  }

  async function act(id, verb, body, actionKind) {
    if (actionRequestsRef.current.has(id)) return;
    actionRequestsRef.current.add(id);
    setActingActions((current) => ({ ...current, [id]: true }));
    let serverResponded = false;
    try {
      if (!navigator.onLine) {
        say({ kind: "error", title: t.offline, spoken: null, body: t.reconnect });
        return;
      }
      const response = await fetch(`${API}/api/actions/${id}/${verb}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: body ? JSON.stringify(body) : undefined,
      });
      serverResponded = true;
      const data = await responseJson(response);
      setOnline(true);
      setConnectionChecked(true);
      setChatMessages((messages) => messages.map((message) =>
        message.action?.id === id ? { ...message, action: null } : message));
      if (verb === "confirm") {
        if (actionKind === "order") {
          setOrdersOpen(true);
        }
        const confirmation = actionKind === "order"
          ? t.orderReady
          : actionKind === "receive"
            ? t.receivedUpdated
            : t.stockUpdated;
        say({ kind: "done", title: confirmation, body: "", spoken: confirmation });
        loadStock();
        loadOrders();
        if (historyOpen) loadHistory();
        flushQueue();
      } else if (verb === "cancel") {
        say({ kind: "info", title: t.cancelled, body: "", spoken: t.cancelled });
        flushQueue();
      } else {
        say(toReply({ status: "awaiting_confirmation", action: data }, lang));
      }
    } catch (error) {
      setOnline(serverResponded);
      setConnectionChecked(true);
      say({ kind: "error", title: t.couldNotSave, spoken: null, body: errorText(error, t) });
    } finally {
      actionRequestsRef.current.delete(id);
      setActingActions((current) => {
        const next = { ...current };
        delete next[id];
        return next;
      });
    }
  }

  async function proposeStockAdjustment(product, direction) {
    const quantity = Number(adjustmentQuantities[product]);
    if (!Number.isFinite(quantity) || quantity <= 0) {
      say({ kind: "error", title: t.adjustAmount, body: t.newQuantity, spoken: null });
      return;
    }
    let serverResponded = false;
    try {
      const response = await fetch(`${API}/api/stock/adjust`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ product, quantity, direction, language: lang }),
      });
      serverResponded = true;
      const data = await responseJson(response);
      setOnline(true);
      setConnectionChecked(true);
      say(toReply(data, lang));
    } catch (error) {
      setOnline(serverResponded);
      setConnectionChecked(true);
      say({ kind: "error", title: t.couldNotSave, body: errorText(error, t), spoken: null });
    }
  }

  function listen() {
    if (!navigator.onLine) {
      say({ kind: "info", title: t.voiceOffline, spoken: null });
      return;
    }
    const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Recognition) {
      say({ kind: "info", title: t.micUnavailable, spoken: null });
      return;
    }
    if (recognitionRef.current) return;
    const recognition = new Recognition();
    recognitionRef.current = recognition;
    recognition.lang = LANGS[lang].speech;
    recognition.interimResults = false;
    recognition.onstart = () => setListening(true);
    recognition.onend = () => {
      setListening(false);
      if (recognitionRef.current === recognition) recognitionRef.current = null;
    };
    recognition.onerror = (event) => {
      const message = event.error === "not-allowed" || event.error === "service-not-allowed"
        ? t.micDenied
        : event.error === "no-speech"
          ? t.micNoSpeech
          : t.micError;
      setListening(false);
      if (recognitionRef.current === recognition) recognitionRef.current = null;
      say({ kind: "error", title: message, spoken: null });
    };
    recognition.onresult = (event) => {
      const heard = event.results?.[0]?.[0]?.transcript?.trim();
      if (!heard) {
        say({ kind: "question", title: t.micNoSpeech, spoken: null });
        return;
      }
      setText(heard);
      send(heard);
    };
    try {
      recognition.start();
    } catch (error) {
      recognitionRef.current = null;
      setListening(false);
      say({
        kind: "error",
        title: t.micError,
        body: error instanceof Error ? error.message : "",
        spoken: null,
      });
    }
  }

  async function addDistributor(event) {
    event.preventDefault();
    if (!setupName.trim()) return;
    setPendingDistributor({
      name: setupName.trim(),
      phone: setupPhone.trim() || null,
    });
  }

  async function confirmDistributor() {
    if (!pendingDistributor || distributorRequestRef.current) return;
    distributorRequestRef.current = true;
    setSavingDistributor(true);
    try {
      const response = await fetch(`${API}/api/distributors`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(pendingDistributor),
      });
      await responseJson(response);
      setPendingDistributor(null);
      setSetupName("");
      setSetupPhone("");
      setOnline(true);
      setConnectionChecked(true);
      say({ kind: "done", title: t.distributorAdded, body: "", spoken: t.distributorAdded });
      loadSetup();
    } catch (error) {
      setOnline(!(error instanceof TypeError));
      setConnectionChecked(true);
      say({ kind: "error", title: t.couldNotSave, body: errorText(error, t), spoken: null });
    } finally {
      distributorRequestRef.current = false;
      setSavingDistributor(false);
    }
  }

  function reviewCategory(event) {
    event.preventDefault();
    if (!categoryName.trim()) return;
    setPendingCategory({
      name: categoryName.trim(),
      distributor_id: categoryDistributorId ? Number(categoryDistributorId) : null,
    });
  }

  async function confirmCategory() {
    if (!pendingCategory || categoryRequestRef.current) return;
    categoryRequestRef.current = true;
    setSavingCategory(true);
    try {
      const response = await fetch(`${API}/api/categories`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(pendingCategory),
      });
      await responseJson(response);
      setPendingCategory(null);
      setCategoryName("");
      setCategoryDistributorId("");
      setOnline(true);
      setConnectionChecked(true);
      say({ kind: "done", title: t.categoryAdded, body: "", spoken: t.categoryAdded });
      loadSetup();
    } catch (error) {
      setOnline(!(error instanceof TypeError));
      setConnectionChecked(true);
      say({ kind: "error", title: t.couldNotSave, body: errorText(error, t), spoken: null });
    } finally {
      categoryRequestRef.current = false;
      setSavingCategory(false);
    }
  }

  async function updateCategory(category) {
    try {
      const response = await fetch(`${API}/api/categories/${category.id}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: category.name,
          distributor_id: category.distributor_id ? Number(category.distributor_id) : null,
        }),
      });
      await responseJson(response);
      say({ kind: "done", title: t.confirmChanges, body: "", spoken: null });
      loadSetup();
    } catch (error) {
      setOnline(!(error instanceof TypeError));
      setConnectionChecked(true);
      say({ kind: "error", title: t.couldNotSave, body: errorText(error, t), spoken: null });
    }
  }

  async function updateProduct(product) {
    try {
      const response = await fetch(`${API}/api/products/${product.id}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          reorder_level: Number(product.reorder_level),
          distributor_id: product.distributor_id ? Number(product.distributor_id) : null,
          category_id: product.category_id ? Number(product.category_id) : null,
          distributor_ids: (product.distributor_ids || []).map(Number),
        }),
      });
      await responseJson(response);
      say({ kind: "done", title: t.confirmChanges, body: "", spoken: null });
      loadSetup();
    } catch (error) {
      setOnline(!(error instanceof TypeError));
      setConnectionChecked(true);
      say({ kind: "error", title: t.couldNotSave, body: errorText(error, t), spoken: null });
    }
  }

  const lowCount = useMemo(
    () => stock.filter((item) => item.status !== "ok").length,
    [stock],
  );

  if (!lang) {
    return (
      <main className="setup-screen">
        <h1>{COPY.en.chooseLanguage}</h1>
        <div className="language-buttons">
          {Object.entries(LANGS).map(([code, language]) => (
            <button
              key={code}
              onClick={() => {
                localStorage.setItem("kirana-lang", code);
                setLang(code);
              }}
            >
              {language.label}
            </button>
          ))}
        </div>
      </main>
    );
  }

  return (
    <main className="app">
      <header className="app-header">
        <div className="brand-lockup">
          <span className="brand-mark" aria-hidden="true">K</span>
          <div>
            <p className="eyebrow">{t.workspace}</p>
            <h1>{t.title}</h1>
          </div>
        </div>
        <div className="header-controls">
          <label className="language-control">
            <span>{t.language}</span>
            <select
              value={lang}
              onChange={(event) => {
                localStorage.setItem("kirana-lang", event.target.value);
                setLang(event.target.value);
              }}
            >
              {Object.entries(LANGS).map(([code, language]) => (
                <option key={code} value={code}>{language.label}</option>
              ))}
            </select>
          </label>
        </div>
      </header>

      {connectionChecked && !online && (
        <section className="offline-banner" role="status">{t.offlineBanner}</section>
      )}
      {dataLoadError && <p className="load-error" role="alert">{dataLoadError}</p>}

      <section className="agent-chat" aria-label={t.assistantName}>
        <div className="agent-chat-heading">
          <div>
            <p className="eyebrow">{t.assistantName}</p>
            <h2>{t.agentHelper}</h2>
          </div>
          <span className="chat-voice-label">{t.speak} · {t.type}</span>
        </div>
        <div className="chat-log" role="log" aria-live="polite">
          {chatMessages.map((message) => (
            <article key={message.id} className={`chat-message ${message.role} ${message.kind || ""}`}>
              <span className="chat-author">
                {message.role === "assistant" ? t.assistantName : t.you}
              </span>
                        <p>{message.action
                          ? toReply({ status: "awaiting_confirmation", action: message.action }, lang).title
                          : message.text}</p>
              {message.image && (
                <img className="chat-photo" src={message.image} alt={t.photoAlt} />
              )}
              {message.body && <p className="chat-message-body">{message.body}</p>}
              {message.action && (
                editingActionId === message.action.id ? (
                  <form
                    className="chat-edit-form"
                    onSubmit={(event) => {
                      event.preventDefault();
                      const quantity = Number(editQuantity);
                      if (quantity > 0) {
                        act(
                          message.action.id,
                          "edit",
                          { item_index: 0, qty: quantity },
                          message.action.kind,
                        );
                        setEditingActionId(null);
                      }
                    }}
                  >
                    <label>
                      {t.newQuantity}
                      <input
                        type="number"
                        min="0.01"
                        step="any"
                        value={editQuantity}
                        onChange={(event) => setEditQuantity(event.target.value)}
                        disabled={actingActions[message.action.id]}
                        required
                      />
                    </label>
                    <button type="submit" disabled={actingActions[message.action.id]}>{t.saveEdit}</button>
                    <button type="button" disabled={actingActions[message.action.id]} onClick={() => setEditingActionId(null)}>
                      {t.cancel}
                    </button>
                  </form>
                ) : (
                  <div className="actions">
                    <button
                      disabled={actingActions[message.action.id]}
                      onClick={() => act(message.action.id, "confirm", undefined, message.action.kind)}
                    >
                      {t.confirm}
                    </button>
                    <button onClick={() => {
                      setEditQuantity(String(message.action.payload?.items?.[0]?.qty || ""));
                      setEditingActionId(message.action.id);
                    }} disabled={actingActions[message.action.id]}>{t.edit}</button>
                    <button
                      disabled={actingActions[message.action.id]}
                      onClick={() => act(message.action.id, "cancel", undefined, message.action.kind)}
                    >
                      {t.cancel}
                    </button>
                  </div>
                )
              )}
            </article>
          ))}
          {thinking && (
            <article className="chat-message assistant thinking">
              <span className="chat-author">{t.assistantName}</span>
              <p>{t.thinking}</p>
            </article>
          )}
          <div ref={chatEndRef} />
        </div>
        <form
          className="chat-composer"
          onSubmit={(event) => {
            event.preventDefault();
            send(text);
            setText("");
          }}
        >
          <div className="chat-input-tools">
            <button
              type="button"
              className={`mic ${listening ? "on" : ""}`}
              onClick={listen}
              aria-label={listening ? t.listening : t.speak}
              disabled={thinking}
            >
              {listening ? t.listening : t.speak}
            </button>
            <button
              type="button"
              className="photo-button"
              onClick={() => photoInputRef.current?.click()}
              aria-label={t.attachPhoto}
              disabled={thinking}
            >
              📷
            </button>
            <input
              ref={photoInputRef}
              className="photo-input"
              type="file"
              accept="image/*"
              aria-label={t.attachPhoto}
              onChange={attachPhoto}
            />
          </div>
          <input
            value={text}
            onChange={(event) => setText(event.target.value)}
            placeholder={t.chatPlaceholder}
            aria-label={t.chatPlaceholder}
            disabled={thinking}
          />
          <button type="submit" disabled={thinking || !text.trim()}>{t.send}</button>
        </form>
        <p className="chat-task-hint">{t.taskHint}</p>
      </section>

      <div className="workspace-sections">
        <details
          className="workflow-card secondary-section orders-view"
          open={ordersOpen}
          onToggle={(event) => setOrdersOpen(event.currentTarget.open)}
        >
          <summary>{t.orders}</summary>
          {orders.length === 0 && <p className="empty-state">{t.noOrders}</p>}
          <div className="order-list">
            {orders.map((order) => (
              <article className="order-card" key={order.id}>
                <div className="order-heading">
                  <h3>{order.distributor_name || t.unassigned}</h3>
                  <span className={`order-status ${order.status}`}>
                    {t.orderStatus[order.status] || order.status}
                  </span>
                </div>
                {order.items.map((item, index) => (
                  <p key={`${item.product}-${index}`}>
                    {localizedProduct(item.product, lang)}: {item.qty} {localizedUnit(item.unit, lang, item.qty)}
                  </p>
                ))}
                {order.status === "sent" && order.distributor_phone && (
                  <>
                    <a
                      className="whatsapp"
                      target="_blank"
                      rel="noreferrer"
                      href={whatsappLink(order, lang)}
                    >
                      {t.whatsapp}
                    </a>
                    <p className="whatsapp-hint">{t.whatsappHint}</p>
                  </>
                )}
              </article>
            ))}
          </div>
        </details>

          <section className="workflow-card stock-card">
            <div className="section-heading stock-heading">
              <div>
                <p className="eyebrow">{t.inventorySnapshot}</p>
                <h2>{t.stock}</h2>
              </div>
              {lowCount > 0 && <span className="low-badge">{lowCount} {t.lowCount}</span>}
            </div>
            <p className="section-description">{t.inventoryHelper}</p>
            <button
              type="button"
              className="history-toggle"
              aria-expanded={historyOpen}
              onClick={() => {
                const opening = !historyOpen;
                setHistoryOpen(opening);
                if (opening) loadHistory();
              }}
            >
              {historyOpen ? t.hideHistory : t.showHistory}
            </button>
            {stock.length === 0 ? (
              <p className="empty-state">{t.noProducts}</p>
            ) : (
              <ul className="stock">
                {stock.map((item) => (
                  <li key={item.product} className={item.status}>
                    <div className="stock-meta">
                      <span className="stock-name">{localizedProduct(item.product, lang)}</span>
                      <span className="stock-quantity">
                        {item.quantity} {localizedUnit(item.unit, lang, item.quantity)}
                      </span>
                    </div>
                    <div className="bar" aria-label={`${localizedProduct(item.product, lang)} ${t.chart}`}>
                      <span
                        className="reorder-marker"
                        style={{
                          left: `${item.reorder_level > 0
                            ? Math.min(100, (item.reorder_level / (item.reorder_level * 2)) * 100)
                            : 0}%`,
                        }}
                      />
                      <div
                        className="bar-fill"
                        style={{
                          width: `${item.reorder_level > 0
                            ? Math.min(100, (item.quantity / (item.reorder_level * 2)) * 100)
                            : item.quantity > 0 ? 100 : 0}%`,
                        }}
                      />
                    </div>
                    <details className="stock-adjustment">
                      <summary>{t.updateStock}</summary>
                      <div className="stock-adjustment-controls">
                        <input
                          type="number"
                          min="0.01"
                          step="any"
                          aria-label={`${t.adjustAmount} ${item.product}`}
                          placeholder={t.adjustAmount}
                          value={adjustmentQuantities[item.product] || ""}
                          onChange={(event) => setAdjustmentQuantities((values) => ({
                            ...values,
                            [item.product]: event.target.value,
                          }))}
                        />
                        <button
                          type="button"
                          onClick={() => proposeStockAdjustment(item.product, "add")}
                        >
                          {t.addToStock}
                        </button>
                        <button
                          type="button"
                          className="remove-stock"
                          onClick={() => proposeStockAdjustment(item.product, "remove")}
                        >
                          {t.removeFromStock}
                        </button>
                      </div>
                    </details>
                  </li>
                ))}
              </ul>
            )}
            <div className="chart-legend">
              <span><i className="legend-stock" />{t.stockOnHand}</span>
              <span><i className="legend-reorder" />{t.reorderLevel}</span>
            </div>
            {historyOpen && (
              <section className="stock-history" aria-label={t.history}>
                <h3>{t.history}</h3>
                {history.length === 0 ? (
                  <p className="empty-state">{t.noHistory}</p>
                ) : (
                  <ol>
                    {history.map((entry, index) => (
                      <li key={`${entry.product}-${entry.created_at}-${index}`}>
                        <div className="history-item-heading">
                          <strong>{localizedProduct(entry.product, lang)}</strong>
                          <time>{entry.created_at}</time>
                        </div>
                        <span>
                          {t.historyReasons[entry.reason] || entry.reason}
                          {": "}
                          {entry.change > 0 ? "+" : ""}
                          {entry.change} {localizedUnit(entry.unit, lang, entry.change)}
                        </span>
                        <p>
                          {t.previousStock}: {entry.previous_quantity}{" "}
                          {localizedUnit(entry.unit, lang, entry.quantity)} → {t.currentStock}: {entry.quantity}{" "}
                          {localizedUnit(entry.unit, lang, entry.quantity)}
                        </p>
                      </li>
                    ))}
                  </ol>
                )}
              </section>
            )}
          </section>

          <details className="setup workflow-card">
            <summary>{t.setup}</summary>
            <form onSubmit={addDistributor} className="distributor-form">
              <input
                value={setupName}
                onChange={(event) => setSetupName(event.target.value)}
                placeholder={t.distributorName}
                maxLength={120}
                required
              />
              <input
                value={setupPhone}
                onChange={(event) => setSetupPhone(event.target.value)}
                placeholder={t.whatsappNumber}
                inputMode="tel"
                maxLength={40}
              />
              <button type="submit">{t.addDistributor}</button>
            </form>
            {pendingDistributor && (
              <section className="setup-confirm distributor-confirm">
                <strong>
                  {pendingDistributor.name}
                  {pendingDistributor.phone ? ` · ${pendingDistributor.phone}` : ""}
                </strong>
                <p>{t.distributorPending}</p>
                <div className="actions">
                  <button
                    type="button"
                    disabled={savingDistributor}
                    onClick={confirmDistributor}
                  >
                    {t.confirmAddDistributor}
                  </button>
                  <button
                    type="button"
                    disabled={savingDistributor}
                    onClick={() => setPendingDistributor(null)}
                  >
                    {t.cancelAddDistributor}
                  </button>
                </div>
              </section>
            )}
            <ul className="setup-list distributor-list">
              {distributors.map((distributor) => (
                <li key={distributor.id}>
                  <strong>{distributor.name}</strong>
                  {distributor.phone && <span>{distributor.phone}</span>}
                </li>
              ))}
            </ul>

            <form onSubmit={reviewCategory} className="category-form">
              <h3>{t.categories}</h3>
              <input
                value={categoryName}
                onChange={(event) => setCategoryName(event.target.value)}
                placeholder={t.categoryName}
                maxLength={80}
                required
              />
              <label>
                {t.categoryDistributor}
                <select
                  value={categoryDistributorId}
                  onChange={(event) => setCategoryDistributorId(event.target.value)}
                >
                  <option value="">{t.unassigned}</option>
                  {distributors.map((distributor) => (
                    <option key={distributor.id} value={distributor.id}>{distributor.name}</option>
                  ))}
                </select>
              </label>
              <button type="submit">{t.reviewCategory}</button>
            </form>
            {pendingCategory && (
              <section className="setup-confirm category-confirm">
                <strong>{pendingCategory.name}</strong>
                <p>{t.categoryPending}</p>
                <div className="actions">
                  <button
                    type="button"
                    disabled={savingCategory}
                    onClick={confirmCategory}
                  >
                    {t.confirmAddCategory}
                  </button>
                  <button
                    type="button"
                    disabled={savingCategory}
                    onClick={() => setPendingCategory(null)}
                  >
                    {t.cancelAddDistributor}
                  </button>
                </div>
              </section>
            )}
            <ul className="setup-list category-list">
              {categories.map((category) => (
                <li key={category.id}>
                  <strong>{category.name} · {category.product_count}</strong>
                  <label>
                    {t.categoryDistributor}
                    <select
                      value={category.distributor_id || ""}
                      onChange={(event) => setCategories((items) => items.map((item) =>
                        item.id === category.id
                          ? { ...item, distributor_id: event.target.value }
                          : item))}
                    >
                      <option value="">{t.unassigned}</option>
                      {distributors.map((distributor) => (
                        <option key={distributor.id} value={distributor.id}>{distributor.name}</option>
                      ))}
                    </select>
                  </label>
                  <button
                    type="button"
                    aria-label={`${t.confirmChanges}: ${category.name}`}
                    onClick={() => updateCategory(category)}
                  >
                    {t.confirmChanges}
                  </button>
                </li>
              ))}
            </ul>

            <ul className="setup-list">
              {products.map((product) => (
                <li key={product.id}>
                  <strong>{localizedProduct(product.name, lang)}</strong>
                  <label>
                    {t.reorder}
                    <input
                      type="number"
                      value={product.reorder_level}
                      onChange={(event) => setProducts((items) => items.map((item) =>
                        item.id === product.id
                          ? { ...item, reorder_level: event.target.value }
                          : item))}
                    />
                  </label>
                  <label>
                    {t.category}
                    <select
                      value={product.category_id || ""}
                      onChange={(event) => setProducts((items) => items.map((item) =>
                        item.id === product.id
                          ? { ...item, category_id: event.target.value }
                          : item))}
                    >
                      <option value="">{t.noCategory}</option>
                      {categories.map((category) => (
                        <option key={category.id} value={category.id}>{category.name}</option>
                      ))}
                    </select>
                  </label>
                  <label>
                    {t.preferredDistributor}
                    <select
                      value={product.distributor_id || ""}
                      onChange={(event) => setProducts((items) => items.map((item) =>
                        item.id === product.id
                          ? { ...item, distributor_id: event.target.value }
                          : item))}
                    >
                      <option value="">{t.useCategorySupplier}</option>
                      {distributors.map((distributor) => (
                        <option key={distributor.id} value={distributor.id}>{distributor.name}</option>
                      ))}
                    </select>
                  </label>
                  <label>
                    {t.supplierOptions}
                    <select
                      multiple
                      value={(product.distributor_ids || []).map(String)}
                      onChange={(event) => setProducts((items) => items.map((item) =>
                        item.id === product.id
                          ? {
                            ...item,
                            distributor_ids: Array.from(
                              event.target.selectedOptions,
                              (option) => option.value,
                            ),
                          }
                          : item))}
                    >
                      {distributors.map((distributor) => (
                        <option key={distributor.id} value={distributor.id}>{distributor.name}</option>
                      ))}
                    </select>
                    <small>{t.supplierOptionsHint}</small>
                  </label>
                  <button
                    type="button"
                    aria-label={`${t.confirmChanges}: ${localizedProduct(product.name, lang)}`}
                    onClick={() => updateProduct(product)}
                  >
                    {t.confirmChanges}
                  </button>
                </li>
              ))}
            </ul>
          </details>
      </div>
    </main>
  );
}

function toReply(data, lang) {
  const copy = COPY[lang] || COPY.en;
  if (data.status === "needs_verification") {
    return { kind: "question", title: data.question, body: "", spoken: data.question };
  }
  if (data.status === "awaiting_confirmation") {
    const action = data.action;
    const items = action.payload?.items || [];
    let title = action.preview;
    if (items.length) {
      if (action.kind === "receive") {
        title = items.map((item) => {
          const product = localizedProduct(item.product, lang);
          const ordered = item.ordered ?? copy.noOpenOrder;
          if (lang === "hi") {
            return `ऑर्डर ${ordered}, मिले ${item.received}, कम ${item.short}: ${product}`;
          }
          if (lang === "te") {
            return `ఆర్డర్ చేసినది ${ordered}, అందినది ${item.received}, తక్కువైనది ${item.short}: ${product}`;
          }
          return `Ordered ${ordered}, received ${item.received}, short ${item.short}: ${product}`;
        }).join("; ") + `. ${copy.confirmPrompt}`;
      } else {
        const description = items.map((item) =>
          `${localizedProduct(item.product, lang)}: ${item.qty} `
          + localizedUnit(item.unit, lang, item.qty),
        ).join("; ");
        const question = copy.actionQuestions[action.kind] || copy.actionQuestions.add;
        title = `${question.replace("{items}", description)} ${copy.confirmPrompt}`;
      }
    }
    return {
      kind: "confirm",
      title,
      body: "",
      action,
      spoken: title,
    };
  }
  if (data.status === "answer") {
    const answers = data.answers || [];
    if (!answers.length) {
      return { kind: "info", title: copy.noProducts, body: "", spoken: copy.noProducts };
    }
    const lines = answers
      .map((answer) =>
        `${localizedProduct(answer.product, lang)}: ${answer.quantity} `
        + `${localizedUnit(answer.unit, lang, answer.quantity)} `
        + `(${copy.stockStatus[answer.status] || answer.status || copy.stockStatus.ok})`,
      )
      .join("; ");
    const response = `${copy.stockResponse}: ${lines}`;
    return { kind: "info", title: response, body: "", spoken: response };
  }
  if (data.status === "nothing_low") {
    return { kind: "info", title: copy.noLowStock, body: "", spoken: copy.noLowStock };
  }
  return { kind: "info", title: copy.unknownResponse, body: "", spoken: copy.unknownResponse };
}

function resolveClarification(original, answer) {
  const alternatives = /(\S+)\s+(?:or|ya|या|లేదా)\s+(\S+)/iu;
  return alternatives.test(original)
    ? original.replace(alternatives, answer)
    : `${original} ${answer}`;
}

function whatsappLink(order, lang) {
  const labels = {
    en: "Kirana order",
    hi: "किराना ऑर्डर",
    te: "కిరాణా ఆర్డర్",
  };
  const lines = order.items.map((item) =>
    `${localizedProduct(item.product, lang)}: ${item.qty} `
    + localizedUnit(item.unit, lang, item.qty),
  );
  const text = `${labels[lang] || labels.en}\n${lines.join("\n")}`;
  const number = String(order.distributor_phone).replace(/\D/g, "");
  return `https://wa.me/${number}?text=${encodeURIComponent(text)}`;
}

function localizedProduct(product, lang) {
  const names = {
    milk: { hi: "दूध", te: "పాలు" },
    bread: { hi: "ब्रेड", te: "బ్రెడ్" },
    "cool drink": { hi: "कोल्ड ड्रिंक", te: "కూల్ డ్రింక్" },
    eggs: { hi: "अंडे", te: "గుడ్లు" },
    sugar: { hi: "चीनी", te: "చక్కెర" },
    rice: { hi: "चावल", te: "బియ్యం" },
    oil: { hi: "तेल", te: "నూనె" },
    biscuits: { hi: "बिस्कुट", te: "బిస్కెట్లు" },
  };
  return names[product]?.[lang] || product;
}

function localizedUnit(unit, lang, quantity) {
  const names = {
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
  const localized = names[unit]?.[lang];
  if (lang === "te" && quantity !== undefined && quantity !== 1) {
    const plurals = {
      packet: "ప్యాకెట్లు",
      bottle: "సీసాలు",
      box: "పెట్టెలు",
      piece: "ముక్కలు",
      kg: "కిలోలు",
      g: "గ్రాములు",
      l: "లీటర్లు",
      ml: "మిల్లీలీటర్లు",
    };
    if (plurals[unit]) return plurals[unit];
  }
  if (localized) return localized;
  if (lang === "en" && quantity !== undefined && quantity !== 1) {
    return {
      box: "boxes",
      dozen: "dozen",
      g: "g",
      kg: "kg",
      l: "l",
      loaf: "loaves",
      ml: "ml",
    }[unit] || `${unit}s`;
  }
  return unit || "";
}
