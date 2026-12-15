<script setup>
import { ref, reactive, onMounted } from 'vue'
import { api } from '../api'
const funds = ref([]); const sectors = ref([]); const members = ref([]); const error = ref('')
const r = reactive({ date_from: '', date_to: '', fund_id: '', sector_id: '', member_id: '', q: '' })
const sInfo = ref(''); let timer = null; let seq = 0
const period = () => new URLSearchParams(Object.entries({ date_from: r.date_from, date_to: r.date_to }).filter(([, v]) => v)).toString()
onMounted(async () => { funds.value = await api.get('/funds'); sectors.value = await api.get('/sectors') })
// Recherche d'un membre (nom, prénom ou numéro) : lit la vraie valeur du champ (clavier mobile, dictée),
// attend la fin de la frappe, ignore les réponses arrivées en retard et dit toujours ce qui se passe.
function onType(v) {
  r.q = v; r.member_id = ''; clearTimeout(timer)
  const q = v.trim()
  if (q.length < 2) { members.value = []; sInfo.value = q.length ? 'Tapez au moins 2 caractères.' : ''; return }
  sInfo.value = 'Recherche…'
  timer = setTimeout(() => search(q), 250)
}
async function search(q) {
  const my = ++seq
  try {
    const res = await api.get('/members?q=' + encodeURIComponent(q))
    if (my !== seq) return
    members.value = res
    if (res.length === 1) r.member_id = res[0].id // un seul résultat : sélectionné d'office
    sInfo.value = res.length ? `${res.length} membre(s) trouvé(s)${res.length > 1 ? ' : choisissez-en un dans la liste.' : '.'}` : 'Aucun membre trouvé.'
  } catch (e) { if (my === seq) { members.value = []; sInfo.value = ''; error.value = 'Recherche impossible : ' + e.message } }
}
const dl = (p) => api.download(p).catch((e) => (error.value = e.message))
const need = (c, m) => { if (!c) { error.value = m; return false } error.value = ''; return true }
</script>
<template>
  <h1>Rapports et exports</h1><div v-if="error" class="error">{{ error }}</div>
  <div class="card"><h2 style="margin-top:0">Période</h2><div class="row"><div><label>Du</label><input type="date" v-model="r.date_from" /></div><div><label>Au</label><input type="date" v-model="r.date_to" /></div></div></div>
  <div class="card"><h2 style="margin-top:0">Rapport général</h2><button class="btn" @click="dl('/reports/general?' + period())">Générer le PDF</button></div>
  <div class="card"><h2 style="margin-top:0">Rapport par caisse / par secteur</h2>
    <div class="row"><div><label>Caisse</label><select v-model="r.fund_id"><option value="">—</option><option v-for="f in funds" :key="f.id" :value="f.id">{{ f.name }}</option></select></div>
      <div><label>Secteur (facultatif)</label><select v-model="r.sector_id"><option value="">—</option><option v-for="s in sectors" :key="s.id" :value="s.id">{{ s.name }}</option></select></div>
      <button class="btn" @click="need(r.fund_id, 'Choisissez une caisse') && dl(r.sector_id ? `/reports/sector/${r.sector_id}?fund_id=${r.fund_id}&${period()}` : `/reports/fund/${r.fund_id}?${period()}`)">Générer le PDF</button></div></div>
  <div class="card"><h2 style="margin-top:0">Relevé individuel</h2>
    <div class="row"><div><label>Rechercher un membre</label><input :value="r.q" @input="onType($event.target.value)" placeholder="Nom, prénom ou numéro" autocomplete="off" /><small>{{ sInfo }}</small></div>
      <div><label>Membre</label><select v-model="r.member_id"><option value="">{{ members.length ? '— choisir dans la liste —' : '—' }}</option><option v-for="m in members" :key="m.id" :value="m.id">{{ m.number }} {{ m.last_name }} {{ m.first_name }}</option></select></div>
      <div><label>Caisse</label><select v-model="r.fund_id"><option value="">—</option><option v-for="f in funds" :key="f.id" :value="f.id">{{ f.name }}</option></select></div>
      <button class="btn" @click="need(r.member_id && r.fund_id, 'Choisissez un membre et une caisse') && dl(`/reports/member/${r.member_id}/fund/${r.fund_id}`)">Générer le PDF</button></div></div>
  <div class="card"><h2 style="margin-top:0">Exports</h2>
    <div class="row"><template v-for="k in ['members', 'payments', 'expenses', 'transfers']" :key="k"><button class="btn light" @click="dl(`/exports/${k}`)">{{ { members: 'Membres', payments: 'Versements', expenses: 'Dépenses', transfers: 'Retraits' }[k] }} CSV</button><button class="btn light" @click="dl(`/exports/${k}?format=xlsx`)">Excel</button></template></div></div>
</template>
