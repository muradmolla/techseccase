import { createContext, useContext, useState } from 'react';

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [token, setToken] = useState(() => localStorage.getItem('ts_token'));
  const [tenantId, setTenantId] = useState(() => localStorage.getItem('ts_tenant'));

  const login = (newToken, newTenantId) => {
    localStorage.setItem('ts_token', newToken);
    localStorage.setItem('ts_tenant', newTenantId);
    setToken(newToken);
    setTenantId(newTenantId);
  };

  const logout = () => {
    localStorage.removeItem('ts_token');
    localStorage.removeItem('ts_tenant');
    setToken(null);
    setTenantId(null);
  };

  return (
    <AuthContext.Provider value={{ token, tenantId, login, logout, isAuthenticated: !!token }}>
      {children}
    </AuthContext.Provider>
  );
}

export const useAuth = () => useContext(AuthContext);
