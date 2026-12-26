import { useEffect, useState } from "react";
import { getSettings } from "./api";
import { getToken, setToken, clearToken } from "./auth";
import Login from "./pages/Login";
import Signup from "./pages/Signup";
import Feed from "./pages/Feed";
import ChatScreen from "./pages/ChatScreen";
import SavedScreen from "./pages/SavedScreen";
import CategoriesScreen from "./pages/CategoriesScreen";
import SettingsScreen from "./pages/SettingsScreen";
import "./App.css";

export default function App() {
  const [token, setAuthToken] = useState(null);
  const [checkingToken, setCheckingToken] = useState(true);
  const [showSignup, setShowSignup] = useState(false);
  const [view, setView] = useState("chat");
  const [feedQuery, setFeedQuery] = useState("");

  useEffect(() => {
    const stored = getToken();
    if (!stored) {
      setCheckingToken(false);
      return;
    }
    getSettings(stored)
      .then(() => setAuthToken(stored))
      .catch((err) => {
        // Only an actually invalid/expired token should log the user out; a
        // transient network/server error should not silently sign them out.
        if (err.status === 401) clearToken();
        else setAuthToken(stored);
      })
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
    if (view === "feed") {
      return (
        <Feed
          token={token}
          initialQuery={feedQuery}
          onBack={() => {
            setFeedQuery("");
            setView("saved");
          }}
          onShowCategories={() => setView("categories")}
          onShowSettings={() => setView("settings")}
          onLogout={handleLogout}
        />
      );
    }
    if (view === "chat") {
      return (
        <ChatScreen
          token={token}
          onShowLibrary={() => setView("saved")}
          onShowSettings={() => setView("settings")}
          onLogout={handleLogout}
        />
      );
    }
    return (
      <SavedScreen
        onAsk={() => setView("chat")}
        token={token}
        onOpenSaved={() => setView("feed")}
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
