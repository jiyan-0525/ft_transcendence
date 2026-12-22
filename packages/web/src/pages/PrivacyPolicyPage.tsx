export default function PrivacyPolicyPage() {
  return (
    <article className="mx-auto max-w-3xl space-y-6 px-4 py-8 text-sm leading-relaxed text-gray-700">
      <header className="space-y-1 border-b border-gray-200 pb-4">
        <h1 className="text-2xl font-bold text-gray-900">Privacy Policy</h1>
        <p className="text-xs text-gray-500">Last updated: December 21, 2026</p>
      </header>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold text-gray-900">1. Overview</h2>
        <p>
          This Privacy Policy explains how Social Network (<code>ft_transcendence</code>) collects,
          uses, and protects your information when you use our platform.
        </p>
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold text-gray-900">2. Information We Collect</h2>
        <ul className="list-disc space-y-1 pl-5">
          <li>
            <strong>Account data:</strong> username, email address, securely hashed password, and
            optional profile details such as bio and avatar.
          </li>
          <li>
            <strong>OAuth data:</strong> if you sign in with GitHub, we store your GitHub user
            identifier and login name to link your account.
          </li>
          <li>
            <strong>User content:</strong> posts, comments, likes, articles, events, marketplace
            listings, uploaded images, friendships, and direct messages.
          </li>
          <li>
            <strong>Session &amp; security data:</strong> authentication session cookies, email
            verification/password reset tokens, and moderation audit logs.
          </li>
        </ul>
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold text-gray-900">3. How We Use Your Information</h2>
        <ul className="list-disc space-y-1 pl-5">
          <li>To authenticate your account and keep your session secure.</li>
          <li>To deliver friends-only posts, chat messages, notifications, and search results.</li>
          <li>To enforce access control on uploaded media and private conversations.</li>
          <li>To prevent abuse, spam, and unauthorized access via moderation and audit logs.</li>
        </ul>
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold text-gray-900">4. Visibility &amp; Sharing</h2>
        <p>
          We do not sell your personal information. Posts are visible only to you and your friends.
          Direct messages are accessible only to conversation participants. Published articles,
          events, and marketplace listings are visible to signed-in users. Uploaded media is served
          only after per-request authorization checks.
        </p>
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold text-gray-900">5. Data Retention &amp; Deletion</h2>
        <p>
          You can update your profile, remove friends, delete your uploaded content, or revoke
          sessions at any time. When an account is deactivated or logically deleted by an
          administrator, active sessions are revoked and the profile is hidden from normal feeds
          and search results.
        </p>
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold text-gray-900">6. Cookies &amp; Security</h2>
        <p>
          We use HTTP-only session cookies solely to keep you logged in and protect against
          cross-site request forgery. All browser-to-backend traffic is served over HTTPS, and
          passwords are stored using strong salted hashing.
        </p>
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold text-gray-900">7. Contact</h2>
        <p>
          This application is a student project built for 42 Heilbronn (<code>ft_transcendence</code>).
          For questions about your data or account, please contact a platform administrator.
        </p>
      </section>
    </article>
  )
}
