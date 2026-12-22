import AccountActionPage from './pages/AccountActionPage'
import SettingsPage from './pages/SettingsPage'
import SearchPage from './pages/SearchPage'
import AdminPage from './pages/AdminPage'
import CookiePolicyPage from './pages/CookiePolicyPage'
import PrivacyPolicyPage from './pages/PrivacyPolicyPage'
import TermsOfServicePage from './pages/TermsOfServicePage'
import MessagesPage from './pages/MessagesPage'
import NotificationsPage from './pages/NotificationsPage'
import type { RouteObject } from 'react-router-dom'
import AppShell from './components/layout/AppShell'
import AuthLayout from './components/layout/AuthLayout'
import DesignSystemPage from './pages/DesignSystemPage'
import ArticlePage from './pages/ArticlePage'
import BlogPage from './pages/BlogPage'
import CommunitiesPage from './pages/CommunitiesPage'
import CommunityDetailPage from './pages/CommunityDetailPage'
import FeedPage from './pages/FeedPage'
import ProfilePage from './pages/ProfilePage'
import ProfileEditPage from './pages/ProfileEditPage'
import FriendsPage from './pages/FriendsPage'
import ListingDetailPage from './pages/ListingDetailPage'
import ListingEditorPage from './pages/ListingEditorPage'
import MarketplacePage from './pages/MarketplacePage'
import LoginPage from './pages/LoginPage'
import NotFoundPage from './pages/NotFoundPage'
import PlaceholderPage from './pages/PlaceholderPage'
import RegisterPage from './pages/RegisterPage'
import RequireStaff from './routes/RequireStaff'
import RequireAuth from './routes/RequireAuth'
import RequireGuest from './routes/RequireGuest'

function planned(title: string, description: string) {
  return <PlaceholderPage title={title} description={description} />
}

/**
 * Route table from Social_Network.pdf §"Pages to build".
 *
 * Auth pages sit under AuthLayout and are for guests only. Everything else
 * sits under AppShell. Guards decide who may open a page; the route paths
 * themselves do not change when a guard is added.
 */
export const routes: RouteObject[] = [
  {
    element: <AuthLayout />,
    children: [
      { path: '/verify-email', element: <AccountActionPage key="verify" action="verify" /> },
      { path: '/forgot-password', element: <AccountActionPage key="forgot" action="forgot" /> },
      { path: '/reset-password', element: <AccountActionPage key="reset" action="reset" /> },
      { path: '/confirm-email-change', element: <AccountActionPage key="email_change" action="email_change" /> },
      {
        path: '/login',
        element: (
          <RequireGuest>
            <LoginPage />
          </RequireGuest>
        ),
      },
      {
        path: '/register',
        element: (
          <RequireGuest>
            <RegisterPage />
          </RequireGuest>
        ),
      },
    ],
  },
  {
    path: '/',
    element: <AppShell />,
    children: [
      { index: true, element: <FeedPage /> },

      {
        path: 'profile/:username',
        element: <RequireAuth><ProfilePage /></RequireAuth>,
      },
      {
        path: 'profile/:username/edit',
        element: <RequireAuth><ProfileEditPage /></RequireAuth>,
      },
      {
        path: 'friends',
        element: (
          <RequireAuth>
             <FriendsPage />
          </RequireAuth>
        ),
      },
      { path: 'messages', element: <RequireAuth><MessagesPage /></RequireAuth> },
      { path: 'messages/:conversationId', element: <RequireAuth><MessagesPage /></RequireAuth> },
      {
        path: 'communities',
        element: (
          <RequireAuth>
            <CommunitiesPage />
          </RequireAuth>
        ),
      },
      {
        path: 'communities/:slug',
        element: (
          <RequireAuth>
            <CommunityDetailPage />
          </RequireAuth>
        ),
      },
      {
        path: 'blog',
        element: (
          <RequireAuth>
            <BlogPage />
          </RequireAuth>
        ),
      },
      {
        path: 'blog/:slug',
        element: (
          <RequireAuth>
            <ArticlePage />
          </RequireAuth>
        ),
      },
      {
        path: 'events',
        element: planned(
          'Events',
          'Create events, register, cancel and receive updates.',
        ),
      },
      {
        path: 'events/:id',
        element: planned('Event', 'Event details, capacity and participation.'),
      },
      {
        path: 'marketplace',
        element: (
          <RequireAuth>
            <MarketplacePage />
          </RequireAuth>
        ),
      },
      {
        path: 'marketplace/new',
        element: (
          <RequireAuth>
            <ListingEditorPage />
          </RequireAuth>
        ),
      },
      {
        path: 'marketplace/:id',
        element: (
          <RequireAuth>
            <ListingDetailPage />
          </RequireAuth>
        ),
      },
      {
        path: 'marketplace/:id/edit',
        element: (
          <RequireAuth>
            <ListingEditorPage />
          </RequireAuth>
        ),
      },
      { path: 'notifications', element: <RequireAuth><NotificationsPage /></RequireAuth> },
      {
        path: 'search',
        element: (
          <RequireAuth>
            <SearchPage />
          </RequireAuth>
        ),
      },
      {
        path: 'settings',
        element: (
          <RequireAuth>
            <SettingsPage />
          </RequireAuth>
        ),
      },
      {
        path: 'legal/privacy',
        element: <PrivacyPolicyPage />,
      },
      {
        path: 'legal/terms',
        element: <TermsOfServicePage />,
      },
      {
        path: 'legal/cookies',
        element: <CookiePolicyPage />,
      },
      {
        path: 'admin',
        element: (
          <RequireStaff>
            <AdminPage />
          </RequireStaff>
        ),
      },

      // Development-only design-system gallery (module 11 evidence).
      { path: 'design', element: <DesignSystemPage /> },

      { path: '*', element: <NotFoundPage /> },
    ],
  },
]
