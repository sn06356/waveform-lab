/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_APP_ID: string
  // 在这里添加更多环境变量...
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}

interface Window {
  uVerseAPI?: {
    viewType: 'ELECTRON_BROWSERWINDOW' | 'ELECTRON_WEBCONTENTSVIEW'
  }
}
