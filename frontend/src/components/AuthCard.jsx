export default function AuthCard({ title, children, wide }) {
  return (
    <div className={wide ? "auth-view auth-view--wide" : "auth-view"}>
      <div className="brand">
        <span className="brand-mark">REELS</span>
        <span className="brand-perforations" aria-hidden="true">
          <span />
          <span />
          <span />
        </span>
      </div>
      <div className="card">
        <h1>{title}</h1>
        {children}
      </div>
    </div>
  );
}
