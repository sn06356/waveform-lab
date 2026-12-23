import { createApp } from 'vue'
import RigolUVAPI from '@rigol/uv-api'
import App from '@/App.vue'
import router from '@/router'

import './styles/index.less'

const app = createApp(App)

app.use(RigolUVAPI, {
  appId: import.meta.env.VITE_APP_ID
})
app.use(router)
app.mount('#app')
