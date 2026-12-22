const $=id=>document.getElementById(id)
browser.storage.local.get('token').then(x=>$('token').value=x.token||'')
async function run(mode){
 $('out').textContent='Processando…'
 try{
 const token=$('token').value.trim()
 await browser.storage.local.set({token})
 const [tab]=await browser.tabs.query({active:true,currentWindow:true})
 const call=async(path,payload)=>{
  const r=await fetch('http://127.0.0.1:8766/'+path,{method:'POST',headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},body:JSON.stringify(payload)})
  if(!r.ok)throw Error('Ponte HTTP '+r.status)
  return r.json()
 }
 if(mode==='queue'){
  const rows=await call('queue',{})
  $('out').textContent=rows.length?'':'Sem vagas preparadas nestas plataformas'
  for(const row of rows){
   const b=document.createElement('button')
   b.textContent='#'+row.id+' • '+row.titulo
   b.onclick=()=>browser.tabs.create({url:row.url})
   $('out').appendChild(b)
  }
  return
 }
 const host=new URL(tab.url).hostname
 if(/(^|\.)(indeed|linkedin)\.com$/.test(host))throw Error('A fila automática verifica o destino antes de preencher.')
 if(!/(^|\.)(infojobs\.com\.br|catho\.com\.br|gupy\.io)$/.test(host))throw Error('Plataforma sem integração de formulário.')
 const execute=async(...args)=>(await browser.tabs.executeScript(tab.id,{code:'('+inspectPage.toString()+')(...'+JSON.stringify(args)+')'}))[0]
 const d=await execute()
 if(d.blocked){await call('blocked',{url:d.url,reason:d.blocked});throw Error('Intervenção necessária • '+d.blocked)}
 if(mode==='receipt'){
  if(!d.receipt)throw Error('Botão CV enviado! não localizado')
  $('out').textContent=JSON.stringify(await call('receipt',{url:d.url,button:'CV enviado!'}));return
 }
 if(mode==='fill'){
  const result=await call('answers',{url:d.url,fields:d.fields.map(f=>({...f,question:f.filled?'':f.question}))})
  const {count,applied}=await execute(result,{url:d.url,fields:d.fields})
  if(count)await call('filled',{url:d.url,applied})
  $('out').textContent=count+' preenchidos. Revise antes de continuar.\n'+d.fields.filter((f,i)=>!f.filled&&!result[i]?.answer).map(f=>f.question||'Verificar campo').join('\n')
 }else $('out').textContent=JSON.stringify(await call('job',{url:d.url,title:d.title,description:d.description,prepare:mode==='cv'}),null,2)
 }catch(e){$('out').textContent=e.message}
}
for(const mode of ['queue','job','cv','fill','receipt'])$(mode).onclick=()=>run(mode)

