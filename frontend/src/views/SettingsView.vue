<script setup>
import { ref, reactive, onMounted } from 'vue'
import { api, session, logoUrl } from '../api'
const s = reactive({}); const error = ref(''); const ok = ref(''); const logoKey = ref(0)
onMounted(async () => Object.assign(s, await api.get('/settings')))
async function save() { error.value = ok.value = ''; try { session.settings = await api.put('/settings', s); ok.value = 'Paramètres enregistrés.' } catch (e) { error.value = e.message } }
async function logo(e) { try { await api.upload('/settings/logo', e.target.files[0]); session.settings = await api.get('/settings'); logoKey.value++; ok.value = 'Logo remplacé (les anciens PDF archivés ne changent pas).' } catch (x) { error.value = x.message } }
async function delLogo() { if (confirm('Supprimer le logo ?')) { await api.del('/settings/logo'); session.settings = await api.get('/settings'); logoKey.value++ } }
</script>
<template>
  <h1>Paramètres de l'association</h1><div v-if="error" class="error">{{ error }}</div><div v-if="ok" class="success">{{ ok }}</div>
  <div class="card"><div class="form-grid">
    <div class="field"><label>Nom officiel</label><input v-model="s.association_name" /></div><div class="field"><label>Nom de la section / du dahira</label><input v-model="s.section_name" /></div>
    <div class="field"><label>Téléphone</label><input v-model="s.phone" /></div><div class="field"><label>Email</label><input v-model="s.email" /></div><div class="field"><label>Adresse</label><input v-model="s.address" /></div>
    <div class="field"><label>Texte de pied de page des documents</label><input v-model="s.footer_text" /></div>
    <div class="field"><label>Couleur principale</label><input type="color" v-model="s.primary_color" /></div><div class="field"><label>Couleur secondaire</label><input type="color" v-model="s.secondary_color" /></div></div>
    <button class="btn" @click="save">Enregistrer</button></div>
  <div class="card"><h2 style="margin-top:0">Logo officiel</h2>
    <img v-if="session.settings.logo_file_id" :key="logoKey" :src="logoUrl(logoKey)" style="max-height:90px;display:block;margin-bottom:.8rem" alt="Logo" />
    <p v-else class="muted">Aucun logo.</p>
    <label class="btn light">Importer / remplacer (PNG, JPG)<input type="file" accept="image/png,image/jpeg" hidden @change="logo" /></label>
    <button v-if="session.settings.logo_file_id" class="btn danger" style="margin-left:.5rem" @click="delLogo">Supprimer</button></div>
</template>
