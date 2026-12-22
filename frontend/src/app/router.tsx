import { createBrowserRouter, Navigate } from 'react-router'
import { AppShell } from '@/components/layout/AppShell'
import { ActivityPage } from '@/features/activity/ActivityPage'
import { AskPage } from '@/features/ask/AskPage'
import { AttentionPage } from '@/features/attention/AttentionPage'
import { CustomerPage } from '@/features/customers/CustomerPage'
import { CustomersPage } from '@/features/customers/CustomersPage'
import { FollowUpsPage } from '@/features/follow-ups/FollowUpsPage'
import { InvoicesPage } from '@/features/invoices/InvoicesPage'
import { LearnedPage } from '@/features/learned/LearnedPage'
import { PaymentsPage } from '@/features/payments/PaymentsPage'
import { RepliesPage } from '@/features/replies/RepliesPage'
import { SettingsPage } from '@/features/settings/SettingsPage'
import { TodayPage } from '@/features/today/TodayPage'

export const router = createBrowserRouter([
  {
    element: <AppShell />,
    children: [
      { path: '/', element: <TodayPage /> },
      { path: '/attention', element: <AttentionPage /> },
      { path: '/attention/:id', element: <AttentionPage /> },
      { path: '/invoices', element: <InvoicesPage /> },
      { path: '/invoices/:number', element: <InvoicesPage /> },
      { path: '/replies', element: <RepliesPage /> },
      { path: '/replies/:id', element: <RepliesPage /> },
      { path: '/payments', element: <PaymentsPage /> },
      { path: '/payments/:id', element: <PaymentsPage /> },
      { path: '/follow-ups', element: <FollowUpsPage /> },
      { path: '/ask', element: <AskPage /> },
      { path: '/learned', element: <LearnedPage /> },
      { path: '/customers', element: <CustomersPage /> },
      { path: '/customers/:slug', element: <CustomerPage /> },
      { path: '/activity', element: <ActivityPage /> },
      { path: '/settings', element: <SettingsPage /> },
      { path: '*', element: <Navigate to="/" replace /> },
    ],
  },
])
