<script setup>
import { ref, reactive, onMounted, watch, computed } from 'vue'
import { api, can, money, dateTime, dateTimeSec } from '../api'
import Badge from '../components/Badge.vue'
import MemberPaymentForm from '../components/MemberPaymentForm.vue'
import SectorPaymentForm from '../components/SectorPaymentForm.vue'
const tab = ref('member'); const funds = ref([]); const pays = ref([]); const spays = ref([]); const error = ref(''); const ok = ref('')
const f = reactive({ fund_id: '', date_from: '', date_to: '', q: '' })
async function load() {
  const p = new URLSearchParams(Object.entries(f).filter(([, v]) => v))
  const ps = new URLSearchParams(Object.entries(f).filter(([k, v]) => v && k !== 'q')) // la recherche par nom ne concerne que les membres
  try { pays.value = await api.get('/payments?' + p); spays.value = f.q ? [] : await api.get('/sector-payments?' + ps) } catch (e) { error.value = e.message }
}
onMounted(async () => { funds.value = await api.get('/funds'); load() })
let timer
watch(f, () => { clearTimeout(timer); timer = setTimeout(load, 250) })
const activePays = computed(() => pays.value.filter((p) => p.status === 'active'))
const totalPays = computed(() => activePays.value.reduce((s, p) => s + Number(p.amount), 0))
// quand la recherche ne trouve qu'un seul membre : total versé et relevé PDF par caisse
const byFund = computed(() => {
  if (new Set(pays.value.map((p) => p.member_id)).size !== 1) return []
  const m = {}
  for (const p of activePays.value) { (m[p.fund_id] ||= { fund_id: p.fund_id, fund_name: p.fund_name, total: 0, n: 0 }); m[p.fund_id].total += Number(p.amount); m[p.fund_id].n++ }
  return Object.values(m)
})
const dl = (p) => api.download(p).catch((e) => (error.value = e.message))
function cancel(kind, o) { const reason = prompt("Motif de l'annulation (obligatoire) :"); if (reason) api.post(`/${kind}/${o.id}/cancel`, { reason }).then(() => { ok.value = 'Opération annulée (conservée dans l\'historique).'; load() }).catch((e) => (error.value = e.message)) }
function remove(path, what) { const reason = prompt(`SUPPRESSION DÉFINITIVE de ${what}.\nMotif obligatoire :`); if (reason) api.del(path, { reason }).then(load).catch((e) => (error.value = e.message)) }
</script>
<template>
  <h1>Versements</h1>
  <div v-if="error" class="error">{{ error }}</div><div v-if="ok" class="success">{{ ok }}</div>
  <div class="tabs"><button :class="{ on: tab === 'member' }" @click="tab = 'member'">Versement d'un membre</button><button :class="{ on: tab === 'sector' }" @click="tab = 'sector'">Contribution d'un secteur</button><button :class="{ on: tab === 'history' }" @click="tab = 'history'">Historique détaillé</button></div>
  <MemberPaymentForm v-if="tab === 'member' && can('payments.write')" @saved="load" />
  <SectorPaymentForm v-if="tab === 'sector' && can('payments.write')" @saved="load" />
  <template v-if="tab === 'history'">
    <div class="row"><div><label>Caisse</label><select v-model="f.fund_id"><option value="">Toutes</option><option v-for="x in funds" :key="x.id" :value="x.id">{{ x.name }}</option></select></div>
      <div><label>Du</label><input type="date" v-model="f.date_from" /></div><div><label>Au</label><input type="date" v-model="f.date_to" /></div>
      <div style="flex:2;min-width:220px"><label>Rechercher un membre (nom, prénom ou numéro)</label><input v-model="f.q" placeholder="Ex. Diop, Awa, DAH-2027-0004" /></div></div>
    <div v-if="byFund.length" class="card"><h2 style="margin-top:0">{{ pays[0].member_number }} {{ pays[0].member_name }} — total versé</h2>
      <div v-for="x in byFund" :key="x.fund_id" style="display:flex;justify-content:space-between;gap:.6rem;flex-wrap:wrap;align-items:center;padding:.4rem 0;border-top:1px solid var(--line)">
        <span>{{ x.fund_name }} : <b>{{ money(x.total) }}</b> ({{ x.n }} versement{{ x.n > 1 ? 's' : '' }})</span>
        <button v-if="can('reports.read')" class="btn sm light" @click="dl(`/reports/member/${pays[0].member_id}/fund/${x.fund_id}`)">Relevé PDF (avec reliquat)</button></div></div>
    <h2>Versements des membres</h2>
    <div class="table-wrap"><table><thead><tr><th>Date et heure du versement</th><th>Membre</th><th>Caisse</th><th class="num">Montant</th><th>Mode / réf.</th><th>Enregistré par</th><th>Statut</th><th></th></tr></thead>
      <tbody><tr v-for="p in pays" :key="p.id" :class="{ cancelled: p.status === 'cancelled' }"><td>{{ dateTime(p.paid_at) }}</td><td>{{ p.member_number }} {{ p.member_name }}</td><td>{{ p.fund_name }}</td><td class="num">{{ money(p.amount) }}</td>
        <td>{{ p.method }} {{ p.reference }}</td><td>{{ p.created_by_name }}<br /><small class="muted">{{ dateTimeSec(p.created_at) }}</small></td><td><Badge :status="p.status" /></td>
        <td><button class="btn sm light" @click="dl(`/payments/${p.id}/receipt`)">Reçu</button>
          <button v-if="p.status === 'active' && can('payments.cancel')" class="btn sm danger" style="margin-left:.3rem" @click="cancel('payments', p)">Annuler</button>
          <button v-if="can('records.delete')" class="btn sm light" style="margin-left:.3rem" @click="remove('/payments/' + p.id, 'ce versement de ' + money(p.amount))">Supprimer</button></td></tr>
        <tr v-if="!pays.length"><td colspan="8" class="muted">Aucun versement.</td></tr>
        <tr v-else style="font-weight:700"><td colspan="3">Total des versements valides affichés ({{ activePays.length }})</td><td class="num">{{ money(totalPays) }}</td><td colspan="4"></td></tr></tbody></table></div>
    <h2 v-if="!f.q">Contributions des secteurs</h2>
    <div v-if="!f.q" class="table-wrap"><table><thead><tr><th>Date et heure du versement</th><th>Secteur</th><th>Caisse</th><th class="num">Montant</th><th>Remis par</th><th>Enregistré par</th><th>Statut</th><th></th></tr></thead>
      <tbody><tr v-for="p in spays" :key="p.id" :class="{ cancelled: p.status === 'cancelled' }"><td>{{ dateTime(p.paid_at) }}</td><td>{{ p.sector_name }}</td><td>{{ p.fund_name }}</td><td class="num">{{ money(p.amount) }}</td>
        <td>{{ p.payer_name }}</td><td>{{ p.created_by_name }}<br /><small class="muted">{{ dateTimeSec(p.created_at) }}</small></td><td><Badge :status="p.status" /></td>
        <td><button class="btn sm light" @click="dl(`/sector-payments/${p.id}/receipt`)">Reçu</button>
          <button v-if="p.status === 'active' && can('payments.cancel')" class="btn sm danger" style="margin-left:.3rem" @click="cancel('sector-payments', p)">Annuler</button>
          <button v-if="can('records.delete')" class="btn sm light" style="margin-left:.3rem" @click="remove('/sector-payments/' + p.id, 'cette contribution de ' + money(p.amount))">Supprimer</button></td></tr>
        <tr v-if="!spays.length"><td colspan="8" class="muted">Aucune contribution de secteur.</td></tr></tbody></table></div>
  </template>
</template>
