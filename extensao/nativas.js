function canonVaga(raw,listing=false){
 try{
  if(!raw||/[\\\s]/.test(raw))return ''
  const u=new URL(raw),h=u.hostname,p=u.pathname,k=u.searchParams
  if(u.protocol!=='https:'||u.port||u.username||u.password||[...k].some(([key,v])=>/redirect|url|destination|target/i.test(key)||/https?:|^\/\//i.test(v)))return ''
  if(['www.linkedin.com','br.linkedin.com'].includes(h)){
   const m=p.match(/^\/jobs\/view\/(?:[^/]+-)?(\d+)\/?$/)
   return m?'https://www.linkedin.com/jobs/view/'+m[1]+'/':''
  }
  if(['br.indeed.com','www.indeed.com'].includes(h)&&(p==='/viewjob'||listing&&['/rc/clk','/pagead/clk'].includes(p))&&k.getAll('jk').length===1&&/^[a-z0-9_-]{6,64}$/i.test(k.get('jk')||''))return 'https://br.indeed.com/viewjob?jk='+k.get('jk')
  if(/^[a-z0-9-]+\.gupy\.io$/.test(h)&&/^\/jobs\/\d+\/?$/.test(p)||h==='www.infojobs.com.br'&&/^\/vaga-de-[^/]+__\d+\.aspx$/.test(p)||h==='www.catho.com.br'&&/^\/vagas\/[^/]+\/\d+\/?$/.test(p))return u.origin+p
 }catch{console.warn("Formato de página não reconhecido")}
 return ''
}
function nativaPagina(x,canon,inspect){
 const {mode,url,opened,answers,expected}=x,u=new URL(url),li=u.hostname==='www.linkedin.com'
 const vis=e=>e.getClientRects().length&&getComputedStyle(e).visibility!=='hidden'
 const all=(q,r=document)=>[...r.querySelectorAll(q)].filter(vis)
 const txt=e=>e?.innerText.trim().replace(/\s+/g,' ')||''
 const stop=why=>mode==='scan'||mode==='list'?{blocked:why,external:!why}:false
 if(all('iframe[src*="captcha"],iframe[src*="challenges.cloudflare.com"]').length||/verify you are human|confirme que você é humano|acesso negado/i.test(document.body.innerText))return stop('verificacao')
 if(all('input[type=password]').length||/^\/(authwall|login|checkpoint)/.test(location.pathname))return stop('autenticacao')
 if(mode==='list'){
  if(location.origin!==u.origin||!(li?/^\/jobs\/(?:search|search-results)\/?$/:/^\/jobs\/?$/).test(location.pathname))return stop()
  const urls=new Set()
  for(const a of document.querySelectorAll(li?'a[href*="/jobs/view/"],[data-job-id],[data-occludable-job-id],[data-entity-urn^="urn:li:jobPosting:"],a[href*="currentJobId="]':'a[data-jk],a[href*="jk="],a[href*="jobKey="]')){
   const addr=a.href?new URL(a.href,location.href):null
   if(addr&&addr.origin!==location.origin)continue
   const id=a.dataset.jobId||a.dataset.occludableJobId||a.dataset.entityUrn?.match(/^urn:li:jobPosting:(\d+)$/)?.[1]||(addr&&/^\/jobs\/(?:search|search-results)\/?$/.test(addr.pathname)&&addr.searchParams.get('currentJobId'))
   const chaveIndeed=!li&&addr?.pathname==='/jobs'&&addr.searchParams.get('jobKey')
   const dest=chaveIndeed?canon(u.origin+'/viewjob?jk='+chaveIndeed):li&&/^\d+$/.test(id)?canon(u.origin+'/jobs/view/'+id):canon(a.href||u.origin+'/viewjob?jk='+a.dataset.jk,true)||(!li&&a.dataset.jk?canon(u.origin+'/viewjob?jk='+a.dataset.jk):'')
   if(dest.startsWith(u.origin+'/'))urls.add(dest)
  }
  return {urls:[...urls].slice(0,80)}
 }
 const smart=opened&&u.hostname==='br.indeed.com'&&location.origin==='https://smartapply.indeed.com'&&/^\/(?:beta\/)?indeedapply\//i.test(location.pathname)&&
 (new URL(location.href).searchParams.get('jk')||document.querySelector('input[name=jk]')?.value)===u.searchParams.get('jk')
 const mudouLocale=mode==='scan'&&x.coletaManual&&canon(location.href)===url
 if(!smart&&(canon(location.href)!==url||location.origin!==u.origin&&!mudouLocale))return stop()
 if(!li&&u.hostname!=='br.indeed.com')return inspect()
 const labels=li?['Candidatura enviada','Sua candidatura foi enviada','Application sent','Application submitted']:['Candidatura enviada','Sua candidatura foi enviada','Candidatura enviada com sucesso','Application submitted','Your application has been submitted']
 const proof=all('h1,h2,h3,[role=status],[role=alert],[role=dialog] [role=heading]').map(e=>txt(e).replace(/[!.]$/,'')).find(t=>labels.includes(t))
 if(!['scan','fill','list'].includes(mode))return false
 if(proof||mode==='scan'&&inspect().already)return mode==='scan'?{already:true}:false
 const roots=all(li?'[role=dialog],.jobs-easy-apply-modal':'#ia-ApplyForm,[role=dialog],form[data-testid*="apply"],.ia-BasePage,main form').filter(r=>/candidatura|easy apply|application|currículo|resume/i.test(txt(r)+' '+r.className+' '+r.getAttribute('aria-label'))||smart)
 const root=opened&&roots.find(r=>!roots.some(o=>o!==r&&o.contains(r)))
 if(root){
  if(!li&&!smart&&!root.matches('#ia-ApplyForm,[role=dialog],form[data-testid*="apply"],.ia-BasePage'))return stop()
  if([...root.querySelectorAll('button,input')].some(e=>e.form&&new URL(e.form.action).origin!==location.origin))return stop()
  if([...root.querySelectorAll('form[action],[formaction]'),root.closest('form[action]')].filter(Boolean).some(e=>new URL(e.formAction||e.action).origin!==location.origin))return stop()
  const buttons=all('button',root).filter(b=>!b.disabled&&b.getAttribute('aria-disabled')!=='true')
  if(mode==='scan')return {...inspect(null,null,root),form:true,etapa:txt(root.querySelector('h1,h2,h3,legend'))||buttons.map(txt).join('|')}
  if(mode==='fill')return inspect(answers,expected,root)
  return false
 }
 if(opened)return stop()
 const controls=all(li?'.jobs-apply-button,button[aria-label*="Easy Apply"],button[aria-label*="Candidatura simplificada"]':'#indeedApplyButton,a[href^="https://smartapply.indeed.com/"],#indeedApplyButtonContainer button,#indeedApplyButtonContainer a,#applyButtonLinkContainer a,[data-testid="applyButton"],#applyButtonLinkContainer button').filter(e=>e.matches('button,a'))
 const interno=e=>!e.disabled&&(!e.form||e.form.method.toLowerCase()!=='dialog'&&new URL(e.form.action).origin===location.origin)&&!e.closest('a[href]')&&!e.querySelector('[data-test-icon*="external"]')&&
  ![...e.attributes].some(a=>/^(?:data-.*(?:url|href|redirect)|onclick)$/i.test(a.name)&&/https?:|\/\//i.test(a.value))&&
  (li?/^(candidatura simplificada|easy apply)$/i:/^(candidate-se agora|candidatar-se agora|candidatar-se|apply now|candidatar-se pelo indeed)$/i).test(txt(e)||e.getAttribute('aria-label')||'')
 const linkIndeed=e=>{
  if(li||!x.coletaManual||mode!=='scan'||e.tagName!=='A'||!e.href)return false
  const d=new URL(e.href,location.href)
  return d.origin==='https://smartapply.indeed.com'&&!d.username&&!d.password&&
   /^\/(?:beta\/)?indeedapply\//i.test(d.pathname)&&/^candidatar-se com o indeed$/i.test(txt(e))
 }
 const nativos=controls.filter(e=>e.tagName==='BUTTON'&&interno(e)||linkIndeed(e))
 const destinos=controls.map(e=>e.href||e.dataset.applyUrl||e.dataset.url||e.getAttribute('formaction')).filter(Boolean)
 if(!nativos.length&&destinos.length){
  const links=destinos.map(href=>canon(new URL(href,location.href).href))
  if(links.some(link=>!link))return stop()
  const unicos=[...new Set(links.filter(link=>link!==url))]
  return mode==='scan'&&unicos.length===1?{dest:unicos[0]}:stop()
 }
 if(!nativos.length&&controls.some(e=>/site da empresa|external|company (?:site|website)/i.test(txt(e)+' '+(e.getAttribute('aria-label')||''))||
  e.querySelector('[data-test-icon*="external"]')||
  [...e.attributes].some(a=>/^(?:data-.*(?:url|href|redirect)|onclick)$/i.test(a.name)&&/https?:|\/\//i.test(a.value))))return stop()
 const b=nativos[0]
 if(mode!=='scan')return false
 if(!b&&!x.coletaManual)return stop()
 let posting
 for(const el of document.querySelectorAll('script[type="application/ld+json"]')){
  try{
   const data=JSON.parse(el.textContent)
   const nodes=Array.isArray(data)?data:data?.['@graph']||[data]
   posting=nodes.find(o=>o?.['@type']==='JobPosting')
   if(posting)break
  }catch{}
 }
 const title=txt(document.querySelector('.job-details-jobs-unified-top-card__job-title h1,.jobsearch-JobInfoHeader-title,h1'))||posting?.title||''
 let locationText=document.querySelector('.job-details-jobs-unified-top-card__primary-description-container,#jobLocationText,[data-testid="job-location"],.topcard__flavor--bullet')?.innerText||''
 const local=posting?.jobLocation
 const address=(Array.isArray(local)?local.length===1&&local[0]:local)?.address
 if(address?.addressLocality)locationText='Cidade: '+address.addressLocality+(address.addressRegion?' - '+address.addressRegion:'')+'\n'+locationText
 const modelo=posting?.jobLocationType==='TELECOMMUTE'?'Remoto':''
 const corpo=document.querySelector('#jobDescriptionText,#job-details,.jobs-description,.show-more-less-html__markup')?.innerText||
   (posting?.description?new DOMParser().parseFromString(posting.description,'text/html').body.textContent:'')
 const description=[modelo,locationText,corpo].filter(Boolean).join('\n')
 const data_publicacao=posting?.datePosted||document.querySelector('time[datetime]')?.dateTime

 return {title,description,data_publicacao,apply:b?txt(b):'Verificar botão no site',url}
}
function scriptNativo(x){return '('+nativaPagina+')('+JSON.stringify(x)+','+canonVaga+','+inspectPage+')'}
async function lerNativa(url,mode){
 const tab=await abrirAbaRobo(url)
 try{
  for(let i=0;i<9;i++){
   await wait(1100)
   const t=await browser.tabs.get(tab.id)
   if(t.status!=='complete')continue
   if(!t.url||new URL(t.url).origin!==new URL(url).origin&&!(mode==='scan'&&canonVaga(t.url)===url))return t.url&&/^https:\/\/secure\.indeed\.com\//.test(t.url)?{blocked:'autenticacao'}:{external:true}
   const [r]=await browser.tabs.executeScript(tab.id,{code:scriptNativo({url,mode,coletaManual:mode==='scan'})})
   if(r.blocked||r.dest||r.urls?.length||r.description?.length>=100||i===8)return r
  }
  return {}
 }finally{
  const t=await browser.tabs.get(tab.id).catch(()=>null)
  if(t&&!t.active)await browser.tabs.remove(tab.id)
 }
}
const coletando=new Set()
async function coletarNativa(site){
 if(coletando.has(site))return
 coletando.add(site)
 const api=x=>call('coleta',{site,...x})
 try{
  const key='busca_'+site,day=new Date(Date.now()-10800000).toISOString().slice(0,10)
  const prev=(await browser.storage.local.get(key))[key]
  const cursor=prev?.day===day?prev.cursor:0,q=await api({cursor})
  if(q.pause)return
  const list=await lerNativa(q.url,'list')
  const block=()=>api({blocked:true,reason:list.blocked,message:'Confira login ou verificação no site'})
  if(list.blocked)return await block()
  if(list.external)return await api({blocked:true,message:'Busca redirecionada • confira a sessão da plataforma'})

  await browser.storage.local.set({[key]:{day,cursor:cursor+1}})
  if(!list.urls?.length)return await api({message:q.termo+' • sem links identificáveis, confira a sessão'})
  const {urls=[]}=await api({urls:list.urls||[]})
  let added=0,ignored=0
  for(let url of urls){
   if((await api({})).pause)break
   const seen=new Set()
   while(url&&!seen.has(url)&&seen.size<3){
    seen.add(url)
    const r=await lerNativa(url,'scan')
    if(r.blocked){
     const h=new URL(url).hostname
     const owner=h.endsWith('.gupy.io')?'gupy':h.split('.')[1]
     await call('coleta',{site:owner,blocked:true,reason:r.blocked,message:'Confira login ou verificação'})
     if(owner===site)return
     break
    }
    if(r.dest){url=canonVaga(r.dest);continue}
    if(r.external||r.already||r.receipt||r.expired||!r.title||r.description?.length<100||canonVaga(r.url)!==url){ignored++;break}
    await call('job',{url,title:r.title,description:r.description,data_publicacao:r.data_publicacao})
    added++
    break
   }
  }
  await api({message:q.termo+' • '+(list.urls||[]).length+' links • '+added+' processadas • '+ignored+' ignoradas'})
 }catch(e){await api({failure:'erro',message:'Falha na busca'}).catch(()=>logFalha('coleta',site))}
 finally{coletando.delete(site)}
}

