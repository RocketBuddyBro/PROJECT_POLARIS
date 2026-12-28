import React, { useState } from "react";

// Compact auth control (Pass 3): a user chip with role badge when signed in,
// otherwise a sign-in trigger + themed dialog. All colours come from theme
// variables, so dark/light/terminal/aurora inherit for free.
export function AuthControl({ user, busy, error, onLogin, onLogout }) {
  const [open, setOpen] = useState(false);
  const [attempted, setAttempted] = useState(false);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");

  if (user) {
    return (
      <div className="auth-chip">
        <span className="auth-user">{user.username}</span>
        <span className={`auth-role role-${String(user.role || "").toLowerCase()}`}>
          {user.role || "unknown"}
        </span>
        <button className="button button-subtle auth-signout" onClick={onLogout} disabled={busy}>
          Sign out
        </button>
      </div>
    );
  }

  const submit = async (event) => {
    event.preventDefault();
    setAttempted(true);
    try {
      await onLogin(username.trim(), password);
      setOpen(false);
      setAttempted(false);
      setUsername("");
      setPassword("");
    } catch {
      // Keep the dialog open; the hook surfaces the error inside it.
    }
  };

  return (
    <>
      <button
        className="button button-subtle auth-trigger"
        onClick={() => { setOpen(true); setAttempted(false); }}
      >
        Sign in
      </button>
      {open && (
        <div className="auth-overlay">
          <form
            className="auth-modal"
            role="dialog"
            aria-modal="true"
            aria-label="Sign in to POLARIS"
            onSubmit={submit}
          >
            <p className="eyebrow">OPERATOR ACCESS</p>
            <h2>Sign in</h2>
            <label className="auth-field">
              <span>Username</span>
              <input
                value={username}
                onChange={(event) => setUsername(event.target.value)}
                autoComplete="username"
                required
              />
            </label>
            <label className="auth-field">
              <span>Password</span>
              <input
                type="password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                autoComplete="current-password"
                required
              />
            </label>
            {attempted && error && <p className="auth-error" role="alert">{error}</p>}
            <div className="auth-actions">
              <button
                type="button"
                className="button button-subtle"
                onClick={() => setOpen(false)}
                disabled={busy}
              >
                Cancel
              </button>
              <button type="submit" className="button button-primary" disabled={busy}>
                {busy ? "Signing in…" : "Sign in"}
              </button>
            </div>
          </form>
        </div>
      )}
    </>
  );
}
