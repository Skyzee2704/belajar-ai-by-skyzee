'use client';

import { useMemo } from 'react';
import { PrivyProvider, useLoginWithEmail, usePrivy } from '@privy-io/react-auth';

function PrivyBridge({ children, context: Context }) {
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

  return <Context.Provider value={value}>{children}</Context.Provider>;
}

export default function PrivyAuth({children, appId, context}) {
  return (
    <PrivyProvider
      appId={appId}
      config={{
        loginMethods: ['email'],
        appearance: {
          theme: 'dark',
          accentColor: '#ff7d24',
        },
      }}
    >
      <PrivyBridge context={context}>{children}</PrivyBridge>
    </PrivyProvider>
  );
}
