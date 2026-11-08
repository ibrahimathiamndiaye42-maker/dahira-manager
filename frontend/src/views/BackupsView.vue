<script setup>
import { ref, onMounted } from 'vue'
import { api, dateTime } from '../api'
import Badge from '../components/Badge.vue'
const logs = ref([]); const audit = ref([]); const error = ref(''); const ok = ref(''); const busy = ref(false)
const now = new Date(); const year = ref(now.getFullYear()); const month = ref(now.getMonth() + 1)
const load = async () => { logs.value = await api.get('/backups'); audit.value = await api.get('/audit?limit=100') }
onMounted(() => load().catch((e) => (error.value = e.message)))
async function run() { busy.value = true; error.value = ok.value = ''; try { await api.download('/backups', 'POST'); ok.value = 'Sauvegarde créée, vérifiée et téléchargée. Conservez-la hors de l\'hébergeur.' } catch (e) { error.value = e.message } finally { busy.value = false; load() } }
async function verify(e) { error.value = ok.value = ''; try { await api.upload('/backups/verify', e.target.files[0]); ok.value = 'Sauvegarde valide (intégrité contrôlée).' } catch (x) { error.value = x.message } finally { load() } }
const archive = () => api.download(`/archives/${year.value}/${month.value}`).then(load).catch((e) => (error.value = e.message))
</script>
<template>
  <h1>Sauvegardes, archives et audit</h1><div v-if="error" class="error">{{ error }}</div><div v-if="ok" class="success">{{ ok }}</div>
  <div class="card"><h2 style="margin-top:0">Sauvegarde complète</h2>
    <p class="muted">Base de données + photos, logo, justificatifs et cartes. Les PDF ne remplacent pas cette sauvegarde. Une sauvegarde n'est fiable qu'après un test de restauration (voir guide de maintenance).</p>
    <button class="btn" :disabled="busy" @click="run">Créer et télécharger une sauvegarde</button>
    <label class="btn light" style="margin-left:.5rem">Vérifier un fichier de sauvegarde<input type="file" accept=".zip" hidden @change="verify" /></label></div>
  <div class="card"><h2 style="margin-top:0">Archive mensuelle (PDF + CSV)</h2>
    <div class="row"><div><label>Année</label><input type="number" v-model="year" /></div><div><label>Mois</label><select v-model="month"><option v-for="m in 12" :key="m" :value="m">{{ m }}</option></select></div><button class="btn" @click="archive">Télécharger l'archive</button></div></div>
  <h2>Historique des sauvegardes</h2>
  <div class="table-wrap"><table><thead><tr><th>Date</th><th>Type</th><th>Résultat</th><th>Fichier</th><th class="num">Taille</th><th>Détails</th></tr></thead>
    <tbody><tr v-for="l in logs" :key="l.id"><td>{{ dateTime(l.created_at) }}</td><td>{{ l.kind }}</td><td><Badge :status="l.status === 'success' ? 'paid' : 'unpaid'" /></td><td>{{ l.filename }}</td><td class="num">{{ l.size ? Math.round(l.size / 1024) + ' Ko' : '' }}</td><td><small>{{ l.status === 'error' ? l.details : '' }}</small></td></tr>
      <tr v-if="!logs.length"><td colspan="6" class="muted">Aucune sauvegarde enregistrée.</td></tr></tbody></table></div>
  <h2>Journal d'audit (100 dernières opérations)</h2>
  <div class="table-wrap"><table><thead><tr><th>Date</th><th>Utilisateur</th><th>Action</th><th>Objet</th><th>Motif</th></tr></thead>
    <tbody><tr v-for="a in audit" :key="a.id"><td>{{ dateTime(a.created_at) }}</td><td>{{ a.username }}</td><td>{{ a.action }}</td><td>{{ a.object_type }} {{ a.object_id }}</td><td>{{ a.reason }}</td></tr></tbody></table></div>
</template>
