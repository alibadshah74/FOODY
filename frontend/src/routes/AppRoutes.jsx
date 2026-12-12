import { Route, Routes } from 'react-router-dom'
import { AddFriendsPage } from '../pages/AddFriendsPage'
import { DashboardPage } from '../pages/DashboardPage'
import { ForgotPasswordPage } from '../pages/ForgotPasswordPage'
import { FriendsPage } from '../pages/FriendsPage'
import { GroupCreatePage } from '../pages/GroupCreatePage'
import { GroupDetailPage } from '../pages/GroupDetailPage'
import { GroupPreviewPage } from '../pages/GroupPreviewPage'
import { HomePage } from '../pages/HomePage'
import { LoginPage } from '../pages/LoginPage'
import { NotFoundPage } from '../pages/NotFoundPage'
import { PaymentConfirmationPage } from '../pages/PaymentConfirmationPage'
import { ProfileSettingsPage } from '../pages/ProfileSettingsPage'
import { ResetPasswordPage } from '../pages/ResetPasswordPage'
import { TransactionHistoryPage } from '../pages/TransactionHistoryPage'
import {
  FriendProfilePage,
  GroupsPage,
  HelpSupportPage,
} from '../pages/SectionPlaceholderPage'
import { SignupPage } from '../pages/SignupPage'
import { GuestRoute, ProtectedRoute } from './RouteGuards'

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<HomePage />} />
      <Route element={<GuestRoute />}>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/signup" element={<SignupPage />} />
        <Route path="/forgot-password" element={<ForgotPasswordPage />} />
        <Route path="/reset-password" element={<ResetPasswordPage />} />
      </Route>
      <Route element={<ProtectedRoute />}>
        <Route path="/dashboard" element={<DashboardPage />} />
        <Route path="/friends" element={<FriendsPage />} />
        <Route path="/friends/add" element={<AddFriendsPage />} />
        <Route path="/friends/:friendId" element={<FriendProfilePage />} />
        <Route path="/groups" element={<GroupsPage />} />
        <Route path="/groups/create" element={<GroupCreatePage />} />
        <Route path="/groups/preview" element={<GroupPreviewPage />} />
        <Route path="/groups/:groupId/confirm-payment" element={<PaymentConfirmationPage />} />
        <Route path="/groups/:groupId" element={<GroupDetailPage />} />
        <Route path="/payments" element={<TransactionHistoryPage />} />
        <Route path="/profile" element={<ProfileSettingsPage />} />
        <Route path="/help" element={<HelpSupportPage />} />
      </Route>
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  )
}
