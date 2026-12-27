let info, ses, roster = [], tab = 'check', live = false, picURL, moreSid
const SEEN = { seat_ok: ['กล้องเห็นตรงที่นั่ง', 'present'], seat_maybe: ['กล้องเห็นคนคล้ายกันตรงที่นั่ง', 'late'], elsewhere: ['กล้องเห็น แต่คนละที่นั่ง', 'bad'], not_seen: ['กล้องยังหาไม่เจอ', 'late'] }
const HOW = { camera: 'กล้อง', self: 'เช็คเอง', manual: 'ครูเช็ค' }

function signedOut() { stopLive(); $('#app').hidden = true; $('#login').hidden = false }
async function boot() {
  info = await api('/api/info')
  $('#sample').hidden = !info.demo_class
  $('#lt').textContent = info.needs_setup ? 'ตั้งรหัสผ่านอาจารย์' : 'เข้าสู่ระบบ'
  $('#lh').hidden = !info.demo; $('#lh').textContent = 'โหมดทดลอง รหัสผ่านคือ demo1234'
  try { await enter() } catch (e) { signedOut(); if (e.code !== 401) toast(e.message, true) }
}
async function enter() { await refresh(); $('#login').hidden = true; $('#app').hidden = false; show(tab) }
$('#lf').onsubmit = e => { e.preventDefault(); busy(e.submitter, async () => { await api('/api/teacher/' + (info.needs_setup ? 'setup' : 'login'), { json: { password: $('#pw').value } }); $('#pw').value = ''; info.needs_setup = false; await enter() }) }
$('#out').onclick = e => busy(e.target, async () => { await api('/api/teacher/logout', { method: 'POST' }); signedOut() })
$$('[data-tab]').forEach(b => b.onclick = () => busy(null, () => show(b.dataset.tab)))
async function show(t) {
  tab = t
  if (t !== 'check') stopLive()
  for (const x of ['check', 'people', 'past']) { $('#' + x).hidden = x !== t; $(`[data-tab=${x}]`).toggleAttribute('aria-current', x === t); if (x === t) $(`[data-tab=${x}]`).setAttribute('aria-current', 'page') }
  if (t === 'people') await people(); if (t === 'past') await past()
}

async function refresh() {
  const open = (await api('/api/sessions')).find(s => !s.closed)
  if (open) { const d = await api('/api/sessions/' + open.id); if (ses?.id !== open.id) clearView(); ses = d.session; roster = d.roster } else { ses = null; roster = [] }
  $('#noclass').hidden = !!ses; $('#live').hidden = !ses
  if (ses) draw()
}
setInterval(() => { if (!$('#app').hidden && tab === 'check' && ses && !document.hidden) refresh().catch(e => { if (e.code === 401) signedOut() }) }, 3000)

function draw() {
  $('#s_title').textContent = ses.title
  $('#s_sub').textContent = [ses.room && 'ห้อง ' + ses.room, 'เปิด ' + time(ses.opened), `สายหลัง ${ses.late_min} นาที`, ses.lat == null ? 'ไม่ตรวจพิกัด' : `ตรวจพิกัดในรัศมี ${ses.radius} ม.`].filter(Boolean).join(' · ')
  const n = k => roster.filter(r => r.status === k).length
  put('#count', h`<div><b>${n('present')}</b>มา</div><div><b>${n('late')}</b>สาย</div><div><b>${n('pending')}</b>รอตรวจ</div><div><b>${n('absent')}</b>ยังไม่เช็ค</div>`)
  if (document.activeElement?.closest('#list')?.id !== 'list' || document.activeElement.tagName !== 'SELECT') put('#list', roster.map(r => {
    const [t, c] = SEEN[r.seen] || [], on = r.status !== 'absent'
    return h`<li><img src="/api/img/${r.ref}" alt=""><div><b>${r.name}</b><div class="small soft">${r.sid}${on && r.at ? ` · ${time(r.at)} · ${HOW[r.method]}` : ''}</div>${on && r.method === 'self' && t ? h`<span class="tag ${c}">${t}</span>` : ''}</div>
    <select class="${r.status === 'absent' ? '' : r.status}" data-sid="${r.sid}" aria-label="สถานะของ ${r.name}">${r.status === 'pending' ? h`<option value="" selected>รอตรวจ</option>` : ''}${['present', 'late', 'excused', 'absent'].map(k => h`<option value="${k}" ${k === r.status ? 'selected' : ''}>${STATUS[k]}</option>`)}</select></li>`
  }).join('') || h`<li><span></span><p>ยังไม่มีรายชื่อ เพิ่มได้ที่แท็บนักศึกษา</p></li>`)
  const p = roster.filter(r => r.status === 'pending')
  $('#rev').hidden = !p.length
  put('#revs', p.map(r => h`<article><div><b>${r.name}</b><div class="small soft num">${r.sid} · ความเหมือน ${Math.round(r.score * 100)}/100</div></div><div class="pair"><div><img src="/api/img/${r.ref}" alt="รูปลงทะเบียน">ลงทะเบียน</div><div><img src="/api/img/${r.img}" alt="รูปวันนี้">${r.method === 'self' ? 'เซลฟีวันนี้' : 'จากกล้อง'}</div></div>${r.note ? h`<p class="small">${r.note}</p>` : ''}<div class="row"><button class="main" data-sid="${r.sid}" data-do="accept">ใช่คนนี้</button><button data-sid="${r.sid}" data-do="absent">ไม่ใช่</button></div></article>`).join(''))
  let cells = ''
  for (let y = ses.nrows; y; y--) for (let x = 1; x <= ses.ncols; x++) {
    const who = roster.filter(r => ['present', 'late', 'pending'].includes(r.status) && r.seat_row === y && r.seat_col === x)
    cells += h`<div class="seat ${who.length ? 'on' : ''} ${who.length && who.every(r => r.method !== 'self') ? 'guess' : ''}">${who.length ? who.map(r => h`<span>${r.name.split(' ')[0]}</span>`) : `${y}-${x}`}</div>`
  }
  put('#map', h`<div class="seats" style="--n:${ses.ncols};grid-template-columns:repeat(${ses.ncols},1fr)">${new Safe(cells)}</div><div class="front">หน้าห้อง (กล้อง)</div>`)
}
const mark = (el, sid, status) => busy(el, async () => { await api(`/api/sessions/${ses.id}/mark`, { json: { sid, status } }); el.blur(); await refresh() })
$('#list').onchange = e => e.target.value && mark(e.target, e.target.dataset.sid, e.target.value)
$('#revs').onclick = e => e.target.dataset.do && mark(e.target, e.target.dataset.sid, e.target.dataset.do)

