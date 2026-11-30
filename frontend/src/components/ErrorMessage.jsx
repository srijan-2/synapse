export default function ErrorMessage({ children }) {
  return (
    <p className="error" role="alert" aria-live="polite">
      <span className="error-icon" aria-hidden="true">
        ⚠
      </span>
      {children}
    </p>
  );
}
