import { localPreview } from './lib/preview';
import '@fontsource-variable/fraunces';
import '@fontsource-variable/fraunces/wght-italic.css';
import '@fontsource-variable/instrument-sans';
import '@fontsource/ibm-plex-mono/400.css';
import '@fontsource/ibm-plex-mono/500.css';
import './globals.css';
import Providers from './providers';

const SITE_URL = process.env.NEXT_PUBLIC_SITE_URL || 'https://www.belajar-ai.tech';
const OG_TITLE = 'Belajar AI oleh Skyzee | Skill AI, Repo, Tutorial & Marketplace AI';
const OG_DESCRIPTION =
  'Bangun lebih cepat dengan skill AI pilihan. Katalog repo AI, tutorial praktis, dan direktori Marketplace AI gratis dari Skyzee.';

export const metadata = {
  metadataBase: new URL(SITE_URL),
  title: 'Belajar AI | Skill, repo, dan tutorial',
  description: OG_DESCRIPTION,
  openGraph: {
    type: 'website',
    locale: 'id_ID',
    url: '/',
    siteName: 'Belajar AI oleh Skyzee',
    title: OG_TITLE,
    description: OG_DESCRIPTION,
    images: [
      {
        url: '/og-preview.png?v=2',
        width: 1200,
        height: 630,
        alt: OG_TITLE,
      },
    ],
  },
  twitter: {
    card: 'summary_large_image',
    creator: '@SkyzeeReal',
    title: OG_TITLE,
    description: OG_DESCRIPTION,
    images: ['/og-preview.png?v=2'],
  },
};

export const viewport = { themeColor: '#ff7326', width: 'device-width', initialScale: 1 };

export default function RootLayout({ children }) {
  return (
    <html lang="id" suppressHydrationWarning>
      <head>
        {!localPreview && <script src="https://telegram.org/js/telegram-web-app.js" />}
      </head>
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
