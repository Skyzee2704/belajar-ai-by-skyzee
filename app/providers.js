'use client';

import { createContext, useContext, useEffect, useMemo, useState } from 'react';
import { PrivyProvider, useLoginWithEmail, usePrivy } from '@privy-io/react-auth';

const PRIVY_APP_ID = (process.env.NEXT_PUBLIC_PRIVY_APP_ID || '').trim();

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

function PrivyBridge({ children }) {
  const { ready, authenticated, user, getAccessToken, logout } = usePrivy();
  const { sendCode, loginWithCode } = useLoginWithEmail();

  const email = useMemo(() => {
    if (!user) return '';
    if (user.email && user.email.address) return user.email.address;
    const linked = Array.isArray(user.linkedAccounts)
      ? user.linkedAccounts.find((a) => a && a.type === 'email' && a.address)
      : null;
    return linked ? linked.address : '';
  }, [user]);

  const value = useMemo(
    () => ({
      enabled: true,
      ready,
      authenticated,
      email,
      sendCode,
      loginWithCode,
      getAccessToken,
      logout,
    }),
    [ready, authenticated, email, sendCode, loginWithCode, getAccessToken, logout]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export default function Providers({ children }) {
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);

  if (!PRIVY_APP_ID || !mounted) {
    return <AuthContext.Provider value={DISABLED_AUTH}>{children}</AuthContext.Provider>;
  }

  return (
    <PrivyProvider
      appId={PRIVY_APP_ID}
      config={{
        loginMethods: ['email'],
        appearance: {
          theme: 'dark',
          accentColor: '#ff7d24',
        },
      }}
    >
      <PrivyBridge>{children}</PrivyBridge>
    </PrivyProvider>
  );
}
