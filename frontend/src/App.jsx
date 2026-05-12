import { BrowserRouter, Navigate, Outlet, Route, Routes } from 'react-router-dom';
import { AuthProvider, useAuth } from './context/AuthContext.jsx';
import Layout from './components/Layout.jsx';
import LoginPage from './pages/LoginPage.jsx';
import UploadPage from './pages/UploadPage.jsx';
import SyncPage from './pages/SyncPage.jsx';
import DataPage from './pages/DataPage.jsx';
import ProfilingPage from './pages/ProfilingPage.jsx';
import ValidationPage from './pages/ValidationPage.jsx';

function PrivateRoute() {
  const { isAuthenticated } = useAuth();
  return isAuthenticated ? <Outlet /> : <Navigate to="/login" replace />;
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route element={<PrivateRoute />}>
            <Route element={<Layout />}>
              <Route index element={<Navigate to="/sync" replace />} />
              <Route path="/upload" element={<UploadPage />} />
              <Route path="/sync" element={<SyncPage />} />
              <Route path="/data" element={<DataPage />} />
              <Route path="/profiling" element={<ProfilingPage />} />
              <Route path="/validation" element={<ValidationPage />} />
            </Route>
          </Route>
          <Route path="*" element={<Navigate to="/sync" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}
