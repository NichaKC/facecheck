// h`...` ใส่ค่าลง HTML แบบ escape ให้อัตโนมัติ
class Safe { constructor(s) { this.s = s } toString() { return this.s } }
const esc = v => v instanceof Safe ? v.s : Array.isArray(v) ? v.map(esc).join('') : v == null || v === false ? '' : String(v).replace(/[&<>"']/g, c => `&#${c.charCodeAt()};`)
const h = (s, ...v) => new Safe(s.reduce((a, x, i) => a + esc(v[i - 1]) + x))
const $ = q => document.querySelector(q), $$ = q => [...document.querySelectorAll(q)]
const put = (q, html) => { const e = typeof q === 'string' ? $(q) : q; const s = String(html); if (e._h !== s) { e.innerHTML = s; e._h = s } }
async function api(url, opt = {}) {
  if (opt.json) opt = { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(opt.json) }
  else if (opt.form) { const f = new FormData(); for (const [k, v] of Object.entries(opt.form)) for (const x of [v].flat()) if (x != null) x instanceof Blob ? f.append(k, x, x.name || 'photo.jpg') : f.append(k, x); opt = { method: 'POST', body: f } }
  let r; try { r = await fetch(url, opt) } catch { throw Error('ต่อกับเซิร์ฟเวอร์ไม่ได้ ตรวจว่าโปรแกรมยังเปิดอยู่') }
  if (!r.ok) { const j = await r.json().catch(() => ({})); const e = Error(typeof j.detail === 'string' ? j.detail : 'ข้อมูลไม่ถูกต้อง ลองตรวจอีกครั้ง'); e.code = r.status; throw e }
  return r.headers.get('content-type')?.includes('json') ? r.json() : r.blob()
}
let toastT; function toast(m, bad) { const t = $('#toast'); t.textContent = m; t.className = bad ? 'on bad' : 'on'; clearTimeout(toastT); toastT = setTimeout(() => t.className = '', 4500) }
// ปิดปุ่มระหว่างทำงาน และแสดงข้อผิดพลาด
async function busy(btn, fn) { if (btn?.disabled) return; if (btn) btn.disabled = true; try { return await fn() } catch (e) { toast(e.message, true); if (e.code === 401 && window.signedOut) signedOut() } finally { if (btn) btn.disabled = false } }
const time = s => s ? new Date(s).toLocaleTimeString('th-TH', { hour: '2-digit', minute: '2-digit' }) + ' น.' : ''
const day = s => new Date(s).toLocaleDateString('th-TH', { weekday: 'short', day: 'numeric', month: 'short', year: '2-digit' })
const STATUS = { present: 'มา', late: 'สาย', excused: 'ลา', absent: 'ยังไม่เช็ค', pending: 'รอตรวจ' }
async function startCam(video, facing) {
  if (!navigator.mediaDevices) throw Error('เบราว์เซอร์เปิดกล้องได้เฉพาะหน้า https หรือ localhost')
  try { video.srcObject = await navigator.mediaDevices.getUserMedia({ video: { facingMode: facing, width: { ideal: 1920 }, height: { ideal: 1080 } } }) }
  catch (e) { throw Error(e.name === 'NotAllowedError' ? 'ยังไม่ได้อนุญาตให้ใช้กล้อง เปิดสิทธิ์ที่แถบที่อยู่เว็บแล้วลองใหม่' : 'เปิดกล้องไม่ได้ ตรวจว่ามีกล้องและไม่มีโปรแกรมอื่นใช้อยู่') }
  await video.play()
}
const stopCam = v => { v.srcObject?.getTracks().forEach(t => t.stop()); v.srcObject = null }
const snap = v => new Promise((ok, no) => { if (!v.videoWidth) return no(Error('กล้องยังไม่พร้อม รอสักครู่')); const c = document.createElement('canvas'); c.width = v.videoWidth; c.height = v.videoHeight; c.getContext('2d').drawImage(v, 0, 0); c.toBlob(ok, 'image/jpeg', .9) })
const locate = () => new Promise((ok, no) => { if (!navigator.geolocation) return no(Error('อุปกรณ์นี้ไม่มีระบบพิกัด')); navigator.geolocation.getCurrentPosition(p => ok({ lat: p.coords.latitude, lng: p.coords.longitude, accuracy: p.coords.accuracy }), e => no(Error(e.code === 1 ? 'ยังไม่ได้อนุญาตให้ใช้ตำแหน่ง เปิดสิทธิ์ที่แถบที่อยู่เว็บแล้วลองใหม่' : 'หาพิกัดไม่ได้ ลองขยับไปใกล้หน้าต่างแล้วลองใหม่')), { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 }) })
