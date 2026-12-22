const base='http://127.0.0.1:8766/'
const wait=ms=>new Promise(ok=>setTimeout(ok,ms))
let busy=false,paired=false
async function post(path,data,token){
 const ac=new AbortController(),timer=setTimeout(()=>ac.abort(),path==='answers'?135000:12000)
 try{
  const response=await fetch(base+path,{method:'POST',redirect:'error',signal:ac.signal,headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},body:JSON.stringify(data)})
  if(!response.ok)throw Error(path+' HTTP '+response.status)
  return response.status===204?{}:await response.json()
 }finally{clearTimeout(timer)}
}
async function call(path,data={}){
 let {token}=await browser.storage.local.get('token')
 if(!paired){
  try{if(!token)throw Error('sem código');await post('ping',{},token)}
  catch(e){
   if(!localPair)throw e
   token=(await post('pair',{},localPair)).token
   await browser.storage.local.set({token})
  }
  paired=true
 }
 return post(path,data,token)
}
async function heartbeat(){
 try{await call('ping');await browser.browserAction.setBadgeText({text:'OK'})}
 catch{paired=false;await browser.browserAction.setBadgeText({text:'!'})}
}
function logFalha(etapa,site='catho',id=0){
 return call('coleta',{site,falha_extensao:etapa,id}).catch(()=>console.warn('Ponte indisponível',etapa))
}
let aberturaJanela
async function localizarJanelaRobo(){
 const ancora=browser.runtime.getURL('janela.html')
 const abertas=await browser.tabs.query({})
 const existente=abertas.find(t=>t.url===ancora&&!t.incognito)
 if(existente)return existente.windowId
 const janela=await browser.windows.create({url:ancora,focused:false,type:'normal'})
 return janela.id
}
async function abrirAbaRobo(url){
 if(!aberturaJanela)aberturaJanela=localizarJanelaRobo().finally(()=>{aberturaJanela=null})
 const windowId=await aberturaJanela
 return browser.tabs.create({windowId,url,active:false})
}
async function execute(job){
 if(job.envio_automatico===false||['linkedin','indeed'].includes(job.site))
  return call('progress',{nonce:job.nonce,status:'revisao',detail:'enviar manualmente'})
 const tab=await abrirAbaRobo(job.url)
 let activeUrl=job.url,abriuInfo=false
 const report=async(status,detail)=>{
  if(abriuInfo&&job.site==='infojobs'&&['sem_formulario','revisao','ja_candidatado'].includes(status)){
   const item={...job,activeUrl}
   const label=await lerProva(tab.id,item).catch(()=>false)
   if(label==='Você se candidatou à vaga '+job.titulo.trim()){
    await call('prova',{url:job.url,nonce:job.nonce,label,abertura:true})
    status='enviada'
    detail=label
   }
  }
  const result=await call('progress',{nonce:job.nonce,status,detail})
  if(status==='autenticacao'&&['gupy','infojobs','catho'].includes(job.site)&&browser.storage.session){
   const {logins={}}=await browser.storage.session.get('logins')
   logins[tab.id]={url:job.url,nonce:job.nonce,expires:Date.now()+3600000}
   await browser.storage.session.set({logins})
  }
  if(browser.storage.session&&job.site==='catho'&&['revisao','sem_formulario'].includes(status)&&status==='sem_formulario'){
   const {watching={}}=await browser.storage.session.get('watching')
   watching[tab.id]={url:job.url,expires:Date.now()+3600000}
   await browser.storage.session.set({watching})
  }
  else if(browser.storage.session&&['revisao','incerto'].includes(status)&&typeof acaoFinal==='function'){
   const item={...job,activeUrl,expires:Date.now()+86400000}
   if(status==='incerto'||!await lerProva(tab.id,item).catch(()=>false)){
    await browser.storage.session.set({['prova_'+tab.id]:item})
   }
  }
  const aguardaProvaCatho=job.site==='catho'&&status==='sem_formulario'&&browser.storage.session
  if(!aguardaProvaCatho&&!['em_formulario','revisao','autenticacao','verificacao','incerto'].includes(status)&&browser.tabs.remove){
   const t=await browser.tabs.get(tab.id).catch(()=>null)
   if(t?.windowId===tab.windowId){
    const confirmou=status==='enviada'&&(t.url===activeUrl||t.url===job.url||
     await lerProva(tab.id,{...job,activeUrl:t.url}).catch(()=>false))
    if(confirmou||!t.active&&status!=='enviada')await browser.tabs.remove(tab.id)
   }
  }
  return result
 }
 const code=async fn=>(await browser.tabs.executeScript(tab.id,{code:fn,runAt:'document_idle'}))[0]
 const run=async(...args)=>code('('+inspectPage.toString()+')(...'+JSON.stringify(args)+')')
 const expected=new URL(job.url)
 let avancouVazia=false,abriuPerguntas=false,applicationId=null,openingTitle=""
 const applyPath='/candidates'+expected.pathname.replace(/\/$/,'')+'/apply'
 const read=async()=>{
  for(let n=0;n<35;n++){
   await wait(800)
   const current=await browser.tabs.get(tab.id)
   if(current.status!=='complete')continue
   if(!current.url)return {external:true}
   const dest=new URL(current.url)
   if(dest.origin!==expected.origin){if(n<4)continue;return {external:true}}
   if(/^\/(?:candidates\/)?(?:login|signin|signup|sign-in|sign-up)(?:\/|$)/.test(dest.pathname))return {blocked:'autenticacao'}
   const stage=job.site==='gupy'&&dest.pathname.match(/^\/candidates\/applications\/(\d+)\/steps\/\d+\/[a-z_-]+\/?$/i)
   if(stage){
    if(!applicationId){
     if(!openingTitle)return {manual:true,detalhe:'Gupy • etapa sem origem verificada'}
     const intro=await code('document.body.innerText')
     const normal=t=>t.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/\s+/g,' ').trim()
     const titleOk=[openingTitle,job.titulo].some(t=>t&&normal(t).length>=6&&normal(intro).includes(normal(t)))
     const introOk=/(você está se candidatando para a vaga|continuar sua candidatura)/i.test(intro)
     if(!titleOk||!introOk){
      if(n<8)continue
      return {manual:true,detalhe:'Gupy • etapa '+stage[0].split('/').pop()+' • título '+(titleOk?'ok':'divergente')+' • introdução '+(introOk?'ok':'ausente')}
     }
     applicationId=stage[1]
     const advanced=await code('(()=>{const b=[...document.querySelectorAll("button")].filter(e=>e.getClientRects().length&&e.innerText.trim()==="Continuar"&&!e.disabled);if(b.length!==1)return false;b[0].click();return true})()')
     if(advanced)continue
    }
    if(stage[1]!==applicationId)return {external:true}
    activeUrl=current.url
    const currentPage=await run()
    if(currentPage.url!==current.url)continue
    if(currentPage.blocked||currentPage.expired||currentPage.already)return currentPage
    if(currentPage.form||currentPage.final)return currentPage
    if(!abriuPerguntas&&dest.pathname.endsWith('/curriculum')){
     abriuPerguntas=await code('('+abrirPerguntas.toString()+')('+JSON.stringify(activeUrl)+')')
     if(abriuPerguntas)continue
    }
    if(n<10)continue
    if(!avancouVazia&&dest.pathname.endsWith('/curriculum')&&!currentPage.fields?.length){
     avancouVazia=await code('('+avancarGupy.toString()+')('+JSON.stringify(activeUrl)+',[],true)')
     if(avancouVazia)continue
    }
    const resumo=await code(`(()=>[...document.querySelectorAll('button,h1,h2,legend,label,[role=button]')].filter(e=>e.getClientRects().length).map(e=>e.innerText.trim()).filter(t=>/^(?:.*[?]$|continuar|salvar|próxim|enviar|concluir|finalizar|dados|personaliz|inscrição|candidatura|revisar|avançar|confirmar|apresente|perguntas|currículo|editar|responder|preencher|começar|iniciar|adicionar)/i.test(t)&&t.length<140).slice(0,5).join(' / '))()`)
    const faltas=(currentPage.fields||[]).filter(f=>!f.filled&&!f.opcional).map(f=>f.question||f.type).slice(0,4)
    return {...currentPage,manual:true,detalhe:'Gupy • '+stage[0].split('/').pop()+' • '+(faltas.length?'Obrigatórios: '+faltas.join(' / '):resumo)}
   }
   if(dest.pathname.replace(/\/$/,'')!==expected.pathname.replace(/\/$/,'')&&!(job.site==='gupy'&&dest.pathname.replace(/\/$/,'')===applyPath)){
    if(job.site!=='gupy')return {external:true}
    if(n<5)continue
    return {manual:true,detalhe:'Gupy • rota não reconhecida '+dest.pathname.replace(/[0-9]+/g,'#').replace(/[^a-zA-Z/#_-]/g,'').slice(0,90)}
   }
   activeUrl=current.url
   const page=await run()
   if(page.url!==current.url)continue
   if(page.blocked&&n<4)continue
   if(job.site==='infojobs'&&abriuInfo&&!page.form&&!page.blocked&&!page.already&&n<6)continue
   if(job.site==='infojobs'&&abriuInfo&&!page.form&&!page.blocked&&!page.already&&!page.final){
    const detalhe=await code('('+estadoInfo.toString()+')()')
    return {...page,manual:true,detalhe}
   }
   if(page.blocked||page.expired||page.form||page.already||page.receipt||page.apply||n>7)return page
  }
  throw Error('Tempo limite de carregamento')
 }
 const same=()=> 'location.href==='+JSON.stringify(activeUrl)
 const io={call,report,read,fill:run,canFill:['catho','infojobs','gupy'].includes(job.site),
  valid:()=>code('(()=>{const q=document.querySelector("#btnKillerQuestionsAccept");if(q?.getClientRects().length)return !q.form||q.form.checkValidity();return Array.from(document.forms).filter(f=>f.getClientRects().length).every(f=>f.checkValidity())})()'),
  openForm:()=>code('(()=>{if(!('+same()+'))return false;const a=document.querySelector("a[href^=\\"#\\"][aria-controls]");if(!a||!/^abrir formulário|^preencher candidatura$/i.test(a.innerText.trim()))return false;a.click();return true})()'),
  next:()=>code('(()=>{if(!('+same()+'))return false;const b=[...document.querySelectorAll("form button[type=button]")].filter(b=>!b.disabled&&b.getClientRects().length&&/^(próxim[oa]|avançar|next)$/i.test(b.innerText.trim())&&b.form.checkValidity()&&!b.form.querySelector("input[type=checkbox]:not(:checked)"));if(b.length!==1)return false;b[0].click();return true})()')
 }
 if(job.site==='infojobs'){
  io.motivo=()=>code(`(()=>{
   const b=document.querySelector('#btnKillerQuestionsAccept'),f=b?.form||b?.closest('form,.modal')
   if(!b||!f)return 'controle final sem formulário identificado'
   return [b.tagName,b.type,b.closest('#KillerQuestionsForm')?'dentro':'fora',f.tagName,b.getAttribute('href')?.replace(/[^a-zA-Z:#();0-9]/g,'').slice(0,28),b.classList.contains('disabled')?'disabled':'',b.getAttribute('aria-disabled'),b.disabled?'desativado':'ativo',b.formNoValidate?'sem validação':'',b.hasAttribute('formaction')?'ação própria':'',f.action&&new URL(f.action).origin!==location.origin?'externo':'',f.querySelector('[aria-invalid=true]')?'inválido':'',...Array.from(f.querySelectorAll('input,textarea,select')).filter(e=>e.type!=='hidden'&&!e.disabled&&(!e.value||!e.validity.valid)).map(e=>e.type)].filter(Boolean).join(' ')
  })()`)
  const original=io.openForm
  io.openForm=async()=>{
   if(abriuInfo)return false
   if(!(await call('coleta',{site:'infojobs',autorizar_abertura:job.nonce})).permitido)return false
   if(await lerProva(tab.id,{...job,activeUrl}))return false
   abriuInfo=await original()||await code('('+abrirCandidatura.toString()+')('+JSON.stringify(activeUrl)+',"infojobs")')
   return abriuInfo
  }
 }
 if(job.site==='gupy'){
  io.motivo=()=>code(`(()=>{
   const b=[...document.querySelectorAll('button')].find(x=>x.getClientRects().length&&/salvar e continuar/i.test(x.innerText))
   const f=b?.form||b?.closest('main,[role=main]')
   if(!f)return 'Gupy • sem etapa identificada'
   return ['Gupy',b.disabled?'botão desativado':'botão ativo',f.querySelector('[aria-invalid=true]')?'inválido':'',...Array.from(f.querySelectorAll('input[type=radio]:checked')).map(x=>x.labels?.[0]?.innerText?.trim()?.slice(0,10)||'sem rótulo'),b.form&&!b.form.checkValidity()?'pendência':''].filter(Boolean).join(' • ')
  })()`)
  io.next=async(answers,page)=>{
   for(let i=0;i<5&&await code('Array.from(document.querySelectorAll("button:disabled")).some(b=>b.getClientRects().length&&/salvar e continuar/i.test(b.innerText))');i++)await wait(550)
   const aprovadas=page.fields.filter((f,i)=>f.type==='radio'&&(answers[i]?.condicao_aprovada||answers[i]?.perfil_aprovado)&&answers[i].answer===f.choice).map(f=>[f.question,f.choice])
   const unidades=page.fields.filter((f,i)=>answers[i]?.unidade_aprovada).map(f=>f.choice)
   const alternativas=answers.map(a=>a?.unidade_alternativa).filter(Boolean)
   return code('('+avancarGupy.toString()+')('+JSON.stringify(activeUrl)+','+JSON.stringify(aprovadas)+',false,'+JSON.stringify(unidades)+','+JSON.stringify(alternativas)+')')
  }
  io.openForm=async()=>{
   if(new URL(activeUrl).pathname!==expected.pathname)return false
   const target=await code('(()=>{if(!('+same()+'))return "";const a=document.querySelector("a[data-testid=apply-link],a[data-testid=job-cta-link]");return a?.href||""})()')
   if(!target)return false
   const u=new URL(target)
   if(u.origin!==expected.origin||u.pathname!==applyPath||u.username||u.password)return false
   openingTitle=(await run()).title.trim()
   await browser.tabs.update(tab.id,{url:target})
   return true
  }
 }
 if(io.canFill&&typeof enviar==='function')io.send=()=>enviar(job,code,report,activeUrl)
 return runJob(job,io)
}
async function conferirLogin(){
 const {logins={}}=await browser.storage.session.get('logins')
 for(const [id,j] of Object.entries(logins)){
  const tab=await browser.tabs.get(Number(id)).catch(()=>null)
  if(!tab||Date.now()>j.expires){delete logins[id];continue}
  if(!tab.url||tab.status!=='complete')continue
  const url=new URL(tab.url),job=new URL(j.url)
  if(url.origin!==job.origin||!(url.pathname===job.pathname||/^\/candidates\/applications\/\d+\/steps\//.test(url.pathname)))continue
  const [safe]=await browser.tabs.executeScript(tab.id,{code:'('+sessaoVisivel+')()'})
  if(!safe)continue
  await call('progress',{nonce:j.nonce,status:'login_concluido'})
  delete logins[id]
 }
 await browser.storage.session.set({logins})
}
async function tick(){
 if(busy)return
 busy=true
 let job
 try{
  if(browser.storage.session)await conferirLogin().catch(()=>logFalha('sessao'))
  job=await call('next')
  if(!job.id)return
  await execute(job)
 }catch(e){
  if(job?.id)await call('progress',{nonce:job.nonce,status:'erro',detail:'Falha na extensão'}).catch(()=>logFalha('envio',job.site,job.id))
 }finally{busy=false}
}
// O atalho abre o painel autenticado. O pacote não contém a credencial.
if(browser.tabs.onUpdated)browser.tabs.onUpdated.addListener(async(id,change,tab)=>{
 if(change.status!=='complete'||!tab.url||!tab.url.startsWith(base))return
 try{
  const [key]=await browser.tabs.executeScript(id,{code:"location.href==='http://127.0.0.1:8766/' && sessionStorage.keyAgent"})
  if(!key)return
  const token=await post('control',{op:'token'},key)
  if(typeof token!=='string'||!token)return
  await post('ping',{},token)
  await browser.storage.local.set({token})
  paired=true
  await heartbeat()
  await tick()
 }catch{paired=false;console.warn('Pareamento local indisponível')}
})
heartbeat().then(tick)
if(typeof coletar==='function'){
 setTimeout(coletar,5000)
 setInterval(coletar,90000)
}
setInterval(heartbeat,30000)
setInterval(tick,6000)

async function lerProva(id,j){
 const script=['indeed','linkedin'].includes(j.site)?scriptNativo({url:j.url,opened:true,mode:'proof'}):
  '('+acaoFinal+')(...'+JSON.stringify([j.activeUrl,j.site,'proof',j.titulo])+')'
 return (await browser.tabs.executeScript(id,{code:script}))[0]
}
async function checkCatho(){
 const {watching={}}=await browser.storage.session.get('watching')
 for(const [id,job] of Object.entries(watching)){
  try{
   if(Date.now()>job.expires){delete watching[id];continue}
   const tab=await browser.tabs.get(Number(id))
   if(tab.status!=='complete'||tab.url!==job.url)continue
   const [ok]=await browser.tabs.executeScript(tab.id,{code:'location.href==='+JSON.stringify(job.url)+'&&[...document.querySelectorAll("#form-apply-simple button")].some(b=>b.getClientRects().length&&b.innerText.trim()==="CV enviado!")'})
   if(ok){
    await call('receipt',{url:job.url,button:'CV enviado!'})
    if(browser.tabs.remove)await browser.tabs.remove(tab.id)
    delete watching[id]
   }
  }catch(e){if(/invalid tab|no tab/i.test(e.message))delete watching[id]}
 }
 await browser.storage.session.set({watching})
}
async function checkEvidence(){
 await checkCatho()
 for(const [key,j] of Object.entries(await browser.storage.session.get(null))){
  if(!key.startsWith('prova_'))continue
  const id=Number(key.slice(6))
  try{
   const t=await browser.tabs.get(id).catch(()=>null)
   if(!t||Date.now()>j.expires){await browser.storage.session.remove(key);continue}
   if(t.status!=='complete')continue
   const label=await lerProva(id,j)
   if(!label)continue
   await call('prova',{nonce:j.nonce,url:j.url,label,manual:true})
   await browser.storage.session.remove(key)
   if((await browser.tabs.get(id)).url===t.url)await browser.tabs.remove(id)
  }catch{await logFalha('prova',j.site,j.id)}
 }
}
if(browser.storage.session)setInterval(checkEvidence,20000)

// Releitura em aba própria, sem passar por execute(), runJob() ou /disparo.
async function conferirSite(site){
 if(conferirCatho.running)return
 conferirCatho.running=true
 try{
  const {pendentes=[]}=await call('coleta',{site,conferir_prova:true})
  for(const job of pendentes){
   const {releituras={}}=await browser.storage.local.get('releituras')
   const ultima=releituras[job.id]
   if(ultima&&Date.now()-ultima.t<(ultima.n>=3?86400000:1800000))continue
   if(!job.url||canonVaga(job.url)!==job.url)continue
   if((await call('coleta',{site,conferir_prova:true})).pendentes?.some(x=>x.nonce===job.nonce)!==true)continue
   releituras[job.id]={n:(ultima?.n||0)+1,t:Date.now()}
   await browser.storage.local.set({releituras})
   const tab=await abrirAbaRobo(job.url)
   try{
    for(let i=0;i<15;i++){
     await wait(1000)
     const t=await browser.tabs.get(tab.id)
     if(t.status!=='complete')continue
     if(t.url!==job.url)break
     const [page]=await browser.tabs.executeScript(tab.id,{code:'('+inspectPage.toString()+')()'})
     if(page.blocked){
      await call('coleta',{site,blocked:true,reason:page.blocked,message:'Verifique login ou validação no site'})
      return
     }
     const args=[job.url,site,'proof',job.titulo].map(x=>JSON.stringify(x)).join(',')
     const [label]=await browser.tabs.executeScript(tab.id,{code:'('+acaoFinal.toString()+')('+args+')'})
     if(label){
      await call('prova',{url:job.url,nonce:job.nonce,label})
      break
     }
    }
   }finally{
    const t=await browser.tabs.get(tab.id).catch(()=>null)
    if(t&&!t.active&&t.url===job.url)await browser.tabs.remove(tab.id)
   }
  }
 }catch(e){await logFalha('prova',site)}
 finally{conferirCatho.running=false}
}
async function conferirCatho(){
 for(const site of ['catho','infojobs','gupy'])await conferirSite(site)
}
if(typeof acaoFinal==='function'){
 setTimeout(conferirCatho,3000)
 setInterval(conferirCatho,180000)
}

if(typeof coletarNativa==='function'){
 for(const [i,site] of ['linkedin','indeed'].entries()){
  setTimeout(()=>coletarNativa(site),8000+i*22000)
  setInterval(()=>coletarNativa(site),120000+i*22000)
 }
}

function sessaoVisivel(){
 if(document.querySelector('input[type=password],iframe[src*=captcha],iframe[src*=challenge]'))return false
 return [...document.querySelectorAll('a,button,[role=menuitem]')].some(e=>e.getClientRects().length&&/^(sair|encerrar sessão|logout|sign out|minhas candidaturas)$/i.test(e.innerText.trim()))
}
async function assistidas(){
 if(assistidas.busy)return
 assistidas.busy=true
 try{
  for(const site of ['linkedin','indeed']){
   const j=await call('coleta',{site,assistida:true})
   if(!j.url||canonVaga(j.url)!==j.url)continue
   const tabs=(await browser.tabs.query({url:new URL(j.url).origin+'/*'})).filter(t=>canonVaga(t.url)===j.url)
   if(tabs.length!==1){await call('coleta',{site,message:'Abra uma única aba da vaga e tente novamente'});continue}
   const run=async(mode,args={})=>(await browser.tabs.executeScript(tabs[0].id,{code:scriptNativo({url:j.url,opened:true,mode,...args})}))[0]
   const page=await run('scan')
   if(page.blocked){await call('coleta',{site,blocked:true,reason:page.blocked});continue}
   if(!page.form||!page.fields){await call('coleta',{site,message:'Abra o formulário e tente novamente'});continue}
   const answers=await call('answers',{url:j.url,fields:page.fields.map(x=>x.filled?{...x,question:''}:x)})
   await run('fill',{answers,expected:{url:page.url,fields:page.fields}})
   await browser.tabs.update(tabs[0].id,{active:true})
   await call('coleta',{site,message:'Revise os campos e envie manualmente'})
  }
 }catch(e){await logFalha('assistida','linkedin')}
 finally{assistidas.busy=false}
}
if(typeof scriptNativo==='function')setInterval(assistidas,8000)

if(browser.tabs.onUpdated)browser.tabs.onUpdated.addListener(async(id,change,tab)=>{
 if(change.status!=='complete'||!tab.url||!tab.active)return
 const u=new URL(tab.url)
 if(u.protocol!=='https:')return
 const site=({'www.catho.com.br':'catho','www.infojobs.com.br':'infojobs','www.linkedin.com':'linkedin','br.indeed.com':'indeed'})[u.hostname]||(u.hostname.endsWith('.gupy.io')?'gupy':'')
 if(!site)return
 try{
  const [ok]=await browser.tabs.executeScript(id,{code:'('+sessaoVisivel+')()'})
  if(ok)await call('coleta',{site,sessao:true})
 }catch(e){await logFalha('sessao',site)}
})

