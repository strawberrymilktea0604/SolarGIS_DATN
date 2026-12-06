'use client';

import { useEffect } from 'react';

function isExtensionFault(message: string, filename: string, stack: string): boolean {
  if (
    filename.startsWith('chrome-extension://') ||
    filename.startsWith('moz-extension://') ||
    filename.startsWith('safari-extension://')
  ) {
    return true;
  }

  if (
    stack.includes('chrome-extension://') ||
    stack.includes('moz-extension://') ||
    stack.includes('safari-extension://')
  ) {
    return true;
  }

  return message.includes('Cannot set property fetch of #<Window>');
}

export default function ExtensionErrorGuard() {
  useEffect(() => {
    const handleWindowError = (event: ErrorEvent) => {
      const msg = event.message || event.error?.message || '';
      const file = event.filename || '';
      const stack = typeof event.error?.stack === 'string' ? event.error.stack : '';

      if (isExtensionFault(msg, file, stack)) {
        event.preventDefault();
        event.stopImmediatePropagation();
      }
    };

    const handleRejection = (event: PromiseRejectionEvent) => {
      const reason = event.reason;
      const msg =
        typeof reason === 'string'
          ? reason
          : typeof reason?.message === 'string'
            ? reason.message
            : '';
      const stack = typeof reason?.stack === 'string' ? reason.stack : '';

      if (isExtensionFault(msg, '', stack)) {
        event.preventDefault();
        event.stopImmediatePropagation();
      }
    };

    window.addEventListener('error', handleWindowError, true);
    window.addEventListener('unhandledrejection', handleRejection, true);
    return () => {
      window.removeEventListener('error', handleWindowError, true);
      window.removeEventListener('unhandledrejection', handleRejection, true);
    };
  }, []);

  return null;
}
