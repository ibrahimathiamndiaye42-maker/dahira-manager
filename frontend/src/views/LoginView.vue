<script setup>
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { login, loadSession, session, logoUrl } from '../api'
import InstallButton from '../components/InstallButton.vue'
const router = useRouter(); const username = ref(''); const password = ref(''); const error = ref(''); const busy = ref(false)
async function submit() {
  error.value = ''; busy.value = true
  try { await login(username.value, password.value); await loadSession(); router.push('/') } catch (e) { error.value = e.message } finally { busy.value = false }
}
</script>
<template>
  <div class="login"><div class="card">
    <img :src="logoUrl()" alt="" onerror="this.style.display='none'" />
    <h1 style="text-align:center">{{ session.settings.association_name || 'Dahira Manager' }}</h1>
    <div v-if="error" class="error">{{ error }}</div>
    <div class="field"><label>Identifiant</label><input v-model="username" autocomplete="username" @keyup.enter="submit" /></div>
    <div class="field"><label>Mot de passe</label><input v-model="password" type="password" autocomplete="current-password" @keyup.enter="submit" /></div>
    <button class="btn" style="width:100%" :disabled="busy" @click="submit">Se connecter</button>
    <InstallButton style="margin-top:.8rem" />
  </div></div>
</template>
