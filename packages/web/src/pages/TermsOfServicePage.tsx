export default function TermsOfServicePage() {
  return (
    <article className="mx-auto max-w-3xl space-y-6 px-4 py-8 text-sm leading-relaxed text-gray-700">
      <header className="space-y-1 border-b border-gray-200 pb-4">
        <h1 className="text-2xl font-bold text-gray-900">Terms of Service</h1>
        <p className="text-xs text-gray-500">Last updated: December 21, 2026</p>
      </header>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold text-gray-900">1. Acceptance of Terms</h2>
        <p>
          By creating an account or using Social Network (<code>ft_transcendence</code>), you agree
          to follow these Terms of Service and our Privacy Policy.
        </p>
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold text-gray-900">2. Accounts &amp; Security</h2>
        <ul className="list-disc space-y-1 pl-5">
          <li>You are responsible for keeping your login credentials secure.</li>
          <li>You must provide accurate information and must not impersonate other users.</li>
          <li>You must promptly notify an administrator if you suspect unauthorized access.</li>
        </ul>
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold text-gray-900">3. Acceptable Use</h2>
        <p>You agree not to:</p>
        <ul className="list-disc space-y-1 pl-5">
          <li>Post illegal, hateful, harassing, abusive, or deceptive content.</li>
          <li>Upload malicious files or attempt to bypass authentication or access controls.</li>
          <li>Spam other users through messages, friend requests, comments, or listings.</li>
          <li>Scrape, disrupt, or overload the service.</li>
        </ul>
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold text-gray-900">4. User Content &amp; Marketplace</h2>
        <p>
          You retain ownership of the content you post, while granting the platform permission to
          store and display it according to your visibility settings. Marketplace listings are
          between users; the platform does not process payments or guarantee transactions.
        </p>
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold text-gray-900">5. Moderation &amp; Enforcement</h2>
        <p>
          Platform moderators and administrators may remove content that violates these terms and
          may disable or delete accounts for repeated or severe violations. Administrative actions
          are recorded in an internal audit log.
        </p>
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold text-gray-900">6. Service Availability</h2>
        <p>
          This service is provided &ldquo;as is&rdquo; as an educational project for 42 Heilbronn
          without warranties of uptime, data permanence, or fitness for a particular purpose.
        </p>
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold text-gray-900">7. Changes to These Terms</h2>
        <p>
          We may update these terms as the platform evolves. Continued use of the service after
          changes are posted constitutes acceptance of the updated terms.
        </p>
      </section>
    </article>
  )
}
