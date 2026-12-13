import React from 'react';
import ReactDOM from 'react-dom/client';
import App from '@/app/app';
import '@/index.css';  // Add this line - imports Tailwind CSS

// A focused <input type="number"> steps its value on every mouse-wheel notch,
// so scrolling the page past a money field quietly turned 10,000 into
// 9,999.98 (step 0.01). Blur the field before the wheel can change it — the
// page still scrolls as normal.
document.addEventListener('wheel', (e) => {
  const el = e.target;
  if (el instanceof HTMLInputElement && el.type === 'number' && el === document.activeElement) el.blur();
}, { passive: true });

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);