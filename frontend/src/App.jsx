import { useEffect, useState } from "react";
import { getSettings } from "./api";
import { getToken, setToken, clearToken } from "./auth";
import Login from "./pages/Login";
import Signup from "./pages/Signup";
import Feed from "./pages/Feed";
import CategoriesScreen from "./pages/CategoriesScreen";
import SettingsScreen from "./pages/SettingsScreen";
import "./App.css";

export default function App() {
  const [token, setAuthToken] = useState(null);
  const [checkingToken, setCheckingToken] = useState(true);
  const [showSignup, setShowSignup] = useState(false);
  const [view, setView] = useState("feed");
  const [feedQuery, setFeedQuery] = useState("");

  useEffect(() => {
    const stored = getToken();
    if (!stored) {
      setCheckingToken(false);
      return;
    }
    getSettings(stored)
      .then(() => setAuthToken(stored))
      .catch(() => clearToken())
      .finally(() => setCheckingToken(false));
  }, []);

  function handleLoggedIn(newToken) {
    setToken(newToken);
    setAuthToken(newToken);
  }

  function handleLogout() {
    clearToken();
    setAuthToken(null);
  }

  if (checkingToken) {
    return null;
  }

  function handleOpenCategory(name) {
    setFeedQuery(name);
    setView("feed");
  }

  if (token) {
    if (view === "categories") {
      return (
        <CategoriesScreen
          token={token}
          onOpenCategory={handleOpenCategory}
          onShowFeed={() => setView("feed")}
          onLogout={handleLogout}
        />
      );
    }
    if (view === "settings") {
      return (
        <SettingsScreen token={token} onShowFeed={() => setView("feed")} onLogout={handleLogout} />
      );
    }
    return (
      <Feed
        token={token}
        initialQuery={feedQuery}
        onShowCategories={() => setView("categories")}
        onShowSettings={() => setView("settings")}
        onLogout={handleLogout}
      />
    );
  }

  return showSignup ? (
    <Signup onLoggedIn={handleLoggedIn} onSwitchToLogin={() => setShowSignup(false)} />
  ) : (
    <Login onLoggedIn={handleLoggedIn} onSwitchToSignup={() => setShowSignup(true)} />
  );
}
