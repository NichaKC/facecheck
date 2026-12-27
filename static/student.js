let info, me, loc, seat, photo, url, sesId
function signedOut() { stopCam($('#vid')); $('#app').hidden = true; $('#login').hidden = false }
async function boot() { info = await api('/api/info'); $('#lh').hidden = $('#demoloc').hidden = $('#demoface').hidden = !info.demo; try { await load() } catch (e) { signedOut(); if (e.code !== 401) toast(e.message, true) } }
$('#lf').onsubmit = e => { e.preventDefault(); busy(e.submitter, async () => { await api('/api/student/login', { json: { user: $('#sid').value.trim(), password: $('#pin').value } }); $('#pin').value = ''; reset(); await load() }) }
$('#out').onclick = e => busy(e.target, async () => { await api('/api/student/logout', { method: 'POST' }); reset(); signedOut() })
setInterval(() => { if (!$('#app').hidden && !document.hidden) load().catch(e => { if (e.code === 401) signedOut() }) }, 4000)
function reset() { loc = seat = photo = null; stopCam($('#vid')); $('#vid').hidden = $('#oval').hidden = $('#shot').hidden = $('#problem').hidden = true; $('#cam').textContent = 'เปิดกล้อง'; tags() }
function tags() {
  const t = (q, on, a) => { $(q).textContent = on ? a : 'ยังไม่เสร็จ'; $(q).className = on ? 'tag present' : 'tag' }
  t('#locs', loc, loc ? `ได้พิกัดแล้ว ±${Math.round(loc.accuracy)} ม.` : ''); t('#seats', seat, seat ? `แถว ${seat[0]} ที่นั่ง ${seat[1]}` : ''); t('#faces', photo, 'ได้รูปแล้ว')
}
async function load() {
  me = await api('/api/student/me'); const s = me.session, a = s?.mine
  if (s?.id !== sesId) { sesId = s?.id; reset() }
  $('#login').hidden = true; $('#app').hidden = false; $('#nm').textContent = me.name
  const st = a?.status, done = ['present', 'late', 'excused'].includes(st), where = a?.seat_col ? ` · แถว ${a.seat_row} ที่นั่ง ${a.seat_col}` : ''
  const sub = s ? h`<p>${s.title}${s.room ? ` · ห้อง ${s.room}` : ''}</p>` : ''
  $('#state').className = 'state' + (done ? ' done' : st === 'pending' ? ' wait' : '')
  put('#state', !s ? h`<h1>ตอนนี้ไม่มีคาบเปิดอยู่</h1><p>หน้านี้จะเปลี่ยนเองเมื่ออาจารย์เปิดคาบ</p>`
    : done ? h`<h1>${st === 'present' ? 'เช็คชื่อแล้ว' : st === 'late' ? 'เช็คชื่อแล้ว (สาย)' : 'บันทึกว่าลา'}</h1>${sub}<p>${time(a.at)} · ${{ camera: 'กล้องหน้าห้องเห็นคุณ', self: 'คุณเช็คเอง', manual: 'อาจารย์เช็คให้' }[a.method]}${where}</p>`
    : st === 'pending' ? h`<h1>รออาจารย์ตรวจ</h1>${sub}<p>ส่งเมื่อ ${time(a.at)} คุณส่งใหม่ได้ถ้ารูปไม่ชัด</p>`
    : h`<h1>ยังไม่ได้เช็คชื่อ</h1>${sub}<p>${st === 'rejected' ? 'อาจารย์ไม่ยืนยันรายการก่อนหน้า ลองเช็คใหม่' : `เปิดคาบ ${time(s.opened)} นับว่าสายหลัง ${s.late_min} นาที`}</p>`)
  $('#steps').hidden = !s || done
  if (done) stopCam($('#vid'))
  if (s && !done) { $('#loc').hidden = !s.needs_location; seatmap(s) }
  put('#hist', me.history.map(x => h`<tr><td>${day(x.opened)}<td>${x.title}<td><span class="tag ${x.status}">${x.status === 'absent' ? 'ขาด' : STATUS[x.status]}</span></tr>`).join('')); $('#hs').hidden = !me.history.length
}
function seatmap(s) {
  const taken = new Set(s.taken.map(String)); let c = ''
  if (seat && taken.has(String(seat))) { seat = null; tags(); toast('มีคนเลือกที่นั่งนี้ไปแล้ว เลือกใหม่', true) }
  for (let y = s.nrows; y; y--) for (let x = 1; x <= s.ncols; x++) { const t = taken.has(`${y},${x}`); c += h`<button data-s="${y},${x}" aria-pressed="${String(seat) === `${y},${x}`}" ${t ? 'disabled' : ''} aria-label="แถว ${y} ที่นั่ง ${x}${t ? ' มีคนนั่งแล้ว' : ''}">${y}-${x}</button>` }
  put('#pick', h`<div class="seats" style="--n:${s.ncols > 5 ? s.ncols * .82 : 1};grid-template-columns:repeat(${s.ncols},1fr)">${new Safe(c)}</div><div class="front">หน้าห้อง (กล้อง)</div>`)
}
$('#pick').onclick = e => { const v = e.target.dataset.s; if (v) { seat = v.split(',').map(Number); seatmap(me.session); tags(); $(`[data-s="${v}"]`).focus() } }
$('#here').onclick = e => busy(e.target, async () => { loc = await locate(); tags() })
$('#demoloc').onclick = e => { const f = e.target.dataset.far, d = me.session?.demo_loc; if (f && d) { loc = { lat: d[0] + (f === '1' ? .03 : .0001), lng: d[1], accuracy: 12 }; tags() } }
function use(b) { stopCam($('#vid')); photo = b; if (url) URL.revokeObjectURL(url); url = URL.createObjectURL(b); $('#shot').src = url; $('#shot').hidden = false; $('#vid').hidden = $('#oval').hidden = true; $('#cam').textContent = 'ถ่ายใหม่'; $('#problem').hidden = true; tags() }
$('#cam').onclick = e => busy(e.target, async () => { const v = $('#vid'); if (!v.hidden) return use(await snap(v)); await startCam(v, 'user'); photo = null; tags(); v.hidden = $('#oval').hidden = false; $('#shot').hidden = true; e.target.textContent = 'ถ่าย' })
$('#up').onclick = () => $('#file').click()
$('#file').onchange = e => { const f = e.target.files[0]; e.target.value = ''; if (f) use(f) }
$$('[data-who]').forEach(b => b.onclick = () => busy(b, async () => use(await api('/api/demo/selfie?who=' + b.dataset.who))))
const submit = (btn, force) => busy(btn, async () => {
  if (me.session.needs_location && !loc && !force) throw Error('ส่งตำแหน่งก่อน')
  if (!seat) throw Error('เลือกที่นั่งก่อน'); if (!photo) throw Error('ถ่ายรูปหน้าตรงก่อน')
  const r = await api('/api/student/checkin', { form: { photo, session: me.session.id, seat_row: seat[0], seat_col: seat[1], ...(loc || {}), to_teacher: !!force } })
  const p = $('#problem'); p.hidden = r.result !== 'failed'
  if (r.result === 'failed') { put(p, h`<b>ยังเช็คชื่อไม่ได้</b>${r.problems.map(x => h`<div>${x}</div>`)}<p>แก้แล้วกดเช็คชื่ออีกครั้ง หรือถ้าคิดว่าระบบผิด ส่งให้อาจารย์ดูได้</p><button class="danger" id="force">ส่งให้อาจารย์ตรวจ</button>`); $('#force').onclick = e => submit(e.target, true) }
  else { toast(r.result === 'pending' ? 'ส่งให้อาจารย์ตรวจแล้ว' : 'เช็คชื่อเรียบร้อย'); await load(); scrollTo(0, 0) }
})
$('#send').onclick = e => submit(e.target)
tags(); boot().catch(e => toast(e.message, true))
