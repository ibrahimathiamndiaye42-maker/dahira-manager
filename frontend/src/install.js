// Installation de l'application (PWA) : l'événement « beforeinstallprompt » n'est émis qu'une fois,
// on le garde donc ici (chargé dès le démarrage) pour que le bouton puisse s'en servir plus tard.
import { reactive } from 'vue'

const isStandalone = () => window.matchMedia('(display-mode: standalone)').matches || window.navigator.standalone === true
export const pwa = reactive({
  prompt: null,                 // événement du navigateur (Chrome, Edge, Android, Samsung Internet)
  installed: isStandalone(),    // déjà lancée comme application
  ios: /iphone|ipad|ipod/i.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1),
})

window.addEventListener('beforeinstallprompt', (e) => { e.preventDefault(); pwa.prompt = e })
window.addEventListener('appinstalled', () => { pwa.installed = true; pwa.prompt = null })

export async function installApp() {
  if (!pwa.prompt) return false
  pwa.prompt.prompt()
  const { outcome } = await pwa.prompt.userChoice
  pwa.prompt = null
  return outcome === 'accepted'
}

export function registerServiceWorker() {
  if (!import.meta.env.PROD || !('serviceWorker' in navigator)) return
  window.addEventListener('load', () => navigator.serviceWorker.register('/sw.js').catch(() => { /* sans conséquence : l'application reste utilisable */ }))
}