$('#o_geo').onchange = e => $$('.geo').forEach(x => x.hidden = !e.target.checked)
$('#o_here').onclick = e => busy(e.target, async () => { const p = await locate(); $('#o_lat').value = p.lat.toFixed(6); $('#o_lng').value = p.lng.toFixed(6); toast(`ได้พิกัดแล้ว คลาดเคลื่อนราว ${Math.round(p.accuracy)} เมตร`, p.accuracy > 200) })
$('#of').onsubmit = e => { e.preventDefault(); busy(e.submitter, async () => {
  const geo = $('#o_geo').checked, lat = parseFloat($('#o_lat').value), lng = parseFloat($('#o_lng').value)
  if (geo && !(isFinite(lat) && isFinite(lng))) throw Error('กรอกพิกัดห้อง กด “ใช้ตำแหน่งเครื่องนี้” หรือเอาเครื่องหมายตรวจตำแหน่งออก')
  await api('/api/sessions', { json: { title: $('#o_title').value, room: $('#o_room').value, lat: geo ? lat : null, lng: geo ? lng : null, radius: +$('#o_rad').value, late_min: +$('#o_late').value, nrows: +$('#o_rows').value, ncols: +$('#o_cols').value } }); await refresh() }) }
$('#close').onclick = e => { const n = roster.filter(r => ['absent', 'pending'].includes(r.status)).length; if (confirm(`ปิดคาบนี้? ${n ? `ยังมี ${n} คนที่ไม่ได้เช็คหรือรอตรวจ ` : ''}หลังปิดแล้วนักศึกษาจะเช็คเองไม่ได้`)) busy(e.target, async () => { stopLive(); await api(`/api/sessions/${ses.id}/close`, { method: 'POST' }); await refresh(); await show('past') }) }

// ---- สแกน ----
function clearView() { stopLive(); $('#pic').hidden = true; $('#empty').hidden = false; put('#boxes', ''); $('#scanmsg').textContent = '' }
async function scan(blob) {
  const id = ses.id, r = await api(`/api/sessions/${id}/scan`, { form: { photo: blob } })
  const C = { auto: '#17734f', review: '#2b558f', unknown: '#b3302a' }, name = f => f.level === 'unknown' ? 'ไม่รู้จัก' : f.name.split(' ')[0] + (f.level === 'review' ? '?' : '')
  put('#boxes', r.faces.map(f => h`<div class="box" style="--c:${C[f.level]};left:${f.x * 100}%;top:${f.y * 100}%;width:${f.w * 100}%;height:${f.h * 100}%"><span>${name(f)}</span></div>`).join(''))
  const k = l => r.faces.filter(f => f.level === l).length
  $('#scanmsg').textContent = r.faces.length ? `เจอ ${r.faces.length} หน้า จำได้ ${k('auto')} ไม่มั่นใจ ${k('review')} ไม่รู้จัก ${k('unknown')}` : 'ไม่เจอใบหน้าในภาพ ลองขยับกล้องหรือเปิดไฟเพิ่ม'
  await refresh()
}
async function scanPic(blob) { stopLive(); if (picURL) URL.revokeObjectURL(picURL); picURL = URL.createObjectURL(blob); put('#boxes', ''); $('#pic').src = picURL; $('#pic').hidden = false; $('#empty').hidden = true; $('#scanmsg').textContent = 'กำลังสแกน'; try { await scan(blob) } catch (e) { $('#scanmsg').textContent = ''; throw e } }
$('#attach').onclick = () => $('#file').click()
$('#file').onchange = e => { const f = e.target.files[0]; e.target.value = ''; if (f) busy($('#attach'), () => scanPic(f)) }
$('#sample').onclick = e => busy(e.target, async () => scanPic(await api('/api/demo/class.jpg')))
function stopLive() { live = false; stopCam($('#vid')); if (!$('#vid').hidden) { $('#vid').hidden = true; put('#boxes', ''); $('#empty').hidden = false } $('#cam').textContent = 'เปิดกล้อง' }
$('#cam').onclick = e => busy(e.target, async () => {
  if (live) return stopLive()
  await startCam($('#vid'), 'environment'); live = true; $('#pic').hidden = $('#empty').hidden = true; $('#vid').hidden = false; put('#boxes', ''); e.target.textContent = 'หยุดกล้อง'; loop()
})
async function loop() { while (live) { try { await scan(await snap($('#vid'))) } catch (e) { if (live) $('#scanmsg').textContent = e.message; if (e.code === 401) return signedOut() } await new Promise(r => setTimeout(r, 2000)) } }

