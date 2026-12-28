"""Shop vocabulary for Telugu, Hindi and English speech.

Covers romanised spellings (how people type/hear them on phones) and native
script (what a speech recogniser may return). Extend these tables with real
shop recordings; the parser only reads from them.
"""

from __future__ import annotations

# Number words -> value. Spelling variants are listed on purpose.
NUMBER_WORDS: dict[str, int] = {
    # English
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11,
    "twelve": 12, "fifteen": 15, "twenty": 20, "fifty": 50, "hundred": 100,
    # Hindi (romanised)
    "ek": 1, "do": 2, "teen": 3, "char": 4, "paanch": 5, "panch": 5,
    "chhe": 6, "che": 6, "saat": 7, "aath": 8, "nau": 9, "das": 10,
    "bees": 20, "pachas": 50, "sau": 100,
    # Telugu (romanised)
    "okati": 1, "okka": 1, "rendu": 2, "moodu": 3, "naalugu": 4,
    "aidu": 5, "aaru": 6, "edu": 7, "enimidi": 8, "tommidi": 9, "padi": 10,
    "ippai": 20, "yabai": 50, "vanda": 100,
    # Hindi (Devanagari)
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाच": 5, "पाँच": 5, "छह": 6,
    "छे": 6, "सात": 7, "आठ": 8, "नौ": 9, "दस": 10, "बीस": 20, "पचास": 50,
    "सौ": 100,
    # Telugu (script)
    "ఒకటి": 1, "రెండు": 2, "మూడు": 3, "నాలుగు": 4, "ఐదు": 5, "ఆరు": 6,
    "ఏడు": 7, "ఎనిమిది": 8, "తొమ్మిది": 9, "పది": 10, "ఇరవై": 20,
    "యాభై": 50, "వంద": 100,
}

# Unit spellings -> canonical unit.
UNIT_ALIASES: dict[str, str] = {
    "kg": "kg", "kgs": "kg", "kilo": "kg", "kilos": "kg", "kilogram": "kg",
    "kilograms": "kg", "g": "g", "gm": "g", "gram": "g", "grams": "g",
    "l": "l", "ltr": "l", "litre": "l", "liter": "l", "litres": "l",
    "liters": "l", "ml": "ml",
    "packet": "packet", "packets": "packet", "pack": "packet", "packs": "packet",
    "packetlu": "packet", "pakat": "packet", "pakete": "packet",
    "piece": "piece", "pieces": "piece", "pcs": "piece",
    "bottle": "bottle", "bottles": "bottle", "sesa": "bottle",
    "బాటిల్": "bottle", "బాటిళ్లు": "bottle", "సీసా": "bottle", "సీసాలు": "bottle",
    "बोतल": "bottle", "बोतलें": "bottle",
    "dozen": "dozen", "box": "box", "boxes": "box", "boxlu": "box",
    "loaf": "loaf", "loaves": "loaf",
    "bag": "bag", "bags": "bag", "carton": "carton", "cartons": "carton",
    "case": "case", "cases": "case", "jar": "jar", "jars": "jar",
    "can": "can", "cans": "can", "strip": "strip", "strips": "strip",
    "cup": "cup", "cups": "cup", "bar": "bar", "bars": "bar",
    "ప్యాకెట్": "packet", "ప్యాకెట్లు": "packet", "पैकेट": "packet",
    "किलो": "kg", "किलोग्राम": "kg", "లీటర్": "l", "లీటర్లు": "l",
}

# Canonical product name -> every spelling a shopkeeper might say.
# Keys must match the product names stored in the catalogue.
PRODUCT_SYNONYMS: dict[str, list[str]] = {
    "milk": ["milk", "paalu", "palu", "pallu", "doodh", "दूध", "పాలు"],
    "bread": ["bread", "breads", "breadu", "pav", "ब्रेड", "బ్రెడ్"],
    "cool drink": ["cool drink", "cooldrink", "coldrink", "cold drink", "soda",
                   "कोल्ड ड्रिंक", "कोल्डड्रिंक", "కూల్ డ్రింక్"],
    "eggs": ["egg", "eggs", "gudlu", "guddu", "anda", "andey", "अंडा", "अंडे",
             "గుడ్లు", "అండా"],
    "sugar": ["sugar", "chakkera", "cheeni", "चीनी", "చక్కెర"],
    "rice": ["rice", "biyyam", "chawal", "चावल", "బియ్యం"],
    "oil": ["oil", "noone", "tel", "तेल", "నూనె"],
    "biscuits": ["biscuit", "biscuits", "biskat", "बिस्कुट", "బిస్కెట్"],
    "curd": ["curd", "yogurt", "yoghurt", "dahi", "perugu", "దహి", "పెరుగు"],
    "thumbs up": ["thumbs up", "thumbsup", "thums up", "thumsup"],
    "sprite": ["sprite"],
    "maaza": ["maaza", "maza"],
    "coca cola": ["coca cola", "cocacola", "coke", "coca-cola"],
    "campa": ["campa", "campa cola"],
    "dairy milk": ["dairy milk", "dairymilk"],
    "5 star": ["5 star", "five star", "fivestar", "5star"],
    "perk": ["perk", "peark"],
    "munch": ["munch"],
    "minapapu": ["minapapu", "minapappu", "minapappu", "minapappulu", "minapappulu"],
    "dal": ["dal", "pappu", "dall", "dhal", "dhalu", "pappulu", "dalulu"],
    "chana dal": ["chana dal", "channadal", "chanadalulu", "chana pappu", "chana pappulu", "chana pappu"],
    "toor dal": ["toor dal", "toordal", "toordalulu", "toor pappu", "toor pappulu", "toor pappu"],
    "moong dal": ["moong dal", "moongdal", "moongdalulu", "moong pappu", "moong pappulu", "moong pappu"],
    "urad dal": ["urad dal", "uraddal", "uraddalulu", "urad pappu", "urad pappulu", "urad pappu"],
    "masoor dal": ["masoor dal", "masoordal", "masoordalulu", "masoor pappu", "masoor pappulu", "masoor pappu"],
}

