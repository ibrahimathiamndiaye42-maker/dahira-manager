<script setup>
import { ref, watch, onMounted, computed } from 'vue'
import { api, money, nowInput, date, METHODS } from '../api'
// Enregistre la contribution d'un secteur (par semaine, par mois…). Props : fund (caisse par secteur imposée, facultatif)
const props = defineProps({ fund: Object })
const emit = defineEmits(['saved'])
const funds = ref([]); const fundId = ref(props.fund?.id || ''); const rows = ref([]); const sectorId = ref('')
const form = ref({ amount: '', paid_at: nowInput(), period_date: '', payer_name: '', method: '', reference: '', comment: '' })
const error = ref(''); const ok = ref(''); const last = ref(null); const busy = ref(false)
onMounted(async () => { if (!props.fund) { funds.value = (await api.get('/funds')).filter((f) => f.scope === 'sectors'); fundId.value = funds.value[0]?.id || '' } })
async function loadRows() { rows.value = fundId.value ? await api.get(`/funds/${fundId.value}/sectors`) : []; if (!rows.value.some((r) => r.sector.id === sectorId.value)) sectorId.value = rows.value[0]?.sector.id || '' }
watch(fundId, loadRows, { immediate: true })
const current = computed(() => rows.value.find((r) => r.sector.id === sectorId.value))
async function save() {
  error.value = ok.value = ''; busy.value = true
  try {
    const r = await api.post('/sector-payments', { fund_id: fundId.value, sector_id: sectorId.value, ...form.value, period_date: form.value.period_date || undefined })
    last.value = r
    ok.value = `Contribution de ${money(r.amount)} enregistrée pour ${r.sector_name}.` + (r.total_expected ? ` Reste à verser : ${money(r.remaining)}.` : '')
    form.value = { amount: '', paid_at: nowInput(), period_date: '', payer_name: '', method: form.value.method, reference: '', comment: '' }
    await loadRows(); emit('saved', r)
  } catch (e) { error.value = e.message } finally { busy.value = false }
}
const receipt = () => api.download(`/sector-payments/${last.value.id}/receipt`).catch((e) => (error.value = e.message))
</script>
<template>
  <div class="card">
    <h2 style="margin-top:0">Enregistrer la contribution d'un secteur</h2>
    <div v-if="!fund && !funds.length" class="muted">Aucune caisse « par secteur » : créez-en une (Caisses &gt; Nouvelle caisse &gt; Collecte « Par secteur »).</div>
    <template v-else>
      <div v-if="error" class="error">{{ error }}</div>
      <div v-if="ok" class="success">{{ ok }} <button v-if="last" class="btn sm light" @click="receipt">Reçu PDF</button></div>
      <div class="row">
        <div v-if="!fund"><label>Caisse *</label><select v-model="fundId"><option v-for="f in funds" :key="f.id" :value="f.id">{{ f.name }}</option></select></div>
        <div><label>Secteur *</label><select v-model="sectorId"><option v-for="r in rows" :key="r.sector.id" :value="r.sector.id">{{ r.sector.name }}{{ r.total_expected ? ' (reste ' + money(r.remaining) + ')' : '' }}</option></select></div>
        <div><label>Période concernée</label><select v-model="form.period_date"><option value="">Automatique (selon la date du versement)</option><option v-for="r in current?.reference || []" :key="r.date" :value="r.date">{{ r.label }}</option></select></div>
      </div>
      <p v-if="current" class="muted" style="margin-top:0">{{ current.sector.name }} : {{ current.total_expected ? `attendu ${money(current.total_expected)} · versé ${money(current.total_paid)} · reste ${money(current.remaining)}` : `contribution libre · versé ${money(current.total_paid)}` }}</p>
      <div class="row">
        <div><label>Montant versé (FCFA) *</label><input type="number" min="1" v-model="form.amount" /></div>
        <div><label>Date et heure du versement *</label><input type="datetime-local" v-model="form.paid_at" /></div>
        <div><label>Remis par (délégué du secteur)</label><input v-model="form.payer_name" /></div>
        <div><label>Mode de paiement</label><input v-model="form.method" list="methods2" /><datalist id="methods2"><option v-for="m in METHODS" :key="m" :value="m" /></datalist></div>
      </div>
      <div class="row"><div><label>Référence</label><input v-model="form.reference" /></div><div><label>Commentaire</label><input v-model="form.comment" /></div></div>
      <button class="btn" :disabled="busy || !sectorId || !form.amount" @click="save">Enregistrer la contribution</button>
    </template>
  </div>
</template>
