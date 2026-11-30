import { useEffect, useState } from "react";
import { getSettings, updateSettings } from "../api";
import AuthCard from "../components/AuthCard";
import ErrorMessage from "../components/ErrorMessage";

export default function SettingsScreen({ token, onShowFeed, onLogout }) {
  const [settings, setSettings] = useState(null);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    getSettings(token)
      .then(setSettings)
      .catch((err) => setError(err.message));
  }, [token]);

  async function handleToggle() {
    const next = !settings.allow_llm_subcategories;
    setSettings({ ...settings, allow_llm_subcategories: next });
    setSaving(true);
    setError("");
    try {
      await updateSettings(token, next);
    } catch (err) {
      setSettings({ ...settings, allow_llm_subcategories: !next });
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <AuthCard title="Settings" wide>
      <div className="feed">
        <div className="feed-toolbar">
          <button type="button" className="button-secondary" onClick={onShowFeed}>
            Reels
          </button>
          <button type="button" className="button-secondary" onClick={onLogout}>
            Log Out
          </button>
        </div>
        {error && <ErrorMessage>{error}</ErrorMessage>}
        {!error && settings === null && <p className="feed-status">Loading settings…</p>}
        {settings && (
          <div className="setting-row">
            <div className="setting-text">
              <p className="setting-label">Let AI suggest subcategories</p>
              <p className="setting-description">
                When on, new reels can be sorted into subcategories the AI creates for
                you, in addition to your existing categories.
              </p>
            </div>
            <button
              type="button"
              role="switch"
              aria-checked={settings.allow_llm_subcategories}
              aria-label="Let AI suggest subcategories"
              disabled={saving}
              className={`toggle${settings.allow_llm_subcategories ? " toggle--on" : ""}`}
              onClick={handleToggle}
            >
              <span className="toggle-knob" />
            </button>
          </div>
        )}
      </div>
    </AuthCard>
  );
}