# Intent keywords, checked in this priority order (first match wins).
INTENT_PRIORITY = ["receive", "sale", "order", "add", "check"]
INTENT_KEYWORDS: dict[str, list[str]] = {
    "receive": ["received", "receive", "vachindi", "vacchindi", "mila", "aaya",
                "aayi", "వచ్చింది", "आया", "आई", "मिला"],
    "sale": ["sell", "sold", "sale", "remove", "remove stock", "take out", "deduct",
             "subtract", "ammesanu", "ammanu", "amesanu", "becha", "bika",
             "bik gaya", "bikri", "nikalo", "hatao", "teeseyyi", "teesey",
             "తీసివేయి", "తీయండి", "తీసేయి", "అమ్మేసాను", "అమ్మాను",
             "निकालो", "निकालें", "हटाओ", "बेचा", "बिका", "बेच"],
    "order": ["order", "orders", "generate order", "suggest order", "create order",
              "order cheyyi", "order karo", "order chahiye", "order cheyali",
              "mangao", "mangva", "ఆర్డర్", "ఆర్డర్ చేయి", "ఆర్డర్ చేయండి",
              "ఆర్డర్ పెట్టు", "ऑर्डर", "ऑर्डर करो", "मंगाओ", "मांगाओ"],
    "add": ["add", "add cheyyi", "add cheyyandi", "add karo", "jodo", "daalo", "dalo",
            "pettu", "pettandi", "pettali", "petti", "add cheyali", "bharo", "bharie",
            "కలుపు", "జోడించు", "జోడించండి", "చేర్చు", "చేర్చండి",
            "పెట్టు", "పెట్టండి", "పెట్టాలి", "పెట్టి", "నింపు", "నింపండి",
            "जोड़ो", "जोड़िए", "डालो", "डालिए", "बढ़ाओ", "भरो", "भरिए", "रखो", "रखिए"],
    "check": ["entha", "enta", "undhi", "kitna", "kitne", "kitni", "stock",
              "unnayi", "unda", "ఎంత ఉంది", "కితనా", "कितना", "कितनी",
              "inventory", "how much", "how many", "check", "show",
              "ఎంత", "ఉంది", "స్టాక్", "నిల్వ", "కితనా", "कितने", "స్టాక్",
              "भंडार"],
}

# Words that tell us which language a romanised sentence is in.
TE_ROMAN_HINTS = {"cheyyi", "cheyyandi", "undhi", "entha", "ammesanu", "vachindi",
                  "nundi", "pettu", "pettandi", "okati", "rendu", "moodu", "padi"}
HI_ROMAN_HINTS = {"hai", "karo", "kitna", "kitne", "daalo", "jodo", "becha",
                  "chahiye", "aaya", "mangao", "paanch", "saat"}

# Words that mean "or": two numbers joined by these are ambiguous ("2 or 3").
OR_WORDS = {"or", "ya", "లేదా", "या"}

# Sanity limit for one line item. Above this we ask the user to verify.
MAX_SANE_QTY = 1000

