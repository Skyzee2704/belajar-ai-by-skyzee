'use client';

import { createContext, useContext, useEffect, useState } from 'react';
import dynamic from 'next/dynamic';

import { localPreview } from './lib/preview';

const PrivyAuth = dynamic(() => import('./PrivyAuth'), {
  loading: () => <div className="sky-loading" role="status">Memuat akun…</div>,
});
const PRIVY_APP_ID = localPreview ? '' : (process.env.NEXT_PUBLIC_PRIVY_APP_ID || '').trim();

const DISABLED_AUTH = {
  enabled: false,
  ready: true,
  authenticated: false,
  email: '',
  sendCode: null,
  loginWithCode: null,
  getAccessToken: async () => null,
  logout: async () => {},
};

const AuthContext = createContext(DISABLED_AUTH);

export function useWebAuth() {
  return useContext(AuthContext);
}

export default function Providers({ children }) {
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);

  if (!PRIVY_APP_ID || !mounted) {
    return <AuthContext.Provider value={DISABLED_AUTH}>{children}</AuthContext.Provider>;
  }

  return <PrivyAuth appId={PRIVY_APP_ID} context={AuthContext}>{children}</PrivyAuth>;
}
