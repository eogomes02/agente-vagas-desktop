// Uma reserva controla apenas a aba aberta por ela. Nunca buscar outras abas.
async function runJob(job,io){
 const end=(status,detail)=>io.report(status,detail)
 const seen=new Set()
 let applied=0, pdf=false
 for(let step=0;step<8;step++){
  const page=await io.read()
  if(page.blocked)return end(page.blocked,'Intervenção do candidato')
  if(page.external)return end('destino_externo','Domínio ou vaga diferente. Não foram transmitidos dados.')
  if(page.expired)return end('expirada','Página indica encerramento')
  if(page.receipt&&job.site==='catho'){
   await io.call('receipt',{url:job.url,button:'CV enviado!'})
   return end('enviada','Botão CV enviado! na página individual')
  }
  if(page.already)return end('ja_candidatado','Indicação de candidatura anterior, sem novo envio')
  if(page.manual)return end('revisao',page.detalhe||'Gupy • confira os dados adicionais na aba da candidatura')
  if(!page.form){
   if(io.send&&await io.send())return
   if(page.apply&&io.openForm&&await io.openForm())continue
   return end('sem_formulario',page.apply?'Ação nativa necessária • '+page.apply:'Sem formulário de candidatura identificável')
  }
  const key=JSON.stringify([page.url,page.etapa,page.fields])
  if(seen.has(key))return end('revisao','Etapa sem alteração. Confira a página.')
  seen.add(key)
  await io.report('em_formulario','Etapa '+(step+1))
  if(!io.canFill)return end('revisao','Formulário encontrado. Permissão de preenchimento não verificada.')
  const pending=page.fields.map(f=>({...f,question:(f.filled&&!(job.site==='gupy'&&f.type==='radio'))||f.opcional&&!/^onde você encontrou essa vaga/i.test(f.question)?'':f.question}))
  const answers=await io.call('answers',{url:job.url,fields:pending})
  const r=await io.fill(answers,{fields:page.fields,url:page.url})
  if(r.count){
   applied+=r.count
   pdf=pdf||r.applied.some(x=>x.type==='file')
   await io.call('filled',{url:job.url,applied:r.applied})
  }
  const after=await io.read()
  if(after.blocked||after.external||after.receipt||after.already||after.expired)continue
  if(job.site==='gupy'&&after.final&&!after.form)continue
  if(after.form&&after.fields.some(f=>!f.filled&&!f.opcional)&&after.fields.length!==page.fields.length)continue
  const alternativas=new Set(answers.map(a=>a?.unidade_alternativa).filter(Boolean))
  for(const campo of after.fields||[])if(campo.type==='checkbox'&&!campo.question&&alternativas.has(campo.choice))campo.opcional=true
  const perguntas=[...new Set((after.fields||[]).filter(f=>!f.filled&&!f.opcional).map(f=>f.question).filter(Boolean))]
  if(job.site==='gupy'&&perguntas.length)return end('revisao','Gupy • '+perguntas.join(' / ').slice(0,225))
  const info=applied+' campos • '+(pdf?'PDF anexado':'sem anexo verificado')
  if(!after.form||after.fields.some(f=>!f.filled&&!f.opcional)||!await io.valid())return end('revisao',info+' • pendências: '+(after.fields||[]).filter(f=>!f.filled&&!f.opcional).map(f=>f.type).slice(0,5).join(', '))
  if(await io.next(answers,page)){
   if(job.site==='gupy')await new Promise(resolve=>setTimeout(resolve,1800))
   continue
  }
  if(io.send&&await io.send())return
  if(!io.submit)return end('revisao',info+' • '+(io.motivo?await io.motivo():'conferir e enviar no site'))
  await io.beforeSubmit()
  try{
   const evidence=await io.submit()
   if(!evidence||!await io.verify(evidence))return end('incerto','Envio sem comprovante')
   return end('enviada','Recibo validado')
  }catch{return end('incerto','Retorno interrompido após envio')}
 }
 return end('revisao','Limite de etapas atingido')
}