PROMPTS: dict[str, dict[str, str]] = {
    "en": {
        "confirm": "{summary}. Review it, then choose Confirm, Edit, or Cancel.",
        "need_product": "Which product do you mean? Say its name and quantity; I’ll show the change before saving.",
        "need_qty": "How many {product}?",
        "untracked": "{product} isn’t in your stock yet. Add its opening stock before recording a sale.",
        "unclear_qty": "Did you say {options} {product}? Please say one number.",
        "big_qty": "{qty} {product} is a lot. Is that correct?",
        "bad_qty": "{product} needs a quantity more than zero. How many?",
        "unknown_intent": "Do you want to add stock, record a sale, or order?",
        "new_product": "NEW product, not in your list yet: {product}",
        "done": "Done. {summary}",
        "cancelled": "Cancelled.",
        "receive_preview": "Ordered {ordered}, received {received}, short {short}: {product}",
        "unmatched": "no open order",
        "low": "Low stock: {names}",
        "no_low": "All stock is fine.",
    },
    "hi": {
        "confirm": "{summary}। देखकर पुष्टि, बदलाव या रद्द करें चुनें।",
        "need_product": "कौन-सा सामान? नाम और मात्रा बताएं; सहेजने से पहले बदलाव दिखाऊँगा।",
        "need_qty": "{product} की कितनी मात्रा चाहिए?",
        "untracked": "{product} का स्टॉक सूची में नहीं है। बिक्री दर्ज करने से पहले उसका शुरुआती स्टॉक जोड़ें।",
        "unclear_qty": "{product} {options} में से कितने? एक नंबर बोलें।",
        "big_qty": "{qty} {product} ज़्यादा है। सही है?",
        "bad_qty": "{product} की मात्रा शून्य से ज़्यादा होनी चाहिए। कितनी?",
        "unknown_intent": "स्टॉक जोड़ना है, बिक्री लिखनी है, या ऑर्डर देना है?",
        "new_product": "नया सामान, अभी सूची में नहीं: {product}",
        "done": "हो गया। {summary}",
        "cancelled": "रद्द किया।",
        "receive_preview": "ऑर्डर {ordered}, मिले {received}, कम {short}: {product}",
        "unmatched": "कोई खुला ऑर्डर नहीं",
        "low": "कम स्टॉक: {names}",
        "no_low": "सारा स्टॉक ठीक है।",
    },
    "te": {
        "confirm": "{summary}. చూసి, నిర్ధారించండి, మార్చండి లేదా రద్దు చేయండి.",
        "need_product": "ఏ వస్తువు కావాలి? పేరు, పరిమాణం చెప్పండి. సేవ్ చేసే ముందు మార్పును చూపిస్తాను.",
        "need_qty": "{product} ఎంత కావాలి?",
        "untracked": "{product} ఇంకా స్టాక్‌లో నమోదు కాలేదు. అమ్మకాన్ని నమోదు చేసే ముందు ప్రారంభ స్టాక్‌ను చేర్చండి.",
        "unclear_qty": "{product}కు {options}లో ఏ పరిమాణం? దయచేసి ఒక సంఖ్య చెప్పండి.",
        "big_qty": "{product}కు {qty} చాలా ఎక్కువగా ఉంది. దయచేసి పరిమాణం సరైనదో నిర్ధారించండి.",
        "bad_qty": "{product} పరిమాణం సున్నా కంటే ఎక్కువ ఉండాలి. ఎంత?",
        "unknown_intent": "స్టాక్‌ను చేర్చాలా, అమ్మకాన్ని నమోదు చేయాలా, లేక ఆర్డర్ సిద్ధం చేయాలా?",
        "new_product": "కొత్త వస్తువు, ఇంకా జాబితాలో లేదు: {product}",
        "done": "పూర్తయింది. {summary}",
        "cancelled": "రద్దు చేశాను.",
        "receive_preview": "ఆర్డర్ చేసినది {ordered}, అందినది {received}, తక్కువైనది {short}: {product}",
        "unmatched": "బహిరంగ ఆర్డర్ లేదు",
        "low": "తక్కువ స్టాక్: {names}",
        "no_low": "అన్ని వస్తువుల స్టాక్ సరిపోతుంది.",
    },
}


def to_ascii_digits(text: str) -> str:
    """Convert Devanagari and Telugu digits to ASCII digits."""
    out = []
    for ch in text:
        if "०" <= ch <= "९":
            out.append(str(ord(ch) - 0x0966))
        elif "౦" <= ch <= "౯":
            out.append(str(ord(ch) - 0x0C66))
        else:
            out.append(ch)
    return "".join(out)


def localized_product(product: str, language: str) -> str:
    if language == "en":
        return product
    script_range = (("ऀ", "ॿ") if language == "hi" else ("ఀ", "౿"))
    for alias in PRODUCT_SYNONYMS.get(product.casefold(), []):
        if any(script_range[0] <= char <= script_range[1] for char in alias):
            return alias
    return product


def detect_language(text: str) -> str:
    """Guess en / hi / te from script first, then romanised hint words."""
    if any("ఀ" <= ch <= "౿" for ch in text):
        return "te"
    if any("ऀ" <= ch <= "ॿ" for ch in text):
        return "hi"
    words = set(text.lower().split())
    if words & TE_ROMAN_HINTS:
        return "te"
    if words & HI_ROMAN_HINTS:
        return "hi"
    return "en"