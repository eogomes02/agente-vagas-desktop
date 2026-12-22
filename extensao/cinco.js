// Executado somente nas abas abertas pela extensão.
function linksVagas(){
 if(document.querySelector('iframe[src*="captcha"],input[type=password],iframe[src*="challenges.cloudflare.com"]')||
 /confirme que você é humano|verify you are human|acesso negado/i.test(document.body.innerText))return {blocked:true}
 const urls=new Set()
 for(const a of document.links){
  const u=new URL(a.href)
  if(u.protocol!=='https:'||u.username||u.password||u.port)continue
  if((u.hostname.endsWith('.gupy.io')&&/^\/jobs\/\d+\/?$/.test(u.pathname))||
     (u.hostname==='www.catho.com.br'&&/^\/vagas\/[^/]+\/\d+\/?$/.test(u.pathname))||
     (u.hostname==='www.infojobs.com.br'&&/^\/vaga-de-[^/]+__\d+\.aspx$/.test(u.pathname))){
    urls.add(u.origin+u.pathname)
  }
 }
 return {urls:[...urls].slice(0,80)}
}
async function coletar(){
 if(coletar.running)return
 coletar.running=true
 const {cursor=0}=await browser.storage.local.get('cursor')
 const site='catho'
 const api=data=>call('coleta',{site,...data})
 async function read(target,fn){
  const tab=await abrirAbaRobo(target)
  try{
   for(let i=0;i<22;i++){
    await wait(1000)
    const t=await browser.tabs.get(tab.id)
    if(t.status!=='complete')continue
    if(!t.url||new URL(t.url).origin!==new URL(target).origin)throw Error('Redirecionamento externo')
    const [d]=await browser.tabs.executeScript(tab.id,{code:'('+fn.toString()+')()'})
    if(d.blocked||d.urls?.length||d.description?.length>=100||i>=9)return d
   }
   throw Error('Tempo de leitura esgotado')
  }finally{
   const t=await browser.tabs.get(tab.id).catch(()=>null)
   if(t&&!t.active&&t.url&&new URL(t.url).origin===new URL(target).origin)await browser.tabs.remove(tab.id)
  }
 }
 let q='Catho'
 try{
  const check=await api({cursor})
  if(check.pause)return
  await browser.storage.local.set({cursor:cursor+1})
  q=check.termo
  const listing=await read(check.url,linksVagas)
  if(listing.blocked)return await api({blocked:true,message:'Verifique login ou validação no site'})
  const {urls=[]}=await api(listing)
  let added=0
  for(const target of urls){
   if((await api({})).pause)break
   const d=await read(target,inspectPage)
   if(d.blocked)return await api({blocked:true,reason:d.blocked,message:'Verifique login ou validação no site'})
   const u=new URL(d.url)
   if(u.origin+u.pathname!==target||d.expired||d.receipt||d.already||!d.title||d.description.length<100)continue
   await call('job',{url:target,title:d.title,description:d.description})
   added++
  }
  await api({message:q+' • '+listing.urls.length+' links • '+added+' processadas'})
 }catch(e){await api({failure:'erro',message:q+' • falha de leitura'}).catch(()=>logFalha('coleta',site))}
 finally{coletar.running=false}
}
function acaoFinal(url,site,mode,titulo=''){
 const original=new URL(url)
 const app=/^\/candidates\/applications\/(\d+)(?:\/|$)/
 const id=original.pathname.match(app)?.[1]
 const mesmaCandidatura=mode==='proof'&&site==='gupy'&&id&&location.origin===original.origin&&location.pathname.match(app)?.[1]===id
 if((location.href!==url&&!mesmaCandidatura)||document.querySelector('input[type=password],iframe[src*="captcha"],iframe[src*="challenges.cloudflare.com"]'))return false
 const visible=e=>e.getClientRects().length&&getComputedStyle(e).visibility==='visible'
 if(site==='catho'&&mode==='proof'){
  const main=document.querySelector('main'),h=main?.querySelector('h1')
  const normal=t=>t.trim().replace(/\s+/g,' ').toLowerCase()
  if(titulo&&(!h||normal(h.innerText)!==normal(titulo)))return false
  const simples=document.querySelector('#form-apply-simple')
  const scope=main||simples
  if(!scope)return false
  const recibos=[...scope.querySelectorAll('button')].filter(e=>visible(e)&&e.innerText.trim()==='CV enviado!')
  if(recibos.length!==1)return false
  const b=recibos[0]
  if(h&&!(h.compareDocumentPosition(b)&Node.DOCUMENT_POSITION_FOLLOWING))return false
  const texto=scope.innerText.split(/\n(?:Vagas similares|Vagas relacionadas|Outras vagas)\s*\n/i)[0]
  return texto.includes('CV enviado!')?'CV enviado!':false
 }
 if(site==='gupy'&&id&&location.hostname.endsWith('.gupy.io')&&
    [...document.querySelectorAll('h1,h2,h3,h4,h5,h6,[role=heading]')].some(e=>visible(e)&&e.innerText.trim()==='Candidatura finalizada!')){
  return mode==='proof'?'Candidatura finalizada!':false
 }
 if(site==='infojobs'&&titulo.trim()){
  const mensagem='Você se candidatou à vaga '+titulo.trim()
  const prova=[...document.querySelectorAll('h1,h2,h3,h4,h5,h6,[role=heading],[role=status],[role=alert],.modal-title')].find(e=>visible(e)&&e.innerText.trim().replace(/\s+/g,' ')===mensagem)
  if(prova)return mode==='proof'?mensagem:false
 }
 const dialog=[...document.querySelectorAll('[role=dialog],.modal.show')].find(visible)
 const concluir=document.querySelector('#btnKillerQuestionsAccept')
 const questionario=site==='infojobs'&&concluir&&visible(concluir)&&concluir.closest('[role=dialog],.modal,form')
 const area=questionario||dialog||document.querySelector('#form-apply-simple')||document.querySelector('main')||(site==='gupy'&&id&&document.querySelector('[role=main],form'))
 if(!area)return false
 const labels={catho:['CV enviado!'],infojobs:['Candidatura realizada','Você já se candidatou','Inscrito na vaga','Candidatura enviada com sucesso!'],gupy:['Inscrição realizada','Inscrição realizada com sucesso!','Candidatura realizada com sucesso!','Você já se candidatou']}
 const evidence=[...area.querySelectorAll('button,[role=status],[role=alert],h1,h2,h3')].find(e=>visible(e)&&!e.closest('aside,[class*=similar],[class*=related]')&&labels[site].includes(e.innerText.trim()))
 if(mode==='proof')return evidence?.innerText.trim()||''
 if(site==='catho'&&document.querySelector('main')?.innerText.includes('CV enviado!'))return false
 if(evidence||/já se candidatou|já me candidatei|já está inscrito|candidatura realizada|currículo enviado|inscrição realizada|captcha|verifique se você é humano/i.test(area.innerText))return false
 const final=site==='catho'
  ? /^(quero me candidatar|enviar currículo|enviar candidatura)$/i
  : /^(enviar candidatura|enviar currículo|finalizar candidatura|concluir candidatura|concluir inscrição|confirmar candidatura)$/i
 if(site==='infojobs'&&concluir&&visible(concluir)&&!questionario)return false
 if(questionario&&/declaro|estou ciente|concordo|autorizo|li e aceito/i.test(area.innerText))return false
 const killer=questionario&&(concluir.closest('form#KillerQuestionsForm')||questionario.querySelector('form#KillerQuestionsForm'))
 const linkFinal=killer&&visible(killer)&&concluir.matches('a#btnKillerQuestionsAccept')&&
  /^concluir candidatura$/i.test(concluir.innerText.trim())&&
  !concluir.target&&!concluir.hasAttribute('download')&&/^(?:#|javascript:void\(0\);?)?$/i.test((concluir.getAttribute('href')||'').trim())
 const buttons=[...area.querySelectorAll('button')].filter(b=>visible(b)&&!b.disabled&&b.getAttribute('aria-disabled')!=='true'&&final.test(b.innerText.trim()))
 if(linkFinal&&concluir.getAttribute('aria-disabled')!=='true'&&!concluir.classList.contains('disabled'))buttons.push(concluir)
 if(buttons.length!==1)return false
 const b=buttons[0],f=linkFinal?killer:b.form||b.closest('[role=dialog],#form-apply-simple')||area
 if(linkFinal&&(!f.checkValidity||!f.checkValidity()||new URL(f.action).origin!==location.origin))return false
 if((!linkFinal&&b.closest('a'))||b.hasAttribute('formaction')||b.formTarget||b.formNoValidate||b.form&&(!b.form.checkValidity()||new URL(b.form.action).origin!==location.origin))return false
 if([...f.querySelectorAll('input,textarea,select')].some(e=>!e.disabled&&e.type!=='hidden'&&
 (e.type==='checkbox'?!e.checked:e.type==='radio'?![...f.querySelectorAll('input[type=radio]')].some(r=>r.name===e.name&&r.checked):!e.value||!e.validity.valid)))return false
 if(f.querySelector('[aria-invalid=true],[role=checkbox]:not([aria-checked=true])')||/ao (clicar|enviar).*?(aceit|concord|autoriz)/i.test(f.innerText))return false
 if(mode==='click')b.click()
 return true
}
function abrirCandidatura(url,site){
 if(location.href!==url||!['infojobs','gupy'].includes(site))return false
 if(document.querySelector('input[type=password],iframe[src*="captcha"],iframe[src*="challenges.cloudflare.com"]'))return false
 const area=document.querySelector('main')||document.body
 const opening=/^(candidatar-me|candidatar-se|candidate-se|quero me candidatar)$/i
 const controls=[...area.querySelectorAll('button,a')].filter(e=>
  e.getClientRects().length&&getComputedStyle(e).visibility==='visible'&&
  !e.matches(':disabled,[aria-disabled=true]')&&opening.test(e.innerText.trim())&&
  (e.tagName==='A'?e.getAttribute('href')?.trim()==='javascript:void(0)':!e.closest('a')))
 // Os anúncios relacionados do InfoJobs também exibem "Candidatar-me".
 const id=site==='infojobs'&&location.pathname.match(/__(\d+)\.aspx$/i)?.[1]
 const matches=id&&controls.some(e=>e.hasAttribute('data-iv'))
  ? controls.filter(e=>e.dataset.iv===id)
  : controls
 if(matches.length!==1)return false
 matches[0].click()
 return true
}
async function enviar(job,code,report,activeUrl=job.url,action){
 const act=action|| (mode=>code('('+acaoFinal.toString()+')('+[activeUrl,job.site,mode,job.titulo||""].map(v=>JSON.stringify(v)).join(',')+')')
 )
 if(!await act('check'))return false
 await call('disparo',{nonce:job.nonce,url:job.url})
 let motivo='O controle mudou antes do clique'
 try{
  if(await act('click')){
   motivo='Clique final executado, sem confirmação visível em 30 s'
   for(let i=0;i<30;i++){
    await wait(1000)
    const label=await act('proof')
    if(!label)continue
    motivo='Comprovante visível, falha ao registrar'
    await call('prova',{nonce:job.nonce,url:job.url,label})
    await report('enviada',label)
    return true
   }
  }
 }catch(e){motivo+=' • '+(e.name||'erro de leitura')}
 await report('incerto',motivo)
 return true
}

function estadoInfo(){
 const vis=e=>e&&e.getClientRects().length&&getComputedStyle(e).visibility==='visible'
 const dialog=[...document.querySelectorAll('[role=dialog],.modal.show,.modal')].find(vis)
 const box=dialog||document.querySelector('main')||document.body
 const texto=box.innerText
 if(/declaro|estou ciente|concordo|autorizo|li e aceito/i.test(texto))return 'InfoJobs • declaração ou consentimento pendente'
 if(/responda as seguintes perguntas|questionário/i.test(texto))return 'InfoJobs • perguntas pendentes'
 const labels=[...box.querySelectorAll('button,a.btn')].filter(vis).map(e=>e.innerText.trim()).filter(t=>/^(concluir|confirmar|continuar|enviar|avançar|salvar|candidatar|entrar|acessar|inscrito)/i.test(t)&&t.length<=45)
 return 'InfoJobs • '+(dialog?'janela':'página')+' após abertura • '+[...new Set(labels)].slice(0,3).join(' / ')
}
function abrirPerguntas(url){
 if(location.href!==url||!location.hostname.endsWith('.gupy.io')||!location.pathname.endsWith('/curriculum'))return false
 if(!/perguntas criadas pela empresa/i.test(document.body.innerText)||document.querySelector('input[type=password],iframe[src*=captcha]'))return false
 const bs=[...document.querySelectorAll('button,[role=button]')].filter(b=>b.getClientRects().length&&!b.disabled&&b.getAttribute('aria-disabled')!=='true'&&/^responder agora$/i.test(b.innerText.trim()))
 if(bs.length!==1||bs[0].closest('a')||bs[0].form&&bs[0].type==='submit')return false
 bs[0].click()
 return true
}
function avancarGupy(url,aprovadas=[],vazia=false,unidades=[],alternativas=[]){
 if(location.href!==url||!location.hostname.endsWith('.gupy.io')||!/^\/candidates\/applications\/\d+\/steps\//.test(location.pathname))return false
 const buttons=[...document.querySelectorAll('button')].filter(b=>b.getClientRects().length&&!b.disabled&&/^(salvar e continuar|próxim[oa]|avançar)$/i.test(b.innerText.trim().replace(/\s+/g,' ')))
 if(buttons.length!==1)return false
 const b=buttons[0],f=b.form||b.closest('main,[role=main]')
 if(!f)return false
 let nolaSalva=false,salvas=false
 if(vazia){
  const m=b.closest('main,[role=main]')
  const h=m?.querySelector('h1,h2,h3,[role=heading]')
  if(!h||!/^perguntas criadas pela empresa [^?]+$/i.test(h.innerText.trim())||m.querySelector('[role=checkbox],[role=radio],[contenteditable=true],iframe,[aria-busy=true]'))return false
  const campos=[...m.querySelectorAll('input:not([type=hidden]),select,textarea')]
  const marcados=campos.filter(e=>e.type==='radio'&&e.checked)
  const texto=m.innerText.replace(/\s+/g,' ')
  nolaSalva=location.hostname==='nola.gupy.io'&&campos.length===6&&campos.every(e=>e.disabled&&(e.type==='radio'||e.type==='textarea'&&/empresa de festas/i.test(e.value)&&!/candidat|curr[ií]culo|job.agent|envio de vagas/i.test(e.value)))&&
   marcados.length===2&&/^sim, já trabalhei diretamente com atendimento ao cliente/i.test(marcados[0].labels?.[0]?.innerText.trim())&&
   /^sim, estou de acordo e desejo continuar no processo/i.test(marcados[1].labels?.[0]?.innerText.trim())&&
   /projeto usando inteligência artificial/i.test(texto)&&/escala será 5x2.*passará a ser 12x36/i.test(texto)
  const semIndicacao=campos.length===1&&campos[0].disabled&&campos[0].type==='textarea'&&
    ['Não se aplica. Não recebi indicação.','Não fui'].includes(campos[0].value.trim())&&
    /se você foi indicado\(a\), informe o número da matrícula/i.test(texto)
  // Apenas respostas já bloqueadas pela Gupy, sem criar ou mudar escolhas.
  const titulos=[...m.querySelectorAll('h1,h2,h3,h4,h5,h6,[role=heading]')].filter(x=>/^\s*\d+[.)]/.test(x.innerText))
  const grupos=titulos.map((t,i)=>campos.filter(e=>(t.compareDocumentPosition(e)&4)&&(!titulos[i+1]||(e.compareDocumentPosition(titulos[i+1])&4))))
  salvas=location.pathname.endsWith('/curriculum')&&/^Salvar e continuar$/i.test(b.innerText.trim())&&
   /as respostas não poderão ser editadas depois/i.test(texto)&&
   !/\bpcd\b|defici[eê]ncia|g[eê]nero|raça|orientação sexual|consentimento|\bcpf\b|\brg\b|termos de uso|autorizo|concordo|declaro|privacidade/i.test(texto)&&
   titulos.length>0&&grupos.flat().length===campos.length&&grupos.every(g=>g.length&&g.every(e=>e.disabled)&&(
     g.every(e=>e.type==='radio')?g.filter(e=>e.checked).length===1:
     g.every(e=>e.type==='checkbox')?g.some(e=>e.checked):
     g.length===1&&['textarea','text','select-one','number'].includes(g[0].type)&&!!g[0].value.trim()))
  if(!salvas&&!nolaSalva&&!semIndicacao&&(campos.length||texto.includes('?')))return false
 }
 for(const radio of f.querySelectorAll('input[type=radio]:checked')){
  if((nolaSalva||salvas)&&radio.disabled)continue
  const container=radio.closest('fieldset,[role=radiogroup],[role=group]')
  const group=(document.getElementById(container?.getAttribute('aria-labelledby'))?.innerText||container?.innerText||'').replace(/\s+/g,' ')
  const normal=t=>t.trim().replace(/^\d+[.)]\s*/,'').replace(/\s+/g,' ').replace(/[ *]+$/,'')
  const pergunta=radio.closest('fieldset,[role=radiogroup],[role=group]')?.querySelector('legend')?.innerText||group
  const titulo=[...f.querySelectorAll('h1,h2,h3,h4,h5,h6,legend')].filter(e=>e.compareDocumentPosition(radio)&Node.DOCUMENT_POSITION_FOLLOWING).pop()
  if(aprovadas.some(([q,a])=>a===radio.labels?.[0]?.innerText.trim()&&(normal(q)===normal(pergunta.split('\n')[0])||(!pergunta&&titulo&&normal(q)===normal(titulo.innerText)))))continue
  const emprego=/^(?:você )?trabalha (?:atualmente )?na empresa [^?\n]+[?]/i.test(group.trim())&&!/\b(ou|não|já)\b/i.test(group.split('?')[0])
  if(!(/indicou você|indicação/i.test(group)||emprego)||!/^não$/i.test(radio.labels?.[0]?.innerText.trim()||''))return false
 }
 if(!f)return false
 const caixas=[...f.querySelectorAll('input[type=checkbox]:not(:disabled)')]
 const rotuloUnidade=e=>{
  const label=e.labels?.[0]?.cloneNode(true)
  label?.querySelectorAll('input,textarea,select').forEach(c=>c.remove())
  return document.getElementById(e.getAttribute('aria-labelledby'))?.innerText?.trim()||e.getAttribute('aria-label')||label?.textContent.trim()||''
 }
 if(caixas.some(e=>e.checked?!unidades.includes(rotuloUnidade(e)):!alternativas.includes(rotuloUnidade(e))))return false
 if((!salvas&&f.querySelector('input[type=checkbox]:disabled:not(:checked)'))||f.querySelector('[aria-invalid=true],input[type=password],iframe[src*=captcha]')||/declaro|concordo|estou ciente|autorizo|ao continuar|termos de uso/i.test(f.innerText))return false
 if(b.form&&(!b.form.checkValidity()||new URL(b.form.action).origin!==location.origin))return false
 if(b.hasAttribute('formaction')||b.closest('a'))return false
 b.click()
 return true
}

