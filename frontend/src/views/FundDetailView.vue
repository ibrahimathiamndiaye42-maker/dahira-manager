<script setup>
import { ref, reactive, onMounted, computed } from 'vue'
import { useRoute } from 'vue-router'
import { api, can, money, date, dateTime, dateTimeSec, FREQ, MODE } from '../api'
import Badge from '../components/Badge.vue'
import MemberPaymentForm from '../components/MemberPaymentForm.vue'
import SectorPaymentForm from '../components/SectorPaymentForm.vue'
const id = Number(useRoute().params.id)
const fund = ref(null); const members = ref([]); const payments = ref([]); const expenses = ref([]); const transfers = ref([]); const tab = ref('members'); const spays = ref([]); const sectorRows = ref([]); const openSec = ref(null)
const error = ref(''); const ok = ref(''); const filters = reactive({ status: '', sex: '' })
const pay = reactive({ member_id: '', amount: '', method: '', reference: '', comment: '' })
const exp = reactive({ amount: '', reason: '', responsible: '', sector_id: '' }); const tr = reactive({ amount: '', beneficiary: '', reason: '' }); const jus = reactive({ tid: null, kind: 'expense', amount: '', reason: '' })
const hidden = computed(() => fund.value?.stats.flows_hidden)
async function patchAuto(body, msg) {
  error.value = ok.value = ''
  try { const r = await api.patch('/funds/' + id, body); ok.value = msg(r); await load() } catch (e) { error.value = e.message }
}
const setAuto = (on) => patchAuto({ auto_enroll: on }, (r) => on ? `Ajout automatique réactivé : ${r.auto_added} membre(s) ajouté(s) à la caisse.` : 'Ajout automatique désactivé pour cette caisse.')
const syncNow = () => patchAuto({ sync_members: true }, (r) => r.auto_added ? `${r.auto_added} membre(s) manquant(s) ajouté(s) à la caisse, avec leurs cotisations.` : 'Aucun membre manquant : tous les membres concernés sont déjà dans la caisse.')
const secFilter = ref('') // filtre « secteur » des onglets Contributions et Dépenses (caisses par secteur)
const spaysShown = computed(() => (secFilter.value ? spays.value.filter((p) => p.sector_id === Number(secFilter.value)) : spays.value))
const spaysTotal = computed(() => spaysShown.value.filter((p) => p.status === 'active').reduce((s, p) => s + Number(p.amount), 0))
const expensesShown = computed(() => (secFilter.value ? expenses.value.filter((e) => e.sector_id === Number(secFilter.value)) : expenses.value))
const expensesTotal = computed(() => expensesShown.value.filter((e) => e.status === 'active').reduce((s, e) => s + Number(e.amount), 0))
async function load() {
  try {
    fund.value = await api.get('/funds/' + id)
    const p = new URLSearchParams(Object.entries(filters).filter(([, v]) => v))
    if (fund.value.scope === 'sectors') {
      if (tab.value === 'members') tab.value = 'sectors'
      sectorRows.value = await api.get(`/funds/${id}/sectors`)
      spays.value = await api.get('/sector-payments?fund_id=' + id)
    } else {
      members.value = await api.get(`/funds/${id}/members?` + p)
      payments.value = await api.get('/payments?fund_id=' + id)
    }
    if (!hidden.value) { expenses.value = await api.get('/expenses?fund_id=' + id); transfers.value = await api.get('/transfers?fund_id=' + id) }
  } catch (e) { error.value = e.message }
}
onMounted(load)
async function act(fn, msg) { error.value = ok.value = ''; try { await fn(); ok.value = msg; await load() } catch (e) { error.value = e.message } }
const addPay = () => act(() => api.post('/payments', { fund_id: id, ...pay }).then(() => Object.assign(pay, { amount: '', reference: '', comment: '' })), 'Versement enregistré.')
const addExp = () => act(() => api.post('/expenses', { fund_id: id, ...exp }).then(() => Object.assign(exp, { amount: '', reason: '' })), 'Dépense enregistrée.')
const addTr = () => act(() => api.post('/transfers', { fund_id: id, ...tr }).then(() => Object.assign(tr, { amount: '', beneficiary: '', reason: '' })), 'Retrait enregistré.')
const justify = () => act(() => api.post(`/transfers/${jus.tid}/justifications`, { kind: jus.kind, amount: jus.amount, reason: jus.reason }).then(() => (jus.tid = null)), 'Justification enregistrée.')
function cancel(kind, o) { const reason = prompt('Motif de l\'annulation (obligatoire) :'); if (reason) act(() => api.post(`/${kind}/${o.id}/cancel`, { reason }), 'Opération annulée (conservée dans l\'historique).') }
function remove(path, what) {
  const reason = prompt(`SUPPRESSION DÉFINITIVE de ${what}.\nCette action est irréversible (un instantané reste dans le journal d'audit).\nMotif obligatoire :`)
  if (reason) act(() => api.del(path, { reason }), 'Élément supprimé définitivement.')
}
async function setTotal(m) {
  const v = prompt(`Total attendu pour ${m.last_name} ${m.first_name} (FCFA) :`, m.total_expected)
  if (v) act(() => api.patch(`/funds/${id}/members/${m.id}`, { total_amount: v }), 'Total attendu modifié.')
}
async function upload(e, x) { act(() => api.upload(`/expenses/${x.id}/receipt`, e.target.files[0]), 'Justificatif enregistré.') }
const showFile = async (fid) => { window.open(await api.blobUrl('/files/' + fid), '_blank') }
const cfg = ref(null)
function openCfg() { const f = fund.value; cfg.value = { mode: f.mode, frequency: f.frequency, start_date: f.start_date, end_date: f.end_date || '', installment_amount: f.installment_amount || '', total_per_member: f.total_per_member || '' } }
function saveCfg() {
  const b = { ...cfg.value, end_date: cfg.value.end_date || null, installment_amount: cfg.value.installment_amount || null, total_per_member: cfg.value.total_per_member || null }
  act(() => api.patch('/funds/' + id, b).then(() => (cfg.value = null)), 'Configuration modifiée, échéances régénérées.')
}
async function setSectorTotal(r) {
  const v = prompt(`Total attendu pour ${r.sector.name} (FCFA) :`, r.total_expected)
  if (v) act(() => api.patch(`/funds/${id}/sectors/${r.sector.id}`, { total_amount: v }), 'Total attendu modifié.')
}
const sign = (n) => (n >= 0 ? '+' : '−') + money(Math.abs(n))
const dl = (p) => api.download(p).catch((e) => (error.value = e.message))
const memberName = (mid) => members.value.find((m) => m.id === mid)
</script>
<template>
  <div v-if="error" class="error">{{ error }}</div><div v-if="ok" class="success">{{ ok }}</div>
  <template v-if="fund">
    <div class="head"><h1>{{ fund.name }}</h1><div><button v-if="can('funds.write')" class="btn light" @click="openCfg">Modifier la configuration</button> <button v-if="can('reports.read')" class="btn light" @click="dl('/reports/fund/' + id)">Rapport PDF</button></div></div>
    <p class="muted"><b>{{ MODE[fund.mode] }}</b> — {{ FREQ[fund.frequency] }} · {{ { mixed: 'Caisse commune', men: 'Hommes', women: 'Femmes' }[fund.gender_scope] }} {{ fund.description ? '· ' + fund.description : '' }}</p>
    <p v-if="fund.scope !== 'sectors' && can('funds.write')" class="muted">
      <template v-if="fund.auto_enroll">✅ Tout nouveau membre concerné est ajouté automatiquement à cette caisse, avec les mêmes cotisations, tant que la date de fin n'est pas dépassée.
        <button class="btn sm light" @click="syncNow">Ajouter maintenant les membres manquants</button> <button class="btn sm light" @click="setAuto(false)">Désactiver</button></template>
      <template v-else>L'ajout automatique des nouveaux membres est désactivé pour cette caisse. <button class="btn sm" @click="setAuto(true)">Réactiver</button></template></p>
    <p v-if="fund.scope === 'sectors'" class="muted">Caisse alimentée par les contributions de chaque secteur (par {{ { weekly: 'semaine', monthly: 'mois', daily: 'jour', every2days: '2 jours', yearly: 'année' }[fund.frequency] || 'période' }}), sans obligation de verser à chaque période.</p>
    <p v-else-if="fund.mode === 'flexible'" class="muted">Rythme libre : chaque membre a un total attendu et verse quand il peut, sans obligation de payer chaque période.</p>
    <div class="stats">
      <div class="stat"><small>{{ fund.scope === 'sectors' ? 'Secteurs concernés' : 'Membres concernés' }}</small><b>{{ fund.stats.members_total }}</b></div><div class="stat"><small>Attendu</small><b>{{ money(fund.stats.expected) }}</b></div>
      <div class="stat"><small>Encaissé</small><b>{{ money(fund.stats.collected) }}</b></div><div class="stat"><small>Reste à collecter</small><b>{{ money(fund.stats.remaining) }}</b></div>
      <div class="stat"><small>Soldés / partiels / impayés</small><b>{{ fund.stats.members_paid }} / {{ fund.stats.members_partial }} / {{ fund.stats.members_unpaid }}</b></div>
    </div>
    <div v-if="!hidden" class="stats">
      <div class="stat"><small>Dépenses directes</small><b>{{ money(fund.stats.expenses_direct) }}</b></div><div class="stat"><small>Transferts</small><b>{{ money(fund.stats.transfers) }}</b></div>
      <div class="stat"><small>Dépensé sur fonds confiés</small><b>{{ money(fund.stats.expenses_from_transfers) }}</b></div><div class="stat"><small>Fonds non justifiés</small><b>{{ money(fund.stats.unjustified) }}</b></div>
      <div class="stat"><small>Solde disponible</small><b>{{ money(fund.stats.available) }}</b></div>
    </div>
    <p v-else class="muted">Les dépenses et retraits de cette caisse commune sont gérés par l'administrateur.</p>
    <div class="tabs"><button v-for="t in [...(fund.scope === 'sectors' ? [['sectors', 'Secteurs'], ['pay', 'Contributions des secteurs']] : [['members', 'Membres et échéances'], ['pay', 'Versements']]), ...(hidden ? [] : [['exp', 'Dépenses'], ['tr', 'Retraits / fonds confiés']])]" :key="t[0]" :class="{ on: tab === t[0] }" @click="tab = t[0]">{{ t[1] }}</button></div>

    <template v-if="tab === 'sectors' && fund.scope === 'sectors'">
      <div class="table-wrap"><table><thead><tr><th>Secteur</th><th class="num">Attendu</th><th class="num">Versé</th><th class="num">Reste</th><th v-if="!hidden" class="num">Dépenses</th><th v-if="!hidden" class="num">Solde</th><th>Statut</th><th>Réalisation</th><th></th></tr></thead>
        <tbody><template v-for="r in sectorRows" :key="r.sector.id">
          <tr class="clickable" @click="openSec = openSec === r.sector.id ? null : r.sector.id"><td><b>{{ r.sector.name }}</b></td><td class="num">{{ r.total_expected ? money(r.total_expected) : '—' }}</td><td class="num">{{ money(r.total_paid) }}</td><td class="num">{{ r.total_expected ? money(r.remaining) : '—' }}</td><td v-if="!hidden" class="num">{{ money(r.expenses_total) }}</td><td v-if="!hidden" class="num">{{ money(r.balance) }}</td><td><Badge :status="r.status" /></td><td>{{ r.total_expected ? r.rate + ' %' : '' }}</td>
            <td @click.stop><button v-if="can('funds.write')" class="btn sm light" @click="setSectorTotal(r)">Modifier le total</button></td></tr>
          <tr v-if="openSec === r.sector.id"><td :colspan="hidden ? 7 : 9" style="background:#fafcfb">
            <p style="margin:.2rem 0 .6rem"><b>{{ r.sector.name }}</b> — versé : <b>{{ money(r.total_paid) }}</b><template v-if="r.total_expected"> sur {{ money(r.total_expected) }} (reliquat : <b>{{ money(r.remaining) }}</b>)</template>
              <template v-if="!hidden"> · dépenses du secteur : <b>{{ money(r.expenses_total) }}</b> · solde : <b>{{ money(r.balance) }}</b></template></p>
            <h3 style="margin:.4rem 0 .3rem;font-size:.95rem">Historique période par période</h3>
            <table><thead><tr><th>Période</th><th class="num">Objectif cumulé</th><th class="num">Versé dans la période</th><th class="num">Cumul versé</th><th class="num">Écart</th></tr></thead>
              <tbody><tr v-for="x in r.reference" :key="x.date" :style="{ opacity: x.reached ? 1 : .5 }"><td>{{ x.label }}</td><td class="num">{{ r.total_expected ? money(x.target) : '—' }}</td><td class="num">{{ money(x.paid_period) }}</td><td class="num">{{ money(x.paid) }}</td><td class="num">{{ r.total_expected ? sign(x.gap) : '' }}</td></tr></tbody></table>
            <h3 style="margin:.9rem 0 .3rem;font-size:.95rem">Contributions du secteur (date et heure)</h3>
            <table><thead><tr><th>Date et heure</th><th>Période</th><th class="num">Montant</th><th class="num">Cumul versé</th><th class="num">Reste à verser</th><th>Remis par</th><th>Statut</th></tr></thead>
              <tbody><tr v-for="p in r.payments" :key="p.id" :class="{ cancelled: p.status === 'cancelled' }"><td>{{ dateTime(p.paid_at) }}</td><td>{{ p.period_label }}</td><td class="num">{{ money(p.amount) }}</td><td class="num">{{ p.cumul != null ? money(p.cumul) : '—' }}</td><td class="num">{{ p.remaining_after != null ? money(p.remaining_after) : '—' }}</td><td>{{ p.payer_name }}</td><td><Badge :status="p.status" /></td></tr>
                <tr v-if="!r.payments.length"><td colspan="7" class="muted">Aucune contribution.</td></tr></tbody></table>
            <template v-if="!hidden">
              <h3 style="margin:.9rem 0 .3rem;font-size:.95rem">Dépenses faites pour ce secteur</h3>
              <table><thead><tr><th>Date</th><th>Motif</th><th>Responsable</th><th class="num">Montant</th><th>Statut</th></tr></thead>
                <tbody><tr v-for="e in r.expenses" :key="e.id" :class="{ cancelled: e.status === 'cancelled' }"><td>{{ dateTime(e.spent_at) }}</td><td>{{ e.reason }}</td><td>{{ e.responsible }}</td><td class="num">{{ money(e.amount) }}</td><td><Badge :status="e.status" /></td></tr>
                  <tr v-if="!r.expenses.length"><td colspan="5" class="muted">Aucune dépense rattachée à ce secteur.</td></tr></tbody></table>
            </template>
            <button v-if="can('reports.read')" class="btn sm" style="margin-top:.6rem" @click="dl(`/reports/sector/${r.sector.id}?fund_id=${id}`)">Relevé PDF du secteur</button></td></tr></template>
          <tr v-if="!sectorRows.length"><td :colspan="hidden ? 7 : 9" class="muted">Aucun secteur concerné.</td></tr></tbody></table></div>
    </template>

    <template v-if="tab === 'members' && fund.scope !== 'sectors'">
      <div class="row"><div><label>Statut</label><select v-model="filters.status" @change="load"><option value="">Tous</option><option value="paid">Payé</option><option value="partial">Partiel</option><option value="unpaid">Impayé</option><option value="pending">En attente</option></select></div>
        <div><label>Catégorie</label><select v-model="filters.sex" @change="load"><option value="">Toutes</option><option value="H">Hommes</option><option value="F">Femmes</option></select></div></div>
      <div class="table-wrap"><table><thead><tr><th>Membre</th><th>Secteur</th><th class="num">Attendu</th><th class="num">Payé</th><th class="num">Reste</th><th>Statut</th><th v-if="fund.mode === 'flexible' && can('funds.write')"></th></tr></thead>
        <tbody><tr v-for="m in members" :key="m.id" class="clickable" @click="$router.push('/membres/' + m.id)"><td><b>{{ m.last_name }}</b> {{ m.first_name }}<br /><small class="muted">{{ m.number }}</small></td><td>{{ m.sector_name }}</td>
          <td class="num">{{ money(m.total_expected) }}</td><td class="num">{{ money(m.total_paid) }}</td><td class="num">{{ money(m.remaining) }}</td><td><Badge :status="m.status" /></td>
          <td v-if="fund.mode === 'flexible' && can('funds.write')" @click.stop><button class="btn sm light" @click="setTotal(m)">Modifier le total</button></td></tr></tbody></table></div>
    </template>

    <template v-if="tab === 'pay' && fund.scope === 'sectors'">
      <SectorPaymentForm v-if="can('payments.write')" :fund="fund" @saved="load" />
      <div class="row"><div><label>Filtrer par secteur</label><select v-model="secFilter"><option value="">Tous les secteurs</option><option v-for="r in sectorRows" :key="r.sector.id" :value="r.sector.id">{{ r.sector.name }}</option></select></div></div>
      <div class="table-wrap"><table><thead><tr><th>Date et heure du versement</th><th>Secteur</th><th>Période</th><th class="num">Montant</th><th>Remis par</th><th>Enregistré par</th><th>Statut</th><th></th></tr></thead>
        <tbody><tr v-for="p in spaysShown" :key="p.id" :class="{ cancelled: p.status === 'cancelled' }"><td>{{ dateTime(p.paid_at) }}</td><td>{{ p.sector_name }}</td><td>{{ date(p.period_date) }}</td><td class="num">{{ money(p.amount) }}</td><td>{{ p.payer_name }}</td>
          <td>{{ p.created_by_name }}<br /><small class="muted">{{ dateTimeSec(p.created_at) }}</small></td>
          <td><Badge :status="p.status" /><div v-if="p.cancel_reason"><small>{{ p.cancel_reason }}</small></div></td>
          <td><button class="btn sm light" @click="dl(`/sector-payments/${p.id}/receipt`)">Reçu</button>
            <button v-if="p.status === 'active' && can('payments.cancel')" class="btn sm danger" style="margin-left:.3rem" @click="cancel('sector-payments', p)">Annuler</button>
            <button v-if="can('records.delete')" class="btn sm light" style="margin-left:.3rem" @click="remove('/sector-payments/' + p.id, 'cette contribution de ' + money(p.amount))">Supprimer</button></td></tr>
          <tr v-if="!spaysShown.length"><td colspan="8" class="muted">Aucune contribution enregistrée.</td></tr>
          <tr v-else style="font-weight:700"><td colspan="3">Total des contributions valides affichées</td><td class="num">{{ money(spaysTotal) }}</td><td colspan="4"></td></tr></tbody></table></div>
    </template>

    <template v-if="tab === 'pay' && fund.scope !== 'sectors'">
      <MemberPaymentForm v-if="can('payments.write')" :fund="fund" @saved="load" />
      <div class="table-wrap"><table><thead><tr><th>Date et heure du versement</th><th>Membre</th><th class="num">Montant</th><th>Mode</th><th>Enregistré par</th><th>Statut</th><th></th></tr></thead>
        <tbody><tr v-for="p in payments" :key="p.id" :class="{ cancelled: p.status === 'cancelled' }"><td>{{ dateTime(p.paid_at) }}</td><td>{{ p.member_number }} {{ p.member_name }}</td><td class="num">{{ money(p.amount) }}</td><td>{{ p.method }} {{ p.reference }}</td>
          <td>{{ p.created_by_name }}<br /><small class="muted">{{ dateTimeSec(p.created_at) }}</small></td>
          <td><Badge :status="p.status" /><div v-if="p.cancel_reason"><small>{{ p.cancel_reason }}</small></div></td>
          <td><button class="btn sm light" @click="dl(`/payments/${p.id}/receipt`)">Reçu</button>
            <button v-if="p.status === 'active' && can('payments.cancel')" class="btn sm danger" style="margin-left:.3rem" @click="cancel('payments', p)">Annuler</button>
            <button v-if="can('records.delete')" class="btn sm light" style="margin-left:.3rem" @click="remove('/payments/' + p.id, 'ce versement de ' + money(p.amount))">Supprimer</button></td></tr></tbody></table></div>
    </template>

    <template v-if="tab === 'exp' && !hidden">
      <div v-if="can('expenses.write')" class="card"><h2 style="margin-top:0">Nouvelle dépense définitive</h2>
        <div class="row"><div><label>Montant *</label><input type="number" min="1" v-model="exp.amount" /></div><div><label>Motif *</label><input v-model="exp.reason" /></div><div><label>Responsable</label><input v-model="exp.responsible" /></div>
          <div v-if="fund.scope === 'sectors'"><label>Secteur concerné (facultatif)</label><select v-model="exp.sector_id"><option value="">Caisse (général)</option><option v-for="r in sectorRows" :key="r.sector.id" :value="r.sector.id">{{ r.sector.name }}</option></select></div>
          <button class="btn" @click="addExp">Enregistrer</button></div></div>
      <div v-if="fund.scope === 'sectors'" class="row"><div><label>Filtrer par secteur</label><select v-model="secFilter"><option value="">Tous les secteurs</option><option v-for="r in sectorRows" :key="r.sector.id" :value="r.sector.id">{{ r.sector.name }}</option></select></div></div>
      <div class="table-wrap"><table><thead><tr><th>Date</th><th v-if="fund.scope === 'sectors'">Secteur</th><th>Motif</th><th>Responsable</th><th class="num">Montant</th><th>Justificatif</th><th>Statut</th><th></th></tr></thead>
        <tbody><tr v-for="e in expensesShown" :key="e.id" :class="{ cancelled: e.status === 'cancelled' }"><td>{{ dateTime(e.spent_at) }}</td><td v-if="fund.scope === 'sectors'">{{ e.sector_name || 'Général' }}</td><td>{{ e.reason }}</td><td>{{ e.responsible }}</td><td class="num">{{ money(e.amount) }}</td>
          <td><template v-if="e.receipt_file_id"><button class="btn sm light" @click="showFile(e.receipt_file_id)">Voir</button> <button v-if="can('records.delete')" class="btn sm light" @click="remove(`/expenses/${e.id}/receipt`, 'ce justificatif')">✕</button></template>
            <label v-else-if="can('expenses.write')" class="btn sm light" style="margin:0">Ajouter<input type="file" accept="image/png,image/jpeg,application/pdf" hidden @change="upload($event, e)" /></label></td>
          <td><Badge :status="e.status" /></td>
          <td><button v-if="e.status === 'active' && can('expenses.write')" class="btn sm danger" @click="cancel('expenses', e)">Annuler</button>
            <button v-if="can('records.delete')" class="btn sm light" style="margin-left:.3rem" @click="remove('/expenses/' + e.id, 'cette dépense de ' + money(e.amount))">Supprimer</button></td></tr>
          <tr v-if="expensesShown.length" style="font-weight:700"><td :colspan="fund.scope === 'sectors' ? 4 : 3">Total des dépenses valides affichées</td><td class="num">{{ money(expensesTotal) }}</td><td colspan="3"></td></tr></tbody></table></div>
    </template>

    <template v-if="tab === 'tr' && !hidden">
      <div v-if="can('transfers.write')" class="card"><h2 style="margin-top:0">Nouveau retrait / transfert de fonds</h2>
        <div class="row"><div><label>Montant *</label><input type="number" min="1" v-model="tr.amount" /></div><div><label>Bénéficiaire *</label><input v-model="tr.beneficiary" /></div><div><label>Motif *</label><input v-model="tr.reason" /></div><button class="btn" @click="addTr">Enregistrer</button></div>
        <small class="muted">Un retrait n'est pas une dépense définitive : justifiez ensuite les dépenses réalisées et les fonds rendus.</small></div>
      <div class="table-wrap"><table><thead><tr><th>Date</th><th>Bénéficiaire / motif</th><th class="num">Retiré</th><th class="num">Dépensé</th><th class="num">Rendu</th><th class="num">Reste</th><th>État</th><th></th></tr></thead>
        <tbody><tr v-for="t in transfers" :key="t.id" :class="{ cancelled: t.status === 'cancelled' }"><td>{{ dateTime(t.transferred_at) }}</td><td><b>{{ t.beneficiary }}</b><br /><small>{{ t.reason }}</small>
            <div v-for="j in t.justifications" :key="j.id"><small class="muted">{{ j.kind === 'expense' ? 'Dépense' : 'Rendu' }} {{ money(j.amount) }} {{ j.reason || '' }}
              <a v-if="can('records.delete')" href="#" title="Supprimer cette justification" @click.prevent="remove(`/transfers/${t.id}/justifications/${j.id}`, 'cette justification')">✕</a></small></div></td>
          <td class="num">{{ money(t.amount) }}</td><td class="num">{{ money(t.spent) }}</td><td class="num">{{ money(t.returned) }}</td><td class="num">{{ money(t.remaining) }}</td><td><Badge :status="t.state === 'partial' ? 'partial' : t.state" /></td>
          <td><template v-if="t.status === 'active' && can('transfers.write')"><button v-if="t.remaining > 0" class="btn sm light" @click="jus.tid = t.id">Justifier</button> <button v-if="!t.justifications.length" class="btn sm danger" @click="cancel('transfers', t)">Annuler</button></template>
            <button v-if="can('records.delete')" class="btn sm light" style="margin-left:.3rem" @click="remove('/transfers/' + t.id, 'ce retrait de ' + money(t.amount))">Supprimer</button></td></tr></tbody></table></div>
      <div v-if="jus.tid" class="modal-bg" @click.self="jus.tid = null"><div class="modal"><h2>Justifier le retrait</h2>
        <div class="field"><label>Type</label><select v-model="jus.kind"><option value="expense">Dépense réalisée</option><option value="return">Fonds rendus à la caisse</option></select></div>
        <div class="field"><label>Montant *</label><input type="number" min="1" v-model="jus.amount" /></div><div class="field"><label>Détail</label><input v-model="jus.reason" /></div>
        <button class="btn" @click="justify">Enregistrer</button> <button class="btn light" @click="jus.tid = null">Annuler</button></div></div>
    </template>
    <div v-if="cfg" class="modal-bg" @click.self="cfg = null"><div class="modal"><h2>Configuration de la caisse</h2>
      <p class="muted">Modifiable seulement tant qu'aucun versement n'a été enregistré : les échéances sont alors régénérées.</p>
      <div class="form-grid">
        <div class="field"><label>Mode</label><select v-model="cfg.mode"><option value="scheduled">Échéances fixes</option><option value="flexible">Rythme libre</option></select></div>
        <div class="field"><label>Fréquence / période de référence</label><select v-model="cfg.frequency"><option v-for="(l, k) in FREQ" :key="k" :value="k">{{ l }}</option></select></div>
        <div class="field"><label>Début</label><input type="date" v-model="cfg.start_date" /></div><div class="field"><label>Fin</label><input type="date" v-model="cfg.end_date" /></div>
        <div class="field"><label>Montant par période</label><input type="number" v-model="cfg.installment_amount" /></div><div class="field"><label>ou total par membre</label><input type="number" v-model="cfg.total_per_member" /></div>
      </div>
      <button class="btn" @click="saveCfg">Enregistrer</button> <button class="btn light" @click="cfg = null">Annuler</button></div></div>
  </template>
</template>
