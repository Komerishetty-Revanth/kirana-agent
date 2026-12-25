import React, { useEffect, useState } from "react";
import "./auth.css";
import { api, clearToken, isNetworkError, LOGIN_REQUIRED_EVENT, saveToken, savedToken } from "./api.js";

const LOGIN_COPY = {
  en: {
    title: "Sign in to your shop",
    help: "Use the username and password your shop owner gave you.",
    username: "Username",
    password: "Password",
    submit: "Sign in",
    busy: "Signing in…",
    wrong: "Wrong username or password.",
    locked: "Too many wrong tries. Wait 15 minutes and try again.",
    offline: "No internet connection. Try again when you are online.",
    failed: "Could not sign in. Please try again.",
    logOut: "Log out",
  },
  hi: {
    title: "दुकान में साइन इन करें",
    help: "दुकान मालिक से मिला यूज़रनेम और पासवर्ड डालें।",
    username: "यूज़रनेम",
    password: "पासवर्ड",
    submit: "साइन इन करें",
    busy: "साइन इन हो रहा है…",
    wrong: "यूज़रनेम या पासवर्ड गलत है।",
    locked: "बहुत बार गलत कोशिश हुई। 15 मिनट बाद फिर कोशिश करें।",
    offline: "इंटरनेट नहीं है। ऑनलाइन होने पर फिर कोशिश करें।",
    failed: "साइन इन नहीं हो सका। फिर कोशिश करें।",
    logOut: "लॉग आउट",
  },
  te: {
    title: "షాప్‌లోకి సైన్ ఇన్ చేయండి",
    help: "షాప్ యజమాని ఇచ్చిన యూజర్‌నేమ్, పాస్‌వర్డ్ ఇవ్వండి.",
    username: "యూజర్‌నేమ్",
    password: "పాస్‌వర్డ్",
    submit: "సైన్ ఇన్ చేయండి",
    busy: "సైన్ ఇన్ అవుతోంది…",
    wrong: "యూజర్‌నేమ్ లేదా పాస్‌వర్డ్ తప్పు.",
    locked: "చాలాసార్లు తప్పు ప్రయత్నాలు. 15 నిమిషాల తర్వాత మళ్లీ ప్రయత్నించండి.",
    offline: "ఇంటర్నెట్ లేదు. ఆన్‌లైన్‌లో ఉన్నప్పుడు మళ్లీ ప్రయత్నించండి.",
    failed: "సైన్ ఇన్ కాలేదు. మళ్లీ ప్రయత్నించండి.",
    logOut: "లాగ్ అవుట్",
  },
};

function currentCopy() {
  let lang = "en";
  try {
    lang = localStorage.getItem("kirana-lang") || "en";
  } catch {
    // Storage unavailable: use English.
  }
  return LOGIN_COPY[lang] || LOGIN_COPY.en;
}

function loginMessage(error, copy) {
  if (error?.status === 401) return copy.wrong;
  if (error?.status === 429) return copy.locked;
  if (isNetworkError(error)) return copy.offline;
  return copy.failed;
}

function LoginPanel({ copy, onSignedIn }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setMessage("");
    try {
      const data = await api("/api/auth/login", {
        method: "POST",
        body: { username: username.trim(), password },
        auth: false,
      });
      saveToken(data.token);
      onSignedIn();
    } catch (error) {
      setMessage(loginMessage(error, copy));
      setBusy(false);
    }
  }

  return (
    <div className="auth-backdrop">
      <form
        className="auth-card"
        role="dialog"
        aria-modal="true"
        aria-labelledby="auth-title"
        onSubmit={submit}
      >
        <h2 id="auth-title">{copy.title}</h2>
        <p className="auth-help">{copy.help}</p>
        <label className="auth-field">
          <span>{copy.username}</span>
          <input
            name="username"
            autoComplete="username"
            autoCapitalize="none"
            spellCheck={false}
            value={username}
            onChange={(event) => setUsername(event.target.value)}
          />
        </label>
        <label className="auth-field">
          <span>{copy.password}</span>
          <input
            name="password"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
        </label>
        {message && <p className="auth-error" role="alert">{message}</p>}
        <button
          type="submit"
          className="auth-submit"
          disabled={busy || !username.trim() || !password}
        >
          {busy ? copy.busy : copy.submit}
        </button>
      </form>
    </div>
  );
}

// Wraps the whole app without changing it. When the API refuses a request for lack of a
// valid sign-in, the sign-in form appears over the app. While signed in, a Log out button
// shows in the top-right corner.
export default function AuthGate({ children, reload = () => window.location.reload() }) {
  const copy = currentCopy();
  const [needsLogin, setNeedsLogin] = useState(false);
  const [signedIn, setSignedIn] = useState(() => Boolean(savedToken()));

  useEffect(() => {
    const onRequired = () => {
      setNeedsLogin(true);
      setSignedIn(false);
    };
    window.addEventListener(LOGIN_REQUIRED_EVENT, onRequired);
    return () => window.removeEventListener(LOGIN_REQUIRED_EVENT, onRequired);
  }, []);

  async function logOut() {
    try {
      await api("/api/auth/logout", { method: "POST", auth: false });
    } catch {
      // Offline: signing out on this device still works.
    }
    clearToken();
    reload();
  }

  return (
    <>
      {children}
      {signedIn && !needsLogin && (
        <button type="button" className="auth-logout" onClick={logOut}>
          {copy.logOut}
        </button>
      )}
      {needsLogin && <LoginPanel copy={copy} onSignedIn={reload} />}
    </>
  );
}