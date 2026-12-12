import {execute} from '../lib/engine.js'
import app from '../lib/app.js'

export default async function replay({cases,expected}){
  const store=new Map(), reports=[]
  for(const {kind,event,http=[]} of cases){
    let requests=0, mismatch=false
    const actions=[]
    await execute(kind,event,async(method,p)=>{
      if(method==='$http'){
        const fixture=http[requests++]
        if(!fixture||fixture.method!==p.method_name||fixture.url!==p.url||
            JSON.stringify(canonical(fixture.headers??{}))!==JSON.stringify(canonical(p.headers))||
            (fixture.json===undefined?(fixture.body??null)!==(p.body??null):
              JSON.stringify(canonical(JSON.parse(p.body)))!==JSON.stringify(canonical(fixture.json)))){
          mismatch=true
          throw Error('HTTP request did not match fixture')
        }
        const res=fixture.response
        if(res.error)throw Error(res.error)
        return {url:p.url,status:res.status??200,headers:res.headers??{},text:res.text??JSON.stringify(res.json)}
      }
      if(method==='$get')return store.get(p.key)??null
      if(method==='$set'){store.set(p.key,p.value);return true}
      if(method==='$delete')return store.delete(p.key)
      if(method==='getMe')return {id:123456,is_bot:true,username:app.settings.username,first_name:'Test'}
      actions.push({method,...p})
      if(method==='sendChatAction'||method==='deleteMessage'||method==='answerCallbackQuery')return true
      return {message_id:p.message_id??100+actions.length,chat:{id:p.chat_id},text:p.text}
    })
    if(mismatch||requests!==http.length)throw Error('HTTP fixture mismatch')
    reports.push(actions)
  }
  if(expected){
    if(JSON.stringify(canonical(reports))!==JSON.stringify(canonical(expected))) throw Error("Serverless replay differs from local runtime")
    return "TGPY_OK_"+reports.length
  }
  return reports
}

function canonical(value){
  if(Array.isArray(value))return value.map(canonical)
  if(value && typeof value==='object')return Object.fromEntries(Object.keys(value).sort().map(k=>[k,canonical(value[k])]))
  return value
}
