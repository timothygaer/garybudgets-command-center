// One combined Instagram cadence, in Pacific civil time (never server-local time).
export const TZ = "America/Los_Angeles"
export const DAY_SLOTS = [[], [12,18], [12,18], [12,19], [9,18], [12,17], [12,17]]
const months = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"]
const days = ["Sun","Mon","Tue","Wed","Thu","Fri","Sat"]
export function localParts(d: Date) {
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-US", {timeZone:TZ,year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",hourCycle:"h23"}).formatToParts(d).map(p=>[p.type,p.value]))
  return {year:+p.year,month:+p.month,day:+p.day,hour:+p.hour,minute:+p.minute}
}
export function civilInstant(y:number,m:number,d:number,h:number,min=0) {
  const wall = Date.UTC(y,m-1,d,h,min)
  let instant = wall
  for(let i=0;i<3;i++) { const p=localParts(new Date(instant)); instant += wall-Date.UTC(p.year,p.month-1,p.day,p.hour,p.minute) }
  return new Date(instant)
}
export function parseSchedule(s:string, now=new Date()): Date|null {
  const m=(s||"").match(/^\w+,\s+(\w+)\s+(\d+)(?:,\s*(\d{4}))?\s+·\s+(\d+):(\d+)\s+(AM|PM)\s+PT$/)
  if(!m || !months.includes(m[1])) return null
  const y=m[3]?+m[3]:localParts(now).year
  return civilInstant(y,months.indexOf(m[1])+1,+m[2],+m[4]%12+(m[6]==="PM"?12:0),+m[5])
}
export function scheduleLabel(dt:Date) {
  const p=localParts(dt), dow=new Date(Date.UTC(p.year,p.month-1,p.day)).getUTCDay()
  return `${days[dow]}, ${months[p.month-1]} ${p.day}, ${p.year} · ${p.hour%12||12}:${String(p.minute).padStart(2,"0")} ${p.hour>=12?"PM":"AM"} PT`
}
export function isPosted(p:any) { return !!(p.status==="posted" || p.posted_at || p.instagram_media_id || p.instagram_url) }
export function isActive(p:any) { return !isPosted(p) && !p.stuck && !p.skipped && (p.status==="approved" || !!p.approved_at) }
export function nextSchedule(posts:any[], target:any, now=new Date()):string {
  const occupied:Date[]=[]
  for(const p of posts) {
    if(p.id===target.id) continue
    const dt=isPosted(p)?new Date(p.posted_at):isActive(p)?parseSchedule(p.proposed_schedule||p.original_schedule,now):null
    if(dt && Number.isFinite(dt.getTime())) occupied.push(dt)
  }
  const valid=(dt:Date)=> {
    const p=localParts(dt), day=`${p.year}-${p.month}-${p.day}`
    return new Date(Date.UTC(p.year,p.month-1,p.day)).getUTCDay()!==0 && dt>now && occupied.filter(d=>{const q=localParts(d);return `${q.year}-${q.month}-${q.day}`===day}).length<2 && occupied.every(d=>Math.abs(+d-+dt)>=4*3600000)
  }
  // A repeated approval is idempotent, unless its previous slot is unsafe.
  const old=parseSchedule(target.proposed_schedule||target.original_schedule,now)
  if(isActive(target) && old && valid(old)) return target.proposed_schedule||target.original_schedule
  const start=localParts(now)
  for(let offset=0;offset<370;offset++) {
    const day=new Date(Date.UTC(start.year,start.month-1,start.day+offset))
    const slots=[...DAY_SLOTS[day.getUTCDay()]]
    if(target.media_type==="reel" || target.video_url || target.build_type==="reel") slots.reverse()
    for(const hour of slots) {
      const dt=civilInstant(day.getUTCFullYear(),day.getUTCMonth()+1,day.getUTCDate(),hour)
      if(valid(dt)) return scheduleLabel(dt)
    }
  }
  throw new Error("No safe posting slot available; approval not saved")
}