// ---- นักศึกษา ----
async function people() {
  const l = await api('/api/students')
  put('#cards', l.map(s => h`<article><img src="/api/img/${s.imgs[0]}" alt="" loading="lazy"><b>${s.name}</b><span class="small soft">${s.sid} · ${s.imgs.length} รูป</span><div class="row" style="gap:0"><button class="plain" data-a="photo" data-sid="${s.sid}">เพิ่มรูป</button><button class="plain" data-a="pin" data-sid="${s.sid}">ตั้ง PIN ใหม่</button><button class="plain" data-a="del" data-sid="${s.sid}" data-name="${s.name}" style="color:var(--bad)">ลบ</button></div></article>`).join(''))
}
function showPins(l) { $('#pins').hidden = false; put('#pins', h`<b>จด PIN ไว้ให้นักศึกษา ระบบจะไม่แสดงซ้ำ</b>${l.map(r => r.error ? h`<div>${r.file}: ${r.error}</div>` : h`<div class="num">${r.sid} ${r.name} PIN <b>${r.pin}</b>${r.similar_to ? ` (หน้าคล้าย ${r.similar_to} มาก ตรวจว่าไม่ได้ใส่รูปผิดคน)` : ''}</div>`)}`) }
$('#nf').onsubmit = e => { e.preventDefault(); busy(e.submitter, async () => { const r = await api('/api/students', { form: { sid: $('#n_sid').value, name: $('#n_name').value, consent: $('#n_ok').checked, photos: [...$('#n_ph').files] } }); $('#nf').reset(); showPins([r]); await people() }) }
$('#bulk').onclick = () => $('#n_ok').checked ? $('#bulkf').click() : toast('ติ๊กยืนยันความยินยอมก่อน', true)
$('#bulkf').onchange = e => { const f = [...e.target.files]; if (f.length) busy($('#bulk'), async () => { showPins(await api('/api/students/bulk', { form: { consent: true, photos: f } })); $('#n_ok').checked = false; await people() }).finally(() => e.target.value = '') }
$('#cards').onclick = e => { const { a, sid, name } = e.target.dataset
  if (a === 'photo') { moreSid = sid; $('#more').click() }
  if (a === 'pin') busy(e.target, async () => showPins([{ sid, name: '', ...await api(`/api/students/${sid}/pin`, { method: 'POST' }) }]))
  if (a === 'del' && confirm(`ลบ ${name}? รูปใบหน้าและประวัติเช็คชื่อทั้งหมดของคนนี้จะหายถาวร`)) busy(e.target, async () => { await api('/api/students/' + sid, { method: 'DELETE' }); await people() }) }
$('#more').onchange = e => { const f = e.target.files[0]; e.target.value = ''; if (f) busy(null, async () => { const r = await api(`/api/students/${moreSid}/photo`, { form: { photo: f } }); toast(r.similar_to ? `เพิ่มแล้ว แต่หน้าคล้าย ${r.similar_to} มาก ตรวจอีกครั้ง` : 'เพิ่มรูปแล้ว', !!r.similar_to); await people() }) }
async function past() { const l = await api('/api/sessions'); put('#hist', l.map(s => h`<tr><td>${day(s.opened)} ${time(s.opened)}<td>${s.title}${s.closed ? '' : h` <span class="tag present">เปิดอยู่</span>`}<td>${s.present}<td>${s.late}<td>${s.excused}<td>${Math.max(0, s.total - s.present - s.late - s.excused)}<td><a href="/api/sessions/${s.id}/csv">ดาวน์โหลด CSV</a></tr>`).join('') || h`<tr><td colspan="7">ยังไม่มีคาบที่บันทึกไว้</td></tr>`) }
boot().catch(e => toast(e.message, true))
