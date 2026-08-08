import { useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { LogIn } from "lucide-react";
import { useAuth } from "../context/AuthContext.jsx";

export default function Login() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    setLoading(true);
    setError("");
    try {
      await login(email, password);
      navigate(location.state?.from || "/", { replace: true });
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div
      style={{
        minHeight: "100vh",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        background: "var(--bg)",
      }}
    >
      <form onSubmit={handleSubmit} className="card" style={{ width: 360 }}>
        <div className="brand" style={{ marginBottom: 24 }}>
          <div className="brand-mark">O</div>
          <div>
            <div className="brand-name">Oorigoo</div>
            <div className="brand-sub">AI Workforce OS</div>
          </div>
        </div>

        <div className="section-label">Email</div>
        <input
          className="field"
          type="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          placeholder="admin@acmecorp.com"
          autoFocus
          required
          style={{ marginBottom: 14 }}
        />

        <div className="section-label">Password</div>
        <input
          className="field"
          type="password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          placeholder="••••••••"
          required
          style={{ marginBottom: 18 }}
        />

        {error && (
          <div style={{ color: "var(--red)", fontSize: 13, marginBottom: 14 }}>{error}</div>
        )}

        <button className="btn" type="submit" disabled={loading} style={{ width: "100%", justifyContent: "center" }}>
          {loading ? <span className="spinner" /> : <LogIn size={15} />}
          Sign In
        </button>
      </form>
    </div>
  );
}
