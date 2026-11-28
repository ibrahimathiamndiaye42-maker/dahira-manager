<script setup>
import { ref, reactive, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, can, date, dateTime, money } from '../api'
import Badge from '../components/Badge.vue'
import Photo from '../components/Photo.vue'
import Signature from '../components/Signature.vue'
import MemberPaymentForm from '../components/MemberPaymentForm.vue'
const id = useRoute().params.id; const router = useRouter()
const m = ref(null); const funds = ref([]); const open = ref(null); const st = ref(null); const error = ref(''); const ok = ref(''); const cards = ref([]); const sectors = ref([])
const pay = ref(false); const edit = ref(false); const form = reactive({}); const del = ref(null); const delForm = reactive({ confirm_number: '', reason: '' })
async function load() { try { m.value = await api.get('/members/' + id); funds.value = await api.get(`/members/${id}/funds`); cards.value = await api.get(`/members/${id}/cards`) } catch (e) { error.value = e.message } }
onMounted(async () => { sectors.value = await api.get('/sectors'); load() })
async function toggle(f) { if (open.value === f.fund_id) { open.value = null; return } open.value = f.fund_id; st.value = await api.get(`/funds/${f.fund_id}/members/${id}/statement`) }
async function photo(e) { try { await api.upload(`/members/${id}/photo`, e.target.files[0]); await load() } catch (x) { error.value = x.message } }
async function signature(e) {
  error.value = ok.value = ''
  try { await api.upload(`/members/${id}/signature`, e.target.files[0]); ok.value = 'Signature enregistrée. La carte a été régénérée.'; await load() } catch (x) { error.value = x.message }
  e.target.value = ''
}
async function removeSignature() {
  error.value = ok.value = ''
  try { await api.del(`/members/${id}/signature`); ok.value = 'Signature retirée. La carte a été régénérée.'; await load() } catch (x) { error.value = x.message }
}
async function setActive(v) { await api.patch('/members/' + id, { is_active: v }); load() }
function startEdit() {
  Object.assign(form, { last_name: m.value.last_name, first_name: m.value.first_name, phone: m.value.phone || '', sex: m.value.sex, sector_id: m.value.sector_id || '', joined_on: m.value.joined_on, notes: m.value.notes || '' })
  edit.value = true
}
async function saveEdit() {
  error.value = ok.value = ''
  try { await api.patch('/members/' + id, { ...form, sector_id: form.sector_id || null }); edit.value = false; ok.value = 'Informations modifiées. La carte a été régénérée.'; await load() } catch (e) { error.value = e.message }
}
async function startDelete() { error.value = ''; try { del.value = await api.get(`/members/${id}/delete-impact`); Object.assign(delForm, { confirm_number: '', reason: '' }) } catch (e) { error.value = e.message } }
async function confirmDelete() {
  try { await api.del('/members/' + id, delForm); router.push('/membres') } catch (e) { error.value = e.message }
}
const dl = (p, method) => api.download(p, method).catch((e) => (error.value = e.message))
const sign = (n) => (n >= 0 ? '+' : '−') + money(Math.abs(n))
</script>
<template>
  <div v-if="error" class="error">{{ error }}</div><div v-if="ok" class="success">{{ ok }}</div>
  <template v-if="m">
    <div class="head"><h1>{{ m.last_name }} {{ m.first_name }}</h1><Badge :status="m.is_active ? 'active' : 'inactive'" /></div>
    <div class="card" style="display:flex;gap:1.2rem;flex-wrap:wrap">
      <Photo :file-id="m.photo_file_id" />
      <div style="flex:1;min-width:220px">
        <p><b>{{ m.number }}</b><br />Secteur : {{ m.sector_name || '— (non renseigné)' }} · {{ m.sex === 'H' ? 'Homme' : 'Femme' }}<br />Téléphone : {{ m.phone || '—' }}<br />Adhésion : {{ date(m.joined_on) }}</p>
        <p v-if="m.notes" class="muted">{{ m.notes }}</p>
        <div style="margin:.2rem 0 .8rem"><label>Signature (imprimée sur la carte)</label><Signature :file-id="m.signature_file_id" /></div>
        <div class="row" style="margin:0">
          <button v-if="can('payments.write') && m.is_active" class="btn" style="background:var(--secondary);color:#1d1a10" @click="pay = true">+ Enregistrer un versement</button>
          <button class="btn" @click="dl(`/members/${id}/card`)">Carte PDF (recto-verso)</button>
          <template v-if="can('members.write')">
            <button class="btn light" @click="startEdit">Modifier les informations</button>
            <button class="btn light" @click="dl(`/members/${id}/card`, 'POST')">Régénérer la carte</button>
            <button class="btn light" @click="setActive(!m.is_active)">{{ m.is_active ? 'Désactiver' : 'Activer' }}</button>
            <label class="btn light" style="margin:0">Remplacer la photo<input type="file" accept="image/png,image/jpeg" hidden @change="photo" /></label>
            <label class="btn light" style="margin:0">{{ m.signature_file_id ? 'Remplacer la signature' : 'Importer la signature' }}<input type="file" accept="image/png,image/jpeg" hidden @change="signature" /></label>
            <button v-if="m.signature_file_id" class="btn light" @click="removeSignature">Retirer la signature</button>
          </template>
          <button v-if="can('members.delete') && !m.is_active" class="btn danger" @click="startDelete">Supprimer définitivement</button>
        </div>
        <small v-if="can('members.delete') && m.is_active" class="muted">Pour supprimer définitivement ce membre, désactivez-le d'abord.</small><br />
        <small class="muted">{{ cards.length }} carte(s) générée(s) — dernière : {{ cards[0] ? dateTime(cards[0].generated_at) : '—' }}</small>
      </div>
    </div>
    <h2>Caisses du membre (séparées)</h2>
    <div class="table-wrap"><table>
      <thead><tr><th>Caisse</th><th class="num">Attendu</th><th class="num">Payé</th><th class="num">Reste</th><th>Réalisation</th></tr></thead>
      <tbody><template v-for="f in funds" :key="f.fund_id">
        <tr class="clickable" @click="toggle(f)"><td><b>{{ f.name }}</b></td><td class="num">{{ money(f.total_expected) }}</td><td class="num">{{ money(f.total_paid) }}</td><td class="num">{{ money(f.remaining) }}</td><td>{{ f.rate }} %</td></tr>
        <tr v-if="open === f.fund_id && st"><td colspan="5" style="background:#fafcfb">
          <p style="margin:.2rem 0 .6rem"><b>Total versé : {{ money(st.total_paid) }}</b> sur {{ money(st.total_expected) }} — <b>reliquat : {{ money(st.remaining) }}</b> ({{ st.rate }} %)</p>
          <h3 style="margin:.4rem 0 .3rem;font-size:.95rem">Historique des versements</h3>
          <table><thead><tr><th>Date et heure</th><th class="num">Montant</th><th>Mode / réf.</th><th class="num">Cumul versé</th><th class="num">Reste à verser</th></tr></thead>
            <tbody><tr v-for="p in st.payments" :key="p.id" :class="{ cancelled: p.status === 'cancelled' }"><td>{{ dateTime(p.paid_at) }}</td><td class="num">{{ money(p.amount) }}</td>
              <td>{{ p.method }} {{ p.reference }}<small v-if="p.status === 'cancelled'" class="muted"> (annulé)</small></td><td class="num">{{ p.cumul != null ? money(p.cumul) : '—' }}</td><td class="num">{{ p.remaining_after != null ? money(p.remaining_after) : '—' }}</td></tr>
              <tr v-if="!st.payments.length"><td colspan="5" class="muted">Aucun versement pour le moment.</td></tr>
              <tr v-else style="font-weight:700"><td>Total</td><td class="num">{{ money(st.total_paid) }}</td><td></td><td class="num">{{ money(st.total_paid) }}</td><td class="num">{{ money(st.remaining) }}</td></tr></tbody></table>
          <h3 style="margin:.9rem 0 .3rem;font-size:.95rem">Détail par échéance</h3>
          <table><thead><tr><th>Échéance</th><th class="num">Attendu</th><th class="num">Payé</th><th class="num">Reste</th><th>Statut</th><th>Versements</th></tr></thead>
            <tbody><tr v-for="r in st.rows" :key="r.installment_id"><td>{{ r.label }}</td><td class="num">{{ money(r.expected) }}</td><td class="num">{{ money(r.paid) }}</td><td class="num">{{ money(r.remaining) }}</td><td><Badge :status="r.status" /></td>
              <td><div v-for="p in r.payments" :key="p.payment_id"><small>{{ dateTime(p.paid_at) }} — {{ money(p.amount) }}</small></div></td></tr></tbody></table>
          <template v-if="st.mode === 'flexible'">
            <p class="muted" style="margin:.7rem 0 .3rem">Cotisation à rythme libre : aucun versement obligatoire chaque période. Repère indicatif :
              <span v-if="st.pace">objectif cumulé à ce jour {{ money(st.pace.target_to_date) }} — vous êtes à {{ sign(st.pace.gap) }}.</span></p>
            <table><thead><tr><th>Période</th><th>Date</th><th class="num">Objectif cumulé</th><th class="num">Versé à cette date</th><th class="num">Écart</th></tr></thead>
              <tbody><tr v-for="r in st.reference" :key="r.date" :style="{ opacity: r.reached ? 1 : .5 }"><td>{{ r.label }}</td><td>{{ date(r.date) }}</td><td class="num">{{ money(r.target) }}</td><td class="num">{{ money(r.paid) }}</td><td class="num">{{ sign(r.gap) }}</td></tr></tbody></table>
          </template>
          <button v-if="can('reports.read')" class="btn sm" style="margin-top:.6rem" @click="dl(`/reports/member/${id}/fund/${f.fund_id}`)">Relevé PDF</button>
        </td></tr></template>
        <tr v-if="!funds.length"><td colspan="5" class="muted">Ce membre n'est concerné par aucune caisse.</td></tr></tbody>
    </table></div>

    <div v-if="pay" class="modal-bg" @click.self="pay = false"><div class="modal" style="max-width:760px">
      <MemberPaymentForm :member-id="id" @saved="load" /><button class="btn light" @click="pay = false; open = null">Fermer</button></div></div>

    <div v-if="edit" class="modal-bg" @click.self="edit = false"><div class="modal">
      <h2>Modifier les informations</h2>
      <div class="form-grid">
        <div class="field"><label>Nom *</label><input v-model="form.last_name" /></div><div class="field"><label>Prénom *</label><input v-model="form.first_name" /></div>
        <div class="field"><label>Téléphone</label><input v-model="form.phone" inputmode="tel" /></div>
        <div class="field"><label>Sexe *</label><select v-model="form.sex"><option value="H">Homme</option><option value="F">Femme</option></select></div>
        <div class="field"><label>Secteur</label><select v-model="form.sector_id"><option value="">— non renseigné —</option><option v-for="s in sectors" :key="s.id" :value="s.id">{{ s.name }}</option></select></div>
        <div class="field"><label>Date d'adhésion</label><input type="date" v-model="form.joined_on" /></div>
      </div>
      <div class="field"><label>Informations complémentaires</label><textarea v-model="form.notes" rows="2"></textarea></div>
      <p class="muted">Le numéro du membre ne change jamais. La carte est régénérée automatiquement (l'ancienne reste dans l'historique).</p>
      <button class="btn" @click="saveEdit">Enregistrer</button> <button class="btn light" @click="edit = false">Annuler</button>
    </div></div>

    <div v-if="del" class="modal-bg" @click.self="del = null"><div class="modal">
      <h2 style="color:var(--bad)">Supprimer définitivement {{ m.number }}</h2>
      <div class="error">Action irréversible. Seront effacés : la fiche, la photo, {{ del.cards }} carte(s), {{ del.funds }} participation(s) à des caisses
        <template v-if="del.payments">, et <b>{{ del.payments }} versement(s)</b> dont {{ del.active_payments }} actif(s) pour un total de <b>{{ money(del.active_payments_total) }}</b> — les totaux des caisses baisseront de ce montant</template>.
        Le numéro ne sera jamais réattribué. Un instantané complet est conservé dans le journal d'audit.</div>
      <div class="field"><label>Pour confirmer, saisissez le numéro : <b>{{ m.number }}</b></label><input v-model="delForm.confirm_number" /></div>
      <div class="field"><label>Motif de la suppression *</label><input v-model="delForm.reason" /></div>
      <button class="btn danger" :disabled="delForm.confirm_number !== m.number || delForm.reason.trim().length < 5" @click="confirmDelete">Supprimer définitivement</button>
      <button class="btn light" @click="del = null">Annuler</button>
    </div></div>
  </template>
</template>
