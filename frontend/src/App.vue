<script setup>
import { ref, computed } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { session, logout, can, logoUrl } from './api'
import InstallButton from './components/InstallButton.vue'

const router = useRouter(); const route = useRoute(); const open = ref(false)
const links = computed(() => [
  ['/', 'Tableau de bord', true], ['/membres', 'Membres', true], ['/secteurs', 'Secteurs', true], ['/caisses', 'Caisses', true], ['/versements', 'Versements', can('payments.write')],
  ['/rapports', 'Rapports', can('reports.read')], ['/utilisateurs', 'Utilisateurs', can('users.manage')],
  ['/parametres', 'Paramètres', can('settings.manage')], ['/sauvegardes', 'Sauvegardes et audit', can('backups.manage')],
].filter((l) => l[2]))
function out() { logout(); router.push('/login') }
</script>

<template>
  <router-view v-if="route.path === '/login' || !session.user" />
  <div v-else class="layout">
    <header class="topbar">
      <button class="icon" @click="open = !open" aria-label="Menu">☰</button>
      <strong>{{ session.settings.association_name || 'Dahira Manager' }}</strong>
    </header>
    <nav :class="['sidebar', { open }]" @click="open = false">
      <div class="brand">
        <img v-if="session.settings.logo_file_id" :src="logoUrl()" alt="" />
        <span>{{ session.settings.association_name || 'Dahira Manager' }}</span>
      </div>
      <router-link v-for="l in links" :key="l[0]" :to="l[0]" :class="{ active: route.path === l[0] || (l[0] !== '/' && route.path.startsWith(l[0])) }">{{ l[1] }}</router-link>
      <InstallButton style="margin-top:auto;padding:0 .6rem" />
      <div class="who" style="margin-top:.4rem">{{ session.user.full_name }}<br /><small>{{ session.user.role.replace('accountant_men', 'Comptable hommes').replace('accountant_women', 'Comptable femmes').replace('admin', 'Administrateur') }}</small>
        <button class="btn light" @click.stop="out">Déconnexion</button></div>
    </nav>
    <main class="content"><router-view /></main>
  </div>
</template>
