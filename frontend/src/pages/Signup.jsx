import { useId, useState } from "react";
import { signup } from "../api";
import AuthCard from "../components/AuthCard";
import ErrorMessage from "../components/ErrorMessage";

export default function Signup({ onLoggedIn, onSwitchToLogin }) {
  const emailId = useId();
  const passwordId = useId();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const { token } = await signup(email, password);
      onLoggedIn(token);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <AuthCard title="Create your account">
      <form className="auth-form" onSubmit={handleSubmit}>
        <div className="field">
          <label htmlFor={emailId}>Email</label>
          <input
            id={emailId}
            type="email"
            placeholder="name@example.com"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            autoComplete="email"
            required
          />
        </div>
        <div className="field">
          <label htmlFor={passwordId}>Password</label>
          <input
            id={passwordId}
            type="password"
            placeholder="At least 6 characters"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="new-password"
            required
            minLength={6}
          />
        </div>
        {error && <ErrorMessage>{error}</ErrorMessage>}
        <button type="submit" className="button-primary" disabled={loading}>
          {loading ? "Signing Up…" : "Sign Up"}
        </button>
        <p className="switch-row">
          Already have an account?{" "}
          <button type="button" className="link" onClick={onSwitchToLogin}>
            Log In
          </button>
        </p>
      </form>
    </AuthCard>
  );
}
