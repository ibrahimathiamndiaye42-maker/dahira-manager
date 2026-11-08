<script setup>
import { ref, onMounted } from 'vue'
import { api, can, money } from '../api'
const sectors = ref([]); const name = ref(''); const error = ref(''); const stats = ref(null); const funds = ref([]); const fundId = ref('')
async function load() { sectors.value = await api.get('/sectors'); funds.value = await api.get('/funds') }
onMounted(() => load().catch((e) => (error.value = e.message)))
async function add() { try { await api.post('/sectors', { name: name.value }); name.value = ''; load() } catch (e) { error.value = e.message } }
async function toggle(s) { await api.patch('/sectors/' + s.id, { is_active: !s.is_active }); load() }
async function show(s) { stats.value = await api.get(`/sectors/${s.id}/stats` + (fundId.value ? '?fund_id=' + fundId.value : '')) }
</script>
<template>
  <h1>Secteurs</h1><div v-if="error" class="error">{{ error }}</div>
  <div v-if="can('funds.write')" class="row"><div><label>Nouveau secteur</label><input v-model="name" @keyup.enter="add" /></div><button class="btn" @click="add">Ajouter</button></div>
  <div class="row"><div><label>Statistiques pour la caisse</label><select v-model="fundId"><option value="">Toutes</option><option v-for="f in funds" :key="f.id" :value="f.id">{{ f.name }}</option></select></div></div>
  <div class="table-wrap"><table><thead><tr><th>Secteur</th><th>Statut</th><th></th></tr></thead>
    <tbody><tr v-for="s in sectors" :key="s.id"><td>{{ s.name }}</td><td>{{ s.is_active ? 'Actif' : 'Inactif' }}</td>
      <td><button class="btn sm light" @click="show(s)">Statistiques</button> <button v-if="can('funds.write')" class="btn sm light" @click="toggle(s)">{{ s.is_active ? 'Désactiver' : 'Activer' }}</button></td></tr></tbody></table></div>
  <template v-if="stats"><h2>{{ stats.sector.name }} — {{ stats.members }} membre(s)</h2>
    <div class="table-wrap"><table><thead><tr><th>Caisse</th><th class="num">Membres concernés</th><th class="num">Attendu</th><th class="num">Versé</th><th class="num">Reliquat</th><th>Taux</th><th>À jour / Partiel / Impayé</th></tr></thead>
      <tbody><tr v-for="f in stats.funds" :key="f.fund_id"><td>{{ f.name }}</td><td class="num">{{ f.members_total }}</td><td class="num">{{ money(f.expected) }}</td><td class="num">{{ money(f.collected) }}</td><td class="num">{{ money(f.remaining) }}</td><td>{{ f.rate }} %</td><td>{{ f.members_paid }} / {{ f.members_partial }} / {{ f.members_unpaid }}</td></tr>
        <tr v-if="!stats.funds.length"><td colspan="7" class="muted">Aucune caisse concernée.</td></tr></tbody></table></div></template>
</template>
