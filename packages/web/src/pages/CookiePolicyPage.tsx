export default function CookiePolicyPage() {
  return (
    <article className="mx-auto max-w-3xl space-y-6 px-4 py-8 text-sm leading-relaxed text-gray-700">
      <header className="space-y-1 border-b border-gray-200 pb-4">
        <h1 className="text-2xl font-bold text-gray-900">Cookie Policy</h1>
        <p className="text-xs text-gray-500">Last updated: December 22, 2026</p>
      </header>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold text-gray-900">1. What Are Cookies</h2>
        <p>
          Cookies are small text files stored in your browser when you visit a website. Social
          Network (<code>ft_transcendence</code>) uses cookies strictly necessary to keep you signed
          in and protect your account.
        </p>
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold text-gray-900">2. Cookies We Use</h2>
        <ul className="list-disc space-y-1 pl-5">
          <li>
            <strong>Authentication session cookie:</strong> keeps you logged in across page loads.
            It is essential for accessing friends-only feeds, direct messages, and account settings.
          </li>
          <li>
            <strong>Security / CSRF protection:</strong> helps prevent unauthorized cross-site
            requests while you are signed in.
          </li>
        </ul>
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold text-gray-900">3. No Advertising or Tracking</h2>
        <p>
          We do not use third-party advertising cookies, analytics trackers, or cross-site tracking
          technologies.
        </p>
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold text-gray-900">4. Managing Cookies</h2>
        <p>
          You can clear or block cookies through your browser settings at any time. Because our
          session cookie is strictly necessary for authentication, disabling cookies will prevent
          you from signing in and using protected features.
        </p>
      </section>
    </article>
  )
}
