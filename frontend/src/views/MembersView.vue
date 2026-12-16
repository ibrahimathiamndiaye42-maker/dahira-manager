<script setup>
import { ref, onMounted, reactive } from 'vue'
import { api, can, date } from '../api'
import Badge from '../components/Badge.vue'
const members = ref([]); const sectors = ref([]); const error = ref(''); const ok = ref('')
const f = reactive({ q: '', sector_id: '', sex: '', is_active: '' })
const selected = ref([]); const show = ref(false); const photo = ref(null); const preview = ref(null); const signature = ref(null); const sigPreview = ref(null)
const form = reactive({ last_name: '', first_name: '', phone: '', sex: 'H', sector_id: '', joined_on: new Date().toISOString().slice(0, 10), notes: '' })

async function load() {
  const p = new URLSearchParams(Object.entries(f).filter(([, v]) => v !== ''))
  try { members.value = await api.get('/members?' + p) } catch (e) { error.value = e.message }
}
onMounted(async () => { sectors.value = await api.get('/sectors'); load() })
function pickSig(e) { signature.value = e.target.files[0]; sigPreview.value = signature.value ? URL.createObjectURL(signature.value) : null }
function pick(e) { photo.value = e.target.files[0]; preview.value = photo.value ? URL.createObjectURL(photo.value) : null }
// Recadrage simple : l'image est recadrée au format portrait 3:4 centré avant l'envoi.
async function cropPortrait(file) {
  const img = await createImageBitmap(file); const ratio = 3 / 4
  let w = img.width, h = img.height
  if (w / h > ratio) w = h * ratio; else h = w / ratio
  const c = document.createElement('canvas'); c.width = 600; c.height = 800
  c.getContext('2d').drawImage(img, (img.width - w) / 2, (img.height - h) / 2, w, h, 0, 0, 600, 800)
  return new Promise((r) => c.toBlob((b) => r(new File([b], 'photo.jpg', { type: 'image/jpeg' })), 'image/jpeg', 0.9))
}
async function save() {
  error.value = ''
  try {
    const m = await api.post('/members', { ...form, sector_id: form.sector_id || null })
    if (photo.value) await api.upload(`/members/${m.id}/photo`, await cropPortrait(photo.value))
    let sigErr = ''
    if (signature.value) { try { await api.upload(`/members/${m.id}/signature`, signature.value) } catch (e) { sigErr = ` Signature non enregistrée : ${e.message}` } }
    ok.value = `Membre ${m.number} créé, carte générée.` + (m.auto_funds?.length ? ` Inscrit automatiquement dans : ${m.auto_funds.join(', ')}.` : '') + (m.auto_skipped?.length ? ` ATTENTION, non ajouté (montant de cotisation non défini) dans : ${m.auto_skipped.join(', ')}.` : '') + sigErr; show.value = false; photo.value = preview.value = signature.value = sigPreview.value = null
    Object.assign(form, { last_name: '', first_name: '', phone: '', notes: '' }); load()
  } catch (e) { error.value = e.message }
}
async function batch() { try { await api.download('/members/cards/batch', 'POST', { ids: selected.value }) } catch (e) { error.value = e.message } }
</script>
<template>
  <div class="head"><h1>Membres</h1>
    <div><button v-if="selected.length" class="btn light" @click="batch">Télécharger {{ selected.length }} carte(s)</button>
      <button v-if="can('members.write')" class="btn" style="margin-left:.5rem" @click="show = true">+ Nouveau membre</button></div></div>
  <div v-if="error" class="error">{{ error }}</div><div v-if="ok" class="success">{{ ok }}</div>
  <div class="row">
    <div><label>Recherche (nom, prénom, numéro)</label><input v-model="f.q" @input="load" /></div>
    <div><label>Secteur</label><select v-model="f.sector_id" @change="load"><option value="">Tous</option><option v-for="s in sectors" :key="s.id" :value="s.id">{{ s.name }}</option></select></div>
    <div><label>Catégorie</label><select v-model="f.sex" @change="load"><option value="">Toutes</option><option value="H">Hommes</option><option value="F">Femmes</option></select></div>
    <div><label>Statut</label><select v-model="f.is_active" @change="load"><option value="">Tous</option><option value="true">Actifs</option><option value="false">Inactifs</option></select></div>
  </div>
  <div class="table-wrap"><table>
    <thead><tr><th><input type="checkbox" style="width:auto" title="Tout sélectionner" @change="selected = $event.target.checked ? members.map((m) => m.id) : []" /></th><th>N°</th><th>Nom</th><th>Secteur</th><th>Catégorie</th><th>Adhésion</th><th>Statut</th></tr></thead>
    <tbody><tr v-for="m in members" :key="m.id" class="clickable" @click="$router.push('/membres/' + m.id)">
      <td @click.stop><input type="checkbox" :value="m.id" v-model="selected" style="width:auto" /></td>
      <td>{{ m.number }}</td><td><b>{{ m.last_name }}</b> {{ m.first_name }}</td><td>{{ m.sector_name || '—' }}</td><td>{{ m.sex === 'H' ? 'Homme' : 'Femme' }}</td><td>{{ date(m.joined_on) }}</td>
      <td><Badge :status="m.is_active ? 'active' : 'inactive'" /></td></tr>
      <tr v-if="!members.length"><td colspan="7" class="muted">Aucun membre.</td></tr></tbody>
  </table></div>
  <div v-if="show" class="modal-bg" @click.self="show = false"><div class="modal">
    <h2>Nouveau membre</h2>
    <div class="form-grid">
      <div class="field"><label>Nom *</label><input v-model="form.last_name" /></div><div class="field"><label>Prénom *</label><input v-model="form.first_name" /></div>
      <div class="field"><label>Téléphone</label><input v-model="form.phone" inputmode="tel" /></div>
      <div class="field"><label>Sexe *</label><select v-model="form.sex"><option value="H">Homme</option><option value="F">Femme</option></select></div>
      <div class="field"><label>Secteur</label><select v-model="form.sector_id"><option value="">—</option><option v-for="s in sectors" :key="s.id" :value="s.id">{{ s.name }}</option></select></div>
      <div class="field"><label>Date d'adhésion</label><input type="date" v-model="form.joined_on" /></div>
    </div>
    <div class="field"><label>Photo d'identité (facultative — fichier ou appareil photo)</label><input type="file" accept="image/png,image/jpeg" capture="user" @change="pick" /></div>
    <img v-if="preview" :src="preview" class="photo" style="margin-bottom:.7rem" />
    <div class="field"><label>Signature (facultative — photo d'une signature à l'encre foncée sur papier blanc)</label><input type="file" accept="image/png,image/jpeg" @change="pickSig" /></div>
    <img v-if="sigPreview" :src="sigPreview" class="sigbox" style="margin-bottom:.7rem" />
    <div class="field"><label>Informations complémentaires</label><textarea v-model="form.notes" rows="2"></textarea></div>
    <button class="btn" @click="save">Enregistrer</button> <button class="btn light" @click="show = false">Annuler</button>
  </div></div>
</template>
