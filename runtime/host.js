import {api,kv,fetch} from 'sdk'
import {execute} from './engine.js'

async function call(method,p){
  switch(method){
    case '$http':{
      const response=await fetch(p.url,{method:p.method_name,headers:p.headers,body:p.body})
      const text=await response.text()
      if(text.length>512000)throw Error('HTTP response too large for this runtime')
      return {url:response.url,status:response.status,headers:Object.fromEntries(response.headers.entries()),text}
    }
    case '$get':return kv.get(p.key,{consistent:true})
    case '$set':return kv.set(p.key,p.value)
    case '$delete':return kv.delete(p.key)
    case 'sendDocument':case 'sendAudio':case 'sendVideo':case 'sendAnimation':
    case 'sendVoice':case 'sendSticker':case 'sendChatAction':case 'editMessageReplyMarkup':
    case 'sendMessage':case 'sendPhoto':case 'editMessageText':
    case 'deleteMessage':case 'answerCallbackQuery':case 'getMe':
      return api[method](p)
    default:throw Error('Unsupported SDK operation '+method)
  }
}

export async function handle(kind,event){
  await execute(kind,event,call)
}
