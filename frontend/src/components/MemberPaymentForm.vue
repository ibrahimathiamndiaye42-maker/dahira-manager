<script setup>
import { ref, watch, onMounted, computed } from 'vue'
import { api, money, nowInput, METHODS } from '../api'
// Enregistre un versement au nom d'un membre. Props : fund (caisse imposée, facultatif), memberId (membre imposé, facultatif)
const props = defineProps({ fund: Object, memberId: [Number, String], fundId: [Number, String] })
const emit = defineEmits(['saved'])
const q = ref(''); const results = ref([]); const member = ref(null); const funds = ref([]); const fundId = ref(props.fund?.id || props.fundId || '')
const info = ref(null); const form = ref({ amount: '', paid_at: nowInput(), method: '', reference: '', comment: '' })
const error = ref(''); const ok = ref(''); const last = ref(null); const busy = ref(false); let fundMembers = []

onMounted(async () => {
  if (props.fund) fundMembers = await api.get(`/funds/${props.fund.id}/members`)
  if (props.memberId) pick(await api.get('/members/' + props.memberId))
})
watch(q, async (v) => {
  if (member.value && v === label(member.value)) return
  const t = v.trim().toLowerCase()
  if (t.length < 2) { results.value = []; return }
  if (props.fund) results.value = fundMembers.filter((m) => `${m.last_name} ${m.first_name} ${m.number}`.toLowerCase().includes(t)).slice(0, 8)
  else results.value = (await api.get('/members?is_active=true&q=' + encodeURIComponent(t))).slice(0, 8)
})
const label = (m) => `${m.number} — ${m.last_name} ${m.first_name}`
async function pick(m) {
  member.value = m; q.value = label(m); results.value = []; ok.value = error.value = ''
  if (!props.fund) { funds.value = await api.get(`/members/${m.id}/funds`); if (!fundId.value || !funds.value.some((f) => f.fund_id === Number(fundId.value))) fundId.value = funds.value[0]?.fund_id || '' }
  await refresh()
}
async function refresh() {
  info.value = null
  if (member.value && fundId.value) { try { info.value = await api.get(`/funds/${fundId.value}/members/${member.value.id}/statement`) } catch (e) { error.value = e.message } }
}
watch(fundId, refresh)
function clear() { member.value = null; q.value = ''; info.value = null; funds.value = [] }
const fullAmount = computed(() => info.value?.remaining || 0)
async function save() {
  error.value = ok.value = ''; busy.value = true
  try {
    const r = await api.post('/payments', { fund_id: fundId.value, member_id: member.value.id, ...form.value })
    last.value = r
    ok.value = `Versement de ${money(r.amount)} enregistré pour ${r.member_name}. Reste à verser dans « ${r.fund_name} » : ${money(r.remaining)}.`
    form.value = { amount: '', paid_at: nowInput(), method: form.value.method, reference: '', comment: '' }
    await refresh(); emit('saved', r)
  } catch (e) { error.value = e.message } finally { busy.value = false }
}
const receipt = () => api.download(`/payments/${last.value.id}/receipt`).catch((e) => (error.value = e.message))
</script>
<template>
  <div class="card">
    <h2 style="margin-top:0">Enregistrer le versement d'un membre</h2>
    <div v-if="error" class="error">{{ error }}</div>
    <div v-if="ok" class="success">{{ ok }} <button v-if="last" class="btn sm light" @click="receipt">Reçu PDF</button></div>
    <div class="field" style="position:relative">
      <label>Membre (tapez le nom, le prénom ou le numéro) *</label>
      <input v-model="q" :disabled="!!memberId" placeholder="Ex. Fatou, Sow, DAH-2027-0004" autocomplete="off" @input="member = null" />
      <div v-if="results.length" class="card" style="position:absolute;z-index:5;left:0;right:0;padding:.3rem;margin:0">
        <div v-for="m in results" :key="m.id" class="clickable" style="padding:.4rem .6rem;cursor:pointer" @click="pick(m)"><b>{{ m.last_name }}</b> {{ m.first_name }} <small class="muted">{{ m.number }} · {{ m.sector_name || 'sans secteur' }}</small></div>
      </div>
    </div>
    <template v-if="member">
      <div class="row">
        <div v-if="!fund"><label>Caisse *</label><select v-model="fundId"><option v-for="f in funds" :key="f.fund_id" :value="f.fund_id">{{ f.name }} (reste {{ money(f.remaining) }})</option></select>
          <small v-if="!funds.length" class="muted">Ce membre n'est concerné par aucune caisse.</small></div>
        <div v-if="info"><label>Situation du membre dans cette caisse</label><div class="muted" style="padding:.45rem 0">Attendu {{ money(info.total_expected) }} · versé {{ money(info.total_paid) }} · <b>reste {{ money(info.remaining) }}</b></div></div>
      </div>
      <div class="row">
        <div><label>Montant versé (FCFA) *</label><input type="number" min="1" v-model="form.amount" /><small><a href="#" @click.prevent="form.amount = fullAmount">Solder ({{ money(fullAmount) }})</a></small></div>
        <div><label>Date et heure du versement *</label><input type="datetime-local" v-model="form.paid_at" /></div>
        <div><label>Mode de paiement</label><input v-model="form.method" list="methods" /><datalist id="methods"><option v-for="m in METHODS" :key="m" :value="m" /></datalist></div>
        <div><label>Référence</label><input v-model="form.reference" /></div>
      </div>
      <div class="field"><label>Commentaire</label><input v-model="form.comment" /></div>
      <button class="btn" :disabled="busy || !fundId || !form.amount" @click="save">Enregistrer le versement</button>
      <button v-if="!memberId" class="btn light" style="margin-left:.4rem" @click="clear">Changer de membre</button>
      <p class="muted" style="margin-bottom:0">L'enregistrement note aussi l'utilisateur, la date et l'heure exactes de saisie. Le versement est réparti sur les échéances les plus anciennes.</p>
    </template>
  </div>
</template>
