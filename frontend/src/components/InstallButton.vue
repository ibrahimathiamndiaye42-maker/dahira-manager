<script setup>
import { ref } from 'vue'
import { pwa, installApp } from '../install'
const help = ref(false)
async function click() { if (pwa.prompt) await installApp(); else help.value = !help.value }
</script>
<template>
  <div v-if="!pwa.installed" class="install" @click.stop>
    <button class="btn light" @click="click">📲 Installer l'application</button>
    <div v-if="help" class="install-help">
      <template v-if="pwa.ios">
        Sur iPhone/iPad (Safari) : touchez <b>Partager</b> (carré avec une flèche), puis <b>« Sur l'écran d'accueil »</b>.
      </template>
      <template v-else>
        Ouvrez le menu du navigateur (<b>⋮</b> ou <b>⋯</b>), puis choisissez <b>« Installer l'application »</b> ou <b>« Ajouter à l'écran d'accueil »</b>.
        Sur PC (Chrome ou Edge), l'icône d'installation apparaît aussi à droite de la barre d'adresse.
      </template>
    </div>
  </div>
</template>
