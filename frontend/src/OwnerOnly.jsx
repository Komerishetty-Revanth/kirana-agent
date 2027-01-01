import { useEffect, useState } from "react";
import { api, savedToken } from "./api.js";

// Who is signed in, as the screens need it. One request per sign-in, shared by every
// control on every screen, so a long list of sales does not send one request per row.
let current = null; // { token, role: Promise<string | null> }

// Forgets the cached role. Used by tests; harmless at any other time.
export function forgetRole() {
  current = null;
}

function roleForToken(token) {
  if (current && current.token === token) return current.role;
  const entry = { token, role: null };
  entry.role = api("/api/auth/role")
    .then((me) => me.role)
    .catch(() => null)
    .then((value) => {
      // A failed lookup is not kept, so the next control that asks tries again.
      if (value === null && current === entry) current = null;
      return value;
    });
  current = entry;
  return entry.role;
}

// "owner", "staff", or null while the role is still loading or could not be checked.
export function useMyRole() {
  const [role, setRole] = useState(null);
  useEffect(() => {
    let active = true;
    roleForToken(savedToken()).then((value) => {
      if (active) setRole(value);
    });
    return () => {
      active = false;
    };
  }, []);
  return role;
}

// Shows its children only to the owner. Staff, and anyone whose role is not known yet, see nothing.
// This hides controls; the server still refuses the action for anyone who is not the owner.
export default function OwnerOnly({ children }) {
  return useMyRole() === "owner" ? children : null;
}