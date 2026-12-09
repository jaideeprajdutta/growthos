"use client";

import Link from "next/link";

/**
 * Last-resort boundary used when even the root layout fails. It cannot rely on
 * the app shell or Tailwind, so it renders a minimal, self-contained page.
 */
export default function GlobalError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <html lang="en">
      <body
        style={{
          margin: 0,
          minHeight: "100vh",
          background: "#11100e",
          color: "#f2eee6",
          fontFamily: "system-ui, -apple-system, Segoe UI, sans-serif",
          display: "grid",
          placeItems: "center",
          padding: "2rem",
        }}
      >
        <main style={{ maxWidth: "34rem", textAlign: "center" }}>
          <p style={{ fontSize: "0.7rem", letterSpacing: "0.18em", textTransform: "uppercase", color: "#b8b0a3" }}>
            GrowthOS
          </p>
          <h1 style={{ fontSize: "1.8rem", fontWeight: 600, margin: "0.75rem 0 0.5rem" }}>Something went wrong</h1>
          <p style={{ color: "#b8b0a3", lineHeight: 1.6 }}>
            {error.digest
              ? `The application hit an unexpected error. Your saved data is safe. Reference: ${error.digest}`
              : "The application hit an unexpected error. Your saved data is safe."}
          </p>
          <div style={{ marginTop: "1.5rem", display: "flex", gap: "0.75rem", justifyContent: "center" }}>
            <button
              type="button"
              onClick={reset}
              style={{
                border: "1px solid #f2eee6",
                background: "#f2eee6",
                color: "#11100e",
                padding: "0.6rem 1rem",
                borderRadius: "0.35rem",
                cursor: "pointer",
                fontWeight: 600,
              }}
            >
              Try again
            </button>
            <Link
              href="/"
              style={{
                border: "1px solid #4a453d",
                color: "#f2eee6",
                padding: "0.6rem 1rem",
                borderRadius: "0.35rem",
                textDecoration: "none",
              }}
            >
              Back to GrowthOS
            </Link>
          </div>
        </main>
      </body>
    </html>
  );
}
