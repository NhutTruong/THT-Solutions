import { lazy, Suspense } from 'react'
import { BrowserRouter as Router, Routes, Route, Navigate } from 'react-router-dom'
import AuthProvider from './contexts/AuthContext'
import { useAuth } from './hooks/useAuth'
import ProtectedRoute from './components/ProtectedRoute'
import Layout from './components/Layout'

import { CommandCenterProvider } from './contexts/CommandCenterContext'

const Login = lazy(() => import('./pages/Login'))
const Register = lazy(() => import('./pages/Register'))
const Dashboard = lazy(() => import('./pages/Dashboard'))
const Analyze = lazy(() => import('./pages/Analyze'))
const History = lazy(() => import('./pages/History'))
const Crawl = lazy(() => import('./pages/Crawl'))
const Topics = lazy(() => import('./pages/Topics'))
const News = lazy(() => import('./pages/News'))
const Alerts = lazy(() => import('./pages/Alerts'))
const Reports = lazy(() => import('./pages/Reports'))
const UrlAnalyzer = lazy(() => import('./pages/UrlAnalyzer'))
const Digest = lazy(() => import('./pages/Digest'))
const SentimentTimeline = lazy(() => import('./pages/SentimentTimeline'))
const PageMonitor = lazy(() => import('./pages/PageMonitor'))
const PageDetail = lazy(() => import('./pages/PageDetail'))
const PostDetail = lazy(() => import('./pages/PostDetail'))
const NewsMonitor = lazy(() => import('./pages/NewsMonitor'))
const YoutubeListen = lazy(() => import('./pages/YoutubeListen'))
const ArticleDetail = lazy(() => import('./pages/ArticleDetail'))
const RagChat = lazy(() => import('./pages/RagChat'))

function PageLoader() {
  return (
    <div className="flex min-h-[40vh] items-center justify-center text-sm font-semibold text-slate-500">
      Đang tải màn hình...
    </div>
  )
}

function AppRoutes() {
  const { user } = useAuth()

  return (
    <Suspense fallback={<PageLoader />}>
    <Routes>
      <Route
        path="/login"
        element={user ? <Navigate to="/dashboard" replace /> : <Login />}
      />
      <Route
        path="/register"
        element={user ? <Navigate to="/dashboard" replace /> : <Register />}
      />
      <Route
        path="/"
        element={
          <ProtectedRoute>
            <Layout>
              <Navigate to="/dashboard" replace />
            </Layout>
          </ProtectedRoute>
        }
      />
      <Route
        path="/dashboard"
        element={
          <ProtectedRoute>
            <Layout>
              <Dashboard />
            </Layout>
          </ProtectedRoute>
        }
      />
      <Route
        path="/automation"
        element={
          <ProtectedRoute>
            <Navigate to="/dashboard" replace />
          </ProtectedRoute>
        }
      />
      <Route
        path="/crawl"
        element={
          <ProtectedRoute>
            <Layout>
              <Crawl />
            </Layout>
          </ProtectedRoute>
        }
      />
      <Route
        path="/analyze"
        element={
          <ProtectedRoute>
            <Layout>
              <Analyze />
            </Layout>
          </ProtectedRoute>
        }
      />
      <Route
        path="/history"
        element={
          <ProtectedRoute>
            <Layout>
              <History />
            </Layout>
          </ProtectedRoute>
        }
      />
      <Route
        path="/topics"
        element={
          <ProtectedRoute>
            <Layout>
              <Topics />
            </Layout>
          </ProtectedRoute>
        }
      />
      <Route
        path="/topics/:topicId/news"
        element={
          <ProtectedRoute>
            <Layout>
              <News />
            </Layout>
          </ProtectedRoute>
        }
      />
      <Route
        path="/topics/:topicId/timeline"
        element={
          <ProtectedRoute>
            <Layout>
              <SentimentTimeline />
            </Layout>
          </ProtectedRoute>
        }
      />
      <Route
        path="/alerts"
        element={
          <ProtectedRoute>
            <Layout>
              <Alerts />
            </Layout>
          </ProtectedRoute>
        }
      />
      <Route
        path="/reports"
        element={
          <ProtectedRoute>
            <Layout>
              <Reports />
            </Layout>
          </ProtectedRoute>
        }
      />
      <Route
        path="/url-analyzer"
        element={
          <ProtectedRoute>
            <Layout>
              <UrlAnalyzer />
            </Layout>
          </ProtectedRoute>
        }
      />
      <Route
        path="/digest"
        element={
          <ProtectedRoute>
            <Layout>
              <Digest />
            </Layout>
          </ProtectedRoute>
        }
      />
      <Route
        path="/monitor"
        element={
          <ProtectedRoute>
            <Layout>
              <PageMonitor />
            </Layout>
          </ProtectedRoute>
        }
      />
      <Route
        path="/news-monitor"
        element={
          <ProtectedRoute>
            <Layout>
              <NewsMonitor />
            </Layout>
          </ProtectedRoute>
        }
      />
      <Route
        path="/listen-youtube"
        element={
          <ProtectedRoute>
            <Layout>
              <YoutubeListen />
            </Layout>
          </ProtectedRoute>
        }
      />
      <Route path="/listen-youtube-reddit" element={<Navigate to="/listen-youtube" replace />} />
      <Route
        path="/news-monitor/articles/:articleId"
        element={
          <ProtectedRoute>
            <Layout>
              <ArticleDetail />
            </Layout>
          </ProtectedRoute>
        }
      />
      <Route
        path="/rag-chat"
        element={
          <ProtectedRoute>
            <Layout>
              <RagChat />
            </Layout>
          </ProtectedRoute>
        }
      />
      <Route
        path="/monitor/:pageId"
        element={
          <ProtectedRoute>
            <Layout>
              <PageDetail />
            </Layout>
          </ProtectedRoute>
        }
      />
      <Route
        path="/monitor/:pageId/posts/:postId"
        element={
          <ProtectedRoute>
            <Layout>
              <PostDetail />
            </Layout>
          </ProtectedRoute>
        }
      />
    </Routes>
    </Suspense>
  )
}

function App() {
  return (
    <Router>
      <CommandCenterProvider>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </CommandCenterProvider>
    </Router>
  )
}

export default App
