import type {Metadata} from 'next';
import {Plus_Jakarta_Sans, JetBrains_Mono} from 'next/font/google';
import ExtensionErrorGuard from '@/components/ExtensionErrorGuard';
import './globals.css';

const plusJakarta = Plus_Jakarta_Sans({
  subsets: ['latin', 'vietnamese'],
  weight: ['400', '500', '600', '700'],
  variable: '--font-sans-ui',
  display: 'swap',
});

const jetbrainsMono = JetBrains_Mono({
  subsets: ['latin', 'vietnamese'],
  weight: ['400', '500', '600', '700'],
  variable: '--font-mono-ui',
  display: 'swap',
});

export const metadata: Metadata = {
  title: 'SolarGIS Digital Twin Portal — SCADA & WebGIS',
  description:
    'Cổng bản sao số SCADA & WebGIS kiểm tra nhiệt điện mặt trời UAV theo chuẩn IEC TS 62446-3.',
  openGraph: {
    title: 'SolarGIS Digital Twin Portal — SCADA & WebGIS',
    description:
      'Cổng bản sao số SCADA & WebGIS kiểm tra nhiệt điện mặt trời UAV theo chuẩn IEC TS 62446-3.',
    type: 'website',
  },
  twitter: {
    card: 'summary_large_image',
    title: 'SolarGIS Digital Twin Portal — SCADA & WebGIS',
    description:
      'Cổng bản sao số SCADA & WebGIS kiểm tra nhiệt điện mặt trời UAV theo chuẩn IEC TS 62446-3.',
  },
};

const EXTENSION_GUARD_SCRIPT = `(function(){if(typeof window==='undefined')return;function guard(t){if(!t)return;try{var d=Object.getOwnPropertyDescriptor(t,'fetch');if(d&&d.configurable&&typeof d.get==='function'&&!d.set){var g=d.get;Object.defineProperty(t,'fetch',{configurable:true,enumerable:d.enumerable!==undefined?d.enumerable:true,get:g,set:function(){}});}}catch(e){}}guard(window);if(typeof Window!=='undefined'&&Window.prototype)guard(Window.prototype);function match(m,f,s){m=typeof m==='string'?m:'';f=typeof f==='string'?f:'';s=typeof s==='string'?s:'';return f.indexOf('chrome-extension://')===0||f.indexOf('moz-extension://')===0||s.indexOf('chrome-extension://')!==-1||s.indexOf('moz-extension://')!==-1||m.indexOf('Cannot set property fetch of #<Window>')!==-1;}window.addEventListener('error',function(e){var err=e&&e.error;if(match((e&&e.message)||(err&&err.message),(e&&e.filename),(err&&err.stack))){e.preventDefault();e.stopImmediatePropagation();}},true);window.addEventListener('unhandledrejection',function(e){var r=e&&e.reason;var m=typeof r==='string'?r:(r&&r.message);if(match(m,'',r&&r.stack)){e.preventDefault();e.stopImmediatePropagation();}},true);})();`;

export default function RootLayout({children}: {children: React.ReactNode}) {
  return (
    <html
      lang="vi"
      className={`dark ${plusJakarta.variable} ${jetbrainsMono.variable}`}
    >
      <head>
        <script>{EXTENSION_GUARD_SCRIPT}</script>
      </head>
      <body
        suppressHydrationWarning
        className="bg-canvas text-on-surface font-body antialiased overflow-x-hidden"
      >
        <ExtensionErrorGuard />
        {children}
      </body>
    </html>
  );
}
