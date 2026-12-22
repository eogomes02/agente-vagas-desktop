function inspectPage(answers,expected,scope){
 const text=(document.querySelector('main')||document.body).innerText
 const blocked=document.querySelector('iframe[src*="captcha"],iframe[src*="challenges.cloudflare.com"],input[type=password]')||/verify you are human|confirme que você é humano|verifique se você é humano|checking your browser/i.test(text)
 if(blocked)return {blocked:document.querySelector('input[type=password]')?'autenticacao':'verificacao',url:location.href}
 const forms=[...document.querySelectorAll('form,[role=dialog]')].filter(f=>f.getClientRects().length&&/candidatura|curr[ií]culo|resume|application|inscrição|candidate-se/i.test(f.innerText)&&!f.querySelector('input[type=password]'))
 const questionario=document.querySelector('#btnKillerQuestionsAccept')
 const dialogs=/(^|\.)infojobs\.com\.br$/.test(location.hostname)?[...document.querySelectorAll('[role=dialog],.modal')].filter(d=>d.getClientRects().length&&/perguntas|questionário/i.test(d.innerText)&&d.querySelector('textarea,input[type=radio],select')):[]
 const modal=(questionario?.getClientRects().length&&questionario.closest('[role=dialog],.modal,form'))||(dialogs.length===1&&dialogs[0])
 const gupy=location.hostname.endsWith('.gupy.io')&&/^\/candidates\/applications\/\d+\/steps\//.test(location.pathname)
 const etapa=gupy&&[...document.querySelectorAll('form,main,[role=main]')].find(e=>e.getClientRects().length&&e.querySelector('input,textarea,select')&&/salvar e continuar|concluir inscrição|finalizar candidatura|enviar candidatura/i.test(e.innerText))
 const empresa=gupy&&location.pathname.endsWith('/curriculum')&&[...document.querySelectorAll('h1,h2,h3')].find(e=>e.getClientRects().length&&/^perguntas criadas pela empresa/i.test(e.innerText.trim()))
 const bloco=empresa&&empresa.closest('form,section,main,[role=main]')
 const perguntasGupy=gupy&&[...document.querySelectorAll('[role=dialog],form')].find(e=>e.getClientRects().length&&e.querySelector('input,textarea,select')&&/perguntas|responder|salvar respostas/i.test(e.innerText))
 const area=scope||modal||perguntasGupy||bloco||etapa||document.querySelector('#form-apply-simple')||forms.find(f=>f.querySelector('input[type=file]'))||forms[0]||document
 const list=[...area.querySelectorAll('input,textarea,select')].filter(e=>e.getClientRects().length&&!e.disabled&&!e.readOnly&&['text','url','date','number','email','tel','textarea','select-one','radio','checkbox','file'].includes(e.type)).slice(0,40)
 const label=e=>{
  const node=e.labels?.[0]?.cloneNode(true)
  node?.querySelectorAll('input,textarea,select').forEach(c=>c.remove())
  const rotulo=document.getElementById(e.getAttribute('aria-labelledby'))?.innerText?.trim()||e.getAttribute('aria-label')||node?.textContent.trim()
  if(rotulo&&!/^(digite|escreva|insira) (a )?sua resposta/i.test(rotulo))return rotulo
  if(modal||gupy){
   for(let node=e;node&&node!==area;node=node.parentElement){
    const anterior=node.previousElementSibling
    if(!anterior||anterior.querySelector('input,select,textarea'))continue
    const pergunta=anterior.innerText?.trim()
    if(pergunta&&pergunta.length<400&&!/^(caracteres|escreva a sua resposta|digite sua resposta|obrigatório|opcional)/i.test(pergunta))return pergunta
   }
   return ''
  }
  return e.placeholder||e.name||''
 }
 const enunciado=e=>{
  if(!gupy||!empresa)return ''
  for(let p=e.parentElement;p&&p!==area;p=p.parentElement){
   const inputs=[...p.querySelectorAll('textarea,select,input:not([type=hidden])')]
   if(inputs.some(i=>i!==e&&(!e.name||i.name!==e.name)))break
   const linhas=p.innerText.split('\n').map(t=>t.trim()).filter(t=>t.length>5&&t.length<400&&(/\?/.test(t)||/^\d+[.) -]/.test(t)))
   if(linhas.length===1)return linhas[0].replace(/^\d+[.) -]+/,'')
  }
  return ''
 }
 const fields=list.map(e=>{
  const grupo=e.closest('[role=radiogroup],[role=group],fieldset')
  const group=(gupy&&document.getElementById(e.getAttribute('aria-labelledby'))?.innerText?.trim())||grupo?.querySelector('legend')?.innerText.trim()||document.getElementById(grupo?.getAttribute('aria-labelledby'))?.innerText?.trim()
  const choice=['radio','checkbox'].includes(e.type)
  const options=e.type==='select-one'?[...e.options].filter(o=>o.value&&!o.disabled).map(o=>o.text):choice?list.filter(f=>f.name===e.name&&f.type===e.type).map(label):[]
  const question=choice?group||enunciado(e):label(e)||enunciado(e)
  const opcional=!!gupy&&!e.required&&e.getAttribute('aria-required')!=='true'&&['select-one','text','textarea','url','tel','email'].includes(e.type)&&/\(opcional\)/i.test(question)&&!question.includes('*')
  return {question,opcional,options,numeric:["decimal","numeric"].includes(e.inputMode),type:e.type,choice:choice?label(e):'',filled:choice?e.type==='checkbox'?e.checked:list.some(f=>f.name===e.name&&f.checked):!!e.value}
 })
 if(!answers){
  const main=document.querySelector('[itemprop=description],.jobs-description,#jobDescriptionText,[data-testid=job-description],article,main')
  const controls=[...(document.querySelector("main")||area).querySelectorAll('button,a,[role=button]')].filter(b=>b.getClientRects().length&&!b.disabled)
  const apply=controls.find(b=>/^(candidatar(-me|-se)?|quero me candidatar|apply (now|for this job|for this position)|candidatar-se à vaga|candidate-se|enviar currículo)$/i.test(b.innerText.trim()))
  if(apply?.href&&/\/(signup|login|signin)(\/|\?|$)/i.test(apply.href))return {blocked:'autenticacao',url:location.href}
  const final=!!gupy&&[...document.querySelectorAll('button')].some(e=>e.getClientRects().length&&/^(concluir candidatura|concluir inscrição|finalizar candidatura|enviar candidatura)$/i.test(e.innerText.trim()))
  const fim=gupy&&document.querySelector('button#dialog-give-up-personalization-step')?.closest('[role=dialog]')
  const opcaoFinal=fim&&fim.getClientRects().length&&/apresente-se/i.test(fim.innerText)&&!fim.querySelector('input,textarea,select,[role=checkbox]')
  const avisoAnterior=/^(?:você já se candidatou (?:à |a )?esta vaga|você já se candidatou|você já se inscreveu nesta vaga|você já está participando deste processo seletivo|candidatura já realizada|inscrição já realizada|already applied|you already applied(?: for this job)?)\s*[.!]?(?:\s*[×✕])?$/i
  const avisoVisivel=[...document.querySelectorAll('[role=alert],[role=status],.alert,[aria-live]')].some(e=>
   e.getClientRects().length&&getComputedStyle(e).visibility!=='hidden'&&avisoAnterior.test(e.innerText.trim()))
  const avisoInfo=location.hostname==='www.infojobs.com.br'&&
   [...document.body.innerText.split('\n')].some(l=>/^você já se candidatou (?:à |a )?esta vaga[.!]?(?:\s*[×✕])?$/i.test(l.trim()))
  return {final,form:!opcaoFinal&&area!==document&&fields.length>0,apply:apply?.innerText.trim()||'',expired:/vaga (?:já )?(?:encerrada|expirada)|this job (?:has expired|is no longer available)|applications are closed/i.test(text),already:avisoVisivel||avisoInfo||controls.some(b=>/^(já me candidatei|candidatura realizada|você já se candidatou|currículo enviado|inscrição realizada)$/i.test(b.innerText.trim())),url:location.href,title:document.querySelector('h1,.js_vacancyHeaderTitle')?.innerText||document.title,description:(main?.innerText||'').split(/\nVagas similares\s*\n/i)[0].slice(0,30000),fields,receipt:[...document.querySelectorAll('#form-apply-simple button,main form button,body>button')].some(b=>b.getClientRects().length&&b.innerText.trim()==='CV enviado!')}
 }
 if(location.href!==expected.url||JSON.stringify(fields)!==JSON.stringify(expected.fields))throw Error('Formulário alterado. Revise a etapa atual.')
 let count=0,applied=[]
 fields.forEach((f,i)=>{
  const e=list[i],a=answers[i]?.answer
  if(e.type==='checkbox'&&!answers[i]?.unidade_aprovada&&!/^n[ií]vel de ingl[eê]s[? *]*$/i.test(f.question))return
  if(['checkbox','radio'].includes(e.type)&&!(e.type==='radio'&&answers[i]?.condicao_aprovada)&&/aceit|termos|privacidade|consent|declar|ciente|concord|autoriz|tratamento de dados/i.test(f.question+' '+f.choice))return
  if(f.opcional&&e.type==='text'&&e.matches('[role=combobox],[aria-autocomplete]'))return
  if(!e.isConnected||f.filled||(!f.question&&!answers[i]?.unidade_aprovada)||!a||e.disabled||e.type!==f.type)return
  if(e.type==='file'){
    if(!answers[i].pdf||!/(curr[ií]culo|resume|\bcv\b)/i.test(f.question))return
    const dt=new DataTransfer()
    dt.items.add(new File([Uint8Array.from(atob(answers[i].pdf),c=>c.charCodeAt(0))],'curriculo.pdf',{type:'application/pdf'}))
    e.files=dt.files
  }else if(['radio','checkbox'].includes(e.type)){
    if(f.choice!==a||(!answers[i]?.unidade_aprovada&&(!e.name||f.options.filter(x=>x===a).length!==1)))return
    if(e.type==='radio'||answers[i]?.unidade_aprovada)e.click();else e.checked=true
    if(!e.checked)return
  }else{
    if(e.value||label(e)!==f.question)return
    const value=e.type==='select-one'?[...e.options].find(o=>o.text===a&&!o.disabled)?.value:a
    if(!value)return
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(e),'value').set.call(e,value)
    if(!e.validity.valid){e.value='';return}
  }
  applied.push({question:f.question,answer:a,type:f.type});e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}));count++
 })
 return {count,applied}
}

